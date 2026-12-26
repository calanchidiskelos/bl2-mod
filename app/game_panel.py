"""Dock the live, windowed Steam viewport without coupling the two input queues.

A small companion watches the lifetime of the Monitor's pipe and Tk frame.
It also restores BL2 if the Monitor exits unexpectedly. No parenting, global
hotkeys, desktop capture, always-on-top window or synthetic input.
"""
import ctypes as ct
from ctypes import wintypes as w
import os
from pathlib import Path
from collections import deque
from threading import Thread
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
NO_IMAGE = "BL2 non invia immagini. Verifica il display del server o prova «Controlla host»."


def resolution(sw, sh):
    from server_watch import WINDOW_SIZES
    # BL2 persists 540 as 536. Prefer a 16:9 mode with both dimensions
    # aligned to 16 to avoid a second video reset after startup.
    return next(((x, y) for x, y in WINDOW_SIZES if x <= 1024 and x+50 <= sw and y+185 <= sh), None)


class Dock:
    """UI thread. Only start with a PID supplied by server_watch after validation."""
    def __init__(self, view, log, display=None):
        self.view, self.log = view, log
        self.worker = self.preview = None
        self.display = display
        self.frames = deque(maxlen=1)
        self.until = 0.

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
            return
        if self.display is not None:
            self.until = time.monotonic() + 45
            try:
                # The display helper is optional and isolated from the window
                # restorer. Only a local, one-frame pipe connects it to Tk.
                self.preview = subprocess.Popen(args + ["--preview"], stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW)
                w, h = map(int, args[-2:])
                length = len(f"P6\n{w} {h}\n255\n") + 3*w*h
                Thread(target=_read_frames, args=(self.preview.stdout, self.frames, length), daemon=True).start()
            except (OSError, subprocess.SubprocessError):
                self.until = 0.

    def control(self, enabled):
        if not self.worker or self.worker.poll() is not None:
            return False
        try:
            self.worker.stdin.write(b"1" if enabled else b"0")
            self.worker.stdin.flush()
            return True
        except (OSError, ValueError):
            return False

    def poll(self):
        if self.worker is not None and self.worker.poll() is not None:
            failed = self.worker.returncode != 0
            self.stop()
            if failed:
                self.log(_FALLBACK)
                if self.display:
                    self.display(None, _FALLBACK)
        elif self.worker and self.display:
            if not self.view.winfo_viewable():
                self.frames.clear()
                self.display(None, "Ripresa del gioco…")
                self.until = time.monotonic() + 8
            elif self.frames:
                self.display(self.frames.popleft(), "")
                self.until = time.monotonic() + 5
            elif self.until is not None and time.monotonic() >= self.until:
                self.display(None, NO_IMAGE)
                self.until = None

    def stop(self):
        preview, self.preview = self.preview, None
        self.frames = deque(maxlen=1)
        if preview:
            try:
                preview.stdin.close()
            except OSError:
                pass
        if self.display:
            self.display(None, "Avvio di Borderlands 2…")
        worker, self.worker = self.worker, None
        if worker:
            try:
                worker.stdin.close()
                worker.wait(timeout=.4)
            except (OSError, subprocess.TimeoutExpired):
                # Never kill the companion during restoration or a game loading screen.
                pass


def _read_frames(stream, frames, length):
    with stream:
        try:
            while True:
                data = stream.read(length)
                if len(data) != length:
                    break
                frames.append(data)
        except OSError:
            pass


class _Desktop:
    def __init__(self):
        self.u = u = ct.WinDLL("user32", use_last_error=True)
        self.g = g = ct.WinDLL("gdi32", use_last_error=True)
        h, b, i = w.HWND, w.BOOL, ct.c_int
        for func, result, args in (
                (u.GetClassNameW, i, [h, w.LPWSTR, i]),
                (u.GetWindowThreadProcessId, w.DWORD, [h, w.LPDWORD]),
                (u.GetWindowLongW, w.LONG, [h, i]),
                (u.SetWindowLongW, w.LONG, [h, i, w.LONG]),
                (u.GetWindowRect, b, [h, w.LPRECT]),
                (u.GetClientRect, b, [h, w.LPRECT]),
                (u.ClientToScreen, b, [h, w.LPPOINT]),
                (u.SetWindowRgn, i, [h, w.HANDLE, b]),
                (g.CreateRectRgn, w.HANDLE, [i, i, i, i]),
                (g.DeleteObject, b, [w.HANDLE]),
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

    def origin(self, hwnd):
        point = w.POINT()
        if not self.u.ClientToScreen(hwnd, ct.byref(point)):
            raise OSError()
        return point.x, point.y

    def clip(self, hwnd, bounds):
        region = self.g.CreateRectRgn(*bounds) if bounds else None
        if bounds and not region:
            raise OSError()
        if not self.u.SetWindowRgn(hwnd, region, True):
            if region:
                self.g.DeleteObject(region)
            raise OSError()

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
        self.offset = None

    def attach(self, target):
        api, hwnd = self.api, self.hwnd
        api.place(hwnd, _STILL | _HIDE)
        api.put(hwnd, _EXT, (self.ext | _TOOL) & ~_APP)
        api.put(hwnd, _STYLE, (self.style | _POPUP) & ~(_FRAME | _VISIBLE))
        api.place(hwnd, _NOZ | _FRAMECHANGED, (*target[:2], *self.size))

    def update(self, view, root, interactive=True):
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
                or api.rect(hwnd, True)[2:] != self.size):
            raise ValueError("BL2 ha cambiato modalità video.")
        if api.get(hwnd, _STYLE) & _FRAME:
            # Some BL2 builds recreate the caption when first shown. Leave
            # their window style alone and clip only the non-client border.
            x, y, width, height = api.rect(hwnd)
            cx, cy = api.origin(hwnd)
            dx, dy = cx-x, cy-y
            if not (0 <= dx <= 64 and 0 <= dy <= 128
                    and dx+self.size[0] <= width and dy+self.size[1] <= height):
                raise ValueError("Cornice di BL2 non riconosciuta.")
            if self.offset != (dx, dy):
                api.clip(hwnd, (dx, dy, dx+self.size[0], dy+self.size[1]))
                self.offset = dx, dy
            target = target[0]-dx, target[1]-dy, width, height
        elif self.offset is not None:
            api.clip(hwnd, None)
            self.offset = None
        # In preview mode the native surface stays just behind the Monitor.
        # Never give the game mouse focus for a click in the preview.
        if not interactive:
            if visible and u.GetForegroundWindow() == hwnd:
                # SW_HIDE relinquishes foreground ownership. A hide with
                # SWP_NOACTIVATE can leave UE3 holding the cursor indefinitely.
                u.ShowWindowAsync(hwnd, 0)
                return
            if not visible or u.GetWindow(hwnd, 3) != root or api.rect(hwnd) != target:
                api.place(hwnd, _NOSIZE | (0 if visible else _SHOW), target, root)
            return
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
        if self.offset is not None:
            try:
                api.clip(hwnd, None)
            except OSError:
                pass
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


def _follow(api, connected, parent, view, pid, size, interactive=lambda: True):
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
            surface.update(view, root, interactive())
            time.sleep(.033 if api.u.IsWindowVisible(view) else .1)
        return 0
    finally:
        if surface:
            surface.restore()


def _preview_target(api, view, root, pid, size):
    u = api.u
    if not u.IsWindowVisible(view) or u.IsIconic(root):
        return None
    rect = api.rect(view)
    if rect[2:] != size:
        return None
    hwnd = None
    for _ in range(32):
        hwnd = u.FindWindowExW(None, hwnd, _GAME, None)
        if not hwnd:
            break
        if (api.matches(hwnd, pid) and u.IsWindowVisible(hwnd) and not u.IsIconic(hwnd)
                and api.get(hwnd, _EXT) & (_TOOL | _TOPMOST | _APP) == _TOOL
                and api.rect(hwnd, True)[2:] == size):
            if api.get(hwnd, _STYLE) & _FRAME:
                outer = api.rect(hwnd)
                if outer[2:] != size and api.origin(hwnd) == rect[:2]:
                    return hwnd
            elif api.rect(hwnd) == rect:
                return hwnd
    return None


def _preview(api, connected, parent, view, pid, size):
    from contextlib import ExitStack
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from game_preview import Capture
    root = api.u.GetAncestor(view, 2)

    def alive():
        return root and connected() and api.pid(view) == parent and api.pid(root) == parent

    while alive():
        hwnd = _preview_target(api, view, root, pid, size)
        if not hwnd:
            time.sleep(.25)
            continue
        try:
            with ExitStack() as stack:
                origin = api.origin(hwnd) if api.get(hwnd, _STYLE) & _FRAME else None
                capture = Capture(stack, hwnd, size, origin)
                deadline = time.monotonic() + 6
                while alive() and time.monotonic() < deadline and _preview_target(api, view, root, pid, size) == hwnd:
                    time.sleep(.25)
                    data = capture.read()
                    if data and alive() and _preview_target(api, view, root, pid, size) == hwnd:
                        sys.stdout.buffer.write(data)
                        sys.stdout.buffer.flush()
                        deadline = time.monotonic() + 6
        except (AttributeError, OSError, ValueError):
            time.sleep(2)
    return 0


def _main():
    import msvcrt
    view, pid, width, height = map(int, sys.argv[1:5])
    if not view or pid <= 0 or not (800 <= width <= 1280 and 540 <= height <= 720):
        return 1
    pipe = w.HANDLE(msvcrt.get_osfhandle(sys.stdin.fileno()))
    peek = ct.WinDLL("kernel32").PeekNamedPipe

    def connected():
        return peek(pipe, None, 0, None, None, None)

    args = (_Desktop(), connected, os.getppid(), view, pid, (width, height))
    if sys.argv[5:] == ["--preview"]:
        return _preview(*args)
    enabled = False

    def interactive():
        nonlocal enabled
        available = w.DWORD()
        if peek(pipe, None, 0, None, ct.byref(available), None) and available.value:
            enabled = os.read(sys.stdin.fileno(), min(available.value, 64))[-1:] == b"1"
        return enabled

    return _follow(*args, interactive)


if __name__ == "__main__":
    sys.exit(_main())
