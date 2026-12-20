"""Local data-only preferences. No saved action activates a game change."""
from dataclasses import asdict, fields
import json
import os
from pathlib import Path
import tempfile

_NAMES = {"farm"}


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
