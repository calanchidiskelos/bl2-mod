"""Dock the live, windowed Steam viewport without coupling the two input queues.

A small companion watches the lifetime of the Monitor's pipe and Tk frame.
It also restores BL2 if the Monitor exits unexpectedly. No parenting, global
hotkeys, screen capture, always-on-top window or synthetic input.
"""
import ctypes as ct
from ctypes import wintypes as w
import os
from pathlib import Path
import subprocess
import sys
import time

_GAME = "LaunchUnrealUWindowsClient"
_STYLE, _EXT = -16, -20
_POPUP, _FRAME, _VISIBLE = 0x80000000, 0x00CF0000, 0x10000000
_TOOL, _APP, _TOPMOST = 0x80, 0x40000, 8
_NOSIZE, _NOMOVE, _NOZ, _NOACTIVATE = 1, 2, 4, 16
_FRAMECHANGED, _SHOW, _HIDE = 32, 64, 128
_STILL = _NOMOVE | _NOSIZE | _NOZ
_FALLBACK = "Scheda Gioco non disponibile. Controlla la finestra di BL2. Il monitor resta attivo."


def resolution(sw, sh):
    from server_watch import WINDOW_SIZES
    return next(((x, y) for x, y in WINDOW_SIZES if x+50 <= sw and y+185 <= sh), None)


class Dock:
    """UI thread. Only start with a PID supplied by server_watch after validation."""
    def __init__(self, view, log):
        self.view, self.log = view, log
        self.worker = None

    def start(self, pid):
        self.stop()
        try:
            if type(pid) is not int or not 0 < pid < 2**32:
                raise ValueError()
            args = [sys.executable, "-B", "-I", "-S", "-X", "utf8", str(Path(__file__).resolve()),
                    str(self.view.winfo_id()), str(pid), str(int(self.view["width"])),
                    str(int(self.view["height"]))]
            self.worker = subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                                           stderr=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW)
        except (OSError, ValueError, subprocess.SubprocessError):
            self.log(_FALLBACK)

    def poll(self):
        if self.worker is not None and self.worker.poll() is not None:
            failed = self.worker.returncode != 0
            self.stop()
            if failed:
                self.log(_FALLBACK)

    def stop(self):
        worker, self.worker = self.worker, None
        if worker:
            try:
                worker.stdin.close()
                worker.wait(timeout=.4)
            except (OSError, subprocess.TimeoutExpired):
                # Never kill the companion during restoration or a game loading screen.
                pass


class _Desktop:
    def __init__(self):
        self.u = u = ct.WinDLL("user32", use_last_error=True)
        h, b, i = w.HWND, w.BOOL, ct.c_int
        for func, result, args in (
                (u.GetClassNameW, i, [h, w.LPWSTR, i]),
                (u.GetWindowThreadProcessId, w.DWORD, [h, w.LPDWORD]),
                (u.GetWindowLongW, w.LONG, [h, i]),
                (u.SetWindowLongW, w.LONG, [h, i, w.LONG]),
                (u.GetWindowRect, b, [h, w.LPRECT]),
                (u.GetClientRect, b, [h, w.LPRECT]),
                (u.GetAncestor, h, [h, w.UINT]),
                (u.GetWindow, h, [h, w.UINT]),
                (u.GetForegroundWindow, h, []),
                (u.FindWindowExW, h, [h, h, w.LPCWSTR, w.LPCWSTR]),
                (u.IsWindowVisible, b, [h]),
                (u.IsIconic, b, [h]),
                (u.ShowWindowAsync, b, [h, i]),
                (u.SetWindowPos, b, [h, h, i, i, i, i, w.UINT])):
            func.argtypes, func.restype = args, result
        u.SetProcessDPIAware()

    def pid(self, hwnd):
        pid = w.DWORD()
        self.u.GetWindowThreadProcessId(hwnd, ct.byref(pid))
        return pid.value

    def matches(self, hwnd, pid):
        name = ct.create_unicode_buffer(128)
        return (hwnd and self.pid(hwnd) == pid and
                self.u.GetClassNameW(hwnd, name, len(name)) and name.value == _GAME)

    def rect(self, hwnd, client=False):
        rect = w.RECT()
        read = self.u.GetClientRect if client else self.u.GetWindowRect
        if not read(hwnd, ct.byref(rect)):
            raise OSError()
        return rect.left, rect.top, rect.right-rect.left, rect.bottom-rect.top

    def get(self, hwnd, index):
        return self.u.GetWindowLongW(hwnd, index) & 0xffffffff

    def put(self, hwnd, index, value):
        ct.set_last_error(0)
        if not self.u.SetWindowLongW(hwnd, index, value) and ct.get_last_error():
            raise OSError()

    def place(self, hwnd, flags, rect=(0, 0, 0, 0), after=None):
        if not self.u.SetWindowPos(hwnd, after, *rect, _NOACTIVATE | flags):
            raise OSError()

    def find(self, pid, size):
        hwnd = None
        for _ in range(32):
            hwnd = self.u.FindWindowExW(None, hwnd, _GAME, None)
            if not hwnd:
                break
            if (self.matches(hwnd, pid) and self.u.IsWindowVisible(hwnd)
                    and not self.u.IsIconic(hwnd) and not self.get(hwnd, _EXT) & _TOPMOST
                    and self.get(hwnd, _STYLE) & _FRAME and self.rect(hwnd, True)[2:] == size):
                return hwnd


class _Surface:
    def __init__(self, api, hwnd, pid, size):
        self.api, self.hwnd, self.pid, self.size = api, hwnd, pid, size
        self.style, self.ext = api.get(hwnd, _STYLE), api.get(hwnd, _EXT)
        self.original = api.rect(hwnd)

    def attach(self, target):
        api, hwnd = self.api, self.hwnd
        api.place(hwnd, _STILL | _HIDE)
        api.put(hwnd, _EXT, (self.ext | _TOOL) & ~_APP)
        api.put(hwnd, _STYLE, (self.style | _POPUP) & ~(_FRAME | _VISIBLE))
        api.place(hwnd, _NOZ | _FRAMECHANGED, (*target[:2], *self.size))

    def update(self, view, root):
        api, hwnd = self.api, self.hwnd
        u = api.u
        visible = u.IsWindowVisible(hwnd)
        target = api.rect(view)
        if not u.IsWindowVisible(view) or u.IsIconic(root) or target[2:] != self.size:
            if visible:
                api.place(hwnd, _STILL | _HIDE)
            return
        if u.IsIconic(hwnd):
            return
        if (api.get(hwnd, _EXT) & (_TOPMOST | _TOOL | _APP) != _TOOL
                or api.get(hwnd, _STYLE) & _FRAME or api.rect(hwnd, True)[2:] != self.size):
            raise ValueError("BL2 ha cambiato modalità video.")
        # Immediately above the Monitor, even when another app covers both.
        # Never promote a background app to the foreground or to the topmost band.
        prev = u.GetWindow(root, 3)  # GW_HWNDPREV
        if prev != hwnd and u.GetForegroundWindow() == hwnd:
            api.place(root, _NOSIZE | _NOMOVE, after=hwnd)
            prev = hwnd
        flags = _NOSIZE | (0 if visible else _SHOW)
        if prev == hwnd:
            if visible and api.rect(hwnd) == target:
                return
            flags |= _NOZ
            prev = None
        elif prev and api.get(prev, _EXT) & _TOPMOST:
            prev = None  # HWND_TOP, not HWND_TOPMOST
        api.place(hwnd, flags, target, prev)

    def restore(self):
        api, hwnd = self.api, self.hwnd
        if not api.matches(hwnd, self.pid):
            return
        # Attempt every step, including showing the game, even on partial attach.
        for func, args in ((api.place, (hwnd, _STILL | _HIDE)),
                           (api.put, (hwnd, _EXT, self.ext)),
                           (api.put, (hwnd, _STYLE, self.style & ~_VISIBLE)),
                           (api.place, (hwnd, _NOZ | _FRAMECHANGED | _SHOW, self.original))):
            try:
                func(*args)
            except OSError:
                if args[-1] == self.original and api.matches(hwnd, self.pid):
                    api.u.ShowWindowAsync(hwnd, 4)  # SW_SHOWNOACTIVATE


def _follow(api, connected, parent, view, pid, size):
    root = api.u.GetAncestor(view, 2)  # GA_ROOT
    if not root or api.pid(root) != parent or api.pid(view) != parent:
        return 1
    deadline = time.monotonic() + 120
    surface = None
    try:
        while connected() and api.pid(view) == parent and api.pid(root) == parent:
            if surface and not api.matches(surface.hwnd, pid):
                surface = None  # No longer our HWND. Steam can recreate the viewport.
                deadline = time.monotonic() + 30
            if not surface:
                hwnd = api.find(pid, size)
                if not hwnd:
                    if time.monotonic() > deadline:
                        return 1
                    time.sleep(.025)
                    continue
                surface = _Surface(api, hwnd, pid, size)
                surface.attach(api.rect(view))
            surface.update(view, root)
            time.sleep(.033 if api.u.IsWindowVisible(view) else .1)
        return 0
    finally:
        if surface:
            surface.restore()


def _main():
    import msvcrt
    view, pid, width, height = map(int, sys.argv[1:])
    if not view or pid <= 0 or not (800 <= width <= 1280 and 540 <= height <= 720):
        return 1
    pipe = w.HANDLE(msvcrt.get_osfhandle(sys.stdin.fileno()))
    peek = ct.WinDLL("kernel32").PeekNamedPipe

    def connected():
        return peek(pipe, None, 0, None, None, None)

    return _follow(_Desktop(), connected, os.getppid(), view, pid, (width, height))


if __name__ == "__main__":
    sys.exit(_main())
