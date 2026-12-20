"""Local mission diamonds on Steam BL2. Inspection never enables a move."""
import ctypes as ct
from dataclasses import dataclass, field
from hashlib import sha256
from math import dist, isfinite
import struct
from threading import RLock

import bl2_objects
import solo_bl2 as live
from auto_collect import _process
from deathtrap import PatchError


_STALE = "Destinazione cambiata. Aggiorna e scegli di nuovo il rombo."
_FOOT = "Scendi dal veicolo se necessario e fermati su terreno stabile."
_UNAVAILABLE = "Nessun rombo della missione attiva verificato su questa mappa."
_ERRORS = live._ERRORS + (LookupError, TypeError, RuntimeError)
_FLOOR = {"PathNode", "PhysicsJumpNode", "WillowCoopPlayerStart", "PlayerStart", "CoverLink"}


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


def _text(s, objective):
    pointer,n,cap = s._unpack("III",objective+0x48)
    if pointer and 1 < n <= cap <= 512:
        msg = s._read(pointer, n*2).decode("utf-16le",errors="replace").strip(chr(0))
        if msg.isprintable():
            return msg[:80]
    return "Obiettivo attivo"


def _world(s):
    pc, pawn, world = s.player()
    gri = _identity(s,s._uint(world+0x36C),"WillowGameReplicationInfo")
    _alive(s,pawn,world)
    _alive(s,gri,world)
    _check(not s._uint(world+0x284) & 0x80000, _FOOT)
    vector = s._unpack("fff",pawn+0x60)
    _check(_vector(vector),_FOOT)
    return (_process(s),pc,pawn,world,gri), vector


def _stationary(s, pawn):
    velocity = s._unpack("fff",pawn+0x104)
    _check(s._read(pawn+0x9C,1) == b"\x01" and s._read(pawn+0x7AA,1) == b"\0"
           and dist(velocity,(0,0,0)) < 8 and s._read(pawn+0xBF,1)[0] & 0x50 == 0x50, _FOOT)
    cylinder = _identity(s,s._uint(pawn+0x434),"CylinderComponent")
    _check(s._uint(cylinder+0x28) == pawn and s._uint(pawn+0x158) == cylinder, _FOOT)
    height,radius = s._unpack("ff",cylinder+0x210)
    _check(35 <= height <= 140 and 20 <= radius <= 70,_FOOT)
    return height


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


def _points(s, identity, origin):
    _, _, pawn, world, gri = identity
    tracker = _identity(s,s._uint(gri+0x354),"MissionTracker")
    mission = s._uint(tracker+0x1DC)
    if not mission:
        return ()
    _identity(s,mission,"MissionDefinition")
    ptr,n,cap = s._unpack("III",mission+0xE0)
    _check(ptr and 1 <= n <= cap <= 512, _UNAVAILABLE)
    definitions = set(s._unpack(f"{n}I",ptr))
    nodes = tuple(_nodes(s,world))
    results = []
    for index in range(6):
        try:
            x,y,z,actor,objective,flags = s._unpack("fffIII",gri+0x1EC+24*index)
            if not objective or objective not in definitions or actor == pawn:
                continue
            _identity(s,objective,"MissionObjectiveDefinition")
            pos = (x,y,z)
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
            key = sha256(repr((identity,mission,index,objective,actor)).encode()).hexdigest()
            landing = _landing(pos,nodes) if valid else ()
            length = round(dist(origin,pos))
            reason = (f"Arrivo a circa {round(dist(landing,pos))} unità dal rombo"
                      if landing else "Nessun punto di arrivo vicino verificato")
            results.append(Point(key,pos,_text(s,objective),kind,length,bool(landing),reason,landing))
        except _ERRORS:
            continue
    _check(s._uint(tracker+0x1DC) == mission and s._uint(gri+0x354) == tracker)
    return tuple(results)


def _relocate(s, identity, destination):
    """One position vector, only for this same local pawn, at rest."""
    _check(s._put and _vector(destination))
    pawn = identity[2]
    _stationary(s,pawn)
    key, pos = _world(s)
    _check(key == identity)
    address = pawn+0x60
    raw = struct.pack("<fff",*destination)
    _check(s._read(address,12) == struct.pack("<fff",*pos))
    written = ct.c_size_t()
    _check(s._put(s.handle,address,raw,12,ct.byref(written)) and written.value == 12,
           "Posizione non confermata. Controlla il personaggio.")
    try:
        current, observed = _world(s)
        _check(current == identity and dist(observed,destination) < 150)
    except _ERRORS:
        raise _Unconfirmed(pos) from None
    return pos


class Navigator:
    def __init__(self):
        self._return = None
        self._lock = RLock()

    def inspect(self, steam):
        with self._lock:
            if not steam.get("pid"):
                self._return = None
                return View("Avvia una partita in singolo e seleziona una missione.")
            try:
                with live._session(steam["folder"]) as s:
                    _check(s.pid == steam["pid"])
                    identity, origin = _world(s)
                    if self._return and self._return[0] != identity:
                        self._return = None
                    try:
                        points = _points(s,identity,origin)
                    except _ERRORS:
                        points = ()
                    _check(_world(s)[0] == identity)
                    text = "Seleziona un rombo sulla mappa o nell’elenco." if points else _UNAVAILABLE
                    return View(text,origin,points,self._return is not None)
            except _ERRORS as exc:
                return View(str(exc) if isinstance(exc, PatchError) else _FOOT)

    def move(self, steam, selection):
        with self._lock:
            _check(steam.get("pid") and steam.get("folder") and steam.get("build")=="9218157")
            with live._session(steam["folder"]) as s:
                _check(s.pid == steam["pid"])
                identity, origin = _world(s)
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
                _check(_world(s)[0] == identity)
                if selection is not None:
                    _check(any(p.key == selection.key and p.allowed and p.landing == dest
                               and dist(p.position, selection.position) < 150
                               for p in _points(s,identity,origin)))
                try:
                    pos = _relocate(s,identity,dest)
                except _Unconfirmed as exc:
                    if selection is not None:
                        self._return = (identity,exc.origin)
                    raise
                self._return = None if selection is None else (identity,pos)
            return "Posizione riletta. Controlla il punto di arrivo nel gioco."
