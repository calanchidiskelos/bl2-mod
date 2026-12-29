"""Read BL2's existing offers and dropped mission starters. No UI interaction."""
from collections import Counter
from dataclasses import dataclass
from math import dist, isfinite
import struct

from deathtrap import PatchError
import den_scale
from mission_offer import _identity, _name, journal
import mob_observer
import solo_bl2 as live
import travel_echo
from travel_stations import Station, _levels, _position


_ICON = struct.Struct("<IIfffII")
_DIRECTOR = struct.Struct("<II")
_BLOCK = struct.Struct("<I12x")
_DIRECTIVE = struct.Struct("<II4x")
_POOL = struct.Struct("<IfIIf")
_DROP = struct.Struct("<IIfIIfI")
_CERTAIN = (1.,0,0,1.)
_ERRORS = (OSError, ValueError, LookupError, TypeError, RuntimeError, OverflowError,
           AttributeError, struct.error)


@dataclass(frozen=True)
class Marker:
    level: int
    source: int
    mission: int
    title: str
    position: tuple
    more: bool


def _check(ok):
    if not ok:
        raise PatchError("Indicatori delle missioni non verificabili.")


def _rows(s, address, record, limit):
    ptr,n,cap = header = s._unpack("III",address)
    _check(0 <= n <= cap <= limit and (not cap or (ptr and ptr % 4 == 0)))
    raw = s._read(ptr,n*record.size) if n else b""
    _check(len(raw) == n*record.size and header == s._unpack("III",address))
    return tuple(record.iter_unpack(raw))


def _context(s, player):
    _check(live.authority(s) == player and len(player) == 3 and all(player))
    world = player[2]
    level = _identity(s,s._uint(world+0x420),"Level")
    path = s._path(level)
    _check(not s._uint(world+0x418) and not path.startswith("Loader.")
           and path.endswith(".TheWorld.PersistentLevel"))
    gri = _identity(s,s._uint(world+0x36C),"WillowGameReplicationInfo")
    tracker = _identity(s,s._uint(gri+0x354),"MissionTracker")
    _check(s._uint(tracker+0x31C) & 7 == 1 and not s._uint(tracker+0x32C))
    return level,s._uint(level+0x20),path,gri,tracker


def _source(s, actor, world, levels, mission, *, travel=False):
    kind = s._class(actor)
    if kind == "WillowAIPawn":
        board,offset = 0,0x11A4
    elif kind == "WillowInteractiveObject":
        board = _identity(s,s._uint(actor+0x1EC),"InteractiveObjectDefinition")
        _check(travel or "bountyboard" in s._name(board).casefold())
        offset = 0x2F4
    else:
        return None
    _identity(s,actor,kind)
    sector = s._uint(actor+0x28)
    _check(sector in levels and s._uint(actor+0xE0) == world and not s._uint(actor+0xB8) & 0x14)
    directives = _identity(s,s._uint(actor+offset),"MissionDirectivesDefinition")
    rows = _rows(s,directives+0x3C,_DIRECTIVE,512)
    matches = [flags for ref,flags in rows if ref == mission]
    if len(matches) != 1 or not matches[0] & 1:
        return None
    return s._uint(actor+0x20),sector,board,directives,matches[0]


def _rules(s, world, tracker):
    blocked = {ref for ref, in _rows(s,tracker+0x320,_BLOCK,8192)}
    return blocked,journal(s,world)


def _eligible(s, mission, rules):
    blocked,book = rules
    if not mission or mission in blocked or book.get(mission)!=(0,1):
        return False
    _identity(s,mission,"MissionDefinition")
    # Plot, global mission blocker and game-stage locked.
    return not s._uint(mission+0xA4) & (1 | 4 | 0x20)


def _snapshot(s, player, context, *, travel_rules=None):
    level,_,_,_,tracker = context
    world = player[2]
    raw = s._read(tracker+0x340,14*_ICON.size)
    _check(len(raw) == 14*_ICON.size)
    icons = tuple(_ICON.iter_unpack(raw))
    counts = Counter((actor,mission) for actor,_,_,_,_,mission,_ in icons if actor and mission)
    starts = [(actor,interface,(x,y,z),mission,bool(flags & 1))
              for actor,interface,x,y,z,mission,flags in icons
              if actor and interface and mission and flags & 6 == 2 and counts[actor,mission] == 1]
    if not starts:
        return ()
    rules = travel_rules if travel_rules is not None else _rules(s,world,tracker)
    directors = _rows(s,tracker+0x1EC,_DIRECTOR,4096)
    registrations = Counter(actor for actor,_ in directors)
    levels = _levels(s,world,level)
    found = []
    for actor,interface,pos,mission,more in starts:
        if (registrations[actor] != 1 or (actor,interface) not in directors
                or not any(pos) or not all(isfinite(v) and abs(v) < 1_000_000 for v in pos)):
            continue
        try:
            if not _eligible(s,mission,rules):
                continue
            source = _source(s,actor,world,levels,mission,travel=travel_rules is not None)
            if source:
                marker = Marker(level,actor,mission,_name(s,mission),pos,more)
                found.append((marker,interface,s._uint(mission+0x20),source))
        except _ERRORS:
            # A stale director does not identify a valid offer.
            continue
    return tuple(found)


def available(s, player):
    """Return only stable, currently offered side missions visible on this map.

    The more flag belongs to the icon. It never authorizes inferring extra
    missions from a director's full list of possible assignments.
    """
    try:
        context = _context(s,player)
        first = _snapshot(s,player,context)
        if not first or _context(s,player) != context:
            return ()
        if _snapshot(s,player,context) != first or _context(s,player) != context:
            return ()
        return tuple(entry[0] for entry in first)
    except _ERRORS:
        return ()


def _directive(s, item, rules):
    _identity(s,item,"MissionItemDefinition")
    # bUniqueMissionDirector, never bUpdateMissionObjectiveWhenUsed.
    if s._uint(item+0x248) & 0xA != 0x8:
        return None
    mission = s._uint(item+0x250)
    return mission if _eligible(s,mission,rules) else None


def _starter(s, pickup, world, level, rules):
    # Only a mission item that is itself a director can start a quest.
    if not pickup or s._uint(pickup+0x224) & 0xC0 != 0xC0:
        return None
    _identity(s,pickup,"WillowPickup")
    if not travel_echo._visible(s,pickup,world):
        return None
    usable = _identity(s,s._uint(pickup+0x18C),"WillowMissionItem")
    if s._uint(usable+0xE0)!=world or s._uint(usable+0xB8)&0x10:
        return None
    item = s._uint(usable+0x8A8)
    mission = _directive(s,item,rules)
    if not mission:
        return None
    pos = _position(s,pickup)
    if not pos:
        return None
    key = (world,level,pickup,s._uint(pickup+0x20),usable,s._uint(usable+0x20),
           item,s._uint(item+0x20),mission,s._uint(mission+0x20))
    return mission,Station(key,pos,_name(s,mission),"hidden",())


def _ground(s, world, level, rules):
    # Reuse ECHO's validated WillowGlobals slot and the current pickup array.
    # A pickup can vanish while reading; never carry it into another map.
    owner = travel_echo._owner(s,world,level)
    if not owner:
        return ()
    obj,index = travel_echo._globals(s,world,owner)
    if not obj:
        return ()
    ptr,n,cap = header = s._unpack("III",obj+0x184)
    if not ptr or ptr%4 or not 1<=n<=cap<=4096:
        return ()
    pickups = s._unpack(f"{n}I",ptr)
    found = []
    for pickup in dict.fromkeys(pickups):
        try:
            entry = _starter(s,pickup,world,level,rules)
            if entry:
                found.append(entry)
        except _ERRORS:
            continue
    if (not found or s._unpack("III",obj+0x184)!=header or s._unpack(f"{n}I",ptr)!=pickups
            or not travel_echo._valid_global(s,obj,index,owner) or travel_echo._owner(s,world,level)!=owner):
        return ()
    return tuple(sorted(found,key=lambda row:row[1].key))


def _death_item(s, pool, rules):
    """A single unconditional death entry, never a nested or weighted draw."""
    _identity(s,pool,"ItemPoolDefinition")
    if (s._uint(pool+0x54)!=1 or s._unpack("fIIf",pool+0x5C)!=_CERTAIN
            or s._uint(pool+0x6C) or s._uint(pool+0x70)):  # Min/max game stage requirements
        return None
    rows = _rows(s,pool+0x50,_DROP,64)
    if len(rows)!=1 or rows[0][0] or rows[0][2:6]!=_CERTAIN or not rows[0][6]&1:
        return None
    balance = _identity(s,rows[0][1],"InventoryBalanceDefinition")
    item = s._uint(balance+0x44)
    mission = _directive(s,item,rules)
    if mission:
        chain = tuple(v for ref in (pool,balance,item,mission) for v in (ref,s._uint(ref+0x20)))
        return mission,chain
    return None


def _carrier(s, pawn, player, level, rules, pools):
    world = player[2]
    if (s._uint(pawn+0xB8)&0x08000014 or s._uint(pawn+0x1C8)&0x81000000
            or s._read(pawn+0x9C,1)!=b"\x01" or s._unpack("fff",pawn+0x104)!=(0.,0.,0.)):
        return ()
    controller = _identity(s,s._uint(pawn+0x1B0),"WillowMind")
    if s._uint(controller+0xE0)!=world or s._uint(controller+0xB8)&0x08000010:
        return ()
    links = []
    for row in _rows(s,pawn+0xA1C,_POOL,64):
        pool = row[0]
        if not pool or row[1:]!=_CERTAIN:
            continue
        if pool not in pools:
            if len(pools)>=96:
                return ()
            pools[pool] = None
            try:
                pools[pool] = _death_item(s,pool,rules)
            except _ERRORS:
                continue
        if pools[pool]:
            links.append(pools[pool])
    if len(links)!=1 or not (getattr(s,"_bl2_types",None) or getattr(s,"_class_hints",{}).get("types")):
        return ()
    # Only a confirmed hostile may advertise a destination. Reuse the den
    # checks after finding the direct link, without discovering all actors.
    fields = den_scale._Fields(s)
    offset = fields.at("Pawn","Allegiance")
    den_scale._hostile(fields,s._uint(pawn+offset),s._uint(player[1]+offset))
    pos = _position(s,pawn)
    if not pos:
        return ()
    mission,chain = links[0]
    key = (world,level,"enemy",pawn,s._uint(pawn+0x20),controller,s._uint(controller+0x20),*chain)
    return ((mission,Station(key,pos,"Enemy - "+_name(s,mission),"hidden",())),)


def _actors(s, world):
    # The public host's PawnList can omit all AI. Its controller list includes
    # the active minds. Never follow NextController through an unknown class.
    first = controller = s._uint(world+0x3B4)
    seen,actors = set(),[]
    while controller:
        _check(len(seen)<128 and controller not in seen)
        seen.add(controller)
        kind = mob_observer._kind(s,controller)
        _check(kind in ("WillowMind","WillowPlayerController"))
        _check(s._uint(controller+0xE0)==world)
        if kind=="WillowMind":
            pawn = s._uint(controller+0x190)
            if pawn:
                actors.append((controller,pawn))
        controller = s._uint(controller+0x19C)
    _check(s._uint(world+0x3B4)==first)
    return actors


def _enemies(s, player, level, rules):
    pools,found = {},[]
    world = player[2]
    actors = _actors(s,world)
    if not actors:
        return ()
    levels = _levels(s,world,level)
    for controller,pawn in actors:
        try:
            if (mob_observer._kind(s,pawn)=="WillowAIPawn" and s._uint(pawn+0xE0)==world
                    and s._uint(pawn+0x28) in levels and s._uint(pawn+0x1B0)==controller):
                found.extend(_carrier(s,pawn,player,level,rules,pools))
        except _ERRORS:
            continue
    return found


def _side_position(pos):
    return (type(pos) is tuple and len(pos)==3
            and all(type(v) in (float,int) and abs(v)<1_000_000 for v in pos) and any(pos))


def side_near(a,b):
    """Bound one NPC marker's drift, including the floor it occupies."""
    return (_side_position(a) and _side_position(b) and abs(a[2]-b[2])<=48 and dist(a,b)<=96)


def _side_offer(st):
    # Key from _source and _snapshot: world, level, actor, actor index,
    # mission, mission index, interface, sector, board, directives, flags.
    return (type(st) is Station and st.category=="side" and st.landing==()
            and type(st.key) is tuple and len(st.key)==11
            and all(type(v) is int and 0<=v<2**32 for v in st.key)
            and all(st.key[i] for i in (0,1,2,4,6,7,9)) and bool(st.key[10]&1)
            and type(st.label) is str and 0<len(st.label)<=90 and st.label.isprintable()
            and _side_position(st.position))


def side_npc(st):
    """Only a verified WillowAIPawn has no interactive object definition."""
    return _side_offer(st) and st.key[8]==0


def _unique_side(rows):
    result = {}
    if type(rows) is tuple and len(rows)<=14:
        for st in rows:
            if _side_offer(st):
                # Two directors advertising the same mission are ambiguous.
                mission = st.key[4]
                result[mission] = None if mission in result else st
    return result


def stable_side(first,second):
    """Keep only independently reverified offers in the latest snapshot's order."""
    before = _unique_side(first)
    stable = []
    for mission,current in _unique_side(second).items():
        previous = before.get(mission)
        if (not previous or not current or previous.key!=current.key
                or previous.label!=current.label):
            continue
        old,new = previous.position,current.position
        if old==new or (side_npc(current) and side_near(old,new)):
            stable.append(current)
    return tuple(stable)


def _destinations(s, player, context, enemies, *, side_only=False):
    world,level = player[2],context[0]
    rules = _rules(s,world,context[-1])
    sides = []
    for marker,interface,slot,source in _snapshot(s,player,context,travel_rules=rules):
        key = (world,level,marker.source,source[0],marker.mission,slot,interface,*source[1:])
        sides.append(Station(key,marker.position,marker.title,"side",()))
    if side_only:
        return tuple(sides)
    result = {}
    for st in sides:
        result.setdefault(st.key[4],st)
    try:
        for mission,station in _ground(s,world,level,rules):
            result.setdefault(mission,station)
    except _ERRORS:
        # Missing pickup metadata cannot invalidate an independent map icon.
        pass
    if enemies:
        try:
            for mission,station in _enemies(s,player,level,rules):
                result.setdefault(mission,station)
        except _ERRORS:
            pass
    return tuple(result.values())


def travel_sources(s, player, *, enemies=False, side_only=False):
    """Travel-only offers. Never feed non-board objects or drops to auto-accept."""
    try:
        context = _context(s,player)
        first = _destinations(s,player,context,enemies,side_only=side_only)
        if not first or _context(s,player)!=context:
            return ()
        second = _destinations(s,player,context,enemies,side_only=side_only)
        if _context(s,player)!=context:
            return ()
        if side_only:
            return stable_side(first,second)
        if first==second:
            return first
        if enemies:
            # A moving or disappearing carrier must not hide other verified
            # drops. Require the entire actor, position and source chain twice.
            stable = set(second)
            return tuple(st for st in first if st in stable)
    except _ERRORS:
        pass
    return ()
