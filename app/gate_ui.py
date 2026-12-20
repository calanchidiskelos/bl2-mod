"""One global host preference for all supported co-op checks."""
from dataclasses import asdict

from art import TILE, LINE, TEXT, DIM, GOLD, GREEN, icon
from deathtrap import PatchError
from loot_ui import ComponentPanel
import gate_install
from gate_rules import Settings


class GatePanel(ComponentPanel):
    def init_gate(self):
        self.gate_status = None
        self.gate_error = ""
        try:
            self.gate_saved = gate_install.read_settings()
        except (OSError, ValueError, PatchError):
            self.gate_saved = Settings()
            self.gate_error = "Impostazioni non leggibili."

    @staticmethod
    def read_gate(steam):
        try:
            return gate_install.inspect(steam)
        except (OSError, ValueError, PatchError):
            return None

    def gate_report(self):
        return {"salvato": asdict(self.gate_saved),
                "componente_attivo": bool(self.gate_status and self.gate_status.ready)}

    def toggle_gate(self):
        if self.page != 0 or self.pack.kind != "party_gate" or self.escaping or self.confirming:
            return
        choice = Settings(enabled=not self.gate_saved.enabled)
        detail = ("In tutte le zone compatibili basterà un giocatore al punto di attivazione."
                  if choice.enabled else "Ripristina i controlli di presenza del gioco in tutte le zone.")
        if self.confirm_settings(choice, detail, self.gate_status, self.gate_error, gate_install.save_settings):
            self.gate_saved = choice
            self.gate_error = ""
        self.draw()

    def gate_view(self):
        x, end = 232, self.w-28
        width = end-x
        self.txt(x, 201, "Basta Uno", 25, TEXT, "h")
        self.tag(x+142, 201, "Host in cooperativa", "grey")
        self.button(end-112, 183, 112, "Guida", lambda: self.nav(1), "soft", "info")
        self.component_status(self.gate_status,
                              lambda: self.prepare_component(self.gate_status, gate_install.prepare))
        enabled = self.gate_saved.enabled
        extra = min(42, max(0, (self.h-650)//4))
        top = 314
        height = 154 + 2*extra
        self.box(x, top, width, height, TILE, 12, LINE)
        mid = top + 49 + extra//2
        self.box(x+18, mid-24, 48, 48, "#393022", 10)
        icon(self, "party", x+29, mid-13, GOLD, 1.16)
        self.txt(x+84, mid-11, "Tutte le zone", 20, TEXT, "h")
        self.txt(x+84, mid+15, "Un solo comando per tutti i controlli di presenza compatibili.",
                 14, DIM, limit=width-232)
        self.txt(end-87, mid, "ON" if enabled else "OFF", 15, GOLD if enabled else DIM, "b", "e")
        self.switch(end-70, mid, enabled, self.toggle_gate)
        self.line(((x+18,mid+43),(end-18,mid+43)), LINE)
        if self.gate_error:
            note = self.gate_error
        elif enabled:
            note = ("Preferenza attiva. In cooperativa il controllo spetta a chi ospita la partita."
                    if self.gate_status and self.gate_status.ready else
                    "Preferenza attiva. Serve il componente caricato da PythonSDK per applicarla in partita.")
        else:
            note = "Mod disattivata. Il gioco mantiene le sue regole di presenza."
        self.txt(x+18, mid+73+extra//2, note, 14, GREEN if enabled and self.gate_status and self.gate_status.ready else DIM,
                 "b", wrap=width-36)
        y = top + height + 27 + extra//2
        self.txt(x, y, "Come funziona", 16, TEXT, "b")
        self.txt(x, y+20, "Se ospiti la partita, un giocatore può raggiungere il punto di attivazione "
                 "mentre i compagni sono altrove. Gli altri requisiti, come gli obiettivi di missione, restano validi.",
                 14, DIM, anchor="nw", wrap=width-8)
        self.txt(x, y+82, "La scelta viene salvata dopo la conferma.", 13, DIM)

    def gate_guide(self):
        x, end = 232, self.w-28
        width = end-x
        self.txt(x, 201, "Guida a Basta Uno", 24, TEXT, "h")
        self.button(end-170, 183, 170, "Torna ai controlli", lambda: self.nav(0), "soft", "back")
        extra = min(42, max(0, (self.h-650)//4))
        top = 235
        for symbol, title, text in (
                ("party", "Ospita la partita",
                 "Abilita Basta Uno sul PC di chi ospita la cooperativa. L’interruttore vale per tutte le zone. "
                 "Se entri nella partita di un altro giocatore, la preferenza locale non controlla il suo mondo."),
                ("gate", "Raggiungi il punto di attivazione",
                 "Per i controlli compatibili basta che un giocatore sia presente. Il gioco può ancora richiedere "
                 "un’interazione, un pagamento, un personaggio o una fase precisa della missione."),
                ("controls", "Componente di gioco",
                 "Puoi salvare l’impostazione anche senza PythonSDK. Per applicarla, il gioco deve caricare il "
                 "componente. Al primo avvio dopo la creazione verifica lo stato nei controlli di Basta Uno.")):
            height = 112+extra
            self.box(x, top, width, height, TILE, 11, LINE)
            self.box(x+15, top+height/2-19, 38, 38, "#393022", 9)
            icon(self, symbol, x+23, top+height/2-11, GOLD)
            self.txt(x+68, top+25+extra/2, title, 16, TEXT, "b")
            self.txt(x+68, top+43+extra/2, text, 14, DIM, anchor="nw", wrap=width-85)
            top += height+12
