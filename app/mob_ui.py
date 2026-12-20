"""Common enemy multiplier preferences, independent of the loot mod."""
from dataclasses import asdict

from art import TILE, LINE, TEXT, DIM, GOLD, icon
from deathtrap import PatchError
from loot_ui import ComponentPanel
import mob_install
from mob_rules import Settings


class MobPanel(ComponentPanel):
    def init_mobs(self):
        self.mob_status = None
        self.mob_error = ""
        try:
            self.mob_saved = mob_install.read_settings()
        except (OSError, ValueError, PatchError):
            self.mob_saved = Settings()
            self.mob_error = "Impostazioni non leggibili."
        self.mob_draft = asdict(self.mob_saved)

    @staticmethod
    def read_mobs(steam):
        try:
            return mob_install.inspect(steam)
        except (OSError, ValueError, PatchError):
            return None

    def mob_report(self):
        return {"salvato": asdict(self.mob_saved), "proposta": self.mob_draft.copy(),
                "componente_attivo": bool(self.mob_status and self.mob_status.ready)}

    def _mob_change(self, **fields):
        if self.confirming or self.page != 0 or self.pack.kind != "mobs":
            return
        self.mob_draft.update(fields)
        self.notice = ""
        self.draw()

    def _mob_discard(self):
        self.keyboard = None
        self._mob_change(**asdict(self.mob_saved))

    def _mob_save(self):
        if self.page != 0 or self.pack.kind != "mobs" or self.escaping or self.confirming:
            return
        try:
            choice = Settings(**self.mob_draft)
        except (ValueError, PatchError) as exc:
            self.tell(str(exc))
            return
        detail = f"Nemici comuni ×{choice.multiplier} · "
        detail += ("Nessun rinforzo" if choice.multiplier == 1 else
                   "Rinforzi casuali" if choice.randomize else "Stesso tipo di nemico")
        if self.confirm_settings(choice, detail, self.mob_status, self.mob_error, mob_install.save_settings):
            self.mob_saved = choice
            self.mob_error = ""
        self.draw()

    def mob_view(self):
        x, end = 232, self.w - 28
        width = end - x
        draft = self.mob_draft
        self.component_header(self.mob_status, draft,
                              lambda: self._mob_change(enabled=not draft["enabled"]),
                              lambda: self.prepare_component(self.mob_status, mob_install.prepare))
        extra = min(40, max(0, (self.h-650)//4))
        y = 308
        self.box(x, y, width, 138+extra, TILE, 11, LINE)
        self.txt(x+17, y+25, "Numero di nemici comuni", 17, TEXT, "b")
        self.txt(end-17, y+25, "Solo gruppi compatibili", 13, DIM, "b", "e")
        tile_width = (width-54)/3
        top = y+48
        for i, label in enumerate(("Come nel gioco", "Uno in più", "Due in più")):
            left = x+17+i*(tile_width+10)
            active = draft["multiplier"] == i+1
            color = GOLD if active else DIM
            self.box(left, top, tile_width, 73+extra, "#3b3222" if active else "#262d38",
                     9, "#715a2c" if active else "#353e4c")
            self.txt(left+14, top+23+extra/2, f"×{i+1}", 21, GOLD if active else TEXT, "h")
            for j in range(i+1):
                icon(self, "crosshair", left+tile_width-31-23*j, top+14+extra/2, color, .8)
            self.txt(left+14, top+51+extra/2, label, 14, color, "b")
            self.hot(left, top, tile_width, 73+extra,
                     lambda n=i+1: self._mob_change(multiplier=n, randomize=draft["randomize"] and n>1))
        y += 148+extra
        height = 87+extra
        mid = y+height/2
        can_random = draft["multiplier"] > 1
        self.box(x, y, width, height, TILE, 11, LINE)
        self.box(x+16, mid-20, 40, 40, "#393022", 9)
        icon(self, "shuffle", x+25, mid-11, GOLD)
        self.txt(x+71, mid-13, "Rinforzi casuali", 17, TEXT, "b")
        self.txt(x+71, mid+12, "Varia solo i nemici aggiunti scegliendo tra varianti comuni compatibili."
                 if can_random else "Scegli ×2 o ×3 per aggiungere rinforzi.", 14, DIM, limit=width-155)
        self.switch(end-63, mid, can_random and draft["randomize"],
                    (lambda: self._mob_change(randomize=not draft["randomize"])) if can_random else None)
        self.txt(x, y+height+23+extra/2, "Esclusi boss, nemici speciali, gruppi di missione, misti o non riconosciuti.",
                 14, DIM, limit=width)
        self.component_footer(593+3*extra+extra//2, draft, self.mob_saved, self.mob_error,
                              self._mob_discard, self._mob_save)

    def mob_guide(self):
        x, end = 232, self.w - 28
        width = end-x
        self.txt(x, 201, "Guida a Nemici", 24, TEXT, "h")
        self.button(end-170, 183, 170, "Torna ai controlli", lambda: self.nav(0), "soft", "back")
        extra = min(40, max(0, (self.h-650)//4))
        y = 235
        for symbol, title, text in (
                ("crosshair", "Moltiplicatore",
                 "Con ×1 resta il numero originale. Con ×2 si prova ad aggiungere un rinforzo per nemico "
                 "comune e con ×3 due. I limiti del gioco possono ridurre il totale."),
                ("shuffle", "Varianti casuali",
                 "I nemici originali restano invariati. Il gioco sceglie i rinforzi fra le varianti comuni "
                 "compatibili. Senza questa opzione il pannello richiede lo stesso tipo di nemico."),
                ("shield", "Esclusioni",
                 "I gruppi misti, di missione e non riconosciuti vengono ignorati. La mod esclude boss e "
                 "nemici speciali. Prova ×2 prima di aumentare ulteriormente il numero di avversari."),
                ("bolt", "Attivazione",
                 "Abilita la mod e salva. Puoi salvare anche senza PythonSDK. Per applicare le regole "
                 "serve il componente caricato nel gioco. Se appena creato, riavvia BL2 con PythonSDK.")):
            height = 89+extra
            self.box(x, y, width, height, TILE, 11, LINE)
            self.box(x+15, y+height/2-19, 38, 38, "#393022", 9)
            icon(self, symbol, x+23, y+height/2-11, GOLD)
            self.txt(x+68, y+23+extra/2, title, 16, TEXT, "b")
            self.txt(x+68, y+40+extra/2, text, 14, DIM, anchor="nw", wrap=width-85)
            y += height+9
