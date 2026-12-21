"""Confirm one already open BL2 side quest. No travel or changes to the player's view."""
from threading import RLock
from time import monotonic

import bl2_sdk as sdk
import mission_offer
from mission_keys import MissionKeys
import willow_console
from deathtrap import PatchError
import solo_bl2 as live


_CLOSED = "Proposta chiusa o cambiata. Nessun Invio. Verifica il diario."
_UNCERTAIN = "Invio non confermato nel diario. Controlla la proposta prima di riprovare."
_ERRORS = live._ERRORS + (LookupError, TypeError, RuntimeError)


class SingleQuest:
    def __init__(self):
        self.lock = RLock()
        self.token = None
        self.epoch = 0
        self.title = self.last = self.note = self.phase = ""
        self.candidate = None

    @property
    def active(self):
        return self.token is not None

    def stop(self,note=None):
        with self.lock:
            self.epoch += 1
            if note is None:
                note = ("Verifica interrotta dopo Invio. Controlla il diario."
                        if self.active and self.phase=="confirm" else "Selezione annullata.")
            self.token = self.candidate = None
            self.note = note
            return note

    def start(self,steam,quest,backup):
        with self.lock:
            if self.active:
                raise PatchError("Concludi la selezione in corso.")
            epoch = self.epoch
        if steam.get("role","solo") not in ("solo","host") or not quest.dialog:
            raise PatchError("Apri la proposta in singolo o da host e premi Aggiorna.")
        with live._session(steam["folder"]) as s:
            ident,pos = sdk.context(s,steam)
            marker = sdk.resolve(s,ident,pos,quest)
            offer = mission_offer.inspect(s,ident[1:4],only=marker)
            if not offer or offer.mission!=quest.mission or offer.title!=quest.title:
                raise PatchError(_CLOSED)
            mission_index = s._uint(marker.mission+0x20)
        backup()
        with self.lock:
            if self.epoch != epoch:
                return self.note
            self.epoch += 1
            self.identity, self.folder = ident,steam["folder"]
            self.marker, self.screen = marker,offer.screen
            self.mission_index = mission_index
            self.title, self.last = quest.title,""
            self.candidate = self.navigation = self.missing_since = None
            self.phase = "dialog"
            self.steps = 0
            self.deadline = monotonic()+30
            self.note = "Lascia aperta la proposta. Verifico la missione selezionata."
            self.token = object()
            return self.note

    def _recorded(self,s,token):
        mission = self.marker.mission
        mission_offer._identity(s,mission,"MissionDefinition")
        if s._uint(mission+0x20)!=self.mission_index or mission_offer._name(s,mission)!=self.title:
            raise PatchError("Missione cambiata. Controlla il diario.")
        status = mission_offer.journal(s,self.identity[3]).get(mission)
        if not status or status[0] not in (1,2,3,4):
            return False
        with self.lock:
            if self.token is token:
                self.last = "Accettata · " + self.title
                self.stop("Missione confermata nel diario.")
        return True

    def _observe(self,s,token,now):
        if self._recorded(s,token) or self.token is not token:
            return
        if now>=self.deadline:
            self.stop(_UNCERTAIN if self.phase=="confirm" else
                      "Tempo scaduto. Lascia BL2 in primo piano e riprova sulla proposta aperta.")
            return
        if self.phase=="confirm":
            return
        if self.missing_since is not None and now-self.missing_since >= 3:
            self.stop(_CLOSED)
            return
        if not live.in_foreground(s.pid):
            self.candidate = None
            self.note = "Premi F8 per tornare alla proposta in BL2."
            return
        player = self.identity[1:4]
        try:
            offer = mission_offer.inspect(s,player,only=self.marker)
        except PatchError:
            if live.authority(s)!=player:
                raise
            offer = None
        if not offer:
            # One unstable UI read is not a confirmation. Reacquire the same
            # dialog and two fresh samples, never press while it is missing.
            self.candidate = None
            if self.missing_since is None:
                self.missing_since = now
            self.note = "Proposta non leggibile. Nessun Invio."
            return
        if offer.screen != self.screen:
            self.stop(_CLOSED)
            return
        self.missing_since = None
        if self.navigation:
            if self.navigation[0] == offer:
                if now-self.navigation[1]>4:
                    self.stop("La selezione non è cambiata. Nessun altro comando.")
                return
            self.navigation = None
        if self.steps>=64:
            self.stop("Elenco instabile. Controlla la proposta in gioco.")
            return
        if not self.candidate or self.candidate[0]!=offer or now-self.candidate[1]>8:
            self.candidate = offer,now
            self.note = "Verifico la proposta selezionata."
            return
        if now-self.candidate[1] < .45:
            return
        self.candidate = None
        try:
            keys = MissionKeys(s.pid)
        except PatchError as exc:
            self.note = str(exc)
            return
        if (mission_offer.inspect(s,player,only=self.marker)!=offer
                or self._recorded(s,token) or live.authority(s)!=player):
            return
        with self.lock:
            if self.token is not token or monotonic()>=self.deadline or not live.in_foreground(s.pid):
                return
            if offer.action not in ("accept","up","down"):
                raise PatchError(_CLOSED)
            keys.press(offer.action)
            self.steps += 1
            if offer.action == "accept":
                self.phase = "confirm"
                self.note = "Invio trasmesso a BL2. Attendo conferma nel diario."
                self.deadline = monotonic()+8
            else:
                self.navigation = offer,now
                self.note = "Seleziono il titolo scelto nella proposta."

    def tick(self,steam):
        token = self.token
        if token is None:
            return
        try:
            if (not steam.get("pid") or steam.get("folder")!=self.folder
                    or steam.get("role","solo") not in ("solo","host")):
                raise PatchError("Sessione terminata o ruolo cambiato.")
            with live._session(self.folder) as s:
                identity,_ = sdk.context(s,steam)
                if self.identity!=identity:
                    raise PatchError("Mappa o partita cambiata. Operazione interrotta.")
                if steam.get("console_f6") and not willow_console.closed(s):
                    self.candidate = None
                    self.note = "Chiudi la console F6 per continuare."
                    return
                if token is self.token:
                    self._observe(s,token,monotonic())
        except _ERRORS as exc:
            if self.token is token:
                self.stop(str(exc) if isinstance(exc,PatchError) else "Operazione interrotta. Verifica il diario.")
