"""Fixed map references. Commands are previews only, never sent to any process."""
from dataclasses import dataclass
from datetime import datetime
import json
from pathlib import Path
import re
from zipfile import ZipFile, ZIP_DEFLATED

VERSION = "0.2.2"


@dataclass(frozen=True)
class Encounter:
    key: str
    boss: str
    point: str
    area: str
    zone: str
    image: str
    explanation: str
    targets: tuple = ()

    @property
    def selectable(self):
        return bool(self.targets)

    def commands(self, restore=False):
        value = "True" if restore else "False"
        return [f"set {path} {field} {value}" for path, field in self.targets]



@dataclass(frozen=True)
class Pack:
    key: str
    name: str
    version: str
    description: str
    profiles: tuple
    kind: str = "party_gate"

    @property
    def available(self):
        return tuple(p for p in self.profiles if p.selectable)

    @property
    def review(self):
        return tuple(p for p in self.profiles if not p.selectable)

    def nearby(self, area):
        if area.get("source") not in {"live", "package", "estimate"}:
            return ()
        current = area.get("map", "").casefold()
        return tuple(p for p in self.profiles if p.zone.casefold() == current)

    def area_name(self, area):
        name = area.get("map", "")
        for p in self.profiles:
            if p.zone.casefold() == name.casefold():
                return p.area
        common = {"glacial_p":"Windshear Waste", "sanctuary_p":"Sanctuary",
                  "sanctuaryair_p":"Sanctuary", "cove_p":"Southern Shelf – Bay",
                  "grass_cliffs_p":"Thousand Cuts", "ice_p":"Three Horns Divide",
                  "frost_p":"Three Horns Valley"}
        return common.get(name.casefold(), name or "Non rilevata")


def load_pack(file):
    """Read data only. Mod manifests contain no scripts, file paths or URLs."""
    if file.stat().st_size > 512000:
        raise ValueError("File troppo grande")
    data = json.loads(file.read_text(encoding="utf-8-sig"))
    if isinstance(data, dict) and data.get("kind") == "unstuck":
        if (file.parent.name != "sblocco" or data.get("id") != "sblocco"
                or data.get("name") != "Sblocco" or data.get("version") != "0.1.0"
                or not isinstance(data.get("description"), str) or not data["description"].isprintable()
                or set(data) != {"kind", "id", "name", "version", "description"}):
            raise ValueError("Configurazione di Sblocco non valida")
        return Pack("sblocco", "Sblocco", data["version"], data["description"], (), "unstuck")
    if isinstance(data, dict) and data.get("kind") == "deathtrap":
        if (file.parent.name != "deathtrap" or data.get("id") != "deathtrap"
                or data.get("name") != "Deathtrap" or data.get("version") != "0.1.0"
                or not isinstance(data.get("description"), str)
                or not data["description"].isprintable()
                or set(data) != {"kind", "id", "name", "version", "description"}):
            raise ValueError("Configurazione di Deathtrap non valida")
        return Pack("deathtrap", "Deathtrap", "0.1.0", data["description"], (), "deathtrap")
    slug = r"[a-z0-9][a-z0-9_-]{0,40}"
    if (data["kind"] != "party_gate" or data["id"] != file.parent.name
            or not re.fullmatch(slug, data["id"])):
        raise ValueError("Identificativo o tipo di mod non valido")
    fields = {"SeqAct_IsInVolume": "bAllActorsInVolumes",
              "SeqAct_AllPlayersInVolume": "bCheckForAllPlayers"}
    node = (r"[A-Za-z0-9_]+\.TheWorld:PersistentLevel\.Main_Sequence\."
            r"(?:[A-Za-z0-9_]+\.)*(SeqAct_AllPlayersInVolume|SeqAct_IsInVolume)_[0-9]+")
    profiles, seen = [], set()
    for entry in data["profiles"]:
        if not isinstance(entry, dict):
            raise ValueError("Profilo non valido")
        p = Encounter(**{**entry, "targets":tuple(tuple(pair) for pair in entry.get("targets", []))})
        if (p.key in seen or not re.fullmatch(slug, p.key)
                or not re.fullmatch(r"[a-zA-Z0-9_]{1,70}_P", p.zone)):
            raise ValueError("Chiave o zona non valida")
        if not all(isinstance(t,str) and t.strip() and t.isprintable()
                   for t in (p.boss,p.point,p.area,p.explanation,p.image)):
            raise ValueError("Testo del profilo non valido")
        for path,field in p.targets:
            match = re.fullmatch(node,path)
            if not match or fields[match[1]] != field:
                raise ValueError("Percorso di controllo non valido")
        profiles.append(p)
        seen.add(p.key)
    if not profiles or not re.fullmatch(r"\d+\.\d+\.\d+",data["version"]):
        raise ValueError("Versione o profili non validi")
    if not all(isinstance(data[k],str) and data[k].strip() and data[k].isprintable()
               for k in ("name","description")) or len(data["name"])>24:
        raise ValueError("Nome o descrizione non validi")
    return Pack(data["id"],data["name"],data["version"],data["description"],tuple(profiles))


def discover(folder):
    packs,invalid = [],0
    for manifest in sorted(folder.glob("*/mod.json")):
        try:
            packs.append(load_pack(manifest))
        except (OSError,ValueError,TypeError,KeyError,AttributeError,RecursionError):
            invalid += 1
    packs.sort(key=lambda p: {"basta-uno":0, "deathtrap":1, "sblocco":2}.get(p.key, 3))
    return tuple(packs),invalid


PACKS, INVALID = discover(Path(__file__).resolve().parent.parent/"mods")
DEFAULT = PACKS[0] if PACKS else None
PROFILES = DEFAULT.profiles if DEFAULT else ()
BY_ID = {p.key: p for p in PROFILES}
ACTIVE = DEFAULT.available if DEFAULT else ()
REVIEW = DEFAULT.review if DEFAULT else ()


def simulated(party, inside, enabled):
    if not 1 <= party <= 4 or not 0 <= inside <= party:
        raise ValueError("Numero di giocatori non valido")
    return inside >= (1 if enabled else party)


def summary(steam, area, selected, events, pack=DEFAULT):
    return {
        "programma": "BL2 Mod", "mod": pack.key, "versione": VERSION,
        "modalita": "simulazione" if pack.kind == "party_gate" else "controlli_locali",
        "generato": datetime.now().astimezone().isoformat(timespec="seconds"),
        "steam": {k: steam.get(k) for k in (
            "status", "progress", "target", "downloaded", "build", "target_build", "phase", "paused")},
        "mappa": {k: area.get(k) for k in ("map", "source", "time", "reason")},
        "prove_selezionate": [p.key for p in pack.available if p.key in selected],
        "registro_sessione": list(events),
    }


def export(path, selected, pack=DEFAULT):
    chosen = [p for p in pack.available if p.key in selected]
    if not chosen:
        raise ValueError("Seleziona almeno una prova.")
    with ZipFile(path, "w", compression=ZIP_DEFLATED) as out:
        lines = ["BL2 Mod   |   "+pack.name+"   |   COMANDI SPERIMENTALI", "",
                 "Questi file di testo non si installano e non inviano comandi.",
                 "Le cartelle indicano la mappa in cui sono definiti gli oggetti.",
                 "Verifica con l’host che la console accetti set e che il livello sia caricato.",
                 "Il gioco standard potrebbe rifiutare i comandi. L’effetto non è verificato.",
                 "Prima di provare, verifica che i valori siano True come nei dati di riferimento.",
                 "I file di ripristino riportano quei valori a True. Non sono un backup.",
                 "Il ripristino non annulla azioni o progressi già salvati dal gioco.", ""]
        for p in chosen:
            base = f"{p.zone}/{p.key}"
            lines.append(f"{base}   {p.boss} / {p.point}")
            for reset, action in ((False, "prova"), (True, "ripristino")):
                out.writestr(f"{base}_{action}.txt", ("\r\n".join(p.commands(reset))+"\r\n").encode("ascii"))
        out.writestr("LEGGIMI.txt", "\r\n".join(lines).encode("utf-8-sig"))
