"""Manual, local snapshot of the newest BL2 Steam character save on disk."""
from hashlib import sha256
from io import BytesIO
import os
from pathlib import Path
import re
import stat
from zipfile import BadZipFile, ZipFile, ZipInfo

import map_bl2


_SAVE = re.compile(r"Save[0-9a-f]{1,8}\.sav", re.I | re.ASCII)
_STEAM = re.compile(r"[0-9]{1,20}")
_MAX_FILE = 16 * 1024 * 1024
_UNSAFE = "Backup annullato. Serve un percorso locale senza collegamenti."
_BUSY = "Salvataggio in corso o cambiato. Attendi qualche secondo e riprova."
_INVALID = "Copia non verificata. I salvataggi originali restano invariati."


def _safe(info, directory):
    # Reject junctions and offline cloud placeholders before opening any files.
    flags = getattr(info, "st_file_attributes", 0)
    if flags & (0x400 | 0x1000 | 0x40000 | 0x400000):
        raise ValueError(_UNSAFE)
    if directory:
        if not stat.S_ISDIR(info.st_mode):
            raise ValueError(_UNSAFE)
    elif not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise ValueError(_UNSAFE)


def _directory(path):
    if not path.is_absolute() or str(path).startswith(("\\\\", "//")) or ".." in path.parts:
        raise ValueError(_UNSAFE)
    for folder in (*reversed(path.parents), path):
        _safe(folder.lstat(), True)
    if path.resolve(strict=True) != path:
        raise ValueError(_UNSAFE)
    return path


def _destination():
    folder = _directory(Path(os.environ.get("LOCALAPPDATA", "")))
    for name in ("BL2 Mod", "Backup", "Salvataggi"):
        folder = folder / name
        try:
            _safe(folder.lstat(), True)
        except FileNotFoundError:
            folder.mkdir()
        _directory(folder)
    return folder


def _stamp(info):
    _safe(info, False)
    # Windows stat and fstat may report different ctimes for the same file.
    return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns,
            getattr(info, "st_birthtime_ns", info.st_ctime_ns))


def _read(path, maximum, expected=None):
    _directory(path.parent)
    before = _stamp(path.lstat())
    if expected is not None and before != expected:
        raise ValueError(_BUSY)
    if not 0 < before[2] <= maximum:
        raise ValueError("File vuoto o di dimensione inattesa. Backup annullato.")
    with path.open("rb") as src:
        if _stamp(os.fstat(src.fileno())) != before:
            raise ValueError(_BUSY)
        data = src.read(before[2] + 1)
        if _stamp(os.fstat(src.fileno())) != before or len(data) != before[2]:
            raise ValueError(_BUSY)
    if _stamp(path.lstat()) != before:
        raise ValueError(_BUSY)
    return before, data


def _capture(root):
    # Restrict the search to SaveData itself and its immediate Steam profiles.
    folders = [root] + [_directory(p) for p in root.iterdir() if _STEAM.fullmatch(p.name)]
    saves = [(p, _stamp(p.lstat())) for folder in folders for p in folder.iterdir()
             if _SAVE.fullmatch(p.name)]
    if not saves:
        raise ValueError("Nessun salvataggio del personaggio trovato.")
    newest = max(stamp[3] for _, stamp in saves)
    recent = [(p, stamp) for p, stamp in saves if stamp[3] == newest]
    if len(recent) != 1:
        raise ValueError("Più salvataggi hanno la stessa data. Salva il personaggio e riprova.")
    main, stamp = recent[0]
    items = {main: _read(main, _MAX_FILE, stamp)}
    backup = main.with_suffix(main.suffix + ".bak")
    try:
        backup_stamp = _stamp(backup.lstat())
    except FileNotFoundError:
        return items
    items[backup] = _read(backup, _MAX_FILE, backup_stamp)
    return items


def _snapshot():
    root = _directory(map_bl2._directory().parent / "SaveData")
    items = _capture(root)
    buffer = BytesIO()
    with ZipFile(buffer, "w") as archive:
        for path, (_, content) in items.items():
            # A fixed timestamp makes identical snapshots byte-for-byte identical.
            archive.writestr(ZipInfo(path.name), content)
    data = buffer.getvalue()
    digest = sha256(data).hexdigest()
    folder = _destination()
    target = folder / f"{next(iter(items)).stem}-{digest[:20]}.zip"
    if _capture(_directory(root)) != items:
        raise ValueError(_BUSY)
    _directory(folder)
    try:
        stream = target.open("xb")
    except FileExistsError:
        note = "Backup già presente e verificato"
    else:
        with stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        note = "Backup creato e verificato"
    _, saved = _read(target, len(data))
    if saved != data:
        raise ValueError(_INVALID)
    with ZipFile(BytesIO(saved)) as archive:
        if archive.namelist() != [p.name for p in items] or any(
                archive.read(path.name) != content for path, (_, content) in items.items()):
            raise ValueError(_INVALID)
    return f"{note} · {target.name}"


def snapshot() -> str:
    """Run only on explicit request. Never disclose account folders in diagnostics."""
    try:
        return _snapshot()
    except BadZipFile:
        raise ValueError(_INVALID) from None
    except OSError:
        raise OSError("Backup non disponibile. Controlla le cartelle dei salvataggi e dei backup.") from None
