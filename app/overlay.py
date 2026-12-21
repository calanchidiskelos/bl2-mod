"""F8 for the panel, F7 for native commands and optional host exits in BL2."""
import ctypes as ct
from ctypes import wintypes as w
import os
import tkinter as tk


_F7 = 0x76
_F8 = 0x77
_E = 0x45
_TIP = "F8 · Mostra o nascondi il pannello in Borderlands 2."


def _placement(game, work, frame, density):
    """Return outer window bounds in virtual desktop coordinates and Tk scale."""
    x, y, right, bottom = game
    west, north, east, south = work
    dw, dh = frame
    width, height = min(right-x, east-west), min(bottom-y, south-north)
    if min(width,height) <= 0 or min(dw,dh) < 0:
        raise OSError("Dimensioni finestra non disponibili.")
    scale = max(.7, min(max(1.,density), (width-32)/970, (height-96)/650))
    # Keep the dashboard's minimum even when the game is in a very small window.
    outer_w = dw + max(round(968*scale), min(width-32, round(1120*scale)))
    outer_h = dh + max(round(650*scale), min(height-96, round(798*scale)))
    left = max(west,min(east-outer_w,(x+right-outer_w)//2))
    top = max(north,min(south-outer_h,(y+bottom-outer_h)//2))
    return left, top, outer_w, outer_h, scale


class _Monitor(ct.Structure):
    _fields_ = [("size",w.DWORD), ("screen",w.RECT), ("work",w.RECT), ("flags",w.DWORD)]


def _bounds(r):
    return r.left, r.top, r.right, r.bottom


class _Windows:
    """All window changes target the panel. Only focus may return to BL2."""
    def __init__(self):
        user = ct.WinDLL("user32",use_last_error=True)
        self._callback = ct.WINFUNCTYPE(w.BOOL,w.HWND,w.LPARAM)

        def bind(name, result, *args):
            fn = getattr(user,name)
            fn.argtypes, fn.restype = args,result
            return fn

        self.foreground = bind("GetForegroundWindow",w.HWND)
        self.activate = bind("SetForegroundWindow",w.BOOL,w.HWND)
        self.enabled = bind("IsWindowEnabled",w.BOOL,w.HWND)
        self.visible = bind("IsWindowVisible",w.BOOL,w.HWND)
        self.iconic = bind("IsIconic",w.BOOL,w.HWND)
        self.show = bind("ShowWindow",w.BOOL,w.HWND,ct.c_int)
        self._key = bind("GetAsyncKeyState",ct.c_short,ct.c_int)
        self._ancestor = bind("GetAncestor",w.HWND,w.HWND,w.UINT)
        self._pid = bind("GetWindowThreadProcessId",w.DWORD,w.HWND,ct.POINTER(w.DWORD))
        self._owner = bind("GetWindow",w.HWND,w.HWND,w.UINT)
        self._title = bind("GetWindowTextW",ct.c_int,w.HWND,w.LPWSTR,ct.c_int)
        self._enum = bind("EnumWindows",w.BOOL,self._callback,w.LPARAM)
        self._window = bind("GetWindowRect",w.BOOL,w.HWND,ct.POINTER(w.RECT))
        self._client = bind("GetClientRect",w.BOOL,w.HWND,ct.POINTER(w.RECT))
        self._monitor = bind("MonitorFromWindow",w.HANDLE,w.HWND,w.DWORD)
        self._info = bind("GetMonitorInfoW",w.BOOL,w.HANDLE,ct.POINTER(_Monitor))
        self._position = bind("SetWindowPos",w.BOOL,w.HWND,w.HWND,ct.c_int,ct.c_int,
                              ct.c_int,ct.c_int,w.UINT)

    def down(self, key=_F8):
        return bool(self._key(key) & 0x8000)

    def console_key(self):
        # A short tap can start and end between two Tk polls. Windows may
        # also report that edge in the low bit. Use it only for F7, after
        # a released sample in the same foreground window. Never use it
        # to authorize travel or to turn a held key into a second request.
        return bool(self._key(_F7) & 0x8001)

    def owned(self, hwnd, pid):
        owner = w.DWORD()
        return bool(hwnd and self._pid(hwnd,ct.byref(owner)) and owner.value == pid)

    def panel(self, root):
        hwnd = self._ancestor(root.winfo_id(),2)  # GA_ROOT, not a dialog or child.
        return hwnd if self.owned(hwnd,os.getpid()) else None

    def game(self, hwnd, pid):
        if not self.owned(hwnd,pid) or not self.visible(hwnd) or self._owner(hwnd,4):
            return False
        title = ct.create_unicode_buffer(256)
        self._title(hwnd,title,len(title))
        return title.value.partition(" (")[0].casefold() == "borderlands 2"

    def find(self, pid):
        matches = []

        @self._callback
        def visit(hwnd, _):
            if self.game(hwnd,pid):
                matches.append(hwnd)
            return True

        if self._enum(visit,0) and len(matches) == 1:
            return matches[0]
        return None

    def rect(self, hwnd):
        r = w.RECT()
        if not self._window(hwnd,ct.byref(r)):
            raise OSError("Finestra non disponibile.")
        return _bounds(r)

    def placement(self, panel, game, density):
        monitor = _Monitor(ct.sizeof(_Monitor))
        client = w.RECT()
        if (not self._info(self._monitor(game,2),ct.byref(monitor))
                or not self._client(panel,ct.byref(client))):
            raise OSError("Monitor non disponibile.")
        x,y,r,b = self.rect(panel)
        frame = r-x-client.right, b-y-client.bottom
        return _placement(self.rect(game),_bounds(monitor.work),frame,density)

    def place(self, panel, x, y, width, height):
        # Native signed coordinates support monitors left of or above the primary.
        if not self._position(panel,None,x,y,width,height,0x0014):  # NOACTIVATE | NOZORDER
            raise OSError("Posizione non disponibile.")

    def pin(self, panel, enabled):
        # Preserve position, size, owner order and foreground focus.
        if not self._position(panel,-1 if enabled else -2,0,0,0,0,0x0213):
            raise OSError("Pannello non disponibile.")


class Overlay:
    def __init__(self, root, dashboard):
        self.root, self.dashboard = root, dashboard
        self._api = self._job = self._panel = None
        self._pid = self._game = self._home = None
        self._armed = self._hidden = self._pinned = self._initial = False
        self._exit_armed = False
        self.admin = self._active_admin = None
        self._admin_armed = False

    def start(self):
        if self._api is not None or os.name != "nt":
            return
        try:
            self._api = _Windows()
            self._job = self.root.after(120,self._tick)
        except (OSError,AttributeError,tk.TclError):
            self._api = None
            self.dashboard.tell("F8 non disponibile. Usa il pannello dalla barra delle applicazioni.")

    def stop(self):
        if self._job is not None:
            try:
                self.root.after_cancel(self._job)
            except tk.TclError:
                pass
            self._job = None
        try:
            self._cancel_admin()
            if self._api and self._api.owned(self._panel,os.getpid()):
                self._restore()
        except (OSError,tk.TclError):
            pass
        self._api = self._panel = self._pid = self._game = None
        self._home = None
        self._hidden = self._pinned = self._armed = self._exit_armed = False

    def _pin(self, enabled):
        temporary = enabled and not self.dashboard.pin
        if temporary != self._pinned:
            if not self.dashboard.pin:
                self._api.pin(self._panel,temporary)
            self._pinned = temporary

    def _size(self, bounds):
        x,y,width,height,scale = bounds
        if self.dashboard.s != scale:
            self.root.minsize(round(968*scale),round(650*scale))
            self.dashboard.s = scale
            self.dashboard.fonts.clear()
        self._api.place(self._panel,x,y,width,height)

    def _restore(self):
        self._cancel_admin()
        self._pin(False)
        if self._hidden:
            self._api.show(self._panel,4)  # SW_SHOWNOACTIVATE
        if self._home and not self._api.iconic(self._panel):
            self._size(self._home)
        self._home = None
        self._pid = self._game = None
        self._hidden = self._armed = self._exit_armed = False

    def _ready(self, focus):
        api, panel, game = self._api, self._panel, self._game
        return (focus in (panel,game) and api.foreground() == focus
                and api.owned(panel,os.getpid()) and api.game(game,self._pid)
                and not api.iconic(game) and api.enabled(game) and api.enabled(panel))

    def _open(self, focus, manual):
        api, panel = self._api, self._panel
        if not self._ready(focus):
            return
        if api.iconic(panel):
            api.show(panel,4)
        self._hidden = False
        if not self._home:
            x,y,r,b = api.rect(panel)
            self._home = x,y,r-x,b-y,self.dashboard.s
        self._size(api.placement(panel,self._game,self.root.winfo_fpixels("1i")/96))
        if self._ready(focus):
            self._pin(True)
            if manual and focus == self._game and self._ready(focus):
                api.activate(panel)
            self.dashboard.tell(_TIP)

    def _hide(self, focus):
        if not self._ready(focus):
            return False
        self._pin(False)
        if not self._ready(focus) or self._api.foreground() != focus:
            return False
        if focus == self._panel and not self._api.activate(self._game):
            return False
        if self._api.foreground() != self._game:
            return False
        self._api.show(self._panel,7)  # SW_SHOWMINNOACTIVE, still reachable on the taskbar.
        self._hidden = bool(self._api.iconic(self._panel))
        return self._hidden and self._api.foreground() == self._game

    def return_to_game(self, pid) -> bool:
        """One attempt from Tk after confirmation, only from our own foreground panel."""
        api, panel, game = self._api, self._panel, self._game
        steam = self.dashboard.steam
        if (not api or not panel or not game or self.dashboard.closing
                or type(pid) is not int or pid != self._pid
                or steam.get("status") != "running" or steam.get("pid") != pid):
            return False
        try:
            if self.root.grab_current() is not None or api.panel(self.root) != panel:
                return False
            focus = api.foreground()
            if focus == game:
                return bool(api.iconic(panel) and self._ready(game))
            if focus != panel or api.iconic(panel):
                return False
            self._exit_armed = False
            return self._hide(panel)
        except (OSError,tk.TclError):
            return False

    def _blocked(self):
        d = self.dashboard
        return (d.closing or d.confirming or d.escaping or d.action_pending
                or self.root.grab_current() is not None)

    def _exit_enabled(self, pid):
        d = self.dashboard
        return (getattr(d,"exit_key_pid",None) == pid and d.steam.get("role") == "host"
                and d.steam.get("status") == "running" and d.steam.get("pid") == pid
                and not d.engine.missions_active)

    def _cancel_admin(self):
        self._admin_armed = False
        active, self._active_admin = self._active_admin, None
        if active is not None:
            active.cancel()

    def _game_keys(self, pid, exit_armed):
        api, admin = self._api, self.admin
        if admin is not None:
            pressed = api.console_key()
            steam = self.dashboard.steam
            if (api.foreground() != self._game or steam.get("status") != "running"
                    or steam.get("pid") != pid):
                self._cancel_admin()
                return 80
            armed, self._admin_armed = self._admin_armed, not pressed
            if pressed:
                # F7 consumes this poll. Holding either key cannot trigger E later.
                if armed and not self._blocked() and self._ready(self._game):
                    self._active_admin = admin
                    admin.execute(pid)
                return 15
        if self._exit_enabled(pid) and api.foreground() == self._game:
            pressed = api.down(_E)
            if api.foreground() != self._game:
                self._cancel_admin()
                return 80
            self._exit_armed = not pressed
            if (pressed and exit_armed and not self._blocked()
                    and self._exit_enabled(pid) and self._ready(self._game)):
                if admin is None:
                    self.dashboard.request_exit_key()
                else:
                    # The letter E may be part of a command in the native console.
                    self._active_admin = admin
                    admin.exit_key(pid)
            return 15
        return 15 if admin is not None else 32

    def _poll(self):
        api, dashboard = self._api, self.dashboard
        steam = dashboard.steam
        pid = steam.get("pid") if steam.get("status") == "running" else None
        if type(pid) is not int or not 0 < pid <= 0xFFFFFFFF or pid == os.getpid():
            pid = None
        if self._game and (pid != self._pid or not api.owned(self._game,pid)):
            self._restore()
        # A release only arms E for the very next eligible poll in this window.
        exit_armed, self._exit_armed = self._exit_armed, False
        if not pid:
            return 320
        if not self._game:
            self._game = api.find(pid)
            if not self._game:
                return 320
            self._pid, self._initial = pid, True
        focus = api.foreground()
        blocked = self._blocked()
        ready = self._ready(focus)
        if (not ready or focus != self._game or self.admin is None
                or (self._active_admin is not None and self._active_admin is not self.admin)):
            self._cancel_admin()
        if blocked or not ready:
            self._armed = self._admin_armed = False
            if not blocked or dashboard.escaping:
                self._pin(False)
            return 80
        if self._initial:
            self._initial = False
            if not api.iconic(self._panel):
                if self.admin is not None and focus == self._game:
                    self._hide(focus)
                else:
                    self._open(focus,False)
        minimized = api.iconic(self._panel)
        if not minimized:
            self._hidden = False
        current = api.foreground() == focus
        self._pin(bool(self._home) and not minimized and current)
        # F8 takes precedence. Never sample F7 or E in the panel.
        if not current:
            self._armed = False
            self._cancel_admin()
        elif not api.down():
            self._armed = True
            if focus == self._game and api.foreground() == focus:
                return self._game_keys(pid,exit_armed)
            self._cancel_admin()
        else:
            self._cancel_admin()
            if not self._armed:
                return 32
            self._armed = False
            if minimized:
                self._open(focus,True)
            else:
                self._hide(focus)
        return 32

    def _tick(self):
        self._job = None
        if not self._api or self.dashboard.closing:
            self._exit_armed = False
            self._cancel_admin()
            return
        try:
            panel = self._api.panel(self.root)
            if panel != self._panel:
                self._exit_armed = False
                self._cancel_admin()
            self._panel = panel
            delay = self._poll() if self._panel else 320
            self._job = self.root.after(delay,self._tick)
        except (OSError,tk.TclError):
            self.stop()
