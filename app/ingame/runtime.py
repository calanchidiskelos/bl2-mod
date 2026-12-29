"""Serialized BL2 work for the internal menu.

The worker starts idle. The packaged core binds its probe and sessions to this
game process. No game UI objects or native handles are passed across the queue.
"""
from collections import deque
from dataclasses import dataclass
from math import isfinite
import os
from queue import Empty, SimpleQueue
from threading import Event, Lock, Thread
from time import monotonic

import auto_collect
import bl2_sdk
import deathtrap
import engine
import mission_remote
import party_exit
import solo_bl2 as live
import steam_bl2
import teleport
from deathtrap import PatchError
from mod_features import RANK_LABEL
from .fast_travel import FastTravel, HostMenu
from . import container_loot
from .container_loot import ContainerLoot
from .dialog_skip import DialogSkip
from .enemy_drops import EnemyDrops
from .menu import _FARM
from . import arena_gather, hosting, guest_teleport
from .hosting import Hosting
from .lobby import Lobby
from .session_tools import Counters, CombatSample


@dataclass(frozen=True)
class Reply:
    action: str
    ok: bool
    message: str
    role: str = "waiting"
    character: str = ""
    farm: bool = False
    gate: bool = False
    missions: bool = False
    single: bool = False
    escape: str = ""
    travel: teleport.View | None = None
    quests: bl2_sdk.Menu | None = None
    robot: deathtrap.Tuning | None = None
    ticket: str = ""
    notes: tuple[str, ...] = ()
    exit_key: bool = False
    gate_note: str = ""
    farm_warning: str = ""
    hosting: bool = False
    hosting_note: str = ""
    fifth: bool = False
    fifth_note: str = ""
    dialog_skip: bool = False
    farm_missing: tuple[str, ...] = ()
    party_tp: bool = False
    commands_only: bool = False
    voice_muted: bool = False
    rank50: bool = False


_SESSION_LABELS = {"commands_only": "Chat · Solo comandi", "voice_muted": "Silenzia voce",
                   "rank50": RANK_LABEL}
_BOUND_OPTIONS = ("party_tp", *_SESSION_LABELS)
_PLAIN = {"status", "travel", "quick_travel", "quests", "back", "ghost", "narrow", "stop_escape",
          "exit", "stop"}
_INPUTS = {"farm": (engine.FarmSettings,type(None)), "repair_farm": (engine.FarmSettings,),
           "robot": (deathtrap.Tuning,type(None)),
           "gate": (bool,), "missions": (bool,), "exit_key": (bool,),
           "hosting": (bool,), "fifth": (bool,), "dialog_skip": (bool,),
           **dict.fromkeys(_BOUND_OPTIONS, (bool,)),
           "jump": (teleport.Point,), "choose": (bl2_sdk.Quest,), "confirm_exit": (str,)}
_HOST = "Solo l’host con almeno un compagno può usare questa funzione."
_STALE = "La selezione è cambiata. Aggiorna l’elenco e scegli di nuovo."
_EXIT_TIME = 15.


@dataclass
class _Acceptance:
    data: dict
    ticket: object
    deadline: float
    completed: Event
    error: str = ""


@dataclass
class _ServerJob:
    value: object
    identity: tuple


@dataclass
class _SeatRequest:
    enable: bool
    deadline: float
    done: Event
    expected: tuple
    separate_host: bool = False
    message: str = ""
    error: str = ""


def _check(condition, detail=_STALE):
    if not condition:
        raise PatchError(detail)


def _message(error):
    if isinstance(error,PatchError) or (
            isinstance(error,OSError) and str(error).startswith("Backup non disponibile.")):
        return str(error)
    return "Operazione non confermata. Controlla la partita prima di riprovare."


def _shared_resource(host,pickup):
    if not hasattr(pickup,"Class"):
        pickup = pickup.Object
    item = pickup.Inventory
    if (pickup.Class.Name!="WillowPickup" or pickup.WorldInfo!=host.WorldInfo
            or item.Class.Name!="WillowUsableItem" or pickup.bIsMissionItem
            or pickup.bIsMissionDirector or pickup.bCostsToPickUp):
        return None
    path = item.DefinitionData.ItemDefinition._path_name().casefold()
    if path in auto_collect._ALLOWED:
        return path


def _resource_counter(path):
    if path in container_loot._AMMO_POOLS:
        return "munizioni",container_loot._AMMO_POOLS[path]
    if path in container_loot._HEALING:
        return "cure",None
    if path in auto_collect._ERIDIUM:
        return "eridio",1
    if path in ("gd_currency.a_item.currency","gd_currency.a_item.currency_big"):
        return "denaro",0


def _counter_value(owner,resource):
    if resource is None:
        value = owner.Pawn.GetHealth()
    elif type(resource) is int:
        # Fixed CurrencyState array. Require the matching ECurrencyType.
        slot = owner.PlayerReplicationInfo.Currency[resource]
        if slot.FormOfCurrency!=resource:
            return
        value = slot.CurrentAmount
    else:
        pools = owner.ResourcePoolManager.ResourcePools
        if len(pools)>64:
            return
        for pool in pools:
            if (pool is not None and pool.Class.Name in ("AmmoResourcePool","ResourcePool")
                    and pool.Definition._path_name().casefold()==resource):
                value = pool.CurrentValue
                break
        else:
            return
    if type(value) in (int,float) and isfinite(value) and value>=0:
        return value


def _peer_values(host,player,resource):
    group = container_loot._roster(host)
    if not any(pri.Owner==player for pri in group):
        return {}
    values = {}
    for pri in group:
        owner = pri.Owner
        if owner is None or owner==player:
            continue
        try:
            pawn = owner.Pawn
            if (pawn is None or pawn.Class.Name!="WillowPlayerPawn" or pawn.bDeleteMe
                    or pawn.WorldInfo!=host.WorldInfo or pawn.PlayerReplicationInfo!=pri
                    or pri.bIsInactive or pri.bIsSpectator or not pri.bSaveGameLoaded):
                continue
            value = _counter_value(owner,resource)
            if value is not None:
                key = pri._get_address(),owner._get_address(),pawn._get_address()
                values[key] = value
        except Exception:
            continue  # A missing counter is unknown, never a zero balance.
    return values


class _EscapeStop:
    """Keep the other mods monitored during the existing blocking escape loops."""
    def __init__(self, runtime, kind):
        self.runtime = runtime
        self.kind = kind

    def is_set(self):
        return self.runtime._interrupt.is_set()

    def started(self):
        rt = self.runtime
        if not rt._escape and not self.is_set():
            rt._escape = self.kind
            rt._emit(self.kind, "Noclip attivo." if self.kind=="ghost" else
                     "Passaggio stretto attivo per un massimo di 8 secondi.")

    def wait(self,delay):
        # narrow_for_escape starts waiting only after verifying the radius.
        self.started()
        if not self.is_set():
            self.runtime._monitor()
        return self.runtime._interrupt.wait(delay)


class Runtime:
    """One user request at a time. Stop signals can preempt long operations."""
    def __init__(self,probe=None,*,core=None,weak=None):
        self._probe = probe or steam_bl2.probe
        self._core = core if core is not None else engine.Engine(remember_farm=False,fixed_farm=True)
        self._queue = SimpleQueue()
        self._replies = deque(maxlen=32)
        self._lock = Lock()
        self._interrupt = Event()
        self._closing = self._stopping = False
        self._busy = self._escape = self._character = ""
        self._role = "waiting"
        self._exit_key = False
        self._dialog_skip = False
        self._dialog = DialogSkip()
        self._hosting = self._seat = None
        self._next_gate = 0.
        self.lobby = Lobby()
        self._fast_travel = FastTravel()
        self._host_menu = HostMenu()
        self._combat = CombatSample()
        self.counters = Counters(weak,on_kill=self._combat.killed)
        self._active_guests = None
        self.service_paused = lambda name:False
        self._pacing_warning = ""
        self.guest_tp = guest_teleport.Guests()
        self.guest_tp.info = self._guest_info
        self.guest_tp.on_result = self.counters.teleport
        self._party_session = self._party_resume = None
        self.chat_filter_available = False
        self._session_options = {}
        self._guest_result = None
        self._containers = ContainerLoot(weak)
        self._containers.on_pickup = self.counters.pickup
        self._sharing_seen = set()
        self._next_prune = 0.
        self._prune_stage = 0
        self.skip_sweep_at = 0.
        self._next_credit = {}
        self._enemy_drops = EnemyDrops(base=_FARM.loot,fixed=True)
        self._drop_rules = None
        self._vendor_rules = None
        self.vendor_index = None
        self._entry = None
        self._collect_for = None
        self._counter = 0
        self._ticket = self._travel = self._quests = None
        self._remote = None
        self._robot = self._restore_robot = None
        self._next_tick = 0.
        self._cycles = deque(maxlen=32)
        self._scans = deque(maxlen=32)
        self.pressure = self.loot_pressure = 0
        self._last = self._result = None
        self._worker = Thread(target=self._run,name="BL2 Mod",daemon=True)
        self._worker.start()

    def request(self,action,value=None,*,server_session=None):
        """Return False if this request is inapplicable. Never wait for game work."""
        if type(action) is not str or (action in _PLAIN and value is not None) or (
                action not in _PLAIN and type(value) not in _INPUTS.get(action,())):
            return False
        if action=="repair_farm" and server_session is None:
            return False
        if server_session is not None:
            if (action not in ("hosting","fifth","farm","repair_farm","missions",*_BOUND_OPTIONS,"exit_key","robot") or not value
                    or action=="robot" and value!=deathtrap.SERVER_TUNING
                    or type(server_session) is not tuple or len(server_session)!=4
                    or not all(type(a) is int and a>0 for a in server_session)):
                return False
            value = _ServerJob(value,server_session)
        with self._lock:
            if self._closing or self._stopping:
                return False
            if action=="quick_travel" and any(r.action==action for r in self._replies):
                return False
            if action=="stop_escape":
                if self._busy not in ("ghost","narrow"):
                    return False
                self._interrupt.set()
                return True
            if action=="stop":
                self._stopping = True
                self._interrupt.set()
            elif self._busy=="guest_tp" and action=="party_tp" and value is False:
                # Invalidate the pending jump before the worker finishes its scan.
                self._party_session = None
            elif self._busy:
                return False
            else:
                self._busy = action
                self._interrupt.clear()
            if action in ("gate","hosting","stop"):
                self._entry = None
            self._queue.put((action,value,monotonic()))
            return True

    @property
    def commands_only(self):
        """No SDK calls from a chat hook. Stay armed through verified host travel."""
        return ("commands_only" in self._session_options and self.chat_filter_available is True
                and not self._closing and not self._stopping)

    @property
    def voice_muted(self):
        """Host request. The game thread manages actual per-player mute state."""
        return "voice_muted" in self._session_options and not self._closing and not self._stopping

    @property
    def rank50(self):
        """Host request only. The game thread verifies bonuses for each player."""
        return "rank50" in self._session_options and not self._closing and not self._stopping

    def _guest_info(self,pc,owner,action):
        # Called only by Guests after validation of the original sender.
        if action=="stats":
            return self.counters.lines(owner)
        if action=="ping":
            value = owner.PlayerReplicationInfo.Ping
            if type(value) is int and 0<value<=255:
                return f"Your ping: {value*4} ms"
            return "Ping unavailable."
        if action=="ammo":
            return self._containers.ammo_lines(pc,owner,self._collect_for)
        if action=="mods":
            def on(enabled):
                return "ON" if enabled else "OFF"
            def status(name,enabled):
                return "PAUSED" if self.service_paused(name) else on(enabled)
            return (f"TP {status('teleport',self._party_session)} | Travel {status('travel',self._exit_key)}"
                    f" | Gate {status('gate',self._core.gate_active)}",
                    f"Farm {on(self._core.farm_active)} | Pickup {on(self._collect_for)}",
                    f"Commands only {on(self.commands_only)} | Voice mute {on(self.voice_muted)}")
        return ()

    def sample_combat(self,get_pc):
        # Reinforcements consume a fresh in-game sample independently of
        # Monitor telemetry. The worker still checks identity and roster.
        if (self._hosting is not None and self._role=="host" and not self._closing
                and not self._stopping and self._core.farm_active):
            self._combat.sample(get_pc)

    def stats(self):
        result = dict(kills=0,second_wind=0,revive=0,travel_ok=0,travel_fail=0,shared=0,collected=0)
        result.update(dict.fromkeys(("kills_"+kind for kind in
                        ("common","badass","super","boss","raid","unknown")),0))
        result.update(self.counters.totals)
        enemies = getattr(self._core,"_mods",{}).get("enemies")
        if enemies is not None and hasattr(type(enemies),"combat_metrics"):
            result.update(enemies.combat_metrics())
        for module in (self._enemy_drops,self._containers):
            if hasattr(type(module),"stats"):
                result.update(module.stats())
        return result

    def diagnostics(self):
        enemies = getattr(self._core,"_mods",{}).get("enemies")
        groups = enemies.diagnostics() if hasattr(type(enemies),"diagnostics") else (0,0,0)
        return (*groups,*self._host_menu.diagnostics())

    def guest_command(self,get_pc,owner,text):
        if self._party_session is None or self._role=="waiting" or self._closing or self._stopping:
            if self._party_session is None and self._party_resume is None and not (self._closing or self._stopping):
                self.guest_tp.inactive(text)
            return False
        def submit(job):
            if self.service_paused("teleport"):
                return False
            with self._lock:
                if (self._busy or self._closing or self._stopping or self._guest_result is not None
                        or self._party_session is not job.session or self._interrupt.is_set()):
                    return False
                self._busy = "guest_tp"
                self._queue.put(("guest_tp",job,job.when))
                return True
        return self.guest_tp.receive(get_pc,owner,text,self._party_session,submit)

    def _scan_guest(self,job):
        points = None
        try:
            if self._party_session is job.session and monotonic()-job.when<5.:
                steam = dict(self._probe())
                if (steam.get("status")=="running" and steam.get("pid")==os.getpid()
                        and bl2_sdk.role(steam)=="host"):
                    steam["role"] = "host"
                    action = getattr(job,"action","")
                    if action.startswith("team"):
                        # Only a roster page. Resolve it on PlayerTick, independently of
                        # ECHO, navigation and journal availability. Selections still scan.
                        points = ()
                    else:
                        options = {"local":True} if action in ("back","stuck") else {}
                        if sources := guest_teleport.needs_sources(job):
                            options["sources"] = sources
                        points = teleport.guest_points(steam,job.host,job.guest,job.origin,**options)
        except Exception:
            points = None
        self._guest_result = job,points

    def service_guests(self,get_pc):
        self.guest_tp.service_arrivals(get_pc,self._party_session if not (self._closing or self._stopping) else None)
        if self._guest_result is None:
            if (self._party_session and not self._busy and not self._closing
                    and not self._stopping and not self._interrupt.is_set()):
                self.guest_tp.probe(get_pc,self._party_session)
            return
        with self._lock:
            # The server can start a background operation between the scan
            # and the next frame. Defer the reply, then revalidate as usual.
            if self._busy and not (self._closing or self._stopping):
                return
            result,self._guest_result = self._guest_result,None
            if (self._closing or self._stopping or self._busy or self._interrupt.is_set()
                    or self._party_session is not result[0].session):
                return
        pending = self.guest_tp.finish(get_pc,*result)
        if type(pending) is guest_teleport.Request and pending.search is not None:
            # A read-only continuation, never a retry after a movement call.
            with self._lock:
                if (self._busy or self._closing or self._stopping or self._guest_result is not None
                        or self._party_session is not pending.session or self._interrupt.is_set()):
                    return
                if pending.search.verify:
                    self._busy = "guest_tp"
                    self._queue.put(("guest_tp",pending,pending.when))
                else:
                    self._guest_result = pending,result[1]

    def _can_travel(self):
        return (self._exit_key and self._role=="host" and self._worker.is_alive()
                and not (self._hosting and self._hosting.waiting_until)
                and not (self._busy or self._closing or self._stopping)
                and not self._core.single_active)

    def intercept_exit(self,controller):
        """Only consume a verified host exit blocked by a guest menu.

        This pre-input callback never waits behind the worker's map scan. The
        worker revalidates the whole ticket after E is released. Its own use of
        the exit passes through here untouched while the slot is occupied.
        """
        with self._lock:
            if not self._can_travel():
                return False,""
        pressed = monotonic()
        try:
            data = dict(self._probe())
            if data.get("pid")!=os.getpid():
                return False,""
            data["role"] = self._role  # capture_key independently verifies the live host.
            ticket = party_exit.capture_key(data,controller)
        except Exception as exc:
            return False,_message(exc)
        if not ticket:
            return False,""
        with self._lock:
            if not self._can_travel():
                return False,""
            self._busy = "assist_exit"
            self._interrupt.clear()
            self._queue.put(("assist_exit",ticket,pressed))
            return bool(ticket.menus),""

    def intercept_station(self,controller,movie,index,destination):
        """Only native Fast Travel confirmation enters here, never opening the list."""
        with self._lock:
            if not self._can_travel():
                return False,""
        try:
            data = dict(self._probe())
            if data.get("pid")!=os.getpid():
                return False,""
            data["role"] = "host"
            with self._lock:
                if not self._can_travel():
                    return False,""
                # Synchronous, non-serialized preflight before BL2 tests the
                # group. The queue receives only plain data and a scalar ticket.
                ticket = party_exit.prepare_station(data,controller,movie,index,destination)
                try:
                    self._busy = "station_exit"
                    self._interrupt.clear()
                    self._queue.put(("station_exit",(data,ticket),monotonic()))
                except BaseException:
                    self._busy = ""
                    party_exit.restore_station(data,ticket)
                    raise
            return True,""
        except Exception as exc:
            return False,_message(exc)

    def _finish_station(self,data,ticket):
        self._ticket = None
        try:
            if (self._interrupt.is_set() or self._closing or self._stopping
                    or not self._exit_key or self._role!="host"):
                return
            message = party_exit.watch_station(data,ticket,self._interrupt,self._fast_travel.arm)
        finally:
            self._fast_travel.cancel()
            party_exit.restore_station(data,ticket)
        self._emit("station_exit",message)

    def service_travel(self,get_pc):
        return self._fast_travel.update(get_pc,team=self._can_travel())

    def allow_host_menu(self):
        self._fast_travel.host_menu = True

    def begin_travel_check(self,event,get_pc,game,args):
        self._host_menu.begin(event,get_pc,game,args,self._can_travel)

    def end_travel_check(self,event,get_pc):
        count = self._host_menu.end(event,get_pc)
        if count is None and not self._host_menu.stack:
            return self._host_menu.refusal
        return count

    def service_lobby(self,get_pc):
        """Only this thread touches SDK objects. The worker sends addresses."""
        with self._lock:
            job,self._seat = self._seat,None
        if job is None:
            return self.lobby.check(get_pc)
        try:
            _check(not self._closing and monotonic()<job.deadline and
                   (not job.enable or not self._interrupt.is_set()),"Richiesta lobby scaduta.")
            job.message = self.lobby.toggle(get_pc(),job.enable,expected=job.expected,
                                            separate_host=job.separate_host)
            if job.separate_host:
                return job.message
        except Exception as exc:
            job.error = _message(exc)
        finally:
            job.done.set()

    def _seat_request(self,enable,data=None,*,separate_host=False):
        expected = ()
        if enable:
            stamp,ready = hosting._identity(data)
            _check(ready,"Attendi il caricamento della mappa.")
            expected = stamp[:4]
            engine._backup()
            _check(hosting._identity(data)==(stamp,True),"La partita è cambiata. Riapri Cooperativa.")
        job = _SeatRequest(enable,monotonic()+2.,Event(),expected,separate_host)
        with self._lock:
            _check(not self._closing and (not enable or not self._interrupt.is_set()))
            self._seat = job
        if not job.done.wait(2.):
            with self._lock:
                if self._seat is job:
                    self._seat = None
                    raise PatchError("La lobby non risponde. Riprendi BL2 e riprova.")
            _check(job.done.wait(1.),"Verifica i posti della lobby prima di riprovare.")
        _check(not job.error,job.error)
        return job.message

    def _recheck(self,enabled,report):
        self._entry = None
        if (self._role=="host" and self._core.gate_active==enabled
                and "Ripristino" not in report.message and getattr(self._core,"arena_entry",None)):
            ticket = arena_gather.Ticket(*self._core.arena_entry)
            if ticket.enabled==enabled:
                now = monotonic()
                self._entry = now+1.,ticket,now+30.

    def _host_gate(self,data,enable):
        report = self._core.gate(data,enable)
        self._recheck(enable,report)
        _check(self._core.gate_active==enable and "Ripristino" not in report.message,report.message)
        return report

    def _set_hosting(self,data,enable):
        if enable:
            _check(not self._hosting,"Host permanente è già attivo.")
            host = Hosting.begin(data,self._core)
            _check(not self._interrupt.is_set() and host.verify(data))
            if self._role=="host" and not self._core.gate_active:
                self._host_gate(data,True)
            self._hosting = host
            return host.note
        host,self._hosting = self._hosting,None
        self._party_resume = None
        self._session_options.clear()
        if host and not host.inherited_gate and self._core.gate_active:
            self._host_gate(data,False)
        return "Host permanente OFF."

    def service_gate(self,get_pc,sdk):
        if self._entry is None:
            return
        with self._lock:
            job = self._entry
            if (not job or self._role!="host" or self._core.gate_active!=job[1].enabled
                    or self._closing or self._stopping or self._interrupt.is_set()):
                self._entry = None
                return
            if monotonic()>job[0]:
                self._entry = None
                if job[0]==job[2]:
                    return "Pausa prolungata. Rientra nella zona per ripetere il controllo."
                return
        try:
            pc = get_pc()
            paused = arena_gather.waiting(pc,job[1])
        except Exception:
            pc,paused = None,False
        with self._lock:
            if self._entry is not job:
                return
            if paused:
                self._entry = job[2],job[1],job[2]
                return
            self._entry = None
            if (self._role!="host" or self._core.gate_active!=job[1].enabled
                    or self._closing or self._stopping or self._interrupt.is_set() or monotonic()>job[0]):
                return
        try:
            if pc is not None and arena_gather.recheck(pc,sdk,job[1]):
                return "Controllo di presenza richiesto a BL2."
        except Exception:
            pass
        if not job[1].enabled:
            return "Raduno OFF. Vale la regola del gruppo. Le fasi già avviate restano attive."
        return "Se il raduno è ancora in attesa, esci dalla zona e rientra."

    def pump_drops(self,get_pc,sdk,level):
        return self._enemy_drops.pump(get_pc,sdk,self._active_drops(),level)

    def service_loot(self,get_pc):
        if not (self._busy or self._closing or self._stopping or self._interrupt.is_set()):
            # One small batch on the game thread. No full garbage collection
            # or walk of the map. A busy worker may be switching identities.
            now = monotonic()
            pressure = max(self.pressure,self.loot_pressure)
            if now>=self._next_prune and not (self.skip_sweep_at and abs(now-self.skip_sweep_at)<.75):
                # Keep cleanup on the game thread for weak game references.
                # Under pressure separate the sweeps, still completing all
                # three every four seconds. Never invoke the engine GC.
                stage = self._prune_stage if pressure else -1
                if stage in (-1,0):
                    self._containers.prune(now)
                if stage in (-1,1):
                    self._next_credit = {k:t for k,t in self._next_credit.items() if t>now}
                if stage in (-1,2):
                    self._enemy_drops.prune(self._active_drops())
                self._prune_stage = (stage+1)%3
                self._next_prune = now+(4. if stage<0 else 4./3)
            self._containers.pressure = pressure
            return self._containers.update(get_pc,self._collect_for)

    def ammo_reserve(self):
        return self._containers.summary(self._collect_for)

    def begin_pickup(self,get_pc,player,args):
        enabled = (not self._closing and not self._stopping and not self._interrupt.is_set()
                   and self._role=="host" and self._busy not in ("farm","repair_farm"))
        pickup = None
        if enabled and self._collect_for:
            try:
                pickup = args.CurrentPickupable
                if not hasattr(pickup,"Class"):
                    pickup = getattr(pickup,"Object",None)
            except Exception:
                pickup = None
        self._containers.party.begin(get_pc,self._collect_for,player,pickup)

    def end_pickup(self):
        self._containers.party.end()

    def before_sharing(self,get_pc,player,pickup):
        """Sample one native clone per category every five seconds on the host."""
        identity = self._collect_for
        if self._role!="host" or not identity or self._closing or self._stopping:
            return
        try:
            host = get_pc()
            counter = _resource_counter(_shared_resource(host,pickup))
            now = monotonic()
            if not counter or now<self._next_credit.get(counter[0],0.):
                return
            self._next_credit[counter[0]] = now+5.
            if container_loot._current(host,identity):
                before = _peer_values(host,player,counter[1])
                if before:
                    return identity,counter,before
        except Exception:
            return

    def after_sharing(self,get_pc,player,sample):
        """Only report synchronous gains. Delayed healing may not be visible yet."""
        if not sample or self._role!="host" or self._closing or self._stopping:
            return
        try:
            identity,(category,resource),before = sample
            host = get_pc()
            if identity!=self._collect_for or not container_loot._current(host,identity):
                return
            after = _peer_values(host,player,resource)
            if after.keys()!=before.keys():
                return
            gains = sum(after[k]>v for k,v in before.items())
            self.counters.totals["shared"] += gains
            key = "aumenti",category,gains,len(before)
            if key not in self._sharing_seen:
                self._sharing_seen.add(key)
                return (f"Condivisione {category} · aumento immediato osservato "
                        f"su {gains}/{len(before)} compagni misurabili.")
        except Exception:
            return

    def sharing_note(self,get_pc,player,args):
        """Observe BL2's native recipient list. This is not proof of an inventory credit."""
        if self._role!="host" or not self._collect_for or self._closing or self._stopping:
            return
        try:
            host = get_pc()
            if not container_loot._current(host,self._collect_for):
                return
            path = _shared_resource(host,args.Pickup)
            if not path:
                return
            group = container_loot._roster(host)
            if not group or len(args.CoopPawns)>len(group):
                return
            controllers = [pri.Owner for pri in group]
            if player not in controllers:
                return
            targets = [c.Pawn for c in controllers if c!=player and c.Pawn is not None]
            count = sum(p in args.CoopPawns for p in targets)
            category = ("munizioni" if path in container_loot._AMMO else
                        "cure" if path in container_loot._HEALING else
                        "eridio" if path in auto_collect._ERIDIUM else "valute")
            key = category,count,len(group)
            if key not in self._sharing_seen:
                self._sharing_seen.add(key)
                return (f"Condivisione {category} · compagni nella richiesta di BL2 "
                        f"{count}/{len(group)-1}.")
        except Exception:
            # A freed pickup or unknown interface layout must never block play.
            return

    def _set_dialog_skip(self,enabled):
        self._dialog_skip = enabled
        if not enabled:
            self._dialog.cancel()

    def service_dialog_skip(self,get_pc):
        """Only PlayerTick may resolve a controller and interact with BL2 dialogue."""
        if (not self._dialog_skip or self._role not in ("solo","host") or self._closing
                or self._stopping or self._interrupt.is_set() or self._busy=="dialog_skip"):
            return
        try:
            pc = get_pc()
        except Exception:
            return
        if self._dialog_skip and not (self._closing or self._stopping):
            self._dialog.tick(pc)

    def _loot_ready(self):
        return (not self._closing and not self._stopping and not self._interrupt.is_set()
                and self._role in ("solo","host") and self._busy not in ("farm","repair_farm"))

    def _active_drops(self):
        if self._loot_ready():
            return self._drop_rules

    def vendor_rules(self):
        if (self._hosting is not None and not self._hosting.waiting_until
                and self._core.farm_active and self._loot_ready()):
            return self._vendor_rules

    def prepare_drops(self,pawn,get_pc,sdk):
        rules = self._active_drops()
        if rules:
            return self._enemy_drops.before(pawn,get_pc(),sdk,rules)

    def finish_drops(self,pawn,get_pc,sdk):
        rules = self._active_drops()
        try:
            pc = get_pc() if rules else None
        except Exception:
            self._enemy_drops.after(pawn)
            raise
        return self._enemy_drops.after(pawn,pc,sdk,rules)

    def drain(self):
        with self._lock:
            result = tuple(self._replies)
            self._replies.clear()
            return result

    def service_quest(self,get_pc,sdk):
        """Claim at most one confirmed offer on the engine thread."""
        if self._remote is None:
            return
        with self._lock:
            job,self._remote = self._remote,None
        if job is None:
            return
        try:
            _check(not self._interrupt.is_set() and monotonic()<job.deadline,
                   "Richiesta scaduta. Riapri le proposte.")
            mission_remote.accept(job.data,job.ticket,get_pc(),sdk)
        except Exception as error:
            job.error = _message(error)
        finally:
            job.completed.set()

    def _accept_remote(self,data,quest):
        _check(not self._core.missions_active,"Disattiva prima l’accettazione in dialogo.")
        ticket = mission_remote.prepare(data,quest)
        engine._backup()
        job = _Acceptance(data,ticket,monotonic()+2.,Event())
        with self._lock:
            _check(not self._interrupt.is_set() and not self._closing)
            self._remote = job
        try:
            while not job.completed.wait(.05):
                _check(not self._interrupt.is_set() and monotonic()<job.deadline,
                       "Richiesta interrotta. Verifica il diario prima di riprovare.")
            _check(not job.error,job.error)
        finally:
            with self._lock:
                if self._remote is job:
                    self._remote = None
        # An accept call returns no result. Only the journal can confirm it.
        end = monotonic()+2.
        while not self._interrupt.is_set() and monotonic()<end:
            if mission_remote.confirmed(data,ticket):
                self._emit("choose","Missione accettata. "+quest.title)
                return
            self._interrupt.wait(.1)
        raise PatchError("Il diario non conferma l’accettazione. Controllalo prima di riprovare.")

    def close(self,timeout=None):
        """Signal teardown immediately. False means restoration is still running."""
        with self._lock:
            if not self._closing:
                self._closing = True
                self._interrupt.set()
                self._queue.put(None)
        self._worker.join(timeout)
        return not self._worker.is_alive()

    def _emit(self,action,message,*,ok=True,report=None,travel=None,quests=None,ticket=""):
        c = self._core
        ready = self._role in ("solo","host") and not (self._hosting and self._hosting.waiting_until)
        self._collect_for = c.collection_identity if ready else None
        self._drop_rules = getattr(c,"enemy_drop_rules",None) if ready else None
        # Reuse the verified identity and exclusion set when already available.
        # A map with no usable enemy lists can still have ordinary vendors.
        self._vendor_rules = (self._drop_rules or getattr(c,"vendor_rules",None)) if ready else None
        # Immutable hints from the worker. Never carry engine objects into PlayerTick.
        self.vendor_index = ((self._vendor_rules[0],getattr(c,"vendor_candidates",()))
                             if self._vendor_rules else None)
        report = report or c.report()
        m = c.mission_status
        hosting_note = self._hosting.note if self._hosting else ""
        notes = tuple(filter(None,(*report.farm.values(),report.gate,report.info,m.last,m.note,
                                   hosting_note,self.lobby.status,self._pacing_warning)))
        if self._dialog_skip:
            notes += (f"Salta dialoghi · Richieste inviate a BL2 dall’attivazione · {self._dialog.requests}. "
                      "Alcune battute possono continuare sui PC dei compagni.",)
        reply = Reply(action,ok,message,self._role,self._character,c.farm_active,c.gate_active,
                      c.missions_active,c.single_active,self._escape,travel,quests,self._robot,
                      ticket,notes,self._exit_key,report.gate,getattr(c,"farm_warning",""),
                      bool(self._hosting),hosting_note,self.lobby.active,self.lobby.status,self._dialog_skip,
                      getattr(c,"farm_missing",()),self._party_session is not None or self._party_resume is not None,
                      self.commands_only,self.voice_muted,self.rank50)
        if action=="tick":
            if reply==self._last:
                return
            self._last = reply
        else:
            # A command can change the state between otherwise identical polls.
            self._last = None
        if action in ("tick","close") or self._escape:
            with self._lock:
                self._replies.append(reply)
        else:
            # Publish a final reply and release the busy slot together. The
            # menu may submit a follow-up immediately after receiving it.
            self._result = reply

    def _party_checkpoint(self,ready):
        # Keep only the enabled preference during Hosting.verify's bounded wait.
        # A fresh tuple on resume revokes all pre-travel scans and list numbers.
        host = self._hosting
        if self._party_resume is not None:
            previous,stamp,deadline = self._party_resume
            if previous is not host or host.identity!=stamp or monotonic()>=deadline:
                self._party_resume = None
            elif ready and self._role in ("solo","host"):
                self._party_session = (stamp[:4],stamp)
                self._party_resume = None
        elif self._party_session is not None:
            stamp = self._party_session[1]
            if host.identity!=stamp:
                self._party_session = None
            elif not ready:
                self._party_session = None
                if host.waiting_until>monotonic():
                    self._party_resume = (host,stamp,host.waiting_until)

    def _context(self):
        role,character = "waiting",""
        observed = False
        try:
            data = dict(self._probe())
            _check(data.get("status")=="running" and data.get("build")=="9218157"
                   and data.get("folder") and data.get("pid")==os.getpid(),
                   "La sessione locale di Borderlands 2 non è disponibile.")
            role,character = bl2_sdk.session_info(data)
            data.update(role=role,character=character,recheck_team=True)
            observed = True
        finally:
            # A permanent host verifies the same session below, including when
            # companions join or leave. Never carry the opt-in over to a guest.
            if self._dialog_skip and (role not in ("solo","host")
                                      or (role!=self._role and not self._hosting)):
                self._set_dialog_skip(False)
            self._role,self._character = role,character
            # A failed probe must not leave the previous host's opt-in or
            # selectable rows visible as valid for a future session.
            if self._role!="host":
                self._entry = None
                if not self._hosting or self._role not in ("solo","waiting"):
                    self._exit_key = False
                self._ticket = None
            if self._role not in ("solo","host"):
                if not (observed and self._role=="waiting" and self._hosting):
                    self._party_session = self._party_resume = None
                    self._session_options.clear()
                self._travel = self._quests = self._robot = None
        if self._hosting:
            try:
                ready = self._hosting.verify(data)
                self._party_checkpoint(ready)
                if any(stamp!=self._hosting.identity for stamp in self._session_options.values()):
                    self._session_options.clear()
            except Exception:
                self._hosting = None
                self._party_session = self._party_resume = None
                self._session_options.clear()
                self._entry = None
                self._exit_key = False
                self._set_dialog_skip(False)
                if self._core.gate_active:
                    self._core.gate(data,False)
                raise PatchError("Host permanente OFF. Verifica la nuova partita.") from None
        elif self._session_options:
            # Without permanent hosting there is no verified loading window.
            try:
                stamp,ready = hosting._identity(data)
                if not ready or any(s!=stamp for s in self._session_options.values()):
                    self._session_options.clear()
            except Exception:
                self._session_options.clear()
        return data

    def _monitoring(self):
        return (self._core.active or self._exit_key or self._dialog_skip or self._party_session is not None
                or bool(self._session_options) or self._hosting is not None or self.lobby.active)

    def scan_metrics(self,since):
        recent = [(n,ms) for t,n,ms in tuple(self._scans) if t>=since]
        if not recent:
            return {}
        return dict(pending_groups=recent[-1][0],scan_ms=max(ms for n,ms in recent))

    def worker_peak(self,since):
        # A bounded snapshot of completed background polls. These can run in
        # parallel with the game, so do not add this time to the frame cost.
        return max((ms for end,ms in tuple(self._cycles) if end>=since),default=None)

    def _discovery_pressure(self,now):
        # Only discovery is optional. Never feed worker latency back into
        # frame pressure, spawn grants, command timeouts or save intervals.
        recent = [ms for end,ms in tuple(self._cycles)[-3:] if 0<=now-end<=6.]
        if sum(ms>=210 for ms in recent)>=2:
            return 2
        return int(any(ms>=190 for ms in recent))

    def _monitor(self):
        c = self._core
        if not self._monitoring() or monotonic()<self._next_tick:
            return
        started = monotonic()
        try:
            if self._interrupt.is_set():
                return
            data = self._context()
            if self._interrupt.is_set():
                return
            checking_missions = c.missions_active
            note = ""
            if self._hosting and self._hosting.waiting_until:
                # Hosting.verify bounds this wait and checks the same session
                # again before resuming. Never poll a half-unloaded map.
                self._entry = None
                self._emit("tick",self._hosting.note)
                return
            if self._hosting:
                if self._role=="host" and not c.gate_active and monotonic() >= self._next_gate:
                    # A roster transition may reject Raduno even after a valid
                    # session check. It must not turn off other host features.
                    try:
                        self._host_gate(data,True)
                    except PatchError as error:
                        if ("Ripristino" in str(error) or c.gate_active
                                or not self._hosting.verify(data)):
                            raise
                        self._next_gate = monotonic()+5.
                        self._hosting.note = "Host permanente attivo. Raduno in attesa di verifica."
                        note = str(error)
                elif self._role=="solo" and c.gate_active:
                    self._host_gate(data,False)
                note = self._hosting.backup() or note
            # Optional pacing and diagnostics must never stop the host or
            # intercept the core session and authority checks in poll().
            enemies = getattr(c,"_mods",{}).get("enemies")
            self._pacing_warning = ""
            if enemies is not None and hasattr(type(enemies),"set_pressure"):
                try:
                    enemies.set_pressure(self.pressure)
                    if hasattr(type(enemies),"set_discovery"):
                        enemies.set_discovery(max(self._discovery_pressure(started),self.loot_pressure),
                                              self._queue.empty)
                    if hasattr(type(enemies),"set_party"):
                        snapshot = self._active_guests
                        count = snapshot[1] if snapshot and 0<=monotonic()-snapshot[0]<=15 else None
                        host = self._hosting and self._role=="host"
                        enemies.set_party(count if host else None)
                        if hasattr(type(enemies),"set_combat"):
                            enemies.set_combat(self._combat.current() if host else None)
                except Exception:
                    self._pacing_warning = "Ritmo dei rinforzi non verificato."
            report = c.poll(data) if c.active else c.report()
            # A ticket is created only on the first confirmed change of a gate.
            # _gate.tick clears it before the next scan. Do not queue repeats.
            if (self._hosting and self._role=="host" and c.gate_active and self._entry is None
                    and data.get("recheck_team") is True and getattr(c,"arena_entry",None)):
                self._recheck(True,report)
            enemies = getattr(c,"_mods",{}).get("enemies")
            if enemies is not None and hasattr(type(enemies),"metrics"):
                try:
                    groups,elapsed = enemies.metrics()
                    self._scans.append((monotonic(),groups,elapsed))
                except Exception:
                    self._pacing_warning = self._pacing_warning or "Misura dei gruppi non disponibile."
            if self._hosting and "Ripristino" in report.gate:
                # Preserve the warning and do not auto-start this gate again.
                self._next_gate = float("inf")
            if self._hosting and self._role=="host" and not c.gate_active:
                self._hosting.note = "Host permanente attivo. Raduno non attivo."
            m = c.mission_status
            self._emit("tick",note or ((m.note or m.last) if checking_missions else report.message),report=report)
        except Exception as error:
            if self._escape:
                self._interrupt.set()
            self._stop("tick",_message(error))
        finally:
            end = monotonic()
            self._cycles.append((end,round(max(0.,end-started)*1000,2)))
            self._next_tick = end + (.6 if c.missions_active else 1.5)

    def _run(self):
        try:
            # close() queues a sentinel under the same lock as station handoff.
            # Drain a pending station even on shutdown so its cleanup always runs.
            while True:
                if not self._closing and not self._stopping and self._queue.empty():
                    self._monitor()
                delay = (max(0.,self._next_tick-monotonic())
                         if self._monitoring() else None)
                try:
                    item = self._queue.get(timeout=delay)
                except Empty:
                    continue
                if item is None:
                    break
                action,value,pressed = item
                self._result = None
                try:
                    if action=="guest_tp":
                        self._scan_guest(value)
                    elif action=="station_exit":
                        self._finish_station(*value)
                    elif self._closing:
                        continue
                    elif action=="stop":
                        self._stop(action)
                    elif not self._stopping:
                        self._dispatch(action,value,pressed)
                except Exception as error:
                    self._emit(action,_message(error),ok=False)
                finally:
                    with self._lock:
                        self._busy = ""
                        if action=="stop":
                            self._stopping = False
                        if not self._closing and not self._stopping:
                            self._interrupt.clear()
                        if self._result is not None:
                            self._replies.append(self._result)
                            self._result = None
        finally:
            self._stop("close")

    def _stop(self,action,problem=""):
        self._party_session = self._party_resume = None
        self._session_options.clear()
        self._entry = None
        self._exit_key = False
        self._set_dialog_skip(False)
        self._hosting = None
        self._ticket = self._travel = self._quests = None
        problems = [problem] if problem else []
        if self.lobby.active and action=="stop" and not self._closing:
            try:
                note = self._seat_request(False)
                if self.lobby.active:
                    problems.append(note)
            except Exception as error:
                problems.append(_message(error))
        try:
            report = self._core.stop()
            problems.extend(n for n in (*report.farm.values(),report.gate)
                            if n and "Ripristino" in n)
        except Exception as error:
            problems.append(_message(error))
        if self._restore_robot:
            folder,before,digest,_,_ = self._restore_robot
            try:
                data = self._context()
                _check(self._role in ("solo","host") and data["folder"]==folder)
                self._robot = live.apply_robot(folder,before,digest).tuning
                self._restore_robot = None
            except Exception:
                problems.append("Ripristino di Deathtrap non confermato. Riavvia BL2.")
        self._emit(action," ".join(problems) or "Mod disattivate.",ok=not problems)

    def _tune(self,data,choice,*,automatic=False):
        state = live.inspect(data,deathtrap.inspect_game(data))[0]
        if automatic:
            self._robot = state.tuning
            if state.tuning is None and state.detail==live.NO_GAIGE:
                self._emit("robot","Deathtrap in attesa di Gaige.")
                return
        _check(state.compatible and state.digest,state.detail)
        target = choice or deathtrap.DEFAULT
        if automatic:
            _check(state.tuning in (deathtrap.DEFAULT,target),
                   "Deathtrap · mantengo la regolazione personalizzata.")
            # A verified map change can replace the pawn without unloading the
            # class. Renew only our own restore token, never adopt another mod.
            if target==state.tuning and self._restore_robot:
                folder,before,_,definition,applied = self._restore_robot
                if (state.definition and definition==state.definition
                        and folder==data["folder"] and applied==target):
                    self._restore_robot = folder,before,state.digest,definition,applied
                else:
                    self._restore_robot = None
        if target!=state.tuning:
            original = state.tuning
            if self._restore_robot and self._restore_robot[2]==state.digest:
                original = self._restore_robot[1]
            _check(not self._interrupt.is_set(),"Regolazione annullata.")
            state = live.apply_robot(data["folder"],target,state.digest)
            self._restore_robot = ((data["folder"],original,state.digest,state.definition,target)
                                   if target!=original else None)
        if target==deathtrap.DEFAULT:
            self._restore_robot = None
        self._robot = state.tuning
        self._emit("robot","Dalla prossima evocazione · "+state.tuning.label())

    def _dispatch(self,action,value,pressed):
        c = self._core
        preview = self._ticket
        if action!="status":
            self._ticket = None
        data = self._context()
        if action=="repair_farm":
            _check(isinstance(value,_ServerJob) and self._hosting and not self._hosting.waiting_until,
                   "Recupero sospeso. Verifica Host permanente.")
        party_stamp = None
        separate_host = action=="fifth" and isinstance(value,_ServerJob)
        server_robot = action=="robot" and isinstance(value,_ServerJob)
        if isinstance(value,_ServerJob):
            stamp,ready = hosting._identity(data)
            _check(ready and stamp[:4]==value.identity and monotonic()-pressed<5.,
                   "Partita cambiata. Profilo del server sospeso.")
            if server_robot:
                _check(value.value==deathtrap.SERVER_TUNING and self._hosting
                       and not self._hosting.waiting_until and self._hosting.identity==stamp,
                       "Attendi la conferma dell’host per Deathtrap.")
            elif action in _BOUND_OPTIONS or separate_host:
                # Bind automatic options to the exact permanent host,
                # including object slots. Never arm a replacement session.
                _check(value.value is True and self._hosting and not self._hosting.waiting_until
                       and self._hosting.identity==stamp,"Verifica Host permanente.")
                party_stamp = stamp
            value = value.value
        if self._interrupt.is_set():
            if action in ("ghost","narrow"):
                self._emit("stop_escape","Sblocco annullato.")
            return
        if action=="status":
            if self._role in ("host","solo"):
                self._robot = live.inspect(data,deathtrap.inspect_game(data))[0].tuning
            self._emit(action,{"host":"Host","guest":"Ospite","solo":"In singolo"}.get(
                self._role,"Menu o caricamento"))
            return
        # Stopping a previously authorized change remains possible after a
        # role change. Each core restorer only touches its own original state.
        if action=="missions" and value is False and c.single_active:
            self._emit(action,c.single.stop())
            return
        disabling = (action=="farm" and value is None) or (
            action in ("gate","missions","exit_key","hosting","fifth","dialog_skip",*_BOUND_OPTIONS) and not value)
        if not disabling:
            if action in ("gate","exit","confirm_exit","exit_key","assist_exit"):
                _check(self._role=="host",_HOST)
            _check(self._role in ("solo","host"),"Entra in partita in singolo o da host.")

        if action in _BOUND_OPTIONS:
            if value:
                if action=="party_tp":
                    _check(self.guest_tp.available,"Chat di BL2 non disponibile.")
                elif action=="commands_only":
                    _check(self.chat_filter_available is True,"Filtro della chat di BL2 non disponibile.")
                if party_stamp is None:
                    party_stamp,ready = hosting._identity(data)
                    _check(ready and (not self._hosting or (
                        not self._hosting.waiting_until and self._hosting.identity==party_stamp)),
                           "Attendi il caricamento della mappa.")
            if action=="party_tp":
                self._party_resume = None
                self._party_session = (party_stamp[:4],party_stamp) if value else None
                self._emit(action,"Teleport per tutti ON · !tp in chat." if value else "Teleport per tutti OFF.")
            else:
                if value:
                    self._session_options[action] = party_stamp
                else:
                    self._session_options.pop(action,None)
                self._emit(action,_SESSION_LABELS[action]+(" ON." if value else " OFF."))
        elif action=="hosting":
            self._emit(action,self._set_hosting(data,value))
        elif action=="fifth":
            self._emit(action,self._seat_request(value,data,separate_host=separate_host))
        elif action=="dialog_skip":
            self._set_dialog_skip(value)
            self._emit(action,"Salta dialoghi ON. I filmati restano attivi." if value else "Salta dialoghi OFF.")
        elif action=="repair_farm":
            report = c.repair_farm(data,value)
            self._emit(action,report.message,report=report,
                       ok=c.farm_active and not c.farm_warning and "Ripristino" not in report.message)
        elif action in ("gate","farm","missions"):
            if action=="gate":
                self._entry = None
                if not value:
                    self._hosting = None
                    self._party_resume = None
                    self._session_options.clear()
            func = {"gate":c.gate,"farm":c.farm,"missions":c.set_missions}[action]
            report = func(data,value)
            active = {"gate":c.gate_active,"farm":c.farm_active,"missions":c.missions_active}[action]
            if action=="gate":
                self._recheck(value,report)
            self._emit(action,report.message,report=report,
                       ok=active==bool(value) and "Ripristino" not in report.message)
        elif action=="robot":
            self._tune(data,value,automatic=server_robot)
        elif action in ("travel","quick_travel"):
            self._travel = c.travel.inspect(data)
            self._emit(action,self._travel.status,travel=self._travel)
        elif action in ("jump","back"):
            view,self._travel = self._travel,None
            if action=="jump":
                _check(view and any(p is value and p.allowed for p in view.points))
            report = c.jump(data,value)
            self._travel = report.travel
            self._emit(action,report.message,report=report,travel=report.travel)
        elif action=="quests":
            self._quests = bl2_sdk.menu(data)
            self._emit(action,self._quests.status,quests=self._quests)
        elif action=="choose":
            menu,self._quests = self._quests,None
            _check(menu and any(q is value for q in menu.quests))
            if not value.dialog:
                return self._accept_remote(data,value)
            report = c.choose_one(data,value)
            self._emit(action,report.message,report=report)
        elif action in ("ghost","narrow"):
            _check(not c.missions_active,"Concludi l’accettazione delle missioni.")
            stop = _EscapeStop(self,action)
            try:
                if action=="ghost":
                    live.ghost_for_escape(data["folder"],stop,data["pid"],on_active=stop.started)
                else:
                    live.narrow_for_escape(data["folder"],stop,data["pid"])
            finally:
                self._escape = ""
            self._emit("stop_escape","Sblocco terminato.")
        elif action=="exit_key":
            self._exit_key = value
            self._emit(action,"Spostamento con E "+("attivo." if value else "disattivato."))
        elif action=="assist_exit":
            # The same worker polls dialog automation. An idle ON switch can
            # coexist with travel. A selected mission or open dialog cannot.
            _check(self._exit_key and not c.single_active,_STALE)
            try:
                message = party_exit.intercepted(data,value,self._interrupt,pressed,self._fast_travel.arm)
            finally:
                self._fast_travel.cancel()
            self._emit(action,message)
        else:
            _check(not c.single_active,"Concludi l’accettazione della missione.")
            if action=="exit":
                message,ticket = party_exit.inspect(data)
                _check(ticket is not None,message)
                self._counter += 1
                token = str(self._counter)
                self._ticket = token,monotonic(),ticket
                self._emit(action,message,ticket=token)
            elif action=="confirm_exit":
                _check(preview and preview[0]==value and 0<=monotonic()-preview[1]<=_EXIT_TIME,
                       "Conferma scaduta. Verifica di nuovo l’uscita.")
                message,ticket = party_exit.inspect(data)
                _check(ticket is not None,message)
                _check(ticket==preview[2],"Uscita o gruppo cambiati. Verifica di nuovo.")
                self._emit(action,party_exit.attempt(data,ticket,self._interrupt))
