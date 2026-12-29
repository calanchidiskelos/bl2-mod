"""An opt-in, session-bound host. No saved preferences or simulated input."""
from collections import deque
from dataclasses import dataclass, field
from time import monotonic

import engine
import solo_bl2 as live
from deathtrap import PatchError


_BACKUP_INTERVAL = 15*60.
_BACKUP_RETRY = 60.
BACKUP_FAILURE = "Backup periodico non riuscito"
BACKUP_FAILED = BACKUP_FAILURE+". I salvataggi di BL2 restano invariati."
BACKUP_VERIFIED = "Backup periodico verificato."
_RECENT_LABELS = 8
_LOST = "Host permanente OFF. La partita è cambiata."
_WAIT = "Host permanente in attesa di un compagno."


def _snapshot_name():
    # A stable filename or batch digest suppresses duplicate success messages.
    return engine._backup().rsplit(" · ",1)[-1]


def _identity(data):
    with live._session(data["folder"]) as s:
        if s.pid!=data["pid"] or data["role"] not in ("host","solo"):
            raise PatchError(_LOST)
        player = live.authority_driver(s) or live.authority(s)
        signature = engine.Engine._session_stamp(s,player)
        zone = engine.Engine._loaded_zone(s,player)
        # Keep the controller, world, GRI, PRI and object indices. A pawn can
        # be replaced on travel and a lone host can switch net mode 0 <-> 2.
        if (zone and zone[2].startswith("MenuMap.")) or not all(signature[:4]):
            raise PatchError(_LOST)
        return signature[:4]+signature[5:],bool(zone)


@dataclass
class Hosting:
    identity: tuple
    inherited_gate: bool
    next_backup: float
    _recent: deque[str] = field(repr=False)
    waiting_until: float = 0.
    _note: str = ""
    _retrying: bool = False

    @property
    def note(self):
        # Keep the warning visible in F8 even if the roster or Raduno changes.
        return (self._note+" "+BACKUP_FAILED).strip() if self._retrying else self._note

    @note.setter
    def note(self,value):
        self._note = value

    @classmethod
    def begin(cls,data,core):
        before,ready = _identity(data)
        if not ready:
            raise PatchError("Attendi il caricamento della mappa.")
        initial = _snapshot_name()
        if _identity(data)!=(before,True):
            raise PatchError(_LOST)
        return cls(before,core.gate_active,monotonic()+_BACKUP_INTERVAL,
                   deque([initial],maxlen=_RECENT_LABELS))

    def verify(self,data):
        ready = False
        if data["role"]!="waiting":
            current,ready = _identity(data)
            if self.identity!=current:
                raise PatchError(_LOST)
        if not ready:
            now = monotonic()
            if not self.waiting_until:
                self.waiting_until = now+60.
            if now<self.waiting_until:
                self.note = "Host permanente in attesa del caricamento."
                return False
            raise PatchError(_LOST)
        self.waiting_until = 0.
        self.note = _WAIT if data["role"]=="solo" else "Host permanente attivo. Basta un giocatore al raduno."
        return True

    def backup(self):
        # Copy a stable on-disk save, never request a save or write to SaveData.
        now = monotonic()
        if now<self.next_backup:
            return ""
        try:
            name = _snapshot_name()
        except (ValueError,OSError):
            self.next_backup = now+_BACKUP_RETRY
            self._retrying = True
            return BACKUP_FAILED
        self.next_backup = now+_BACKUP_INTERVAL
        # Rechecking an unchanged archive also resolves a previous failure.
        recovered,self._retrying = self._retrying,False
        # Bound only the notification history. All saves are still checked
        # every interval, and older archives remain on disk for reuse.
        if name in self._recent:
            return BACKUP_VERIFIED if recovered else ""
        self._recent.append(name)
        return BACKUP_VERIFIED
