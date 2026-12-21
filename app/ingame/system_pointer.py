"""Read the Windows cursor in the BL2 client without changing mouse state."""
import ctypes as ct
from ctypes import wintypes as w
from functools import lru_cache
import ntpath
import os


class _CursorInfo(ct.Structure):
    _fields_ = [("cbSize", w.DWORD), ("flags", w.DWORD),
                ("hCursor", w.HANDLE), ("ptScreenPos", w.POINT)]


_SHOWING, _SUPPRESSED = 1, 2
_API_ERRORS = (AttributeError, OSError, TypeError, ValueError, OverflowError, ct.ArgumentError)


def _connect(load):
    # The embedded interpreter's sys.executable need not identify the host.
    name = load("kernel32").GetModuleFileNameW
    name.argtypes, name.restype = [w.HMODULE, w.LPWSTR, w.DWORD], w.DWORD
    path = ct.create_unicode_buffer(32768)
    if not 0 < name(None, path, len(path)) < len(path):
        return None
    if ntpath.basename(path.value).casefold() != "borderlands2.exe":
        return None

    user = load("user32")
    for fn, args, result in (
        (user.GetForegroundWindow, [], w.HWND),
        (user.GetWindowThreadProcessId, [w.HWND, w.LPDWORD], w.DWORD),
        (user.GetCursorInfo, [ct.POINTER(_CursorInfo)], w.BOOL),
        (user.ScreenToClient, [w.HWND, w.LPPOINT], w.BOOL),
        (user.GetClientRect, [w.HWND, w.LPRECT], w.BOOL),
    ):
        fn.argtypes, fn.restype = args, result
    return user


@lru_cache(maxsize=1)
def _api():
    if os.name != "nt" or ct.sizeof(ct.c_void_p) != 4:
        return None
    try:
        return _connect(ct.WinDLL)
    except _API_ERRORS:
        return None


def sample():
    """Return client fractions, () to block pointing, or None for a virtual cursor."""
    user = _api()
    if user is None:
        return None
    try:
        hwnd = user.GetForegroundWindow()
        pid = w.DWORD()
        if not hwnd or not user.GetWindowThreadProcessId(hwnd, ct.byref(pid)) or pid.value != os.getpid():
            return ()
        info = _CursorInfo()
        info.cbSize = ct.sizeof(info)
        if not user.GetCursorInfo(ct.byref(info)):
            return None
        if not info.flags & _SHOWING or info.flags & _SUPPRESSED:
            return None
        point, rect = info.ptScreenPos, w.RECT()
        if not info.hCursor or not user.ScreenToClient(hwnd, ct.byref(point)):
            return ()
        if not user.GetClientRect(hwnd, ct.byref(rect)) or user.GetForegroundWindow() != hwnd:
            return ()
        if not (rect.left <= point.x < rect.right and rect.top <= point.y < rect.bottom):
            return ()
        return ((point.x - rect.left) / (rect.right - rect.left),
                (point.y - rect.top) / (rect.bottom - rect.top))
    except _API_ERRORS:
        return ()
