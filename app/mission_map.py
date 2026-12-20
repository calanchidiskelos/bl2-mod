"""Read BL2's existing exclamation marks. No interaction with the mission UI."""
from collections import Counter
from dataclasses import dataclass
from math import isfinite
import struct

from deathtrap import PatchError
from mission_offer import _identity, _name, journal
import solo_bl2 as live
from travel_stations import _levels


_ICON = struct.Struct("<IIfffII")
_DIRECTOR = struct.Struct("<II")
_BLOCK = struct.Struct("<I12x")
_DIRECTIVE = struct.Struct("<II4x")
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


def _source(s, actor, world, levels, mission):
    kind = s._class(actor)
    if kind == "WillowAIPawn":
        board,offset = 0,0x11A4
    elif kind == "WillowInteractiveObject":
        board = _identity(s,s._uint(actor+0x1EC),"InteractiveObjectDefinition")
        _check("bountyboard" in s._name(board).casefold())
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


def _snapshot(s, player, context):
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
    blocked = {ref for ref, in _rows(s,tracker+0x320,_BLOCK,8192)}
    directors = _rows(s,tracker+0x1EC,_DIRECTOR,4096)
    registrations = Counter(actor for actor,_ in directors)
    book = journal(s,world)
    levels = _levels(s,world,level)
    found = []
    for actor,interface,pos,mission,more in starts:
        if (mission in blocked or book.get(mission) != (0,1)
                or registrations[actor] != 1 or (actor,interface) not in directors
                or not any(pos) or not all(isfinite(v) and abs(v) < 1_000_000 for v in pos)):
            continue
        try:
            _identity(s,mission,"MissionDefinition")
            # Plot, global mission blocker and game-stage locked.
            if s._uint(mission+0xA4) & (1 | 4 | 0x20):
                continue
            source = _source(s,actor,world,levels,mission)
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
