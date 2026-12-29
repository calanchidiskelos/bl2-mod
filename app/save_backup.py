"""Local, content-addressed snapshots of BL2 character saves on disk."""
from hashlib import sha1, sha256
from io import BytesIO
import os
from pathlib import Path
import re
import stat
from struct import unpack_from
from time import time_ns
from zipfile import BadZipFile, ZipFile, ZipInfo
from zlib import crc32

import lzo1x
import map_bl2


_SAVE = re.compile(r"Save[0-9a-f]{1,8}\.sav", re.I | re.ASCII)
_STEAM = re.compile(r"[0-9]{1,20}")
_MAX_FILE = 16 * 1024 * 1024
_MAX_SAVES = 256
_MAX_BATCH = 128 * 1024 * 1024
_LIMIT = "Troppi salvataggi o dimensione totale eccessiva. Backup annullato."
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


class ReadConflict(ValueError):
    """A checked file was replaced while being read. No bytes were accepted."""


def _read(path, maximum, expected=None):
    _directory(path.parent)
    before = _stamp(path.lstat())
    if expected is not None and before != expected:
        raise ReadConflict(_BUSY)
    if not 0 < before[2] <= maximum:
        raise ValueError("File vuoto o di dimensione inattesa. Backup annullato.")
    with path.open("rb") as src:
        if _stamp(os.fstat(src.fileno())) != before:
            raise ReadConflict(_BUSY)
        data = src.read(before[2] + 1)
        if _stamp(os.fstat(src.fileno())) != before or len(data) != before[2]:
            raise ReadConflict(_BUSY)
    if _stamp(path.lstat()) != before:
        raise ReadConflict(_BUSY)
    return before, data


def _pair(main):
    stamps = {main: _stamp(main.lstat())}
    backup = main.with_suffix(main.suffix + ".bak")
    try:
        stamps[backup] = _stamp(backup.lstat())
    except FileNotFoundError:
        pass
    return stamps


def _capture(root):
    # Restrict the search to SaveData itself and its immediate Steam profiles.
    folders = [root] + [_directory(p) for p in root.iterdir() if _STEAM.fullmatch(p.name)]
    saves = {}
    for folder in folders:
        for path in folder.iterdir():
            if _SAVE.fullmatch(path.name):
                if len(saves) >= _MAX_SAVES:
                    raise ValueError(_LIMIT)
                saves[path] = _pair(path)
    if not saves:
        raise ValueError("Nessun salvataggio del personaggio trovato.")
    return saves


def _existing(target, data):
    """Recognize legacy interrupted writes without replacing unrelated files."""
    try:
        stamp = _stamp(target.lstat())
    except FileNotFoundError:
        return None
    saved = _read(target, len(data), stamp)[1] if stamp[2] else b""
    if saved == data:
        return True
    if data.startswith(saved):
        return False
    raise ValueError(_INVALID)


def _publish(target, data, main, stamps, items):
    # A crash may leave an unreferenced .part, never a partial final ZIP.
    temp = _directory(target.parent) / (os.urandom(16).hex() + ".part")
    stream = temp.open("xb")
    try:
        with stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        if _read(temp, len(data))[1] != data:
            raise ValueError(_INVALID)
        if _pair(main) != stamps or any(
                _read(path, _MAX_FILE, stamps[path])[1] != content for path, content in items.items()):
            raise ValueError(_BUSY)
        _directory(target.parent)
        try:
            # Both operations fail if a concurrent backup won the race.
            if os.name == "nt":
                temp.rename(target)
            else:
                os.link(temp, target)
        except FileExistsError:
            return False
        return True
    finally:
        temp.unlink(missing_ok=True)


def _copy(folder, main, stamps, *, verify_exit=False):
    items = {p: _read(p, _MAX_FILE, stamp)[1] for p, stamp in stamps.items()}
    if verify_exit:
        _verify_wsg(items[main])
    buffer = BytesIO()
    with ZipFile(buffer, "w") as archive:
        for path, content in items.items():
            # A fixed timestamp makes identical snapshots byte-for-byte identical.
            archive.writestr(ZipInfo(path.name), content)
    data = buffer.getvalue()
    with ZipFile(BytesIO(data)) as archive:
        if archive.namelist() != [p.name for p in items] or any(
                archive.read(path.name) != content for path, content in items.items()):
            raise ValueError(_INVALID)
    target = folder / f"{main.stem}-{sha256(data).hexdigest()[:20]}.zip"
    existing = _existing(target, data)
    if existing is False:
        # Leave the old truncated file intact and reuse the same recovery name on retries.
        target = target.with_name(target.stem + "-recupero.zip")
        existing = _existing(target, data)
    created = existing is None and _publish(target, data, main, stamps, items)
    if not existing and _existing(target, data) is not True:
        raise ValueError(_INVALID)
    return target.name, created


def _snapshot(all_characters):
    root = _directory(map_bl2._directory().parent / "SaveData")
    inventory = _capture(root)
    selected = inventory
    if not all_characters:
        newest = max(pair[p][3] for p, pair in inventory.items())
        selected = {p: pair for p, pair in inventory.items() if pair[p][3] == newest}
        if len(selected) != 1:
            raise ValueError("Più salvataggi hanno la stessa data. Salva il personaggio e riprova.")
    sizes = [stamp[2] for pair in selected.values() for stamp in pair.values()]
    if not all(0 < size <= _MAX_FILE for size in sizes):
        raise ValueError("File vuoto o di dimensione inattesa. Backup annullato.")
    if sum(sizes) > _MAX_BATCH:
        raise ValueError(_LIMIT)
    folder = _destination()
    # Bound memory to one character and its .bak, even with multiple Steam profiles.
    copies = [_copy(folder, main, stamps) for main, stamps in selected.items()]
    if _capture(_directory(root)) != inventory:
        raise ValueError(_BUSY)
    if len(copies) == 1:
        name, created = copies[0]
        note = "Backup creato e verificato" if created else "Backup già presente e verificato"
        return f"{note} · {name}"
    # Hosting recognises recent snapshots by the stable suffix after the separator.
    names = sorted(name for name, _ in copies)
    digest = sha256("\n".join(names).encode("ascii")).hexdigest()[:20]
    return f"Backup verificato per {len(copies)} salvataggi · {digest}"


def snapshot(*, all_characters=False) -> str:
    """Run only on explicit request. Never disclose account folders in diagnostics."""
    try:
        return _snapshot(all_characters)
    except BadZipFile:
        raise ValueError(_INVALID) from None
    except OSError:
        raise OSError("Backup non disponibile. Controlla le cartelle dei salvataggi e dei backup.") from None


def _verify_wsg(data):
    """Check the exact BL2 bytes going into the exit archive. Bound both decoders."""
    if sha1(data[20:]).digest() != data[:20]:
        raise ValueError(_INVALID)
    block = lzo1x.decode(data[24:], int.from_bytes(data[20:24], "big"))
    if (len(block) <= 19 or int.from_bytes(block[:4], "big") != len(block)-4
            or block[4:7] != b"WSG"):
        raise ValueError(_INVALID)
    version, checksum, size = unpack_from("<III", block, 7)
    if version != 2 or not 0 < size <= 1048576:
        raise ValueError(_INVALID)
    bits = ((byte >> shift) & 1 for byte in block[19:] for shift in range(7, -1, -1))
    nodes = iter(range(511))  # At most 256 byte values and 255 branches.

    def tree(depth):
        next(nodes)
        if depth > 255:
            raise ValueError(_INVALID)
        if not next(bits):
            return tree(depth+1), tree(depth+1)
        value = 0
        for _ in range(8):
            value = 2*value + next(bits)
        return value

    root = tree(0)
    decoded = bytearray()
    for _ in range(size):
        node = root
        while isinstance(node, tuple):
            node = node[next(bits)]
        decoded.append(node)
    if crc32(decoded) != checksum:
        raise ValueError(_INVALID)


class _ExitBaseline:
    """Local only. Do not include account paths in the representation or IPC."""
    def __init__(self):
        self.files = _capture(_directory(map_bl2._directory().parent / "SaveData"))
        self.at = time_ns()


def exit_baseline():
    """Capture immediately before asking the game to save and return to the menu."""
    try:
        return _ExitBaseline()
    except OSError:
        raise OSError("Impossibile verificare i salvataggi prima dell’uscita.") from None


def exit_backup(baseline, slot: int) -> str:
    """After MenuMap, verify a fresh write to the one unambiguous local slot."""
    if type(baseline) is not _ExitBaseline or type(slot) is not int or not 0 <= slot <= 0xffff:
        raise ValueError(_INVALID)
    try:
        root = _directory(map_bl2._directory().parent / "SaveData")
        current = _capture(root)
        matches = [p for p in current if int(p.stem[4:], 16) == slot]
        if len(matches) != 1 or current.keys() != baseline.files.keys():
            raise ValueError(_INVALID)
        main, = matches
        since = max(baseline.at, baseline.files[main][main][3])
        if not since < current[main][main][3] <= time_ns():
            raise ValueError(_INVALID)
        name, _ = _copy(_destination(), main, current[main], verify_exit=True)
        if _capture(_directory(root)) != current:
            raise ValueError(_BUSY)
        return name
    except (BadZipFile, StopIteration, ValueError):
        raise ValueError("Salvataggio dopo l’uscita non verificato. Controlla BL2.") from None
    except OSError:
        raise OSError("Backup dopo l’uscita non disponibile.") from None
