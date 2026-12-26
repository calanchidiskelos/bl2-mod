"""Read-only host performance view. All sampling and storage belong to the monitor."""
from math import isfinite
import tkinter as tk
from tkinter.scrolledtext import ScrolledText


BG, CARD, SOFT = "#10151d", "#192331", "#29394c"
TEXT, DIM, GOLD, GREEN = "#f4f7fc", "#b8c8db", "#ffcb58", "#69dfbd"
_METRICS = (
    ("fps", "FPS medi", 1, " FPS"),
    ("peak_ms", "Fotogramma più lento", 1, " ms"),
    ("slow", "Fotogrammi oltre 100 ms", 0, ""),
    ("ping_ms", "Ping max ospiti · stima", 0, " ms"),
    ("mod_ms", "Picco controlli per frame", 1, " ms"),
    ("drop_ms", "Picco bottino per frame", 1, " ms"),
    ("players", "Giocatori con l’host", 0, ""),
    ("ai", "Personaggi IA in mappa", 0, ""),
    ("worker_ms", "Picco in background", 1, " ms"),
    ("cpu", "CPU totale", 1, " %"),
    ("game_cpu", "CPU di BL2", 1, " %"),
    ("free_mb", "RAM disponibile", 0, " MiB"),
)


def _number(value, digits, unit):
    if type(value) not in (int, float) or not isfinite(value) or value < 0:
        return "—"
    return f"{value:.{digits}f}".replace(".", ",") + unit


class Panel:
    def __init__(self, root):
        self.root = root
        self.window = None
        self.latest = ({}, {}, (), "")

    def show(self):
        if self.window is not None and self.window.winfo_exists():
            self.window.deiconify()
            self.window.lift()
            self.window.focus_set()
            return
        win = self.window = tk.Toplevel(self.root)
        win.title("BL2 Mod Server  ·  Prestazioni")
        win.configure(bg=BG)
        win.transient(self.root)
        win.protocol("WM_DELETE_WINDOW", self.close)
        win.bind("<Escape>", lambda event: self.close())
        self.scale = max(.7, min(1.7, max(1, win.winfo_fpixels("1i") / 96),
                                 (win.winfo_screenwidth()-60) / 980,
                                 (win.winfo_screenheight()-100) / 630))
        self._layout()
        self._render()

    def close(self):
        if self.window is not None:
            self.window.destroy()
            self.window = None

    def _layout(self):
        def px(size):
            return round(size * self.scale)

        def label(parent, text="", size=15, color=DIM, bold=False):
            return tk.Label(parent, text=text, anchor="w", justify="left", padx=0, pady=0,
                            fg=color, bg=parent["bg"],
                            font=("Segoe UI", -px(size), "bold" if bold else "normal"))

        def line(parent, text="", size=15, color=DIM, bold=False, gap=0):
            widget = label(parent, text, size, color, bold)
            widget.configure(wraplength=px(870))
            widget.pack(fill="x", pady=(px(gap), 0))
            return widget

        win = self.window
        win.geometry(f"{px(980)}x{px(630)}")
        win.minsize(px(930), px(565))
        tk.Frame(win, bg=GOLD, height=px(3)).pack(fill="x")
        main = tk.Frame(win, bg=BG, padx=px(22), pady=px(16))
        main.pack(fill="both", expand=True)
        head = tk.Frame(main, bg=BG)
        head.pack(fill="x")
        label(head, "BL2 MOD", 21, GOLD, True).pack(side="left")
        label(head, "    /    Prestazioni dell’host", 20, TEXT, True).pack(side="left")
        tk.Button(head, text="Chiudi", command=self.close, font=("Segoe UI", -px(15), "bold"),
                  bg=SOFT, fg=TEXT, activebackground="#ffe1a1", activeforeground=BG, cursor="hand2",
                  relief="flat", borderwidth=0, padx=px(16), pady=px(7)).pack(side="right")
        self.status = line(main, gap=7)
        self.context = line(main, color=GREEN, bold=True, gap=6)

        grid = tk.Frame(main, bg=BG)
        grid.pack(fill="x", pady=(px(5), px(7)))
        for col in range(4):
            grid.columnconfigure(col, weight=1, uniform="metrics")
        self.values = {}
        for i, (key, title, _, _) in enumerate(_METRICS):
            row, col = divmod(i, 4)
            cell = tk.Frame(grid, bg=CARD, padx=px(11), pady=px(8))
            cell.grid(row=row, column=col, sticky="nsew",
                      padx=(px(6) if col else 0, 0), pady=(px(6), 0))
            label(cell, title, 14).pack(fill="x")
            value = self.values[key] = label(cell, "—", 22, TEXT, True)
            value.pack(fill="x", pady=(px(2), 0))

        self.reason = line(main, color=GOLD, bold=True, gap=2)
        line(main, "La CPU di BL2 vale 100% per ogni core pienamente utilizzato. "
             "Il lavoro in background si misura a parte.", 14, gap=4)
        line(main, "Storico delle misure", 17, TEXT, True, gap=11)
        self.history = ScrolledText(main, height=1, width=1, wrap="word", state="disabled",
                                    bg=CARD, fg=TEXT, bd=0, padx=px(11), pady=px(8),
                                    spacing3=px(5), font=("Segoe UI", -px(14)),
                                    selectbackground="#30517a", selectforeground=TEXT)
        self.history.pack(fill="both", expand=True, pady=(px(6), 0))
        self.rows = ()

    def update(self, load, report, history, status):
        self.latest = dict(load), dict(report), tuple(history)[-100:], status
        if self.window is not None and self.window.winfo_exists():
            self._render()

    @staticmethod
    def _set(widget, text):
        if widget["text"] != text:
            widget.configure(text=text)

    def _render(self):
        load, report, rows, status = self.latest
        self._set(self.status, status or "In attesa di dati dal monitor.")
        zone, stamp = report.get("zone") or "—", report.get("time") or "—"
        self._set(self.context, f"Mappa  {zone}    ·    Ultima misura di gioco  {stamp}")
        self._set(self.reason, report.get("reason") or "Il trattino indica un dato non disponibile.")
        for key, _, digits, unit in _METRICS:
            data = load if key in ("cpu", "game_cpu", "free_mb") else report
            self._set(self.values[key], _number(data.get(key), digits, unit))
        self._history(rows or ("Nessuna misura registrata.",))

    def _history(self, rows):
        if rows == self.rows:
            return
        # Keep selected text and the reader's position as the oldest samples expire.
        box = self.history
        follow = not self.rows or box.yview()[1] >= .999
        overlap = min(len(self.rows), len(rows))
        while overlap and self.rows[-overlap:] != rows[:overlap]:
            overlap -= 1
        expired = len(self.rows) - overlap
        box.configure(state="normal")
        if expired:
            box.delete("1.0", f"{expired+1}.0")
        if overlap < len(rows):
            box.insert("end", ("\n" if overlap else "") + "\n".join(rows[overlap:]))
        box.configure(state="disabled")
        self.rows = rows
        if follow:
            box.see("end")
