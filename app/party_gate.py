"""Opt-in BL2 Steam 9218157 experiment for the local co-op host.

Only the two documented Kismet presence flags are eligible. No link rewrites,
activation commands or manifest-supplied paths. Recheck every target on rollback.
"""
import ctypes as ct
from dataclasses import dataclass
from threading import RLock
from time import monotonic
from types import MappingProxyType

from auto_collect import _process
import bl2_objects as objects
from deathtrap import PatchError
import party_size
import solo_bl2 as live
import steam_bl2
import travel_stations as stations


_HOST = "Ospita una partita in cooperativa con almeno un altro giocatore."
_LAYOUT = "Controllo di presenza non riconosciuto. Riprova dopo il caricamento."
_OFF = "Raduno con un giocatore disattivato."
_INCOMPLETE = "Ripristino di Raduno con un giocatore non confermato. Ricarica la mappa."
_NEW_SESSION = "Partita cambiata. Riattiva Raduno con un giocatore nella nuova partita."
_LOADING = "Raduno in attesa del caricamento della mappa."
_DRIVING = "Raduno attivo. I nuovi punti verranno controllati quando scendi dal veicolo."
_TIMEOUT = "Raduno sospeso per oltre un minuto. Riattivalo a caricamento concluso."
_ARENA = "Raduno attivo. Se l’adunata non avanza, torna nel corridoio e rientra. Poi usa il pulsante dell’arena."
_ERRORS = live._ERRORS + (LookupError, TypeError, RuntimeError)
_ALL = "SeqAct_AllPlayersInVolume"
_IN = "SeqAct_IsInVolume"
_FIELDS = MappingProxyType({
    _ALL: ("GearboxFramework", "bCheckForAllPlayers", 0xB0, 2),
    _IN: ("WillowGame", "bAllActorsInVolumes", 0xBC, 1),
})


def _verified_gates():
    # Confirmed gathering branches from the BL2 map graphs. Each row pins the
    # layer, subsequence, action, player variable, object variable and volume.
    # None means the action checks players directly. No reset branches.
    result = {}
    for zone, sequence, index, player, variable, volume in (
        ("BanditSlaughter_Combat", "", 0, 0, 18, 1),
        ("Boss_Volcano_P", "", 0, 2, 7, 3),
        ("CastleExterior_Mission", "Mission04.", 0, None, 19, 10),
        ("CastleExterior_Mission", "Mission04.", 3, None, 24, 10),
        ("CastleExterior_Mission", "Mission04.", 4, None, 25, 10),
        ("CreatureSlaughter_Dynamic", "", 1, 1, 10, 0),
        ("CreatureSlaughter_Dynamic", "", 2, 3, 63, 0),
        ("Distillery_Boss", "", 1, 4, 151, 0),
        ("DungeonRaid_Dynamic", "", 0, 2, 59, 18),
        ("DungeonRaid_Dynamic", "", 1, 4, 151, 2),
        ("Dungeon_Mission", "PlotMission04.EnterDungeonScripting.", 1, None, 13, 1),
        ("Easter_Boss", "", 1, 4, 151, 1),
        ("Hunger_Boss", "", 1, 4, 151, 2),
        ("Iris_DL1_Dynamic", "", 0, 14, 92, 2),
        ("Iris_DL1_Dynamic", "", 1, 1, 13, 2),
        ("Iris_DL1_Dynamic", "", 12, 27, 5, 0),
        ("Iris_DL1_Dynamic", "", 2, 8, 17, 2),
        ("Iris_DL1_Dynamic", "", 6, 13, 21, 2),
        ("Iris_DL1_Dynamic", "", 7, 21, 0, 0),
        ("Iris_DL1_Dynamic", "", 8, 23, 1, 0),
        ("Iris_DL1_Dynamic", "", 9, 24, 2, 0),
        ("Iris_DL1_TAS_Dynamic", "", 3, 7, 18, 0),
        ("Iris_DL2_Interior_Combat", "", 0, 0, 44, 0),
        ("Iris_DL2_Interior_Combat", "", 4, 1, 147, 0),
        ("Iris_DL2_Interior_Combat", "", 5, 5, 174, 0),
        ("Iris_DL3_Combat", "", 3, 3, 115, 2),
        ("Iris_DL3_Combat", "", 4, 9, 93, 2),
        ("Iris_DL3_Combat", "", 8, 8, 197, 2),
        ("Iris_Hub2_Dynamic", "", 2, 2, 22, 0),
        ("Orchid_SaltFlats_Dynamic", "Lighthouse_Active.", 1, None, 46, 0),
        ("PandoraPark_Dynamic", "Episode10.", 0, 4, 9, 1),
        ("Pumpkin_Patch_Dynamic", "BloodField.", 1, 4, 151, 0),
        ("RobotSlaughter_Dynamic", "", 0, 0, 2, 1),
        ("RobotSlaughter_Dynamic", "", 1, 1, 10, 1),
        ("Sanctuary_Dynamic", "Episode_8.", 1, None, 13, 0),
        ("SandwormLair_Terrain", "", 1, None, 9, 1),
        ("SandwormLair_Terrain", "", 2, None, 0, 0),
        ("SandwormLair_Terrain", "", 1, 3, 13, 1),
        ("SandwormLair_Terrain", "", 4, 3, 37, 0),
        ("TempleSlaughter_Combat", "", 0, 0, 18, 0),
        ("TempleSlaughter_Combat", "TempleTower.", 1, 0, 18, 5),
        ("VOGChamber_Dynamic", "EtherealEntry.", 1, None, 13, 1),
        ("Xmas_Boss", "", 1, 4, 151, 0),
        ("Xmas_Mission", "", 0, None, 104, 0),
        ("Xmas_Mission", "", 1, None, 0, 0),
    ):
        base = zone + ".TheWorld:PersistentLevel."
        parent = base + "Main_Sequence." + sequence
        kind = _ALL if player is None else _IN
        region = "SimpleVolume" if zone == "SandwormLair_Terrain" else "TriggerVolume"
        result[parent + kind + "_" + str(index)] = (
            kind, None if player is None else parent + "SeqVar_Player_" + str(player),
            parent + "SeqVar_Object_" + str(variable), base + region + "_" + str(volume))
    return MappingProxyType(result)


_GATES = _verified_gates()
_LAYERS = frozenset(name.partition(".")[0] for name in _GATES)
_BRANCHES = frozenset(name.rpartition("_")[0] for name in _GATES)
_RESCAN = 12.
BANDIT_GATE = "BanditSlaughter_Combat.TheWorld:PersistentLevel.Main_Sequence.SeqAct_IsInVolume_0"


def _check(test, reason=_LAYOUT):
    if not test:
        raise PatchError(reason)


def _obj(s, obj, kind):
    _check(obj and obj % 4 == 0 and s._object(s._uint(obj + 0x20)) == obj and s._class(obj) == kind)
    return obj


def _array(s, field, low, high):
    ptr, count, capacity = s._unpack("III", field)
    _check(ptr and not ptr % 4 and low <= count <= high and count <= capacity <= 128)
    return ptr, count


def _roster(s):
    # The local controller must own one active player on a listen server.
    local, _ = _array(s, s.engine + 0x48C, 1, 1)
    player = _obj(s, s._uint(local), "LocalPlayer")
    pc = _obj(s, s._uint(player + 0x40), "WillowPlayerController")
    world = _obj(s, s._uint(pc + 0xE0), "WorldInfo")
    _check(s._uint(pc + 0x66C) == player and not s._uint(pc + 0xB8) & 0x10
           and s._read(world + 0x370, 1) == b"\x02" and not s._uint(world + 0x284) & 0x80000, _HOST)
    gri = _obj(s, s._uint(world + 0x36C), "WillowGameReplicationInfo")
    _check(s._uint(gri + 0xE0) == world, _HOST)
    start, count = _array(s, gri + 0x1C4, 2, 6)
    _check(party_size.valid_host_size(pc,world,gri,count),_HOST)
    players = s._unpack(f"{count}I", start)
    host = s._uint(pc + 0x194)
    _check(host in players and len(set(players)) == count and s._uint(host + 0xA4) == pc, _HOST)
    for pri in players:
        _obj(s, pri, "WillowPlayerReplicationInfo")
        # Reject spectators, bots, inactive and departing players.
        _check(s._uint(pri + 0xE0) == world and not s._uint(pri + 0xB8) & 0x10
               and not s._uint(pri + 0x1C4) & 0x346, _HOST)
    return (world,gri,pc,host),players,start


def _host(s, *, allow_driver=False):
    """Only on-foot hosts authorize changes. Observers can identify a driver."""
    (world,gri,pc,host),players,start = _roster(s)
    count = len(players)
    controlled = s._uint(pc + 0x190)
    driving = allow_driver and s._class(controlled) != "WillowPlayerPawn"
    if driving:
        kind = s._class(controlled)
        _check(kind in ("WillowVehicle_WheeledVehicle","WillowVehicle_Tank",
                        "WillowVehicle_ChopperVehicle","WillowVehicle"), _HOST)
        vehicle = _obj(s, controlled, kind)
        _check(s._uint(vehicle + 0xE0) == world and not s._uint(vehicle + 0xB8) & 0x10, _HOST)
        pawn = _obj(s,s._uint(vehicle + 0x694),"WillowPlayerPawn")
    else:
        pawn = _obj(s,controlled,"WillowPlayerPawn")
        # A local controller, its pawn and replication info must all agree.
        # Never treat a teammate's pawn as the host's during possession changes.
        _check(s._uint(pawn+0x1B0) == pc and s._uint(pawn+0x3EC) == host, _HOST)
        for ref in players:
            if ref != host:
                other = s._uint(ref+0xA4)
                _check(not other or (other != pc and s._uint(other+0x190) != pawn), _HOST)
    _check(s._uint(pawn + 0xE0) == world and not s._uint(pawn + 0xB8) & 0x10, _HOST)
    if allow_driver:
        _check(s._uint(pc+0x190) == controlled and (not driving or s._uint(controlled+0x694) == pawn)
               and s._uint(pc+0x194) == host and s._uint(world+0x36C) == gri
               and s._read(world+0x370,1) == b"\x02"
               and _array(s,gri+0x1C4,count,count) == (start,count)
               and s._unpack(f"{count}I",start) == players, _HOST)
    _check(party_size.valid_host_size(pc,world,gri,count),_HOST)
    if allow_driver:
        return (pc,pawn,world),driving,count
    return world, gri, pc, host


def _zone(s,world):
    level = s._uint(world+0x420)
    if s._uint(world+0x418) or not level:
        return None
    _obj(s,level,"Level")
    path = s._path(level)
    if path.startswith("Loader."):
        return None
    _check(path.endswith(".TheWorld.PersistentLevel") and not path.startswith("MenuMap."),_HOST)
    return level,s._uint(level+0x20),path


def _in_zone(s,obj,levels):
    # Kismet nodes are owned by one or more sequences in a streamed level.
    # Objects from the previous zone can survive until the next garbage collection.
    parent = s._uint(obj+0x28)
    for _ in range(5):
        if not parent or s._class(parent)!="Sequence":
            return parent in levels
        parent = s._uint(parent+0x28)
    return False


def _guest_inside(s,host,region,touching):
    """Keep scalar identities only. Authority remains with the local host."""
    current,players,_ = _roster(s)
    if current!=host:
        return None
    for pri in players:
        if pri==host[3]:
            continue
        controller = s._uint(pri+0xA4)
        if (not controller or controller==host[2] or s._class(controller)!="WillowPlayerController"
                or s._uint(controller+0x194)!=pri or s._uint(controller+0xE0)!=host[0]
                or s._uint(controller+0xB8)&0x10):
            continue
        pawn = s._uint(controller+0x190)
        if (pawn and pawn in touching and s._class(pawn)=="WillowPlayerPawn"
                and s._uint(pawn+0x3EC)==pri and s._uint(pawn+0x1B0)==controller
                and s._uint(pawn+0xE0)==host[0] and not s._uint(pawn+0xB8)&0x10
                and region in stations._pointers(s,pawn+0xF0,256)):
            return pri,controller,pawn
    return None


def _missed_entry(s,target,host,zone,enabled,*,allow_guest=False):
    """Snapshot only an unsatisfied ON or a still-positive result after OFF."""
    kind,_,_,volume = _GATES[target.path]
    if kind!=_IN or ".TriggerVolume_" not in volume or not zone:
        return None
    layer = target.path.partition(".")[0]
    current = zone[2].partition(".")[0]
    if layer!=current and layer.rpartition("_")[0]+"_P"!=current:
        return None
    try:
        pawn = s._uint(host[2]+0x190)
        count = s._uint(target.obj+0x84)
        # Bit 0 requires the whole team. Bit 1 is the last result of IsInVolume.
        # OFF needs a new check exactly when the button was already enabled.
        if count and (s._uint(target.obj+0xBC)&3)==(0 if enabled else 3):
            if not enabled:
                # Restoration itself is allowed outside a session. A fresh
                # predicate evaluation still needs the original live host.
                _check(_host(s)==host and _zone(s,host[0])==zone)
                levels = stations._levels(s,host[0],zone[0])
                _check(_in_zone(s,target.obj,levels) and s._uint(target.region+0x28) in levels)
            touching = stations._pointers(s,target.region+0xF0,256)
            entry = host,zone[0],pawn,target.obj,target.region,count,target.path,enabled
            if pawn in touching and target.region in stations._pointers(s,pawn+0xF0,256):
                return entry
            if allow_guest and touching:
                guest = _guest_inside(s,host,target.region,touching)
                if guest:
                    return (*entry,guest)
    except _ERRORS:
        # Optional observations must never prevent restoring the other flags.
        return None
    return None


def _field(s, kind, name, typ, offset):
    matches = [p for key, p in objects.properties(s, kind) if key == name]
    _check(len(matches) == 1 and s._class(matches[0]) == typ
           and s._uint(matches[0] + 0x60) == offset)
    return matches[0]


def _link_layout(s, sequence=None):
    # Resolve the array element via local reflection before reading any link.
    cls = _obj(s, objects.classes(s)["SequenceOp"] if sequence is None else sequence, "Class")
    _check(s._path(cls) == "Engine.SequenceOp")
    links = _field(s, cls, "VariableLinks", "ArrayProperty", 0x64)
    inner = s._uint(links + 0x80)
    _check(s._class(inner) == "StructProperty")
    size = s._uint(inner + 0x44)
    struct = s._uint(inner + 0x80)
    _check(size == 60 and s._class(struct) == "ScriptStruct"
           and s._name(struct) == "SeqVarLink")
    _field(s, struct, "LinkedVariables", "ArrayProperty", 4)
    return size


@dataclass(frozen=True)
class _Target:
    path: str
    obj: int
    index: int
    cls: int
    world: int
    links: tuple
    region: int

    def switch(self, s, restore, changes=None, host=None):
        _check(_validate(s, self.path, self.obj, self.world) == self)
        _, _, offset, mask = _FIELDS[_GATES[self.path][0]]
        address = self.obj + offset
        before = s._read(address, 1)[0]
        if bool(before & mask) == restore:
            return False
        if not restore:
            _check(changes is not None and _host(s) == host and host[0] == self.world, _HOST)
        _check(not s._uint(self.obj + 0x48) & 5 and s._object(self.index) == self.obj
               and s._read(address, 1)[0] == before)
        written = ct.c_size_t()
        _check(s._put(s.handle, address, bytes((before ^ mask,)), 1, ct.byref(written))
               and written.value == 1, "Raduno con un giocatore non ha potuto aggiornare il controllo.")
        if not restore:
            changes[self.path] = self
        _check(s._read(address, 1)[0] == before ^ mask and s._object(self.index) == self.obj)
        return True


def _validate(s, name, obj, world, sequence=None):
    kind, player, variable, volume = _GATES[name]
    package, prop, offset, mask = _FIELDS[kind]
    _obj(s, obj, kind)
    _check(objects.path(s, obj) == name)
    cls = _obj(s, s._uint(obj + 0x34), "Class")
    _check(s._path(cls) == package + "." + kind)
    field = _field(s, cls, prop, "BoolProperty", offset)
    _check(s._uint(field + 0x80) == mask)
    parent = _obj(s, s._uint(obj + 0x28), "Sequence")
    _check(s._uint(obj + 0x40) == parent)
    stride = _link_layout(s, sequence)
    expected = (player, variable) if player else (variable,)
    links, count = _array(s, obj + 0x64, len(expected), len(expected))
    resolved = {}
    for row in range(count):
        entry, _ = _array(s, links + row * stride + 4, 1, 1)
        target = s._uint(entry)
        path = objects.path(s, target)
        _check(path in expected and path not in resolved and s._uint(target + 0x28) == parent)
        resolved[path] = _obj(s, target, "SeqVar_Player" if path == player else "SeqVar_Object")
    if player:
        _check(s._uint(resolved[player] + 0x74) & 1)
    region = _obj(s, s._uint(resolved[variable] + 0x58), volume.rsplit(".", 1)[1].split("_")[0])
    _check(objects.path(s, region) == volume and s._uint(region + 0xE0) == world
           and not s._uint(region + 0xB8) & 0x10)
    return _Target(name, obj, s._uint(obj + 0x20), cls, world, tuple(resolved.values()), region)


def _outside_layers(path):
    # Unknown naming conventions still need discovery. BL2 reports either
    # separator between TheWorld and PersistentLevel depending on the reader.
    package, _, suffix = path.partition(".")
    return (bool(package) and package not in _LAYERS
            and suffix in ("TheWorld.PersistentLevel", "TheWorld:PersistentLevel"))


@dataclass(frozen=True)
class _Discovery:
    key: tuple
    until: float
    sequence: int | None
    targets: tuple
    unresolved: tuple

    def unchanged(self, s, key, levels):
        if self.key != key or monotonic() >= self.until:
            return False
        # A numbered node can finish loading within an existing sequence.
        for index, obj, number in self.unresolved:
            if index >= s.count or s._object(index) != obj or s._uint(obj+0x30) != number:
                return False
        for target in self.targets:
            _check(target.index < s.count and s._object(target.index) == target.obj)
            _check(_in_zone(s, target.obj, levels)
                   and _validate(s, target.path, target.obj, target.world, self.sequence) == target
                   and s._uint(target.region+0x28) in levels)
            _, _, offset, mask = _FIELDS[_GATES[target.path][0]]
            if s._read(target.obj+offset, 1)[0] & mask:
                # Rediscover before considering a write, including a formerly
                # inactive gate. Cached observations never authorize changes.
                return False
        return True


class PartyGate:
    """Only start() authorizes changes. Never persist an ON state."""
    def __init__(self):
        self._lock = RLock()
        self._owner = self._folder = self._host = None
        self._zone = self._deadline = None
        self._discovery = None
        self.arena_entry = None
        self._changed = {}

    @property
    def active(self):
        return self._owner is not None

    def start(self, steam, *, allow_guest=False):
        with self._lock:
            return self._run(steam,manual=not self.active,allow_guest=allow_guest)

    def tick(self, steam):
        with self._lock:
            return self._run(steam,allow_guest=steam.get("recheck_team") is True) if self.active else _OFF

    def _candidates(self, s, world, zone, levels):
        layers = frozenset((p, s._uint(p+0x20), s._path(p)) for p in levels)
        key = zone, layers
        if self._discovery and self._discovery.unchanged(s, key, levels):
            return {t.path:t for t in self._discovery.targets}, False
        candidates, unresolved = {}, []
        if self._changed or not all(_outside_layers(path) for _, _, path in layers):
            for kind in _FIELDS:
                for obj in objects.instances(s, kind):
                    name = objects.path(s, obj)
                    if name in _GATES and _in_zone(s, obj, levels):
                        _check(name not in candidates)
                        candidates[name] = _validate(s, name, obj, world)
                        _check(s._uint(candidates[name].region+0x28) in levels)
                    elif name.rpartition("_")[0] in _BRANCHES and _in_zone(s, obj, levels):
                        unresolved.append((s._uint(obj+0x20), obj, s._uint(obj+0x30)))
        # Each poll has a fresh session. Retain only scalar identities, including
        # SequenceOp so its layout can be verified without a second class scan.
        sequence = objects.classes(s)["SequenceOp"] if candidates else None
        self._discovery = _Discovery(key, monotonic()+_RESCAN, sequence,
                                     tuple(candidates.values()), tuple(unresolved))
        return candidates, True

    def _run(self, steam, *, manual=False, allow_guest=False):
        self.arena_entry = None
        try:
            folder = steam.get("folder")
            _check(folder and steam.get("pid") and steam.get("status") == "running"
                   and steam.get("build") == "9218157", _HOST)
            with live._session(folder) as s:
                _check(s.pid == steam["pid"], _HOST)
                owner = _process(s)
                host = _roster(s)[0]
                if self.active:
                    _check(owner == self._owner and self._folder == folder and self._host == host,
                           _NEW_SESSION)
                    _check(self._deadline is None or monotonic() < self._deadline,_TIMEOUT)
                zone = _zone(s,host[0])
                if not zone:
                    _check(self.active,"Attendi il caricamento prima di attivare il raduno.")
                    self._discovery = None
                    if self._deadline is None:
                        self._deadline = monotonic()+60.
                    return _LOADING
                if self.active and _host(s,allow_driver=True)[1]:
                    _check(_roster(s)[0]==host,_NEW_SESSION)
                    self._discovery = None
                    self._deadline = None
                    return _DRIVING
                _check(_host(s)==host,_HOST)
                self._deadline = None
                levels = stations._levels(s,host[0],zone[0])
                candidates, fresh = self._candidates(s, host[0], zone, levels)
                _check(_host(s) == host and _zone(s,host[0])==zone,_NEW_SESSION)
                retired = []
                for name,target in tuple(self._changed.items()):
                    if candidates.get(name)==target:
                        continue
                    _check(self._zone!=zone)
                    if target.index<s.count and s._object(target.index)==target.obj:
                        # Only restore a surviving, still-identical old node.
                        _check(_validate(s,name,target.obj,host[0])==target)
                        retired.append(target)
                    else:
                        del self._changed[name]
                pending = []
                if fresh:
                    for name, target in candidates.items():
                        _, _, offset, mask = _FIELDS[_GATES[name][0]]
                        if s._read(target.obj + offset, 1)[0] & mask:
                            _check(name not in self._changed or self._changed[name] in retired)
                            pending.append(target)
            self._owner, self._folder, self._host = owner, folder, host
            self._zone = zone
            if pending or retired:
                with live._session(folder, change=True) as s:
                    _check(_process(s) == owner)
                    _check(_host(s)==host and _zone(s,host[0])==zone,_NEW_SESSION)
                    for target in retired:
                        target.switch(s,True)
                        del self._changed[target.path]
                    entries = []
                    for target in pending:
                        _check(_host(s) == host and _zone(s,host[0])==zone,_NEW_SESSION)
                        levels = stations._levels(s,host[0],zone[0])
                        _check(_in_zone(s,target.obj,levels) and s._uint(target.region+0x28) in levels)
                        if target.switch(s, False, self._changed, host) and (manual or allow_guest):
                            entry = _missed_entry(s,target,host,zone,True,allow_guest=allow_guest)
                            if entry:
                                entries.append(entry)
                    _check(_host(s) == host and _zone(s,host[0])==zone,_NEW_SESSION)
                    if len(entries)==1:
                        self.arena_entry = entries[0]
            if BANDIT_GATE in candidates:
                return _ARENA
            return (f"Mod Raduno con un giocatore attiva. Punti compatibili nella zona · {len(candidates)}"
                    if candidates else "Raduno con un giocatore in attesa di un punto di raduno compatibile.")
        except _ERRORS as exc:
            if self.stop() == _INCOMPLETE:
                return _INCOMPLETE
            return str(exc) if isinstance(exc, PatchError) else _LAYOUT

    def stop(self, *, manual=False, allow_guest=False):
        with self._lock:
            self.arena_entry = None
            try:
                if not self._changed or steam_bl2._process_id(strict=True) != self._owner[0]:
                    return _OFF
                with live._session(self._folder, change=True) as s:
                    if _process(s) != self._owner:
                        return _OFF
                    result = _OFF
                    entries = []
                    for target in reversed(self._changed.values()):
                        try:
                            # Same retirement rule as _run after travel. A
                            # released object-table slot no longer belongs to
                            # the old level. Failed reads are still errors.
                            if target.index >= s.count or s._object(target.index) != target.obj:
                                continue
                            if target.switch(s, True) and manual:
                                entry = _missed_entry(s,target,self._host,self._zone,False,allow_guest=allow_guest)
                                if entry:
                                    entries.append(entry)
                        except _ERRORS:
                            result = _INCOMPLETE
                if result==_OFF and len(entries)==1:
                    self.arena_entry = entries[0]
                return result
            except _ERRORS:
                return _INCOMPLETE
            finally:
                self._changed.clear()
                self._owner = self._folder = self._host = None
                self._zone = self._deadline = None
                self._discovery = None
