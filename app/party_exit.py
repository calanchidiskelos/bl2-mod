"""One confirmed, host-initiated level exit. No polling daemon or client commands."""
import ctypes as ct
from dataclasses import dataclass
from math import dist
import time

import bl2_objects
import mission_use
from mission_keys import MissionKeys
import party_gate
import solo_bl2 as live
import teleport as tp
import travel_stations as stations
from deathtrap import PatchError


_AIM = "Mira a un’uscita finché compare [E] Spostamento. Poi premi F8 e Aggiorna."
_BUSY = "Gruppo occupato o non verificato. Attendi la fine di scambi, salvataggi e caricamenti."
_HOST = "Solo l’host di un gruppo può usare questo comando."
_STALE = "Uscita, partita o gruppo cambiati. Aggiorna e riprova."
_MENU = 0x3D2


@dataclass(frozen=True)
class Ticket:
    label: str
    identity: tuple
    game: int
    station: tuple
    members: tuple
    menus: tuple

    @property
    def level(self):
        return self.identity[0][1]

    @property
    def source(self):
        return self.station[2]


def _check(test,reason=_STALE):
    if not test:
        raise PatchError(reason)


def _layout(s,pri):
    fields = dict(bl2_objects.properties(s,s._uint(pri+0x34)))
    for name,offset,mask in (("bGFxMenuOpen",_MENU,0),("bIsSaving",0x3DC,0x20),
                             ("bSaveGameLoaded",0x3DC,0x10)):
        f = fields[name]
        _check(s._uint(f+0x60)==offset and s._class(f)==("BoolProperty" if mask else "ByteProperty"))
        _check(s._uint(f+0x80)==mask if mask else s._uint(f+0x44)==1)


def _team(s,identity):
    _,pc,pawn,world,gri = identity
    host = s._uint(pc+0x194)
    _check(party_gate._host(s)==(world,gri,pc,host) and s._uint(pc+0x190)==pawn,_HOST)
    _check(not any(s._unpack("8I",gri+0x2F8)),_BUSY)
    ptr,n,cap = s._unpack("III",gri+0x1C4)
    _check(ptr and 2<=n<=4 and n<=cap<=128)
    refs = s._unpack(f"{n}I",ptr)
    _check(host in refs and len(set(refs))==n)
    team,menus = [],[]
    for pri in refs:
        tp._identity(s,pri,"WillowPlayerReplicationInfo")
        owner = tp._identity(s,s._uint(pri+0xA4),"WillowPlayerController")
        body = tp._identity(s,s._uint(owner+0x190),"WillowPlayerPawn")
        _check((owner==pc)==(pri==host) and s._uint(owner+0x194)==pri
               and s._uint(body+0x1B0)==owner and s._uint(body+0x3EC)==pri)
        for obj in (body,owner,pri):
            tp._alive(s,obj,world)
        _check(not s._uint(owner+0x15F0) and not s._uint(owner+0x1720)
               and not s._uint(owner+0xAB8)&0x300 and s._uint(pri+0x3DC)&0x30==0x10
               and not s._uint(pri+0x3D0)&0xFFFF and not s._uint(body+0x10A4)&0x70000,_BUSY)
        team.append((pri,s._uint(pri+0x20),owner,body))
        flag = s._read(pri+_MENU,1)[0]
        _check(flag in (0,1),_BUSY)
        if flag:
            _check(pri!=host,"Chiudi i tuoi menu e mira all’uscita.")
            menus.append(pri)
    return tuple(team),tuple(menus)


def _snapshot(s,steam):
    _check(steam.get("role")=="host" and steam.get("status")=="running"
           and steam.get("build")=="9218157" and s.pid==steam.get("pid"),_HOST)
    identity,pos = tp._world(s,shared=True)
    (_,level,_,_),pc,_,world,_ = identity
    game = tp._identity(s,s._uint(world+0x398),"WillowCoopGameInfo")
    _check(not any(s._unpack("II",game+0x48C)) and not s._uint(game+0x4A4),_BUSY)
    members,menus = _team(s,identity)
    target = s._uint(pc+0xCA4)
    _check(target and s._class(target)=="LevelTravelStation",_AIM)
    levels = stations._levels(s,world,level)
    sector = s._uint(target+0x28)
    _check(sector in levels,_AIM)
    station = stations._station(s,target,sector,world,levels,"exit")
    _check(station and station.label and station.label!="Uscita" and
           dist(pos,station.position)<=min(600,s._unpack("f",pc+0x7F8)[0]),_AIM)
    ticket = Ticket(station.label,identity,game,station.key,members,menus)
    mission_use._prompt(s,identity[1:4],ticket,level_exit=True)
    mission_use._bindings(s,pc)
    _check(tp._world(s,shared=True)[0]==identity)
    return ticket


def inspect(steam):
    if steam.get("role")!="host":
        return _HOST,None
    try:
        with live._session(steam["folder"]) as s:
            ticket = _snapshot(s,steam)
            _layout(s,ticket.members[0][0])
            return f"Verso {ticket.label} · Compagni nei menu {len(ticket.menus)}",ticket
    except tp._ERRORS as e:
        return (str(e) if isinstance(e,PatchError) else _AIM),None


def _flag(s,pri,before,after,changed=None):
    """Use only the host's session copy. Never alter another field or repeat."""
    addr = pri+_MENU
    _check(s._read(addr,1)==bytes([before]))
    size = ct.c_size_t()
    ok = s._put(s.handle,addr,bytes([after]),1,ct.byref(size))
    if changed is not None and size.value==1:
        changed.append(pri)
    _check(ok and size.value==1 and s._read(addr,1)==bytes([after]))


def _restore(s,ticket,changed):
    _,pc,_,world,gri = ticket.identity
    failed = False
    for pri,index,owner,body in ticket.members:
        if pri not in changed:
            continue
        try:
            # Never carry a flag across a level change or a recycled player slot.
            if s._uint(world+0x420)!=ticket.identity[0][1] or s._object(index)!=pri:
                continue
            _check(s._uint(world+0x36C)==gri and s._read(world+0x370,1)==b"\x02"
                   and s._uint(pri+0x20)==index and s._uint(pri+0xA4)==owner and owner!=pc
                   and s._uint(owner+0x194)==pri and s._uint(owner+0x190)==body
                   and s._uint(pri+0xE0)==world and not s._uint(pri+0xB8)&16)
            if s._read(pri+_MENU,1)==b"\0":
                _flag(s,pri,0,1)
        except tp._ERRORS:
            failed = True
    _check(not failed,"Ripristino del menu non verificato. Fate riaprire e chiudere il menu al compagno.")


def attempt(steam,ticket,stop):
    """One explicit confirmation binds an exit, its occupants and blocked guests."""
    _check(type(ticket) is Ticket and steam.get("role")=="host",_HOST)
    deadline = time.monotonic()+15
    pid = steam["pid"]
    while not live.in_foreground(pid):
        if stop.wait(.08) or time.monotonic()>=deadline:
            return "Tentativo annullato."
    if stop.wait(.35):
        return "Tentativo annullato."
    with live._session(steam["folder"]) as s:
        _check(_snapshot(s,steam)==ticket)
    with live._session(steam["folder"],change=bool(ticket.menus)) as s:
        _check(_snapshot(s,steam)==ticket)
        _layout(s,ticket.members[0][0])
        keys = MissionKeys(s.pid)
        changed = []
        try:
            for pri in ticket.menus:
                members,menus = _team(s,ticket.identity)
                _check(members==ticket.members and menus==tuple(p for p in ticket.menus if p not in changed))
                keys.check()
                _check(not stop.is_set() and time.monotonic()<deadline)
                _flag(s,pri,1,0,changed)
            current = _snapshot(s,steam)
            _check(not current.menus and current.members==ticket.members and current.station==ticket.station
                   and current.game==ticket.game and current.identity==ticket.identity and current.label==ticket.label)
            _check(not stop.is_set() and time.monotonic()<deadline)
            keys.press("use")
            # Leave BL2 in control of countdown, cancellation and map loading.
            end = time.monotonic()+7
            started = False
            while changed and time.monotonic()<end and not stop.wait(.06):
                _,pc,_,world,_ = ticket.identity
                if s._uint(world+0x418) or s._uint(world+0x420)!=ticket.identity[0][1]:
                    break
                _check(s._uint(world+0x398)==ticket.game and live.in_foreground(pid))
                members,menus = _team(s,ticket.identity)
                _check(members==ticket.members and not menus)
                initiator = s._uint(ticket.game+0x4A4)
                _check(not initiator or initiator==pc)
                active = any(s._unpack("II",ticket.game+0x48C))
                if active and initiator==pc:
                    started = True
                elif started or time.monotonic()>=end-6:
                    break
            return "Comando inviato una volta. Controlla il conto alla rovescia in BL2."
        finally:
            _restore(s,ticket,changed)
