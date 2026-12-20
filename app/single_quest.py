"""One user-selected side quest per confirmation, never a queue of nearby quests."""
from threading import RLock
from time import monotonic

import bl2_sdk as sdk
import mission_offer
from mission_keys import MissionKeys
import mission_use
from deathtrap import PatchError
import solo_bl2 as live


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

    def start(self,steam,quest,backup):
        with self.lock:
            if self.active:
                raise PatchError("Concludi la selezione in corso.")
            epoch = self.epoch
        with live._session(steam["folder"]) as s:
            ident,pos = sdk.context(s,steam)
            marker = sdk.resolve(s,ident,pos,quest)
            close = sdk.nearby(s,ident,pos,marker)
            if close is False and quest.distance < 360:
                raise PatchError("Distanza cambiata. Aggiorna la lista.")
        backup()
        with self.lock:
            if self.epoch != epoch:
                return self.note
            self.token = object()
            self.identity, self.folder = ident,steam["folder"]
            self.quest, self.marker = quest,marker
            self.title, self.last = quest.title,""
            self.trip = self.candidate = self.navigation = None
            self.phase = "aim" if steam.get("role") == "host" else "arrive"
            self.allow_move = not close and self.phase == "arrive"
            self.steps = 0
            self.deadline = monotonic()+60
            self.note = ("Torna a BL2, avvicinati e mira all’offerta scelta." if self.phase=="aim" else
                         "Torna in BL2 con F8. Chiudi il diario e fermati a piedi.")
            return self.note

    def _finished(self,now):
        self.last = "Accettata · " + self.title
        if not self.trip:
            self.stop("Missione confermata nel diario.")
            return
        self.phase = "return"
        self.note = "Chiudi le offerte e fermati per tornare alla partenza."
        self.deadline = now+35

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
        if self.phase == "confirm":
            status = mission_offer.journal(s,player[2]).get(self.marker.mission)
            if status and status[0] in (1,2,3,4):
                self._finished(now)
            return
        if not live.in_foreground(s.pid):
            self.candidate = None
            self.note = "Premi F8 per tornare a BL2 e continua a piedi."
            return
        if self.phase == "return":
            if not mission_use.clear(s,player):
                self.note = "Chiudi le offerte e fermati per tornare alla partenza."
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
        screen = mission_offer._screen(s,player[0])
        if screen is None:
            if self.phase in ("opening","dialog"):
                self.note = "Attendo la proposta selezionata."
                self.candidate = None
                return
            if not mission_use.clear(s,player):
                self.candidate = None
                self.note = "Chiudi i menu di gioco e fermati a piedi."
                return
            marker = sdk.resolve(s,self.identity,pos,self.quest)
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
                trip = sdk.travel_to_offer(s,self.nav,self.identity,self.quest,marker,allowed)
                with self.lock:
                    if not allowed():
                        self.stop("Spostamento interrotto. Verifica «Torna alla partenza».")
                        return
                    self.trip = trip
                    self.candidate = None
                    self.phase = "aim"
                    self.deadline = monotonic()+45
                    self.note = "Mira al punto esclamativo finché compare il comando Usa."
                return
            self.phase = "aim"
            if not mission_use.ready(s,player,marker):
                self.candidate = None
                self.note = "Mira alla fonte selezionata. Puoi anche aprire la proposta manualmente."
                return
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
            with self.lock:
                if allowed():
                    self.candidate = None
                    self.phase = "opening"
                    self.deadline = now+8
                    keys.press("use")
            return

        offer = mission_offer.inspect(s,player,only=self.marker)
        if not offer:
            self.stop("Proposta diversa o non disponibile. Nessun Invio.")
            return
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
            if now > self.deadline:
                self.stop("Tempo scaduto. Verifica il diario.")
                return
            if not steam.get("pid") or steam.get("folder") != self.folder:
                raise PatchError("Sessione terminata.")
            change = self.phase=="return" or (self.phase=="arrive" and self.allow_move)
            with live._session(self.folder,change=change) as s:
                identity,pos = sdk.context(s,steam)
                if self.identity!=identity:
                    raise PatchError("Mappa o partita cambiata. Operazione interrotta.")
                if token is self.token:
                    self._observe(s,token,now,pos)
        except sdk.tp._ERRORS as exc:
            if self.token is token:
                self.stop(str(exc) if isinstance(exc,PatchError) else "Operazione interrotta. Verifica il diario.")
