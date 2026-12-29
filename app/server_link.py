"""Per-user rendezvous between the portable monitor and its single BL2 process."""
import ctypes
import json
import os
from pathlib import Path
import re
from threading import Condition, RLock, Thread
from time import monotonic

import save_backup


_INVALID = "Dati del monitor non validi. Verifica la cartella Server."
_RECORD = "bl2-host-1"
_ONLINE = ("Pubblica online","Solo amici online")
_SCENES = ("normal","paused","external","error")
_LEASE = 12.
# The fallback wire format uses one fixed position per anonymous statistic.
# Append new fields only. A shorter vector represents an older build.
STAT_FIELDS = (
    "kills","second_wind","revive","travel_ok","travel_fail","shared","collected",
    "gear_blue","gear_purple","gear_weapons","gear_launchers","gear_shields",
    "gear_grenades","gear_mods","gear_relics","bonus_resources","bosses",
    "pickup_attempts","pickups","shared_attempts","reserve_used",
    "kills_common","kills_badass","kills_super","kills_boss","kills_raid","kills_unknown",
    "rarity_white","rarity_green","rarity_blue","rarity_purple","rarity_etech",
    "rarity_orange","rarity_pearl","rarity_seraph","rarity_unknown",
    "weapon_pistol","weapon_smg","weapon_rifle","weapon_shotgun","weapon_sniper",
    "weapon_launcher","weapon_other","roll_missing","roll_blocked","roll_refused",
    "roll_expired","roll_full","roll_pending","roll_ok","gear_peak_us","roll_fallback","roll_reserved")
SERVICE_FIELDS = ("teleport","lobby","damage","travel","quest","gate","dialog","loot",
                  "revive","voice","rank","bonus","onslaught")
SECTION_FIELDS = ("teleport","lobby e viaggio","missioni e raduno","dialoghi",
                  "raccolta","menu e rianimazione","grado duro","monitor","telemetria","bottino")
# Last resort for a four-guest report alongside a long status and save ack.
# These optional fields are milliseconds. Keep the control envelope intact.
_TIMINGS = ("frame_mod_ms","frame_drop_ms","section_ms","p95_ms","p99_ms",
            "mod_ms","drop_ms","worker_ms","scan_ms","peak_ms")
_STATE_LIMIT = 4096
_METRICS_LIMIT = 2700
# Start spacing out retries after four polls. Never block the game on a file.
MAX_BUSY_POLLS = 4


def busy_io(exc):
    return (isinstance(exc,(PermissionError,save_backup.ReadConflict))
            or isinstance(exc,OSError) and getattr(exc,"winerror",None) in (32,33))


def _cause(exc):
    if isinstance(exc,save_backup.ReadConflict):
        return "sostituzione del file durante la lettura"
    if isinstance(exc,OSError) and getattr(exc,"winerror",None) in (32,33):
        return "file occupato da un altro processo"
    if isinstance(exc,PermissionError):
        return "accesso temporaneamente negato"
    if isinstance(exc,ValueError):
        return "dati non validi"
    return "errore di sistema" if isinstance(exc,OSError) else "errore interno"


def _event(token, create=False):
    """Only the live monitor owns the manual-reset event. No process access in BL2."""
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    name = "Local\\BL2ModServer-" + token
    if create:
        k.CreateEventW.restype = ctypes.c_void_p
        ctypes.set_last_error(0)
        handle = k.CreateEventW(None, True, True, name)
        if not handle:
            raise OSError("Impossibile creare la sessione del monitor.")
        if ctypes.get_last_error() == 183:
            k.CloseHandle(ctypes.c_void_p(handle))
            raise ValueError("Identificativo di sessione già in uso.")
        return ctypes.c_void_p(handle)
    k.OpenEventW.restype = ctypes.c_void_p
    handle = k.OpenEventW(0x100000, False, name)
    if not handle:
        return False
    try:
        return k.WaitForSingleObject(ctypes.c_void_p(handle), 0) == 0
    finally:
        k.CloseHandle(ctypes.c_void_p(handle))


def _close(handle):
    k = ctypes.WinDLL("kernel32")
    k.ResetEvent(handle)
    k.CloseHandle(handle)


def _root(create=False):
    base = save_backup._directory(Path(os.environ.get("LOCALAPPDATA", "")))
    for name in ("BL2 Mod", "Server"):
        base = base / name
        if create:
            base.mkdir(exist_ok=True)
        save_backup._directory(base)
    return base


def _get(folder, name):
    try:
        blob = save_backup._read(folder / name, _STATE_LIMIT if name=="state.json" else 2048)[1]
    except FileNotFoundError:
        return {}
    try:
        record = json.loads(blob)
    except (ValueError, RecursionError):
        raise ValueError(_INVALID) from None
    if type(record) is not dict or record.get("format") != _RECORD:
        raise ValueError(_INVALID)
    metrics = record.get("metrics")
    if name=="state.json" and type(metrics) is dict:
        values = metrics.pop("stats_v1", None)
        if type(values) is list and len(values)<=len(STAT_FIELDS) and "stats" not in metrics:
            metrics["stats"] = {k:v for k,v in zip(STAT_FIELDS,values) if type(v) is int and 0<=v<2**31}
        for field,keys in (("costs",SERVICE_FIELDS),("sections",SECTION_FIELDS)):
            values = metrics.pop(field+"_v1",None)
            if type(values) is list and len(values)<=len(keys) and field not in metrics:
                metrics[field] = {k:v for k,v in zip(keys,values)
                                  if type(v) in (int,float) and 0<=v<=60000}
        values = metrics.pop("faults_v1",None)
        if type(values) is list and len(values)<=len(SERVICE_FIELDS) and "faults" not in metrics:
            metrics["faults"] = {k:v for k,v in zip(SERVICE_FIELDS,values) if type(v) is int and 1<=v<=4}
        values = metrics.pop("timings_v1",None)
        if type(values) is list and len(values)==len(_TIMINGS):
            for key,value in zip(_TIMINGS,values):
                if type(value) in (int,float) and 0<=value<=120000:
                    metrics.setdefault(key,value)
    return record


def _state_bytes(record):
    """Use the exact on-disk encoding for the writer's byte budget."""
    return json.dumps(record, ensure_ascii=False, allow_nan=False, separators=(",",":")).encode("utf-8")


def _put(folder, name, **values):
    dest = folder / name
    _get(folder, name)  # Do not replace unrelated files, hard links or junctions.
    record = dict(format=_RECORD, **values)
    data = _state_bytes(record) if name=="state.json" else json.dumps(record, ensure_ascii=False).encode("utf-8")
    if len(data) > (_STATE_LIMIT if name=="state.json" else 2048):
        raise ValueError(_INVALID)
    temp = folder / (os.urandom(16).hex() + ".tmp")
    stream = temp.open("xb")
    try:
        with stream as f:
            f.write(data)
        os.replace(temp, dest)
    finally:
        temp.unlink(missing_ok=True)


def _hash(value):
    return type(value) is str and bool(re.fullmatch("[a-f0-9]{64}", value))


def _expected(folder):
    digest = _get(folder, "character.json").get("save", "")
    if digest != "" and not _hash(digest):
        raise ValueError(_INVALID)
    return digest


def _public(folder,expected):
    record = _get(folder,"character.json")
    return _hash(expected) and record.get("save")==expected and record.get("public_online") is True


def seats(packet):
    """A map generation, two status counters and four anonymous seat/ping pairs."""
    if (type(packet) not in (tuple,list) or len(packet)!=11
            or any(type(n) is not int or not 0<=n<2**31 for n in packet)
            or not packet[0] or packet[1]>1):
        return None
    keys = [n for n in packet[3::2] if n]
    if (len(set(keys))!=len(keys) or any(p>1020 or p%4 or (not k and p)
            for k,p in zip(packet[3::2],packet[4::2]))):
        return None
    return tuple(packet)


def graphics_state(packet):
    if (type(packet) in (list,tuple) and len(packet)==3 and all(type(v) is int for v in packet)
            and packet[0] in (0,10,20,25,50,100) and 0<=packet[1]<16 and 0<=packet[2]<=2):
        return tuple(packet)


class Control:
    def __init__(self):
        self.lock = RLock()
        self.token = self.shown = ""
        self.folder = None
        self.metrics = None
        self.presence = None
        self.network = ""
        self.scene = ""
        self.graphics = None
        self._renew_at = None

    def start(self, pid, *, version="", home=""):
        with self.lock:
            if self.token:
                raise ValueError("Monitor già avviato.")
            folder = _root(True)
            if type(pid) is not int or not 0 < pid < 2**32:
                raise ValueError("Processo BL2 non disponibile.")
            token = os.urandom(16).hex()
            self.handle = _event(token, True)
            try:
                _put(folder, "session.json", token=token, game=pid, version=version, home=home)
            except Exception:
                _close(self.handle)
                raise
            self.folder, self.token, self.shown = folder, token, ""
            self.pid, self._renew_at, self.scene = pid, None, ""
            self.graphics = None
            self.network = ""
            self.presence = None
            self.started_at = monotonic()
            self.received = False

    def end(self):
        with self.lock:
            token, self.token, self.shown = self.token, "", ""
            self._renew_at, self.scene = None, ""
            self.graphics = None
            self.network = ""
            self.presence = None
            if token:
                _close(self.handle)
            if token and _get(self.folder, "session.json").get("token") == token:
                _put(self.folder, "session.json", token="")

    def request_scene(self, suspend):
        """A hidden, supervised game needs a fresh lease. Never replace an exit request."""
        with self.lock:
            if type(suspend) is not bool or not self.token:
                return
            now = monotonic()
            if suspend and self._renew_at is not None and now<self._renew_at:
                return
            if not suspend and self._renew_at is None:
                return
            rec = _get(self.folder,"session.json")
            if (rec.get("token")!=self.token or rec.get("game")!=self.pid
                    or type(rec.get("game")) is not int):
                raise ValueError(_INVALID)
            rec.pop("format")
            if suspend:
                rec["scene_until"] = now+_LEASE
            else:
                rec.pop("scene_until",None)
            _put(self.folder,"session.json",**rec)
            self._renew_at = now+5. if suspend else None

    def bound(self):
        with self.lock:
            try:
                return bool(_expected(_root()))
            except FileNotFoundError:
                return False

    def public_online(self):
        with self.lock:
            try:
                folder = _root()
            except FileNotFoundError:
                return False
            return _public(folder,_expected(folder))

    def set_public_online(self,enabled):
        with self.lock:
            if self.token or type(enabled) is not bool or not self.bound():
                raise ValueError("Verifica l’abbinamento e ferma il monitor prima di cambiare la rete.")
            folder = _root()
            digest = _expected(folder)
            if not _hash(digest):
                raise ValueError(_INVALID)
            _put(folder,"character.json",save=digest,public_online=enabled)

    def forget(self):
        with self.lock:
            if self.token:
                raise ValueError("Ferma il monitor prima di scollegare il personaggio.")
            if self.bound():
                _put(_root(), "character.json", save="")

    def _active(self):
        if not self.token:
            return {}
        session = _get(self.folder,"session.json")
        if (session.get("token")!=self.token or type(session.get("game")) is not int
                or session["game"]!=self.pid):
            return {}
        info = _get(self.folder, "state.json")
        stamp = info.get("time")
        if (info.get("token") != self.token or type(stamp) not in (int, float)
                or not 0 <= monotonic() - stamp <= 7):
            return {}
        return info

    def status(self):
        with self.lock:
            self.shown = ""
            self.metrics = None
            self.presence = None
            self.scene = self.network = ""
            self.graphics = None
            try:
                info = self._active()
            except save_backup.ReadConflict:
                # One atomic replacement, one complete re-read. Never reuse the old roster.
                info = self._active()
            self.scene = info.get("scene") if info.get("scene") in _SCENES else ""
            self.graphics = graphics_state(info.get("graphics"))
            self.network = info.get("network") if info.get("network") in _ONLINE else ""
            msg = info.get("message", "")
            if type(msg) is str and msg and len(msg) <= 360 and msg.isprintable():
                self.received = True
                self.metrics = info.get("metrics")
                packet = seats(info.get("seats"))
                if packet:
                    self.presence = (info["time"],packet)
                self.shown = info.get("candidate", "")
                return msg
            if self.token and not self.received and monotonic() - self.started_at < 30:
                return "BL2 in avvio. Attendo il collegamento al menu del gioco."
            return "BL2 non risponde al monitor. Verifica il gioco." if self.token else "Monitor fermo."

    def selection(self):
        with self.lock:
            return self.shown if _hash(self.shown) else ""

    def pair(self, expected_hash):
        with self.lock:
            info = self._active()
            if self.bound():
                raise ValueError("Personaggio già abbinato.")
            if not _hash(self.shown) or info.get("candidate") != self.shown or expected_hash != self.shown:
                raise ValueError("Seleziona il personaggio, imposta «Solo amici online» o «Pubblica online» e attendi la conferma del monitor.")
            _put(self.folder, "character.json", save=self.shown)
            self.shown = ""


class Client:
    """Read the paired character and its optional public lobby preference."""
    def __init__(self, folder, *, background=False):
        self.folder, self.token = folder, ""
        self.network = ""
        self.last = None
        self.written = 0.
        self._write_conflicts = 0
        self._retry_at = 0.
        self._notice = self._cause = ""
        self.metrics = None
        self.presence = None
        self._signal = Condition() if background else None
        self._pending = self._writer = None
        self._failed = self._closed = False
        self._verified = None
        self._exit_request = self.exit_ack = None
        self.scene, self._scene_until = "", None
        self.graphics = None
        self._consumed = 0.

    def alive(self):
        # Active game only. The event dies with the monitor; the writer
        # independently checks token + PID before publishing every heartbeat.
        if self._closed or self._failed:
            return False
        verified = self._verified
        if (self._signal is not None and self.token and verified is not None
                and 0 <= monotonic()-verified < 1.5):
            return bool(_event(self.token))
        return self.connected()

    def connected(self):
        if self._closed or self._failed:
            return False
        self._verified = None
        rec = _get(self.folder, "session.json")
        token, pid = rec.get("token"), os.getpid()
        if (type(token) is not str or not re.fullmatch("[0-9a-f]{32}", token)
                or (self.token and self.token != token) or type(rec.get("game")) is not int
                or rec["game"] != pid or not _event(token)):
            return False
        self.token = token
        self._exit_request = rec.get("update_exit")
        self._scene_until = rec.get("scene_until")
        self._verified = monotonic()
        return True

    @property
    def suspend_scene(self):
        return (not self._closed and not self._failed and self._verified is not None
                and type(self._scene_until) in (int,float)
                and 0 < self._scene_until-monotonic() <= _LEASE)

    def take_exit(self, packet):
        """Only a verified monitor can arm an update. Re-read it just before dispatch."""
        request = self._exit_request
        if type(request) is not dict:
            return None
        stamp, nonce = request.get("time"), request.get("nonce")
        if (type(stamp) not in (float,int) or not stamp > self._consumed
                or type(nonce) is not str or not re.fullmatch("[0-9a-f]{32}",nonce)):
            return None
        self._consumed = stamp
        group = seats(packet)
        if (not group or group[1]!=1 or any(group[3::2])
                or type(request.get("zone")) is not int or group[0]!=request["zone"]
                or not _hash(request.get("paired"))
                or not self.connected() or request != self._exit_request
                or self.expected()!=request["paired"] or not 0<=monotonic()-stamp<=4.):
            self.exit_ack = (nonce,"refused",0)
            return None
        return nonce

    def expected(self):
        return _expected(self.folder)

    def public_online(self,expected):
        return _public(self.folder,expected)

    def publish(self, message, candidate=""):
        now = monotonic()
        text = " ".join(message.split())[:360]
        extra = {}
        if self.scene in _SCENES:
            extra["scene"] = self.scene
        if graphics_state(self.graphics):
            extra["graphics"] = self.graphics
        if self.exit_ack:
            extra["exit_ack"] = self.exit_ack
        if self.network in _ONLINE:
            extra["network"] = self.network
        if self.presence is not None:
            extra["seats"] = self.presence
        if type(self.metrics) is dict:
            # Nested data is owned by a completed immutable sample. Avoid
            # serializing the same report on every game-thread heartbeat.
            extra["metrics"] = self.metrics.copy()
        if self._signal is None:
            return self._write(now,text,candidate,extra)
        # The game thread only hands over plain data. Keep at most one pending
        # snapshot, even when a scanner or a slow disk holds up replacement.
        with self._signal:
            if self._failed or self._closed:
                return
            self._pending = now,text,candidate,extra
            if self._writer is None:
                self._writer = Thread(target=self._run,name="BL2 monitor",daemon=True)
                self._writer.start()
            self._signal.notify()

    def close(self):
        self._closed = True
        if self._signal is not None:
            with self._signal:
                self._pending = None
                self._signal.notify()

    def _run(self):
        try:
            while True:
                with self._signal:
                    self._signal.wait_for(lambda:self._closed or self._pending is not None,timeout=8.)
                    if self._closed or self._pending is None:
                        self._writer = None
                        return
                    packet,self._pending = self._pending,None
                self._write(*packet)
        except Exception as exc:
            # Invalid records and unknown failures must not silently rebind.
            with self._signal:
                self._notice = "Invio interrotto · "+_cause(exc)
                self._failed = True

    def take_notice(self):
        # Only the game thread logs. Never include a path, record or exception text.
        if self._signal is None or not self._notice:
            return ""
        with self._signal:
            message,self._notice = self._notice,""
            return message

    def _write(self,now,text,candidate,extra):
        step = "lettura sessione"
        try:
            key = text, candidate, extra.get("exit_ack"), extra.get("scene"), extra.get("graphics")
            period = .5 if key[2] and key[2][1]=="menu" else 3.
            limited = not self._write_conflicts and key==self.last and now-self.written<period
            if self._signal is not None:
                if self._closed or now<self._retry_at or not 0<=monotonic()-now<7.:
                    return
                verified = self._verified
                # Refresh the session off the game thread, even between heartbeats.
                if limited and verified is not None and 0<=now-verified<1.:
                    return
                if not self.connected():
                    return
            if limited:
                return
            if "seats" in extra and not seats(extra["seats"]):
                del extra["seats"]
            if "metrics" in extra:
                try:
                    metrics = extra["metrics"]
                    size = len(_state_bytes(metrics))
                    envelope = dict(format=_RECORD,token=self.token,time=now,message=text,
                                    candidate=candidate,network=extra.get("network",""))
                    if "seats" in extra:
                        envelope["seats"] = extra["seats"]
                    if "exit_ack" in extra:
                        envelope["exit_ack"] = extra["exit_ack"]
                    if "scene" in extra:
                        envelope["scene"] = extra["scene"]
                    if "graphics" in extra:
                        envelope["graphics"] = extra["graphics"]
                    base = len(_state_bytes(envelope))
                    budget = min(_METRICS_LIMIT,_STATE_LIMIT-base-16)
                    # Preserve named JSON on ordinary reports. Four damage
                    # rows can require a second vector even after stats_v1.
                    # Only the writer compacts the snapshot, never PlayerTick.
                    for field,keys in (("stats",STAT_FIELDS),("costs",SERVICE_FIELDS),
                                       ("faults",SERVICE_FIELDS),("sections",SECTION_FIELDS)):
                        if size<=budget:
                            break
                        if type(metrics.get(field)) is dict:
                            short = metrics.copy()
                            values = short.pop(field)
                            short[field+"_v1"] = [values.get(key) for key in keys]
                            compact_size = len(_state_bytes(short))
                            if compact_size<size:
                                extra["metrics"] = metrics = short
                                size = compact_size
                    if size>budget and "timings_v1" not in metrics and "hits" in metrics:
                        short = metrics.copy()
                        short["timings_v1"] = [short.pop(key,None) for key in _TIMINGS]
                        compact_size = len(_state_bytes(short))
                        if compact_size<=budget:
                            extra["metrics"] = short
                            size = compact_size
                    valid = size<=budget
                except (TypeError,ValueError,RecursionError):
                    valid = False
                if not valid:
                    del extra["metrics"]
            if self._signal is not None and (self._closed or not 0<=monotonic()-now<7.):
                return
            step = "pubblicazione stato"
            _put(self.folder, "state.json", token=self.token, time=now,
                 message=text, candidate=candidate, **extra)
        except (OSError,save_backup.ReadConflict) as exc:
            if not busy_io(exc):
                raise
            self._write_conflicts += 1
            if self._signal is None:
                if self._write_conflicts>MAX_BUSY_POLLS:
                    raise
                return
            # Drop the affected packet, including any exit acknowledgement.
            # Only a later poll may publish after verifying the original session.
            if self._write_conflicts==1:
                self._cause = step+" · "+_cause(exc)
                with self._signal:
                    self._notice = "Invio sospeso · "+self._cause
            if self._write_conflicts>=MAX_BUSY_POLLS:
                self._retry_at = now+2.
            return
        if self._write_conflicts and self._signal is not None:
            with self._signal:
                self._notice = f"Invio ripreso · {self._write_conflicts} tentativi scartati · "+self._cause
        self._retry_at = 0.
        self._write_conflicts = 0
        self.written, self.last = now, key
