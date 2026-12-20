"""One user-selected side quest per confirmation, never a queue of nearby quests."""
from threading import RLock
from time import monotonic

import bl2_sdk as sdk
import mission_offer
from mission_keys import MissionKeys
import mission_use
from deathtrap import PatchError
import solo_bl2 as live


_TIMEOUT = {
    "arrive": "Tempo scaduto prima dello spostamento. Chiudi i menu e riprova a piedi.",
    "aim": "Interazione non rilevata. Mira al personaggio o alla bacheca e riprova.",
    "opening": "La proposta non si è aperta. Aprila nel gioco e riprova.",
    "dialog": "Selezione non confermata. Controlla la proposta nel gioco.",
    "confirm": "Accettazione non confermata. Controlla il diario prima di riprovare.",
    "return": "Tempo scaduto per il rientro.",
}


class SingleQuest:
    def __init__(self,nav):
        self.nav = nav
        self.lock = RLock()
        self.token = None
        self.epoch = 0
        self.title = self.last = self.note = ""
        self.trip = self.candidate = None

    @property
    def active(self):
        return self.token is not None

    def stop(self,note="Selezione annullata."):
        with self.lock:
            self.epoch += 1
            if self.trip:
                note += " Controlla «Torna alla partenza» in Teletrasporto."
            self.trip = self.candidate = self.token = None
            self.note = note
            return note

    def start(self,steam,quest,backup,*,orient=False):
        with self.lock:
            if self.active:
                raise PatchError("Concludi la selezione in corso.")
            epoch = self.epoch
        with live._session(steam["folder"]) as s:
            ident,pos = sdk.context(s,steam)
            marker = sdk.resolve(s,ident,pos,quest)
            mission_index = s._uint(marker.mission+0x20)
            close = quest.dialog or sdk.nearby(s,ident,pos,marker)
            if close is False and quest.distance < 360:
                raise PatchError("Distanza cambiata. Aggiorna la lista.")
        backup()
        with self.lock:
            if self.epoch != epoch:
                return self.note
            self.token = object()
            self.identity, self.folder = ident,steam["folder"]
            self.quest, self.marker = quest,marker
            self.mission_index = mission_index
            self.title, self.last = quest.title,""
            self.trip = self.candidate = self.navigation = None
            self.phase = "dialog" if quest.dialog else "aim" if close else "arrive"
            self.orient = bool(orient and not quest.dialog)
            self.turned = False
            self.opening_until = None
            self.allow_move = not close
            self.steps = 0
            self.deadline = monotonic()+60
            self.note = ("Lascia aperta la proposta. Verifico la missione selezionata." if quest.dialog else
                         "Chiudi il diario e resta fermo a piedi. Attendi la verifica del punto esclamativo.")
            return self.note

    def _recorded(self,s,token,now):
        """Manual and party acceptance can precede any of our own key presses."""
        mission = self.marker.mission
        status = mission_offer.journal(s,self.identity[3]).get(mission)
        if not status or status[0] not in (1,2,3,4):
            return False
        mission_offer._identity(s,mission,"MissionDefinition")
        if s._uint(mission+0x20) != self.mission_index or mission_offer._name(s,mission) != self.title:
            raise PatchError("Missione cambiata. Controlla il diario.")
        with self.lock:
            if self.token is not token:
                return True
            self.last = "Accettata · " + self.title
            self.candidate = self.navigation = None
            if self.trip and self.allow_move and now < self.deadline:
                self.phase = "return"
                self.note = "Missione accettata. Chiudi i menu e fermati per rientrare."
                self.deadline = now+35
            else:
                self.stop("Missione confermata nel diario.")
        return True

    def _stable(self,value,now):
        if not self.candidate or self.candidate[0]!=value or now-self.candidate[1]>5:
            self.candidate = value,now
            return False
        return now-self.candidate[1] >= .45

    def _observe(self,s,token,now,pos):
        player = self.identity[1:4]
        def allowed():
            return (self.token is token and monotonic() < self.deadline and
                    live.in_foreground(s.pid))
        def pending():
            return allowed() and not self._recorded(s,token,now) and allowed()
        if self.phase != "return" and self._recorded(s,token,now):
            return
        if self.token is not token:
            return
        if now >= self.deadline:
            self.stop(_TIMEOUT[self.phase])
            return
        if self.phase == "confirm":
            return
        if not live.in_foreground(s.pid):
            self.candidate = None
            self.note = ("Missione accettata. Torna a BL2 con F8 per rientrare."
                         if self.phase=="return" else "Premi F8 per tornare a BL2 e continua a piedi.")
            return
        if self.phase == "return":
            if not mission_use.clear(s,player):
                self.note = "Missione accettata. Chiudi i menu e fermati per rientrare."
                return
            sdk.tp._stationary(s,player[1])
            trip = self.trip
            if not trip or not allowed():
                return
            sdk.return_from_offer(s,self.nav,self.identity,trip,allowed)
            with self.lock:
                if self.token is not token:
                    return
                self.trip = None
                self.stop("Missione accettata. Rientro eseguito.")
            return
        try:
            screen = mission_offer._screen(s,player[0])
        except PatchError:
            if self.phase!="opening":
                raise
            self.note = "Attendo il caricamento della proposta."
            return
        if screen is None:
            if self.phase == "dialog":
                # The menu can close just before the journal update arrives.
                # Never reopen it or accept a different offer in the meantime.
                self.phase = "confirm"
                self.candidate = self.navigation = None
                self.note = "Proposta chiusa. Controllo il diario."
                self.deadline = now+2
                return
            if self.phase == "opening":
                self.note = "Attendo l’apertura della proposta selezionata."
                return
            if not mission_use.clear(s,player):
                self.candidate = None
                self.note = "Chiudi i menu di gioco e fermati a piedi."
                return
            marker = sdk.resolve(s,self.identity,pos,self.quest)
            if self.phase=="arrive" or (self.orient and not self.turned):
                try:
                    sdk.tp._stationary(s,player[1])
                except PatchError:
                    self.candidate = None
                    self.note = "Fermati a piedi su terreno stabile e disattiva Noclip."
                    return
            if self.phase=="arrive" and not sdk.nearby(s,self.identity,pos,marker):
                if not self.allow_move or self.trip:
                    self.stop("Distanza cambiata. Scegli di nuovo l’offerta.")
                    return
                if not self._stable(("go",marker),now):
                    self.note = "Verifico la destinazione."
                    return
                # Cancellation may arrive while the surface is being read.
                if not allowed():
                    return
                trip = sdk.travel_to_offer(s,self.nav,self.identity,self.quest,marker,pending)
                with self.lock:
                    if not allowed():
                        self.stop("Spostamento interrotto. Verifica «Torna alla partenza».")
                        return
                    self.trip = trip
                    self.candidate = None
                    self.phase = "aim"
                    self.deadline = monotonic()+45
                    self.note = "Arrivo eseguito. Resta fermo mentre verifico l’offerta."
                return
            self.phase = "aim"
            if not mission_use.ready(s,player,marker):
                if self.orient and not self.turned and sdk.nearby(s,self.identity,pos,marker):
                    if not self._stable(("face",marker.source,marker.mission),now):
                        self.note = "Verifico la direzione del punto esclamativo."
                        return
                    self.candidate = None
                    try:
                        keys = MissionKeys(s.pid)
                    except PatchError:
                        self.note = "Rilascia i tasti e il mouse per orientare la visuale."
                        return
                    # Keep movement and interaction separate. An orientation is
                    # never evidence that E targets the intended NPC or board.
                    def can_turn():
                        return pending() and keys.check() and allowed()
                    self.turned = True
                    try:
                        sdk.face_offer(s,self.identity,self.quest,marker,can_turn)
                    except PatchError:
                        if self.token is token and self.phase=="aim":
                            self.note = "Visuale non confermata. Mira all’offerta scelta."
                    else:
                        self.note = "Controllo che BL2 mostri il comando per l’offerta scelta."
                    return
                self.candidate = None
                self.note = "Comando E non rilevato. Mira al personaggio o apri la proposta manualmente."
                return
            self.turned = True
            if not self._stable(("use",marker),now):
                return
            try:
                keys = MissionKeys(s.pid)
            except PatchError:
                self.candidate = None
                return
            if not mission_use.ready(s,player,marker):
                self.candidate = None
                return
            if not pending():
                return
            with self.lock:
                if allowed():
                    self.candidate = None
                    self.phase = "opening"
                    self.note = "Attendo l’apertura della proposta selezionata."
                    self.deadline = now+8
                    keys.press("use")
            return

        try:
            offer = mission_offer.inspect(s,player,only=self.marker)
        except PatchError:
            if self.phase!="opening":
                raise
            offer = None
        if not offer:
            if self.phase=="opening":
                if self.opening_until is None:
                    self.opening_until = min(self.deadline,now+2)
                if now<self.opening_until:
                    self.note = "Verifico la proposta appena aperta. Nessun Invio."
                    return
            if not self._recorded(s,token,now) and self.token is token:
                self.stop("Proposta diversa o non disponibile. Nessun Invio.")
            return
        if self.phase != "dialog":
            self.deadline = now+10
        self.phase = "dialog"
        self.note = "Verifico il titolo scelto prima di accettare."
        if self.navigation:
            if self.navigation[0] == offer:
                if now-self.navigation[1] > 4:
                    self.stop("Selezione bloccata. Nessun altro comando.")
                return
            self.navigation = None
        if self.steps>=64:
            self.stop("Elenco instabile. Controlla la proposta in gioco.")
            return
        if not self._stable(offer,now):
            return
        try:
            keys = MissionKeys(s.pid)
        except PatchError:
            self.candidate = None
            return
        if mission_offer.inspect(s,player,only=self.marker) != offer:
            self.candidate = None
            return
        if not pending():
            return
        with self.lock:
            if not allowed():
                return
            self.steps += 1
            self.candidate = None
            if offer.action == "accept":
                self.phase = "confirm"
                self.note = "Attendo la conferma nel diario."
                self.deadline = now+6
            else:
                self.navigation = offer,now
                self.deadline = now+10
            keys.press(offer.action)

    def tick(self,steam):
        token = self.token
        if token is None:
            return
        try:
            now = monotonic()
            if not steam.get("pid") or steam.get("folder") != self.folder:
                raise PatchError("Sessione terminata.")
            change = now < self.deadline and (self.phase=="return" or (self.phase=="arrive" and self.allow_move)
                                               or (self.phase=="aim" and self.orient and not self.turned))
            with live._session(self.folder,change=change) as s:
                identity,pos = sdk.context(s,steam)
                if self.identity!=identity:
                    raise PatchError("Mappa o partita cambiata. Operazione interrotta.")
                if token is self.token:
                    self._observe(s,token,now,pos)
        except sdk.tp._ERRORS as exc:
            if self.token is token:
                self.stop(str(exc) if isinstance(exc,PatchError) else "Operazione interrotta. Verifica il diario.")
