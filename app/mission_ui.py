"""Single-player side mission panel. Drawing the page never sends input."""
from art import TILE, LINE, TEXT, DIM, GOLD, GREEN, icon


class MissionPanel:
    def _missions_ready(self, active, pid):
        if (self.page != 9 or self.confirming or self.escaping or self.action_pending
                or self.closing or self.engine.missions_active != active):
            return False
        # Stop must remain available during polling, even if BL2 disconnected.
        return active or bool(not self.busy and pid and self.steam.get("pid") == pid)

    def _missions_toggle(self, active, pid):
        if self._missions_ready(active, pid):
            self.request_missions()

    def mission_view(self):
        left, end = 232, self.w-28
        width = end-left
        active = self.engine.missions_active
        pid = self.steam.get("pid")
        extra = min(36, max(0, (self.h-650)//4))
        self.title("Missioni secondarie", "Parla con un personaggio o apri la bacheca. Il pannello non avvia dialoghi.",
                   "In singolo")

        y, height = 254, 84+extra
        mid = y+height/2
        color = GREEN if active else GOLD
        self.box(left, y, width, height, "#192b29" if active else TILE, 12,
                 "#31524a" if active else LINE)
        self.box(left+18, mid-23, 46, 46, "#20443b" if active else "#393022", 10)
        icon(self, "logs", left+28, mid-13, color, 1.18)
        self.txt(left+80, mid-13, "Accetta secondarie", 19, TEXT, "h")
        self.txt(left+80, mid+14, "All’attivazione il pannello crea una copia dell’ultimo salvataggio.",
                 14, DIM, limit=width-232)
        self.txt(end-87, mid, "Attivo" if active else "Spento", 15, GREEN if active else DIM, "b", "e")
        callback = None
        if self._missions_ready(active, pid):
            callback = lambda: self._missions_toggle(active, pid)
        self.switch(end-66, mid, active, callback)

        y += height+12
        row = 46+extra/2
        self.box(left, y, width, row*3, TILE, 12, LINE)
        note = self.missions_note
        if self.action_pending:
            note = "Operazione in corso…"
        elif not note:
            note = ("Avvia BL2 e carica una partita in singolo." if not pid else
                    "In attesa di una proposta." if active else "Lettura disattivata.")
        values = (
            ("Lettura", note, GREEN if active else TEXT),
            ("Ultima proposta", self.missions_offer or "Nessuna proposta rilevata", GOLD if self.missions_offer else DIM),
            ("Ultimo esito", self.missions_last or "Nessun comando inviato", TEXT if self.missions_last else DIM),
        )
        for i, (label, text, ink) in enumerate(values):
            top = y+i*row
            if i:
                self.line(((left+18, top), (end-18, top)), LINE)
            self.txt(left+18, top+row/2, label, 14, DIM, "b")
            space = width-184
            self.txt(left+165, top+row/2, " ".join(text.split()), 14, ink, "b" if i == 1 else "",
                     wrap=space, limit=space*1.72)

        y += 3*row+12
        gap = 46+extra/2
        self.box(left, y+4, 56, 27, "#393022", 6, "#66502d")
        self.txt(left+28, y+17, "Invio", 14, GOLD, "b", "center")
        self.txt(left+70, y+17, "Lascia la proposta aperta con BL2 in primo piano. Il pannello preme Invio "
                 "per accettare in sequenza le secondarie che il gioco propone.",
                 14, TEXT, "b", wrap=width-72)
        icon(self, "shield", left+17, y+gap+6, DIM)
        self.txt(left+70, y+gap+17, "La sequenza si ferma quando si chiude la finestra delle proposte. "
                 "Missioni principali e ricompense restano manuali.",
                 14, DIM, wrap=width-72)
        icon(self, "info", left+17, y+2*gap+6, DIM)
        self.txt(left+70, y+2*gap+17, "La mod resta attiva nelle altre schede. Si ferma in cooperativa o all’uscita.",
                 14, DIM, wrap=width-72)
