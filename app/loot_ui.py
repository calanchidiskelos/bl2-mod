"""Draft and confirm loot preferences. A status check must never activate the mod."""
from dataclasses import asdict
from tkinter import messagebox

from art import BG, TILE, LINE, TEXT, DIM, GOLD, GREEN, QUIET, icon
from deathtrap import PatchError
import loot_install
from loot_rules import Settings, TIERS


_TIERS = (
    ("Blu", TIERS["blue"], "#66bcff"), ("Viola", TIERS["purple"], "#c98bff"),
    ("Leggendario", TIERS["legendary"], "#ffa351"), ("Perlescente", TIERS["pearlescent"], "#56dfdf"),
    ("Serafico", TIERS["seraph"], "#ff87a3"), ("Effervescente", TIERS["effervescent"], "#ffe084"),
)


class ComponentPanel:
    """Shared UI and confirmation flow for SDK components."""

    def component_header(self, status, draft, toggle, prepare):
        x, end = 232, self.w - 28
        self.txt(x, 201, self.pack.name, 25, TEXT, "h")
        self.tag(x+110, 201, "In singolo", "grey")
        self.txt(end-200, 201, "Abilita mod", 15, TEXT, "b", "e")
        self.switch(end-181, 201, draft["enabled"], toggle)
        self.button(end-112, 183, 112, "Guida", lambda: self.nav(1), "soft", "info")
        self.component_status(status, prepare)

    def component_status(self, status, prepare):
        x, end = 232, self.w - 28
        width = end - x
        ready = bool(status and status.ready)
        self.box(x, 234, width, 64, "#192b29" if ready else TILE, 10, LINE)
        self.oval(x+16, 253, 8, 8, GREEN if ready else GOLD)
        self.txt(x+36, 256, status.title if status else "Controllo del componente…", 15, TEXT, "b",
                 limit=width-228)
        detail = status.detail if status else "Serve PythonSDK per applicare le regole in partita."
        available = status and status.can_create and self.steam.get("folder")
        self.txt(x+36, 278, detail, 13, DIM, limit=width-(223 if available else 55))
        if available:
            self.button(end-180, 249, 162, "Crea componente",
                        prepare if not self.busy else None, "soft", "save", h=34)

    def component_footer(self, buttons, draft, saved, error, discard, save):
        x, end = 232, self.w - 28
        dirty = draft != asdict(saved)
        note = error or ("Modifiche da salvare" if dirty else
                "Mod abilitata nelle preferenze" if saved.enabled else "Mod disabilitata nelle preferenze")
        self.txt(x, buttons+19, note, 14, GOLD if dirty or error else DIM, limit=end-x-350)
        self.button(end-313, buttons, 111, "Annulla", discard if dirty else None, "plain", h=38)
        self.button(end-190, buttons, 190, "Salva impostazioni", save if dirty else None,
                    "primary", "save", h=38)

    def confirm_settings(self, choice, detail, status, error, save):
        name = self.pack.name
        line = "Abilitata" if choice.enabled else "Disabilitata"
        note = ("La mod richiede PythonSDK e il componente attivo in partita." if choice.enabled
                else "La mod resterà disattivata finché non la abiliti e salvi.")
        if error:
            note += "\n\nLe preferenze precedenti non sono leggibili. Verranno sostituite."
        self.confirming = True
        try:
            if not messagebox.askokcancel("Salva impostazioni di " + name,
                    f"{line}\n{detail}\n\n{note}\n\nSalvare queste impostazioni?",
                    parent=self.root, default="cancel"):
                return False
            save(choice)
            self.add(f"{name} · {line} · " + detail.replace("\n", " · "))
            self.keyboard = None
            self.tell("Preferenze salvate. Serve il componente attivo per applicarle in gioco."
                      if choice.enabled and not (status and status.ready)
                      else "Impostazioni salvate.")
            return True
        except (OSError, ValueError, PatchError) as exc:
            text = str(exc) if isinstance(exc, PatchError) else "Verifica le impostazioni e l’accesso in scrittura."
            messagebox.showwarning(name, text, parent=self.root)
            return False
        finally:
            self.confirming = False

    def prepare_component(self, status, prepare):
        folder = self.steam.get("folder")
        if (self.confirming or self.escaping or not folder or self.busy
                or not status or not status.can_create):
            return
        name = self.pack.name
        self.confirming = True
        try:
            if not messagebox.askokcancel("Crea componente di " + name,
                    "Creare il componente mancante nella cartella sdk_mods di Borderlands 2?\n\n"
                    "Il gioco potrà caricarlo con PythonSDK al prossimo avvio. "
                    "Le tue impostazioni restano invariate.",
                    parent=self.root, default="cancel"):
                return
            result = prepare(folder)
            self.add(name + " · " + result)
            self.tell(result)
        except (OSError, ValueError, PatchError) as exc:
            text = str(exc) if isinstance(exc, PatchError) else "Verifica l’accesso alla cartella di gioco."
            messagebox.showwarning(name, text, parent=self.root)
        finally:
            self.confirming = False
            self.poll()
            self.draw()


class LootPanel(ComponentPanel):
    def init_loot(self):
        self.loot_status = None
        self.loot_error = ""
        try:
            self.loot_saved = loot_install.read_settings()
        except (OSError, ValueError, PatchError):
            self.loot_saved = Settings()
            self.loot_error = "Impostazioni non leggibili."
        self._reset_loot()
        self._loot_track = None
        self._loot_sliding = False
        self.bind("<B1-Motion>", self._drag_loot, add="+")
        self.bind("<ButtonRelease-1>", self._release_loot, add="+")
        for key, step in (("Left", -1), ("Right", 1)):
            self.bind("<" + key + ">", lambda e, d=step: self._loot_key(d), add="+")

    @staticmethod
    def read_loot(steam):
        try:
            return loot_install.inspect(steam)
        except (OSError, ValueError, PatchError):
            return None

    def loot_report(self):
        return {"salvato": asdict(self.loot_saved), "proposta": self.loot_draft.copy(),
                "componente_attivo": bool(self.loot_status and self.loot_status.ready)}

    def _reset_loot(self):
        self.loot_draft = asdict(self.loot_saved)
        self._fixed_level = self.loot_saved.level or 80
        self._fixed_op = self.loot_saved.op

    def _loot_screen(self):
        return self.page == 0 and self.pack.kind == "loot" and not self.confirming

    def _loot_change(self, **fields):
        if not self._loot_screen():
            return
        track_focus = self._loot_track and self.keyboard == self._loot_track[3]
        self.loot_draft.update(fields)
        if self.loot_draft["level"]:
            self._fixed_level = self.loot_draft["level"]
            self._fixed_op = self.loot_draft["op"]
        self.notice = ""
        self.draw()
        if track_focus and self._loot_track:
            self.keyboard = self._loot_track[3]
            self.focus_ring()

    def _loot_switch(self, field):
        self._loot_change(**{field: not self.loot_draft[field]})

    def _loot_level(self, value):
        level = max(1, min(80, value))
        self._loot_change(level=level, op=self.loot_draft["op"] if level == 80 else 0)

    def _loot_nudge(self, step):
        self._loot_level(self.loot_draft["level"] + step)

    def _loot_op(self, step):
        if self.loot_draft["level"] == 80:
            self._loot_change(op=max(0, min(10, self.loot_draft["op"] + step)))

    def press(self, event):
        self._loot_sliding = False
        if self._loot_screen() and self._loot_track:
            a, b, y, slot = self._loot_track
            if a-10 <= event.x/self.s <= b+10 and abs(event.y/self.s-y) <= 16:
                self.focus_set()
                self.keyboard = slot
                self._loot_sliding = True
                self._drag_loot(event)
                return
        super().press(event)

    def _drag_loot(self, event):
        if self._loot_sliding and self._loot_screen() and self._loot_track:
            a, b, _, _ = self._loot_track
            self._loot_level(1 + round(79 * (event.x/self.s-a) / (b-a)))

    def _release_loot(self, event):
        self._loot_sliding = False

    def _loot_key(self, step):
        if self._loot_screen() and self._loot_track and self.keyboard == self._loot_track[3]:
            self._loot_nudge(step)
            return "break"

    def _loot_discard(self):
        self._reset_loot()
        self.keyboard = None
        self.draw()

    def _loot_save(self):
        if not self._loot_screen() or self.escaping:
            return
        draft = self.loot_draft
        if draft["enabled"] and not draft["collect"] and not (draft["enemies"] or draft["chests"]):
            self.tell("Scegli almeno una fonte tra nemici e casse.")
            return
        if draft["enabled"] and not draft["collect"] and not (draft["level"] or draft["randomize"]):
            self.tell("Scegli un livello fisso oppure attiva il loot casuale.")
            return
        try:
            choice = Settings(**draft)
            level = (f"Livello {choice.level}" + (f" · OP {choice.op}" if choice.op else "")
                     if choice.level else "Livello del gioco")
            sources = [label for label, on in (("Nemici", choice.enemies), ("Casse", choice.chests)) if on]
            random = "Dal blu in su" if choice.randomize else "Rarità del gioco"
            detail = (" · ".join([level, random] + sources)
                      if sources and (choice.level or choice.randomize) else "Equipaggiamento invariato")
            detail += "\nRaccolta automatica " + ("attiva" if choice.collect else "disattivata")
            if self.confirm_settings(choice, detail, self.loot_status, self.loot_error, loot_install.save_settings):
                self.loot_saved = choice
                self.loot_error = ""
        except (ValueError, PatchError) as exc:
            self.tell(str(exc))
        self.draw()

    def _loot_prepare(self):
        if self._loot_screen():
            self.prepare_component(self.loot_status, loot_install.prepare)

    def _loot_level_view(self, x, end, top, height):
        draft = self.loot_draft
        level, op = draft["level"], draft["op"]
        self.box(x, top, end-x, height, TILE, 11, LINE)
        mid = top + 27 + (height-104)//5
        self.txt(x+17, mid, "Livello", 17, TEXT, "b")
        self.box(x+88, mid-18, 230, 36, BG, 8)
        for label, left, width, fixed in (("Fisso", x+91, 83, True), ("Come nel gioco", x+174, 141, False)):
            active = bool(level) == fixed
            if active:
                self.box(left, mid-15, width, 30, "#423722", 7)
            self.txt(left+width/2, mid, label, 14, GOLD if active else DIM, "b", "center")
            self.hot(left, mid-15, width, 30, (lambda: self._loot_change(level=self._fixed_level, op=self._fixed_op))
                     if fixed else (lambda: self._loot_change(level=0, op=0)))
        self.txt(end-159, mid, "OP" if level == 80 else "OP dal liv. 80",
                 14, TEXT if level == 80 else QUIET, "b", "e")
        self.button(end-145, mid-15, 32, "−", (lambda: self._loot_op(-1)) if level == 80 else None, h=30)
        self.txt(end-81, mid, str(op) if level == 80 else "—", 17,
                 GOLD if level == 80 else QUIET, "h", "center")
        self.button(end-49, mid-15, 32, "+", (lambda: self._loot_op(1)) if level == 80 else None, h=30)
        self._loot_track = None
        y = top + height - 31 - (height-104)//5
        if not level:
            self.txt(x+17, y, "Il gioco sceglie il livello. Il loot casuale resta indipendente.", 14, DIM)
            return
        a, b = x+76, end-154
        self.button(x+17, y-16, 33, "−", lambda: self._loot_nudge(-1), h=32)
        thumb = a + (b-a)*(level-1)/79
        self.box(a, y-3, b-a, 6, "#434b5b", 3)
        if level > 1:
            self.box(a, y-3, thumb-a, 6, GOLD, 3)
        self.oval(thumb-10, y-10, 20, 20, GOLD, BG, 2)
        self.oval(thumb-3, y-3, 6, 6, "#4c3917")
        self._loot_track = a, b, y, len(self.zones)
        self.hot(a-10, y-16, b-a+20, 32, lambda: self._loot_nudge(1))
        self.button(end-128, y-16, 33, "+", lambda: self._loot_nudge(1), h=32)
        self.txt(end-17, y, f"Liv. {level}", 19, GOLD, "h", "e")

    def loot_view(self):
        x, end = 232, self.w - 28
        width = end-x
        draft = self.loot_draft
        self.component_header(self.loot_status, draft, lambda: self._loot_switch("enabled"), self._loot_prepare)
        extra = min(40, max(0, (self.h-650)//4))
        self._loot_level_view(x, end, 308, 104+extra)
        y = 422+extra
        height = 84+extra
        self.box(x, y, width, height, TILE, 11, LINE)
        mid = y+height/2
        self.box(x+16, mid-20, 40, 40, "#21364d", 9)
        icon(self, "gem", x+25, mid-11, _TIERS[0][2])
        self.txt(x+71, mid-14, "Loot casuale", 17, TEXT, "b")
        self.txt(x+187, mid-14, "Blu o superiore", 14, _TIERS[0][2], "b")
        self.txt(x+71, mid+12, "Più blu e viola. Include anche oggetti dei boss e dei DLC caricati.",
                 14, DIM, limit=width-157)
        self.switch(end-63, mid, draft["randomize"], lambda: self._loot_switch("randomize"))
        y += height + 10
        height = 60+extra
        half = (width-20)*.28
        for index, (field, title, symbol) in enumerate((("enemies","Nemici","crosshair"),("chests","Casse","chest"))):
            left = x + index*(half+10)
            mid = y+height/2
            on = draft[field]
            self.box(left, y, half, height, TILE, 11, LINE)
            icon(self, symbol, left+14, mid-10, GOLD if on else QUIET, .9)
            self.txt(left+46, mid, title, 15, TEXT, "b")
            self.switch(left+half-58, mid, on, lambda key=field: self._loot_switch(key))
        left = x + 2*(half+10)
        self.box(left, y, end-left, height, TILE, 11, LINE)
        self.txt(left+14, mid-10, "Raccolta automatica", 15, TEXT, "b")
        self.txt(left+14, mid+11, "Munizioni, soldi ed eridio", 13, DIM)
        self.switch(end-58, mid, draft["collect"], lambda: self._loot_switch("collect"))

        buttons = y + height + 17 + extra//2
        self.component_footer(buttons, draft, self.loot_saved, self.loot_error, self._loot_discard, self._loot_save)

    def loot_guide(self):
        x, end = 232, self.w-28
        width = end-x
        self.txt(x, 201, "Guida a Bottino", 24, TEXT, "h")
        self.button(end-170, 183, 170, "Torna ai controlli", lambda: self.nav(0), "soft", "back")
        extra = min(40, max(0, (self.h-650)//4))
        y = 235
        for symbol, title, text in (
                ("controls", "Livello e fonti",
                 "Scegli un livello da 1 a 80. Al livello 80 puoi aggiungere da 0 a 10 livelli OP. "
                 "La modifica riguarda il nuovo equipaggiamento di nemici o casse, esclusi gli oggetti di missione."),
                ("chest", "Raccolta automatica",
                 "Entro 300 unità raccoglie soldi, eridio, munizioni, granate, razzi, gettoni Torgue, cristalli serafici "
                 "e salute se ferito. Ignora equipaggiamento e oggetti di missione."),
                ("bolt", "Attivazione",
                 "Abilita la mod e salva. Il pannello conserva le preferenze anche se PythonSDK manca. "
                 "Un componente appena creato richiede il riavvio del gioco con PythonSDK installato.")):
            height = 89+extra
            self.box(x, y, width, height, TILE, 11, LINE)
            self.box(x+15, y+height/2-19, 38, 38, "#393022", 9)
            icon(self, symbol, x+23, y+height/2-11, GOLD)
            self.txt(x+68, y+23+extra/2, title, 16, TEXT, "b")
            self.txt(x+68, y+40+extra/2, text, 14, DIM, anchor="nw", wrap=width-85)
            y += height+9
        self.txt(x, y+14, "Probabilità del loot casuale", 16, TEXT, "b")
        self.txt(end, y+14, "I pesi si adattano alle rarità disponibili.", 13, DIM, anchor="e")
        left = x
        for i, (name, weight, color) in enumerate(_TIERS):
            right = end if i == len(_TIERS)-1 else left+width*weight/100
            self.rect(left, y+36, right-left-1, 7, color)
            left = right
        col = width/3
        for i, (name, weight, color) in enumerate(_TIERS):
            left, top = x+(i%3)*col, y+62+(i//3)*21
            self.oval(left, top-4, 8, 8, color)
            self.txt(left+16, top, f"{name}   {weight}%", 13, TEXT, "b")
