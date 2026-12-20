"""Discover visible, collectible ECHO recordings in the current BL2 level."""
from collections import Counter

import bl2_objects
import solo_bl2 as live
from travel_stations import Station


_ERRORS = live._ERRORS + (LookupError, TypeError, RuntimeError)
_LOST = "GD_LevelEchoChallenges.ItemDefs.ID_LevelEchoChallenge"
_NEWS = "GD_Z3_ThisJustInData.ItemDefs.ID_NewsECHO"
_GLOBALS = "Loader.TheWorld.WillowGlobals"
_cached = None


def _owner(s, world, level):
    if not world or not level or s._uint(world+0x420) != level or s._uint(world+0x418):
        return 0
    outer = s._uint(world+0x28)
    return outer and s._uint(outer+0x28)


def _valid_global(s, obj, index, owner):
    return (obj and s._object(index) == obj and s._uint(obj+0x20) == index
            and s._class(obj) == "WillowGlobals" and s._uint(obj+0x28) == owner
            and s._path(obj) == _GLOBALS)


def _globals(s, world, owner):
    # Cache only the slot in the active process, never the level's pickup list.
    global _cached
    session = (s.pid, getattr(s,"base",0), world, owner)
    cached = _cached
    if cached and cached[0] == session:
        try:
            index = cached[1]
            obj = s._object(index)
            if _valid_global(s,obj,index,owner):
                return obj,index
        except _ERRORS:
            pass
    _cached = None
    for obj in bl2_objects.instances(s,"WillowGlobals"):
        try:
            index = s._uint(obj+0x20)
            if _valid_global(s,obj,index,owner):
                _cached = session,index
                return obj,index
        except _ERRORS:
            continue
    return 0,0


def _belongs(s, obj, kind):
    return obj and s._class(obj) == kind and s._object(s._uint(obj+0x20)) == obj


def _visible(s, pickup, world):
    return (s._uint(pickup+0xE0) == world and not s._uint(pickup+0xB8) & 0x14
            and s._uint(pickup+0x224) & 1)


def _recording(s, pickup, world, level):
    if not _belongs(s,pickup,"WillowPickup") or not _visible(s,pickup,world):
        return None
    usable = s._uint(pickup+0x18C)
    if (not _belongs(s,usable,"WillowUsableItem") or s._uint(usable+0xE0) != world
            or s._uint(usable+0xB8) & 0x10):
        return None
    item = s._uint(usable+0x8A8)
    if not _belongs(s,item,"UsableItemDefinition"):
        return None
    path = bl2_objects.path(s,item)
    if path not in (_LOST,_NEWS):
        return None
    pos = s._unpack("fff",pickup+0x60)
    if len(pos) != 3 or not any(pos) or not all(abs(v) < 1_000_000 for v in pos):
        return None
    key = world,level,pickup,s._uint(pickup+0x20),usable,item
    return path,pos,key


def recordings(s, world, level):
    """Return no destinations during transitions or inconsistent pickup reads."""
    try:
        owner = _owner(s,world,level)
        if not owner:
            return ()
        obj,index = _globals(s,world,owner)
        if not obj:
            return ()
        header = s._unpack("III",obj+0x184)
        ptr,n,cap = header
        if not ptr or not 1 <= n <= cap <= 4096:
            return ()
        pickups = s._unpack(f"{n}I",ptr)
        found = []
        for pickup in dict.fromkeys(pickups):
            entry = _recording(s,pickup,world,level)
            if entry:
                found.append(entry)
        # A collected pickup can stay in the array briefly after becoming hidden.
        for _,_,(_,_,pickup,slot,usable,item) in found:
            if (s._object(slot) != pickup or not _visible(s,pickup,world)
                    or s._uint(pickup+0x18C) != usable or s._uint(usable+0x8A8) != item):
                return ()
        if (len(pickups) != n or s._unpack("III",obj+0x184) != header
                or s._unpack(f"{n}I",ptr) != pickups or not _valid_global(s,obj,index,owner)
                or _owner(s,world,level) != owner):
            return ()
        totals = Counter(path for path,_,_ in found)
        numbers = Counter()
        result = []
        for path,pos,key in sorted(found):
            label = "ECHO perduta" if path == _LOST else "ECHO · Notiziario"
            if path == _LOST or totals[path] > 1:
                numbers[path] += 1
                label += f" · {numbers[path]}"
            result.append(Station(key,pos,label,"echo",()))
        return tuple(result)
    except _ERRORS:
        return ()
