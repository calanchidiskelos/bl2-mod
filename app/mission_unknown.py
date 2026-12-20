"""Informational view of undiscovered entries in the open BL2 mission log."""
from dataclasses import dataclass
import struct

from mission_offer import _check, _identity, _name, journal
import solo_bl2 as live


_ERRORS = live._ERRORS + (LookupError, TypeError, RuntimeError)
_MISSION = struct.Struct("<IB3xI")
_ENTRY = struct.Struct("<6I16xI")
_SORTED = struct.Struct("<4I")
_STRING = struct.Struct("<3I")


@dataclass(frozen=True)
class Unknown:
    mission: int
    title: str
    area: str


def _screen(s, player):
    pc,_,world = player
    _check(live.authority(s) == player and all(player) and not s._uint(world+0x418))
    show = bool(s._uint(pc+0xAB4) & 0x4000000)
    manager = _identity(s,s._uint(pc+0x11C8),"WillowGFxUIManager")
    ptr,n,cap = s._unpack("III",manager+0x58)
    _check(ptr and n == 1 and cap <= 128 and n <= cap)
    movie = _identity(s,s._uint(ptr),"StatusMenuExGFxMovie")
    _check(s._uint(movie+0x260) == pc and s._uint(movie+0xC8) & 0x61 == 0x61)
    sort,tab = s._read(movie+0x628,2)
    _check(tab == 1 and sort < 4)  # CS_MissionLog, not a cached list in another tab.
    lst = _identity(s,s._uint(movie+0x760),"GFxTextListContainer")
    _check(s._uint(lst+0x6C) == movie)
    world_view = bool(s._uint(movie+0x624) & 1)
    return manager,movie,lst,sort,world_view,s._uint(world+0x420),show


def _rows(s, address, record):
    ptr,count,cap = header = s._unpack("III",address)
    _check(0 <= count <= cap <= 8192 and (not cap or (ptr and ptr % 4 == 0)))
    raw = s._read(ptr,count*record.size) if count else b""
    _check(len(raw) == count*record.size and header == s._unpack("III",address))
    return tuple(record.iter_unpack(raw))


def _text(s, header):
    ptr,n,cap = header
    if not ptr or not 1 < n <= cap <= 512:
        return ""
    value = s._read(ptr,n*2).decode("utf-16le").rstrip(chr(0)).strip()
    return value[:90] if value.isprintable() else ""


def _station(s, mission):
    station = s._uint(mission+0x9C)
    if station:
        kind = s._class(station)
        if kind in {"FastTravelStationDefinition","LevelTravelStationDefinition","TravelStationDefinition"}:
            _identity(s,station,kind)
            offsets = {"FastTravelStationDefinition": (0x5C,0x78),
                       "LevelTravelStationDefinition": (0x5C,0x7C)}
            for offset in offsets.get(kind,(0x5C,)):
                label = _text(s,s._unpack("III",station+offset))
                if label:
                    return label
    return ""


def _snapshot(s, player):
    context = _screen(s,player)
    _,movie,lst,sort,world_view,_,show = context
    if not show:
        return context,()
    missions = _rows(s,movie+(0x618 if world_view else 0x608),_MISSION)
    entries = _rows(s,lst+0x3C,_ENTRY)
    categories = _rows(s,lst+0x48,_STRING)
    order = _rows(s,lst+0x54,_SORTED)
    book = journal(s,player[2])
    # BL2 can append undiscovered rows to the visible list without putting
    # them in either started-mission array. Never enumerate the book as a list.
    refs = [m for m,_,_ in missions if m]
    _check(len(set(refs)) == len(refs))
    candidates = {m for m,status,flags in missions if m and not status and not flags & 3
                  and book.get(m) == (0,1)}
    extra = {entry[-1] for entry in entries if entry[-1] and book.get(entry[-1]) == (0,1)
             and _text(s,entry[3:6]).casefold() == "undiscovered"}
    extra.difference_update(refs)
    if extra:
        other = _rows(s,movie+(0x608 if world_view else 0x618),_MISSION)
        extra.difference_update(m for m,_,_ in other)
        candidates.update(extra)
    seen,found = set(),[]
    if candidates:
        _check(entries and order)
        for _,index,category,data in order:
            _check(index < len(entries))
            entry = entries[index]
            direct = entry[-1]
            _check(not data or not direct or data == direct)
            mission = direct or data
            if mission not in candidates:
                continue
            if mission in extra and (not direct or data != direct
                                     or _text(s,entry[3:6]).casefold() != "undiscovered"):
                continue
            _check(mission not in seen)
            seen.add(mission)
            _identity(s,mission,"MissionDefinition")
            if s._uint(mission+0xA4) & 1:
                continue
            icon = _text(s,entry[3:6]).casefold()
            if icon.startswith(("inprogress","complete","readytoturnin","failed")):
                continue
            try:
                title = _name(s,mission)
            except _ERRORS:
                title = _text(s,entry[:3])
            _check(title)
            area = _text(s,categories[category]) if sort == 0 and category < len(categories) else ""
            found.append(Unknown(mission,title,area or _station(s,mission)))
    _check(_screen(s,player) == context)
    return context,missions,entries,categories,order,tuple(found)


def read(s, player):
    """None means that no stable, visible journal is available. Never sends input."""
    try:
        first = _snapshot(s,player)
        return first[-1] if _snapshot(s,player) == first else None
    except _ERRORS:
        return None
