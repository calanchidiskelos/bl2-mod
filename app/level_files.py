"""Windows-only read-only hint for BL2 when Launch.log is still buffered.

Only top-level game map packages are eligible. No game memory is read.
FileProcessIdsUsingFileInformation is a system-reserved information class.
This optional probe yields no result if Windows declines it.
"""
import ctypes as ct
from ctypes import wintypes as wt
from functools import lru_cache
import os
from pathlib import Path
import re
import stat
import time

_MAP_PACKAGE = re.compile(r"[a-z][a-z0-9_]{0,80}_p\.upk", re.I | re.ASCII)
_ATTRIBUTES = 0x80
_SHARE_ALL = 1 | 2 | 4
_OPEN_EXISTING = 3
_FILE_PROCESS_IDS_USING_FILE_INFORMATION = 47
_MAX_IDS = 128
_SKIP = 0x400 | 0x1000 | 0x40000 | 0x400000  # Reparse point, offline, recall.
_FULL_SCAN_INTERVAL = 60
_SIDE_FILES = ("Audio", "Light", "Dynamic", "Combat", "FX", "Skybox", "VFX",
               "Mission", "Boss", "Terrain", "GD", "LD", "Raid", "Tundra")
_last = None


class _FileUsers(ct.Structure):
    _fields_ = [("count", wt.ULONG), ("pids", ct.c_size_t * _MAX_IDS)]


@lru_cache(maxsize=1)
def _api():
    win = ct.WinDLL("kernel32", use_last_error=True)
    nt = ct.WinDLL("ntdll", use_last_error=True)
    open_file = win.CreateFileW
    open_file.argtypes = [wt.LPCWSTR, wt.DWORD, wt.DWORD, ct.c_void_p,
                          wt.DWORD, wt.DWORD, wt.HANDLE]
    open_file.restype = wt.HANDLE
    close = win.CloseHandle
    close.argtypes, close.restype = [wt.HANDLE], wt.BOOL
    query = nt.NtQueryInformationFile
    query.argtypes = [wt.HANDLE, ct.c_void_p, ct.c_void_p, wt.ULONG, wt.ULONG]
    query.restype = wt.LONG
    return open_file, close, query


def _in_use(package, pid):
    """Test just the requested BL2 PID. No lists of processes leave this function."""
    open_file, close, query = _api()
    handle = open_file(str(package), _ATTRIBUTES, _SHARE_ALL, None, _OPEN_EXISTING, 0, None)
    if handle in (None, ct.c_void_p(-1).value):
        return False
    try:
        users = _FileUsers()
        iosb = (ct.c_size_t * 2)()
        status = query(handle, ct.byref(iosb), ct.byref(users), ct.sizeof(users),
                       _FILE_PROCESS_IDS_USING_FILE_INFORMATION)
        if status != 0 or users.count > _MAX_IDS:
            return False
        return any(users.pids[i] == pid for i in range(users.count))
    finally:
        close(handle)


def _local_item(p):
    meta = p.lstat()
    return not (getattr(meta, "st_file_attributes", 0) & _SKIP or stat.S_ISLNK(meta.st_mode))


def _directories(root):
    # Discard placeholders and symlinks before descending, including DLC subfolders.
    def local_tree(parent, *parts):
        for part in parts:
            parent = parent / part
            if not _local_item(parent) or not parent.is_dir():
                return None
        return parent

    try:
        base = local_tree(root, "WillowGame", "CookedPCConsole")
        if base:
            yield base
    except OSError:
        pass
    try:
        dlc = local_tree(root, "DLC")
        if dlc:
            for folder in dlc.iterdir():
                try:
                    path = local_tree(dlc, folder.name, "Lic", "Content")
                    if path:
                        yield path
                except OSError:
                    continue
    except OSError:
        return


@lru_cache(maxsize=2)
def _packages(root, pid):
    # The package list is fixed for the duration of a game process.
    found = []
    for directory in _directories(root):
        try:
            found.extend(f for f in directory.glob("*_P.upk")
                         if _MAP_PACKAGE.fullmatch(f.name) and _local_item(f) and f.is_file())
        except OSError:
            continue
    return tuple(found)


def _access_ns(path):
    try:
        return path.stat().st_atime_ns
    except OSError:
        return 0


def estimate(folder, pid, names, started):
    """BL2 may keep every level open. Require a distinct cluster in this run.

    The access time alone never selects a map. It must also be held by the game
    and at least two neighbouring level packages must show a matching load.
    """
    if not started or not names:
        return None
    packages = _packages(Path(folder), pid)
    ranked = sorted(((_access_ns(p) / 1e9, p) for p in packages if p.stem in names),
                    reverse=True)
    if not ranked:
        return None
    stamp, primary = ranked[0]
    if not started <= stamp <= time.time() + 1:
        return None
    # Ignore bulk file access (e.g. installation or a verification by Steam).
    if any(p != primary and abs(_access_ns(p) / 1e9 - stamp) < 3 for p in packages):
        return None
    matches = 0
    for suffix in _SIDE_FILES:
        side = primary.with_name(primary.stem[:-2] + "_" + suffix + ".upk")
        try:
            if not _local_item(side) or not -2 <= _access_ns(side) / 1e9 - stamp <= 15:
                continue
            if _in_use(side, pid):
                matches += 1
            if matches == 2:
                return primary.stem, stamp
        except (OSError, AttributeError, ValueError, TypeError):
            continue
    return None


def loaded_maps(folder, pid):
    """Return possible map names for an already detected game process."""
    global _last
    if os.name != "nt" or not folder or not isinstance(pid, int) or not 0 < pid < 2**32:
        _last = None
        return ()
    try:
        root = Path(folder)
        if (not root.is_absolute() or str(root).startswith("\\\\") or not _local_item(root)
                or not (root / "Binaries" / "Win32" / "Borderlands2.exe").is_file()):
            return ()
        # Check the few files in use and newly touched packages on each refresh.
        # Periodically re-scan for systems that don't maintain access times.
        files = _packages(root, pid)
        now = time.monotonic()
        stamps = tuple(_access_ns(p) for p in files)
        candidates = files
        scanned = now
        if _last and _last[:2] == (root, pid) and now - _last[2] < _FULL_SCAN_INTERVAL:
            previous, old_stamps = _last[3:]
            if previous or now - _last[2] < 14:
                scanned = _last[2]
                candidates = [p for p, old, new in zip(files, old_stamps, stamps)
                              if p in previous or old != new]
        hits = [p for p in candidates if _in_use(p, pid)]
        if not hits and candidates and candidates is not files:
            hits = [p for p in files if _in_use(p, pid)]
            scanned = now
        _last = root, pid, scanned, tuple(hits), stamps
        return tuple(sorted({p.stem for p in hits}))
    except (OSError, AttributeError, ValueError, TypeError):
        return ()
