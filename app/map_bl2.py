"""Read-only, conservative map hints from Borderlands 2's local UE3 log."""

import ctypes
import os
import re
import stat
import time
from ctypes import wintypes
from datetime import datetime
from functools import lru_cache
from pathlib import Path
from level_files import loaded_maps, estimate


_TAIL = 1024 * 1024
_RECENT = 120
_START = re.compile(r"\bLog file open\b", re.I)
_END = re.compile(r"\b(?:Log file closed|Log closed|Exiting|Game engine shut down|"
                  r"appRequestExit|TravelFailure|LoadMap failed|Failed to load map)\b", re.I)
_WORLD = re.compile(r"\bBringing\s+World\s+(.{1,512}?)\s+up\s+for\s+play\b", re.I)
_TRAVEL = re.compile(r"\b(?:Browse|LoadMap|SeamlessTravel to)\s*:\s*(.{0,512})", re.I)
_MAP = re.compile(r"([a-z][a-z0-9_]{0,80}_p)\b", re.I | re.ASCII)
_MENU = re.compile(r"^(?:frontend|mainmenu|menumap|menu|entry|loader|loading|startup)"
                   r"(?:_p)?\b", re.I)
_CURRENT_NAMES = {"launch.log", "willowgame.log", "borderlands2.log"}


def _directory():
    docs = Path.home() / "Documents"
    if os.name == "nt":
        # CSIDL_PERSONAL with DONT_VERIFY honours a redirected Documents folder.
        buf = ctypes.create_unicode_buffer(260)
        if ctypes.windll.shell32.SHGetFolderPathW(None, 0x4005, None, 0, buf) == 0:
            docs = Path(buf.value)
    return docs / "My Games" / "Borderlands 2" / "WillowGame" / "Logs"


def _started(pid):
    """Return creation time for a live Borderlands2.exe, with metadata access only."""
    if os.name != "nt" or not isinstance(pid, int) or not 0 < pid < 2**32:
        return None
    win = ctypes.WinDLL("kernel32", use_last_error=True)
    H, D, F = wintypes.HANDLE, wintypes.DWORD, wintypes.FILETIME
    win.OpenProcess.argtypes = [D, wintypes.BOOL, D]
    win.OpenProcess.restype = H
    win.CloseHandle.argtypes = [H]
    win.QueryFullProcessImageNameW.argtypes = [H, D, wintypes.LPWSTR, ctypes.POINTER(D)]
    win.GetProcessTimes.argtypes = [H] + [ctypes.POINTER(F)] * 4
    handle = win.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not handle:
        return None
    try:
        buf = ctypes.create_unicode_buffer(32768)
        length = D(len(buf))
        if not win.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(length)):
            return None
        if Path(buf.value).name.casefold() != "borderlands2.exe":
            return None
        created, ended, kernel, user = F(), F(), F(), F()
        if not win.GetProcessTimes(handle, created, ended, kernel, user):
            return None
        if ended.dwHighDateTime or ended.dwLowDateTime:
            return None
        return ((created.dwHighDateTime << 32) + created.dwLowDateTime) / 10**7 - 11644473600
    finally:
        win.CloseHandle(handle)


def _local(path):
    # Do not hydrate cloud placeholders or follow UNC paths when polling.
    if str(path).startswith(("\\\\", "//")):
        return False
    info = path.stat()
    return not (getattr(info, "st_file_attributes", 0) &
                (stat.FILE_ATTRIBUTE_OFFLINE | 0x400000 | 0x40000))


def _latest():
    folder = _directory()
    if not _local(folder):
        return None
    logs = []
    for path in folder.glob("*.log"):
        name = path.name.casefold()
        if name not in _CURRENT_NAMES and not name.startswith("launch-backup"):
            continue
        if _local(path) and path.is_file():
            logs.append((path.stat().st_mtime_ns, name in _CURRENT_NAMES, path))
    return max(logs)[-1] if logs else None


def _parse(text):
    for line in reversed(text.splitlines()):
        if _END.search(line) or _START.search(line):
            break
        world = _WORLD.search(line)
        hit = world or _TRAVEL.search(line)
        if not hit:
            continue
        token = hit[1].split("?", 1)[0].strip().strip("\"'").replace("\\", "/").rsplit("/", 1)[-1]
        if _MENU.match(token):
            return "", "menu"
        match = _MAP.match(token)
        if not match:
            return "", "unknown"
        return match[1], "entered" if world else "loading"
    return "", "unknown"


@lru_cache(maxsize=4)
def _read(path, size, mtime_ns):
    """Key the small parsed result by file version. Never cache or report log text."""
    with path.open("rb") as stream:
        head = stream.read(4096)
        encoding = "utf-8-sig"
        if head.startswith(b"\xff\xfe") or head[1:128:2].count(0) > 24:
            encoding = "utf-16-le"
        elif head.startswith(b"\xfe\xff") or head[0:128:2].count(0) > 24:
            encoding = "utf-16-be"
        offset = max(0, size - _TAIL)
        stream.seek(offset - offset % 2)
        tail = stream.read(_TAIL + 2).decode(encoding, errors="replace")
    if offset:
        tail = tail.partition("\n")[2]
    header = head.decode(encoding, errors="replace")
    stamp = re.search(r"Log file open\s*,?\s*(\d{1,2}/\d{1,2}/\d{2,4}\s+\d{1,2}:\d{2}:\d{2})", header, re.I)
    opened = None
    if stamp:
        for fmt in ("%m/%d/%y %H:%M:%S", "%m/%d/%Y %H:%M:%S"):
            try:
                opened = datetime.strptime(stamp[1], fmt).timestamp()
                break
            except (ValueError, OSError, OverflowError):
                pass
    return (*_parse(tail), opened)


def _from_log(pid=None, log_path=None):
    """A 'live' map is only a recent, confirmed log hint, never a game control."""
    manual = log_path is not None
    data = {"map": "", "source": "manual" if manual else "none", "time": "", "file": "",
            "reason": "Nessun registro di Borderlands 2 disponibile."}
    try:
        path = Path(log_path) if manual else _latest()
        if not path or not _local(path) or not path.is_file():
            return data
        info = path.stat()
        area, state, opened = _read(path, info.st_size, info.st_mtime_ns)
        modified = info.st_mtime
        data.update({"map": area, "source": "manual" if manual else "history",
                     "time": datetime.fromtimestamp(modified).strftime("%d/%m/%Y %H:%M:%S"),
                     "file": path.name})
        if state == "menu":
            data["reason"] = "Il registro indica il menu o una schermata di caricamento."
        elif state == "unknown":
            data["reason"] = "Il registro non indica una mappa riconoscibile."
        elif state == "loading":
            data["reason"] = "Destinazione richiesta. Ingresso in mappa da confermare."
        elif manual:
            data["reason"] = "Ultimo ingresso rilevato nel file selezionato."
        else:
            data["reason"] = "Ultima mappa registrata. Sessione attuale non confermata."
            started = _started(pid)
            birth = getattr(info, "st_birthtime", None)
            stamp = opened if opened is not None else birth
            if (started is not None and stamp is not None and path.name.casefold() in _CURRENT_NAMES
                    and -1 <= stamp - started <= 90 and modified >= started
                    and 0 <= time.time() - modified <= _RECENT):
                data.update(source="live", reason="Ingresso confermato nel registro della sessione corrente.")
    except FileNotFoundError:
        pass
    except (OSError, ValueError, OverflowError, TypeError):
        data["reason"] = "Registro non leggibile. Riprova dopo il caricamento."
    return data


def detect(pid=None, log_path=None, folder=None):
    """Keep manually imported logs separate from a running game."""
    data = _from_log(pid, log_path)
    if log_path is not None or not pid or not folder:
        return data
    names = loaded_maps(folder, pid)
    if not names:
        if data["source"] == "history" and not data["map"]:
            data["reason"] = "Gioco attivo. Il registro non conferma ancora una mappa."
        return data
    when = datetime.now().strftime("%d/%m/%Y %H:%M:%S")
    if len(names) == 1:
        return {"source": "package", "map": names[0], "time": when, "file": "",
                "reason": "Il gioco sta usando il file della mappa. La posizione del personaggio resta sconosciuta."}
    latest = estimate(folder, pid, names, _started(pid))
    if data["source"] == "live" and data["map"].casefold() in {n.casefold() for n in names}:
        modified = datetime.strptime(data["time"], "%d/%m/%Y %H:%M:%S").timestamp()
        if not latest or modified >= latest[1] - 1:
            return data
    if latest:
        name, stamp = latest
        return {"source": "estimate", "map": name, "file": "",
                "time": datetime.fromtimestamp(stamp).strftime("%d/%m/%Y %H:%M:%S"),
                "reason": "Più mappe aperte. Stima basata sugli ultimi file usati. Può cambiare in ritardo."}
    return {"source": "transition", "map": "", "time": when, "file": "",
            "reason": "Il gioco ha più mappe aperte. Attendo un risultato univoco."}
