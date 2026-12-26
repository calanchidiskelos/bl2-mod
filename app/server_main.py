"""Foreground controls for a local Steam host. Only the game can select a save."""
import ctypes
import json
import os
from pathlib import Path
from queue import Empty, Queue
import sys
from threading import Event, Thread
from time import monotonic, strftime
import tkinter as tk
from tkinter import messagebox
from tkinter.scrolledtext import ScrolledText

from controls import VERSION
import game_install
import game_panel
import server_link
import server_watch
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


def _run(job, previous, stop, link, events, window=None):
    """Run file checks and supervision without touching Tk on a worker thread."""
    def log(text):
        events.put(("log", text))

    def started(pid):
        link.start(pid)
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
            server_watch.watch(exe, stop, log, on_started=started, on_ended=ended, window=window)
            info = game_install.inspect()
    except Exception as exc:
        text = str(exc) if isinstance(exc, ValueError) else _INVALID
        log(text)
        info = dict(detail=text)
    finally:
        events.put(("done", info))


class Server:
    def __init__(self, root, need_vc):
        self.root, self.need_vc = root, need_vc
        self.link = server_link.Control()
        self.events = Queue()
        self.info = {}
        self.job = self.candidate = self.message = ""
        self.bound = self.pid = None
        self.stop = Event()
        self.request_vc = self.closing = False
        self.next_poll = 0
        self.telegram = telegram_service.Service(self.write)
        self.telegram_panel = telegram_panel.Panel(root, self.telegram)
        self.performance = server_performance.Monitor()
        self.performance_panel = performance_panel.Panel(root)
        root.title(f"BL2 Mod Server  ·  {VERSION}")
        root.configure(bg=BG)
        root.protocol("WM_DELETE_WINDOW", self.close)
        self.window = game_panel.resolution(root.winfo_screenwidth(), root.winfo_screenheight())
        self.in_game = False
        self.starting_preview = False
        self.layout()
        self.dock = game_panel.Dock(self.view, self.write, self.display_game) if self.window else None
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
        label(right, "Mod automatiche", 19, TEXT, True)
        label(right, "Host permanente, Nemici e bottino da ×3 a ×7, "
                     "secondarie in dialogo e 5° posto sperimentale.",
              gap=10, width=400)
        label(right, "Salta dialoghi OFF all’avvio · F8 → 5 → 5 per attivarlo.\n"
                     "Con ospiti si attivano Raduno e Viaggio con E.",
              gap=7, width=400)
        label(right, "Teleport per tutti all’avvio · F8 → 5 → 4 → 4", 15, GOLD, True, 11, 400)
        label(right, "Menu sul server    F8 oppure Ins", 15, TEXT, True, 5, 400)

        activity = row(main, BG, 17)
        label(activity, "Attività", 18, TEXT, True, side="left")
        button(activity, "Licenze", self.licenses)
        tk.Frame(activity, bg=BG, width=px(10)).pack(side="right")
        self.alerts_button = button(activity, "Telegram", self.telegram_panel.show)
        tk.Frame(activity, bg=BG, width=px(10)).pack(side="right")
        button(activity, "Prestazioni", self.performance_panel.show)
        if self.window:
            tk.Frame(activity, bg=BG, width=px(10)).pack(side="right")
            self.game_button = button(activity, "Gioco", lambda: self.page(True))
            self.game_layout()
        self.telegram_badge = None
        self.log = ScrolledText(main, height=5, width=1, bg=CARD, fg=TEXT, wrap="word",
                                state="disabled", bd=0, padx=px(13), pady=px(9),
                                font=("Segoe UI", -px(15)), selectbackground="#30517a")
        self.log.pack(fill="both", expand=True, pady=(px(7), 0))
        label(main, "Tieni l’host al sicuro. Se fermi il monitor, BL2 resta aperto. "
              "Per disattivare le mod usa F8 sul server.", 15, gap=12, width=900)
        root.resizable(False, False)

    def game_layout(self):
        # Keep the game surface at native resolution, independent of Tk font scaling.
        w, h = self.window
        self.game = tk.Frame(self.root, bg=BG)
        tk.Frame(self.game, height=3, bg=GOLD).pack(fill="x")
        head = tk.Frame(self.game, bg=BG, height=48)
        head.pack(fill="x", padx=12)
        head.pack_propagate(False)

        def caption(parent, text, color, size=14, weight="normal"):
            return tk.Label(parent, text=text, bg=BG, fg=color, anchor="w",
                            font=("Segoe UI", -size, weight), padx=0, pady=0)

        caption(head, "BL2 MOD", GOLD, 20, "bold").pack(side="left")
        caption(head, "    /    GIOCO", TEXT, 15, "bold").pack(side="left")
        caption(head, f"      {w} × {h}", DIM).pack(side="left")
        tk.Button(head, text="←  Torna al Monitor", command=lambda: self.page(False),
                  bg=SOFT, fg=TEXT, activebackground=GOLD, activeforeground=BG,
                  font=("Segoe UI", -14, "bold"), relief="flat", borderwidth=0,
                  padx=14, pady=6, cursor="hand2").pack(side="right")
        self.controlling = False
        self.control_button = tk.Button(head, text="Controlla host", command=self.control_game,
                  bg=SOFT, fg=GOLD, activebackground=GOLD, activeforeground=BG,
                  font=("Segoe UI", -14, "bold"), relief="flat", borderwidth=0,
                  padx=14, pady=6, cursor="hand2")
        self.control_button.pack(side="right", padx=10)

        self.view = tk.Frame(self.game, width=w, height=h, bg=CARD, bd=0, highlightthickness=0)
        self.view.pack(padx=12)
        # The same frame and native handle survive all page switches.
        self.preview = tk.Label(self.view, text="Avvio di Borderlands 2…", padx=0, pady=0, bd=0,
                                highlightthickness=0, bg=CARD, fg=DIM, font=("Segoe UI", -17))
        self.preview.place(x=0, y=0, width=w, height=h)
        self.image = None

        foot = tk.Frame(self.game, bg=BG, height=48)
        foot.pack(fill="x", padx=12)
        foot.pack_propagate(False)
        self.game_status = caption(foot, "", GREEN, 14, "bold")
        self.game_status.pack(fill="x", pady=(4, 0))
        caption(foot, "Anteprima senza comandi     ·     «Controlla host» e clic nel gioco per interagire"
                      "     ·     F8 o Ins per le mod     ·     Alt+Tab libera il mouse", DIM, 13).pack(fill="x")

    def control_game(self):
        self.starting_preview = False
        if self.dock and self.dock.control(not self.controlling):
            self.controlling = not self.controlling
            self.control_button.configure(text="Solo anteprima" if self.controlling else "Controlla host")

    def display_game(self, data, message):
        if data:
            self.starting_preview = False
        elif message == game_panel.NO_IMAGE and self.starting_preview:
            self.page(False)
            self.write("Nessuna immagine da BL2. Apri Gioco per riprovare. Il monitoraggio prosegue.")
        if self.controlling and not self.dock.worker:
            self.controlling = False
            self.control_button.configure(text="Controlla host")
        if data is None and self.image is None and self.preview["text"] == message:
            return
        try:
            image = tk.PhotoImage(master=self.view, data=data, format="PPM") if data else None
        except tk.TclError:
            return
        self.preview.configure(image=image or "", text=message)
        self.image = image

    def page(self, game):
        if game == self.in_game or not self.window:
            return
        if game and (self.job != "watch" or self.stop.is_set()):
            return
        if not game and self.controlling:
            self.control_game()
        if not game:
            self.starting_preview = False
        self.in_game = game
        hidden, shown = (self.dashboard, self.game) if game else (self.game, self.dashboard)
        hidden.pack_forget()
        shown.pack(fill="both", expand=True)
        self.root.update_idletasks()
        x = max(0, (self.root.winfo_screenwidth() - shown.winfo_reqwidth() - 16) // 2)
        y = max(0, (self.root.winfo_screenheight() - shown.winfo_reqheight() - 80) // 2)
        self.root.geometry(f"+{x}+{y}")

    def write(self, text):
        if self.in_game:
            self.game_status.configure(text=" ".join(text.split()))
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
            detail = ("Apri Steam e premi «Avvia host» anche se poi scegli «Continua» a mano. "
                      "Il monitor riavvia BL2 solo dopo un arresto anomalo riconosciuto.")
        self.title.configure(text=title)
        self.detail.configure(text=detail)
        self.path.configure(text=self.info.get("path") or "Percorso Steam da verificare")
        self.badge.configure(text="Monitor attivo" if watching else "Monitor fermo", fg=GREEN if watching else DIM)
        self.primary.configure(text=action, state="normal" if active else "disabled",
                               bg=GOLD if active else SOFT, fg=BG if active else TEXT)
        self.verify.configure(state="normal" if idle else "disabled")
        if self.window:
            available = watching and active
            self.game_button.configure(state="normal" if available else "disabled",
                                       fg=GOLD if available else DIM)
            self.game_status.configure(text=detail or title)
        if self.bound:
            self.character.configure(text="Personaggio abbinato")
            self.guide.configure(text="Scegli Solo amici online o Pubblica online.\n"
                                 "Puoi cambiare difficoltà e livello OP in BL2.\n"
                                 "Per cambiare personaggio, chiudi BL2\n"
                                 "e premi «Rimuovi abbinamento».")
            enabled = idle and self.info.get("path") and not self.info.get("busy")
            caption = "Rimuovi abbinamento"
        else:
            self.character.configure(text="Prima configurazione")
            self.guide.configure(text="1. Avvia l’host e resta al menu principale.\n"
                                 "2. Scegli un personaggio salvato in BL2.\n"
                                 "3. Scegli Solo amici online o Pubblica online.\n"
                                 "4. Torna qui e conferma il personaggio.")
            enabled = watching and active and self.pid and self.candidate and self.bound is False
            caption = "Abbina personaggio"
        self.pair.configure(text=caption, state="normal" if enabled else "disabled")

    def start(self, job):
        if self.job or self.closing:
            return
        self.job, self.stop = job, Event()
        self.render()
        if job == "watch":
            if self.window:
                self.starting_preview = True
                self.page(True)
            else:
                self.write("Spazio insufficiente per la scheda Gioco. BL2 si apre in una finestra separata.")
        Thread(target=_run, args=(job, self.info, self.stop, self.link, self.events, self.window),
               daemon=False).start()

    def poll(self, *, refresh=True):
        self.next_poll = monotonic() + 1
        try:
            bound = self.link.bound()
            message = self.link.status() if self.pid else ""
            candidate = self.link.selection() if self.pid and not bound else ""
        except (ValueError, OSError) as exc:
            bound, candidate = None, ""
            message = str(exc) if isinstance(exc, ValueError) else _INVALID
        if self.pid and self.job == "watch" and not self.stop.is_set():
            self.telegram.observe("status", message)
        # Keep diagnostics independent of pairing, gameplay and Telegram.
        try:
            self.performance_panel.update(*self.performance.poll(
                self.pid, self.link.metrics if self.pid and bound is not None else None))
        except Exception:
            if not getattr(self,"_performance_error",False):
                self._performance_error = True
                self.write("Prestazioni non disponibili. Il monitor continua a funzionare.")
        if not refresh and (bound, message, candidate) == (self.bound, self.message, self.candidate):
            return
        if message and message != self.message:
            self.write(message)
        self.bound, self.message, self.candidate = bound, message, candidate
        self.render()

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
            elif kind == "session":
                self.pid = value
                if self.dock:
                    if value and not self.stop.is_set() and not self.closing:
                        self.dock.start(value)
                    else:
                        self.dock.stop()
                self.poll()
            elif kind == "done":
                if self.job == "watch":
                    self.telegram.observe("stop")
                    if self.dock:
                        self.dock.stop()
                    self.page(False)
                self.info, self.job, self.pid = value, "", None
                if self.closing:
                    self.root.destroy()
                    return
                self.poll()
        if self.job == "watch" and monotonic() >= self.next_poll:
            self.poll(refresh=False)
        if self.dock:
            self.dock.poll()
        self.root.after(100, self.receive)

    def confirm(self, title, text):
        return messagebox.askokcancel(title, text, parent=self.root, default="cancel")

    def action(self):
        if self.job == "watch":
            self.telegram.observe("stop")
            self.stop.set()
            if self.dock:
                self.dock.stop()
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
        if self.dock:
            self.dock.stop()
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
    if args:
        raise SystemExit("Avvia senza opzioni o usa --check per la verifica.")
    if os.name == "nt":
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except OSError:
            pass
    root = tk.Tk()
    server = Server(root, need_vc)
    root.mainloop()
    if server.request_vc:
        raise SystemExit(73)


if __name__ == "__main__":
    main()
