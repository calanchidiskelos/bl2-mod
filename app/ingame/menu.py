"""BL2 Mod's in-game panel model. Only the worker can change a game setting."""
from collections import deque
from dataclasses import dataclass
from functools import partial
from time import monotonic

from deathtrap import Tuning
from engine import FarmSettings
from mod_features import RANK_BONUS_POINTS, RANK_LABEL


@dataclass(frozen=True)
class Page:
    title: str
    message: str
    buttons: tuple[str, ...]
    tips: tuple[str, ...] = ()
    busy: bool = False
    shortcuts: bool = False


_ROLES = {"solo":"In singolo", "host":"Host", "guest":"Ospite"}
_HOST = "Solo l’host con almeno un compagno può usare questa funzione."
_SOLO = "Entra in una mappa a piedi, in singolo o da host."
_GROUP = "La modifica riguarda tutta la squadra."
_FARM = FarmSettings(enemies=2, loot=2, randomize=True, variants=True, collect=True)
_ROBOT = Tuning(100,100,10)
_STOPS = (("Uscite e stazioni", {"exit","fast"}), ("Catch-A-Ride", {"ride"}))
_HELP = ("bl2 stato   ·   bl2 loot   ·   bl2 registro\n"
         "bl2 farm   ·   bl2 farm on/off   ·   bl2 raduno on/off\n"
         "bl2 deathtrap   ·   bl2 teleport   ·   bl2 missioni\n"
         "bl2 sblocco   ·   bl2 sessione   ·   bl2 aiuto")


def _short(text, size=48):
    line = " ".join(text.split())
    return line if len(line)<=size else line[:size-1].rstrip()+"…"


def _travel_mode(point):
    notice = getattr(point,"notice","")
    if not notice:
        return "",""
    if notice=="Passaggio di missione":
        return "Tappa","Tappa intermedia"
    return "Avviso","Salto diretto"


def _travel_label(point,prefix):
    badge,_ = _travel_mode(point)
    name = _short(point.label,28 if badge else 38)
    if badge:
        name += "  ·  "+badge
    return f"{prefix}{name}  ·  {point.distance}"


def travel_notice(point):
    """Use the same arrival and instructions for F7, F8 and the map preview."""
    if getattr(point,"kind","")=="Passaggio di Tannis":
        return point.kind,f"Tappa prima della porta  ·  {point.distance} unità\n"+point.reason
    _,route = _travel_mode(point)
    if route:
        line = f"{route}  ·  {_short(point.label,38)}  ·  {point.distance} unità"
        return point.notice,line+"\n"+point.reason
    return None


def _flag(on):
    return "ON" if on else "OFF"


def _farm_flag(s):
    if s.farm and s.farm_warning:
        return "IN ATTESA" if s.farm_warning.startswith("Caricamento") else "PARZIALE"
    return _flag(s.farm)


class Menu:
    """Zero-based selections. F8 opens home or closes, Esc returns one level."""
    def __init__(self,runtime):
        self.runtime = runtime
        self.state = None
        self.host_frames = ""
        self._log = deque(maxlen=18)
        self.close()

    def close(self):
        self.visible = self.suspended = False
        self.awaiting = ""
        self._routes = ()
        self._return = self._resume = None
        self.page = None

    def _page(self,title,text,rows,back=None,*,tips=(),busy=False,shortcuts=False):
        if not 1<=len(rows)<=5:
            raise ValueError("Numero di pulsanti non valido.")
        self.visible = True
        self._routes = tuple(fn for _,fn in rows)
        self._return = back
        self.page = Page(title,text,tuple(name for name,_ in rows),tuple(tips),busy,shortcuts)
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
            return self._page("BL2 Mod","Operazione in corso…",[("Chiudi",self.close)],busy=True)

    def refresh(self,reply):
        """Return a replacement page only if the active dialog needs one."""
        old,self.state = self.state,reply
        if reply.gate_note and (not old or old.gate_note!=reply.gate_note):
            self._log.appendleft(reply.gate_note)
        if reply.farm_warning and (not old or old.farm_warning!=reply.farm_warning):
            self._log.appendleft(reply.farm_warning)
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
        if old and not self.awaiting and (self._stamp(old)!=self._stamp(reply) or (
                old.gate_note!=reply.gate_note and self.page and self.page.title=="BL2 Mod")):
            # Drop open confirmations if the local player or a toggle changed.
            return self._main()
        return None

    @staticmethod
    def _stamp(s):
        return (s.role,s.character,s.farm,s.farm_warning,s.gate,s.missions,s.single,s.escape,
                s.exit_key,s.robot,s.hosting,s.fifth,s.dialog_skip,s.party_tp,s.commands_only,s.voice_muted,s.rank50)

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
            "bl2 raduno on":partial(self._gate,True),
            "bl2 raduno off":partial(self._gate,False),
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
        return "  ·  ".join(filter(None,(_ROLES.get(s.role,"Menu o caricamento"),s.character,
                                       "Host permanente" if s.hosting else "","Posti extra" if s.fifth else "")))

    def _main(self):
        s = self.state
        if s.escape:
            return self._escape()
        robot = s.robot==_ROBOT
        hint = {"guest":"Solo chi ospita la partita può attivare le mod.",
                "host":"Le mod agiscono sulla squadra. F7 sposta solo te.",
                "solo":"I numeri da 1 a 3 attivano o disattivano le mod."}.get(s.role,_SOLO)
        gate_notice = s.gate_note and (s.gate or "disattivato" not in s.gate_note)
        if gate_notice:
            hint = s.gate_note if s.gate else "Raduno OFF. "+s.gate_note
        if s.farm_warning:
            hint = s.farm_warning
        return self._page("BL2 Mod",self._who()+"\n"+hint,[
            ("Nemici e bottino ×2  ·  "+_farm_flag(s),partial(self._toggle,"farm",None if s.farm else _FARM)),
            ("Raduno con un giocatore  ·  "+_flag(s.gate),partial(self._toggle,"gate",not s.gate)),
            ("Deathtrap ×100  ·  "+_flag(robot),partial(self._toggle,"robot",None if robot else _ROBOT)),
            ("Spostamenti",self._movement),("Missioni e gestione mod",self._more)],
            shortcuts=s.role in ("solo","host") and not (s.farm_warning or (gate_notice and not s.gate)),tips=(
                s.farm_warning or "Nemici e bottino ×2 fissi. Bonus per élite e Badass. Raccolta a 360°. "
                "Bottino casuale extra. Anche armi bianche e verdi, altro equipaggiamento dal blu in su.",
                ("Spegnendo il raduno disattivi anche Host permanente." if s.hosting and s.gate else "") or
                (s.gate_note if s.gate else "") or "Basta un giocatore. BL2 ricontrolla anche un compagno già dentro la zona. "
                "Chi resta fuori può trovare la porta chiusa.",
                "Moltiplica per 100 salute e danni di Deathtrap dalla prossima evocazione. Serve Gaige in squadra.",
                "Raggiungi un obiettivo, liberati dagli ostacoli o cambia mappa con il gruppo.",
                "Gestisci le missioni secondarie, il salto dei dialoghi e la cooperativa, consulta il registro o spegni tutte le mod."))

    def _toggle(self,action,value):
        reason = self._denied(action,value)
        if reason:
            return self._notice("Non disponibile",reason,self._main)
        return self._request(action,value,then=self._main,back=self._main)

    def _movement(self):
        return self._page("Spostamenti",
            "Teletrasporto e sblocco riguardano solo te. Il cambio mappa sposta tutta la squadra.",[
            ("Teletrasporto",self._travel),("Noclip e sblocco",self._escape),
            ("Cambio mappa in gruppo",self._session)],self._main,tips=(
                "Scegli un obiettivo, una stazione, un’uscita o una registrazione ECHO. Sulla mappa puoi anche usare T.",
                "Attraversa gli ostacoli o riduci per pochi secondi lo spazio necessario per passare.",
                "Come host puoi avviare lo spostamento del gruppo anche quando un compagno ha un menu aperto."))

    def _more(self):
        return self._page("Missioni e gestione mod",self._who(),[
            ("Missioni secondarie",self._missions),("Stato delle mod e registro",self._status),
            ("Disattiva tutto",partial(self._confirm,"stop",None,"Disattivare tutte le mod?",
                "Le missioni accettate e il bottino raccolto rimangono nella partita. Se siete in cinque il posto si chiuderà alla prima uscita.",self._more)),
            ("Cooperativa",self._coop),
            ("Salta dialoghi  ·  "+_flag(self.state.dialog_skip),
             partial(self._instant,"dialog_skip",not self.state.dialog_skip,self._more))
        ],self._main,tips=(
            "Visualizza le offerte, cerca le missioni ignote o attiva l’accettazione durante i dialoghi.",
            f"Gestisci il +{RANK_BONUS_POINTS}% aggiuntivo del Grado Duro e controlla le mod, il bottino e le ultime operazioni.",
            "Disattiva le modifiche in corso. Le missioni già accettate restano nel diario.",
            "Gestisci l’host permanente, i posti extra, il teleport degli ospiti e la chat.",
            "Salta le battute dei personaggi e le comunicazioni ECHO durante il gioco. I filmati restano attivi."))

    def _coop(self):
        s = self.state
        detail = "\n".join(filter(None,(s.hosting_note,s.fifth_note)))
        return self._page("Cooperativa",detail or
            "Solo l’host può attivare le mod. 5 posti totali · 4 ospiti con il Monitor.",[
            ("Host permanente  ·  "+_flag(s.hosting),partial(self._instant,"hosting",not s.hosting,self._coop)),
            ("Posti extra  ·  "+_flag(s.fifth),partial(self._instant,"fifth",not s.fifth,self._coop)),
            ("Silenzia voce  ·  "+_flag(s.voice_muted),partial(self._instant,"voice_muted",not s.voice_muted,self._coop)),
            ("Teleport per tutti  ·  "+_flag(s.party_tp),partial(self._instant,"party_tp",not s.party_tp,self._coop)),
            ("Chat · Solo comandi  ·  "+_flag(s.commands_only),
             partial(self._instant,"commands_only",not s.commands_only,self._coop))
        ],self._more,tips=(
            "Lascia BL2 aperto e l’host al sicuro. Attiva il raduno per un giocatore e i backup periodici. Danni normali.",
            "Prova sperimentale. Attiva prima degli inviti. In cinque sono possibili errori nell’interfaccia o arresti del gioco.",
            "Chiede a BL2 di silenziare la chat vocale per la squadra. Il profilo server lo richiede all’avvio. "
            "La musica e i dialoghi restano attivi.",
            "In chat usa !tp per la guida, !tp list per le mete, !tp quest per gli obiettivi e !tp team per i compagni. "
            "!tp N sceglie il numero N. Il profilo server lo attiva all’avvio.",
            "Filtra i messaggi di testo del gruppo. Restano i comandi !tp se Teleport per tutti è attivo. "
            "Il profilo server attiva il filtro all’avvio."))

    def _status(self):
        s = self.state
        text = (self._who()+f"   ·   Silenzia voce {_flag(s.voice_muted)}"
                f"\nNemici e bottino ×2 {_farm_flag(s)}   ·   Raduno con un giocatore {_flag(s.gate)}"
                f"   ·   Teleport per tutti {_flag(s.party_tp)}"
                f"\nMissioni automatiche {_flag(s.missions)}   ·   Viaggio con E {_flag(s.exit_key)}"
                f"   ·   Salta dialoghi {_flag(s.dialog_skip)}"
                f"\nDeathtrap {_flag(s.robot==_ROBOT)}   ·   "+(s.robot.label() if s.robot else "Non rilevato")
                +f"   ·   Chat solo comandi {_flag(s.commands_only)}")
        return self._page("Stato delle mod",text,[
            ("Aggiorna",partial(self._request,"status",then=self._status)),
            ("Resoconto delle mod",self._notes),("Ultime operazioni",self._history),
            ("Comandi della console",self._help),
            (RANK_LABEL+"  ·  "+_flag(s.rank50),partial(self._instant,"rank50",not s.rank50,self._status))
        ],self._more,tips=("",self.host_frames if self._show_frames() else "","","",
            "Il Monitor attiva il bonus all’avvio. Puoi cambiarlo per la sessione in corso. "
            "I progressi personali restano invariati.") if s.role in ("solo","host") else ())

    def _help(self):
        return self._page("Comandi della console",_HELP,[("Indietro",self._status)],self._status)

    def _history(self):
        return self._messages("Ultime operazioni",tuple(self._log))

    def _show_frames(self):
        return self.host_frames and self.state.hosting and self.state.role in ("host","solo")

    def _notes(self):
        notes = self.state.notes
        reserve = getattr(self.runtime,"ammo_reserve",None)
        if callable(reserve):
            note = reserve()
            if isinstance(note,str) and note:
                notes = (*notes,note)
        if self._show_frames():
            notes = (*notes,self.host_frames)
        return self._messages("Resoconto delle mod",notes)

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
        if action in ("stop","stop_escape") or (not value and action in (
                "farm","missions","gate","exit_key","hosting","fifth","dialog_skip","party_tp",
                "commands_only","voice_muted","rank50")):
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
            leave = (action in ("jump","back","ghost","narrow","confirm_exit")
                     or (action=="choose" and value.dialog)
                     or (action=="missions" and value))
            return self._request(action,value,leave=leave,back=back)
        return self._page(title,text,[("Annulla",back),("Conferma",commit)],back)

    def _gate(self,enable):
        if enable==self.state.gate:
            return self._notice("Raduno con un giocatore","Lo stato richiesto è già impostato.",self._main)
        return self._confirm("gate",enable,"Attivare Raduno con un giocatore?" if enable else "Disattivare Raduno con un giocatore?",
            "Basta un giocatore. Se sei già dentro, riprendi il gioco per ripetere il controllo dove disponibile. "
            "Chi resta indietro può trovare la porta chiusa."
            if enable else "Ripristina i raduni di gruppo. Le fasi già avviate restano attive.",self._main)

    def _farm_switch(self,enable):
        if enable==self.state.farm:
            return self._notice("Nemici e bottino","Lo stato richiesto è già impostato.",self._main)
        text = ("Nemici e bottino ×2 con varianti, raccolta delle risorse e bottino casuale extra. "
                "Anche armi bianche e verdi, altro equipaggiamento dal blu in su.\n"
                "Backup dei personaggi locali prima dell’attivazione.")
        if self.state.role=="host":
            text += " "+_GROUP+" ×2 fisso anche in cinque."
        return self._confirm("farm",_FARM if enable else None,
            "Attivare Nemici e bottino?" if enable else "Disattivare Nemici e bottino?",
            text if enable else "Ripristina le regole del gioco per i prossimi rilasci.",self._main)

    def _instant(self,action,value,back,leave=False):
        reason = self._denied(action,value)
        if reason:
            return self._notice("Non disponibile",reason,back)
        return self._request(action,value,then=back,back=back,leave=leave)

    def _escape(self):
        if self.state.escape:
            kind = "Noclip" if self.state.escape=="ghost" else "Passaggio stretto"
            return self._page(kind,"Fermati su terreno libero prima di disattivare.",[
                (kind+"  ·  ON",partial(self._instant,"stop_escape",None,self._escape)),
                ("Torna al gioco",self.close)])
        return self._page("Noclip e sblocco","Usa questi comandi a piedi. Riguardano solo il tuo personaggio.",[
            ("Noclip  ·  OFF",partial(self._instant,"ghost",None,self._escape,True)),
            ("Passaggio stretto per 8 secondi",partial(self._instant,"narrow",None,self._escape,True))
        ],self._movement,tips=(
            "Attraversa gli ostacoli finché lo disattivi con F8. Fermati su terreno libero prima di spegnerlo.",
            "Riduce temporaneamente la collisione. Muoviti verso uno spazio libero."))

    def _session(self):
        enable = not self.state.exit_key
        return self._page("Cambio mappa in gruppo",self._who()+"\nCon E usa un’uscita o scegli la destinazione alla stazione Fast Travel.",[
            ("Verifica l’uscita e cambia mappa",self._exit),
            ("Viaggio con E  ·  "+_flag(self.state.exit_key),
             partial(self._instant,"exit_key",enable,self._session))
        ],self._movement,tips=(
            "Solo per le uscite dirette. Mira a [E] Spostamento e verifica dove andrà la squadra.",
            "Uscite rapide anche in veicolo. Attendi la fine di scambi, salvataggi e cambi di posto."))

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

    def quick_travel(self,direct=True):
        """Inspect a fresh view. A cancelled request must never move the player."""
        if self.awaiting or self.suspended or self.state and self.state.escape:
            return self.page
        back = self._main if self.visible else self.close
        return self._request("quick_travel",
            then=partial(self._quick_result,direct,monotonic()+3.,back),back=back)

    def _quick_result(self,direct,deadline,back):
        view = self.state.travel
        reason = self._denied("travel",None)
        if reason or not view or self.state.escape:
            return self._notice("Teletrasporto",reason or "Destinazioni non disponibili.",back)
        valid = sorted((p for p in view.points if p.category=="objective" and p.allowed),
                       key=lambda p:p.distance)
        if direct and valid:
            if len(valid)==1 and monotonic()<=deadline:
                return self._jump(valid[0],back,quick=True)
            rows = []
            for point in valid:
                kind = "Zona" if point.radius else "Rombo"
                label = _travel_label(point,kind+"  ·  ")
                rows.append((label,partial(self._jump,point,back,quick=True)))
            return self._list("Teletrasporto rapido",
                "Scegli il rombo. Esc annulla.",rows,back)
        return self._destinations(view,back)

    def _jump(self,point,back,*,quick=False):
        notice = travel_notice(point)
        if notice:
            return self._confirm("jump",point,*notice,back)
        if quick:
            return self._instant("jump",point,back,leave=True)
        return self._confirm("jump",point,"Teletrasporto",_short(point.label,65)+
            "\n"+_short(point.reason,106)+"\nSolo tu. Potresti saltare un evento.",back)

    def _travel(self,back=None):
        back = back or self._movement
        reason = self._denied("travel",None)
        if reason:
            return self._notice("Teletrasporto",reason,back)
        return self._request("travel",then=lambda:self._destinations(self.state.travel,back),back=back)

    def _destinations(self,view,back=None,*,retry=True):
        back = back or self._movement
        # A failed scan has no origin. A valid but empty map does. Immediately
        # after a jump, streamed destinations can also lag behind the pickups.
        failed = view.origin is None and not view.points
        only_echoes = view.can_return and all(p.category=="echo" for p in view.points)
        if retry and (failed or only_echoes):
            # Always request the list, even if this started with F7. A retry
            # must never be allowed to jump or use a previously loaded point.
            return self._request("travel",then=lambda:self._destinations(
                self.state.travel,back,retry=False),back=back)
        refresh = partial(self._travel,back)
        if failed:
            return self._page("Teletrasporto","Elenco non disponibile. "+_short(view.status,145),
                              [("Aggiorna",refresh),("Indietro",back)],back)
        again = partial(self._destinations,view,back,retry=False)
        # Show actual mission destinations first, even with no map screen open.
        diamonds = sorted((p for p in view.points if p.category=="objective"),
                          key=lambda p:(not p.allowed,p.distance))
        echoes = sorted((p for p in view.points if p.category=="echo"),
                        key=lambda p:(not p.allowed,p.distance))
        groups = []
        for title,categories in _STOPS:
            points = [p for p in view.points if p.category in categories]
            if points:
                groups.append((title,points))
        # Reserve one row each for ECHOs and refresh. Keep the first diamond
        # visible even when the return button and other categories are present.
        slots = 3-bool(groups)-bool(view.can_return)
        if len(diamonds)>slots:
            slots = max(1,slots-1)
        shown,rest = diamonds[:slots],diamonds[slots:]
        rows = [self._point_row(p,again) for p in shown]
        tips = [p.label+"\n"+p.reason if len(p.label)>38 else p.reason for p in shown]
        if rest:
            if groups and view.can_return:
                groups.insert(0,("Altri rombi",rest))
            else:
                rows.append((f"Altri rombi  ·  {len(rest)}",partial(self._points,"Altri rombi",rest,again)))
                tips.append("")
        rows.append((f"Registrazioni ECHO  ·  {len(echoes)}",partial(self._echoes,echoes,again,refresh)))
        tips.append("Scegli una registrazione ECHO. La raccolta resta manuale." if echoes else
                    "Nessuna registrazione ECHO attiva rilevata. Esplora la zona e premi Aggiorna.")
        if groups:
            if len(groups)==1:
                title,points = groups[0]
                rows.append((f"{title}  ·  {len(points)}",partial(self._points,title,points,again)))
                tips.append("")
            else:
                rows.append(("Altre destinazioni",partial(self._stops,groups,again)))
                tips.append(", ".join(t for t,_ in groups))
        if view.can_return:
            rows.append(("Torna alla partenza",partial(self._confirm,"back",None,"Tornare alla partenza?",
                         "Sposta solo il tuo personaggio.",again)))
            tips.append("")
        rows.append(("Aggiorna",refresh))
        tips.append("Cerca di nuovo rombi, registrazioni ECHO e altre destinazioni nella mappa attuale.")
        message = "Seleziona un rombo qui oppure premi T sul suo nome nella mappa di BL2."
        if not view.points or not any(p.allowed for p in view.points):
            message = _short(view.status,168)
        elif not diamonds:
            message = "Nessun rombo verificato. Se il segnalino è visibile, attendi il caricamento della zona e premi Aggiorna."
        if any(not p.allowed for p in shown):
            message += "\nIl trattino indica un arrivo non verificato."
        return self._page("Teletrasporto",message,rows,back,tips=tips)

    def _echoes(self,points,back,refresh):
        if points:
            return self._points("Registrazioni ECHO",points,back)
        return self._page("Registrazioni ECHO",
            "Nessuna registrazione ECHO attiva rilevata nelle zone caricate. "
            "Avvicinati alla zona da esplorare e premi Aggiorna.",[
            ("Aggiorna",refresh),("Indietro",back)],back)

    def _stops(self,groups,back):
        again = partial(self._stops,groups,back)
        return self._page("Altre destinazioni","Scegli una categoria della mappa attuale.",[
            (f"{title}  ·  {len(points)}",partial(self._points,title,points,again))
            for title,points in groups],back)

    def _point_row(self,p,previous):
        prefix = ("Rombo zona" if p.radius else "Rombo")+"  ·  " if p.category=="objective" else ""
        line = _travel_label(p,prefix)
        if p.allowed:
            action = partial(self._jump,p,previous)
        else:
            line = "—  "+line
            action = partial(self._notice,"Arrivo non disponibile",p.reason,previous)
        return line,action

    def _points(self,title,points,back,start=0):
        rows = []
        for i,p in enumerate(points):
            previous = partial(self._points,title,points,back,i//3*3)
            rows.append(self._point_row(p,previous))
        return self._list(title,"Distanze in unità di gioco. Il trattino indica un arrivo non verificato.",
                          rows,back,start)

    def _missions(self):
        enable = not self.state.missions
        return self._page("Missioni secondarie",
            "Scegli una secondaria disponibile nella mappa attuale. Le missioni ignote si consultano dal diario.",[
            ("Proposte nella zona",partial(self._scan,False)),("Ignote nel diario",partial(self._scan,True)),
            ("Accetta in dialogo  ·  "+_flag(self.state.missions),
             partial(self._instant,"missions",enable,self._missions,enable))
        ],self._more,tips=(
            "Accetta una missione a distanza senza spostarti. Sono disponibili solo le offerte verificate dal gioco.",
            "Leggi gli indizi delle missioni ancora senza nome, senza accettarle.",
            "Accetta in sequenza le secondarie mostrate dal personaggio o dalla bacheca. Può attivare eventi per la squadra."))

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
            else:
                line = ("Accetta  ·  " if q.dialog else "A distanza  ·  ")+line
                detail = ("Può avviare eventi per la squadra. Lascia liberi i tasti." if q.dialog else
                          f"{q.source} a {q.distance} unità. Resti fermo. Può avviare eventi per la squadra.")
                action = partial(self._confirm,"choose",q,"Accettare la missione?",
                    _short(q.title,94)+"\n"+detail,previous)
            rows.append((line,action))
        return self._list("Missioni ignote" if unknown else "Proposte e mappa",
                          menu.unknown_status if unknown else menu.status,rows,self._missions,start)
