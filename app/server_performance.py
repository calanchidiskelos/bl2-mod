"""Correlate anonymous game samples with local Windows load in the monitor."""
from collections import deque
import math
import os
import re
import time

import save_backup
import server_link
from server_load import LoadMeter


_LOG = "prestazioni.log"
_OLD = "prestazioni-precedenti.log"
_HEADER = b"BL2 Mod Server - prestazioni v1\n"
_LIMIT = 1024 * 1024
_LINE_LIMIT = 2048


def _number(value,limit):
    return type(value) in (float,int) and 0<=value<=limit and math.isfinite(value)


def _validated(data,now):
    """Accept only fixed counters and a package identifier from state.json."""
    if type(data) is not dict or type(data.get("zone")) is not str or not re.fullmatch(
            r"[A-Za-z0-9_-]{1,80}",data["zone"]):
        return
    bounds = dict(end=now,peak_at=now,seconds=12,fps=10000,peak_ms=1500,slow=120,mod_ms=60000,drop_ms=60000)
    if any(not _number(data.get(k),limit) for k,limit in bounds.items()):
        return
    if (now-data["end"]>12 or data["seconds"]<10 or type(data["slow"]) is not int
            or not 0<=data["end"]-data["peak_at"]<=data["seconds"]+.001):
        return
    clean = {key:data[key] for key in (*bounds,"zone")}
    total,peak,slow = (data.get(key) for key in ("ai_spawns","ai_spawn_peak","ai_spawn_slow"))
    if all(type(n) is int for n in (total,peak,slow)) and 0<=slow<=peak<=total<=10000:
        clean.update(ai_spawns=total,ai_spawn_peak=peak,ai_spawn_slow=slow)
    if all(_number(data.get(k),60000) for k in ("frame_mod_ms","frame_drop_ms")):
        clean.update(frame_mod_ms=data["frame_mod_ms"],frame_drop_ms=data["frame_drop_ms"])
        if (data.get("section") in ("teleport","lobby e viaggio","missioni e raduno","dialoghi",
                                    "raccolta","menu e rianimazione","grado duro","monitor")
                and _number(data.get("section_ms"),data["frame_mod_ms"])):
            clean.update(section=data["section"],section_ms=data["section_ms"])
    for key,limit in (("players",5),("ai",256),("ping_ms",1020),("worker_ms",120000)):
        value = data.get(key)
        if _number(value,limit) and (key=="worker_ms" or type(value) is int):
            clean[key] = value
    return clean


def _reason(row):
    flags = []
    if row["slow"] or row["fps"]<30:
        flags.append("fotogrammi lenti")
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
    detail = ""
    if "frame_mod_ms" in row:
        detail = (f" · Nel fotogramma più lento · controlli {row['frame_mod_ms']} ms"
                  f" · bottino {row['frame_drop_ms']} ms")
        if row.get("section_ms",0)>=1.:
            detail += f" · controllo più lungo · {row['section']} {row['section_ms']} ms"
    if "ai_spawns" in row:
        detail += (f" · Eventi di comparsa IA nell’intervallo {row['ai_spawns']}"
                   f" · massimo per fotogramma {row['ai_spawn_peak']}"
                   f" · nel fotogramma più lento {row['ai_spawn_slow']}")
    return (f"{row['time']} · {row['zone']} · {players} · IA {val('ai')} · "
            f"{val('fps')} FPS · max {val('peak_ms')} ms alle {row['peak_time']} · "
            f"oltre 100 ms {val('slow')} · controlli {val('mod_ms')} ms · bottino {val('drop_ms')} ms · "
            f"background {val('worker_ms')} ms · ping {val('ping_ms')} ms · "
            f"CPU max {val('cpu')}% · BL2 max {val('game_cpu')}% · RAM min {val('free_mb')} MiB · "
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
        self.samples = deque(maxlen=30)
        self.history = deque(maxlen=100)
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
            self.pid,self.end,self.report = pid,None,{}
        if not pid:
            return {},{},self.history,"Avvia l’host per misurare una partita. Lo storico resta disponibile."
        now = time.monotonic()
        load = self.meter.sample(pid)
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
        status = ("CPU e RAM in diretta · Gioco in intervalli di 10 s · I segnali possono avere più cause."
                  if self.report else "In attesa di 10 s in mappa con F8 chiuso. CPU e RAM in diretta.")
        if self.error:
            status += " Registro su disco non disponibile."
        return load,self.report,self.history,status
