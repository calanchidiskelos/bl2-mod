"""One host-initiated exit or confirmed Fast Travel station selection."""
import ctypes as ct
from dataclasses import dataclass
from math import dist
import time

import bl2_objects
import mission_use
from mission_keys import MissionKeys
import party_gate
import party_size
import solo_bl2 as live
import teleport as tp
import travel_stations as stations
import willow_console
from deathtrap import PatchError


_AIM = "Mira a un’uscita finché compare [E] Spostamento e riprova."
_BUSY = "Gruppo occupato o non verificato. Attendi la fine di scambi, salvataggi e caricamenti."
_HOST = "Solo l’host di un gruppo può usare questo comando."
_STALE = "Uscita, partita o gruppo cambiati. Aggiorna e riprova."
_MENU = 0x3D2
_START_WINDOW = 2.5
_QUIET_WINDOW = .45
_WATCH_LIMIT = 10.
_KEY_CAPTURE = .25
_KEY_WINDOW = 1.25
_NATIVE_WAIT = .24


@dataclass(frozen=True)
class Ticket:
    label: str
    identity: tuple
    game: int
    station: tuple
    members: tuple
    menus: tuple
    idle_station: int = 0
    movie: int = 0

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


def _station_open(s,pc,movie):
    """Distinguish the confirmed station from a closed or unrelated menu."""
    manager = tp._identity(s,s._uint(pc+0x11C8),"WillowGFxUIManager")
    ptr,n,cap = s._unpack("III",manager+0x58)
    if ptr and not ptr%4 and n==1 and 1<=cap<=128 and s._uint(ptr)==movie:
        tp._identity(s,movie,"FastTravelStationGFxMovie")
        _check(s._uint(movie+0x260)==pc,_HOST)
        return True
    # ScreenMovies, CurrentThirdPersonMovie and the replicated menu depth
    # can clear on different frames. Reject other interactive screens.
    mission_use._screen_stack(s,manager,True)
    return False


def _station_closed(s,pc,movie):
    return (not _station_open(s,pc,movie) and not s._uint(pc+0x1598)
            and not s._uint(pc+0xAAC)&0x10 and not s._uint(s._uint(pc+0x190)+0x10A4)&0xC000
            and s._read(s._uint(pc+0x194)+_MENU,1)==b"\0")


def _team(s,identity,*,movie=0):
    _,pc,pawn,world,gri = identity
    host = s._uint(pc+0x194)
    _check(party_gate._host(s)==(world,gri,pc,host) and s._uint(pc+0x190)==pawn,_HOST)
    _check(not any(s._unpack("8I",gri+0x2F8)),_BUSY)
    ptr,n,cap = s._unpack("III",gri+0x1C4)
    _check(ptr and not ptr%4 and party_size.valid_host_size(pc,world,gri,n) and n<=cap<=128)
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
        # bGFxMenuOpen is a byte. A guest with stacked menus can report 2.
        _check(flag in (0,1,2),_BUSY)
        if flag:
            if pri==host and movie and flag==1:
                # The caller validates the station screen independently. It
                # can still be closing when BL2 starts the native countdown.
                continue
            _check(pri!=host,"Chiudi i tuoi menu e mira all’uscita.")
            menus.append((pri,flag))
    return tuple(team),tuple(menus)


def _travel_state(s,game):
    # Read both timers, TravelStationDef and TravelInstigator together.
    countdown,post,_,_,_,station,initiator = s._unpack("7I",game+0x48C)
    return countdown,post,station,initiator


def _idle_station(s,game,pc=0):
    # BL2 retains the previous stop. A denied Fast Travel can also retain
    # the host as instigator, even with both counters and both timers idle.
    countdown,post,behavior,event,interface,station,initiator = s._unpack("7I",game+0x48C)
    _check(not (countdown or post or behavior or event or interface),_BUSY)
    if station:
        tp._identity(s,station)
        _check(s._class(station) in ("LevelTravelStationDefinition","FastTravelStationDefinition"))
    if initiator:
        _check(initiator==pc and station and s._class(station)=="FastTravelStationDefinition",_BUSY)
        ptr,n,cap = s._unpack("III",game+0xAC)
        _check(n<=cap<=256 and (not n or (ptr and not ptr%4)),_BUSY)
        for i in range(n):
            name = mission_use._key(s,s._uint(ptr+28*i+4))
            _check(name not in ("travelcountdown","travelpostcountdown"),_BUSY)
    return station


def _snapshot(s,steam):
    _check(steam.get("role")=="host" and steam.get("status")=="running"
           and steam.get("build")=="9218157" and s.pid==steam.get("pid"),_HOST)
    if steam.get("console_f6"):
        _check(willow_console.closed(s),"Chiudi la console F6 prima di cambiare mappa.")
    identity,pos = tp._world(s,shared=True)
    (_,level,_,_),pc,_,world,_ = identity
    game = tp._identity(s,s._uint(world+0x398),"WillowCoopGameInfo")
    idle = _idle_station(s,game,pc)
    members,menus = _team(s,identity)
    target = s._uint(pc+0xCA4)
    _check(target and s._class(target)=="LevelTravelStation",_AIM)
    levels = stations._levels(s,world,level)
    sector = s._uint(target+0x28)
    _check(sector in levels,_AIM)
    station = stations._station(s,target,sector,world,levels,"exit")
    _check(station and station.label and station.label!="Uscita" and
           dist(pos,station.position)<=min(600,s._unpack("f",pc+0x7F8)[0]),_AIM)
    ticket = Ticket(station.label,identity,game,station.key,members,menus,idle)
    mission_use._prompt(s,identity[1:4],ticket,level_exit=True)
    mission_use._bindings(s,pc)
    _check(tp._world(s,shared=True)[0]==identity and _idle_station(s,game,pc)==idle)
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
            if (s._uint(world+0x420)!=ticket.level or s._uint(world+0x398)!=ticket.game
                    or s._uint(world+0x36C)!=gri or s._object(index)!=pri):
                continue
            ptr,n,cap = s._unpack("III",gri+0x1C4)
            _check(ptr and not ptr%4 and (n==1 or party_size.valid_host_size(pc,world,gri,n))
                   and n<=cap<=128)
            if pri not in s._unpack(f"{n}I",ptr):
                continue
            _check(s._read(world+0x370,1)==b"\x02" and s._uint(pc+0xE0)==world
                   and s._uint(pri+0x20)==index and s._uint(pri+0xA4)==owner and owner!=pc
                   and s._uint(owner+0x194)==pri and s._uint(owner+0x190)==body
                   and s._uint(body+0x1B0)==owner and s._uint(body+0x3EC)==pri
                   and s._uint(pri+0xE0)==world and not s._uint(pri+0xB8)&16)
            if s._read(pri+_MENU,1)==b"\0" and s._uint(world+0x420)==ticket.level:
                _flag(s,pri,0,dict(ticket.menus)[pri])
        except tp._ERRORS:
            failed = True
    _check(not failed,"Ripristino del menu non verificato. Fate riaprire e chiudere il menu al compagno.")


def _watch_travel(s,ticket,stop,on_countdown=None):
    """Observe one confirmed exit. No more input or changes to menu flags."""
    _,pc,_,world,_ = ticket.identity
    start = time.monotonic()
    last_active = None
    station_ready = False
    while True:
        if stop.wait(.06):
            return "Monitoraggio interrotto. Il comando era già stato inviato a BL2."
        now = time.monotonic()
        if s._uint(world+0x418) or s._uint(world+0x420)!=ticket.level:
            return "Caricamento rilevato. Verifica l’arrivo in gioco."
        _check(s._uint(world+0x398)==ticket.game)
        _check(live.in_foreground(s.pid),"Mantieni BL2 in primo piano fino al termine del conto alla rovescia.")
        if ticket.movie:
            # Closing the station can create a new passive ECHO movie outside
            # the array bounds captured when the station was still open.
            s._refresh_tables()
        members,menus = _team(s,ticket.identity,movie=ticket.movie)
        _check(members==ticket.members)
        if menus:
            return "BL2 segnala di nuovo un menu aperto. Nessun altro comando inviato."
        countdown,post,station,initiator = _travel_state(s,ticket.game)
        _check(not initiator or initiator==pc,"Un altro giocatore sta avviando il viaggio.")
        if ticket.movie and (countdown or post):
            _check(station==ticket.station[4],"La destinazione della stazione è cambiata.")
        can_boost = True
        if ticket.movie:
            # Never accelerate into the host's own closing screen. Require
            # two consecutive observations during this exact countdown.
            try:
                closed = _station_closed(s,pc,ticket.movie)
            except PatchError:
                # The UI can change between the table and screen reads. Only
                # repeat the read. A second failure still aborts the watch.
                s._refresh_tables()
                station_ready = False
                closed = _station_closed(s,pc,ticket.movie)
            closed = closed and bool(countdown) and not post
            can_boost = closed and station_ready
            station_ready = closed
        if station and station not in ticket.station[4:6]:
            _check(station==ticket.idle_station and not (countdown or post)
                   and (not initiator or (last_active is None and _idle_station(s,ticket.game,pc)==station)),
                   "BL2 ha selezionato un’altra uscita.")
        # Level exits can leave TravelInstigator empty for the entire countdown.
        # In that case the active station must belong to the confirmed pair.
        if (countdown or post) and (initiator==pc or station):
            last_active = now
            if (can_boost and on_countdown and 1<=countdown<=5 and not post and station in ticket.station[4:6]
                    and not stop.is_set()):
                on_countdown(ticket)
                on_countdown = None
        elif last_active is None:
            if now-start >= (.8 if ticket.movie else _START_WINDOW):
                return "Nessun conto alla rovescia rilevato. Verifica il messaggio in BL2."
        elif now-last_active >= _QUIET_WINDOW:
            if ticket.movie:
                return "Conto terminato. Verifica l’arrivo o l’avviso di BL2."
            return "Conto alla rovescia interrotto. Caricamento non rilevato."
        if now-start >= _WATCH_LIMIT:
            return "Tempo di verifica scaduto. Controlla in BL2 se il viaggio è partito."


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
    return _send_once(steam,ticket,stop,deadline)


def _use_down():
    return bool(ct.WinDLL("user32").GetAsyncKeyState(0x45) & 0x8000)


def capture_key(steam,controller):
    """Pre-input check for the in-game hook. Ordinary uses of E must pass through."""
    if steam.get("role")!="host" or not live.in_foreground(steam["pid"]):
        return None
    with live._session(steam["folder"],serialize=False) as s:
        tp._identity(s,controller,"WillowPlayerController")
        target = s._uint(controller+0xCA4)
        if not target or s._class(target)!="LevelTravelStation":
            return None
        ticket = _snapshot(s,steam)
        if ticket.identity[1]!=controller or ticket.source!=target:
            return None
        _layout(s,ticket.members[0][0])
        return ticket


def _station_choice(s,steam,controller,movie,index,destination):
    """Recheck the native extActivate row. Headings have null definitions."""
    _check(steam.get("role")=="host" and steam.get("status")=="running"
           and steam.get("build")=="9218157" and s.pid==steam.get("pid"),_HOST)
    if steam.get("console_f6"):
        _check(willow_console.closed(s),"Chiudi la console F6 prima di cambiare mappa.")
    identity,pos = tp._world(s,shared=True)
    (_,level,_,_),pc,_,world,_ = identity
    _check(pc==controller,_HOST)
    _check(_station_open(s,pc,movie) and s._uint(pc+0x1598)==movie and not s._uint(movie+0x3CC)&2,_BUSY)
    terminal = tp._identity(s,s._uint(movie+0x1FC),"FastTravelStation")
    _check(stations._actor(s,terminal,world,stations._levels(s,world,level))
           and not s._uint(terminal+0xB8)&4
           and dist(pos,s._unpack("fff",terminal+0x60))<=min(600,s._unpack("f",pc+0x7F8)[0]),
           "Avvicinati alla stazione Fast Travel.")
    source = tp._identity(s,s._uint(terminal+0x424),"FastTravelStationDefinition")
    ptr,n,cap = s._unpack("III",movie+0x46C)
    _check(type(index) is int and ptr and not ptr%4 and 0<=index<n<=cap<=512
           and destination and s._uint(ptr+4*index)==destination,
           "Destinazione Fast Travel non verificata.")
    tp._identity(s,destination,"FastTravelStationDefinition")
    _check(destination!=source and not s._uint(destination+0x74)&2,"Scegli una stazione di arrivo diversa.")
    game = tp._identity(s,s._uint(world+0x398),"WillowCoopGameInfo")
    idle = _idle_station(s,game,pc)
    members,menus = _team(s,identity,movie=movie)
    key = (world,level,terminal,index,destination)
    return Ticket("Fast Travel",identity,game,key,members,menus,idle,movie)


def prepare_station(steam,controller,movie,index,destination):
    """Run on the game thread immediately before BL2 handles one confirmation.

    Never press E, choose a row, close the host's UI or start a trip here.
    The worker owns restoration only after a fully validated handoff.
    """
    _check(live.in_foreground(steam["pid"]))
    args = steam,controller,movie,index,destination
    with live._session(steam["folder"],change=True,serialize=False) as s:
        ticket = _station_choice(s,*args)
        _layout(s,s._uint(controller+0x194))
        changed = []
        try:
            for pri,depth in ticket.menus:
                _check(s._uint(pri+0x34)==s._uint(s._uint(controller+0x194)+0x34))
                _flag(s,pri,depth,0,changed)
            current = _station_choice(s,*args)
            _check(not current.menus and current.members==ticket.members
                   and current.station==ticket.station and current.identity==ticket.identity
                   and current.game==ticket.game and current.idle_station==ticket.idle_station
                   and live.in_foreground(s.pid))
            return ticket
        except BaseException:
            _restore(s,ticket,changed)
            raise


def watch_station(steam,ticket,stop,on_countdown):
    """Observe only the native trip. No second request even after a timeout."""
    _check(type(ticket) is Ticket and ticket.movie and steam.get("role")=="host",_HOST)
    with live._session(steam["folder"],serialize=False) as s:
        _check(s.pid==steam["pid"] and ticket.identity[0][0]==tp._process(s))
        return _watch_travel(s,ticket,stop,on_countdown)


def restore_station(steam,ticket):
    if ticket.menus:
        with live._session(steam["folder"],change=True,serialize=False) as s:
            _check(s.pid==steam["pid"] and ticket.identity[0][0]==tp._process(s))
            _restore(s,ticket,dict(ticket.menus))


def intercepted(steam,ticket,stop,pressed_at,on_countdown=None):
    """Observe the original E or replace one consumed press when a guest is in a menu."""
    _check(type(ticket) is Ticket and steam.get("role")=="host",_HOST)
    deadline = pressed_at+2.
    if not ticket.menus:
        # With everybody ready the game gets the physical key directly.
        # No writes or simulated input, even if the native exit fails.
        _check(pressed_at<=time.monotonic()<deadline and not stop.is_set())
        with live._session(steam["folder"]) as s:
            _check(s.pid==steam["pid"] and tp._world(s,shared=True)[0]==ticket.identity)
            return _watch_travel(s,ticket,stop,on_countdown)
    while True:
        _check(not stop.is_set() and live.in_foreground(steam["pid"]),_STALE)
        _check(pressed_at<=time.monotonic()<deadline,
               "Spostamento scaduto. Premi e rilascia E restando fermo davanti all’uscita.")
        if not _use_down():
            return _send_once(steam,ticket,stop,deadline,on_countdown)
        if stop.wait(.016):
            return "Tentativo annullato."


def attempt_key(steam,stop,pressed_at):
    """Legacy desktop observer, which cannot consume E before BL2 receives it."""
    pid = steam.get("pid")
    if not pid or steam.get("role")!="host" or steam.get("build")!="9218157":
        return ""
    deadline = pressed_at + _KEY_WINDOW
    try:
        if stop.is_set() or not 0 <= time.monotonic()-pressed_at <= _KEY_CAPTURE or not live.in_foreground(pid):
            return ""
        # Capture aim without queuing behind a map scan. This handle cannot write.
        # _send_once will reacquire the lock and recheck the full ticket.
        with live._session(steam["folder"],serialize=False) as s:
            ticket = _snapshot(s,steam)
            if not ticket.menus or time.monotonic()-pressed_at > _KEY_CAPTURE:
                return ""
            _layout(s,ticket.members[0][0])
            released = False
            while True:
                if stop.is_set() or not live.in_foreground(pid):
                    return ""
                down = _use_down()
                if down and released:
                    return ""
                released = not down
                now = time.monotonic()
                if now >= deadline or _idle_station(s,ticket.game,ticket.identity[1])!=ticket.idle_station:
                    return ""
                if released and now-pressed_at >= _NATIVE_WAIT:
                    break
                if stop.wait(.016):
                    return ""
            if _snapshot(s,steam)!=ticket or stop.is_set() or not live.in_foreground(pid):
                return ""
    except tp._ERRORS:
        # An unverified interaction is never a request to repeat E.
        return ""
    return _send_once(steam,ticket,stop,deadline)


def _send_once(steam,ticket,stop,deadline,on_countdown=None):
    _check(not stop.is_set() and time.monotonic()<deadline and live.in_foreground(steam["pid"]))
    with live._session(steam["folder"],change=bool(ticket.menus)) as s:
        _check(_snapshot(s,steam)==ticket)
        _layout(s,ticket.members[0][0])
        keys = MissionKeys(s.pid)
        changed = []
        try:
            for pri,depth in ticket.menus:
                members,menus = _team(s,ticket.identity)
                _check(members==ticket.members and menus==tuple(p for p in ticket.menus if p[0] not in changed))
                keys.check()
                _check(not stop.is_set() and time.monotonic()<deadline)
                _flag(s,pri,depth,0,changed)
            current = _snapshot(s,steam)
            _check(not current.menus and current.members==ticket.members and current.station==ticket.station
                   and current.game==ticket.game and current.identity==ticket.identity
                   and current.idle_station==ticket.idle_station and current.label==ticket.label)
            _check(not stop.is_set() and time.monotonic()<deadline)
            keys.press("use")
            return _watch_travel(s,ticket,stop,on_countdown)
        finally:
            _restore(s,ticket,changed)
