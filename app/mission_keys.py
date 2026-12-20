"""Window-local input for one verified BL2 mission offer."""
import ctypes as ct
from ctypes import wintypes as w
from functools import wraps
from time import sleep

from deathtrap import PatchError
from solo_bl2 import _api


_ACTIONS = {"accept": (0x0D, 0x1C), "up": (0x26, 0x148), "down": (0x28, 0x150),
            "use": (0x45, 0x12)}
_GUARDS = (
    0x01, 0x02, 0x04, 0x05, 0x06,                  # Mouse buttons
    0x10, 0x11, 0x12, 0xA0, 0xA1, 0xA2, 0xA3, 0xA4, 0xA5,  # Shift, Ctrl, Alt
    0x08, 0x09, 0x1B, 0x20, 0x21, 0x22, 0x23, 0x24,  # Back, Tab, Esc, Space, PgUp/Dn, End, Home
    0x25, 0x26, 0x27, 0x28, 0x0D, 0x45,            # Arrows, Enter and E
)
_FOCUS = "Mantieni la stessa finestra di Borderlands 2 in primo piano."


def _guarded(fn):
    @wraps(fn)
    def run(*args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except PatchError:
            raise
        except Exception as exc:
            raise PatchError("Comando non confermato. Controlla la proposta in gioco.") from exc
    return run


class MissionKeys:
    """The caller validates the BL2 session and active offer before each press."""

    @_guarded
    def __init__(self, pid):
        if type(pid) is not int or not 0 < pid <= 0xFFFFFFFF:
            raise PatchError(_FOCUS)
        user = ct.WinDLL("user32", use_last_error=True)
        self._focus = _api(user.GetForegroundWindow, [], w.HWND)
        self._owner = _api(user.GetWindowThreadProcessId, [w.HWND, ct.POINTER(w.DWORD)], w.DWORD)
        self._state = _api(user.GetAsyncKeyState, [ct.c_int], ct.c_short)
        self._post = _api(user.PostMessageW, [w.HWND, w.UINT, w.WPARAM, w.LPARAM], w.BOOL)
        self.pid = pid
        self.window = self._focus()
        # Neither the calling thread's queue (NULL) nor HWND_BROADCAST is valid.
        if not self.window or self.window == 0xFFFF:
            raise PatchError(_FOCUS)
        self._thread = self._owner_thread()
        self.check()

    def _owner_thread(self, *, require_focus=True):
        owner = w.DWORD()
        thread = self._owner(self.window, ct.byref(owner))
        if not thread or owner.value != self.pid or (require_focus and self._focus() != self.window):
            raise PatchError(_FOCUS)
        return thread

    @_guarded
    def check(self):
        if self._owner_thread() != self._thread:
            raise PatchError(_FOCUS)
        # Only the high bit means a physical key is currently held.
        if any(self._state(vk) & 0x8000 for vk in _GUARDS):
            raise PatchError("Rilascia E, Invio, i tasti di navigazione, i modificatori e il mouse.")
        if self._owner_thread() != self._thread:
            raise PatchError(_FOCUS)
        return True

    @_guarded
    def press(self, action):
        if type(action) is not str or action not in _ACTIONS:
            raise PatchError("Comando di missione non riconosciuto.")
        vk, scan = _ACTIONS[action]
        key = 1 | (scan << 16)
        self.check()
        target = self.window
        if not self._post(target, 0x0100, vk, key):
            raise PatchError("Windows non ha accettato il comando di missione.")
        try:
            if action == "accept":
                sleep(.075)
        finally:
            # Balance Enter on its original queue even if focus moved during the hold.
            if action == "accept" and (target != self.window
                    or self._owner_thread(require_focus=False) != self._thread):
                raise PatchError(_FOCUS)
            if not self._post(target, 0x0101, vk, key | 0xC0000000):
                raise PatchError("Rilascio del tasto non confermato. Controlla la proposta in gioco.")
