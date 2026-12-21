"""One host-side switch for BL2's verified party gates."""
from art import TILE, LINE, TEXT, DIM, GOLD, GREEN, icon


class GatePanel:
    def init_gate(self):
        self.gate_note = ""

    def gate_report(self):
        return {"attiva": self.engine.gate_active, "stato": self.gate_note}

    def gate_view(self):
        x, end = 232, self.w-28
        width = end-x
        self.txt(x, 201, "Raduno con un giocatore", 25, TEXT, "h")
        self.tag(x+142, 201, "Host in cooperativa", "grey")
        self.button(end-112, 183, 112, "Guida", lambda: self.nav(1), "soft", "info")
        enabled = self.engine.gate_active
        connected = bool(self.steam.get("pid")) and self.steam.get("role","host")=="host"
        self.box(x, 242, width, 166, TILE, 12, LINE)
        self.box(x+18, 265, 48, 48, "#393022", 10)
        icon(self, "party", x+29, 276, GOLD, 1.16)
        self.txt(x+84, 278, "Tutte le zone", 20, TEXT, "h")
        self.txt(x+84, 304, "Un solo comando per i controlli di presenza riconosciuti.",
                 14, DIM, limit=width-227)
        self.txt(end-87, 289, "ON" if enabled else "OFF", 15, GOLD if enabled else DIM, "b", "e")
        ready = not (self.busy or self.action_pending or self.confirming or self.escaping)
        self.switch(end-70, 289, enabled, self.request_gate if ready and (connected or enabled) else None)
        self.line(((x+18,333),(end-18,333)),LINE)
        note = ("Verifica in corso…" if self.action_pending else
                self.gate_note or "Ospita la partita e attendi l’arrivo di almeno un compagno.")
        self.txt(x+18,370,note,14,GREEN if enabled else DIM,"b",wrap=width-36)
        self.txt(x,448,"Come funziona",17,TEXT,"b")
        self.txt(x,473,"Se ospiti la partita, un giocatore può raggiungere il punto di attivazione mentre "
                 "i compagni sono altrove. Il gioco può richiedere altre azioni o una fase precisa della missione.",
                 14,DIM,anchor="nw",wrap=width-8)
        self.txt(x,555,"La mod parte spenta. Ricontrolla lo stato dopo un cambio di mappa.",14,GOLD,limit=width)

    def gate_guide(self):
        x, end = 232, self.w-28
        self.txt(x,201,"Guida a Raduno con un giocatore",24,TEXT,"h")
        self.button(end-170,183,170,"Torna ai controlli",lambda:self.nav(0),"soft","back")
        rows = (("party","Partita ospitata","L’interruttore richiede una partita locale da host con almeno "
                 "un altro giocatore attivo. Puoi usarlo insieme a Nemici e bottino."),
                ("gate","Controlli riconosciuti","Il motore cerca 45 controlli in 24 pacchetti di mappa. "
                 "Le sequenze di missione, i pagamenti e le interazioni restano necessari."),
                ("controls","Ripristino","La mod tenta il ripristino quando la spegni, esci dal pannello o cambia "
                 "la sessione. In caso di ripristino incompleto ricarica la mappa."))
        for i,(symbol,title,body) in enumerate(rows):
            top=241+i*124
            self.box(x,top,end-x,113,TILE,11,LINE)
            icon(self,symbol,x+18,top+42,GOLD)
            self.txt(x+64,top+26,title,16,TEXT,"b")
            self.txt(x+64,top+47,body,14,DIM,anchor="nw",wrap=end-x-86)
