"""Explicit, user-triggered actions for local BL2 sessions."""
from tkinter import messagebox
import queue
import threading
import time
import deathtrap
import solo_bl2
import steam_events
import bl2_offline
from art import TILE, LINE, TEXT, DIM, GOLD, GREEN, icon


_GUEST_NOTICE = "Solo l’host può avviare il cambio di mappa per la squadra."
_STOP_MISSIONS = "Disattiva l’accettazione delle missioni prima di cambiare mappa."


def _destination(ticket):
    label = getattr(ticket, "label", None)
    return label.strip() if isinstance(label, str) and label.isprintable() else ""


def _wait_for_game(pid, stop):
    """Only the wait for the game's initial focus has a deadline."""
    end = time.monotonic()+20
    while not stop.is_set():
        if time.monotonic() >= end:
            return "Tempo scaduto. Nessuna modifica."
        if solo_bl2.in_foreground(pid):
            return "Prova annullata." if stop.wait(.2) else ""
        stop.wait(.1)
    return "Prova annullata."


class SessionPanel:
    def init_session(self):
        self.steam_event = None
        self.offline_info = "Verifica in corso…"
        self.offline_result = ""
        self.can_offline = False
        self.offline_pending = False
        self.exit_pending = False
        self.exit_result = ""
        self.exit_key_pid = None
        self.exit_key_pending = False
        self.escape_info = "Verifica in corso…"
        self.can_escape = False
        self.escaping = False
        self.closing = False
        self.stop_escape = threading.Event()
        self.escape_events = queue.Queue()
        self.ghost_active = self.ghost_pending = False
        self.stop_ghost = threading.Event()
        self.ghost_events = queue.Queue()
        self.ghost_worker = None
        self.ghost_result = ""
        self.ghost_error = False
        self._session_destroyed = False
        self.root.protocol("WM_DELETE_WINDOW", self.exit_app)

    def exit_app(self):
        if self.confirming:
            return
        self.closing = True
        self.stop_ghost.set()
        if self.escaping:
            self.stop_escape.set()
        self._close_after_workers()

    def _close_after_workers(self):
        if (self.closing and not self._session_destroyed and not self.escaping
                and not self.ghost_active and not self.ghost_pending
                and not getattr(self,"action_pending",False)):
            self._session_destroyed = True
            self.root.destroy()

    @staticmethod
    def read_network(steam):
        """Only inspect the action applicable to the current session."""
        if steam.get("role") == "guest":
            return None, _GUEST_NOTICE, False
        if steam.get("role") == "host":
            try:
                import party_exit
                status, ticket = party_exit.inspect(steam)
                return ticket, status, bool(_destination(ticket))
            except deathtrap.PatchError as exc:
                return None, str(exc), False
            except Exception:
                return None, "Uscita non verificata. Mira all’uscita e premi F5.", False
        try:
            event = steam_events.recent()
        except (OSError, ValueError):
            event = None
        try:
            status, ready = bl2_offline.inspect(steam)
        except deathtrap.PatchError as exc:
            status, ready = str(exc), False
        except Exception:
            status, ready = "Sessione non verificata. Riprova con F5.", False
        return event, status, ready

    def _network_ready(self):
        return bool(self.page == 5 and self.can_offline and self.steam.get("pid")
                    and self.steam.get("folder") and not self.confirming
                    and not self.escaping and not self.offline_pending and not self.exit_pending
                    and not self.closing and not getattr(self,"action_pending",False))

    def _offline_ready(self):
        return (self._network_ready() and self.steam.get("role","solo") == "solo"
                and (self.steam_event is None or isinstance(self.steam_event,steam_events.Event)))

    def _exit_ready(self, ticket):
        return (self._network_ready() and self.steam.get("role") == "host"
                and not self.busy and ticket is self.steam_event and bool(_destination(ticket))
                and not self.engine.missions_active)

    def _key_host(self):
        steam = self.steam
        return (steam.get("role")=="host" and steam.get("status")=="running"
                and steam.get("build")=="9218157" and steam.get("folder")
                and type(steam.get("pid")) is int and steam["pid"]>0
                and not (self.escaping or self.confirming or self.closing or self.action_pending
                         or self.exit_pending or self.offline_pending or self.engine.missions_active))

    def toggle_exit_key(self):
        if self.page!=5 or self.escaping or self.confirming or self.closing:
            return
        if self.exit_key_pid is not None:
            self.exit_key_pid = None
            self.add("Spostamento con E disattivato.")
            self.draw()
            return
        if not self._key_host():
            return
        steam = self.steam.copy()
        confirmed = self._confirm_network("Spostamento con E",
            "Attivare E per le uscite di questa partita come host?\n\n"
            "Accordati con i compagni. Puoi interrompere le loro operazioni nei menu. "
            "Premi e rilascia E una volta su [E] Spostamento. Se un compagno è in un menu "
            "e il viaggio non parte, BL2 Mod ignorerà temporaneamente il segnale sul PC dell’host "
            "e riproverà una sola volta sulla stessa uscita, senza altre conferme.\n\n"
            "Restano attivi i controlli su scambi, salvataggi e duelli. "
            "Puoi disattivare la scorciatoia in Sessione.")
        if confirmed and self.page==5 and self._key_host() and self.steam==steam:
            self.exit_key_pid = steam["pid"]
            self.add("Spostamento con E attivo per l’host.")
            self.draw()
            self.poll()

    def request_exit_key(self):
        if not self._key_host() or self.exit_key_pid!=self.steam["pid"]:
            return
        pressed_at = time.monotonic()
        steam = self.steam.copy()
        self.escaping = self.exit_pending = self.exit_key_pending = True
        self.stop_escape.clear()

        def attempt():
            import party_exit
            return party_exit.attempt_key(steam,self.stop_escape,pressed_at)

        # Do not log, redraw or clear the previous result for ordinary uses of E.
        self._launch_network(attempt,party=True)

    def request_offline(self):
        if not self._offline_ready():
            return
        pid, folder = self.steam["pid"], self.steam["folder"]
        title = "Passa offline in Borderlands 2"
        question = ("Hai lasciato la partita in singolo in pausa o su Modalità rete? "
                    "Serve una finestra di gioco in formato 16:9.\n\n"
                    "Dopo la conferma torna al gioco con Alt+Tab entro 20 secondi. "
                    "Attendi qualche secondo senza usare mouse, tastiera o controller.\n\n"
                    "Il pannello aprirà Modalità rete con N se necessario e selezionerà Offline. "
                    "Steam manterrà le sue impostazioni. Vuoi procedere?")
        if self._confirm_network(title, question):
            self._start_network(title, "Torna al gioco con Alt+Tab entro 20 secondi. Poi attendi senza toccare i comandi.",
                                lambda: bl2_offline.go_offline(folder, pid, self.stop_escape))

    def request_map_change(self, ticket):
        if not self._exit_ready(ticket):
            return
        steam = self.steam.copy()
        title = "Cambia mappa"
        question = (f"Portare tutta la squadra a «{_destination(ticket)}»?\n\n"
                    "Accordati prima con i compagni. Sul PC dell’host la mod ignora temporaneamente "
                    "il segnale dei loro menu aperti. Il viaggio può interrompere le loro operazioni.\n\n"
                    "Restano attivi i controlli su scambi, salvataggi, caricamenti, duelli e accesso ai DLC.\n\n"
                    "Torna a BL2 con Alt+Tab entro 15 secondi e continua a mirare all’uscita. "
                    "Il pannello proverà a premere E una sola volta. "
                    "Tieni BL2 in primo piano fino al caricamento. Confermi?")
        if not self._confirm_network(title, question):
            return
        if not self._exit_ready(ticket) or steam != self.steam:
            self.can_offline = False
            self.draw()
            self.poll()
            return

        def attempt():
            import party_exit
            return party_exit.attempt(steam, ticket, self.stop_escape)

        self._start_network(title, "Alt+Tab entro 15 secondi. Mira senza premere E e resta in gioco fino al caricamento.",
                            attempt, party=True)

    def _confirm_network(self, title, question):
        self.confirming = True
        self.keyboard = None
        self.revision += 1
        self.draw()
        try:
            confirmed = messagebox.askokcancel(title, question, parent=self.root, default="cancel")
        finally:
            self.confirming = False
        if not confirmed:
            self.draw()
            self.poll()
        return confirmed

    def _start_network(self, title, info, operation, *, party=False):
        self.escaping = True
        self.exit_pending, self.offline_pending = party, not party
        self.can_offline = False
        self.stop_escape.clear()
        self.offline_info = info
        if party:
            self.exit_result = ""
        else:
            self.offline_result = ""
        self.notice = ""
        self.add(title + " · Operazione avviata.")
        self.draw()
        self._launch_network(operation,party=party)

    def _launch_network(self, operation, *, party):
        def run():
            try:
                msg = operation()
                self.escape_events.put(("end", msg))
            except Exception as exc:
                fallback = ("Cambio mappa non confermato. Controlla il gioco." if party else
                            "Esito non verificato. Controlla Modalità rete in BL2.")
                msg = str(exc) if isinstance(exc, deathtrap.PatchError) else fallback
                self.escape_events.put(("error", msg))

        threading.Thread(target=run, daemon=False).start()
        self.after(90, self._watch_escape)

    def session_view(self):
        x, end = 232, self.w - 28
        width = end - x
        if self.exit_pending or self.steam.get("role") == "host":
            return self._party_exit_view(x, end)
        if self.steam.get("role") == "guest":
            self.title("Sessione", "Cooperativa", "Ospite")
            self.box(x, 257, width, 70, TILE, 10, LINE)
            self.txt(x+18, 292, _GUEST_NOTICE, 15, TEXT, "b", wrap=width-36)
            return
        self.title("Sessione", "Il passaggio a Offline richiede il menu di pausa. Steam mantiene le sue impostazioni.",
                   "In singolo")
        refresh = self.refresh_now if not (self.escaping or self.confirming or self.busy) else None
        self.button(end-137, 185, 137, "Aggiorna", refresh, "soft", "refresh")

        ready = self._offline_ready()
        self.box(x, 257, width, 70, "#192b29" if ready else TILE, 10, LINE)
        self.oval(x+17, 288, 8, 8, GREEN if ready else GOLD)
        status = "Verifica in corso…" if _destination(self.steam_event) else self.offline_info
        self.txt(x+36, 292, status, 14, TEXT, "b", wrap=width-221)
        if self.offline_pending:
            self.button(end-165, 273, 148, "Annulla", self.stop_escape.set, h=38)
        else:
            self.button(end-165, 273, 148, "Passa offline", self.request_offline if ready else None,
                        "primary", h=38)

        gap = max(0, min(35, (self.h-650)//4))
        y = 340 + gap
        h = 168 + 3*gap
        self.box(x, y, width, h, TILE, 11, LINE)
        self.menu_steps(x, end, y, gap)
        note = "Se «Creazione sessione online» blocca il menu, il pannello non può interrompere l’attesa."
        result = "Ultimo tentativo · " + self.offline_result if self.offline_result else note
        self.txt(x, y+h+24, result, 13, GOLD if self.offline_result else DIM, wrap=width)
        event = self.steam_event if isinstance(self.steam_event, steam_events.Event) else None
        y += h+49
        self.box(x, y, width, 79, TILE, 10, LINE)
        icon(self, "logs", x+16, y+16, DIM, .9)
        self.txt(x+47, y+24, event.title if event else "Cronologia Steam non disponibile",
                 15, TEXT, "b", limit=width-61)
        self.txt(x+47, y+52, event.detail if event else "Nessun evento di connessione leggibile.",
                 13, DIM, limit=width-61)

    def _party_exit_view(self, x, end):
        width = end-x
        self.title("Sessione", "Mira a un’uscita per cambiare mappa con tutta la squadra.", "Host")
        refresh = self.refresh_now if not (self.escaping or self.confirming or self.busy) else None
        self.button(end-137, 185, 137, "Aggiorna", refresh, "soft", "refresh")
        ticket = self.steam_event
        ready = self._exit_ready(ticket)
        label = _destination(ticket)
        status = "Verifica in corso…" if isinstance(ticket,steam_events.Event) else self.offline_info
        if self.engine.missions_active:
            status = _STOP_MISSIONS
        status = status.removeprefix(f"Verso {label} · ")
        self.box(x, 257, width, 93, "#192b29" if ready else TILE, 10, LINE)
        self.oval(x+17, 279, 8, 8, GREEN if ready else GOLD)
        self.txt(x+36, 283, label or "Uscita della mappa", 17, TEXT, "b", limit=width-222)
        self.txt(x+36, 320, status, 14, DIM, wrap=width-222)
        if self.exit_pending:
            self.button(end-165, 284, 148, "Annulla", self.stop_escape.set, h=38)
        else:
            callback = (lambda: self.request_map_change(ticket)) if ready else None
            self.button(end-165, 284, 148, "Cambia mappa", callback, "primary", h=38)

        gap = max(0, min(32, (self.h-650)//4))
        y = 363+gap
        self.box(x, y, width, 169+3*gap, TILE, 11, LINE)
        enabled = self.exit_key_pid is not None and self.exit_key_pid==self.steam.get("pid")
        self.txt(x+18, y+25, "Spostamento con E", 17, TEXT, "b")
        self.txt(end-85, y+25, "Attivo" if enabled else "Disattivato", 14, GREEN if enabled else DIM, "b", "e")
        can_toggle = (enabled or self._key_host()) and not (self.escaping or self.confirming or self.closing)
        self.switch(end-63,y+25,enabled,self.toggle_exit_key if can_toggle else None)
        if enabled:
            steps = (
                "Accordati con i compagni. Nascondi il pannello con F8 e mira a [E] Spostamento.",
                "Premi e rilascia E una volta. Se un menu blocca il viaggio, la mod riprova sulla stessa uscita.",
                "Mantieni la mira e resta in gioco fino al caricamento. Può apparire un primo avviso di annullamento.",
            )
        else:
            steps = (
                "Attiva l’interruttore per viaggiare con E, oppure mira a un’uscita e premi Aggiorna.",
                "Accordati con i compagni. Il viaggio può interrompere le operazioni nei loro menu.",
                "Con Cambia mappa, conferma e torna con Alt+Tab entro 15 secondi. Resta in gioco fino al caricamento.",
            )
        for i, step in enumerate(steps):
            mid = y+60+gap//2+i*(43+gap)
            self.oval(x+18, mid-12, 24, 24, "#393022")
            self.txt(x+30, mid, str(i+1), 13, GOLD, "b", "center")
            self.txt(x+55, mid, step, 14, DIM, wrap=width-72)
        y += 182+3*gap
        self.box(x, y, width, 82, TILE, 10, LINE)
        self.txt(x+18, y+21, "Ultimo tentativo" if self.exit_result else "Controlli del gioco", 14, TEXT, "b")
        self.txt(x+18, y+53, self.exit_result or
                 "Attendi la fine di scambi, salvataggi, caricamenti e duelli. Restano i requisiti dei DLC.",
                 14, GOLD if self.exit_result else DIM, wrap=width-36)

    def menu_steps(self, x, end, y, gap):
        self.txt(x+18, y+25, "Come passare offline", 17, TEXT, "b")
        self.tag(end-18, y+25, "16:9  ·  da 1280 × 720", "grey", True)
        steps = (
            "Premi Esc in una partita in singolo. Resta in pausa o apri Modalità rete con N.",
            "Torna qui con Alt+Tab. Se necessario premi Aggiorna, poi scegli Passa offline e conferma.",
            "Torna al gioco entro 20 secondi con Alt+Tab. Attendi che il pannello verifichi la spunta.",
        )
        for i, step in enumerate(steps):
            mid = y+57+gap//2+i*(41+gap)
            self.oval(x+18, mid-12, 24, 24, "#393022")
            self.txt(x+30, mid, str(i+1), 13, GOLD, "b", "center")
            self.txt(x+55, mid, step, 14, DIM, wrap=end-x-72)

    def request_tuning(self, mode, choice, state):
        if self.confirming or self.escaping or not state or not state.compatible:
            return
        live = mode == "live"
        folder = self.steam.get("folder")
        if not folder:
            return
        self.confirming = True
        self.revision += 1
        question = ("Le modifiche valgono dalla prossima evocazione di Gaige nella tua partita. "
                    "Da host modifichi la classe del robot per la squadra. "
                    "Ripristina ×1 o riavvia il gioco prima di entrare come ospite." if live else
                    "La modifica riguarda il pacchetto di Gaige su questo PC. "
                    "La copia originale resta in %LOCALAPPDATA%\\BL2 Mod\\Backup.")
        title = "Ripristina Deathtrap" if choice == deathtrap.DEFAULT else "Applica a Deathtrap"
        try:
            if not messagebox.askokcancel(title, choice.label()+"\n\n"+question+
                "\n\nModalità sperimentale. Confermi?", parent=self.root, default="cancel"):
                return
            if live:
                updated = solo_bl2.apply_robot(folder,choice,state.digest)
                self.update_live(updated)
                msg = "Valori riletti in memoria. Vale la prossima evocazione di Deathtrap."
            else:
                updated = deathtrap.apply(folder,choice,state.digest)
                self.update_robot(updated)
                self.update_live(None)
                msg = "File originale ripristinato." if choice == deathtrap.DEFAULT else "Pacchetto modificato e verificato."
            self.tuning = choice
            self.add(("In partita" if live else "Su file")+"   ·   "+choice.label())
            self.tell(msg)
        except Exception as exc:
            text = str(exc) if isinstance(exc,deathtrap.PatchError) else (
                "Operazione non confermata. Controlla l’accesso e aggiorna il pannello.")
            self.add(text)
            messagebox.showwarning("Deathtrap",text,parent=self.root)
        finally:
            self.confirming = False
            self.poll()
            self.draw()

    def _escape_ready(self):
        return (self.page==6 and self.can_escape and self.steam.get("role") in ("solo","host")
                and not (self.ghost_active or self.ghost_pending or self.confirming or self.escaping
                         or self.closing or getattr(self,"action_pending",False)))

    def request_escape(self, ghost):
        if not self._escape_ready():
            return
        pid = self.steam.get("pid")
        folder = self.steam.get("folder")
        if not pid or not folder:
            return
        action = "Noclip" if ghost else "Passaggio stretto"
        tip = ("Potrai volare attraverso gli ostacoli. Rischi di attraversare il pavimento. "
               "Punta verso l’alto e cerca uno spazio libero.\n\n"
               "Noclip resta attivo senza limite di tempo anche se cambi finestra. "
               "Per fermarlo premi F8 e scegli Sblocco → Disattiva." if ghost else
               "Per 8 secondi il pannello ridurrà il raggio di collisione. "
               "Muoviti verso uno spazio libero e prova a saltare.")
        focus = "F8 o Alt+Tab" if ghost else "Alt+Tab"
        self.confirming = True
        self.revision += 1
        try:
            confirmed = messagebox.askokcancel(action,tip+"\n\nLo sblocco riguarda solo il tuo personaggio. "
                f"Torna al gioco con {focus} entro 20 secondi. "
                "La prova parte quando il gioco è in primo piano. Esci dall’ostacolo prima del ripristino. "
                "Se il movimento resta anomalo, salva ed esci dalla partita.",parent=self.root,default="cancel")
        finally:
            self.confirming = False
        if (not confirmed or not self._escape_ready() or self.steam.get("pid")!=pid
                or self.steam.get("folder")!=folder):
            self.poll()
            return
        self.ghost_result,self.ghost_error = "",False
        if ghost:
            self._start_ghost(folder,pid)
            return
        self.escaping = True
        self.can_escape = False
        self.stop_escape.clear()
        self.escape_info = "Torna al gioco con Alt+Tab entro 20 secondi."
        self.add(action+" in attesa del gioco.")
        self.draw()

        def run():
            try:
                cancelled = _wait_for_game(pid,self.stop_escape)
                if cancelled:
                    self.escape_events.put(("end",cancelled))
                    return
                self.escape_events.put(("start",action+" in corso. Spostati in una zona libera."))
                completed = solo_bl2.narrow_for_escape(folder,self.stop_escape,pid)
                self.escape_events.put(("end","Sblocco terminato. Collisioni ripristinate."
                                        if completed else "Prova annullata."))
            except Exception as exc:
                msg = str(exc) if isinstance(exc,deathtrap.PatchError) else "Controllo non riuscito. Ricarica la partita se necessario."
                self.escape_events.put(("error",msg))

        threading.Thread(target=run, daemon=False).start()
        self.after(90,self._watch_escape)

    def _start_ghost(self,folder,pid):
        # A separate worker leaves the regular poll, F8 and other mods live.
        # Each run has its own queue and stop event, including stale UI callbacks.
        self.ghost_pending = True
        self.can_escape = False
        self.stop_ghost = stop = threading.Event()
        self.ghost_events = events = queue.Queue()
        self.add("Noclip in attesa del gioco.")

        def run():
            try:
                cancelled = _wait_for_game(pid,stop)
                if cancelled:
                    events.put(("end",cancelled))
                    return
                completed = solo_bl2.ghost_for_escape(folder,stop,pid,on_active=lambda:
                    events.put(("active","Noclip attivo.")))
                events.put(("end","Noclip disattivato. Collisioni ripristinate."
                            if completed else "Noclip annullato."))
            except Exception as exc:
                error = (str(exc) if isinstance(exc,deathtrap.PatchError) else
                         "Verifica il movimento. Se resta anomalo, ricarica la partita.")
                events.put(("error","Noclip · "+error))

        try:
            self.ghost_worker = threading.Thread(target=run,daemon=False)
            self.ghost_worker.start()
        except RuntimeError:
            self.ghost_worker = None
            self.ghost_pending = False
            self.ghost_error = True
            self.ghost_result = "Impossibile avviare Noclip. Riprova."
            self.add(self.ghost_result)
            self.poll()
        else:
            self.after(90,lambda:self._watch_ghost(events))
        self.draw()

    def _stop_noclip(self,stop):
        if stop is self.stop_ghost and (self.ghost_pending or self.ghost_active):
            stop.set()
            self.draw()

    def _watch_ghost(self,events):
        if events is not self.ghost_events or self.ghost_worker is None:
            return
        try:
            stage,msg = events.get_nowait()
        except queue.Empty:
            self.after(90,lambda:self._watch_ghost(events))
            return
        if stage == "active":
            self.ghost_pending,self.ghost_active = False,True
            self.after(90,lambda:self._watch_ghost(events))
            if not self.closing:
                self.add(msg)
                self.draw()
            return
        # The worker posts its final event after the engine's cleanup. It
        # never calls Tk, so we can join it here without a GUI dependency.
        self.ghost_worker.join()
        self.ghost_worker = None
        self.ghost_pending = self.ghost_active = self.can_escape = False
        self.ghost_result,self.ghost_error = msg,stage == "error"
        self.add(msg)
        if self.closing:
            self._close_after_workers()
            return
        self.tell(msg)
        if self.page in (6,7):
            self.poll()

    def _watch_escape(self):
        try:
            stage,msg = self.escape_events.get_nowait()
        except queue.Empty:
            self.after(90,self._watch_escape)
            return
        if self.offline_pending or self.exit_pending:
            if self.exit_key_pending:
                self.exit_key_pending = False
                if not msg:
                    self.escaping = self.exit_pending = False
                    if self.closing:
                        self._close_after_workers()
                    elif self.page==5:
                        self.draw()
                    return
                self.can_offline = False
                msg = "E · " + msg
            if self.exit_pending:
                self.exit_result = msg
                self.exit_pending = False
                self.steam_event = None
            else:
                self.offline_result = msg
            self.offline_info = "Verifica in corso…"
            self.offline_pending = False
            self.keyboard = None
            self.escaping = False
            self.add(msg)
            if self.closing:
                self._close_after_workers()
                return
            self.draw()
            self.poll()
            return
        self.escape_info = msg
        self.add(msg)
        if stage == "start":
            self.draw()
            self.after(90,self._watch_escape)
            return
        self.escaping = False
        if self.closing:
            self._close_after_workers()
            return
        if stage == "error":
            messagebox.showwarning("Sblocco",msg,parent=self.root)
        self.tell(msg)
        self.poll()

    def escape_view(self,guide=False):
        x,end = 232,self.w-28
        self.title("Sblocco","In singolo o da host, solo sul tuo personaggio. Muoviti verso uno spazio libero.","Sperimentale")
        self.button(end-132,186,132,"Controlli" if guide else "Guida",
                    lambda:self.nav(6 if guide else 7),"soft","back" if guide else "info")
        if guide:
            self.txt(x,277,"Come uscire da un ostacolo",19,TEXT,"b")
            lines=(
                "1. Orienta la visuale verso uno spazio libero. Dopo la conferma torna al gioco entro 20 secondi con Alt+Tab.",
                "2. Passaggio stretto riduce il raggio per 8 secondi. Se cambi finestra la prova si interrompe.",
                "3. Noclip permette di volare senza limiti di tempo. Evita il pavimento e i confini della mappa. Puoi cambiare finestra.",
                "4. In una zona libera premi F8 e scegli Sblocco → Disattiva. Anche la chiusura normale del pannello tenta il ripristino.",
                "5. Se rimani bloccato o il movimento è anomalo, salva ed esci dal gioco e ricarica. I nemici possono ricomparire.")
            for i,line in enumerate(lines):
                self.txt(x,313+i*63,line,14,DIM,"","nw",wrap=end-x-12)
            return
        self.box(x,257,end-x,47,TILE,10,LINE)
        ready = self._escape_ready()
        ghost = self.ghost_active or self.ghost_pending
        info = self.escape_info or "Verifica in corso…"
        if ghost:
            info = ("Ripristino in corso…" if self.stop_ghost.is_set() else
                    "Noclip attivo · Solo sul tuo personaggio." if self.ghost_active else
                    "Noclip in attesa · Torna al gioco con F8 o Alt+Tab entro 20 secondi.")
        self.oval(x+16,277,8,8,GREEN if ready or self.ghost_active else GOLD)
        self.txt(x+36,280,info,14,TEXT,"b",limit=end-x-(52 if ghost else 180))
        if self.escaping and not (self.exit_pending or self.offline_pending):
            self.button(end-133,264,122,"Interrompi",self.stop_escape.set,"soft",h=32)
        h = min(142, (self.h-385)//2)
        options = (("shield","Passaggio stretto","8 secondi",
                    "Riduce il raggio laterale da 42 a 2 se il personaggio usa le dimensioni standard. Conserva il pavimento."),
                   ("flight","Noclip","Senza scadenza",
                    "Vola attraverso gli ostacoli. Punta verso l’alto per evitare il pavimento. Disattiva Noclip in uno spazio libero."))
        for i,(art,name,duration,helptext) in enumerate(options):
            y=321+i*(h+12)
            self.box(x,y,end-x,h,TILE,11,LINE)
            self.box(x+16,y+18,44,44,"#393022",9)
            icon(self,art,x+27,y+29,GOLD)
            self.txt(x+76,y+29,name,18,TEXT,"b")
            self.tag(x+87+self.size(name,18,"b"),y+29,duration,"green" if i and self.ghost_active else "grey")
            self.txt(x+76,y+52,helptext,14,DIM,"","nw",wrap=end-x-247)
            fn=(lambda i=i:self.request_escape(bool(i))) if ready else None
            label = "Attiva"
            if i and ghost:
                label = "Disattiva" if self.ghost_active else "Annulla"
                if not self.stop_ghost.is_set():
                    fn = lambda stop=self.stop_ghost:self._stop_noclip(stop)
            self.button(end-144,y+h/2-19,123,label,fn,"primary" if i==0 or ghost else "soft",h=38)
        tip = "Passaggio stretto si interrompe se cambi finestra. Per fermare Noclip torna qui con F8."
        self.txt(x,321+2*(h+12)+10,self.ghost_result or tip,13,GOLD if self.ghost_error else DIM,limit=end-x)
