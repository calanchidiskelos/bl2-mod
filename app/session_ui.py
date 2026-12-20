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


class SessionPanel:
    def init_session(self):
        self.steam_event = None
        self.offline_info = "Verifica in corso…"
        self.offline_result = ""
        self.can_offline = False
        self.offline_pending = False
        self.escape_info = "Verifica in corso…"
        self.can_escape = False
        self.escaping = False
        self.closing = False
        self.stop_escape = threading.Event()
        self.escape_events = queue.Queue()
        self.root.protocol("WM_DELETE_WINDOW", self.exit_app)

    def exit_app(self):
        if self.escaping:
            self.closing = True
            self.stop_escape.set()
        elif not self.confirming:
            self.root.destroy()

    @staticmethod
    def read_network(steam):
        """Read the Steam log and BL2 pause state without triggering a command."""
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

    def _offline_ready(self):
        return bool(self.page == 5 and self.can_offline and self.steam.get("pid")
                    and self.steam.get("folder") and not self.confirming
                    and not self.escaping and not self.offline_pending)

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
            return
        self.escaping = self.offline_pending = True
        self.can_offline = False
        self.stop_escape.clear()
        self.offline_info = "Torna al gioco con Alt+Tab entro 20 secondi. Poi attendi senza toccare i comandi."
        self.offline_result = ""
        self.notice = ""
        self.add(title + " · Operazione avviata.")
        self.draw()

        def run():
            try:
                msg = bl2_offline.go_offline(folder, pid, self.stop_escape)
                self.escape_events.put(("end", msg))
            except Exception as exc:
                msg = str(exc) if isinstance(exc, deathtrap.PatchError) else "Esito non verificato. Controlla Modalità rete in BL2."
                self.escape_events.put(("error", msg))

        threading.Thread(target=run, daemon=False).start()
        self.after(90, self._watch_escape)

    def session_view(self):
        x, end = 232, self.w - 28
        width = end - x
        self.title("Sessione", "Il passaggio a Offline richiede il menu di pausa. Steam mantiene le sue impostazioni.",
                   "In singolo")
        refresh = self.refresh_now if not (self.escaping or self.confirming or self.busy) else None
        self.button(end-137, 185, 137, "Aggiorna", refresh, "soft", "refresh")

        ready = self._offline_ready()
        self.box(x, 257, width, 70, "#192b29" if ready else TILE, 10, LINE)
        self.oval(x+17, 288, 8, 8, GREEN if ready else GOLD)
        self.txt(x+36, 292, self.offline_info, 14, TEXT, "b", wrap=width-221)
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
        event = self.steam_event
        y += h+49
        self.box(x, y, width, 79, TILE, 10, LINE)
        icon(self, "logs", x+16, y+16, DIM, .9)
        self.txt(x+47, y+24, event.title if event else "Cronologia Steam non disponibile",
                 15, TEXT, "b", limit=width-61)
        self.txt(x+47, y+52, event.detail if event else "Nessun evento di connessione leggibile.",
                 13, DIM, limit=width-61)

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

    def request_escape(self, ghost):
        if self.confirming or self.escaping or not self.can_escape:
            return
        pid = self.steam.get("pid")
        folder = self.steam.get("folder")
        if not pid or not folder:
            return
        action = "Noclip breve" if ghost else "Passaggio stretto"
        tip = ("Per 4 secondi il pannello proverà a disattivare il blocco del mondo e a farti volare. "
               "Potresti attraversare il pavimento. Guarda in alto e verso uno spazio libero." if ghost else
               "Per 8 secondi il pannello ridurrà il raggio di collisione. "
               "Muoviti verso uno spazio libero e prova a saltare.")
        self.confirming = True
        self.revision += 1
        try:
            confirmed = messagebox.askokcancel(action,tip+"\n\nTorna al gioco entro 20 secondi. "
                "La prova parte quando il gioco è in primo piano. Esci dall’ostacolo prima del ripristino. "
                "Se il movimento resta anomalo, salva ed esci dalla partita.",parent=self.root,default="cancel")
        finally:
            self.confirming = False
        if not confirmed:
            self.poll()
            return
        self.escaping = True
        self.can_escape = False
        self.stop_escape.clear()
        self.escape_info = "Torna al gioco entro 20 secondi per iniziare."
        self.add(action+" in attesa del gioco.")
        self.draw()

        def run():
            end = time.monotonic()+20
            try:
                while not self.stop_escape.is_set() and not solo_bl2.in_foreground(pid):
                    if time.monotonic() >= end:
                        self.escape_events.put(("end","Tempo scaduto. Nessuna modifica."))
                        return
                    self.stop_escape.wait(.1)
                if self.stop_escape.wait(.2):
                    self.escape_events.put(("end","Prova annullata."))
                    return
                self.escape_events.put(("start",action+" in corso. Spostati in una zona libera."))
                fn = solo_bl2.ghost_for_escape if ghost else solo_bl2.narrow_for_escape
                completed = fn(folder,self.stop_escape,pid)
                self.escape_events.put(("end","Sblocco terminato. Collisioni ripristinate."
                                        if completed else "Prova annullata."))
            except Exception as exc:
                msg = str(exc) if isinstance(exc,deathtrap.PatchError) else "Controllo non riuscito. Ricarica la partita se necessario."
                self.escape_events.put(("error",msg))

        threading.Thread(target=run, daemon=False).start()
        self.after(90,self._watch_escape)

    def _watch_escape(self):
        try:
            stage,msg = self.escape_events.get_nowait()
        except queue.Empty:
            self.after(90,self._watch_escape)
            return
        if self.offline_pending:
            self.offline_result = msg
            self.offline_info = "Verifica in corso…"
            self.offline_pending = False
            self.keyboard = None
            self.escaping = False
            self.add(msg)
            if self.closing:
                self.root.destroy()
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
        if stage == "error":
            messagebox.showwarning("Sblocco",msg,parent=self.root)
        if self.closing:
            self.root.destroy()
            return
        self.tell(msg)
        self.poll()

    def escape_view(self,guide=False):
        x,end = 232,self.w-28
        self.title("Sblocco","Solo in singolo. Dopo la conferma torna subito al gioco e muoviti verso uno spazio libero.","Sperimentale")
        self.button(end-132,186,132,"Controlli" if guide else "Guida",
                    lambda:self.nav(6 if guide else 7),"soft","back" if guide else "info")
        if guide:
            self.txt(x,277,"Come uscire da un ostacolo",19,TEXT,"b")
            lines=(
                "1. Se puoi muovere la visuale, orientala prima di tornare al pannello. Cerca una direzione libera.",
                "2. Prova prima Passaggio stretto. Se non basta usa Noclip breve, guardando verso l’alto per non scendere sotto la mappa.",
                "3. Dopo la conferma torna al gioco entro 20 secondi. Il timer parte al ritorno. Allontanati dall’ostacolo prima dello scadere.",
                "4. Se cambi finestra o chiudi il pannello, la mod tenta subito il ripristino. Non terminare forzatamente il programma.",
                "5. Se rimani bloccato o il movimento è anomalo, salva ed esci dal gioco e ricarica. I nemici possono ricomparire.")
            for i,line in enumerate(lines):
                self.txt(x,313+i*63,line,14,DIM,"","nw",wrap=end-x-12)
            return
        self.box(x,257,end-x,47,TILE,10,LINE)
        self.oval(x+16,277,8,8,"#61d5b1" if self.can_escape else GOLD)
        self.txt(x+36,280,self.escape_info or "Verifica in corso…",14,TEXT,"b",limit=end-x-230)
        if self.escaping:
            self.button(end-133,264,122,"Interrompi",self.stop_escape.set,"soft",h=32)
        h = min(142, (self.h-385)//2)
        options = (("shield","Passaggio stretto","8 secondi",
                    "Riduce il raggio laterale da 42 a 2 se il personaggio usa le dimensioni standard. Conserva il pavimento."),
                   ("flight","Noclip breve","4 secondi",
                    "Prova ad attraversare la geometria in volo. Punta verso l’alto. Puoi cadere sotto la mappa."))
        for i,(art,name,duration,helptext) in enumerate(options):
            y=321+i*(h+12)
            self.box(x,y,end-x,h,TILE,11,LINE)
            self.box(x+16,y+18,44,44,"#393022",9)
            icon(self,art,x+27,y+29,GOLD)
            self.txt(x+76,y+29,name,18,TEXT,"b")
            self.tag(x+87+self.size(name,18,"b"),y+29,duration,"grey")
            self.txt(x+76,y+52,helptext,14,DIM,"","nw",wrap=end-x-247)
            fn=(lambda i=i:self.request_escape(bool(i))) if self.can_escape and not self.escaping else None
            self.button(end-144,y+h/2-19,123,"Attiva",fn,"primary" if i==0 else "soft",h=38)
        self.txt(x,321+2*(h+12)+10,"Cambiando finestra interrompi la prova. Il pannello tenta il ripristino automatico.",13,DIM,limit=end-x)
