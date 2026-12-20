"""Fixed local preferences, short-lived SDK heartbeat and single-player guard."""
from dataclasses import asdict, fields
import json
import mmap
import os
from pathlib import Path
import struct
import tempfile
import time

_NAMES = {"loot", "mobs", "gate"}
_RECORD = struct.Struct("<4sIQ")
_TTL = 3_000_000_000


def _path(name):
    folder = Path(os.environ.get("LOCALAPPDATA", ""))
    if name not in _NAMES or not folder.is_absolute() or str(folder).startswith(("\\\\", "//")):
        raise ValueError("Percorso locale non disponibile.")
    root = folder.resolve() / "BL2 Mod"
    path = root / (name + ".local.json")
    if path.resolve() != path or path.is_symlink() or root.is_symlink():
        raise ValueError("File di preferenze collegato.")
    return path


def read(name, cls):
    path = _path(name)
    if not path.exists():
        return cls()
    if not path.is_file() or path.stat().st_size > 2048:
        raise ValueError("File di preferenze non valido.")
    values = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(values, dict) or set(values) != {f.name for f in fields(cls)}:
        raise ValueError("Preferenze incomplete.")
    return cls(**values)


def write(name, choice):
    path = _path(name)
    path.parent.mkdir(parents=True, exist_ok=True)
    data = json.dumps(asdict(choice), sort_keys=True, indent=2).encode("utf-8")
    stream = tempfile.NamedTemporaryFile(dir=path.parent, suffix=".tmp", delete=False)
    tmp = Path(stream.name)
    try:
        with stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        if _path(name) != path:
            raise ValueError("Percorso cambiato.")
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def _mapping(name, pid):
    if os.name != "nt" or name not in _NAMES or type(pid) is not int or not 0 < pid < 2**32:
        raise ValueError("Sessione locale non valida.")
    return mmap.mmap(-1, _RECORD.size, tagname=f"Local\\BL2Mod.1.{name}.{pid}")


def ready(name, pid):
    try:
        with _mapping(name, pid) as page:
            magic, owner, updated = _RECORD.unpack_from(page)
        return magic == b"BL2M" and owner == pid and 0 <= time.monotonic_ns() - updated < _TTL
    except (ValueError, OSError, OverflowError):
        return False


def solo(engine, get_pc):
    """Use only the current local host, with exactly one active player."""
    try:
        pc = get_pc(possibly_loading=True)
        world = engine.GetCurrentWorldInfo()
        if (not pc or not world or pc.WorldInfo != world or pc.bDeleteMe or not pc.Pawn
                or pc.Pawn.bDeleteMe or pc.Pawn.WorldInfo != world
                or str(pc.Pawn.Class.Name) != "WillowPlayerPawn"
                or int(world.NetMode) not in (0, 2) or not world.GRI or len(engine.GamePlayers) != 1):
            return None
        players = list(world.GRI.PRIArray)
        if len(players) == 1 and players[0] and players[0] == pc.PlayerReplicationInfo:
            return pc, world
    except (AttributeError, IndexError, ReferenceError, RuntimeError, TypeError, ValueError):
        pass
    return None


class Config:
    """Poll only while the SDK module is enabled. Never execute config content."""
    def __init__(self, name, cls):
        self.name, self.cls = name, cls
        self.page = None
        self.next = 0
        self.value = cls()

    def tick(self):
        now = time.monotonic()
        if now >= self.next:
            self.next = now + .65
            try:
                self.value = read(self.name, self.cls)
            except (OSError, ValueError, TypeError, RuntimeError):
                self.value = self.cls()
            try:
                if self.page is None:
                    self.page = _mapping(self.name, os.getpid())
                self.page[:] = _RECORD.pack(b"BL2M", os.getpid(), time.monotonic_ns())
            except (OSError, ValueError, OverflowError):
                pass
        return self.value

    def close(self):
        self.next = 0
        self.value = self.cls()
        if self.page is not None:
            self.page[:] = bytes(_RECORD.size)
            self.page.close()
            self.page = None
