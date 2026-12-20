"""Read-only local Steam and process detection for Borderlands 2 (AppID 49520).

No Steam login or network requests. The two paths returned are for the desktop
UI only. Omit folder and exe from diagnostic reports.
"""
from __future__ import annotations

import ctypes
import os
import re
from pathlib import Path

_APP = "49520"
_MANIFEST = f"appmanifest_{_APP}.acf"
_GAME = "Borderlands 2"
_EXE = "Borderlands2.exe"
_BIN = Path("Binaries", "Win32", _EXE)
_INSTALLED = 0x4
_PAUSED = 0x200
_STAGING = 0x200000 | 0x400000  # Staging or committing.
_PENDING = 0x2 | 0x100 | _PAUSED | 0x400 | 0x1F0000 | _STAGING
_FIELDS = frozenset({
    "appid", "installdir", "buildid", "targetbuildid", "stateflags",
    "bytesdownloaded", "bytestodownload", "bytesstaged", "bytestostage",
})
_PAIR = re.compile(r'^\s*"([^"]+)"\s*"([^"]*)"')


def _process_id(strict=False):
    """Match the game itself, never the launcher. No process handle is opened."""
    if os.name != "nt":
        if strict:
            raise OSError("Controllo disponibile solo in Windows")
        return None
    from ctypes import wintypes as w

    class ProcessEntry(ctypes.Structure):
        _fields_ = [
            ("dwSize", w.DWORD), ("cntUsage", w.DWORD),
            ("th32ProcessID", w.DWORD), ("th32DefaultHeapID", ctypes.c_size_t),
            ("th32ModuleID", w.DWORD), ("cntThreads", w.DWORD),
            ("th32ParentProcessID", w.DWORD), ("pcPriClassBase", w.LONG),
            ("dwFlags", w.DWORD), ("szExeFile", w.WCHAR * 260),
        ]

    api = ctypes.WinDLL("kernel32", use_last_error=True)
    snapshot = api.CreateToolhelp32Snapshot
    snapshot.argtypes, snapshot.restype = (w.DWORD, w.DWORD), w.HANDLE
    first, following = api.Process32FirstW, api.Process32NextW
    for fn in (first, following):
        fn.argtypes, fn.restype = (w.HANDLE, ctypes.POINTER(ProcessEntry)), w.BOOL
    close = api.CloseHandle
    close.argtypes, close.restype = (w.HANDLE,), w.BOOL
    handle = snapshot(0x00000002, 0)  # TH32CS_SNAPPROCESS
    if handle in (None, ctypes.c_void_p(-1).value):
        if strict:
            raise ctypes.WinError(ctypes.get_last_error())
        return None
    try:
        entry = ProcessEntry()
        entry.dwSize = ctypes.sizeof(entry)
        ok = first(handle, ctypes.byref(entry))
        if not ok and strict:
            raise ctypes.WinError(ctypes.get_last_error())
        while ok:
            if entry.szExeFile.casefold() == _EXE.casefold():
                return int(entry.th32ProcessID)
            ok = following(handle, ctypes.byref(entry))
        if strict and ctypes.get_last_error() != 18:  # ERROR_NO_MORE_FILES
            raise ctypes.WinError(ctypes.get_last_error())
    finally:
        close(handle)
    return None


def _roots():
    if os.name == "nt":
        import winreg
        for hive, subkey, value in (
            (winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam", "SteamPath"),
            (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Valve\Steam", "InstallPath"),
            (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Valve\Steam", "InstallPath"),
        ):
            try:
                with winreg.OpenKey(hive, subkey) as key:
                    yield Path(winreg.QueryValueEx(key, value)[0])
            except (OSError, TypeError):
                pass
    for var in ("ProgramFiles(x86)", "ProgramFiles"):
        if os.environ.get(var):
            yield Path(os.environ[var]) / "Steam"


def _pairs(path):
    """Read Valve's line-oriented files with nesting, ignoring comments."""
    depth = 0
    try:
        with path.open(encoding="utf-8-sig", errors="replace") as stream:
            for line in stream:
                line = line.strip()
                if line.startswith("{"):
                    depth += 1
                elif line.startswith("}"):
                    depth -= 1
                elif pair := _PAIR.match(line):
                    yield depth, pair[1].casefold(), pair[2]
    except OSError:
        return


def _libraries():
    seen = set()
    for root in dict.fromkeys(_roots()):
        if not root.is_absolute() or root.drive.startswith("\\\\"):
            continue
        candidates = [root]
        for depth, key, value in _pairs(root / "steamapps" / "libraryfolders.vdf"):
            if (depth == 2 and key == "path") or (depth == 1 and key.isdecimal()):
                candidates.append(Path(value.replace("\\\\", "\\")))
        for library in candidates:
            if not library.is_absolute() or library.drive.startswith("\\\\") or library in seen:
                continue
            seen.add(library)
            yield library / "steamapps"


def _meta(apps):
    if apps is None:
        return {}
    # Depot fields repeat BytesDownloaded. Only the root counters are aggregate.
    values = {k: v for level, k, v in _pairs(apps / _MANIFEST)
              if level == 1 and k in _FIELDS}
    return values if values.get("appid") == _APP else {}


def _number(meta, key):
    value = meta.get(key, "")
    return int(value) if value.isascii() and value.isdecimal() and len(value) <= 24 else None


def _ratio(done, total):
    if not total or done is None:
        return None
    return min(100.0, 100.0 * done / total)


def _describe(apps, manual=None):
    meta = _meta(apps)
    if manual is not None:
        game = manual
    else:
        leaf = meta.get("installdir", _GAME)
        if Path(leaf).name != leaf or leaf in ("", ".", ".."):
            leaf = _GAME
        game = apps / "common" / leaf
    exe = game / _BIN
    found = exe.is_file()
    staging = bool(apps and (apps / "downloading" / _APP).is_dir())
    flags = _number(meta, "stateflags") or 0
    size = _number(meta, "bytestodownload") or None
    done = _number(meta, "bytesdownloaded")
    total_stage = _number(meta, "bytestostage") or None
    done_stage = _number(meta, "bytesstaged")
    pending = bool(flags & _PENDING)
    pending = pending or (not found and (staging or bool(size and not flags & _INSTALLED)))
    if pending:
        status = "updating" if found else "downloading"
        progress = _ratio(done, size)
        phase = "staging" if progress == 100 or flags & _STAGING else "downloading"
    else:
        status = "installed" if found else "missing"
        phase = "ready" if found else "absent"
        progress = 100.0 if found else None
    return {
        "status": status, "progress": progress,
        "downloaded": done, "target": size,
        "stage_progress": _ratio(done_stage, total_stage),
        "phase": phase, "paused": bool(pending and flags & _PAUSED),
        "build": str(_number(meta, "buildid") or ""),
        "target_build": str(_number(meta, "targetbuildid") or ""),
        "folder": str(game) if (found or meta or game.is_dir() or manual or pending) else "",
        "exe": str(exe) if found else "", "pid": None,
    }


def probe(folder=None):
    """Return a JSON-compatible snapshot. Optional folder overrides Steam discovery.

    A running process is matched by image name, independent of the selected
    installation path. The current build can differ from target_build.
    """
    if folder:
        game = Path(folder)
        if game.name.casefold() == _EXE.casefold():
            game = game.parent
        if game.name.casefold() == "win32" and game.parent.name.casefold() == "binaries":
            game = game.parent.parent
        apps = game.parent.parent if game.parent.name.casefold() == "common" else None
        result = _describe(apps, game)
    else:
        rank = {"missing": 0, "downloading": 1, "updating": 2, "installed": 3}
        result = max((_describe(apps) for apps in _libraries()),
                     key=lambda row: rank[row["status"]], default=None)
        if result is None:
            result = {
                "status": "missing", "progress": None, "downloaded": None,
                "target": None, "phase": "absent", "stage_progress": None,
                "paused": False, "build": "", "target_build": "",
                "folder": "", "exe": "", "pid": None,
            }
    result["pid"] = _process_id()
    if result["pid"] is not None:
        result["status"] = "running"
    return result
