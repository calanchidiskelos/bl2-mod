"""An opt-in, session-bound host. No saved preferences or simulated input."""
from dataclasses import dataclass, field
from time import monotonic

import engine
import solo_bl2 as live
from deathtrap import PatchError


_BACKUP_INTERVAL = 15*60.
_COPIES = 8
_LOST = "Host permanente OFF. La partita è cambiata."
_WAIT = "Host permanente in attesa di un compagno."


def _snapshot_name():
    # save_backup.snapshot returns a varying status followed by the same
    # content-addressed filename when an existing copy is verified again.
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
    _snapshots: set[str] = field(repr=False)
    waiting_until: float = 0.
    note: str = ""

    @property
    def copies(self):
        return len(self._snapshots)

    @classmethod
    def begin(cls,data,core):
        before,ready = _identity(data)
        if not ready:
            raise PatchError("Attendi il caricamento della mappa.")
        initial = _snapshot_name()
        if _identity(data)!=(before,True):
            raise PatchError(_LOST)
        return cls(before,core.gate_active,monotonic()+_BACKUP_INTERVAL,{initial})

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
        if now<self.next_backup or self.copies>=_COPIES:
            return ""
        self.next_backup = now+_BACKUP_INTERVAL
        try:
            name = _snapshot_name()
        except (ValueError,OSError):
            return "Backup periodico non riuscito. I salvataggi di BL2 restano invariati."
        if name in self._snapshots:
            return ""
        self._snapshots.add(name)
        return "Backup periodico verificato."
