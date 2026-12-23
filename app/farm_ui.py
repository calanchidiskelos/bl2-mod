"""Combined solo and host panel. Only the main button submits."""
from dataclasses import asdict, replace

from art import BG, TILE, LINE, TEXT, DIM, GOLD, GREEN, icon
import engine
from engine import FarmSettings


_CARDS = (
    ("enemies", "Nemici comuni", "crosshair", "variants", "Varianti casuali",
     "Da ×2 aggiungi 1 per compagno. Boss, unici e gruppi di missione riconosciuti esclusi."),
    ("loot", "Quantità di equipaggiamento", "chest", "randomize", "Armi casuali e altri equipaggiamenti dal blu in su",
     "Da ×2 aggiungi 1 per compagno. Escluse le tabelle di missione riconosciute."),
)
_GUIDE = (
    ("crosshair", "Nemici comuni",
     "A ×3 i limiti passano a ×4 in due, ×5 in tre e ×6 in quattro. Le varianti includono anche Badass. "
     "Restano esclusi boss, unici e gruppi di missione riconosciuti."),
    ("chest", "Equipaggiamento",
     "A ×2 e ×3 aggiungi un’estrazione per compagno. L’equipaggiamento standard esce al 15%. "
     "A ×1 la quantità resta invariata. Le tabelle delle missioni riconosciute sono escluse."),
    ("shuffle", "Bottino casuale",
     "Anche le casse e i bonus possono dare armi bianche o verdi. Il filtro Blu+ vale per scudi, "
     "mod granata, mod di classe e reliquie nelle tabelle compatibili."),
    ("gem", "Raccolta al contatto",
     "Avvicinati fino a toccare le risorse. Il gioco gestisce la raccolta e i limiti di capienza. "
     "Prova con nuovi oggetti. Se cambi zona controlla lo stato della mod."),
)


class FarmPanel:
    def init_farm(self):
        self.farm_notes = {}
        self.farm_stats = ""
        self.farm_error = ""
        try:
            self.farm_draft = engine.read_farm()
            if not isinstance(self.farm_draft, FarmSettings):
                raise ValueError
        except (OSError, ValueError, TypeError, RuntimeError):
            self.farm_draft = FarmSettings()
            self.farm_error = "Preferenze illeggibili. Verifica i valori proposti prima di applicarli."

    def farm_report(self):
        return {"proposta": asdict(self.farm_draft), "attiva": bool(self.engine.farm_active),
                "stato": self.farm_notes.copy(),
                "osservazioni": self.farm_stats}

    def _farm_ready(self):
        return (self.page == 0 and self.pack.kind == "farm" and not self.confirming
                and not self.escaping and not self.action_pending)

    def _farm_change(self, **fields):
        if not self._farm_ready() or self.engine.farm_active:
            return
        self.farm_draft = replace(self.farm_draft, **fields)
        self.notice = ""
        self.draw()

    def _farm_submit(self, was_active):
        if not self._farm_ready() or self.busy or self.engine.farm_active != was_active:
            return
        if was_active:
            self.request_farm(None)
        elif self.steam.get("pid") and self.steam.get("role","solo") in ("solo","host"):
            self.request_farm(self.farm_draft)

    def _farm_multiplier(self, end, mid, key, editable):
        value = getattr(self.farm_draft, key)
        left = end - 216
        self.box(left, mid-19, 201, 38, BG, 9)
        for i in range(3):
            number = i+1
            x = left+3+i*65
            if number == value:
                self.box(x, mid-16, 65, 32, "#413322", 7, "#705a32")
            self.txt(x+32.5, mid, f"×{number}", 17, GOLD if number == value else DIM, "b", "center")
            if editable:
                self.hot(x, mid-16, 65, 32, lambda n=number: self._farm_change(**{key:n}))

    def _farm_toggle(self, end, mid, key, editable):
        checked = getattr(self.farm_draft, key)
        self.switch(end-63, mid, checked,
                    (lambda: self._farm_change(**{key:not checked})) if editable else None)

    def _farm_note(self, x, y, width, key, fallback):
        text = self.farm_notes.get(key) or fallback
        if key == "loot" and self.farm_notes.get("chance"):
            chance = self.farm_notes["chance"]
            if chance == "Equipaggiamento standard al 15%":
                chance = "Equipaggiamento 15%"
            text = chance+"  ·  "+text
        self.txt(x, y, " ".join(text.split()), 13, DIM, limit=width)

    def farm_view(self):
        x, end = 232, self.w-28
        width = end-x
        active = self.engine.farm_active
        role = self.steam.get("role","solo")
        connected = bool(self.steam.get("pid")) and role in ("solo","host")
        ready = self._farm_ready()
        editable = ready and not active
        self.txt(x, 201, "Nemici e bottino", 25, TEXT, "h")
        self.tag(x+self.size("Nemici e bottino", 25, "h")+18, 201, "Singolo o host", "grey")
        self.button(end-112, 183, 112, "Guida", lambda: self.nav(1), "soft", "info")
        status = self.farm_stats or ("Il gioco determina le quantità effettive."
                                     if connected else "In attesa di una partita in singolo o da host.")
        self.oval(x+1, 230, 8, 8, GREEN if active else GOLD if connected else DIM)
        self.txt(x+18, 234, " ".join(status.split()), 14, DIM, limit=width-20)

        extra = min(50, max(0, (self.h-650)/3))
        y = 254
        for key, title, symbol, toggle, label, fallback in _CARDS:
            height = 108+extra
            self.box(x, y, width, height, TILE, 11, LINE)
            mid = y+28+extra*.22
            self.box(x+16, mid-19, 38, 38, "#393022", 9)
            icon(self, symbol, x+24, mid-11, GOLD)
            self.txt(x+68, mid, title, 17, TEXT, "b", limit=width-300)
            self._farm_multiplier(end, mid, key, editable)
            mid = y+65+extra*.55
            self.txt(x+68, mid, label, 15, TEXT, limit=width-155)
            self._farm_toggle(end, mid, toggle, editable)
            self._farm_note(x+68, y+height-19-extra*.17, width-86, key, fallback)
            y += height+10

        height = 74+extra
        self.box(x, y, width, height, TILE, 11, LINE)
        mid = y+height/2
        self.box(x+16, mid-19, 38, 38, "#393022", 9)
        icon(self, "gem", x+24, mid-11, GOLD)
        self.txt(x+68, mid-12, "Raccolta automatica al contatto", 17, TEXT, "b", limit=width-155)
        self._farm_note(x+68, mid+13, width-155, "collect", "Munizioni, soldi, eridio e altre risorse.")
        self._farm_toggle(end, mid, "collect", editable)

        y = self.h-61
        if self.action_pending:
            hint = "Operazione in corso…"
        elif active:
            hint = "Disattiva la mod per modificare i valori."
        elif role == "guest":
            hint = "Ospite · Solo chi ospita può modificare il mondo condiviso."
        elif connected and role == "host":
            hint = "Host · Da ×2 si aggiunge 1 per compagno, fino a ×6."
        elif self.farm_error:
            hint = self.farm_error
        elif connected:
            hint = "Controlla i valori e conferma con Applica."
        else:
            hint = "Carica una partita in singolo o da host."
        self.txt(x, y+20, hint, 14, GOLD if self.farm_error and not active else DIM, wrap=width-190)
        can_submit = ready and not self.busy and (active or connected)
        self.button(end-164, y, 164, "Disattiva" if active else "Applica",
                    (lambda: self._farm_submit(active)) if can_submit else None, "soft" if active else "primary",
                    "reset" if active else "check", h=40)

    def farm_guide(self):
        x, end = 232, self.w-28
        width = end-x
        self.txt(x, 201, "Guida a Nemici e bottino", 24, TEXT, "h", limit=width-185)
        self.button(end-170, 183, 170, "Torna ai controlli", lambda: self.nav(0), "soft", "back")
        height = min(130, (self.h-284)/4)
        y = 235
        for symbol, title, text in _GUIDE:
            self.box(x, y, width, height, TILE, 11, LINE)
            self.box(x+15, y+height/2-19, 38, 38, "#393022", 9)
            icon(self, symbol, x+23, y+height/2-11, GOLD)
            top = y+21+(height-91)/2
            self.txt(x+68, top, title, 16, TEXT, "b")
            self.txt(x+68, top+15, text, 14, DIM, anchor="nw", wrap=width-85)
            y += height+9
