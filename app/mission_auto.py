"""One foreground-only BL2 conversation at a time. Never modify quest state."""
from threading import RLock
from time import monotonic

import mission_offer
from mission_keys import MissionKeys
import willow_console
from auto_collect import _process
from deathtrap import PatchError
import solo_bl2 as live


_WAIT = "Parla con un personaggio o apri una bacheca."
_CHANGED = "Partita cambiata. Accettazione automatica spenta."
_MANUAL = "Esito non verificato. Controlla il diario. Automazione spenta."
_OPENING = 4.
_ERRORS = live._ERRORS + (LookupError, TypeError, RuntimeError)


class SideQuests:
    def __init__(self):
        self._lock = RLock()
        self._owner = None
        self._epoch = 0
        self.note = self.title = self.last = ""
        self._reset()

    def _reset(self):
        self._candidate = None
        self._opening_until = None
        self._pending = None
        self._navigation = None
        self._sent = set()
        self._steps = 0

    @property
    def active(self):
        return self._owner is not None

    @staticmethod
    def _context(s, steam):
        if (s.pid != steam.get("pid") or steam.get("build") != "9218157"
                or steam.get("status") != "running"):
            raise PatchError(_CHANGED)
        pc,pawn,world = live.authority(s)
        return (_process(s),steam["folder"],pc,pawn,world)

    def start(self,steam,backup):
        with self._lock:
            if self.active:
                return self.note
            epoch = self._epoch
        if not steam.get("pid") or not steam.get("folder"):
            raise PatchError("Carica una partita in singolo o ospita una partita cooperativa.")
        with live._session(steam["folder"]) as s:
            owner = self._context(s,steam)
            mission_offer.journal(s,owner[-1])
            backup()
            if owner != self._context(s,steam):
                raise PatchError(_CHANGED)
        with self._lock:
            if epoch != self._epoch:
                return self.note
            self._reset()
            self.title = self.last = ""
            self.note = _WAIT
            self._owner = owner
        return "Backup verificato. Accettazione delle secondarie attiva."

    def stop(self,note="Accettazione delle secondarie spenta."):
        # Never wait for a long BL2 scan when the user requests cancellation.
        with self._lock:
            self._epoch += 1
            self._owner = None
            self.note = note
            self._reset()
            return note

    def _confirm(self,s,owner,now):
        sent,when = self._pending
        status = mission_offer.journal(s,owner[-1]).get(sent.mission)
        if status and status[0] in (1,2,3,4):
            self._pending = None
            self.last = "Accettata · " + sent.title
            self.note = "Diario aggiornato. Controllo le altre proposte."
        elif now-when > 5.:
            self.last = "Verifica manuale · " + sent.title
            self.stop(_MANUAL)
        else:
            self.note = "Attendo la conferma nel diario."

    def _observe(self,s,owner,now):
        if self._pending:
            self._confirm(s,owner,now)
            return
        if not live.in_foreground(s.pid):
            self.note = "Torna a Borderlands 2 per continuare."
            self._candidate = None
            return
        player = owner[2:]
        if self._opening_until is not None and now >= self._opening_until:
            self.stop("Proposta non verificabile. Riaprila e riattiva l’accettazione.")
            return
        try:
            offer = mission_offer.inspect(s,player,self._sent)
            closed = offer is None and mission_offer._screen(s,player[0]) is None
        except PatchError:
            # Scaleform may expose the dialog before its list is initialized.
            # Tolerate only initial reads, never a failed final check or a
            # failure after navigation or acceptance has sent any input.
            if self._steps or _process(s) != owner[0] or live.authority(s) != player:
                raise
            with self._lock:
                if self._owner is owner:
                    self._candidate = None
                    if self._opening_until is None:
                        self._opening_until = now + _OPENING
                    self.note = "Attendo il caricamento della proposta. Nessun comando inviato."
            return
        if offer is None:
            if closed:
                self._reset()
                self.note = _WAIT
            else:
                self._candidate = None
                self._opening_until = None
                self.note = "Nessuna secondaria disponibile da accettare qui."
            return
        self.title = offer.title
        if self._navigation:
            previous,when = self._navigation
            if previous == offer:
                if now-when > 4:
                    self.stop("La selezione non è cambiata. Automazione spenta.")
                return
            self._navigation = None
        if self._candidate is None or self._candidate[0] != offer or now-self._candidate[1] > 8:
            self.note = "Verifico la proposta in primo piano."
            self._candidate = offer,now
            return
        if now-self._candidate[1] < .45:
            return
        self._opening_until = None
        if self._steps >= 64:
            self.stop("Elenco non stabile. Controlla la bacheca manualmente.")
            return
        try:
            window = MissionKeys(s.pid)
        except PatchError as exc:
            self._candidate = None
            self.note = str(exc)
            return
        # A change in the selection, source, mission type or game mode cancels
        # the pending action. Only one key is ever sent before a fresh poll.
        if mission_offer.inspect(s,player,self._sent) != offer or _process(s) != owner[0]:
            self._candidate = None
            self.note = "La proposta è cambiata. Rileggo la lista."
            return
        current = live.authority(s)
        with self._lock:
            if self._owner is not owner:
                return
            if current != player:
                self.stop(_CHANGED)
                return
            self._candidate = None
            self._steps += 1
            if offer.action == "accept":
                self._sent.add(offer.mission)
                self._pending = offer,now
                self.note = "Attendo la conferma nel diario."
            else:
                self._navigation = offer,now
                self.note = "Cerco la prossima secondaria nella lista."
            try:
                window.press(offer.action)
            except PatchError:
                self.last = "Comando non confermato · " + offer.title
                self.stop(_MANUAL)

    def tick(self,steam):
        owner = self._owner
        if owner is None:
            return
        if not steam.get("pid") or steam.get("folder") != owner[1]:
            self.stop(_CHANGED)
            return
        try:
            with live._session(owner[1]) as s:
                if s.pid != steam["pid"] or _process(s) != owner[0]:
                    self.stop(_CHANGED)
                    return
                if live.authority_driver(s) == owner[2:]:
                    self._candidate = None
                    self.note = "In attesa del ritorno a piedi."
                    return
                if self._context(s,steam) != owner:
                    self.stop(_CHANGED)
                    return
                if steam.get("console_f6") and not willow_console.closed(s):
                    self._candidate = None
                    self.note = "Chiudi la console F6 per continuare."
                    return
                if self._owner is owner:
                    self._observe(s,owner,monotonic())
        except _ERRORS:
            if self._owner is owner:
                self.stop(_MANUAL if self._pending else "Lettura interrotta. Riattiva in singolo o come host.")
