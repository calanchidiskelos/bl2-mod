"""Read-only host performance view. All sampling and storage belong to the monitor."""
from dataclasses import dataclass
from datetime import datetime, timedelta
from math import ceil, floor, isfinite
import re
import tkinter as tk
from tkinter.scrolledtext import ScrolledText

from server_performance import _DEN_REASONS, _SECTIONS, _checks, _density, _hit_labels, _muzzle


BG, CARD, SOFT = "#10151d", "#192331", "#29394c"
TEXT, DIM, GOLD, GREEN = "#f4f7fc", "#b8c8db", "#ffcb58", "#69dfbd"
BLUE, RED = "#82bfff", "#ff9589"
_LEVELS = (("Normale", GREEN), ("Sotto carico", GOLD), ("Sovraccarico", RED))
_TAIL = (("p95_ms", "P95", " ms"), ("p99_ms", "P99", " ms"), ("over33", "Oltre 33 ms", ""),
         ("over50", "Oltre 50 ms", ""), ("slow", "Oltre 100 ms", ""), ("pause_ms", "Pausa max", " ms"))
_SPAWN_PEAK = ("Picco IA per fotogramma", "Picco IA per tick")
_WORK = (("deaths", "Morti rilevate", ""), ("pending_loot", "Picco bonus in attesa", ""),
         ("ai_spawns", "Comparse IA", ""), ("ai_spawn_peak", _SPAWN_PEAK, ""),
         ("scan_ms", "Ricerca gruppi", " ms"), ("worker_ms", "Ciclo in background", " ms"))
_MATCH = (("Squadra", (("playing", "Ospiti attivi"), ("kills", "Uccisioni confermate"),
                      ("second_wind", "Second Wind"), ("revive", "Rianimazioni ricevute"),
                      ("travel_ok", "Teleport riusciti"), ("travel_fail", "Teleport falliti"))),
          ("Raccolta automatica", (("pickup_attempts", "Tentativi"), ("pickups", "Raccolte confermate"),
                                    ("collected", "Attribuite ai giocatori"), ("reserve_used", "Da riserva"),
                                    ("shared_attempts", "Tentativi di condivisione"),
                                    ("shared", "Benefici altrui a campione"))))
_BONUS = (("Bottino bonus", (("bosses", "Boss idonei"), ("bonus_resources", "Risorse aggiunte"),
                           ("gear_blue", "Da tabella blu"), ("gear_purple", "Da tabella viola"))),
          ("Equipaggiamento bonus", (("gear_weapons", "Armi"), ("gear_launchers", "    di cui lanciarazzi"),
                                     ("gear_shields", "Scudi"), ("gear_grenades", "Mod granate"),
                                     ("gear_mods", "Mod di classe"), ("gear_relics", "Reliquie"))))
_COMBAT = (("Gruppi monitorati", (("hostiles", "Nemici attivi"), ("fighting", "Ospiti in combattimento"),
                                ("roll_pending", "Estrazioni in attesa"), ("gear_peak_us", "Picco di generazione"))),
           ("Uccisioni per categoria", (("kills_common", "Comuni"), ("kills_badass", "Badass"),
                                       ("kills_super", "Super e Ultimate Badass"), ("kills_boss", "Boss"),
                                       ("kills_raid", "Boss raid"), ("kills_unknown", "Altri o sconosciuti"))))
_RARITIES = (("Rarità effettiva del bonus", (("rarity_white", "Comune"), ("rarity_green", "Non comune"),
                                           ("rarity_blue", "Raro"), ("rarity_purple", "Epico"),
                                           ("rarity_etech", "E-tech"), ("rarity_orange", "Leggendario"),
                                           ("rarity_pearl", "Perlaceo"), ("rarity_seraph", "Serafico"),
                                           ("rarity_unknown", "Non identificata"))),
             ("Estrazioni", (("roll_ok", "Riuscite"),
                             ("roll_fallback", "Di cui con altra tabella"),
                             ("roll_reserved", "Saltate per tutela missioni"))))
_RARITY_COLORS = {"rarity_white": TEXT, "rarity_green": "#92dc84", "rarity_blue": BLUE,
                  "rarity_purple": "#cbacff", "rarity_etech": "#fa90da", "rarity_orange": "#ffac6a",
                  "rarity_pearl": "#76e4ef", "rarity_seraph": "#ff9eab"}
_WEAPONS = (("Armi bonus", (("weapon_pistol", "Pistole"), ("weapon_smg", "Mitragliette"),
                            ("weapon_rifle", "Fucili d’assalto"), ("weapon_shotgun", "Fucili a pompa"),
                            ("weapon_sniper", "Fucili di precisione"), ("weapon_launcher", "Lanciarazzi"),
                            ("weapon_other", "Altre"))),
            ("Problemi di estrazione", (("roll_missing", "Tabella mancante"), ("roll_blocked", "Escluse dai controlli"),
                                       ("roll_refused", "Rifiuti del gioco"), ("roll_expired", "Scadute o annullate"),
                                       ("roll_full", "Coda piena"))))
_SERVICES = {"teleport": "Teleport", "lobby": "Lobby", "damage": "Danni", "travel": "Viaggio",
             "quest": "Missioni", "gate": "Raduno", "dialog": "Dialoghi", "loot": "Raccolta",
             "revive": "Rianimazione", "voice": "Voce", "rank": "Grado Duro", "bonus": "Bottino bonus",
             "onslaught": "Abilità"}
_FAULTS = {1: ("In pausa", GOLD), 2: ("In pausa", GOLD), 3: ("Sospeso", RED), 4: ("Verifica", RED)}
_MODULES = {"enemies": "nemici", "loot": "bottino", "chance": "rilascio standard", "collect": "raccolta"}
_QUALITY = {"Regolare": GREEN, "Variabile": GOLD, "Ping alto": RED, "In misura": BLUE}
_DEN_ACTIVITY = (("pending_groups", "Gruppi in attesa di rinforzi"), ("scan_ms", "Tempo massimo di ricerca"),
                 ("hostiles", "Nemici attivi nei gruppi gestiti"), ("fighting", "Ospiti in combattimento"),
                 ("ai_spawns", "Comparse IA nell’intervallo"), ("ai_spawn_peak", _SPAWN_PEAK))
_HIT_COLUMNS = (("ping", "Ping", 70), ("events", "Eventi", 60), ("applied", "Con calo", 75),
                ("protected", "Protetti", 70), ("flat", "Senza calo", 87), ("streak", "Serie max", 83),
                ("unknown", "Incerti", 62), ("raw", "In ingresso", 113), ("shield", "Scudo perso", 113),
                ("hp", "Vita persa", 113))
_HIT_DETAILS = (("friendly", "Non ostili"), ("zero", "Danno zero"), ("late", "Calo successivo"),
                ("family", "Serie max · Arma osservata"), ("damage", "Serie max · Tipo di danno"))


def _number(value, digits=0, unit=""):
    if type(value) not in (int, float) or not isfinite(value) or value < 0:
        return "—"
    return f"{value:.{digits}f}".replace(".", ",") + unit


def _guest_rows(pings):
    """An empty or unmeasured slot never looks like a zero-latency guest."""
    slots = pings if isinstance(pings, (tuple, list)) else ()
    for i in range(4):
        pair = slots[i] if i < len(slots) else None
        if not isinstance(pair, (tuple, list)) or len(pair) != 2 or not pair[0]:
            yield "—", "—"
        else:
            yield _number(pair[0], 0, " ms"), _number(pair[1], 0, " ms")


def _hit_value(key, value):
    if key=="ping":
        return _number(value or None, 0, " ms")
    if key in ("raw", "shield", "hp") and type(value) is int and value>=0:
        return f"{value:,}".replace(",", ".")
    return _number(value)


def _hit_notice(active, rows):
    if active is False:
        return "Rilevamento danni non disponibile sull’host.", GOLD
    if active is not True:
        return "In attesa di una misura dei danni.", DIM
    if not any(rows):
        return "Nessun ospite osservato in questo intervallo.", DIM
    if not any(row.get("events") for row in rows):
        if any(row.get("zero") for row in rows):
            return "L’host ha ricevuto solo eventi con danno zero.", BLUE
        return "Nessun evento di danno rilevato in questo intervallo.", DIM
    alerts = [str(i) for i, row in enumerate(rows, 1) if row.get("streak", 0)>=3]
    if alerts:
        group = "Ospite " if len(alerts)==1 else "Ospiti "
        return ("Da verificare  ·  " + group + ", ".join(alerts)
                + "  ·  Almeno 3 eventi senza calo. La serie da sola non dimostra una desincronizzazione."), GOLD
    if any(row.get("unknown") for row in rows):
        return "Misura parziale  ·  Per alcuni eventi manca il confronto prima e dopo.", BLUE
    if any(row.get("late") for row in rows):
        return "Calo successivo rilevato  ·  Il collegamento con il colpo resta incerto.", BLUE
    return "Nessuna serie di 3 o più eventi senza calo sullo stesso bersaglio.", DIM


def _session_rows(peers):
    """Keep the four anonymous slots in place, even before a first ping."""
    peers = peers if isinstance(peers, (tuple, list)) else ()
    for i in range(4):
        peer = peers[i] if i < len(peers) and isinstance(peers[i], dict) else {}
        occupied = peer.get("occupied")
        if occupied is not True:
            yield (str(i+1) + ("    Libero" if occupied is False else "    —"),) + ("—",)*7
            continue
        seconds = peer.get("seconds")
        duration = "—"
        if type(seconds) is int and seconds >= 0:
            hours, rest = divmod(seconds, 3600)
            duration = f"{hours:02}:{rest//60:02}:{rest%60:02}"
        ping = tuple(_number(peer.get(k) or None, 0, " ms") for k in ("now", "median", "p95"))
        yield (f"{i+1}    Occupato", duration, *ping, _number(peer.get("delta"), 0, " ms"),
               _number(peer.get("samples")), peer.get("quality") or "—")


def _session_events(events):
    events = events if isinstance(events, (tuple, list)) else ()
    rows = []
    for text in events[:5]:
        if isinstance(text, str) and text:
            match = re.fullmatch(r"(\d\d:\d\d:\d\d) · (.+)", text)
            rows.append(match.groups() if match else ("", text))
    if not rows:
        rows.append(("", "Nessun evento disponibile."))
    return tuple(rows) + (("", ""),)*(5-len(rows))


def _service_rows(report):
    # A missing reading must never look like successful execution in 0 ms.
    costs, faults = report.get("costs", {}), report.get("faults", {})
    for key in _SERVICES:
        value = _number(costs.get(key), 2)
        status = _FAULTS.get(faults.get(key))
        if status is None:
            status = ("OK", GREEN) if value != "—" and "faults" in report else ("—", DIM)
        yield key, value, *status


def _match_notice(report):
    warnings = []
    missing = [name for key, name in _MODULES.items() if key in report.get("missing", ())]
    if missing:
        warnings.append("Moduli mancanti  ·  " + ", ".join(missing))
    if 4 in report.get("faults", {}).values():
        warnings.append("Verifica  ·  Ripristino da controllare")
    if warnings:
        return "     /     ".join(warnings), GOLD
    if not any(key in report for key in ("stats", "costs", "faults", "playing", "errors", "recoveries")):
        return "In attesa delle statistiche della partita.", DIM
    return "Totali dall’avvio delle mod. I picchi si riferiscono all’ultimo intervallo di 10 s. Il trattino indica un dato assente.", DIM


@dataclass(frozen=True)
class _Point:
    end: datetime
    zone: str
    fps: float
    peak: float
    p99: float | None
    paused: bool
    incidents: tuple[str, ...]
    clock: str = "render"


def _coincidences(line):
    # Only use data from the actual slowest frame. Window maxima, network
    # snapshots and the background thread may refer to different moments.
    labels = []
    if "picco ricorrente ogni 60 s" in line:
        labels.append("ricorrenza ogni 60 s")
    frame = re.search(r" · Nel (?:fotogramma|tick) più lento · controlli ([\d.]+) ms · bottino ([\d.]+) ms", line)
    if frame:
        controls, drop = map(float, frame.groups())
        if drop >= 1:
            labels.append("bottino " + _number(drop, 1, " ms"))
        section = re.search(r" · controllo più lungo · ([a-z ]+) ([\d.]+) ms", line)
        if section and section[1] in _SECTIONS and float(section[2]) >= 1:
            labels.append(section[1] + " " + _number(float(section[2]), 1, " ms"))
        elif controls >= 1:
            labels.append("controlli " + _number(controls, 1, " ms"))
    spawns = re.search(r" · nel (?:fotogramma|tick) più lento ([1-9]\d*)", line)
    if spawns:
        labels.append("comparse IA " + spawns[1])
    return "   ·   ".join(labels) or "Nessun segnale concomitante misurato"


def _point(line):
    """The v1 prefix also survives rotation and restarting with an older log."""
    try:
        date, zone, _, _, fps, maximum, _ = line.split(" · ", 6)
        end = datetime.strptime(date, "%d/%m/%Y %H:%M:%S")
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", zone):
            return
        match = re.fullmatch(r"max ([\d.]+) ms alle (\d\d:\d\d:\d\d)", maximum)
        value, _, unit = fps.rpartition(" ")
        if not match or unit not in ("FPS", "tick/s"):
            return
        clock = "tick" if unit == "tick/s" else "render"
        rate, peak = float(value), float(match[1])
        if not (0 <= rate <= 10000 and 0 <= peak <= 1500):
            return
        def optional(name, limit):
            field = re.search(r" · " + name + r" ([\d.]+) ms", line)
            if field and 0 <= (n := float(field[1])) <= limit:
                return n

        rows = []
        source = "Tick   ·   " if clock == "tick" else ""
        if peak > 33 or re.search(r" · oltre 33 ms [1-9]\d*", line):
            when = datetime.strptime(date[:11]+match[2], "%d/%m/%Y %H:%M:%S")
            if when > end:  # the ten-second window can cross midnight
                when -= timedelta(days=1)
            rows.append(f"{when:%d/%m %H:%M:%S}   ·   {zone}   ·   {source}{_number(peak, 1, ' ms')}   ·   "
                        + _coincidences(line))
        pause = optional("pausa", 86400000) or 0
        if pause >= 1500:
            rows.append(f"Misura del {end:%d/%m %H:%M:%S}   ·   {zone}   ·   {source}"
                        f"Pausa rilevata   ·   {_number(pause/1000, 1, ' s')}")
        return _Point(end, zone, rate, peak, optional("p99", 1500), pause >= 1500, tuple(rows), clock)
    except (ValueError, OverflowError):
        return  # skip individual incomplete lines without hiding the other samples


def _runs(points, key):
    """Use a separate line after travel, missing readings or a gap in sampling."""
    previous = None
    for i, point in enumerate(points):
        value = getattr(point, key)
        if value is None:
            previous = None
            continue
        connected = (previous is not None and not point.paused and previous.zone == point.zone
                     and 0 < (point.end - previous.end).total_seconds() <= 15)
        yield i, value, connected
        previous = point


class _Plot(tk.Canvas):
    def __init__(self, parent, px, frames):
        super().__init__(parent, bg=CARD, highlightthickness=0, width=1, height=1)
        self.px, self.frames, self.points = px, frames, ()
        self.bind("<Configure>", self.draw)

    def draw(self, event=None):
        w, h, px, points = self.winfo_width(), self.winfo_height(), self.px, self.points
        self.delete("all")
        if w < px(100) or h < px(60):
            return

        def caption(x, y, text, anchor="center"):
            self.create_text(x, y, text=text, font=("Segoe UI", -px(13)), fill=DIM, anchor=anchor)

        if not points:
            caption(w/2, h/2, "In attesa della prima misura")
            return
        left, right, top, bottom = px(46), w-px(11), px(12), h-px(29)
        if self.frames:
            low, high = 0, max(50, 10*ceil(max(max(p.peak, p.p99 or 0) for p in points)/10))
            series = (("peak", GOLD), ("p99", BLUE))
        else:
            low = min(50, 10*floor(min(p.fps for p in points)/10))
            high = max(60, 10*ceil(max(p.fps for p in points)/10))
            series = (("fps", GREEN),)

        def ordinate(value):
            return bottom - (bottom-top)*(value-low)/(high-low)

        for level in (low, (low+high)//2, high):
            y = ordinate(level)
            self.create_line(left, y, right, y, fill=SOFT)
            caption(left-px(8), y, str(level), "e")
        caption(left, h-px(11), points[0].end.strftime("%H:%M:%S"), "w")
        if len(points) > 1:
            caption(right, h-px(11), points[-1].end.strftime("%H:%M:%S"), "e")
            caption((left+right)/2, h-px(11), f"{len(points)} misure")
        for field, color in series:
            prev = None
            for i, value, join in _runs(points, field):
                x = left + (right-left)*i/max(1, len(points)-1)
                y = ordinate(value)
                if join:
                    self.create_line(*prev, x, y, width=px(2), fill=color)
                if not join or i == len(points)-1:
                    r = px(3)
                    self.create_oval(x-r, y-r, x+r, y+r, fill=color, outline="")
                prev = x, y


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
                                 (win.winfo_screenwidth()-60) / 1080,
                                 (win.winfo_screenheight()-100) / 720))
        self._layout()
        self._render()

    def close(self):
        if self.window is not None:
            self.window.destroy()
            self.window = None

    def _layout(self):
        def px(size):
            return round(size * self.scale)

        self.clock_labels = []
        self.history_clock = "render"

        def label(parent, text="", size=15, color=DIM, bold=False):
            # A pair provides the PostRender and PlayerTick captions respectively.
            titles = text if isinstance(text, tuple) else None
            widget = tk.Label(parent, text=titles[0] if titles else text, anchor="w", justify="left",
                              padx=0, pady=0, fg=color, bg=parent["bg"],
                              font=("Segoe UI", -px(size), "bold" if bold else "normal"))
            if titles:
                self.clock_labels.append((widget, *titles))
            return widget

        def button(parent, text, command, pad=16):
            return tk.Button(parent, text=text, command=command, font=("Segoe UI", -px(15), "bold"),
                             bg=SOFT, fg=TEXT, activebackground="#ffe1a1", activeforeground=BG,
                             cursor="hand2", relief="flat", bd=0, padx=px(pad), pady=px(7))

        def cells(parent, titles, fill=False):
            for index, title in enumerate(titles):
                parent.columnconfigure(index, weight=1, uniform="cells")
                cell = tk.Frame(parent, bg=CARD, padx=px(13), pady=px(10))
                cell.grid(row=0, column=index, sticky="nsew", padx=(px(8) if index else 0, 0))
                if title:
                    label(cell, title, 14).pack(fill="x")
                yield cell
            if fill:
                parent.rowconfigure(0, weight=1)

        win = self.window
        win.geometry(f"{px(1080)}x{px(720)}")
        win.minsize(px(1010), px(715))
        tk.Frame(win, bg=GOLD, height=px(3)).pack(fill="x")
        main = tk.Frame(win, bg=BG, padx=px(22), pady=px(15))
        main.pack(fill="both", expand=True)
        head = tk.Frame(main, bg=BG)
        head.pack(fill="x")
        label(head, "BL2 MOD", 21, GOLD, True).pack(side="left")
        label(head, "    /    Prestazioni dell’host", 20, TEXT, True).pack(side="left")
        button(head, "Chiudi", self.close).pack(side="right")
        self.badge = label(head, size=16, bold=True)
        self.badge.pack(side="right", padx=px(20))
        self.context = label(main, color=TEXT)
        self.context.pack(fill="x", pady=(px(5), px(10)))
        strip = tk.Frame(main, bg=BG)
        strip.pack(fill="x")
        self.values, self.details = {}, {}
        cards = (("fps", ("FPS medi", "Tick/s medi")), ("peak_ms", ("Fotogramma più lento", "Tick più lento")),
                 ("players", "Giocatori con l’host"), ("ai", "Personaggi IA in mappa"))
        for (key, _), cell in zip(cards, cells(strip, [v for _, v in cards])):
            self.values[key] = label(cell, size=26, color=TEXT, bold=True)
            self.values[key].pack(fill="x")
            self.details[key] = label(cell, size=14)
            self.details[key].pack(fill="x")
        nav = tk.Frame(main, bg=BG)
        nav.pack(fill="x", pady=(px(13), px(8)))
        body = tk.Frame(main, bg=BG)
        body.pack(fill="both", expand=True)
        self.status = label(main, size=14)
        self.status.pack(fill="x", pady=(px(9), 0))
        self.system = label(main, size=14, color=TEXT)
        self.system.pack(fill="x", pady=(px(3), 0))

        self.pages, self.tabs = [], []
        for i, title in enumerate(("Andamento", "Rete e mod", "Scatti", "Registro", "Partita",
                                   "Nemici e bottino", "Sessione", "Gruppi ×2", "Danni")):
            page = tk.Frame(body, bg=BG)
            page.place(relwidth=1, relheight=1)
            self.pages.append(page)
            tab = button(nav, title, lambda n=i: self._show_page(n), pad=9)
            tab.pack(side="left", padx=(0, px(6)))
            self.tabs.append(tab)
        overview, details, incidents, history, match, combat, session, density, hits = self.pages
        self._show_page(0)
        self.reason = label(overview, color=GOLD, bold=True)
        self.reason.configure(wraplength=px(930), height=2)
        self.reason.pack(side="bottom", fill="x", pady=(px(6), 0))
        hint = label(overview, tuple(f"P95 e P99 indicano i tempi entro cui termina il 95% e il 99% dei {unit}. "
                                     "Le pause da 1,5 s sono separate." for unit in ("fotogrammi", "tick")), 14)
        hint.pack(side="bottom", fill="x", pady=(px(8), 0))
        grid = tk.Frame(overview, bg=BG)
        grid.pack(side="bottom", fill="x", pady=(px(9), 0))
        for (key, _, _), cell in zip(_TAIL, cells(grid, [name for _, name, _ in _TAIL])):
            self.values[key] = label(cell, size=19, color=TEXT, bold=True)
            self.values[key].pack(fill="x")
        graphs = tk.Frame(overview, bg=BG)
        graphs.pack(fill="both", expand=True)
        self.plots = []
        for i, cell in enumerate(cells(graphs, ("", ""), True)):
            top = tk.Frame(cell, bg=CARD)
            top.pack(fill="x")
            title = ("Durata in ms", "Intervallo tra tick in ms") if i else ("Fotogrammi al secondo", "Tick al secondo")
            label(top, title, 16, TEXT, True).pack(side="left")
            if i:
                label(top, "P99", 14, BLUE, True).pack(side="right", padx=px(8))
                label(top, "Massimo", 14, GOLD, True).pack(side="right")
            else:
                label(top, "Media ogni 10 s", 14, GREEN, True).pack(side="right")
            plot = _Plot(cell, px, bool(i))
            plot.pack(fill="both", expand=True, pady=(px(4), 0))
            self.plots.append(plot)

        controls, right = tuple(cells(details, ("", ""), True))
        label(controls, "Tempi di picco delle mod", 17, TEXT, True).pack(fill="x")
        label(controls, "Ogni barra copre 16,7 ms. I picchi possono avvenire in momenti diversi.", 13).pack(fill="x")
        bars = tk.Frame(controls, bg=CARD)
        bars.pack(fill="both", expand=True, pady=px(5))
        bars.columnconfigure(1, weight=1)
        self.sections = {}
        for row, name in enumerate(_SECTIONS):
            bars.rowconfigure(row, weight=1, uniform="items")
            title = "Monitor in gioco" if name == "monitor" else name.capitalize()
            label(bars, title, 14).grid(row=row, column=0, sticky="w")
            track = tk.Frame(bars, bg=SOFT, height=px(6))
            track.grid(row=row, column=1, sticky="ew", padx=px(15))
            bar = tk.Frame(track, bg=GREEN)
            value = label(bars, size=14, color=TEXT, bold=True)
            value.grid(row=row, column=2, sticky="e")
            self.sections[name] = value, bar
        self.control_peak = label(controls, size=15, color=TEXT, bold=True)
        self.control_peak.pack(fill="x")

        label(right, "Connessioni degli ospiti", 17, TEXT, True).pack(fill="x")
        table = tk.Frame(right, bg=CARD)
        table.pack(fill="both", expand=True, pady=px(4))
        table.columnconfigure(0, weight=1)
        for i, name in enumerate(("Posto anonimo", "Ping", "Variazione assoluta")):
            label(table, name, 14).grid(row=0, column=i, padx=(px(23) if i else 0, 0),
                                       sticky="e" if i else "w")
        self.guests = []
        for row in range(1, 5):
            table.rowconfigure(row, weight=1)
            label(table, "Ospite "+str(row), 14, TEXT).grid(row=row, column=0, sticky="w")
            pair = (label(table, size=14, color=TEXT, bold=True), label(table, size=14, color=TEXT))
            for col, widget in enumerate(pair, 1):
                widget.grid(row=row, column=col, sticky="e")
            self.guests.append(pair)
        tk.Frame(right, bg=SOFT, height=px(1)).pack(fill="x", pady=px(8))
        label(right, "Attività nell’intervallo", 17, TEXT, True).pack(fill="x")
        work = tk.Frame(right, bg=CARD)
        work.pack(fill="both", expand=True, pady=(px(3), 0))
        work.columnconfigure(0, weight=1)
        for i, (key, name, _) in enumerate(_WORK):
            work.rowconfigure(i, weight=1)
            label(work, name, 14).grid(row=i, column=0, sticky="w")
            self.values[key] = label(work, size=14, color=TEXT, bold=True)
            self.values[key].grid(row=i, column=1, sticky="e")

        def log_box(parent, text):
            label(parent, text, 14).pack(fill="x", pady=(0, px(7)))
            box = ScrolledText(parent, height=1, width=1, wrap="word", state="disabled",
                               bg=CARD, fg=TEXT, bd=0, padx=px(11), pady=px(8),
                               spacing3=px(6), font=("Segoe UI", -px(14)),
                               selectbackground="#30517a", selectforeground=TEXT)
            box.pack(fill="both", expand=True)
            return box
        self.history = log_box(history, "Ultime 100 misure registrate dal Monitor, anche dalle partite precedenti.")
        self.scatti = log_box(incidents, "Un picco oltre 33 ms per intervallo e pause da 1,5 s nelle ultime "
                              "100 misure. Le attività concomitanti sono indizi da verificare.")
        self.rows = self.incidents = ()
        self.parsed = {}
        self.check_values = {}
        self._match_layout(match, combat, px, label, cells)
        self._session_layout(session, px, label)
        self._density_layout(density, px, label, cells)
        self._hit_layout(hits, px, label)

    def _hit_layout(self, page, px, label):
        table = tk.Frame(page, bg=CARD, padx=px(13), pady=px(5))
        table.pack(fill="both", expand=True)
        label(table, "Danni degli ospiti all’IA  ·  Ultimi 10 s", 17, TEXT, True).grid(
            row=0, column=0, columnspan=5, sticky="w", pady=(0, px(8)))
        self.muzzle_notice = label(table, size=14)
        self.muzzle_notice.grid(row=0, column=5, columnspan=len(_HIT_COLUMNS)-4, sticky="e", pady=(0, px(8)))
        label(table, "Ospite", 14).grid(row=1, column=0, sticky="w")
        self.hit_rows = []
        for i in range(4):
            table.rowconfigure(i+2, weight=1)
            label(table, str(i+1), 15, TEXT, True).grid(row=i+2, column=0, sticky="w")
            self.hit_rows.append({})
        for col, (key, title, width) in enumerate(_HIT_COLUMNS, 1):
            table.columnconfigure(col, weight=1, minsize=px(width))
            label(table, title, 14).grid(row=1, column=col, sticky="e")
            for row, widgets in enumerate(self.hit_rows, 2):
                value = label(table, size=14, color=TEXT, bold=key in ("events", "streak"))
                value.grid(row=row, column=col, sticky="e")
                widgets[key] = value
        details = tk.Frame(page, bg=CARD, padx=px(13), pady=px(4))
        details.pack(fill="x", pady=(px(5), 0))
        label(details, "Ospite", 14).grid(row=0, column=0, sticky="w")
        self.hit_details = []
        for i in range(4):
            label(details, str(i+1), 14, TEXT, True).grid(row=i+1, column=0, sticky="w")
            self.hit_details.append({})
        for col, (key, title) in enumerate(_HIT_DETAILS, 1):
            details.columnconfigure(col, weight=1)
            label(details, title, 14).grid(row=0, column=col, sticky="e")
            for row, widgets in enumerate(self.hit_details, 1):
                value = label(details, size=14, color=TEXT)
                value.grid(row=row, column=col, sticky="e")
                widgets[key] = value
        self.hit_notice = label(page, size=15, bold=True)
        self.hit_notice.pack(fill="x", pady=px(5))
        info = tk.Frame(page, bg=CARD, padx=px(13), pady=px(4))
        info.pack(fill="x")
        label(info, "«Eventi» esclude i danni a zero. La serie riguarda lo stesso bersaglio. "
                    "L’arma osservata può essere cambiata dopo lo sparo.", 14).pack(fill="x")

    def _render_hits(self, hits):
        hits = hits if isinstance(hits, dict) else {}
        active = hits.get("active")
        data = hits.get("rows") if active is True else None
        if not isinstance(data, (tuple, list)) or len(data)!=4:
            data = (None,)*4
            if active is True:
                active = None
        rows = [row if isinstance(row, dict) else {} for row in data]
        for widgets, row in zip(self.hit_rows, rows):
            for key, widget in widgets.items():
                self._set(widget, _hit_value(key, row.get(key)))
            color = GOLD if row.get("streak", 0)>=3 else TEXT
            if widgets["streak"]["fg"]!=color:
                widgets["streak"].configure(fg=color)
        for widgets, row in zip(self.hit_details, rows):
            for key in ("friendly","zero","late"):
                self._set(widgets[key], _number(row.get(key)))
            family, damage = _hit_labels(row)
            self._set(widgets["family"], family)
            self._set(widgets["damage"], damage)
        text, color = _hit_notice(active, rows)
        if self.hit_notice["text"]!=text:
            self.hit_notice.configure(text=text, fg=color)

    def _check_group(self, parent, px, label, title, start, names):
        grid = tk.Frame(parent, bg=CARD)
        grid.pack(fill="x")
        grid.columnconfigure(0, weight=1)
        label(grid, title, 15, TEXT, True).grid(row=0, column=0, columnspan=2, sticky="w")
        for i, name in enumerate(names):
            label(grid, name, 14).grid(row=i+1, column=0, sticky="w")
            value = label(grid, size=14, color=TEXT, bold=True)
            value.grid(row=i+1, column=1, sticky="e", padx=(px(12), 0))
            self.check_values[start+i] = value

    def _density_layout(self, page, px, label, cells):
        label(page, "Il ×2 aumenta i limiti dei gruppi compatibili. BL2 decide quando far comparire i nemici. "
              "Il trattino indica un dato assente.", 14).pack(side="bottom", fill="x", pady=(px(6), 0))
        grid = tk.Frame(page, bg=BG)
        grid.pack(fill="both", expand=True)
        left, right = tuple(cells(grid, ("", ""), True))
        label(left, "Gruppi gestiti dal ×2", 17, TEXT, True).pack(fill="x")
        summary = tk.Frame(left, bg=CARD)
        summary.pack(fill="x", pady=(px(3), px(6)))
        self.den_total = label(summary, size=27, color=TEXT, bold=True)
        self.den_total.pack(side="left")
        self.den_scan = label(summary, size=15, bold=True)
        self.den_scan.pack(side="right")
        tk.Frame(left, bg=SOFT, height=px(1)).pack(fill="x", pady=px(6))
        label(left, "Attività negli ultimi 10 s", 16, TEXT, True).pack(fill="x")
        activity = tk.Frame(left, bg=CARD)
        activity.pack(fill="both", expand=True, pady=(px(3), 0))
        activity.columnconfigure(0, weight=1)
        self.den_activity = {}
        for i, (key, name) in enumerate(_DEN_ACTIVITY):
            activity.rowconfigure(i, weight=1)
            label(activity, name, 14).grid(row=i, column=0, sticky="w")
            value = label(activity, size=14, color=TEXT, bold=True)
            value.grid(row=i, column=1, sticky="e")
            self.den_activity[key] = value

        label(right, "Motivi di esclusione", 17, TEXT, True).pack(fill="x")
        label(right, "Le barre confrontano i conteggi con il valore più alto.", 14).pack(fill="x")
        bars = tk.Frame(right, bg=CARD)
        bars.pack(fill="both", expand=True, pady=(px(5), 0))
        bars.columnconfigure(1, weight=1)
        self.den_bars = []
        for i, reason in enumerate(_DEN_REASONS):
            bars.rowconfigure(i, weight=1)
            label(bars, reason, 14).grid(row=i, column=0, sticky="w")
            track = tk.Frame(bars, bg=SOFT, height=px(6))
            track.grid(row=i, column=1, sticky="ew", padx=px(15))
            value = label(bars, size=14, color=TEXT, bold=True)
            value.grid(row=i, column=2, sticky="e")
            self.den_bars.append((value, tk.Frame(track, bg=BLUE)))
        tk.Frame(right, bg=SOFT, height=px(1)).pack(fill="x", pady=px(6))
        self._check_group(right, px, label, "Gruppi · Totali nella mappa", 0,
                          ("Isolati", "Riattivati dal controllo rapido", "Già esauriti alla scoperta"))

    def _session_layout(self, page, px, make_label):
        def label(*args, **kwargs):
            widget = make_label(*args, **kwargs)
            widget.configure(bd=0)
            return widget

        def card():
            frame = tk.Frame(page, bg=CARD, padx=px(13), pady=px(6))
            frame.pack(fill="both", expand=True)
            return frame

        top = card()
        head = tk.Frame(top, bg=CARD)
        head.pack(fill="x")
        self.session_label = label(head, size=17, color=TEXT, bold=True)
        self.session_label.pack(side="left")
        self.session_detail = label(head, size=14)
        self.session_detail.pack(side="right")
        grid = tk.Frame(top, bg=CARD)
        grid.pack(fill="both", expand=True, pady=px(5))
        fields = (("Posto ospite", 110), ("Durata", 108), ("Ping", 95), ("Mediana", 100),
                  ("P95", 88), ("Variazione", 114), ("Misure", 84), ("Tendenza", 168))
        self.session_peers = [[] for _ in range(4)]
        for col, (name, width) in enumerate(fields):
            grid.columnconfigure(col, weight=1, minsize=px(width))
            placement = dict(column=col, sticky="w" if col in (0, 7) else "e",
                             padx=(px(30) if col==7 else 0, 0))
            label(grid, name, 14).grid(row=0, **placement)
            for row, widgets in enumerate(self.session_peers, 1):
                if not col:
                    grid.rowconfigure(row, weight=1)
                value = label(grid, size=14, color=TEXT, bold=col in (0, 2, 7))
                value.grid(row=row, **placement)
                widgets.append(value)
        label(top, "Il 95% dei ping rientra nel P95. La variazione tra due ping consecutivi "
              "non misura la perdita di pacchetti.", 14).pack(fill="x")
        tk.Frame(page, bg=BG, height=px(8)).pack(fill="x")
        recent = card()
        recent.columnconfigure(1, weight=1)
        label(recent, "Attività recente", 16, TEXT, True).grid(row=0, column=0, columnspan=2,
                                                              sticky="w", pady=(0, px(3)))
        self.session_events = []
        for row in range(1, 6):
            recent.rowconfigure(row, weight=1)
            clock, text = label(recent, size=14, color=BLUE), label(recent, size=14, color=TEXT)
            clock.grid(row=row, column=0, sticky="w", padx=(0, px(15)))
            text.grid(row=row, column=1, sticky="w")
            self.session_events.append((clock, text))
        tk.Frame(recent, bg=SOFT, width=px(1)).grid(row=0, column=2, rowspan=6, sticky="ns", padx=px(14))
        checks = tk.Frame(recent, bg=CARD)
        checks.grid(row=0, column=3, rowspan=6, sticky="ew")
        self._check_group(checks, px, label, "Controlli viaggio · Sessione", 3,
                          ("Menu esclusi", "    di cui stazione dell’iniziatore", "Menu non esclusi"))
        tk.Frame(checks, bg=SOFT, height=px(1)).pack(fill="x", pady=px(4))
        self._check_group(checks, px, label, "Abilità dopo le uccisioni · Sessione", 6,
                          ("Picco di copie simultanee", "Copie in eccesso rimosse", "Anomalie non risolte"))
        self.session_snapshot = None

    def _match_layout(self, parent, combat, px, make_label, cells):
        def label(*args, **kwargs):
            widget = make_label(*args, **kwargs)
            widget.configure(bd=0)
            return widget

        def cards(page):
            notice = label(page, size=14)
            notice.pack(side="bottom", fill="x", pady=(px(6), 0))
            grid = tk.Frame(page, bg=BG)
            grid.pack(fill="both", expand=True)
            return notice, *cells(grid, ("", "", ""), True)

        def counts(card, groups, widgets):
            card.columnconfigure(0, weight=1)
            row = 0
            for title, fields in groups:
                label(card, title, 16, TEXT, True).grid(row=row, column=0, columnspan=2, sticky="w",
                                                        pady=(px(7) if row else 0, px(3)))
                row += 1
                for key, text in fields:
                    card.rowconfigure(row, weight=1)
                    label(card, text, 14, _RARITY_COLORS.get(key, DIM)).grid(row=row, column=0, sticky="w")
                    value = label(card, size=14, color=TEXT, bold=True)
                    value.grid(row=row, column=1, sticky="e")
                    widgets[key] = value
                    row += 1
            return row

        self.combat_notice, enemies, rarities, weapons = cards(combat)
        self.combat_counts = {}
        for card, groups in ((enemies, _COMBAT), (rarities, _RARITIES), (weapons, _WEAPONS)):
            counts(card, groups, self.combat_counts)

        self.match_notice, team, bonus, services = cards(parent)
        self.match_counts, self.match_services = {}, {}
        self.match_snapshot = None
        counts(team, _MATCH, self.match_counts)
        row = counts(bonus, _BONUS, self.match_counts)
        hint = label(bonus, "Le tabelle indicano la fonte del bonus.\nLa rarità effettiva può variare.", 13)
        hint.grid(row=row, column=0, columnspan=2, sticky="w", pady=(px(7), 0))
        services.columnconfigure(0, weight=1)
        label(services, "Servizio", 16, TEXT, True).grid(row=0, column=0, sticky="w")
        label(services, "Picco (ms)", 14).grid(row=0, column=1, sticky="e")
        label(services, "Stato", 14).grid(row=0, column=2, sticky="e", padx=(px(13), 0))
        for row, (key, name) in enumerate(_SERVICES.items(), 1):
            services.rowconfigure(row, weight=1)
            label(services, name, 14).grid(row=row, column=0, sticky="w")
            value = label(services, size=14, color=TEXT, bold=True)
            value.grid(row=row, column=1, sticky="e")
            status = label(services, size=14, bold=True)
            status.grid(row=row, column=2, sticky="e", padx=(px(13), 0))
            self.match_services[key] = value, status
        self.service_totals = label(services, size=14, color=TEXT, bold=True)
        self.service_totals.grid(row=len(_SERVICES)+1, column=0, columnspan=3, sticky="w", pady=(px(7), 0))

    def _show_page(self, selected):
        self.pages[selected].lift()
        for i, button in enumerate(self.tabs):
            button.configure(bg=GOLD if i == selected else SOFT, fg=BG if i == selected else TEXT)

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
        clock = report.get("clock", "render") if "fps" in report else None
        self._history(rows or ("Nessuna misura registrata.",), clock)
        ticks = (clock or self.history_clock) == "tick"
        for widget, rendered, ticking in self.clock_labels:
            self._set(widget, ticking if ticks else rendered)
        self._set(self.status, status or "In attesa di dati dal monitor.")
        self._set(self.system, "CPU totale  " + _number(load.get("cpu"), 1, "%")
                  + "   ·   CPU BL2  " + _number(load.get("game_cpu"), 1, "%")
                  + "  (100% per core)   ·   GPU 3D BL2  " + _number(load.get("gpu"), 1, "%")
                  + "   ·   RAM disponibile  " + _number(load.get("free_mb"), 0, " MiB"))
        zone, stamp = report.get("zone") or "—", report.get("time") or "—"
        if len(zone) > 48:
            zone = zone[:47]+"…"
        self._set(self.context, f"Mappa  {zone}    ·    Ultima misura di gioco  {stamp}")
        level = report.get("pressure")
        badge, color = (_LEVELS[level] if type(level) is int and level in (0, 1, 2)
                        else ("Carico non rilevato", DIM))
        self._set(self.badge, badge)
        if self.badge["fg"] != color:
            self.badge.configure(fg=color)
        reason = report.get("reason") or "Il trattino indica un dato non disponibile."
        if self.reason["text"] != reason:
            self.reason.configure(text=reason, fg=GOLD if reason.startswith("Segnali") else DIM)
        for key in self.details:
            self._set(self.values[key], _number(report.get(key), int(key in ("fps", "peak_ms")),
                                                " ms" if key == "peak_ms" else ""))
        self._set(self.details["fps"], "Aggiornamenti PlayerTick" if ticks else "Obiettivo 60 FPS")
        self._set(self.details["peak_ms"], "Ore " + (report.get("peak_time") or "—"))
        self._set(self.details["players"], "Ping max  " + _number(report.get("ping_ms"), 0, " ms"))
        self._set(self.details["ai"], "Gruppi in attesa  " + _number(report.get("pending_groups")))
        for key, _, unit in _TAIL + _WORK:
            value = report.get(key)
            if key == "pause_ms" and value and value >= 1500:
                value, unit = value / 1000, " s"
            self._set(self.values[key], _number(value, int(bool(unit)), unit))
        for fields, values in zip(self.guests, _guest_rows(report.get("pings"))):
            for label, value in zip(fields, values):
                self._set(label, value)
        unit = "tick" if ticks else "fotogramma"
        self._set(self.control_peak, f"Picco controlli per {unit}    " + _number(report.get("mod_ms"), 2, " ms"))
        for name, (value, bar) in self.sections.items():
            duration = report.get("sections", {}).get(name, report.get("drop_ms") if name == "bottino" else None)
            text = _number(duration, 2, " ms")
            if value["text"] != text:
                self._set(value, text)
                ms = duration if text != "—" else 0
                bar.configure(bg=RED if ms >= 16.67 else GOLD if ms >= 8 else GREEN)
                bar.place(relheight=1, relwidth=min(1., ms/16.67))
        self._render_session(report.get("session"))
        # Presence can change between game samples. Keep those refreshes
        # independent from the much larger game statistics tables.
        self._render_match({k: v for k, v in report.items() if k!="session"} if "session" in report else report)

    def _render_session(self, session):
        session = session if isinstance(session, dict) else {}
        title = session.get("label") or "In attesa dei dati della sessione"
        detail = session.get("detail") or ""
        peers = tuple(_session_rows(session.get("peers")))
        events = _session_events(session.get("events"))
        view = title, detail, peers, events
        if view == self.session_snapshot:
            return
        self._set(self.session_label, title)
        self._set(self.session_detail, detail)
        for widgets, values in zip(self.session_peers, peers):
            for widget, text in zip(widgets, values):
                self._set(widget, text)
            color = _QUALITY.get(values[-1], DIM)
            if widgets[-1]["fg"] != color:
                widgets[-1].configure(fg=color)
        for (clock, text), (stamp, message) in zip(self.session_events, events):
            self._set(clock, stamp)
            self._set(text, message)
        self.session_snapshot = view

    def _render_density(self, report):
        data = _density(report.get("dens"))
        if data is None:
            groups, counts = None, (None,)*len(_DEN_REASONS)
            text, color = "Scansione non disponibile", DIM
        else:
            groups, *counts, pending = data
            text, color = ("Scansione parziale", GOLD) if pending else ("Scansione completa", GREEN)
        self._set(self.den_total, _number(groups))
        if self.den_scan["text"] != text:
            self.den_scan.configure(text=text, fg=color)
        largest = max(counts) if data is not None else 0
        for (value, bar), count in zip(self.den_bars, counts):
            self._set(value, _number(count))
            if count:
                bar.place(relheight=1, relwidth=count/largest)
            else:
                bar.place_forget()  # Tk draws a one-pixel bar even at zero width.
        for key, widget in self.den_activity.items():
            value = report.get(key)
            self._set(widget, _number(value, 2, " ms") if key=="scan_ms" else _number(value))

    def _render_match(self, report):
        # Validated reports are immutable between game samples. Avoid touching
        # the new widgets on each one-second CPU and memory poll.
        if report == self.match_snapshot:
            return
        checks = _checks(report.get("checks"))
        for index, widget in self.check_values.items():
            self._set(widget, _number(checks[index] if checks is not None else None))
        self._render_density(report)
        self._render_hits(report.get("hits"))
        muzzle = _muzzle(report.get("muzzle"))
        self._set(self.muzzle_notice, f"Origine spari dall’avvio  ·  Campioni {muzzle[0]}  ·  Blocchi {muzzle[1]}"
                  if muzzle else "")
        stats = report.get("stats", {})
        for key, widget in self.match_counts.items():
            self._set(widget, _number((report if key == "playing" else stats).get(key)))
        for key, widget in self.combat_counts.items():
            value = (report if key in ("hostiles", "fighting") else stats).get(key)
            if key == "gear_peak_us" and value is not None:
                self._set(widget, _number(value/1000, 2, " ms"))
            else:
                self._set(widget, _number(value))
        combat_live = ("hostiles" in report or "fighting" in report or
                       any(key in stats for key in self.combat_counts))
        self._set(self.combat_notice,
                  "Totali dall’avvio delle mod. Il picco copre gli ultimi 10 s. Il trattino indica un dato assente."
                  if combat_live else "In attesa dei dati su nemici e bottino.")
        for key, duration, state, color in _service_rows(report):
            value, indicator = self.match_services[key]
            self._set(value, duration)
            if indicator["text"] != state:
                indicator.configure(text=state, fg=color)
        self._set(self.service_totals, "Errori " + _number(report.get("errors"))
                  + " · Riprese " + _number(report.get("recoveries")))
        text, color = _match_notice(report)
        if self.match_notice["text"] != text:
            self.match_notice.configure(text=text, fg=color)
        self.match_snapshot = report

    def _history(self, rows, clock=None):
        if rows == self.rows and (clock is None or clock == self.history_clock):
            return
        # Keep parsing, drawing and text appends out of the one-second load updates.
        self.parsed = {line: self.parsed[line] if line in self.parsed else _point(line) for line in rows}
        points = tuple(self.parsed[line] for line in rows if self.parsed[line] is not None)
        # One axis cannot express both FPS and tick/s. Keep older measurements
        # in the log and incidents, but plot only the latest continuous clock.
        self.history_clock = clock or (points[-1].clock if points else "render")
        start = len(points)
        while start > max(0, len(points)-60) and points[start-1].clock == self.history_clock:
            start -= 1
        for plot in self.plots:
            plot.points = points[start:]
            plot.draw()
        incidents = tuple(row for p in points for row in p.incidents)
        self._set(self.tabs[2], f"Scatti  ·  {len(incidents)}")
        incidents = incidents or ("Nessuno scatto registrato nelle misure disponibili.",)
        self._append(self.history, self.rows, rows)
        self._append(self.scatti, self.incidents, incidents)
        self.rows, self.incidents = rows, incidents

    @staticmethod
    def _append(box, old, rows):
        if rows == old:
            return
        # Keep selected text and the reader's position as the oldest samples expire.
        follow = not old or box.yview()[1] >= .999
        overlap = min(len(old), len(rows))
        while overlap and old[-overlap:] != rows[:overlap]:
            overlap -= 1
        expired = len(old) - overlap
        box.configure(state="normal")
        if expired:
            box.delete("1.0", f"{expired+1}.0")
        if overlap < len(rows):
            box.insert("end", ("\n" if overlap else "") + "\n".join(rows[overlap:]))
        box.configure(state="disabled")
        if follow:
            box.see("end")
