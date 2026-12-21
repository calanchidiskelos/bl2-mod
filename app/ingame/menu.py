"""BL2 Mod's in-game dialog model. Only the worker can change a game setting."""
from collections import deque
from dataclasses import dataclass
from functools import partial

from deathtrap import Tuning
from engine import FarmSettings


@dataclass(frozen=True)
class Page:
    title: str
    message: str
    buttons: tuple[str, ...]


_ROLES = {"solo":"In singolo", "host":"Host", "guest":"Ospite"}
_HOST = "Solo l’host con almeno un compagno può usare questa funzione."
_SOLO = "Entra in una mappa a piedi, in singolo o da host."
_GROUP = "La modifica riguarda tutta la squadra."
_FARM = FarmSettings(enemies=3, loot=3, randomize=True, variants=True, collect=True)
_ROBOT = Tuning(100,100,10)
_TRAVEL = (("Obiettivi e zone", {"objective"}), ("Uscite e stazioni", {"exit","fast"}),
           ("Catch-A-Ride", {"ride"}), ("Registrazioni ECHO", {"echo"}))
_HELP = ("bl2 stato   ·   bl2 loot   ·   bl2 registro\n"
         "bl2 farm   ·   bl2 farm on/off   ·   bl2 basta on/off\n"
         "bl2 deathtrap   ·   bl2 teleport   ·   bl2 missioni\n"
         "bl2 sblocco   ·   bl2 sessione   ·   bl2 aiuto")


def _short(text, size=48):
    line = " ".join(text.split())
    return line if len(line)<=size else line[:size-1].rstrip()+"…"


def _flag(on):
    return "ON" if on else "OFF"


class Menu:
    """Zero-based selections. F8 opens home or closes, Esc returns one level."""
    def __init__(self,runtime):
        self.runtime = runtime
        self.state = None
        self._log = deque(maxlen=18)
        self.close()

    def close(self):
        self.visible = self.suspended = False
        self.awaiting = ""
        self._routes = ()
        self._return = self._resume = None
        self.page = None

    def _page(self,title,text,rows,back=None):
        if not 1<=len(rows)<=5:
            raise ValueError("Numero di pulsanti non valido.")
        self.visible = True
        self._routes = tuple(fn for _,fn in rows)
        self._return = back
        self.page = Page(title,text,tuple(name for name,_ in rows))
        return self.page

    def _notice(self,title,text,back):
        return self._page(title,_short(text,260),[("Indietro",back)],back)

    def back(self):
        if self._return and not self.awaiting:
            return self._return()
        return self.close()

    def select(self,i):
        if self.visible and type(i) is int and 0<=i<len(self._routes):
            return self._routes[i]()
        return self.page

    def _request(self,action,value=None,*,then=None,leave=False,back=None):
        if not self.runtime.request(action,value):
            if self.state and self.state.escape:
                return self._escape()
            return self._notice("Operazione in corso","Attendi e riprova.",back or self.home)
        self.close()
        if leave:
            return None
        self.visible = True
        self.awaiting = action
        self._resume = then
        # A BL2 dialog would obscure the open journal, offer or exit prompt.
        self.suspended = action in ("quests","exit")
        if not self.suspended:
            return self._page("BL2 Mod","Operazione in corso…",[("Chiudi",self.close)])

    def refresh(self,reply):
        """Return a replacement page only if the active dialog needs one."""
        old,self.state = self.state,reply
        if reply.message and reply.action!="status" and (
                not self._log or reply.message!=self._log[0]):
            self._log.appendleft(reply.message)
        if not self.visible:
            return None
        if self.awaiting and reply.action==self.awaiting:
            resume = self._resume
            self.close()
            if reply.ok and resume:
                return resume()
            return self._notice("BL2 Mod" if reply.ok else "Operazione non riuscita",
                                reply.message or "Verifica lo stato della partita.",self._main)
        if old and not self.awaiting and self._stamp(old)!=self._stamp(reply):
            # Drop open confirmations if the local player or a toggle changed.
            return self._main()
        return None

    @staticmethod
    def _stamp(s):
        return (s.role,s.character,s.farm,s.gate,s.missions,s.single,s.escape,s.exit_key,s.robot)

    def home(self):
        self.close()
        if self.state and self.state.escape:
            return self._escape()
        return self._request("status",then=self._main)

    def command(self,line):
        """Only explicit aliases are accepted. A command never confirms itself."""
        if (type(line) is not str or len(line)>32 or not line.isascii()
                or not line.isprintable()):
            return None
        handlers = {
            "bl2 stato":self._status, "bl2 aiuto":self._help, "bl2 registro":self._history,
            "bl2 loot":self._notes, "bl2 farm":self._status, "bl2 deathtrap":self._status,
            "bl2 teleport":self._travel, "bl2 missioni":self._missions,
            "bl2 sblocco":self._escape, "bl2 sessione":self._session,
            "bl2 farm on":partial(self._farm_switch,True),
            "bl2 farm off":partial(self._farm_switch,False),
            "bl2 basta on":partial(self._gate,True),
            "bl2 basta off":partial(self._gate,False),
        }
        route = handlers.get(line.strip().lower())
        if route is None:
            return None
        self.close()
        if self.state and self.state.escape:
            return self._escape()
        return self._request("status",then=route)

    def _who(self):
        s = self.state
        return "  ·  ".join(filter(None,(_ROLES.get(s.role,"Menu o caricamento"),s.character)))

    def _main(self):
        s = self.state
        if s.escape:
            return self._escape()
        robot = s.robot==_ROBOT
        hint = {"guest":"Solo l’host può attivare le mod.",
                "host":"Le mod agiscono sulla squadra. Basta Uno può lasciare indietro i compagni.\n"
                       "Nemici e bottino da ×3 a ×6 in base al gruppo.",
                "solo":"La mod Nemici e bottino include varianti, equipaggiamento casuale blu o superiore "
                       "e raccolta automatica delle risorse."}.get(s.role,_SOLO)
        if s.role in ("host","solo"):
            hint += "\nCon la mod attiva, Deathtrap avrà salute e danni ×100 dalla prossima evocazione."
        return self._page("BL2 Mod",self._who()+"\n"+hint,[
            ("Nemici e bottino ×3  ·  "+_flag(s.farm),partial(self._toggle,"farm",None if s.farm else _FARM)),
            ("Basta Uno  ·  "+_flag(s.gate),partial(self._toggle,"gate",not s.gate)),
            ("Deathtrap  ·  "+_flag(robot),partial(self._toggle,"robot",None if robot else _ROBOT)),
            ("Spostamenti",self._movement),("Altri comandi",self._more)])

    def _toggle(self,action,value):
        reason = self._denied(action,value)
        if reason:
            return self._notice("Non disponibile",reason,self._main)
        return self._request(action,value,then=self._main,back=self._main)

    def _movement(self):
        return self._page("Spostamenti",
            "Teletrasporto e sblocco riguardano solo te. Il cambio mappa sposta tutta la squadra.",[
            ("Teletrasporto",self._travel),("Sblocco",self._escape),
            ("Sessione e cambio mappa",self._session)],self._main)

    def _more(self):
        return self._page("Altri comandi",self._who(),[
            ("Missioni secondarie",self._missions),("Stato e registro",self._status),
            ("Disattiva tutto",partial(self._confirm,"stop",None,"Disattivare tutte le mod?",
                "Le missioni accettate e il bottino raccolto rimangono nella partita.",self._more))
        ],self._main)

    def _status(self):
        s = self.state
        text = (self._who()+f"\nNemici e bottino ×3 {_flag(s.farm)}   ·   Basta Uno {_flag(s.gate)}"
                f"\nMissioni automatiche {_flag(s.missions)}   ·   Viaggio con E {_flag(s.exit_key)}"
                f"\nDeathtrap {_flag(s.robot==_ROBOT)}   ·   "+(s.robot.label() if s.robot else "Non rilevato"))
        return self._page("Stato delle mod",text,[
            ("Aggiorna",partial(self._request,"status",then=self._status)),
            ("Dettagli e bottino",self._notes),("Registro",self._history),
            ("Comandi della console",self._help)],self._more)

    def _help(self):
        return self._page("Comandi della console",_HELP,[("Indietro",self._status)],self._status)

    def _history(self):
        return self._messages("Registro",tuple(self._log))

    def _notes(self):
        return self._messages("Dettagli e bottino",self.state.notes)

    def _messages(self,title,notes,index=0):
        rows = []
        if index:
            rows.append(("Precedente",partial(self._messages,title,notes,index-1)))
        if index+1<len(notes):
            rows.append(("Successiva",partial(self._messages,title,notes,index+1)))
        rows.append(("Indietro",self._status))
        text = f"{index+1}/{len(notes)}   ·   "+_short(notes[index],238) if notes else "Nessun evento."
        return self._page(title,text,rows,self._status)

    def _denied(self,action,value):
        if action in ("stop","stop_escape") or (action in ("farm","missions","gate","exit_key")
                                                and not value):
            return ""
        role = self.state.role
        if role=="guest":
            return "Sei ospite. Solo l’host può attivare le mod."
        if action in ("exit","exit_key","confirm_exit","gate") and role!="host":
            return _HOST
        if role not in ("solo","host"):
            return _SOLO
        return ""

    def _confirm(self,action,value,title,text,back):
        reason = self._denied(action,value)
        if reason:
            return self._notice("Non disponibile",reason,back)
        expected = self._stamp(self.state)
        def commit():
            if self._stamp(self.state)!=expected or self._denied(action,value):
                return self._notice("Partita cambiata","Riapri il menu e riprova.",self.home)
            leave = (action in ("jump","back","ghost","narrow","confirm_exit","choose")
                     or (action=="missions" and value))
            return self._request(action,value,leave=leave,back=back)
        return self._page(title,text,[("Annulla",back),("Conferma",commit)],back)

    def _gate(self,enable):
        if enable==self.state.gate:
            return self._notice("Basta Uno","Lo stato richiesto è già impostato.",self._main)
        return self._confirm("gate",enable,"Attivare Basta Uno?" if enable else "Disattivare Basta Uno?",
            "Basta un giocatore al punto di raduno. Chi resta indietro può trovare la porta chiusa."
            if enable else "Ripristina i raduni di gruppo.",self._main)

    def _farm_switch(self,enable):
        if enable==self.state.farm:
            return self._notice("Nemici e bottino","Lo stato richiesto è già impostato.",self._main)
        text = ("Nemici e bottino ×3 con varianti, equipaggiamento casuale blu o superiore "
                "e raccolta delle risorse.\nBackup del salvataggio prima dell’attivazione.")
        if self.state.role=="host":
            text += " "+_GROUP+" Si arriva a ×6 in quattro."
        return self._confirm("farm",_FARM if enable else None,
            "Attivare Nemici e bottino?" if enable else "Disattivare Nemici e bottino?",
            text if enable else "Ripristina le regole del gioco per i prossimi rilasci.",self._main)

    def _escape(self):
        if self.state.escape:
            kind = "Noclip" if self.state.escape=="ghost" else "Passaggio stretto"
            return self._page(kind,"Fermati su terreno libero prima di disattivare.",[
                ("Disattiva",partial(self._confirm,"stop_escape",None,"Terminare lo sblocco?",
                                      "Verifica di essere fuori dagli ostacoli.",self._escape)),
                ("Chiudi",self.close)])
        return self._page("Sblocco","Solo il tuo personaggio a piedi.",[
            ("Noclip",partial(self._confirm,"ghost",None,"Attivare Noclip?",
                "Resta attivo fino allo spegnimento o al cambio di personaggio. Premi F8 per fermarlo.",
                self._escape)),
            ("Passaggio stretto",partial(self._confirm,"narrow",None,"Ridurre la collisione?",
                "Muoviti verso uno spazio libero entro 8 secondi.",self._escape))],self._movement)

    def _session(self):
        enable = not self.state.exit_key
        return self._page("Sessione",self._who()+"\nMira all’uscita e attendi il comando Spostamento.",[
            ("Verifica uscita",self._exit),
            ("Viaggio con E  ·  "+_flag(self.state.exit_key),
             partial(self._confirm,"exit_key",enable,"Viaggio con E",
                     "L’host può avviare il viaggio anche con compagni nei menu. Avvisa il gruppo."
                     if enable else "Disattiva l’assistenza al cambio mappa.",self._session))
        ],self._movement)

    def _exit(self):
        reason = self._denied("exit",None)
        if reason:
            return self._notice("Cambio mappa",reason,self._session)
        return self._request("exit",then=self._exit_preview)

    def _exit_preview(self):
        return self._confirm("confirm_exit",self.state.ticket,"Cambiare mappa?",
            _short(self.state.message,118)+"\nTutto il gruppo viaggia. Mantieni la mira e conferma entro 15 s.",
            self._session)

    def _list(self,title,message,rows,back,start=0):
        if not rows:
            return self._notice(title,message,back)
        buttons = rows[start:start+3]
        if start:
            buttons.append(("Precedente",partial(self._list,title,message,rows,back,start-3)))
        if start+3<len(rows):
            buttons.append(("Successiva",partial(self._list,title,message,rows,back,start+3)))
        return self._page(title,f"{start//3+1}/{(len(rows)+2)//3}   ·   "+_short(message,174),
                          buttons,back)

    def _travel(self):
        reason = self._denied("travel",None)
        if reason:
            return self._notice("Teletrasporto",reason,self._movement)
        return self._request("travel",then=lambda:self._destinations(self.state.travel),back=self._movement)

    def _destinations(self,view):
        again = partial(self._destinations,view)
        rows = []
        for title,categories in _TRAVEL:
            points = [p for p in view.points if p.category in categories]
            if not points:
                continue
            rows.append((f"{title}  ·  {len(points)}",partial(self._points,title,points,again)))
        if view.can_return:
            rows.append(("Torna alla partenza",partial(self._confirm,"back",None,"Tornare alla partenza?",
                         "Sposta solo il tuo personaggio.",again)))
        if len(rows)<5:
            rows.append(("Aggiorna",self._travel))
        return self._page("Teletrasporto",_short(view.status,168),rows,self._movement)

    def _points(self,title,points,back,start=0):
        rows = []
        for i,p in enumerate(points):
            previous = partial(self._points,title,points,back,i//3*3)
            line = ("Zona  ·  " if p.radius else "")+_short(p.label,29)+f"  ·  {p.distance}"
            if p.allowed:
                action = partial(self._confirm,"jump",p,"Teletrasporto",_short(p.label,65)+
                    "\n"+_short(p.reason,106)+"\nSolo tu. Potresti saltare un evento.",previous)
            else:
                line = "—  "+line
                action = partial(self._notice,"Arrivo non disponibile",p.reason,previous)
            rows.append((line,action))
        return self._list(title,"Distanze in unità di gioco. Il trattino indica un arrivo non verificato.",
                          rows,back,start)

    def _missions(self):
        enable = not self.state.missions
        return self._page("Missioni secondarie",
            "Apri una proposta per accettarla singolarmente. Le missioni ignote richiedono il diario aperto.",[
            ("Proposte e mappa",partial(self._scan,False)),("Ignote nel diario",partial(self._scan,True)),
            ("Accetta in dialogo  ·  "+_flag(self.state.missions),
             partial(self._confirm,"missions",enable,"Accettazione in dialogo",
                     "Accetta le secondarie in sequenza. Può attivare eventi per la squadra. Lascia liberi i tasti."
                     if enable else "Le missioni già accettate restano nel diario.",self._missions))
        ],self._more)

    def _scan(self,unknown):
        reason = self._denied("quests",None)
        if reason:
            return self._notice("Missioni",reason,self._missions)
        return self._request("quests",then=lambda:self._quests(self.state.quests,unknown))

    def _quests(self,menu,unknown,start=0):
        rows = []
        for i,q in enumerate(menu.unknown if unknown else menu.quests):
            previous = partial(self._quests,menu,unknown,i//3*3)
            line = _short(q.title,38)
            if unknown:
                action = partial(self._notice,"Missione ignota",q.title+" · "+q.area,previous)
            elif not q.dialog:
                action = partial(self._notice,q.source,q.title+
                    f" · {q.distance} unità. Apri la proposta e rileggi l’elenco.",previous)
            else:
                line = "Accetta  ·  "+line
                action = partial(self._confirm,"choose",q,"Accettare la missione?",
                    _short(q.title,94)+"\nPuò avviare eventi per la squadra. Lascia liberi i tasti.",previous)
            rows.append((line,action))
        return self._list("Missioni ignote" if unknown else "Proposte e mappa",
                          menu.unknown_status if unknown else menu.status,rows,self._missions,start)
