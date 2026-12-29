"""Correlate anonymous game samples with local Windows load in the monitor."""
from collections import deque
import math
import os
import re
import time

import save_backup
import server_link
from server_load import LoadMeter
from server_gpu import GpuMeter


_LOG = "prestazioni.log"
_OLD = "prestazioni-precedenti.log"
_HEADER = b"BL2 Mod Server - prestazioni v1\n"
_LIMIT = 1024 * 1024
_LINE_LIMIT = 4096  # Includes four extended damage rows and UTF-8 labels.
_SECTIONS = server_link.SECTION_FIELDS
_SERVICES = server_link.SERVICE_FIELDS
_TOTALS = server_link.STAT_FIELDS
_HIT_FIELDS = ("events","applied","protected","flat","unknown","raw","hp","shield","ping","streak")
_HIT_V2 = _HIT_FIELDS + ("friendly","zero","late","family","damage")
_FAMILIES = ("—","Pistola","Fucile d’assalto","Mitra","Fucile a pompa","Fucile di precisione","Lanciarazzi")
_DAMAGE_TYPES = ("—","Proiettile","Esplosione","Mischia","Fuoco","Elettrico","Corrosivo","Slag","Granata",
                 "Impatto","Amp")
_DEN_REASONS = ("Gruppo disabilitato", "Area esclusa", "Script o missione", "Gruppo speciale",
                "Varianti non riconosciute", "Dati non verificati")


def _number(value,limit):
    return type(value) in (float,int) and 0<=value<=limit and math.isfinite(value)


def _density(value):
    """One live group count, six exclusion counters and a pending-scan bit."""
    if (type(value) is list and len(value)==8 and
            all(type(n) is int and 0<=n<=65535 for n in value) and value[-1]<=1):
        return value[:]


def _checks(value):
    """Optional map totals for groups, then session counters for travel and kill skills."""
    if (type(value) in (list,tuple) and len(value)==9 and
            all(type(n) is int and 0<=n<=65535 for n in value)):
        return list(value)


def _muzzle(value):
    """Cumulative sampled fire changes and confirmed cache stalls, not rounds."""
    if (type(value) is list and len(value)==2 and all(type(n) is int for n in value)
            and 0<=value[1]<=value[0]<2**31):
        return value[:]


def _hits(value,players):
    """Keep fixed seat order and distinguish unavailable readings from measured zeros."""
    if (not players or type(value) is not list or len(value)!=5
            or type(value[0]) is not int or value[0] not in (0,1,2)):
        return
    active = bool(value[0])
    fields = _HIT_V2 if value[0]==2 else _HIT_FIELDS
    rows = []
    for entry in value[1:]:
        if entry is None:
            rows.append(None)
            continue
        if (not active or type(entry) is not list or len(entry)!=len(fields)
                or any(type(n) is not int or not 0<=n<2**31 for n in entry)):
            return
        row = dict(zip(fields,entry))
        # A zero-damage callback is separate from the positive event counts.
        if (row["events"]>100000 or row.get("zero",0)>100000
                or row["events"]!=sum(entry[1:5])+row.get("friendly",0)+row.get("late",0)
                or row["ping"]>1020 or row["streak"]>row["flat"]):
            return
        if value[0]==2 and (row["family"]>=len(_FAMILIES) or row["damage"]>=len(_DAMAGE_TYPES)
                            or not row["streak"] and (row["family"] or row["damage"])):
            return
        rows.append(row)
    if sum(row is not None for row in rows)<players:
        return dict(active=active,rows=rows)


def _hit_labels(row):
    """Use only local captions for the longest run. Never display incoming strings."""
    def caption(key, labels):
        value = row.get(key)
        return labels[value] if row.get("streak") and type(value) is int and 0<value<len(labels) else "—"
    return caption("family",_FAMILIES),caption("damage",_DAMAGE_TYPES)


def _validated(data,now):
    """Accept only fixed counters and a package identifier from state.json."""
    if type(data) is not dict or type(data.get("zone")) is not str or not re.fullmatch(
            r"[A-Za-z0-9_-]{1,80}",data["zone"]):
        return
    # A legacy sample always came from PostRender. An unknown source cannot
    # safely be interpreted as either rendered frames or PlayerTick calls.
    if data.get("clock","render") not in ("render","tick"):
        return
    bounds = dict(end=now,peak_at=now,seconds=12,fps=10000,peak_ms=1500,slow=120,mod_ms=60000,drop_ms=60000)
    if any(not _number(data.get(k),limit) for k,limit in bounds.items()):
        return
    if (now-data["end"]>12 or data["seconds"]<10 or type(data["slow"]) is not int
            or not 0<=data["end"]-data["peak_at"]<=data["seconds"]+.001):
        return
    clean = {key:data[key] for key in (*bounds,"zone")}
    if "clock" in data:
        clean["clock"] = data["clock"]
    total,peak,slow = (data.get(key) for key in ("ai_spawns","ai_spawn_peak","ai_spawn_slow"))
    if all(type(n) is int for n in (total,peak,slow)) and 0<=slow<=peak<=total<=10000:
        clean.update(ai_spawns=total,ai_spawn_peak=peak,ai_spawn_slow=slow)
    if all(_number(data.get(k),60000) for k in ("frame_mod_ms","frame_drop_ms")):
        clean.update(frame_mod_ms=data["frame_mod_ms"],frame_drop_ms=data["frame_drop_ms"])
        if (data.get("section") in _SECTIONS
                and _number(data.get("section_ms"),data["frame_mod_ms"])):
            clean.update(section=data["section"],section_ms=data["section_ms"])
    for key,limit in (("players",6),("ai",256),("ping_ms",1020),("worker_ms",120000)):
        value = data.get(key)
        if _number(value,limit) and (key=="worker_ms" or type(value) is int):
            clean[key] = value
    if (_number(data.get("p95_ms"),1500) and _number(data.get("p99_ms"),1500)
            and data["p95_ms"]<=data["p99_ms"]<=data["peak_ms"]+.55):
        clean.update(p95_ms=data["p95_ms"],p99_ms=data["p99_ms"])
    for key,limit in (("pressure",2),("pending_loot",10000),("pending_groups",100000),
                      ("over33",364),("over50",240),("deaths",100000)):
        if type(data.get(key)) is int and 0<=data[key]<=limit:
            clean[key] = data[key]
    for key,limit in (("pause_ms",86400000),("scan_ms",120000)):
        if _number(data.get(key),limit):
            clean[key] = data[key]
    items = data.get("sections")
    if type(items) is dict:
        clean["sections"] = {k:round(items[k],2) for k in _SECTIONS if _number(items.get(k),60000)}
    pings = data.get("pings")
    if (type(pings) is list and len(pings)==4 and "players" in clean
            and all(type(pair) is list and len(pair)==2 and type(pair[0]) is int
                    and 0<=pair[0]<=1020 and (pair[1] is None
                        or type(pair[1]) is int and 0<=pair[1]<=1020) for pair in pings)
            and sum(pair[0]>0 for pair in pings)<clean["players"]):
        clean["pings"] = [pair[:] for pair in pings]
    hits = _hits(data.get("hits"),clean.get("players"))
    if hits is not None:
        clean["hits"] = hits
    muzzle = _muzzle(data.get("muzzle"))
    if muzzle is not None:
        clean["muzzle"] = muzzle
    if (type(data.get("playing")) is int and 0<=data["playing"]<=4
            and data["playing"]<clean.get("players",0)):
        clean["playing"] = data["playing"]
    if (type(data.get("fighting")) is int and 0<=data["fighting"]<=clean.get("playing",4)
            and data["fighting"]<clean.get("players",0)):
        clean["fighting"] = data["fighting"]
    if type(data.get("hostiles")) is int and 0<=data["hostiles"]<=256:
        clean["hostiles"] = data["hostiles"]
    dens = _density(data.get("dens"))
    if dens is not None:
        clean["dens"] = dens
    checks = _checks(data.get("checks"))
    if checks is not None:
        clean["checks"] = checks
    for key in ("errors","recoveries"):
        if type(data.get(key)) is int and 0<=data[key]<2**31:
            clean[key] = data[key]
    for field,keys,minimum,limit in (("stats",_TOTALS,0,2**31-1),("faults",_SERVICES,1,4)):
        values = data.get(field)
        if type(values) is dict:
            clean[field] = {key:values[key] for key in keys if type(values.get(key)) is int
                            and minimum<=values[key]<=limit}
    costs = data.get("costs")
    if type(costs) is dict:
        clean["costs"] = {key:round(costs[key],2) for key in _SERVICES if _number(costs.get(key),60000)}
    if type(data.get("missing")) is list:
        clean["missing"] = [key for key in ("enemies","loot","chance","collect") if key in data["missing"]]
    return clean


def _reason(row):
    flags = []
    units = "tick" if row.get("clock")=="tick" else "fotogrammi"
    if row["slow"] or row["fps"]<30:
        flags.append(f"{units} lenti")
    if row.get("pause_ms",0)>=1500:
        flags.append(f"pausa tra {units}")
    if row.get("pressure")==2:
        flags.append("sovraccarico")
    elif row.get("pressure")==1:
        flags.append("sotto carico")
    if row.get("periodic"):
        flags.append("picco ricorrente ogni 60 s")
    if (row.get("cpu") or 0)>=90:
        flags.append("CPU totale elevata")
    if row.get("free_mb") is not None and row["free_mb"]<1024:
        flags.append("poca RAM disponibile")
    if row["mod_ms"]>=8:
        flags.append("picco controlli mod")
    if row["drop_ms"]>=8:
        flags.append("picco bottino")
    if (row.get("worker_ms") or 0)>=250:
        flags.append("ciclo in background lungo")
    if (row.get("ping_ms") or 0)>=150:
        flags.append("ping ospiti elevato")
    return "Segnali in questo intervallo · "+", ".join(flags) if flags else "Nessuna soglia superata."


def _line(row):
    def val(key):
        return str(row[key]) if row.get(key) is not None else "—"
    players = "1 giocatore" if row.get("players")==1 else f"{val('players')} giocatori"
    unit,rate = ("tick","tick/s") if row.get("clock")=="tick" else ("fotogramma","FPS")
    detail = ""
    gpu = f"GPU 3D BL2 max {row['gpu']}% · " if row.get("gpu") is not None else ""
    if "frame_mod_ms" in row:
        detail = (f" · Nel {unit} più lento · controlli {row['frame_mod_ms']} ms"
                  f" · bottino {row['frame_drop_ms']} ms")
        if row.get("section_ms",0)>=1.:
            detail += f" · controllo più lungo · {row['section']} {row['section_ms']} ms"
    if "ai_spawns" in row:
        detail += (f" · Eventi di comparsa IA nell’intervallo {row['ai_spawns']}"
                   f" · massimo per {unit} {row['ai_spawn_peak']}"
                   f" · nel {unit} più lento {row['ai_spawn_slow']}")
    if "p99_ms" in row:
        detail += (f" · p95 {val('p95_ms')} ms · p99 {val('p99_ms')} ms"
                   f" · pausa {val('pause_ms')} ms · oltre 33 ms {val('over33')}"
                   f" · oltre 50 ms {val('over50')} · morti {val('deaths')}"
                   f" · bonus in coda {val('pending_loot')} · gruppi in attesa {val('pending_groups')}"
                   f" · ricerca {val('scan_ms')} ms · carico {val('pressure')}")
    if row.get("players",0)>1 and "pings" in row:
        # Blank slots and unmeasured peers stay anonymous and distinct from
        # a measured zero variation. A disappearance carries no exit reason.
        peers = [f"{ping}/{delta if delta is not None else '—'}" if ping else "—"
                 for ping,delta in row["pings"]]
        detail += " · ping/variazione per posto in ms " + " | ".join(peers)
    if "fighting" in row or "hostiles" in row:
        detail += f" · ospiti in lotta {val('fighting')} · nemici attivi {val('hostiles')}"
    if "dens" in row:
        groups, *counts, pending = row["dens"]
        scan = "parziale" if pending else "completa"
        detail += f" · gruppi ×2 gestiti {groups} · scansione {scan} · esclusioni "
        detail += ", ".join(f"{name.lower()} {n}" for name,n in zip(_DEN_REASONS,counts))
    if "checks" in row:
        isolated,restored,spent,excluded,station,kept,peak,fixed,unresolved = row["checks"]
        detail += (f" · Gruppi nella mappa · isolati {isolated}, riattivati dal controllo rapido {restored}, "
                   f"già esauriti alla scoperta {spent}"
                   f" · Controlli viaggio nella sessione · menu esclusi {excluded} "
                   f"(di cui stazione dell’iniziatore {station}), menu non esclusi {kept}"
                   f" · Abilità dopo le uccisioni nella sessione · picco copie simultanee {peak}, "
                   f"copie in eccesso rimosse {fixed}, anomalie non risolte {unresolved}")
    if "muzzle" in row:
        changes,stalls = row["muzzle"]
        detail += f" · Origine spari dall’avvio · campioni {changes} · blocchi {stalls}"
    if "hits" in row:
        if not row["hits"]["active"]:
            detail += " · Danni IA non disponibili"
        for seat, hit in enumerate(row["hits"]["rows"],1):
            if hit is None:
                continue
            ping = f"{hit['ping']} ms" if hit["ping"] else "—"
            detail += (f" · Danni IA posto {seat} · eventi {hit['events']}, con calo {hit['applied']}, "
                       f"protetti {hit['protected']}, senza calo {hit['flat']}, incerti {hit['unknown']}"
                       f" · danno iniziale {hit['raw']}, vita persa {hit['hp']}, scudo perso {hit['shield']}"
                       f" · ping {ping} · serie senza calo {hit['streak']}")
            if hit["streak"]>=3:
                detail += " da verificare"
            if "friendly" in hit:
                detail += (f" · non ostili {hit['friendly']}, a zero {hit['zero']}, "
                           f"cali successivi {hit['late']}")
                if hit["streak"]:
                    family,damage = _hit_labels(hit)
                    detail += f" · serie max · arma osservata {family}, tipo {damage}"
    return (f"{row['time']} · {row['zone']} · {players} · IA {val('ai')} · "
            f"{val('fps')} {rate} · max {val('peak_ms')} ms alle {row['peak_time']} · "
            f"oltre 100 ms {val('slow')} · controlli {val('mod_ms')} ms · bottino {val('drop_ms')} ms · "
            f"background {val('worker_ms')} ms · ping {val('ping_ms')} ms · "
            f"CPU max {val('cpu')}% · BL2 max {val('game_cpu')}% · {gpu}RAM min {val('free_mb')} MiB · "
            f"{row['reason']}{detail}")


def _size(path):
    try:
        stat = path.lstat()
    except FileNotFoundError:
        return 0
    save_backup._safe(stat,False)
    with path.open("rb") as stream:
        if stream.read(len(_HEADER))!=_HEADER:
            raise ValueError("Registro prestazioni non riconosciuto.")
    return stat.st_size


def _append(text):
    root = server_link._root()
    path = root/_LOG
    data = (text+"\n").encode("utf-8")
    size = _size(path)
    if size+len(data)>_LIMIT:
        old = root/_OLD
        _size(old)
        os.replace(path,old)
        size = 0
    with path.open("ab" if size else "xb") as out:
        out.write(data if size else _HEADER+data)


class Monitor:
    """One poll per second. Never persist tokens, save IDs, chat data or player names."""
    def __init__(self):
        self.pid = self.end = None
        self.meter = LoadMeter()
        self.gpu = None
        self.samples = deque(maxlen=30)
        self.history = deque(maxlen=100)
        self._peaks = deque(maxlen=24)
        self.report = {}
        self.error = False
        try:
            root = server_link._root()
            # Rich samples can exceed 655 bytes. Read enough for all 100
            # records plus the partial line discarded at the start.
            tail = (self.history.maxlen+1)*_LINE_LIMIT
            for path in (root/_OLD,root/_LOG):
                size = _size(path)
                if size:
                    with path.open("rb") as f:
                        f.seek(max(len(_HEADER),size-tail))
                        if f.tell()>len(_HEADER):
                            f.readline(_LINE_LIMIT)
                        self.history.extend(f.read(tail).decode("utf-8").splitlines())
        except FileNotFoundError:
            pass
        except (OSError,ValueError):
            self.error = True

    def poll(self,pid,metrics):
        if pid!=self.pid:
            self.samples.clear()
            self._peaks.clear()
            self.pid,self.end,self.report = pid,None,{}
        load = self.meter.sample(pid) if pid else {}
        session = self.meter.process_key if pid else None
        if self.gpu and self.gpu.session!=session:
            self.gpu.stop.set()
            self.gpu = None
        if not pid:
            return {},{},self.history,"Avvia l’host per misurare una partita. Lo storico resta disponibile."
        if self.gpu is None and session:
            self.gpu = GpuMeter(session)
        gpu_samples = self.gpu.samples if self.gpu else ()
        now = time.monotonic()
        if gpu_samples and now-gpu_samples[-1][0]<=2.5:
            load["gpu"] = gpu_samples[-1][1]
        self.samples.append((now,load))
        row = _validated(metrics,now)
        if row and (self.end is None or row["end"]>self.end):
            self.end = row["end"]
            wall = time.time()
            row["time"] = time.strftime("%d/%m/%Y %H:%M:%S",time.localtime(wall-(now-self.end)))
            row["peak_time"] = time.strftime("%H:%M:%S",time.localtime(wall-(now-row["peak_at"])))
            window = [v for t,v in self.samples if self.end-row["seconds"]<=t<=self.end]
            for key,op in (("cpu",max),("game_cpu",max),("free_mb",min)):
                row[key] = op((v[key] for v in window if v.get(key) is not None),default=None)
            row["gpu"] = max((v for t,v in gpu_samples if v is not None
                              and self.end-row["seconds"]<=t<=self.end),default=None)
            # A recurrence is a clue, never an attribution to a particular
            # engine operation. Never match peaks across different clocks.
            source = (row["zone"],row.get("clock","render"))
            if self._peaks and (self._peaks[-1][0]!=source or row.get("pause_ms")):
                self._peaks.clear()
            if row["peak_ms"]>33:
                at = row["peak_at"]
                if all(any(abs(at-t-delay)<=1.5 for _,t in self._peaks) for delay in (60,120)):
                    row["periodic"] = True
                self._peaks.append((source,at))
            row["reason"] = _reason(row)
            self.report = row
            text = _line(row)
            self.history.append(text)
            try:
                _append(text)
                self.error = False
            except (OSError,ValueError):
                self.error = True
        if self.end is not None and now-self.end>20:
            self.report = {}
        status = ("Risorse in diretta · Gioco in intervalli di 10 s · I segnali possono avere più cause."
                  if self.report else "In attesa di 10 s in mappa con F8 chiuso. Risorse in diretta.")
        if self.error:
            status += " Registro su disco non disponibile."
        return load,self.report,self.history,status
