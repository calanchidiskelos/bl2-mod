"""Side-by-side updates of the portable monitor. Only an explicit launch starts it."""
from contextlib import contextmanager
import ctypes
from dataclasses import dataclass
from hashlib import sha256
import os
from pathlib import Path
import re
import subprocess
import tempfile

from deathtrap import PatchError
import github_release as gh
import save_backup
import server_watch


_NAME = re.compile(r"BL2-Mod-Server-([0-9]{1,6}\.[0-9]{1,6}\.[0-9]{1,6})\.exe", re.I | re.ASCII)
_LIMIT = 32 << 20
_CHANGED = "La versione o la cartella è cambiata. Premi Verifica."
_CONFLICT = "Esiste già un file diverso con quel nome. Spostalo e premi Verifica."
_BUSY = "Prima di aprire il monitor, chiudi BL2 e il monitor precedente sul server."
_LOCAL = "Verifica la cartella del monitor, lo spazio disponibile e i permessi di scrittura."


@dataclass(frozen=True)
class Offer:
    asset: gh.Setup
    current: str | None
    state: str

    @property
    def version(self):
        return self.asset.version


def _name(asset):
    if type(asset) is not gh.Setup:
        raise PatchError(_CHANGED)
    gh._validate(asset)
    name = f"BL2-Mod-Server-{asset.version}.exe"
    if not _NAME.fullmatch(name):
        raise PatchError(_CHANGED)
    return name


def _verify(data, asset):
    if (len(data) != asset.size or not data.startswith(b"MZ")
            or sha256(data).hexdigest() != asset.digest):
        raise PatchError(_CONFLICT)


def _versions(folder):
    for path in save_backup._directory(folder).iterdir():
        match = _NAME.fullmatch(path.name)
        if match and gh._VERSION.fullmatch(match[1]):
            save_backup._safe(path.lstat(), False)
            yield match[1]


def _inspect(folder, asset):
    try:
        target = folder / _name(asset)
        current = max(_versions(folder), key=gh._number, default=None)
        if current == asset.version:
            _verify(save_backup._read(target, _LIMIT)[1], asset)
            state = "ready"
        elif current and gh._number(current) > gh._number(asset.version):
            state = "older"
        else:
            state = "new"
        return Offer(asset, current, state)
    except PatchError:
        raise
    except (OSError, ValueError):
        raise PatchError(_LOCAL) from None


def check(folder, token=""):
    return _inspect(folder, gh.latest_server(token))


def install(folder, offer, token=""):
    # Recheck both the offer and the folder after the user's confirmation.
    if (offer.state != "new" or _inspect(folder, offer.asset) != offer
            or gh.latest_server(token) != offer.asset):
        raise PatchError(_CHANGED)
    data = gh.download_server(offer.asset, token)
    _verify(data, offer.asset)
    target = folder / _name(offer.asset)
    try:
        with tempfile.TemporaryDirectory(prefix=".bl2-server-", dir=folder) as temp:
            staged = Path(temp) / "monitor.part"
            with staged.open("xb") as file:
                file.write(data)
                file.flush()
                os.fsync(file.fileno())
            _verify(save_backup._read(staged, _LIMIT)[1], offer.asset)
            if _inspect(folder, offer.asset) != offer:
                raise PatchError(_CHANGED)
            # Atomic publication without replacing a file created by another updater.
            if os.name == "nt":
                staged.rename(target)
            else:
                os.link(staged, target)
        return _inspect(folder, offer.asset)
    except PatchError:
        raise
    except FileExistsError:
        raise PatchError(_CHANGED) from None
    except (OSError, ValueError):
        raise PatchError(_LOCAL) from None


@contextmanager
def _read_lock(path):
    """Keep write/delete sharing disabled across the hash check and CreateProcess."""
    from ctypes import wintypes as w
    dll = ctypes.WinDLL("kernel32", use_last_error=True)
    create = dll.CreateFileW
    create.argtypes = (w.LPCWSTR, w.DWORD, w.DWORD, w.LPVOID, w.DWORD, w.DWORD, w.HANDLE)
    create.restype = w.HANDLE
    close = dll.CloseHandle
    close.argtypes, close.restype = (w.HANDLE,), w.BOOL
    handle = create(str(path), 0x80000000, 1, None, 3, 0x00200000, None)
    if handle in (None, ctypes.c_void_p(-1).value):
        raise PatchError(_CHANGED)
    try:
        yield
    finally:
        close(handle)


def _busy(folder, windows):
    if windows.processes()[0]:
        return True
    find = ctypes.WinDLL("user32").FindWindowW
    find.argtypes, find.restype = (ctypes.c_wchar_p, ctypes.c_wchar_p), ctypes.c_void_p
    return any(find(None, f"BL2 Mod Server  ·  {v}") for v in _versions(folder))


def launch(folder, offer):
    if offer.state != "ready" or offer.current != offer.version:
        raise PatchError(_CHANGED)
    exe = folder / _name(offer.asset)
    try:
        windows = server_watch._Windows()
        with windows.lock(), _read_lock(exe):
            if _busy(folder, windows):
                raise PatchError(_BUSY)
            if _inspect(folder, offer.asset) != offer:
                raise PatchError(_CHANGED)
            subprocess.Popen([str(exe)], cwd=folder, shell=False, stdin=subprocess.DEVNULL,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except server_watch._Refused:
        raise PatchError(_BUSY) from None
    except OSError:
        raise PatchError("Impossibile aprire il monitor. Verifica il file e i permessi.") from None
