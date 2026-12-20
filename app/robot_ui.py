"""Deathtrap controls. Rendering, polling and editing a draft are read-only."""
from dataclasses import replace

import deathtrap
from art import BG, TILE, LINE, TEXT, DIM, QUIET, GOLD, GREEN, icon
from controls import PACKS


_SLIDERS = (
    ("health", "Salute", "shield", 1, 100),
    ("damage", "Danni", "bolt", 1, 100),
    ("speed", "Velocità di volo", "flight", 5, 30),
)


def _factor(key, value):
    return ("×" + f"{value / 10:.1f}".replace(".", ",")) if key == "speed" else f"×{value}"


class RobotPanel:
    def init_robot(self):
        self.robot_available = any(p.kind == "deathtrap" for p in PACKS)
        self.robot_mode = "live"
        self.robot_file = self.robot_live = None
        self.confirming = False
        # This is an editable proposal only. The original game's values stay at ×1.
        self._drafts = dict.fromkeys(("live", "file"), deathtrap.Tuning(100, 100, 10))
        self._first_read = set(self._drafts)
        self._edited = set()
        self._rails = {}
        self._drag = None
        self.bind("<B1-Motion>", self._robot_drag)
        self.bind("<ButtonRelease-1>", self._robot_release)
        for key, step in (("Left", -1), ("Right", 1)):
            self.bind("<" + key + ">", lambda e, d=step: self._robot_key(d))

    @property
    def tuning(self):
        return self._drafts[self.robot_mode]

    @tuning.setter
    def tuning(self, value):
        self._drafts[self.robot_mode] = value
        if value == self._current():
            self._edited.discard(self.robot_mode)
        else:
            self._edited.add(self.robot_mode)

    def _mode_state(self):
        return self.robot_live if self.robot_mode == "live" else self.robot_file

    def _current(self):
        state = self._mode_state()
        return state.tuning if state and state.compatible else None

    def _read_robot(self, mode, state):
        if state and state.compatible:
            if mode in self._first_read:
                self._first_read.discard(mode)
                if state.tuning == deathtrap.DEFAULT:
                    self._edited.add(mode)
            if mode not in self._edited or state.tuning == self._drafts[mode]:
                self._drafts[mode] = state.tuning
                self._edited.discard(mode)

    def update_robot(self, state):
        self.robot_file = state
        self._read_robot("file", state)

    def update_live(self, state):
        self.robot_live = state
        self._read_robot("live", state)

    def _choose_mode(self, mode):
        self.robot_mode = mode
        self._drag = self.keyboard = None
        self.notice = ""
        self.draw()

    def _edit_robot(self, key, value):
        if not self.confirming and getattr(self.tuning, key) != value:
            self.tuning = replace(self.tuning, **{key: value})
            self.draw()

    def _adjust(self, key, delta):
        _, _, _, low, high = next(s for s in _SLIDERS if s[0] == key)
        self._edit_robot(key, max(low, min(high, getattr(self.tuning, key) + delta)))

    def _discard_robot(self):
        self._first_read.discard(self.robot_mode)
        self._drafts[self.robot_mode] = self._current() or deathtrap.DEFAULT
        self._edited.discard(self.robot_mode)
        self.keyboard = None
        self.draw()

    def _robot_screen(self):
        return self.page == 0 and self.pack.kind == "deathtrap" and not self.confirming

    def press(self, event):
        self._drag = None
        if self._robot_screen():
            x, y = event.x / self.s, event.y / self.s
            for key, (a, b, mid, slot) in self._rails.items():
                if a - 9 <= x <= b + 9 and abs(mid - y) <= 16:
                    self.focus_set()
                    self.keyboard = slot
                    self._drag = key
                    self._robot_drag(event)
                    self.focus_ring()
                    return
        super().press(event)

    def _robot_drag(self, event):
        if self._drag and self._robot_screen():
            key = self._drag
            a, b, _, _ = self._rails[key]
            _, _, _, low, high = next(s for s in _SLIDERS if s[0] == key)
            ratio = max(0, min(1, (event.x / self.s - a) / (b - a)))
            self._edit_robot(key, low + int(ratio * (high - low) + .5))

    def _robot_release(self, event):
        self._drag = None

    def _robot_key(self, step):
        if self._robot_screen():
            for key, (_, _, _, slot) in self._rails.items():
                if self.keyboard == slot:
                    self._adjust(key, step)
                    return "break"

    def _ready(self):
        if self.confirming or self._current() is None:
            return False
        if self.robot_mode == "live":
            return bool(self.steam.get("pid")) and self.steam.get("role","solo") in ("solo","host")
        return not self.steam.get("pid") and self.steam.get("status") == "installed"

    def _submit_robot(self, restore):
        if not self._robot_screen() or not self._ready():
            return
        proposal = deathtrap.DEFAULT if restore else self.tuning
        if proposal != self._current():
            self.request_tuning(self.robot_mode, proposal, self._mode_state())

    def _robot_slider(self, row, y, height, current):
        key, label, art, low, high = row
        left, right = 232, self.w - 28
        mid = y + height / 2
        value = getattr(self.tuning, key)
        actual = getattr(current, key) if current else None
        pending = actual is not None and value != actual
        self.box(left, y, right - left, height, TILE, 11, "#695633" if pending else LINE)
        self.box(left + 15, mid - 19, 38, 38, "#393022", 9)
        icon(self, art, left + 24, mid - 10, GOLD, .92)
        self.txt(left + 67, mid - 10, label, 16, TEXT, "b")
        observed = "Attuale  " + (_factor(key, actual) if actual is not None else "—")
        self.txt(left + 67, mid + 12, observed, 13, DIM)
        a, b = left + 259, right - 148
        self.button(a - 52, mid - 17, 34, "−", lambda: self._adjust(key, -1), h=34)
        pos = a + (b - a) * (value - low) / (high - low)
        track = mid - 4
        self.box(a, track - 3, b - a, 6, "#434b5b", 3)
        if pos > a:
            self.box(a, track - 3, pos - a, 6, GOLD, 3)
        if pending:
            old = a + (b - a) * (actual - low) / (high - low)
            self.oval(old - 3, track - 3, 6, 6, TEXT)
        self.oval(pos - 10, track - 10, 20, 20, GOLD, BG, 2)
        self.oval(pos - 3, track - 3, 6, 6, "#4c3917")
        self.txt(a, track + 20, _factor(key, low), 12, QUIET)
        self.txt(b, track + 20, _factor(key, high), 12, QUIET, anchor="e")
        self._rails[key] = (a, b, track, len(self.zones))
        self.hot(a - 9, track - 16, b - a + 18, 32, lambda: self._adjust(key, 1))
        self.button(b + 18, mid - 17, 34, "+", lambda: self._adjust(key, 1), h=34)
        self.txt(right - 19, mid, _factor(key, value), 23, GOLD, "h", "e")

    def robot_view(self):
        x, y, end = 232, 168, self.w - 28
        width = end - x
        live = self.robot_mode == "live"
        state, current = self._mode_state(), self._current()
        ready = self._ready()
        self.txt(x, y + 32, "Deathtrap", 25, TEXT, "h")
        self.tag(x + self.size("Deathtrap", 25, "h") + 16, y + 33, "Gaige", "grey")
        self.button(end - 98, y + 15, 98, "Guida", lambda: self.nav(1), "plain", "info")
        self.box(end - 364, y + 12, 254, 42, TILE, 10, LINE)
        for mode, title, offset, w in (("live", "In partita", 0, 105),
                                       ("file", "A gioco chiuso", 106, 140)):
            left = end - 360 + offset
            active = mode == self.robot_mode
            if active:
                self.box(left, y + 16, w, 34, "#423722", 8)
            self.txt(left + w / 2, y + 33, title, 14, GOLD if active else DIM, "b", "center")
            self.hot(left, y + 16, w, 34, lambda m=mode: self._choose_mode(m))
        text = ("In singolo o da host con Gaige in squadra. Vale la prossima evocazione."
                if live else "Chiudi il gioco. Prima della modifica viene salvata una copia del pacchetto di Gaige.")
        self.txt(x, y + 72, text, 14, DIM, limit=width)
        self.box(x, y + 94, width, 43, "#192b29" if ready else "#20252e", 9)
        self.oval(x + 16, y + 112, 8, 8, GREEN if ready else GOLD)
        detail = state.detail if state else "Lettura dei valori in corso…"
        if not live and self.steam.get("pid"):
            detail = "Chiudi Borderlands 2 per applicare o ripristinare il file."
        elif live and not self.steam.get("pid") and state is None:
            detail = "Gioca con Gaige o ospita una squadra con Gaige."
        self.txt(x + 35, y + 115, detail, 14, TEXT, "b", limit=width - 51)
        height = min(96, max(67, (self.h - y - 271) // 3))
        top = y + 150
        self._rails.clear()
        for i, row in enumerate(_SLIDERS):
            self._robot_slider(row, top + i * (height + 9), height, current)
        foot = top + 3 * height + 18
        self.txt(x, foot + 21, "I bonus di Gaige e il livello possono cambiare il risultato effettivo.", 13, DIM)
        buttons = foot + 45
        dirty = self.tuning != (current or deathtrap.DEFAULT)
        self.button(x, buttons, 175, "Annulla regolazioni", self._discard_robot if dirty else None, "plain")
        self.button(end - 315, buttons, 163, "Ripristina ×1",
                    (lambda: self._submit_robot(True)) if ready and current != deathtrap.DEFAULT else None,
                    "soft", "reset")
        self.button(end - 141, buttons, 141, "Applica",
                    (lambda: self._submit_robot(False)) if ready and dirty else None, "primary", "check")

    def robot_info(self):
        x, end, y = 232, self.w - 28, 168
        self.txt(x, y + 33, "Guida a Deathtrap", 24, TEXT, "h")
        self.button(end - 170, y + 16, 170, "Torna ai controlli", lambda: self.nav(0), "soft", "back")
        self.txt(x, y + 68, "I cursori preparano i moltiplicatori. Per applicarli occorre confermare.", 14, DIM)
        cards = (
            ("robot", "In partita", "Con Gaige in squadra, premi Applica prima di evocare Deathtrap. "
             "Il robot già presente mantiene i suoi valori. Le modifiche in memoria terminano alla chiusura del gioco."),
            ("save", "A gioco chiuso", "Chiudi il gioco e seleziona Applica per aggiornare il pacchetto di Gaige. "
             "La copia originale resta sul PC. Usa Ripristina ×1 in questa scheda per recuperarla."),
            ("controls", "Salute, danni e volo", "Trascina un cursore o usa − e +. Salute e danni vanno da ×1 a ×100. "
             "Il volo va da ×0,5 a ×3,0. I bonus di Gaige e il livello possono influire sui risultati."),
        )
        h = min(135, (self.h - y - 135) // 3)
        for i, (image, heading, body) in enumerate(cards):
            top = y + 94 + i * (h + 10)
            self.box(x, top, end - x, h, TILE, 11, LINE)
            self.box(x + 17, top + 17, 38, 38, "#393022", 9)
            icon(self, image, x + 26, top + 26, GOLD, .92)
            self.txt(x + 71, top + 27, heading, 17, TEXT, "b")
            self.txt(x + 71, top + 46, body, 14, DIM, anchor="nw", wrap=end - x - 93)

    def robot_report(self):
        def factors(tuning):
            if tuning is None:
                return None
            return {"salute": tuning.health, "danni": tuning.damage, "volo": tuning.speed / 10}

        return {
            "modalita": self.robot_mode,
            "proposta": factors(self.tuning),
            "in_partita": factors(self.robot_live.tuning) if self.robot_live else None,
            "su_file": factors(self.robot_file.tuning) if self.robot_file else None,
        }
