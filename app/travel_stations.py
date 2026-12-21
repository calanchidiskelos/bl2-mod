"""Read-only local station markers and existing pedestrian arrival points."""
from collections import Counter
from dataclasses import dataclass, replace
from math import dist

import solo_bl2 as live


_ERRORS = live._ERRORS + (LookupError, TypeError, RuntimeError)
_KINDS = {"LevelTravelStation": "exit", "FastTravelStation": "fast",
          "VehicleSpawnStationTerminal": "ride"}


@dataclass(frozen=True)
class Station:
    key: tuple
    position: tuple
    label: str
    category: str
    landing: tuple


def _pointers(s, address, limit):
    ptr, count, cap = s._unpack("III", address)
    if not ptr or not 1 <= count <= cap <= limit:
        return ()
    try:
        return s._unpack(f"{count}I", ptr)
    except _ERRORS:
        # A failed bulk read need not discard the other loaded actors.
        values = []
        for i in range(count):
            try:
                values.append(s._uint(ptr+4*i))
            except _ERRORS:
                values.append(0)
        return values


def _levels(s, world, level):
    result = {level}
    try:
        streams = _pointers(s, world+0x314, 512)
    except _ERRORS:
        streams = ()
    for stream in streams:
        try:
            loaded = stream and s._uint(stream+0x44)
            if loaded and s._class(loaded) == "Level":
                result.add(loaded)
        except _ERRORS:
            continue
    return result


def _actor(s, actor, world, levels):
    return (actor and s._uint(actor+0x28) in levels and s._uint(actor+0xE0) == world
            and not s._uint(actor+0xB8) & 0x10 and s._object(s._uint(actor+0x20)) == actor)


def _position(s, actor):
    pos = s._unpack("fff", actor+0x60)
    return pos if len(pos) == 3 and any(pos) and all(abs(x) < 1_000_000 for x in pos) else ()


def _label(s, address, fallback):
    try:
        ptr, size, cap = s._unpack("III", address)
        if ptr and 1 < size <= cap <= 512:
            name = s._read(ptr, size*2).decode("utf-16le").rstrip(chr(0)).strip()
            if name and name.isprintable():
                return name[:80]
    except _ERRORS:
        pass
    return fallback


def _arrival(s, terminal, world, levels, position):
    dest = s._uint(terminal+0x3BC)
    if not (dest and s._class(dest) == "StationTeleporterDestination"
            and _actor(s,dest,world,levels) and s._uint(dest+0x198) & 1):
        return ()
    candidates = []
    for obj in _pointers(s, dest+0x188, 32):
        try:
            if (not obj or s._class(obj) != "StationTeleporterExitPoint"
                    or not _actor(s,obj,world,levels)):
                continue
            pos = _position(s, obj)
            if pos and abs(pos[2]-position[2]) <= 300:
                length = dist(pos,position)
                if 100 <= length <= 700:
                    candidates.append((length,pos))
        except _ERRORS:
            continue
    return min(candidates)[1] if candidates else ()


def _station(s, actor, level, world, levels, category):
    # Auxiliary destinations are normally hidden. Only the terminal must be visible.
    if not _actor(s,actor,world,{level}) or s._uint(actor+0xB8) & 0x4:
        return None
    position = _position(s,actor)
    if not position:
        return None
    key = (world,level,actor,s._uint(actor+0x20))
    if category == "ride":
        return Station(key,position,"Catch-A-Ride",category,())
    definition = s._uint(actor+0x424)
    kind = "LevelTravelStationDefinition" if category == "exit" else "FastTravelStationDefinition"
    if not definition or s._class(definition) != kind:
        return None
    key += (definition,)
    if category == "exit":
        target = s._uint(definition+0x78)
        if not target or s._class(target) != kind:
            return None
        key += (target,)
        name = _label(s,target+0x7C,"Uscita")
    else:
        name = _label(s,definition+0x84,"") or _label(s,definition+0x78,"Viaggio rapido")
    try:
        landing = _arrival(s,actor,world,levels,position)
    except _ERRORS:
        landing = ()
    return Station(key,position,name,category,landing)


def stations(s, world, level, *, triggers=None):
    """Share the loaded actor walk with the mission check. No game calls or writes."""
    try:
        if not world or not level or s._uint(world+0x420) != level or s._class(level) != "Level":
            return ()
        levels = _levels(s,world,level)
    except _ERRORS:
        return ()
    found = {}
    foot_points = set()
    remaining = 65536
    for current in sorted(levels, key=lambda item: (item != level,item)):
        if not remaining:
            break
        try:
            actors = _pointers(s,current+0x3C,65536)
        except _ERRORS:
            continue
        for actor in actors[:remaining]:
            if not actor or actor in found:
                continue
            try:
                cls = s._class(actor)
                if (triggers is not None and len(triggers)<1024
                        and cls in ("TriggerVolume","WillowTrigger","Trigger","WillowWaypoint")):
                    triggers.append((current,actor))
                    continue
                if (cls == "ResurrectTravelStation" and _actor(s,actor,world,{current})
                        and not s._uint(actor+0xB8) & 4):
                    pos = _position(s,actor)
                    if pos:
                        foot = _arrival(s,actor,world,levels,pos)
                        if foot:
                            foot_points.add(foot)
                    continue
                category = _KINDS.get(cls)
                if category:
                    point = _station(s,actor,current,world,levels,category)
                    if point:
                        found[actor] = point
            except _ERRORS:
                continue
        remaining = max(0,remaining-len(actors))
    try:
        if s._uint(world+0x420) != level:
            return ()
    except _ERRORS:
        return ()
    ordered = sorted(found.values(), key=lambda p: (p.category,p.label.casefold(),p.position,p.key))
    totals = Counter((p.category,p.label) for p in ordered)
    counters = Counter()
    result = []
    for point in ordered:
        if point.category == "ride":
            # A nearby New-U has an actual pedestrian exit. The terminal or a
            # vehicle platform by itself is never treated as walkable ground.
            close = [(dist(p,point.position),p) for p in foot_points
                     if abs(p[2]-point.position[2]) <= 300 and 130 <= dist(p,point.position) <= 1600]
            if close:
                point = replace(point,landing=min(close)[1])
        group = (point.category,point.label)
        if totals[group] > 1:
            counters[group] += 1
            point = replace(point,label=f"{point.label} · {counters[group]}")
        result.append(point)
    return tuple(result)
