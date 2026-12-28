"""Keep the monitored BL2 window hidden without embedding it or capturing input."""
import ctypes as ct
from ctypes import wintypes as w
import os
from pathlib import Path
import subprocess
import sys
from time import sleep


_GAME = "LaunchUnrealUWindowsClient"
_HIDE, _SHOW = 0, 4  # SW_HIDE also deactivates BL2. Restore without activating.


class Background:
    def __init__(self, log):
        self.log = log
        self.worker = None
        self.visible = False

    def start(self, pid):
        self.stop()
        try:
            args = [sys.executable, "-B", "-I", "-S", "-X", "utf8", str(Path(__file__).resolve()), str(pid)]
            self.worker = subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                                           stderr=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW)
        except (OSError, ValueError, subprocess.SubprocessError):
            self.log("Avvio in background non disponibile. BL2 resta in finestra.")

    def toggle(self):
        if self.worker:
            try:
                self.worker.stdin.write(b"0" if self.visible else b"1")
                self.worker.stdin.flush()
                self.visible = not self.visible
            except (OSError, ValueError):
                self.stop()
                self.log("Controllo finestra interrotto.")

    def poll(self):
        if self.worker and (code := self.worker.poll()) is not None:
            self.stop()
            if code:
                self.log("Controllo finestra interrotto. Verifica BL2 sul desktop.")
            return True
        return False

    def stop(self):
        worker, self.worker, self.visible = self.worker, None, False
        if worker:
            try:
                worker.stdin.close()
            except OSError:
                pass
            try:
                worker.wait(timeout=.5)
            except (OSError, subprocess.TimeoutExpired):
                pass  # Let the helper finish restoring the window.


def _follow(api, pid, command, pause):
    """A broken pipe also releases the game if the Monitor unexpectedly exits."""
    hidden = None
    manual = False
    try:
        while api.alive():
            change = command()
            if change is None:
                break
            if change:
                manual = change == b"1"
            hwnd = api.find(pid)
            if hwnd and api.matches(hwnd, pid):
                if manual:
                    if hwnd == hidden:
                        api.show(hwnd, _SHOW)
                        hidden = None
                elif api.visible(hwnd):
                    api.show(hwnd, _HIDE)
                    hidden = hwnd
            pause(.15 if manual or hidden else .02)
    finally:
        if hidden and api.alive() and api.matches(hidden, pid):
            api.show(hidden, _SHOW)


class _Windows:
    def __init__(self, pid, *, monitor_input=True):
        if monitor_input:
            import msvcrt
            self.fd = sys.stdin.fileno()
            self.pipe = msvcrt.get_osfhandle(self.fd)
        self.u = u = ct.WinDLL("user32", use_last_error=True)
        self.k = k = ct.WinDLL("kernel32", use_last_error=True)
        h, b, i = w.HWND, w.BOOL, ct.c_int
        for func, result, args in (
                (u.GetClassNameW, i, [h, w.LPWSTR, i]),
                (u.GetWindowThreadProcessId, w.DWORD, [h, w.LPDWORD]),
                (u.FindWindowExW, h, [h, h, w.LPCWSTR, w.LPCWSTR]),
                (u.IsWindowVisible, b, [h]),
                (u.ShowWindowAsync, b, [h, i]),
                (k.OpenProcess, w.HANDLE, [w.DWORD, b, w.DWORD]),
                (k.WaitForSingleObject, w.DWORD, [w.HANDLE, w.DWORD]),
                (k.CloseHandle, b, [w.HANDLE]),
                (k.PeekNamedPipe, b, [w.HANDLE, w.LPVOID, w.DWORD, w.LPDWORD, w.LPDWORD, w.LPDWORD])):
            func.argtypes, func.restype = args, result
        # Pin the exact lifetime of the PID verified by server_watch.
        self.process = k.OpenProcess(0x100000, False, pid)  # SYNCHRONIZE
        if not self.process:
            raise ct.WinError(ct.get_last_error())

    def alive(self):
        return self.k.WaitForSingleObject(self.process, 0) == 0x102  # WAIT_TIMEOUT

    def command(self):
        n = w.DWORD()
        if not self.k.PeekNamedPipe(self.pipe, None, 0, None, ct.byref(n), None):
            return None
        return os.read(self.fd, min(64, n.value))[-1:] if n.value else b""

    def matches(self, hwnd, pid):
        owner, name = w.DWORD(), ct.create_unicode_buffer(128)
        self.u.GetWindowThreadProcessId(hwnd, ct.byref(owner))
        return (owner.value == pid and self.u.GetClassNameW(hwnd, name, len(name))
                and name.value == _GAME)

    def find(self, pid):
        hwnd = None
        for _ in range(32):
            hwnd = self.u.FindWindowExW(None, hwnd, _GAME, None)
            if not hwnd or self.matches(hwnd, pid):
                return hwnd

    def visible(self, hwnd):
        return self.u.IsWindowVisible(hwnd)

    def show(self, hwnd, code):
        if not self.u.ShowWindowAsync(hwnd, code):
            raise ct.WinError(ct.get_last_error())


def close_saved_game(pid):
    """Only from the watcher holding the verified BL2 process, after menu + backup."""
    api = _Windows(pid,monitor_input=False)
    try:
        hwnd = api.find(pid)
        post = api.u.PostMessageW
        post.argtypes,post.restype = [w.HWND,w.UINT,w.WPARAM,w.LPARAM], w.BOOL
        if not hwnd or not api.alive() or not api.matches(hwnd,pid) or not post(hwnd,0x0010,0,0):
            raise OSError("BL2 non ha ricevuto la richiesta di chiusura.")
    finally:
        api.k.CloseHandle(api.process)


if __name__ == "__main__":
    target = int(sys.argv[1])
    api = _Windows(target)
    try:
        _follow(api, target, api.command, sleep)
    finally:
        api.k.CloseHandle(api.process)
