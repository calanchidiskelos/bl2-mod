"""Explicit, user-triggered actions for local BL2 sessions."""
from tkinter import messagebox
import queue
import threading
import time
import deathtrap
import solo_bl2
import steam_events
import bl2_offline
import offline_component
from art import TILE, LINE, TEXT, DIM, GOLD, GREEN, icon


class SessionPanel:
    def init_session(self):
        self.steam_event = None
        self.offline_mode = "direct"
        self.offline_component = None
        self.creating_component = False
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
    def read_network(steam, mode):
        """Only run in the background polling thread while Sessione is open."""
        try:
            event = steam_events.recent()
        except (OSError, ValueError):
            event = None
        try:
            if mode == "direct":
                component = offline_component.inspect(steam)
                return event, component.title, component.ready and bool(steam.get("pid")), component
            status, ready = bl2_offline.inspect(steam)
        except deathtrap.PatchError as exc:
            status, ready = str(exc), False
        except Exception:
            status, ready = "Sessione non verificata. Riprova con F5.", False
        return event, status, ready, None

    def choose_offline_mode(self, mode):
        if self.confirming or self.escaping or self.offline_mode == mode:
            return
        self.offline_mode = mode
        self.offline_result = ""
        self.nav(5)

    def request_offline(self, create=False):
        if self.page != 5 or self.confirming or self.escaping:
            return
        pid, folder = self.steam.get("pid"), self.steam.get("folder")
        direct = self.offline_mode == "direct"
        component = self.offline_component
        if not folder:
            return
        if create:
            if not direct or not component or not component.can_create:
                return
            title = "Crea componente"
            question = ("Creare il file mancante nella cartella Steam verificata di Borderlands 2?\n\n"
                        "sdk_mods/bl2_mod_offline.sdkmod\n\n"
                        "Il pannello crea solo questo file, senza scaricare nulla o sovrascrivere file "
                        "esistenti. Serve PythonSDK, che il pannello non installa.")
            wait = "Creazione del componente locale in corso…"
        elif not pid or not self.can_offline:
            return
        elif direct:
            if not component or not component.ready:
                return
            title = "Passa offline senza menu"
            question = ("Vuoi chiedere al componente di passare a Offline in Borderlands 2? "
                        "Prova solo se sei da solo.\n\n"
                        "Puoi restare nel pannello. Se «Creazione sessione online» è bloccata, "
                        "il gioco potrebbe non rispondere alla richiesta.")
            wait = "Richiesta al componente in corso…"
        else:
            title = "Passa offline con il menu"
            question = ("Sei da solo e hai lasciato il gioco in pausa oppure su Modalità rete? "
                        "Serve una finestra di gioco in formato 16:9.\n\n"
                        "Dopo la conferma torna al gioco con Alt+Tab entro 20 secondi. "
                        "Per qualche secondo non toccare mouse, tastiera o controller.\n\n"
                        "Se sei in pausa, il pannello premerà N per aprire Modalità rete. "
                        "Vuoi verificare la selezione e passare a Offline solo in Borderlands 2?")
            wait = "Torna al gioco con Alt+Tab entro 20 secondi. Poi attendi senza toccare i comandi."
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
        self.creating_component = create
        self.can_offline = False
        self.offline_component = None
        self.stop_escape.clear()
        self.offline_info = wait
        self.offline_result = ""
        self.notice = ""
        self.add(title + " · Operazione avviata.")
        self.draw()

        def run():
            try:
                if create:
                    msg = offline_component.prepare(folder)
                elif direct:
                    msg = offline_component.request(folder, pid, self.stop_escape)
                else:
                    msg = bl2_offline.go_offline(folder, pid, self.stop_escape)
                self.escape_events.put(("end", msg))
            except Exception as exc:
                msg = str(exc) if isinstance(exc, deathtrap.PatchError) else title + " · Esito non verificato."
                self.escape_events.put(("error", msg))

        threading.Thread(target=run, daemon=False).start()
        self.after(90, self._watch_escape)

    def session_view(self):
        x, end = 232, self.w - 28
        width = end - x
        direct = self.offline_mode == "direct"
        component = self.offline_component
        idle = not (self.escaping or self.confirming)
        intro = ("Se «Creazione sessione online» si blocca, prova a passare offline senza aprire il menu."
                 if direct else "Il menu di pausa deve rispondere. Il pannello seleziona Offline attraverso Modalità rete.")
        self.title("Sessione", intro, "In singolo")
        self.box(end-393, 182, 244, 42, TILE, 10, LINE)
        for mode, label, left, size in (("direct", "Senza menu", end-389, 122),
                                        ("menu", "Con menu", end-266, 113)):
            active = mode == self.offline_mode
            if active:
                self.box(left, 186, size, 34, "#423722", 8)
            self.txt(left+size/2, 203, label, 14, GOLD if active else DIM, "b", "center")
            if idle:
                self.hot(left, 186, size, 34, lambda mode=mode: self.choose_offline_mode(mode))
        refresh = self.refresh_now if idle and not self.busy else None
        self.button(end-137, 185, 137, "Aggiorna", refresh, "soft", "refresh")

        ready = self.can_offline and idle and (not direct or (component and component.ready))
        height = 94 if direct else 69
        mid = 257 + height/2
        self.box(x, 257, width, height, "#192b29" if ready else TILE, 10, LINE)
        self.oval(x+17, mid-4, 8, 8, GREEN if ready else GOLD)
        if direct and component:
            self.txt(x+36, 280, self.offline_info, 15, TEXT, "b", limit=width-221)
            self.txt(x+36, 296, component.detail, 13, DIM, anchor="nw", wrap=width-221)
        else:
            self.txt(x+36, mid, self.offline_info, 14, TEXT, "b", wrap=width-221)
        if self.offline_pending and not self.creating_component:
            self.button(end-165, mid-19, 148, "Annulla attesa" if direct else "Annulla",
                        self.stop_escape.set, h=38)
        else:
            self.button(end-165, mid-19, 148, "Passa offline", self.request_offline if ready else None,
                        "primary", h=38)

        gap = max(0, min(18, (self.h-650)//5))
        y = 270 + height + gap
        h = 237 - height + 3*gap
        self.box(x, y, width, h, TILE, 11, LINE)
        if direct:
            label = "Componente locale" + ("  ·  Automazione attiva" if self.auto_files else "")
            self.txt(x+18, y+28, label, 17, TEXT, "b")
            create = idle and component and component.can_create and self.steam.get("folder")
            self.button(end-183, y+11, 166, "Crea componente",
                        (lambda: self.request_offline(create=True)) if create else None, "soft", "save")
            self.txt(x+18, y+60+gap, "sdk_mods/bl2_mod_offline.sdkmod", 14, GOLD, "m")
            self.txt(x+18, y+85+gap, "BL2 Mod crea solo i file mancanti. Se hai PythonSDK 3.8 in locale, "
                     "metti willow2-sdk.zip in componenti e attiva l’automazione in Impostazioni.",
                     14, DIM, anchor="nw", wrap=width-36)
            note = "Tentativo sperimentale. La sessione potrebbe restare bloccata. Steam mantiene le sue impostazioni."
        else:
            self.menu_steps(x, end, y, gap)
            note = "Se «Creazione sessione online» blocca il menu, questa modalità non può annullare l’attesa."
        self.txt(x, y+h+24, self.offline_result or note, 13, GOLD if self.offline_result else DIM, wrap=width)
        event = self.steam_event
        y += h+49
        self.box(x, y, width, 79, TILE, 10, LINE)
        icon(self, "logs", x+16, y+16, DIM, .9)
        self.txt(x+47, y+24, event.title if event else "Cronologia Steam non disponibile", 15, TEXT, "b")
        self.txt(x+47, y+52, event.detail if event else "Nessun evento di connessione leggibile.",
                 13, DIM, limit=width-61)

    def menu_steps(self, x, end, y, gap):
        self.txt(x+18, y+25, "Preparazione", 17, TEXT, "b")
        self.tag(end-18, y+25, "Solo 16:9  ·  es. 1600 × 900", "grey", True)
        steps = (
            "Se sei da solo, premi Esc. Resta in pausa o apri Modalità rete con N.",
            "Torna qui con Alt+Tab e conferma Passa offline. Se Offline è già spuntato, il pannello lo segnala.",
            "Torna al gioco con Alt+Tab entro 20 secondi. Per qualche secondo non toccare i comandi.",
        )
        for i, step in enumerate(steps):
            mid = y+57+i*(41+gap)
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
        question = ("Le modifiche valgono dalla prossima evocazione in singolo. "
                    "Ripristina ×1 o riavvia il gioco prima di giocare con altri." if live else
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
                msg = "Valori riletti in memoria. Evoca di nuovo Deathtrap."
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
            self.creating_component = False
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
                    lambda:self.nav(0 if guide else 1),"soft","back" if guide else "info")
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
