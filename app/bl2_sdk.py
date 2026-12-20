"""Small external Python API for our Steam BL2 mods. No game-side imports."""
from dataclasses import dataclass
from hashlib import sha256
from math import dist, hypot

import mission_map
import mission_offer
import mission_unknown
import mission_use
import solo_bl2 as live
import teleport as tp
import travel_floor
import travel_stations
from deathtrap import PatchError


@dataclass(frozen=True)
class Quest:
    key: str
    title: str
    source: str
    distance: int
    more: bool


@dataclass(frozen=True)
class Menu:
    quests: tuple = ()
    status: str = "Carica una partita a piedi in singolo o da host."
    unknown: tuple = ()
    unknown_status: str = "Apri il diario di BL2 con le missioni ignote visibili."


def _ensure(test, reason="Offerta cambiata. Aggiorna la lista e scegli di nuovo."):
    if not test:
        raise PatchError(reason)


def _key(s, identity, marker):
    fingerprint = (identity,marker.source,s._uint(marker.source+0x20),
                   marker.mission,s._uint(marker.mission+0x20),marker.title)
    return sha256(repr(fingerprint).encode()).hexdigest()


def _rows(s, identity, origin):
    """Offer icons are authoritative. Expand lists only from a real open dialogue."""
    player = identity[1:4]
    marks = list(mission_map.available(s,player))
    if mission_offer._screen(s,player[0]):
        seen = set()
        for _ in range(64):
            offer = mission_offer.inspect(s,player,seen)
            if not offer or offer.mission in seen:
                break
            seen.add(offer.mission)
            if any(m.mission == offer.mission for m in marks):
                continue
            actor = offer.screen[-1]
            pos = s._unpack("fff",actor+0x60)
            if tp._vector(pos):
                marks.append(mission_map.Marker(offer.screen[0],actor,offer.mission,offer.title,pos,False))
    for marker in marks:
        if marker.level != identity[0][1]:
            continue
        actor = "Bacheca" if s._class(marker.source) == "WillowInteractiveObject" else "Personaggio"
        yield Quest(_key(s,identity,marker),marker.title,actor,
                    round(dist(origin,marker.position)),marker.more),marker


def context(s,steam):
    _ensure(steam.get("pid") == s.pid and steam.get("build") == "9218157"
            and steam.get("status") == "running","Partita cambiata. Premi F5.")
    return tp._world(s,shared=True)


def session_info(steam):
    """Dashboard hint only. Actions always recheck authority on their own handle."""
    if not steam.get("pid") or steam.get("build")!="9218157":
        return "waiting",""
    try:
        with live._session(steam["folder"]) as s:
            _ensure(s.pid==steam["pid"])
            ptr,n,cap = s._unpack("III",s.engine+0x48C)
            _ensure(ptr and n==1 and n<=cap<=32)
            pc = mission_offer._identity(s,s._uint(s._uint(ptr)+0x40),"WillowPlayerController")
            world = mission_offer._identity(s,s._uint(pc+0xE0),"WorldInfo")
            if s._read(world+0x370,1)==b"\x03":
                return "guest",live.character(s,pc)
            player = live.authority_driver(s) or live.authority(s)
            _ensure(player[0]==pc and player[2]==world)
            mode = "host" if live.party_size(s,player)>1 else "solo"
            return mode,live.character(s,pc)
    except tp._ERRORS:
        return "waiting",""


def role(steam):
    return session_info(steam)[0]


def menu(steam):
    if steam.get("role")=="guest":
        note = "Le missioni condivise sono disponibili solo per chi ospita."
        return Menu(status=note,unknown_status=note)
    if not steam.get("pid") or not steam.get("folder"):
        return Menu()
    try:
        with live._session(steam["folder"]) as s:
            identity,origin = context(s,steam)
            unknown = mission_unknown.read(s,identity[1:4])
            rows = tuple(sorted((q for q,_ in _rows(s,identity,origin)),
                                key=lambda q:(q.source,q.title.casefold(),q.key)))
            _ensure(context(s,steam)[0] == identity)
            status = (f"Offerte riconosciute nella zona attuale · {len(rows)}" if rows else
                      "Nessuna nuova secondaria verificata in questa zona.")
            if unknown is None:
                return Menu(rows,status)
            note = (f"Voci non scoperte nel diario · {len(unknown)}" if unknown else
                    "Il diario aperto non mostra secondarie ignote riconosciute.")
            return Menu(rows,status,unknown,note)
    except tp._ERRORS:
        return Menu(status="Carica una mappa in singolo o da host e scendi dal veicolo.")


def resolve(s,identity,origin,quest):
    _ensure(type(quest) is Quest)
    matches = [marker for row,marker in _rows(s,identity,origin)
               if row.key == quest.key and row.title == quest.title]
    _ensure(len(matches) == 1)
    return matches[0]


def nearby(s,identity,pos,marker):
    # A player who's already close can aim without a position change.
    reach, = s._unpack("f",identity[1]+0x7F8)
    _ensure(0 < reach <= 5000,"Distanza di interazione non verificata.")
    return dist(pos,marker.position) <= min(reach,360)


def _arrive(s,identity,marker):
    (_,level,_,name),_,pawn,world,_ = identity
    h,r = tp._size(s,pawn)
    goal = marker.position
    root = name.partition(".")[0].removesuffix("_P") + "_"
    sectors = travel_stations._levels(s,world,level)
    reach, = s._unpack("f",identity[1]+0x7F8)
    _ensure(0 < reach <= 5000)
    options = []
    for sector in sorted(sectors,key=lambda p:(p != level,p))[:32]:
        try:
            if sector != level:
                path = s._path(tp._identity(s,sector,"Level"))
                if not path.startswith(root) or not path.endswith(".TheWorld.PersistentLevel"):
                    continue
            data = travel_floor._snapshot(s,world,sector)
            if not data:
                continue
            for point in travel_floor._candidates(data,h,r,inset=True):
                gap = hypot(point[0]-goal[0],point[1]-goal[1])
                dz = abs(point[2]-goal[2])
                if gap >= 3*r and dz <= 130 and dist(goal,point) <= min(360,reach-24):
                    options.append((abs(gap-180)+dz,point))
        except tp._ERRORS:
            continue
    _ensure(options and travel_stations._levels(s,world,level) == sectors,
            "Nessun arrivo ravvicinato verificato. Avvicinati e riprova.")
    return min(options)[1]


def travel_to_offer(s,nav,identity,quest,marker,authorize):
    """Called only after the user chose one offer and authorized temporary travel."""
    with nav._lock:
        player = identity[1:4]
        tp._stationary(s,identity[2])
        dest = _arrive(s,identity,marker)
        current,origin = tp._world(s,shared=True)
        _ensure(current == identity and mission_use.clear(s,player))
        _ensure(resolve(s,identity,origin,quest) == marker and live.in_foreground(s.pid))
        _ensure(authorize(),"Spostamento annullato.")
        nav._step(s,identity,dest)
        return dest,nav._return


def return_from_offer(s,nav,identity,trip,authorize):
    with nav._lock:
        landing,saved = trip
        current,origin = tp._world(s,shared=True)
        _ensure(current == identity and saved is not None and nav._return == saved
                and saved[0] == identity and dist(origin,landing) < 400
                and mission_use.clear(s,identity[1:4]) and live.in_foreground(s.pid)
                and authorize(),"Rientro sospeso. Controlla «Torna alla partenza».")
        nav._step(s,identity,saved[1],returning=True)
