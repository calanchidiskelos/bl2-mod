"""Verify and unpack an optional, user-supplied Willow2 SDK v3.8 ZIP locally."""
from hashlib import sha256
from io import BytesIO
import os
from pathlib import Path
import re
import stat
import tempfile
from zipfile import BadZipFile, ZipFile

from deathtrap import PatchError
import steam_bl2


_ARCHIVE = Path(__file__).resolve().parents[1] / "componenti" / "willow2-sdk.zip"
_SIZE = 12_812_753
_DIGEST = "e1862ddb282cf845369c9ca1ca70ac180d6104cce25d8a133557fc74e157b4c7"
_LOADER = "binaries/win32/plugins/pyunrealsdk.dll"
_LATER = "Chiudi BL2 per completare l’installazione locale di PythonSDK. F5 ripete il controllo."
_INVALID = "Serve lo ZIP ufficiale Willow2 SDK 3.8 integro. Nessun file installato."
_UNSAFE = "Percorso non sicuro o collegato. Installazione di PythonSDK annullata."
_CONFLICT = "Esistono file diversi da quelli dello ZIP. Nessun file sostituito."
_RESERVED = re.compile(r"(?:con|prn|aux|nul|com[1-9¹²³]|lpt[1-9¹²³])(?:\..*)?", re.I)


def _stat(path):
    try:
        info = path.lstat()
    except FileNotFoundError:
        return None
    if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400:
        raise PatchError(_UNSAFE)
    return info


def _verified():
    info = _stat(_ARCHIVE)
    if not info:
        raise PatchError(_INVALID)
    if _ARCHIVE.resolve() != _ARCHIVE or not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise PatchError(_UNSAFE)
    if info.st_size != _SIZE:
        raise PatchError(_INVALID)
    data = _ARCHIVE.read_bytes()
    if len(data) != _SIZE or sha256(data).hexdigest() != _DIGEST:
        raise PatchError(_INVALID)
    return data


def _closed(root):
    if steam_bl2._process_id(strict=True) is not None:
        return False
    info = steam_bl2.probe()
    if info.get("pid") is not None or info["status"] == "running":
        return False
    if (info["status"] != "installed" or info.get("build") != "9218157"
            or not info.get("folder") or Path(info["folder"]).resolve() != root
            or str(root).startswith(("\\\\", "//")) or root.resolve() != root):
        raise PatchError("Installazione Steam non verificata o in aggiornamento.")
    return True


def _relative(entry):
    name = entry.filename.removesuffix("/")
    parts = name.split("/")
    mode = stat.S_IFMT(entry.external_attr >> 16)
    if (entry.orig_filename != entry.filename or entry.external_attr & 0x400
            or mode not in (0, stat.S_IFDIR if entry.is_dir() else stat.S_IFREG)
            or re.search(r'[\\:*?"<>|\x00-\x1f]', name)
            or any(not part or part.endswith((".", " ")) or _RESERVED.fullmatch(part)
                   for part in parts)):
        raise PatchError(_UNSAFE)
    lower = name.casefold()
    if not (lower.startswith(("binaries/win32/", "sdk_mods/")) or
            entry.is_dir() and lower in ("binaries", "binaries/win32", "sdk_mods")):
        raise PatchError(_INVALID)
    if lower.endswith((".exe", ".cmd", ".bat", ".ps1", ".lnk", ".vbs", ".scr", ".url")):
        raise PatchError(_UNSAFE)
    return Path(*parts)


def _check_path(root, relative, directory=False):
    path = root
    for part in relative.parts:
        path /= part
        info = _stat(path)
        if info and (directory or path != root / relative) and not stat.S_ISDIR(info.st_mode):
            raise PatchError(_CONFLICT)
    if path.resolve() != path:
        raise PatchError(_UNSAFE)
    return info


def _plan(root, data):
    pending, files, directories = {}, set(), set()
    with ZipFile(BytesIO(data)) as archive:
        if len(archive.filelist) > 10000 or sum(i.file_size for i in archive.filelist) > 128 << 20:
            raise PatchError(_INVALID)
        for entry in archive.infolist():
            relative = _relative(entry)
            name = relative.as_posix().casefold()
            directories.update(p.as_posix().casefold() for p in relative.parents)
            info = _check_path(root, relative, entry.is_dir())
            if entry.is_dir():
                directories.add(name)
                continue
            if name in files or (name == _LOADER and not entry.file_size):
                raise PatchError(_INVALID)
            files.add(name)
            content = archive.read(entry)
            if info is None:
                pending[relative] = content
            elif (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
                  or info.st_size != len(content) or (root / relative).read_bytes() != content):
                raise PatchError(_CONFLICT)
    if files & directories or _LOADER not in files or not any(f.startswith("sdk_mods/") for f in files):
        raise PatchError(_INVALID)
    return pending


def install_if_available(root: Path) -> str:
    """Preflight every member and conflict before publishing any missing file."""
    try:
        _stat(_ARCHIVE.parent)
        if _stat(_ARCHIVE) is None:
            return ""
        if not _closed(root):
            return _LATER
        pending = _plan(root, _verified())
        if not pending:
            return "PythonSDK 3.8 già presente e verificato."
        if not _closed(root):
            return _LATER
        # Publish files at the root of Win32 last, after Python and the mod data.
        for relative in sorted(pending, key=lambda p: len(p.parts) == 3 and p.parts[0].lower() == "binaries"):
            content = pending[relative]
            target = root / relative
            if _check_path(root, relative) is not None:
                raise PatchError(_CONFLICT)
            target.parent.mkdir(parents=True, exist_ok=True)
            out = tempfile.NamedTemporaryFile(dir=target.parent, suffix=".tmp", delete=False)
            tmp = Path(out.name)
            try:
                with out:
                    out.write(content)
                if tmp.read_bytes() != content or _check_path(root, relative) is not None:
                    raise PatchError(_CONFLICT)
                if steam_bl2._process_id(strict=True) is not None:
                    return _LATER
                if os.name == "nt":
                    os.rename(tmp, target)  # On Windows, fails if the destination now exists.
                else:
                    os.link(tmp, target)
            finally:
                tmp.unlink(missing_ok=True)
        return "PythonSDK 3.8 installato dallo ZIP locale. Avvia BL2 per caricarlo."
    except (BadZipFile, NotImplementedError, EOFError) as exc:
        raise PatchError(_INVALID) from exc
    except OSError as exc:
        raise PatchError("Controllo o installazione di PythonSDK non riusciti. Verifica gli accessi.") from exc
