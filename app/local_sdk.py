"""Install the pinned Willow2 Mod Manager release from cache or official GitHub."""
from hashlib import sha256
from http.client import HTTPException
from io import BytesIO
import os
from pathlib import Path
import re
import stat
import tempfile
import time
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener
from zipfile import BadZipFile, ZipFile

from deathtrap import PatchError
import steam_bl2


_ARCHIVE = Path(__file__).resolve().parents[1] / "componenti" / "willow2-sdk.zip"
_URL = "https://github.com/bl-sdk/willow2-mod-manager/releases/download/v3.8/willow2-sdk.zip"
_HOSTS = {"github.com", "release-assets.githubusercontent.com", "objects.githubusercontent.com"}
_SIZE = 12_812_753
_DIGEST = "e1862ddb282cf845369c9ca1ca70ac180d6104cce25d8a133557fc74e157b4c7"
_LOADER = "binaries/win32/plugins/pyunrealsdk.dll"
_LATER = "Chiudi BL2 per installare PythonSDK. Tieni aperto il pannello o riprova con F5."
_INVALID = "Serve lo ZIP ufficiale Willow2 SDK 3.8 integro. Nessun file installato."
_NETWORK = "Download di PythonSDK interrotto. Verifica la connessione e riprova con F5."
_SOURCE = "Origine del download di PythonSDK non riconosciuta. Operazione annullata."
_CACHE_ERROR = "Impossibile salvare PythonSDK. Verifica la cartella componenti e riprova con F5."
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


def _check_url(url):
    parts = urlsplit(url)
    if parts.scheme != "https" or parts.netloc.lower() not in _HOSTS:
        raise PatchError(_SOURCE)


class _ReleaseRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        _check_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _check_bytes(data):
    if len(data) != _SIZE or sha256(data).hexdigest() != _DIGEST:
        raise PatchError(_INVALID)
    return data


def _fetch():
    """Fetch only one release. Keep partial or unverified bytes off disk."""
    request = Request(_URL, headers={"User-Agent": "BL2-Mod", "Accept-Encoding": "identity"})
    try:
        deadline = time.monotonic() + 120
        with build_opener(_ReleaseRedirect()).open(request, timeout=20) as response:
            _check_url(response.geturl())
            size = response.headers.get("Content-Length")
            if response.status != 200 or (size is not None and size != str(_SIZE)):
                raise PatchError(_INVALID)
            data = bytearray()
            while len(data) <= _SIZE:
                if time.monotonic() > deadline:
                    raise PatchError(_NETWORK)
                chunk = response.read(min(128 * 1024, _SIZE + 1 - len(data)))
                if not chunk:
                    break
                data.extend(chunk)
            return _check_bytes(bytes(data))
    except HTTPError as exc:
        exc.close()
        raise PatchError(f"Download di PythonSDK non riuscito (HTTP {exc.code}). Riprova con F5.") from exc
    except (OSError, HTTPException) as exc:
        raise PatchError(_NETWORK) from exc


def _cache_folder():
    folder = _ARCHIVE.parent
    info = _stat(folder)
    if (info and not stat.S_ISDIR(info.st_mode)) or folder.resolve() != folder:
        raise PatchError(_UNSAFE)
    return folder


def _download():
    _cache_folder()
    data = _check_bytes(_fetch())
    folder = _cache_folder()
    folder.mkdir(exist_ok=True)
    out = tempfile.NamedTemporaryFile(dir=folder, suffix=".tmp", delete=False)
    tmp = Path(out.name)
    try:
        with out:
            out.write(data)
            out.flush()
            os.fsync(out.fileno())
        _cache_folder()
        if _stat(_ARCHIVE) is None:
            try:
                if os.name == "nt":
                    os.rename(tmp, _ARCHIVE)
                else:
                    os.link(tmp, _ARCHIVE)
            except FileExistsError:
                pass  # Another panel may have finished first. Recheck below.
    finally:
        tmp.unlink(missing_ok=True)
    _verified()


def _verified():
    info = _stat(_ARCHIVE)
    if not info:
        raise PatchError(_INVALID)
    if _ARCHIVE.resolve() != _ARCHIVE or not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise PatchError(_UNSAFE)
    if info.st_size != _SIZE:
        raise PatchError(_INVALID)
    return _check_bytes(_ARCHIVE.read_bytes())


def ensure_installed(root: Path, progress=None) -> str:
    """Called only by file automation, never by startup diagnostics or a mod toggle."""
    try:
        loader = _check_path(root, Path("Binaries/Win32/Plugins/pyunrealsdk.dll"))
        if loader and not stat.S_ISREG(loader.st_mode):
            raise PatchError(_CONFLICT)
        if loader and not _ARCHIVE.is_file():
            return "PythonSDK già presente."
        if not _closed(root):
            return "PythonSDK già presente." if loader else _LATER
        _cache_folder()
        if _stat(_ARCHIVE) is None:
            if progress:
                progress("Download di PythonSDK 3.8 da GitHub in corso…")
            _download()
        if progress:
            progress("Verifica e installazione di PythonSDK 3.8 in corso…")
        return install_if_available(root) or "Archivio di PythonSDK non trovato. Riprova con F5."
    except OSError as exc:
        raise PatchError(_CACHE_ERROR) from exc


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
        return "PythonSDK 3.8 installato. Avvia BL2 per caricarlo."
    except (BadZipFile, NotImplementedError, EOFError) as exc:
        raise PatchError(_INVALID) from exc
    except OSError as exc:
        raise PatchError("Controllo o installazione di PythonSDK non riusciti. Verifica gli accessi.") from exc
