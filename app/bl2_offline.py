"""Switch the current solo game via its own 16:9 pause menu.

Only the ordinary N, Down and Enter window messages are used. No global
keystrokes, Steam settings, process writes, connection resets or restarts.
"""
import ctypes as ct
from ctypes import wintypes as w
import time

from deathtrap import PatchError
import solo_bl2 as live

_PAUSE = "PauseGFxMovie"
_MENU = "NetworkOptionsGFxMovie"
_HELP = "Premi Esc in singolo e resta in pausa oppure apri Modalità rete con N."
_NO_MARK = "Spunta non leggibile. Controlla Offline in Modalità rete."
_CHANGED = "La finestra o la sessione è cambiata. Controlla Modalità rete."
_ABORT = "Comando interrotto. Controlla Modalità rete."
_ALREADY = "Offline era già selezionato. Nessuna modifica."
_RESULT = "Spunta su Offline verificata. Steam resta invariato."
_UNCONFIRMED = "Esito non verificato. Apri Modalità rete e controlla la spunta su Offline."
_ROW = (225, 260, 296, 332, 368)  # centres on the 1600 x 900 client, without window borders
_OFFLINE = 4


def _check(condition, text=_CHANGED):
    if not condition:
        raise PatchError(text)


def _screen(session):
    """Recognise only the two active Scaleform views of a loaded solo game."""
    pc, pawn, world = session.player()
    manager = session._uint(pc + 0x11C8)
    _check(session._class(manager) == "WillowGFxUIManager", _HELP)
    data, count, cap = session._unpack("III", manager + 0x58)
    _check(count in (1, 2) and count <= cap <= 128, _HELP)
    movies = session._unpack(f"{count}I", data)
    pause = movies[-1]
    _check(session._class(pause) == _PAUSE, _HELP)
    identity = (pc, pawn, world, manager, pause)
    menu = session._uint(pause + 0x3B8)
    if count == 1 and not menu:
        return identity, False
    _check(count == 2 and menu == movies[0] and session._class(menu) == _MENU, _HELP)
    obj = session._uint(menu + 0x264)
    _check(session._uint(menu + 0x268) == pause and
           session._class(obj) == "NetworkOptionsGFxObject" and session._uint(obj + 0x78) & 1, _HELP)
    return identity, True


def inspect(steam):
    """Passive polling. Never press keys, read pixels or activate a window here."""
    if not steam.get("pid"):
        return "Carica una partita in singolo e premi Esc.", False
    try:
        with live._session(steam["folder"]) as session:
            _check(session.pid == steam["pid"])
            _, opened = _screen(session)
            return ("Modalità rete aperta. Un solo giocatore." if opened else
                    "Gioco in pausa. Un solo giocatore."), True
    except PatchError as exc:
        return str(exc), False
    except live._ERRORS:
        return "Sessione non verificata. Riprova in pausa.", False


def _gold(pixel):
    red, green, blue = pixel & 255, (pixel >> 8) & 255, (pixel >> 16) & 255
    return red >= 178 and green >= 128 and blue <= 100 and green > blue + 73


def _rows(pixel):
    """A small gold tick marks the current mode. The wide bar is only the cursor."""
    ticks, bars = [], []
    for row, y in enumerate(_ROW):
        # The tick has a dark outline. The translucent left end of a selection
        # bar alone must not count as a tick.
        samples = [(x, dy) for x in range(586, 602, 2) for dy in range(-7, 8, 2)
                   if _gold(pixel(x, y + dy))]
        if 4 <= len(samples) <= 33 and any(x < 594 for x, _ in samples) and any(
                x >= 594 for x, _ in samples):
            ticks.append(row)
        if all(_gold(pixel(x, y + offset)) for x in (859, 931, 983) for offset in (-4, 3)):
            bars.append(row)
    return (ticks[0] if len(ticks) == 1 else None, bars[0] if len(bars) == 1 else None)


class _GameWindow:
    """Hold only a verified BL2 client window. Never send input to the desktop."""
    def __init__(self, pid):
        self.pid = pid
        api = live._api
        user = ct.WinDLL("user32", use_last_error=True)
        gdi = ct.WinDLL("gdi32", use_last_error=True)
        self.focus = api(user.GetForegroundWindow, [], w.HWND)
        self.owner = api(user.GetWindowThreadProcessId, [w.HWND, ct.POINTER(w.DWORD)], w.DWORD)
        self.rect = api(user.GetClientRect, [w.HWND, ct.POINTER(w.RECT)], w.BOOL)
        self.post = api(user.PostMessageW, [w.HWND, w.UINT, w.WPARAM, w.LPARAM], w.BOOL)
        self.getdc = api(user.GetDC, [w.HWND], w.HDC)
        self.release = api(user.ReleaseDC, [w.HWND, w.HDC], ct.c_int)
        self.memory = api(gdi.CreateCompatibleDC, [w.HDC], w.HDC)
        self.bitmap = api(gdi.CreateCompatibleBitmap, [w.HDC, ct.c_int, ct.c_int], w.HBITMAP)
        self.select = api(gdi.SelectObject, [w.HDC, w.HANDLE], w.HANDLE)
        self.delete = api(gdi.DeleteObject, [w.HANDLE], w.BOOL)
        self.deletedc = api(gdi.DeleteDC, [w.HDC], w.BOOL)
        self.copy = api(gdi.BitBlt, [w.HDC, ct.c_int, ct.c_int, ct.c_int, ct.c_int,
                                     w.HDC, ct.c_int, ct.c_int, w.DWORD], w.BOOL)
        self.pixel = api(gdi.GetPixel, [w.HDC, ct.c_int, ct.c_int], w.DWORD)
        self.window = self.focus()
        self.dimensions = self.check()

    def check(self):
        pid, box = w.DWORD(), w.RECT()
        _check(self.window and self.focus() == self.window and
               self.owner(self.window, ct.byref(pid)) and pid.value == self.pid and
               self.rect(self.window, ct.byref(box)))
        width, height = box.right, box.bottom
        _check(720 <= height <= 4320 and abs(9 * width - 16 * height) <= 16,
               "Usa il formato 16:9 da 1280 × 720 in su, oppure scegli Offline dal gioco.")
        return width, height

    def rows(self):
        width, height = self.check()
        _check((width, height) == self.dimensions)
        sx = lambda x: round(x * width / 1600)
        sy = lambda y: round(y * height / 900)
        left, top = sx(582), sy(212)
        dx, dy = sx(990) - left, sy(381) - top
        # Only the small selection region is sampled. No screenshot is saved.
        source = self.getdc(self.window)
        _check(source, _NO_MARK)
        dc = image = old = None
        try:
            dc = self.memory(source)
            image = self.bitmap(source, dx, dy)
            _check(dc and image, _NO_MARK)
            old = self.select(dc, image)
            _check(old and self.copy(dc, 0, 0, dx, dy, source, left, top, 0x00CC0020), _NO_MARK)
            return _rows(lambda x, y: self.pixel(dc, sx(x) - left, sy(y) - top))
        finally:
            if old:
                self.select(dc, old)
            if image:
                self.delete(image)
            if dc:
                self.deletedc(dc)
            self.release(self.window, source)

    def press(self, action):
        # Use the game's own queue only. Never fall back to global SendInput.
        vk, scan = {"network": (0x4E, 0x31), "next": (0x28, 0x150), "select": (13, 0x1C)}[action]
        _check(self.check() == self.dimensions)
        key = 1 | (scan << 16)
        _check(self.post(self.window, 0x100, vk, key))
        _check(self.post(self.window, 0x101, vk, key | 0xC0000000))


def _choose(session, identity, window, stop):
    def wait(seconds):
        _check(not stop.wait(seconds), _ABORT)

    def menu():
        _check(not stop.is_set(), _ABORT)
        now, opened = _screen(session)
        _check(now == identity)
        return opened

    def open_options():
        if not menu():
            window.press("network")
            for _ in range(15):
                wait(.10)
                if menu():
                    break
            else:
                raise PatchError("Premi N dal menu di pausa e riprova con Modalità rete aperta.")
            wait(.35)

    def stable_rows():
        _check(menu())
        rows = window.rows()
        wait(.12)
        _check(menu() and rows == window.rows(), _NO_MARK)
        return rows

    open_options()
    current, selected = stable_rows()
    if current == _OFFLINE:
        return _ALREADY
    _check(current is not None, _NO_MARK)
    _check(selected is not None, "Porta la barra sulla prima voce di Modalità rete e riprova.")
    while selected < _OFFLINE:
        _check(menu() and window.rows() == (current, selected))
        window.press("next")
        wait(.23)
        selected += 1
        _check(stable_rows() == (current, selected),
               "Il cursore non si è spostato come previsto. Seleziona Offline nel gioco.")
    # Only confirm if the fifth row still has focus and no player joined.
    _check(window.rows() == (current, _OFFLINE) and menu())
    window.press("select")
    wait(.9)
    try:
        open_options()
        if stable_rows()[0] == _OFFLINE:
            return _RESULT
    except PatchError:
        pass
    return _UNCONFIRMED


def go_offline(folder, pid, stop):
    """Called only from Sessione after confirmation. No retries on focus loss."""
    with live._session(folder) as session:
        _check(pid and session.pid == pid)
        identity, _ = _screen(session)
        end = time.monotonic() + 20
        while not live.in_foreground(pid):
            if time.monotonic() >= end:
                return "Tempo scaduto. Nessuna modifica."
            _check(not stop.wait(.1), _ABORT)
        _check(not stop.wait(.45), _ABORT)
        return _choose(session, identity, _GameWindow(pid), stop)
