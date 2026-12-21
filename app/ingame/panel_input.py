"""Transient controls for the 760 × 560 canvas panel. No system cursor capture."""
from math import isfinite


# BL2 input events are IntFlags. The SDK may load before Unreal has registered
# EInputEvent, so both the menu and the game callbacks use the wire values.
PRESS, RELEASE, REPEAT = 0, 1, 2
_ALT = {"leftalt", "rightalt", "alt"}
_WHEEL = {"mousescrollup", "mousescrolldown"}
_PREVIOUS = {"up", "left", "mousescrollup", "xboxtypes_dpad_up", "xboxtypes_dpad_left",
             "gamepad_dpad_up", "gamepad_dpad_left"}
_NEXT = {"down", "right", "mousescrolldown", "xboxtypes_dpad_down", "xboxtypes_dpad_right",
         "gamepad_dpad_down", "gamepad_dpad_right"}
_ACCEPT = {"enter", "numpadenter", "spacebar", "xboxtypes_a", "gamepad_facebutton_bottom"}
_BACK = {"escape", "backspace", "rightmousebutton", "xboxtypes_b", "gamepad_facebutton_right"}
_NUMBERS = {key: n-1 for n, word in enumerate(("one", "two", "three", "four", "five"), 1)
            for key in (word, str(n), "numpad"+word, "numpad"+str(n))}


class PanelInput:
    """Call key even after closing so only matching panel releases are consumed."""
    def __init__(self):
        self._claimed = set()
        self._alt = set()
        self.close()

    def show(self, count, preferred=0):
        self.opened = True
        self._count = max(0, count)
        self.index = max(0, min(preferred, self._count-1))
        self.cursor = None

    def close(self):
        self.opened = False
        self._count = self.index = 0
        self.cursor = self._native = None

    @property
    def drawn_cursor(self):
        return self.cursor if self._native is None else None

    @property
    def alt_down(self):
        return bool(self._alt)

    @property
    def shortcut(self):
        if self.cursor:
            x,y = self.cursor
            if 78<=y<128:
                if 24<=x<376:
                    return "quick"
                if 384<=x<736:
                    return "list"
        return ""

    def pointer(self, point, *, click=False):
        """None uses game axes. An empty tuple means the pointer is outside BL2."""
        if not self.opened:
            return
        if point is None:
            if self._native is not None:
                self.cursor = self._native = None
            return
        # A stationary system pointer must not undo arrow/wheel navigation
        # or move focus to Confirm when the page changes under it.
        if point == self._native and not click:
            return
        self._native = point
        self.cursor = point or None
        hover = self._hover()
        if hover is not None:
            self.index = hover

    def _hover(self):
        if self.cursor is None:
            return None
        x,y = self.cursor
        row,offset = divmod(y-142, 62)
        if 24 <= x <= 736 and 0 <= row < self._count and offset <= 54:
            return int(row)
        return None

    def _move(self, step):
        if self._count:
            self.index = (self.index+step) % self._count
        self.cursor = None

    def key(self, key: str, event: int) -> tuple[bool, str]:
        name = key.casefold()
        if name in _ALT:
            if event == PRESS:
                self._alt.add(name)
            elif event == RELEASE:
                self._alt.discard(name)
            return False, ""
        held = name in self._claimed
        if event == RELEASE:
            # A button held before F8 must still release in the game.
            self._claimed.discard(name)
            return held, ""
        if not self.opened or (self._alt and name in ("tab", "f4")):
            if event == PRESS:
                self._claimed.discard(name)
            return event == REPEAT and held, ""
        if event == PRESS:
            self._claimed.add(name)
            if held and name not in _WHEEL:
                return True, ""
        elif event != REPEAT or not held:
            return True, ""

        if name in _PREVIOUS:
            self._move(-1)
        elif name in _NEXT:
            self._move(1)
        elif event == PRESS:
            if name == "f8":
                return True, "close"
            if name in _BACK:
                return True, "back"
            if name in _NUMBERS and _NUMBERS[name] < self._count:
                # The bridge may require Enter on a confirmation page.
                self.index = _NUMBERS[name]
                self.cursor = None
                return True, "number"
            if name in _ACCEPT and self._count:
                return True, "select"
            if name == "leftmousebutton" and self._hover() == self.index:
                return True, "select"
            if name == "leftmousebutton":
                return True, self.shortcut
        return True, ""

    def axis(self, key: str, delta: float) -> bool:
        if not self.opened:
            return False
        if not delta or not isfinite(delta):
            return True
        name = key.casefold()
        if name in ("mousex", "mousey"):
            if self._native is not None:
                return True
            x,y = self.cursor or (380., 169.+self.index*62)
            if name == "mousex":
                x = min(759., max(0., x+delta))
            else:
                y = min(559., max(0., y-delta))
            self.cursor = x,y
            hover = self._hover()
            if hover is not None:
                self.index = hover
        elif name == "mousewheelaxis":
            self._move(-1 if delta>0 else 1)
        return True
