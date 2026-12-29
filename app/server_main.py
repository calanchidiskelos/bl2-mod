"""Foreground controls for a local Steam host. Only the game can select a save."""
import ctypes
import json
import os
from pathlib import Path
from queue import Empty, Queue
import re
import sys
from threading import Event, Thread
from time import monotonic, strftime
import tkinter as tk
from tkinter import messagebox
from tkinter.scrolledtext import ScrolledText

from controls import VERSION
from deathtrap import SERVER_TUNING
import game_install
import server_alerts
import server_background
import server_handoff
import server_link
import server_watch
import server_network
import performance_panel
import server_performance
import telegram_panel
import telegram_service


BG, CARD, SOFT = "#10151d", "#192331", "#29394c"
TEXT, DIM, GOLD, GREEN = "#f4f7fc", "#b8c8db", "#ffcb58", "#69dfbd"
_ACTIONS = {"missing": "Installa BL2 Mod", "outdated": "Aggiorna BL2 Mod", "current": "Avvia host"}
_BUSY = "Chiudi BL2 e gli eventuali pannelli della mod, poi premi Verifica."
_BLOCKED = "Controlla i file precedenti con l’installatore di BL2 Mod. Il server li conserva."
_INVALID = "Verifica le cartelle di Steam e BL2 Mod e i permessi di accesso."
_LOGON_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
_LOGON_NAME = "BL2 Mod Server"


def _logon_entry(enabled=None):
    """Own exactly one user Run value. Never change Windows sign-in or Steam preferences."""
    import winreg
    exe = Path(os.environ.get("BL2_MONITOR_EXE",""))
    if (not exe.is_absolute() or exe.resolve(strict=True) != exe
            or exe.name.casefold() != f"bl2-mod-server-{VERSION}.exe"):
        raise ValueError(_INVALID)
    command = f'"{exe}" --on-logon'
    if len(command)>260:
        raise ValueError(_INVALID)
    access = winreg.KEY_QUERY_VALUE | (winreg.KEY_SET_VALUE if enabled is not None else 0)
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _LOGON_KEY, 0, access) as key:
        try:
            old,kind = winreg.QueryValueEx(key,_LOGON_NAME)
        except FileNotFoundError:
            old = None
        else:
            m = (re.fullmatch(r'"([^"]+)" --on-logon',old)
                 if kind == winreg.REG_SZ and isinstance(old,str) else None)
            if (not m or Path(m[1]).parent != exe.parent or not re.fullmatch(
                    r"bl2-mod-server-(\d{1,6}\.\d{1,6}\.\d{1,6})\.exe",Path(m[1]).name.casefold())):
                raise ValueError(_INVALID)
        if enabled is True:
            winreg.SetValueEx(key,_LOGON_NAME,0,winreg.REG_SZ,command)
            return True
        if enabled is False and old is not None:
            winreg.DeleteValue(key,_LOGON_NAME)
            return False
        return old is not None


def _reason(info):
    if info.get("busy"):
        return _BUSY
    if info.get("obsolete") or info.get("protected") or info.get("state") == "cleanup":
        return _BLOCKED
    if info.get("state") == "damaged":
        return "Mancano alcuni file. Ripara BL2 Mod con l’installatore, poi premi Verifica."
    if info.get("dependency"):
        return info["dependency"]
    if info.get("state") not in _ACTIONS or not info.get("token") or not info.get("path"):
        return info.get("detail") or _INVALID
    return ""


def _run(job, previous, stop, link, events):
    """Run file checks and supervision without touching Tk on a worker thread."""
    def log(text):
        events.put(("log", text))

    def started(pid):
        update.started(pid)
        events.put(("session", pid))

    def ended():
        events.put(("session", None))
        link.end()

    info = {}
    try:
        info = game_install.inspect()
        if job == "check":
            return
        if job == "forget":
            if info.get("busy") or not info.get("path"):
                raise ValueError(_BUSY if info.get("busy") else _INVALID)
            link.forget()
            log("Abbinamento rimosso. Il salvataggio resta nel gioco.")
            return
        if _reason(info) or any(info[k] != previous[k] for k in ("path", "state", "token")):
            raise ValueError(_reason(info) or "I file sono cambiati. Controlla il nuovo stato.")
        if job == "install" and info["state"] in ("missing", "outdated"):
            log(game_install.install_server(info["token"], info["path"]))
            info = game_install.inspect()
        elif job == "watch" and info["state"] == "current" and not stop.is_set():
            exe = Path(info["path"]) / "Binaries/Win32/Borderlands2.exe"
            update = server_handoff.Update(link,VERSION,stop,log)
            server_watch.watch(exe, stop, log, on_started=started, on_ended=ended, window=(960, 540),
                               light=True, on_crash=lambda code: events.put(("crash",code)),on_poll=update.poll)
            if update.finished:
                events.put(("updated",None))
                return
            info = game_install.inspect()
    except Exception as exc:
        text = str(exc) if isinstance(exc, ValueError) else _INVALID
        log(text)
        info = dict(detail=text)
    finally:
        events.put(("done", info))


class Server:
    def __init__(self, root, need_vc, *, auto_host=False):
        self.root, self.need_vc = root, need_vc
        self.link = server_link.Control()
        self.events = Queue()
        self.info = {}
        self.job = self.candidate = self.message = ""
        self.bound = self.pid = None
        self.network = ""
        self.scene_status = ""
        self.scene_error = False
        try:
            self.login_enabled = _logon_entry()
        except (OSError,ValueError,ImportError):
            self.login_enabled = None
        self.public_saved = None
        self.stop = Event()
        self.request_vc = self.closing = False
        self.auto_host = auto_host
        self.verify_public = False
        self.last_public = None
        self.next_poll = 0
        self.telegram = telegram_service.Service(self.write)
        self.telegram_panel = telegram_panel.Panel(root, self.telegram)
        self.performance = server_performance.Monitor()
        self.sessions = server_network.Network()
        self.performance_panel = performance_panel.Panel(root)
        root.title(f"BL2 Mod Server  ·  {VERSION}")
        root.configure(bg=BG)
        root.protocol("WM_DELETE_WINDOW", self.close)
        self.layout()
        self.background = server_background.Background(self.write)
        self.start("check")
        root.after(100, self.receive)

    def layout(self):
        root = self.root
        sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
        scale = max(.7, min(1.7, max(1, root.winfo_fpixels("1i") / 96),
                            (sw - 40) / 980, (sh - 90) / 760))

        def px(n):
            return round(scale * n)

        def row(parent, bg, gap=0, pad=0):
            frame = tk.Frame(parent, bg=bg, padx=px(pad), pady=px(pad))
            frame.pack(fill="x", pady=(px(gap), 0))
            return frame

        def label(parent, text, size=16, color=DIM, bold=False, gap=0, width=0, side="top"):
            item = tk.Label(parent, text=text, anchor="w", justify="left", fg=color, bg=parent["bg"],
                            font=("Segoe UI", -px(size), "bold" if bold else "normal"),
                            wraplength=px(width), padx=0, pady=0)
            item.pack(side=side, fill="x", pady=(px(gap), 0))
            return item

        def button(parent, text, command, side="right"):
            item = tk.Button(parent, text=text, command=command, font=("Segoe UI", -px(15), "bold"),
                             bg=SOFT, fg=TEXT, activebackground="#ffe1a1", activeforeground=BG,
                             disabledforeground="#98a9bc", relief="flat", borderwidth=0,
                             padx=px(16), pady=px(9), cursor="hand2")
            item.pack(side=side)
            return item

        self.dashboard = tk.Frame(root, bg=BG)
        self.dashboard.pack(fill="both", expand=True)
        tk.Frame(self.dashboard, bg=GOLD, height=px(3), width=px(960)).pack(fill="x")
        main = row(self.dashboard, BG, pad=24)
        header = row(main, BG)
        label(header, "BL2 MOD", 23, GOLD, True, side="left")
        label(header, f"    /    SERVER    {VERSION}", 15, DIM, True, side="left")
        self.badge = label(header, "", 15, GREEN, True, side="right")

        host = row(main, CARD, 18, 19)
        actions = tk.Frame(host, bg=CARD)
        actions.pack(side="right", padx=(px(12), 0))
        self.primary = button(actions, "", self.action)
        tk.Frame(actions, bg=CARD, width=px(10)).pack(side="right")
        self.verify = button(actions, "Verifica", lambda: self.start("check"))
        self.title = label(host, "", 22, TEXT, True)
        self.detail = label(host, "", gap=5, width=550)
        self.detail.configure(height=3, anchor="nw")
        self.path = label(main, "", 14, gap=7, width=900)

        columns = row(main, BG, 16)
        for i in range(2):
            columns.columnconfigure(i, weight=1, uniform="panel")
        left, right = [tk.Frame(columns, bg=CARD, padx=px(19), pady=px(17)) for _ in range(2)]
        left.grid(row=0, column=0, sticky="nsew", padx=(0, px(7)))
        right.grid(row=0, column=1, sticky="nsew", padx=(px(7), 0))
        self.character = label(left, "Personaggio", 19, TEXT, True)
        self.guide = label(left, "", gap=10, width=395)
        controls = tk.Frame(left, bg=CARD)
        controls.pack(side="bottom", fill="x", pady=(px(13), 0))
        self.pair = button(controls, "Abbina personaggio", self.character_action, "left")
        self.show_button = button(controls, "Mostra BL2", self.toggle_window)
        self.public = tk.BooleanVar(master=root, value=False)
        self.login = tk.BooleanVar(master=root, value=self.login_enabled is True)
        self.login_button = tk.Checkbutton(
            left, text="Avvia host all’accesso a Windows", variable=self.login, command=self.change_login,
            state="disabled", bg=CARD, fg=GREEN, selectcolor=SOFT, activebackground=CARD,
            activeforeground=TEXT, disabledforeground=DIM, highlightthickness=0, bd=0,
            font=("Segoe UI", -px(15), "bold"), padx=0, pady=px(3), anchor="w")
        self.public_button = tk.Checkbutton(
            left, text="Pubblica online all’avvio", variable=self.public, command=self.change_public,
            state="disabled", bg=CARD, fg=GOLD, selectcolor=SOFT, activebackground=CARD,
            activeforeground=TEXT, disabledforeground=DIM, highlightthickness=0, bd=0,
            font=("Segoe UI", -px(15), "bold"), padx=0, pady=px(3), anchor="w")
        self.suspend_scene = tk.BooleanVar(master=root, value=True)
        self.scene_button = tk.Checkbutton(
            left, text="Sospendi scena 3D solo senza ospiti", variable=self.suspend_scene,
            command=self.scene_changed, bg=CARD, fg=GREEN, activebackground=CARD,
            activeforeground=TEXT, disabledforeground=DIM, selectcolor=SOFT,
            highlightthickness=0, bd=0, padx=0, pady=px(3), anchor="w",
            font=("Segoe UI", -px(15), "bold"))
        label(right, "Mod automatiche", 19, TEXT, True)
        label(right, "Host permanente · Nemici e bottino ×2 fissi · "
                     "Secondarie in dialogo · 4 ospiti + host separato",
              gap=10, width=400)
        label(right, f"Deathtrap · {SERVER_TUNING.summary()}\n"
                     "Salta dialoghi OFF · F8 → 5 → 5\n"
                     "Grado Duro +100% ON · F8 → 5 → 2 → 5\n"
                     "Con ospiti si attivano Raduno e Viaggio con E.",
              gap=7, width=400)
        label(right, "Chat solo comandi · Voce silenziata · Aiuto !tp", 15, GOLD, True, 11, 400)
        label(right, "Voce, teleport e chat    F8 o Ins → 5 → 4", 15, TEXT, True, 5, 400)

        activity = row(main, BG, 17)
        label(activity, "Attività", 18, TEXT, True, side="left")
        button(activity, "Licenze", self.licenses)
        tk.Frame(activity, bg=BG, width=px(10)).pack(side="right")
        self.alerts_button = button(activity, "Telegram", self.telegram_panel.show)
        tk.Frame(activity, bg=BG, width=px(10)).pack(side="right")
        button(activity, "Prestazioni", self.performance_panel.show)
        self.telegram_badge = None
        self.log = ScrolledText(main, height=5, width=1, bg=CARD, fg=TEXT, wrap="word",
                                state="disabled", bd=0, padx=px(13), pady=px(9),
                                font=("Segoe UI", -px(15)), selectbackground="#30517a")
        self.log.pack(fill="both", expand=True, pady=(px(7), 0))
        label(main, "BL2 resta in background. Per usare F8 premi «Mostra BL2». "
              "Fermando il monitor, BL2 torna visibile.", 15, gap=12, width=900)
        root.resizable(False, False)

    def toggle_window(self):
        self.background.toggle()
        self.scene_changed()

    def scene_changed(self):
        self._sync_scene()
        self.render()

    def _sync_scene(self):
        if self.job!="watch" or not self.pid or self.stop.is_set():
            return
        try:
            hidden = self.background.worker is not None and not self.background.visible
            self.link.request_scene(bool(hidden and self.bound and self.suspend_scene.get()))
            self.scene_error = False
        except (OSError,ValueError):
            if not self.scene_error:
                self.write("Comando scena 3D non confermato. Riprovo al controllo successivo.")
            self.scene_error = True

    def _graphics_status(self):
        packet = server_link.graphics_state(getattr(self.link,"graphics",None))
        if not self.pid or not packet or (self.pid,packet)==getattr(self,"_last_graphics",None):
            return
        self._last_graphics = self.pid,packet
        scale,mask,recovery = packet
        if recovery==1:
            self.write("Anomalia grafica o punto di sparo fermo. Sospensione disattivata.")
            try:
                import server_graphics
                server_graphics.recover()
                self.write("Profilo 0.10.2 al prossimo avvio. La partita resta aperta.")
            except Exception:
                self.write("Ripristino del profilo al prossimo avvio non confermato.")
        elif recovery==2:
            self.write("Profilo grafico di ripristino 0.10.2.")
        else:
            note = f"Scala 3D confermata al {scale}%." if scale else "Scala 3D non verificabile da BL2."
            flags = [name for i,name in enumerate(("nebbia","vegetazione","mesh statiche","particelle"))
                     if mask & (1<<i)]
            self.write(note+(" Disattivati con controllo di stato · "+", ".join(flags) if flags else ""))

    def write(self, text):
        self.log.configure(state="normal")
        self.log.insert("end", strftime("%H:%M:%S") + "    " + text + "\n")
        if int(self.log.index("end-1c").split(".")[0]) > 200:
            self.log.delete("1.0", "2.0")
        self.log.see("end")
        self.log.configure(state="disabled")

    def render(self):
        watching = self.job == "watch"
        idle = not self.job and not self.closing
        state = self.info.get("state")
        reason = _reason(self.info)
        title, detail = "Borderlands 2", reason or self.info.get("detail", "")
        action = _ACTIONS.get(state, "Avvia host")
        active = idle and not reason and self.bound is not None
        if watching:
            title = "Sessione di gioco" if self.pid else "In attesa di BL2"
            if self.pid and self.background.worker and not self.background.visible:
                title = "Host in background"
            detail = self.message if self.pid else "Controlla l’attività e la finestra di Steam."
            action, active = "Ferma monitor", not self.stop.is_set()
            if not active:
                title, detail = "Arresto del monitor…", "BL2 resta aperto."
        elif self.job:
            title = {"check": "Verifica dei file…", "install": "Installazione in corso…",
                     "forget": "Rimozione dell’abbinamento…"}[self.job]
            detail = "Attendi il completamento dell’operazione."
        elif self.need_vc:
            title, detail = "Componente necessario", "Installa Microsoft Visual C++ x86 prima di avviare BL2."
            action, active = "Installa Visual C++", idle and not self.info.get("busy")
            if self.info.get("busy"):
                detail = _BUSY
        elif self.bound is None:
            detail = self.message
        elif state == "current" and not reason:
            title = "BL2 Mod verificato"
            detail = ("Apri Steam e premi «Avvia host». Il Monitor può riavviare BL2 dopo un arresto "
                      "anomalo riconosciuto o un blocco confermato di almeno 5 minuti.")
        self.title.configure(text=title)
        self.detail.configure(text=detail)
        self.path.configure(text=self.info.get("path") or "Percorso Steam da verificare")
        self.badge.configure(text="Monitor attivo" if watching else "Monitor fermo", fg=GREEN if watching else DIM)
        self.primary.configure(text=action, state="normal" if active else "disabled",
                               bg=GOLD if active else SOFT, fg=BG if active else TEXT)
        self.verify.configure(state="normal" if idle else "disabled")
        available = watching and active and self.background.worker is not None
        self.show_button.configure(text="Nascondi BL2" if self.background.visible else "Mostra BL2",
                                   state="normal" if available else "disabled")
        if self.bound:
            self.character.configure(text="Personaggio abbinato")
            if watching:
                network = "Rete in partita · "+self.network if self.network else "Rete in attesa di verifica."
                note = {"paused":"Scena 3D sospesa · simulazione attiva",
                        "normal":"Scena 3D attiva",
                        "external":"Scena 3D gestita dal gioco",
                        "error":"Scena 3D non confermata · verifica BL2"}
                guide = network+"\n"+note.get(self.scene_status,"Verifico la scena 3D.")
            else:
                guide = ("Senza spunta resta la rete scelta in BL2.\n"
                         "Puoi cambiare difficoltà e livello OP in BL2.")
            self.guide.configure(text=guide)
            self.public_button.pack(fill="x")
            self.login_button.pack(fill="x")
            self.login_button.configure(state="normal" if self.login_enabled is not None
                                        and not self.closing and (idle or available) else "disabled")
            self.scene_button.pack(fill="x")
            self.scene_button.configure(state="normal" if idle or available else "disabled")
            self.public_button.configure(state="normal" if self.can_change_public() else "disabled")
            enabled = idle and self.info.get("path") and not self.info.get("busy")
            caption = "Rimuovi abbinamento"
        else:
            self.public_button.pack_forget()
            if self.login_enabled:
                self.login_button.pack(fill="x")
                self.login_button.configure(state="normal" if idle else "disabled")
            else:
                self.login_button.pack_forget()
            self.scene_button.pack_forget()
            self.character.configure(text="Prima configurazione")
            self.guide.configure(text="1. Avvia l’host e premi «Mostra BL2».\n"
                                 "2. Scegli un personaggio salvato in BL2.\n"
                                 "3. Scegli Solo amici online o Pubblica online.\n"
                                 "4. Torna qui e conferma il personaggio.")
            enabled = watching and active and self.pid and self.candidate and self.bound is False
            caption = "Abbina personaggio"
        self.pair.configure(text=caption, state="normal" if enabled else "disabled")

    def can_change_public(self):
        return (self.bound is True and type(self.public_saved) is bool and not self.job
                and not self.closing and self.pid is None and bool(self.info.get("path"))
                and self.info.get("busy") is False)

    def change_login(self):
        enabled = self.login.get()
        self.login.set(self.login_enabled is True)
        try:
            if enabled and (self.bound is not True or not self.link.public_online()):
                self.write("Abbina il personaggio e attiva «Pubblica online all’avvio» prima dell’automazione.")
                return
            self.login_enabled = _logon_entry(enabled)
            self.login.set(self.login_enabled)
            self.write("Avvio host al prossimo accesso. L’accesso a Windows resta separato." if enabled else
                       "Avvio manuale del Monitor. La sessione corrente resta aperta.")
        except (ValueError,OSError,ImportError):
            self.write("Impossibile aggiornare l’avvio automatico per questo utente.")
        self.render()

    def change_public(self):
        enabled = self.public.get()
        self.public.set(self.public_saved is True)
        if not self.can_change_public() or enabled == self.public_saved:
            return
        if enabled and not self.confirm("Pubblica online all’avvio",
                "Impostare «Pubblica online» a ogni avvio del personaggio abbinato?\n\n"
                "Chiunque potrà entrare nella partita e usare il teleport.\n"
                "Togliendo la spunta, BL2 conserverà la rete impostata, anche se pubblica."):
            return
        try:
            # A native dialog can outlive an external Steam launch or a new job.
            if not self.can_change_public() or game_install._busy():
                raise ValueError(_BUSY)
            self.link.set_public_online(enabled)
        except (OSError, ValueError) as exc:
            self.write(str(exc) if isinstance(exc, ValueError) else _INVALID)
            return
        self.public_saved = enabled
        self.public.set(enabled)
        self.write("All’avvio il monitor imposterà «Pubblica online»." if enabled else
                   "All’avvio la rete di BL2 resterà invariata, anche se pubblica.")

    def start(self, job):
        if self.job or self.closing:
            return
        self.job, self.stop = job, Event()
        self.render()
        Thread(target=_run, args=(job, self.info, self.stop, self.link, self.events),
               daemon=False).start()

    def poll(self, *, refresh=True):
        self.next_poll = monotonic() + 1
        try:
            bound = self.link.bound()
            message = self.link.status() if self.pid else ""
            candidate = self.link.selection() if self.pid and not bound else ""
        except (ValueError, OSError) as exc:
            bound, candidate = None, ""
            if self.pid and server_link.busy_io(exc):
                message = "BL2 non risponde al monitor. Verifica il gioco."
            else:
                message = str(exc) if isinstance(exc, ValueError) else _INVALID
        network = ""
        if self.pid and self.job == "watch" and not self.stop.is_set():
            self.telegram.observe("status", message)
            if bound is True and self.link.network in ("Pubblica online", "Solo amici online"):
                network = self.link.network
        if not self.job and not self.closing and self.pid is None:
            self.public_saved = None
            if bound and self.info.get("busy") is False:
                try:
                    self.public_saved = self.link.public_online()
                except (ValueError, OSError):
                    self.write("Preferenza di rete non disponibile. Premi Verifica per riprovare.")
            self.public.set(self.public_saved is True)
        # Keep diagnostics independent of pairing, gameplay and Telegram.
        report = {}
        try:
            details = self.performance.poll(self.pid, self.link.metrics if self.pid and bound is not None else None)
            report = details[1]
            visible = report
            if getattr(self,"sessions",None) is not None:
                try:
                    presence = self.link.presence if bound is True and network else None
                    session = self.sessions.poll(self.pid,presence,network)
                    visible = dict(report,session=session)
                except Exception:
                    if not getattr(self,"_network_error",False):
                        self._network_error = True
                        self.write("Dati della sessione non disponibili. Host ancora monitorato.")
            self.performance_panel.update(details[0],visible,*details[2:])
        except Exception:
            if not getattr(self,"_performance_error",False):
                self._performance_error = True
                self.write("Prestazioni non disponibili. Il monitor continua a funzionare.")
        if self.pid and self.job == "watch" and not self.stop.is_set():
            self.telegram.observe("performance", report)
        scene = getattr(self.link,"scene","") if self.pid and bound else ""
        if hasattr(self,"suspend_scene"):
            self._sync_scene()
            self._graphics_status()
        if not refresh and (bound, message, candidate, network, scene) == (
                self.bound, self.message, self.candidate, self.network, getattr(self,"scene_status","")):
            return
        if message and message != self.message:
            self.write(message)
        self.bound, self.message, self.candidate, self.network = bound, message, candidate, network
        self.scene_status = scene
        self.render()

    def start_public_host(self):
        # Consume the explicit command-line request exactly once. Never click
        # through an install, change pairing or turn a manual stop into a start.
        if not self.auto_host:
            return
        self.auto_host = False
        if (self.closing or self.need_vc or self.job or self.pid or self.login_enabled is not True
                or self.info.get("state") != "current" or self.info.get("busy") is not False
                or self.info.get("installed_version") != VERSION or _reason(self.info)
                or self.bound is not True or self.public_saved is not True):
            self.write("Avvio automatico sospeso. Verifica installazione, personaggio e rete pubblica.")
            return
        self.verify_public = True
        self.write("Avvio automatico della partita pubblica.")
        self.action()

    def check_public_host(self):
        if not self.verify_public or self.job != "watch" or not self.pid or self.stop.is_set():
            return
        presence = self.link.presence
        if (self.bound and self.network == "Pubblica online" and presence
                and presence[1][1] == 1 and server_alerts._state(self.message)[0] == "ready"):
            state = "public"
        elif monotonic() - self.link.started_at >= 180:
            state = "waiting"
        else:
            return
        if self.last_public == (self.pid,state):
            return
        self.last_public = (self.pid,state)
        self.write("Partita pubblica confermata da BL2. Mod attive." if state == "public" else
                   "Partita pubblica non confermata. Controlla la rete e le mod.")
        try:
            server_link._put(self.link.folder,"auto-host.json",version=VERSION, game=self.pid,
                             monitor=os.getpid(), status=state, time=monotonic())
        except (ValueError,OSError):
            self.write("Impossibile registrare l’esito dell’avvio automatico.")

    def receive(self):
        self.telegram.drain()
        badge = ("Verifica" if self.telegram.problem else "ON" if self.telegram.enabled else "OFF")
        if badge != self.telegram_badge:
            self.telegram_badge = badge
            self.alerts_button.configure(text="Telegram  ·  "+badge, fg={"Verifica": GOLD, "ON": GREEN, "OFF": TEXT}[badge])
        while True:
            try:
                kind, value = self.events.get_nowait()
            except Empty:
                break
            if self.job == "watch" and not self.stop.is_set() and kind in ("log", "session"):
                self.telegram.observe(kind, value)
            if kind == "log":
                self.write(value)
            elif kind == "crash":
                self.sessions.crash(value)
            elif kind == "updated":
                self.closing = True
            elif kind == "session":
                self.pid = value
                self.last_public = None
                if value and not self.stop.is_set() and not self.closing:
                    self.background.start(value)
                else:
                    self.background.stop()
                self.poll()
            elif kind == "done":
                initial_check = self.job == "check" and self.auto_host
                if self.job == "watch":
                    self.telegram.observe("stop")
                    self.background.stop()
                self.info, self.job, self.pid = value, "", None
                if self.closing:
                    self.root.destroy()
                    return
                self.poll()
                if initial_check:
                    self.start_public_host()
        if self.job == "watch" and monotonic() >= self.next_poll:
            self.poll(refresh=False)
            self.check_public_host()
        if self.background.poll():
            self._sync_scene()
            self.render()
        self.root.after(100, self.receive)

    def confirm(self, title, text):
        return messagebox.askokcancel(title, text, parent=self.root, default="cancel")

    def action(self):
        if self.job == "watch":
            self.telegram.observe("stop")
            self.stop.set()
            self.background.stop()
            self.render()
        elif not self.job and self.need_vc:
            self.request_vc = True
            self.root.destroy()
        elif not self.job and not _reason(self.info) and self.bound is not None:
            if self.info["state"] == "current":
                self.start("watch")
                return
            files = self.info
            text = (f"Confermi l’installazione di BL2 Mod {VERSION} in questa cartella?\n\n"
                    f"{files['path']}\n\n{len(files['add'])} file da aggiungere   ·   "
                    f"{len(files['update'])} da aggiornare\n\n"
                    "Sono inclusi il menu F8 e il runtime locale. I salvataggi e i file personali restano invariati.")
            if self.confirm(_ACTIONS[files["state"]], text):
                self.start("install")

    def character_action(self):
        if self.bound and not self.job:
            if self.confirm("Rimuovi abbinamento", "Scollegare il personaggio dal server? "
                            "Il salvataggio resta in BL2. Al prossimo avvio dovrai scegliere di nuovo."):
                self.start("forget")
            return
        if self.job != "watch" or self.bound is not False or not self.candidate:
            return
        # A modal Tk dialog continues processing timers. Never confirm a later selection.
        pid, candidate = self.pid, self.candidate
        if not self.confirm("Abbina personaggio", self.message + "\n\n"
                            "Abbinare questo personaggio e avviare la partita con la modalità di rete indicata? "
                            "L’abbinamento vale solo per questo salvataggio, a tutte le difficoltà. "
                            "BL2 gestisce i livelli OP."):
            return
        try:
            if self.stop.is_set() or self.pid != pid or candidate != self.candidate:
                raise ValueError("La selezione è cambiata. Verifica il personaggio in BL2.")
            self.link.pair(candidate)
            self.write("Personaggio abbinato. Attendo la conferma dal gioco.")
        except (ValueError, OSError) as exc:
            self.write(str(exc) if isinstance(exc, ValueError) else _INVALID)
        self.poll()

    def close(self):
        self.background.stop()
        if self.job:
            self.closing = True
            self.stop.set()
            self.render()
        else:
            self.root.destroy()

    def licenses(self):
        try:
            body = Path(__file__).with_name("licenses.txt").read_text(encoding="utf-8")
        except OSError:
            self.write("Licenze non disponibili. Verifica il pacchetto del server.")
            return
        window = tk.Toplevel(self.root)
        window.title("Licenze e sorgenti")
        window.transient(self.root)
        view = ScrolledText(window, wrap="word", bg=CARD, fg=TEXT, padx=16, pady=16, font=("Segoe UI", 11))
        view.pack(fill="both", expand=True)
        view.insert("1.0", body)
        view.configure(state="disabled")
        window.bind("<Escape>", lambda event: window.destroy())


def main():
    args = sys.argv[1:]
    need_vc = "--vc-needed" in args
    if need_vc:
        args.remove("--vc-needed")
    if args == ["--check"]:
        runtime = game_install._HERE / "runtime"
        included = False
        try:
            status = game_install.inspect()
            if runtime.is_dir():
                game_install.loader_files.embedded(runtime)
                included = True
        except (ValueError, OSError, RuntimeError):
            status = dict(state="unavailable", detail="Verifica l’integrità del pacchetto del server.")
        print(json.dumps(dict(programma="BL2 Mod Server", versione=VERSION, python=sys.version.split()[0],
                              runtime_incluso=included, vc_x86=not need_vc, **status)))
        return
    if args and args != ["--auto-host"]:
        raise SystemExit("Avvia senza opzioni, con --auto-host o con --check per la verifica.")
    if os.name == "nt":
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except OSError:
            pass
    root = tk.Tk()
    server = Server(root, need_vc, auto_host=args == ["--auto-host"])
    root.mainloop()
    if server.request_vc:
        raise SystemExit(73)


if __name__ == "__main__":
    main()
