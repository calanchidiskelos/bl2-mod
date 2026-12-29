"""Local mission diamonds on Steam BL2. Inspection never enables a move."""
import ctypes as ct
from dataclasses import dataclass, field, replace
from hashlib import sha256
from math import dist, isfinite
import struct
from threading import RLock

import party_gate
import mission_map
import travel_floor
import travel_echo
import travel_stations
import travel_route
import solo_bl2 as live
from auto_collect import _process
from deathtrap import PatchError


_STALE = "Destinazione cambiata. Aggiorna e scegli di nuovo il rombo."
_FOOT = "Scendi dal veicolo se necessario e fermati su terreno stabile."
_UNAVAILABLE = "Nessuna destinazione verificata in questa zona. Attendi il caricamento e premi Aggiorna."
_LOADING = "Cambio di mappa in corso. Attendi il caricamento della zona."
_ERRORS = live._ERRORS + (LookupError, TypeError, RuntimeError)
_FLOOR = {"PathNode", "PhysicsJumpNode", "WillowCoopPlayerStart", "PlayerStart", "CoverLink"}
_PRESERVE = "PandoraPark_P.TheWorld.PersistentLevel"
_DYNAMIC = "PandoraPark_Dynamic.TheWorld.PersistentLevel"
_EPISODE = "GD_Episode10.M_Ep10_BirdISTheWord"
_TANNIS = "Passaggio di Tannis"


@dataclass(frozen=True)
class Point:
    key: str
    position: tuple
    label: str
    kind: str
    distance: int
    allowed: bool
    reason: str
    landing: tuple = field(repr=False)
    category: str = "objective"
    radius: int = 0
    notice: str = ""
    objective: int = field(default=0,repr=False)
    station_actor: int = field(default=0,repr=False)
    turnin_actor: int = field(default=0,repr=False)
    probe: bool = field(default=False,repr=False)
    barriers: tuple = field(default=(),repr=False)
    alternate: bool = field(default=False,repr=False)
    station_position: tuple = field(default=(),repr=False)
    step: bool = False
    side_npc: bool = False


@dataclass(frozen=True)
class LocalRoute:
    """Pending mission volumes, never an address or a client-supplied destination."""
    barriers: tuple


@dataclass(frozen=True)
class View:
    status: str
    origin: tuple | None = None
    points: tuple = ()
    can_return: bool = False


class _Unconfirmed(PatchError):
    """The game accepted the position write but could not confirm the result."""
    def __init__(self, origin):
        super().__init__("Arrivo non confermato. Controlla il personaggio prima di usare il ritorno.")
        self.origin = origin


def _check(condition, detail=_STALE):
    if not condition:
        raise PatchError(detail)


def _identity(s, actor, kind=None):
    _check(actor and s._object(s._uint(actor+0x20)) == actor)
    if kind:
        _check(s._class(actor) == kind)
    return actor


def _alive(s, actor, world):
    _identity(s, actor)
    _check(s._uint(actor+0xE0) == world and not s._uint(actor+0xB8) & 0x10)


def _vector(v):
    return len(v) == 3 and all(isfinite(x) and abs(x) < 1_000_000 for x in v) and any(v)


def _probe_target(p):
    return (p.category=="objective" and p.kind!=_TANNIS and not p.notice and not p.step
            and not p.station_actor and not p.turnin_actor and type(p.objective) is int and p.objective>0
            and p.allowed is False and p.landing==() and type(p.radius) is int and 0<=p.radius<=100000
            and type(p.position) is tuple and all(type(x) in (int,float) for x in p.position)
            and _vector(p.position))


def _barriers_valid(p):
    if type(p.barriers) is not tuple or len(p.barriers)>64:
        return False
    for bounds in p.barriers:
        if type(bounds) is not tuple or len(bounds)!=2:
            return False
        center,extent = bounds
        if (any(type(v) is not tuple or len(v)!=3 or any(type(x) not in (int,float) for x in v)
                for v in bounds) or not _vector(center)
                or not all(0<x<=8192 for x in extent) or extent[2]>4096):
            return False
    return True


def probe_candidate(p):
    """A read-only marker for a game-thread ground test, never an authorized landing."""
    return type(p) is Point and p.probe is True and _probe_target(p) and _barriers_valid(p)


def step_candidate(p):
    """A detour is a separate guest destination, never permission to jump to the marker."""
    if (type(p) is not Point or p.step is not True or p.allowed is not True
            or p.category!="objective" or p.probe or p.notice or p.alternate or p.kind==_TANNIS
            or p.station_actor or p.turnin_actor or type(p.objective) is not int or p.objective<=0
            or not p.barriers or not _barriers_valid(p)):
        return False
    for v in (p.position,p.landing):
        if type(v) is not tuple or not all(type(x) in (int,float) for x in v) or not _vector(v):
            return False
    return any((entry:=travel_floor._entry(center,half,p.landing,p.position)) is not None
               and abs(entry[2]-center[2])<=half[2] and dist(p.landing,entry)<=650
               for center,half in p.barriers)


def _text(s, objective):
    pointer,n,cap = s._unpack("III",objective+0x48)
    if pointer and 1 < n <= cap <= 512:
        msg = s._read(pointer, n*2).decode("utf-16le",errors="replace").strip(chr(0))
        if msg.isprintable():
            return msg[:80]
    return "Obiettivo attivo"


def _world(s, preview=False, *, shared=False):
    try:
        pc, pawn, world = live.authority(s) if shared else s.player()
    except PatchError:
        if not preview or not hasattr(s,"vehicle_driver"):
            raise
        seated = live.authority_driver(s) if shared else s.vehicle_driver()
        if not seated:
            raise
        pc, pawn, world = seated
    gri = _identity(s,s._uint(world+0x36C),"WillowGameReplicationInfo")
    _alive(s,pawn,world)
    _alive(s,gri,world)
    _check(not s._uint(world+0x284) & 0x80000, _FOOT)
    # WorldInfo belongs to Loader and can outlive a whole BL2 zone. Bind
    # both the current selection and the return point to the committed level.
    level = s._uint(world+0x420)
    _check(level and not s._uint(world+0x418),_LOADING)
    _identity(s,level,"Level")
    name = s._path(level)
    _check(name.endswith(".TheWorld.PersistentLevel") and not name.startswith("Loader."),_LOADING)
    vector = s._unpack("fff",pawn+0x60)
    _check(_vector(vector),_FOOT)
    return ((_process(s),level,s._uint(level+0x20),name),pc,pawn,world,gri), vector


def _size(s, pawn):
    cylinder = _identity(s,s._uint(pawn+0x434),"CylinderComponent")
    _check(s._uint(cylinder+0x28) == pawn and s._uint(pawn+0x158) == cylinder, _FOOT)
    height,radius = s._unpack("ff",cylinder+0x210)
    _check(35 <= height <= 140 and 20 <= radius <= 70,_FOOT)
    return height,radius


def _stationary(s, pawn):
    velocity = s._unpack("fff",pawn+0x104)
    _check(s._read(pawn+0x9C,1) == b"\x01" and s._read(pawn+0x7AA,1) == b"\0"
           and dist(velocity,(0,0,0)) < 8 and s._read(pawn+0xBF,1)[0] & 0x50 == 0x50, _FOOT)
    return _size(s,pawn)[0]


def _nodes(s, world):
    # Only existing local navigation anchors. Never use an NPC's own location.
    node = s._uint(world+0x3B0)
    seen = set()
    while node and node not in seen and len(seen) < 8192:
        seen.add(node)
        _alive(s,node,world)
        kind = s._class(node)
        if kind in _FLOOR and not s._uint(node+0x188) & (0x10 | 0x1000 | 0x80000 | 0x400000):
            pos = s._unpack("fff",node+0x60)
            if _vector(pos):
                yield pos
        node = s._uint(node+0x1DC)


def _landing(destination, nodes):
    # A navigation point is only a reference. There is no collision trace.
    choices = [(dist(destination, pos), pos) for pos in nodes if abs(destination[2]-pos[2]) <= 300]
    if not choices:
        return ()
    length, nearest = min(choices)
    if length > 1600:
        return ()
    return nearest[0], nearest[1], nearest[2]+100.


def _objective_set(s, tracker, mission):
    return s._name(travel_route.current_stage(s,tracker,mission))


def _journal_key(s, tracker, mission):
    try:
        return travel_route.journal_state(s,tracker,mission)
    except _ERRORS:
        return 0,0


def _waypoint_link(s, identity, actor, mission, transition):
    """Some HUD diamonds carry the mission on the actor, not in WaypointObjective."""
    (_,level,_,_),_,_,world,_ = identity
    try:
        kinds = (("FastTravelStation","LevelTravelStation") if transition else
                 ("WillowAIPawn","WillowInteractiveObject"))
        if (s._class(actor) not in kinds or s._uint(actor+0xB8)&4
                or not travel_stations._actor(s,actor,world,travel_stations._levels(s,world,level))):
            return ()
        component = "LevelTransitionWaypointComponent" if transition else "MissionDirectiveWaypointComponent"
        refs = set()
        for offset in (0x48,0x54):  # Components and AllComponents overlap.
            refs.update(travel_stations._pointers(s,actor+offset,256))
        links = []
        for ref in refs:
            if (not ref or s._class(ref)!=component or s._uint(ref+0x50)!=actor
                    or not s._uint(ref+0x54)&1 or not s._uint(ref+0x5C)&1
                    or s._uint(ref+0x60)!=mission):
                continue
            _identity(s,ref,component)
            # MissionLevel is an FName. A directive instead has an optional
            # BranchEnding, which cannot be inferred from the ordinary journal row.
            value = s._uint(ref+0x64)
            if bool(value)!=transition:
                return ()
            links.append((ref,s._uint(ref+0x20),value,s._uint(ref+0x68) if transition else 0))
        if len(links)==1:
            return s._uint(actor+0x20),s._uint(actor+0x28),links[0]
    except _ERRORS:
        pass
    return ()


def _station_diamond(s, origin, stations, actor, pos, objective, definitions, stage, binding):
    """Use only the pedestrian arrival of the exact station scanned in this level."""
    station, = [p for p in stations if p.category in ("fast","exit") and p.key[2]==actor]
    pos = station.position if pos==(0.,0.,0.) else pos
    _check(_vector(pos) and dist(pos,station.position)<=650)
    refs = travel_stations._pointers(s,stage+0x3C,512)
    if objective:
        _check(objective in definitions and objective in refs)
        primary = objective
    else:
        required = [ref for ref in refs if ref and ref in definitions and not s._uint(ref+0x54)&4]
        primary = required[0] if len(required)==1 else 0
    title = _text(s,_identity(s,primary,"MissionObjectiveDefinition")) if primary else station.label
    fast = station.category=="fast"
    kind = "Viaggio rapido" if fast else "Uscita a piedi"
    label = kind+" · "+title
    reason = ("Arrivi alla stazione. Premi E e scegli la destinazione." if fast else
              "Arrivi davanti all’uscita. Premi E per cambiare mappa.")
    if not station.landing:
        reason = "Nessun arrivo a piedi verificato per questo passaggio."
    key = sha256(repr((binding,station.key,pos,primary)).encode()).hexdigest()
    return Point(key,pos,label,kind,round(dist(origin,station.landing or pos)),bool(station.landing),
                 reason,station.landing,objective=objective,station_actor=actor,
                 station_position=station.position)


def _tannis_entry(s, identity, actor):
    """Approach the real dialog volume from the shipping yard, without firing it."""
    (_,level,_,_),_,pawn,world,_ = identity
    sector = _identity(s,s._uint(actor+0x28),"Level")
    _check(s._path(sector)==_DYNAMIC and sector in travel_stations._levels(s,world,level))
    # UE3 names store the displayed suffix plus one. The combat sector also
    # contains a TriggerVolume_5, unrelated to Tannis.
    volumes = [v for v in travel_stations._pointers(s,sector+0x3C,65536)
               if v and s._uint(v+0x30)==6 and s._class(v)=="TriggerVolume"
               and travel_stations._actor(s,v,world,{sector})]
    _check(len(volumes)==1)
    volume = volumes[0]
    events = travel_stations._pointers(s,volume+0x16C,32)
    _check(len(events)==1)
    event = _identity(s,events[0],"SeqEvent_Touch")
    _check(s._path(event)==_DYNAMIC+".Main_Sequence.Episode10.SeqEvent_Touch"
           and s._uint(event+0x30)==8 and s._uint(event+0x98)==volume
           and s._uint(event+0xB0)&9==9 and s._uint(event+0xA4)==0)
    brush = _identity(s,s._uint(volume+0x158),"BrushComponent")
    _check(s._uint(brush+0x28)==volume)
    center = travel_stations._position(s,brush)
    extent = s._unpack("fff",brush+0x6C)
    anchor = travel_stations._position(s,volume)
    _check(anchor and center and all(0<x<10000 for x in extent))
    height,radius = _size(s,pawn)
    landing, = travel_floor.arrivals(s,world,level,height,radius,((anchor,1600),),inset=True)
    # Stay on the near side of the volume so walking forward produces a new touch.
    _check(landing and radius < landing[1]-center[1]-extent[1] < 650
           and abs(landing[0]-center[0])+radius < extent[0]
           and abs(landing[2]-center[2])+height < extent[2])
    return landing


def _cells(s, identity, origin, tracker, mission, actor, point):
    """Keep the original diamond coordinates for T but validate a distinct arrival."""
    tip = "Riprendi il sentiero dal deposito a piedi e attendi la chiamata di Tannis sui campioni."
    try:
        stage = _objective_set(s,tracker,mission)
        if stage in ("FindCellsBreadcrumbPlusOptionalSet","FindHoldingCellsPlusOptionalSet"):
            return None
        _check(stage=="FindHoldingCellsSet")
        landing = _tannis_entry(s,identity,actor)
        gap = round(dist(origin,landing))
        if gap>500:
            return replace(point,key=point.key+"-tannis",kind=_TANNIS,label=point.label+" · Tannis",
                           landing=landing,allowed=True,distance=gap,
                           reason="Segui il sentiero a piedi verso la porta. Aspetta che Tannis chieda i campioni prima di usare F7.")
        tip = "Sei sul sentiero. Prosegui a piedi verso la porta e aspetta la chiamata di Tannis sui campioni."
    except _ERRORS:
        pass
    return replace(point,kind=_TANNIS,landing=(),allowed=False,reason=tip)


def _mission(s, identity, origin, nodes, stations=()):
    _, _, pawn, world, gri = identity
    tracker = _identity(s,s._uint(gri+0x354),"MissionTracker")
    mission = s._uint(tracker+0x1DC)
    if not mission:
        return ()
    _identity(s,mission,"MissionDefinition")
    ptr,n,cap = s._unpack("III",mission+0xE0)
    _check(n <= cap <= 512 and (not n or ptr), _UNAVAILABLE)
    definitions = set(s._unpack(f"{n}I",ptr)) if n else set()
    status,stage = _journal_key(s,tracker,mission)
    results = []
    linked = set()
    ordinary = set()
    for index in range(6):
        try:
            x,y,z,actor,objective,flags = s._unpack("fffIII",gri+0x1EC+24*index)
            if actor == pawn or (objective and objective not in definitions):
                continue
            pos = (x,y,z)
            turnin = not objective and not flags and status==3
            transition = bool(flags&1 and actor and s._class(actor) in ("FastTravelStation","LevelTravelStation"))
            if transition or turnin:
                if not actor or actor in linked or (transition and not stage):
                    continue
                link = _waypoint_link(s,identity,actor,mission,transition)
                if not link:
                    continue
                binding = identity,mission,status,stage,index,actor,objective,flags,link
                if transition:
                    point = _station_diamond(s,origin,stations,actor,pos,objective,definitions,stage,binding)
                    results.append((point,0))
                    linked.add(actor)
                    continue
            elif objective:
                _identity(s,objective,"MissionObjectiveDefinition")
            else:
                continue
            kind = "Punto fisso"
            valid = True
            if actor:
                _alive(s,actor,world)
                name = s._class(actor)
                actor_pos = s._unpack("fff",actor+0x60)
                if pos == (0.,0.,0.):
                    pos = actor_pos
                valid = _vector(actor_pos) and dist(pos,actor_pos) <= 650
                if name == "WillowAIPawn":
                    kind = "Personaggio"
                if "Transition" in name or "Travel" in name or name == "WillowPlayerPawn":
                    valid = False
            if not _vector(pos):
                continue
            landing = _landing(pos,nodes) if valid else ()
            length = round(dist(origin,pos))
            if turnin:
                if valid:
                    title = travel_stations._label(s,mission+0x48,"")
                    label = "Consegna · "+title if title else "Consegna missione"
                    key = sha256(repr(binding).encode()).hexdigest()
                    results.append((Point(key,pos,label,"Consegna",length,bool(landing),"",landing,
                                          turnin_actor=actor),1600))
                    linked.add(actor)
                continue
            key = sha256(repr((identity,mission,stage,index,objective,actor)).encode()).hexdigest()
            point = Point(key,pos,_text(s,objective),kind,length,bool(landing),"",landing,
                          objective=objective)
            if actor and valid:
                ordinary.add((actor,pos))
            if (valid and actor and identity[0][3]==_PRESERVE
                    and s._path(objective)==_EPISODE+".FindHoldingCells"
                    and s._path(actor)==_DYNAMIC+".WillowInteractiveObject"
                    and s._uint(actor+0x30)==578):
                entry = _cells(s,identity,origin,tracker,mission,actor,point)
                if entry is not None:
                    results.append((entry,0))
                    continue
            results.append((point,1600 if valid else 0))
        except _ERRORS:
            continue
    # BL2 can expose the outgoing objective and the turn-in together for one frame.
    # Keep one destination for F7, irrespective of the order of those two slots.
    if linked and ordinary:
        results = [(p,limit) for p,limit in results if (p.turnin_actor,p.position) not in ordinary]
    # Search zones are separate from the six single-coordinate objectives.
    for index in range(4):
        try:
            x,y,z,radius,objective = s._unpack("fffII",gri+0x27C+20*index)
            pos = x,y,z
            if (not objective or objective not in definitions or not _vector(pos)
                    or not 1 <= radius <= 100000):
                continue
            _identity(s,objective,"MissionObjectiveDefinition")
            key = sha256(repr((identity,mission,stage,"area",index,objective,radius)).encode()).hexdigest()
            landing = _landing(pos,nodes)
            if landing and dist(landing,pos)>radius:
                landing = ()
            results.append((Point(key,pos,_text(s,objective),"Zona di ricerca",round(dist(origin,pos)),
                                  bool(landing),"",landing,radius=radius,objective=objective), min(radius,1600)))
        except _ERRORS:
            continue
    _check(s._uint(tracker+0x1DC) == mission and s._uint(gri+0x354) == tracker)
    return tuple(results)


_CARRIER = "Nemico di missione"


def _station_key(identity,st):
    return sha256(repr((identity,st.category,st.key)).encode()).hexdigest()


def _points(s, identity, origin, echoes=None, guest=False, sources=None):
    (_,level,_,_),_,pawn,world,_ = identity
    try:
        nodes = tuple(_nodes(s,world))
    except _ERRORS:
        nodes = ()
    triggers = []
    stations = travel_stations.stations(s,world,level,triggers=triggers)
    try:
        points = list(_mission(s,identity,origin,nodes,stations)) if sources is None else []
    except _ERRORS:
        points = []
    kinds = {"exit":"Uscita a piedi","fast":"Viaggio rapido","ride":"Terminale veicoli",
             "echo":"Registrazione","side":"Missione secondaria","hidden":"Oggetto di missione"}
    local = stations + travel_echo.recordings(s,world,level) if sources is None else sources
    for st in local:
        if echoes is not None and st.category == "echo":
            echoes.append(st.key)
        key = _station_key(identity,st)
        enemy = st.category=="hidden" and st.key[2:3]==("enemy",)
        landing = st.landing
        if st.category in ("ride","echo","side","hidden"):
            # Target a walking anchor near a carrier, never the enemy itself.
            nearby = (pos for pos in nodes if dist(pos[:2],st.position[:2])>=350) if enemy else nodes
            node = _landing(st.position,nearby)
            if node and st.category in ("side","hidden") and (
                    dist(node,st.position)>1600 or abs(node[2]-st.position[2])>300):
                node = ()
            if node and (not landing or dist(node,st.position)<dist(landing,st.position)):
                landing = node
        p = Point(key,st.position,st.label,_CARRIER if enemy else kinds[st.category],round(dist(origin,st.position)),
                  bool(landing),"",landing,st.category)
        points.append((p,1600 if st.category in ("ride","echo","side","hidden") else 0))
    pending = {i:(p.position,limit) for i,(p,limit) in enumerate(points)
               if limit and (not p.landing or dist(p.landing,p.position)>400)}
    if pending:
        height,radius = _size(s,pawn)
        root = identity[0][3].partition(".")[0].removesuffix("_P") + "_"
        # Outdoor areas can belong to a streamed sector, e.g. Sanctuary_Land.
        # Never borrow an anchor from an adjacent map during seamless travel.
        sectors = travel_stations._levels(s,world,level)
        for sector in sorted(sectors,key=lambda p:(p != level,p))[:32]:
            try:
                if sector != level:
                    name = s._path(_identity(s,sector,"Level"))
                    if not name.startswith(root) or not name.endswith(".TheWorld.PersistentLevel"):
                        continue
                arrivals = travel_floor.arrivals(s,world,sector,height,radius,tuple(pending.values()),inset=True)
                for i,arrive in zip(pending,arrivals):
                    p,limit = points[i]
                    if p.kind==_CARRIER and arrive and dist(arrive[:2],p.position[:2])<350:
                        continue
                    if arrive and (not p.landing or dist(arrive,p.position)<dist(p.landing,p.position)):
                        points[i] = replace(p,landing=arrive,allowed=True),limit
            except _ERRORS:
                continue
        _check(travel_stations._levels(s,world,level) == sectors,_LOADING)
    def describe(p):
        if p.reason:
            return p.reason
        if not p.landing:
            return "Nessun punto di arrivo a piedi verificato nelle vicinanze."
        gap = round(dist(p.landing,p.position))
        if p.radius:
            return f"Arrivo a {gap} unità dal centro · Raggio della zona {p.radius}"
        return f"Arrivo a circa {gap} unità dalla destinazione"
    # A positive search limit is assigned only to verified local targets. Never
    # upgrade an invalid actor or a protected transition when the mesh is missing.
    ready = tuple(replace(p,reason=describe(p),probe=bool(limit and _probe_target(p))) for p,limit in points)
    return travel_route.review(s,identity,origin,ready,triggers,_size,alternates=echoes is not None,
                               guest=guest)


def _anchor(s, ref, world=None):
    """A marker may outlive its objective or actor in the same level."""
    try:
        if world:
            _alive(s,ref,world)
            return s._uint(ref+0x20),s._class(ref)
        _identity(s,ref,"MissionObjectiveDefinition")
        return s._uint(ref+0x20)
    except _ERRORS:
        # _mission omits an expired reference. Its disappearance or recovery
        # changes the preview without hiding unrelated stations.
        return None


def _selection(s, identity):
    """Bounded preview state. Neither the player's position nor view angle is a key."""
    _, pc, pawn, world, gri = identity
    vehicle = s._uint(pc+0x190)
    tracker = s._uint(gri+0x354)
    mission = s._uint(_identity(s,tracker,"MissionTracker")+0x1DC) if tracker else 0
    if not mission:
        return vehicle,tracker,0
    _identity(s,mission,"MissionDefinition")
    ptr,n,cap = s._unpack("III",mission+0xE0)
    _check(n <= cap <= 512 and (not n or ptr), _UNAVAILABLE)
    definitions = frozenset(s._unpack(f"{n}I",ptr)) if n else frozenset()
    # ActiveWaypoints and ActiveAreaWaypoints are contiguous. Compare only
    # slots used by the tracked mission. A moving NPC keeps its actor anchor.
    raw = s._read(gri+0x1EC,6*24+4*20)
    markers = tuple((i,objective,_anchor(s,objective),actor,flags,
                     _anchor(s,actor,world) if actor else pos)
                    for i,(pos,actor,objective,flags) in enumerate(struct.iter_unpack("<12sIII",raw[:144]))
                    if objective and objective in definitions and actor != pawn)
    areas = tuple((i,pos,radius,objective,_anchor(s,objective))
                  for i,(pos,radius,objective) in enumerate(struct.iter_unpack("<12sII",raw[144:]))
                  if objective and objective in definitions)
    journal = _journal_key(s,tracker,mission)
    # A recipient may walk while we inspect the floor. Bind the preview to the
    # directive and actor, then re-read its location on every preview and jump.
    links = tuple((i,pos if flags&1 else None,actor,objective,flags,
                   _waypoint_link(s,identity,actor,mission,bool(flags&1)))
                  for i,(pos,actor,objective,flags) in enumerate(struct.iter_unpack("<12sIII",raw[:144]))
                  if actor and actor!=pawn and (flags&1 or (not objective and journal[0]==3)))
    return vehicle,tracker,mission,definitions,markers,areas,journal,links


def _echoes_present(s, echoes):
    """Check only the ECHOs already displayed. Discovery needs a full refresh."""
    try:
        for world,level,pickup,slot,usable,item in echoes:
            if (s._object(slot) != pickup or not travel_echo._visible(s,pickup,world)
                    or s._uint(pickup+0x18C) != usable or s._uint(usable+0x8A8) != item):
                return False
        return True
    except _ERRORS:
        return False


def _guest_state(s,host,guest,origin):
    """Rebuild the sender from the listen server's roster, never from chat text."""
    (stamp,pc,body,world,gri),_ = _world(s,shared=True)
    _check((pc,body,world,stamp[1],gri)==host and not stamp[3].startswith("MenuMap."))
    roster,players,_ = party_gate._roster(s)
    pri,controller,pawn = guest
    _check(roster[:3]==(world,gri,pc) and pri in players and pri!=roster[3])
    _check(s._uint(pri+0xA4)==controller)
    _identity(s,controller,"WillowPlayerController")
    _alive(s,controller,world)
    _check(s._uint(controller+0x194)==pri and s._uint(controller+0x190)==pawn)
    _identity(s,pawn,"WillowPlayerPawn")
    _alive(s,pawn,world)
    _check(s._uint(pawn+0x1B0)==controller and s._uint(pawn+0x3EC)==pri
           and not s._uint(pri+0x3DC)&0x20 and not s._uint(controller+0x15F0))
    for other in players:
        if other!=pri:
            owner = s._uint(other+0xA4)
            _check(owner!=controller and (not owner or s._uint(owner+0x190)!=pawn))
    height = _stationary(s,pawn)
    pos = s._unpack("fff",pawn+0x60)
    _check(_vector(pos) and dist(pos,origin)<100)
    # Keep the host's map and journal, but use the guest's cylinder, route and distance.
    identity = stamp,controller,pawn,world,gri
    slots = tuple(s._uint(actor+0x20) for actor in (*guest,*roster))
    return identity,pos,(roster,players,slots,height,_selection(s,identity))


def _local_route(s,identity,selection):
    """A short recovery or return needs route guards, but not loot, navmesh or ECHO scans."""
    (_,level,_,path),_,_,world,_ = identity
    mission = selection[2]
    if not mission:
        return LocalRoute(())
    levels = travel_stations._levels(s,world,level)
    triggers = []
    travel_stations.stations(s,world,level,triggers=triggers)
    _check(len(triggers)<1024)
    bounds = set()
    if triggers:
        status,stage = selection[6]
        _check(status in (1,3))
        if stage:
            objectives = set(travel_stations._pointers(s,stage+0x3C,512))
            _check(len(objectives)<=32 and objectives<=selection[3])
            sectors = set(travel_route._sectors(s,world,level,path))
            uncertain = set()
            events = travel_route._crossings(s,world,sectors,triggers,mission,stage,objectives,uncertain)
            bounds.update(event[-1] for event in events)
            _check(not uncertain and len(bounds)<=64)
    _check(levels==travel_stations._levels(s,world,level))
    return LocalRoute(tuple(sorted(bounds)))


def _offers(s,host,category):
    _check(category in ("side","hidden"))
    if category=="side":
        rows = mission_map.travel_sources(s,host[:3],side_only=True)
    else:
        rows = mission_map.travel_sources(s,host[:3],enemies=True)
    _check(type(rows) is tuple and len(rows)<=64)
    return tuple(st for st in rows if st.category==category)


def guest_points(steam,host,guest,origin,*,local=False,sources=False):
    """Resolve a verified guest's current destinations in one read-only worker session."""
    try:
        pid,folder = steam["pid"],steam["folder"]
        _check(steam.get("role")=="host" and steam.get("status")=="running"
               and steam.get("build")=="9218157" and type(pid) is int and pid>0 and folder)
        _check(type(host) is tuple and len(host)==5 and type(guest) is tuple and len(guest)==3
               and all(type(n) is int and 0x10000<=n<2**32 and not n%4 for n in host+guest)
               and len(set(host+guest))==8)
        _check(type(origin) is tuple and len(origin)==3
               and all(type(n) in (int,float) for n in origin) and _vector(origin))
        with live._session(folder) as s:
            _check(s.pid==pid)
            identity,pos,state = _guest_state(s,host,guest,origin)
            echoes = []
            _check(not (local and sources))
            offers = None
            if sources:
                # Only scan for mission givers on a dedicated request. Never accept an offer.
                offers = _offers(s,host,sources)
            if local:
                points = _local_route(s,identity,state[-1])
            elif offers==():
                points = ()
            else:
                points = _points(s,identity,pos,echoes,True,offers)
            if offers:
                current_offers = _offers(s,host,sources)
                if sources=="side":
                    # The NPC can turn or pace while we check the floor. Bind
                    # by source identity, never by list order. Keep the tested
                    # anchor and check its limits against the latest icon.
                    stable = mission_map.stable_side(offers,current_offers)
                    by_key = {_station_key(identity,st):st for st in stable}
                    points = tuple(replace(p,position=st.position,distance=round(dist(pos,st.position)),
                                           side_npc=mission_map.side_npc(st))
                                   for p in points if (st:=by_key.get(p.key)) is not None)
                elif offers!=current_offers and sources=="hidden":
                    # A moving carrier must not invalidate a different, stationary drop.
                    stable = {st for st in offers if st in current_offers}
                    _check(stable)
                    keys = {_station_key(identity,st) for st in stable}
                    points = tuple(p for p in points if p.key in keys)
                else:
                    _check(offers==current_offers)
            current,observed,final = _guest_state(s,host,guest,origin)
            _check(s.pid==pid==steam["pid"] and steam["folder"]==folder
                   and steam.get("role")=="host" and steam.get("status")=="running"
                   and steam.get("build")=="9218157" and current==identity and final==state
                   and dist(observed,pos)<100 and _echoes_present(s,echoes))
            if local:
                return points
            return tuple(p for p in points if step_candidate(p) or probe_candidate(p) or
                         (type(p) is Point and p.step is False and p.allowed is True and not p.probe and p.kind!=_TANNIS
                          and not p.notice and _vector(p.position) and _vector(p.landing)
                          and (p.category not in ("side","hidden") or (sources and p.alternate is True
                               and _barriers_valid(p) and dist(p.position,p.landing)<=1600
                               and abs(p.position[2]-p.landing[2])<=300))))
    except _ERRORS:
        raise PatchError(_STALE) from None


def _relocate(s, identity, destination):
    """One position vector, only for this same local pawn, at rest."""
    _check(s._put and _vector(destination))
    pawn = identity[2]
    _stationary(s,pawn)
    key, pos = _world(s,shared=True)
    _check(key == identity)
    address = pawn+0x60
    raw = struct.pack("<fff",*destination)
    _check(live.authority(s) == identity[1:4],_STALE)
    _check(s._read(address,12) == struct.pack("<fff",*pos))
    written = ct.c_size_t()
    _check(s._put(s.handle,address,raw,12,ct.byref(written)) and written.value == 12,
           "Posizione non confermata. Controlla il personaggio.")
    try:
        current, observed = _world(s,shared=True)
        _check(current == identity and dist(observed,destination) < 150)
    except _ERRORS:
        raise _Unconfirmed(pos) from None
    return pos


class Navigator:
    def __init__(self):
        self._return = None
        self._preview = None
        self._lock = RLock()

    def inspect(self, steam):
        """A manual refresh always rebuilds destinations, distances and arrivals."""
        return self._view(steam, reuse=False)

    def watch(self, steam):
        """Read-only polling. Never use the cached preview to authorize a jump."""
        return self._view(steam, reuse=True)

    def _view(self, steam, reuse):
        with self._lock:
            previous, self._preview = self._preview, None
            if not steam.get("pid"):
                self._return = None
                return View("Avvia una partita in singolo o da host.")
            if steam.get("role") == "guest":
                self._return = None
                return View("Solo l’host può teletrasportare il proprio personaggio.")
            try:
                _check(steam.get("folder") and steam.get("build","9218157") == "9218157")
                with live._session(steam["folder"]) as s:
                    _check(s.pid == steam["pid"])
                    identity, origin = _world(s,preview=True,shared=True)
                    if self._return and self._return[0] != identity:
                        self._return = None
                    selection = _selection(s,identity)
                    key = steam["folder"],identity,selection
                    # The same diamond can remain active after crossing a trigger.
                    if (reuse and previous and previous[0] == key
                            and not any(p.kind==_TANNIS or p.notice or p.turnin_actor for p in previous[2].points)
                            and _echoes_present(s,previous[1])):
                        self._preview = previous
                        return previous[2]
                    echoes = []
                    points = _points(s,identity,origin,echoes)
                    _check(_world(s,preview=True,shared=True)[0] == identity and _selection(s,identity) == selection)
                    text = "Scegli una destinazione dall’elenco." if points else _UNAVAILABLE
                    if selection[0] not in (0,identity[2]):
                        text = "Scendi dal veicolo e fermati per usare il teletrasporto."
                        view = View(text,origin,tuple(replace(p,allowed=False,reason=text) for p in points))
                    else:
                        view = View(text,origin,points,self._return is not None)
                    self._preview = key,tuple(echoes),view
                    return view
            except _ERRORS as exc:
                self._preview = None
                return View(str(exc) if isinstance(exc, PatchError) else _FOOT)

    def move(self, steam, selection):
        with self._lock:
            self._preview = None
            _check(steam.get("role","solo") in ("solo","host"),"Gioca in singolo o come host.")
            _check(steam.get("pid") and steam.get("folder") and steam.get("build")=="9218157")
            with live._session(steam["folder"]) as s:
                _check(s.pid == steam["pid"])
                identity, origin = _world(s,shared=True)
                _stationary(s,identity[2])
                if selection is None:
                    _check(self._return and self._return[0] == identity,
                           "Punto di ritorno non disponibile in questa partita.")
                    dest = self._return[1]
                else:
                    _check(type(selection) is Point and selection.allowed)
                    options = _points(s,identity,origin)
                    match = next((p for p in options if p.key == selection.key),None)
                    _check(match and match.allowed and dist(match.position,selection.position) < 150
                           and match.landing == selection.landing)
                    dest = match.landing
                _check(_vector(dest))
            with live._session(steam["folder"],change=True) as s:
                _check(s.pid == steam["pid"] and _world(s,shared=True)[0] == identity)
                if selection is not None:
                    _check(any(p.key == selection.key and p.allowed and p.landing == dest
                               and dist(p.position, selection.position) < 150
                               for p in _points(s,identity,origin)))
                self._step(s,identity,dest,returning=selection is None)
            return "Posizione riletta. Controlla il punto di arrivo nel gioco."

    def _step(self,s,identity,dest,*,returning=False):
        """Shared final step for a verified destination with a single return slot."""
        self._preview = None
        try:
            pos = _relocate(s,identity,dest)
        except _Unconfirmed as exc:
            if not returning:
                self._return = (identity,exc.origin)
            raise
        self._return = None if returning else (identity,pos)
