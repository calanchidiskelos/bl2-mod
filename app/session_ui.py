"""Explicit, user-triggered actions for the two local BL2 panels."""
from tkinter import messagebox
import queue
import threading
import time
import deathtrap
import solo_bl2
from art import TILE, LINE, TEXT, DIM, GOLD, icon


class SessionPanel:
    def init_session(self):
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
