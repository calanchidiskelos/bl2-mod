"""Assist native travel only from game-thread hooks on an opted-in host."""
from dataclasses import dataclass
from time import monotonic

from .coop import guest_pawn, respawning, valid_size


FACTOR = 32.
_NAME = "TravelCountdown"
_STATIONS = ("LevelTravelStationDefinition","FastTravelStationDefinition")
_BOOSTED = "Conto alla rovescia accelerato."
_VEHICLES = frozenset(("WillowVehicle", "WillowVehicle_WheeledVehicle", "WillowVehicle_Tank",
                       "WillowVehicle_ChopperVehicle", "WillowVehicle_FlyingVehicle", "WillowVehicle_Turret"))


def _address(obj):
    return obj._get_address() if obj is not None else 0


@dataclass(frozen=True)
class _Observed:
    session: tuple
    station: int
    kind: str
    initiator: int | None
    members: tuple
    host_menu: bool = False


def _session(pc):
    world = pc.WorldInfo
    if world.NetMode==2 and not len(world.PreparingLevelNames):
        return tuple(map(_address,(pc,pc.Pawn,world,world.GRI,world.CommittedPersistentLevel,world.Game)))


def _game(pc,ticket):
    if isinstance(ticket,_Observed):
        expected = ticket.session
    else:
        level,player,pawn,world_id,gri = ticket.identity
        expected = player,pawn,world_id,gri,level[1],ticket.game
    if _session(pc)==expected:
        return pc.WorldInfo.Game


def _observed_route(pc,game,*,host_menu=False):
    """Watch native guest travel and level exits without an on-foot host ticket."""
    origin,station = game.TravelInstigator,game.TravelStationDef
    if (not _address(station) or game.Class.Name!="WillowCoopGameInfo" or game.TravelPostCountdownTime):
        return None
    kind = station.Class.Name
    if kind not in _STATIONS:
        return None
    # BL2 can leave TravelInstigator empty throughout a normal [E] exit.
    # Never infer a player from proximity or apply this exception to fast travel.
    if origin is None:
        if kind!="LevelTravelStationDefinition":
            return None
    elif _address(origin)==_address(pc) and kind!="LevelTravelStationDefinition":
        return None
    group = _group(pc,game,origin,host_menu,level_exit=kind=="LevelTravelStationDefinition")
    # HostMenu also calls _group before BL2 starts a countdown. Require
    # native timing here only, for every observed initiator.
    if group and game.TravelCountdownInProcess() is True and game.TravelPostCountdownInProcess() is False:
        session,members = group
        return _Observed(session,_address(station),kind,_address(origin) if origin is not None else None,
                         members,host_menu)


def _occupant(pc,pri,owner,pawn):
    """Resolve a possessed vehicle or weapon seat, never a nearby player.

    During possession the controller owns the seat. The stored character can
    have no controller or PRI of its own until BL2 puts it back on foot.
    """
    world = pc.WorldInfo
    if (pri.Class.Name!="WillowPlayerReplicationInfo" or pri.bDeleteMe or pri.WorldInfo!=world
            or pri.bIsSpectator or pri.bOnlySpectator or pri.bIsInactive or pri.bFromPreviousLevel
            or pri.bBot or owner.Class.Name!="WillowPlayerController" or owner.bDeleteMe
            or owner.WorldInfo!=world or owner.PlayerReplicationInfo!=pri
            or pawn.bDeleteMe or pawn.WorldInfo!=world or pawn.Controller!=owner
            or pawn.PlayerReplicationInfo not in (None,pri)):
        return None
    passenger = pawn.Class.Name=="WillowWeaponPawn"
    vehicle = pawn.MyVehicle if passenger else pawn
    index = pawn.MySeatIndex if passenger else 0
    if (vehicle is None or vehicle.Class.Name not in _VEHICLES or vehicle.bDeleteMe
            or vehicle.WorldInfo!=world or not _address(vehicle)
            or type(index) is not int or not 0<=index<16 or passenger and index==0):
        return None
    driver = pawn.Driver
    seats = getattr(vehicle,"Seats",())
    if seats:
        if index>=len(seats):
            return None
        seat = seats[index]
        if (seat.bExiting or seat.bSwitchingSeats or seat.SeatPawn not in (None,pawn)
                or passenger and seat.SeatPawn!=pawn):
            return None
        if driver is None:
            driver = seat.StoragePawn
        elif seat.StoragePawn not in (None,driver):
            return None
    elif passenger:
        return None
    if (driver is None or driver.Class.Name!="WillowPlayerPawn" or driver.bDeleteMe
            or driver.WorldInfo!=world or driver.Controller not in (None,owner)
            or driver.PlayerReplicationInfo not in (None,pri)
            or getattr(driver,"DrivenVehicle",None) not in (None,vehicle,pawn)
            or driver.InjuredState or not driver.GetHealth()>0):
        return None
    return driver,_address(vehicle),index


def _group(pc,game,origin,host_menu,*,level_exit=False):
    session = _session(pc)
    if (not session or not all(session) or session[-1]!=_address(game) or pc.IsPaused()
            or not host_menu and (pc.CurrentThirdPersonMovie is not None or pc.bViewingThirdPersonMenu)):
        return None
    world = pc.WorldInfo
    gri = world.GRI
    players = gri.PRIArray
    if (not valid_size(pc,len(players)) or game.NumPlayers!=len(players)
            or any(gri.PotentialDuels) or any(gri.ActiveDuels)):
        return None
    host_request = origin is not None and _address(origin)==_address(pc)
    members = []
    occupied = set()
    for pri in players:
        if (pri is None or pri.bIsSaving or not pri.bSaveGameLoaded
                or pri.InjuredState or pri.InjuredDeadState):
            return None
        owner = pri.Owner
        if owner is None or owner.TradeManager is not None:
            return None
        pawn = owner.Pawn
        depth = pri.bGFxMenuOpen
        allow = host_menu and _address(owner)!=_address(origin) and depth in (1,2)
        if (pawn is None or type(depth) is not int or (depth!=0 and not allow)
                or getattr(owner,"bReturningToMenu",False)):
            return None
        identity = _address(pri),_address(owner),_address(pawn)
        body,vehicle,seat = pawn,0,-1
        if pawn.Class.Name!="WillowPlayerPawn":
            if not level_exit:
                return None
            rider = _occupant(pc,pri,owner,pawn)
            if not rider:
                return None
            body,vehicle,seat = rider
            if (vehicle,seat) in occupied:
                return None
            occupied.add((vehicle,seat))
        elif owner==pc:
            if (pri!=pc.PlayerReplicationInfo or pri.bDeleteMe or pri.WorldInfo!=world
                    or pc.bDeleteMe or pawn.bDeleteMe
                    or pawn.WorldInfo!=world or pawn.Controller!=pc or pawn.PlayerReplicationInfo!=pri
                    or pawn.InjuredState or not pawn.GetHealth()>0):
                return None
        elif guest_pawn(pc,identity) is None:
            return None
        if respawning(owner,body):
            return None
        # bViewingThirdPersonMenu belongs to the character, never the vehicle.
        if ((origin is None or vehicle or host_request) and not allow
                and (owner.CurrentThirdPersonMovie is not None or owner.bViewingThirdPersonMenu
                     or body.bViewingThirdPersonMenu)):
            return None
        members.append((*identity,_address(body),vehicle,seat))
    # Leave ordinary host requests to the worker. Vehicle exits are native
    # countdowns and cannot produce an on-foot input ticket.
    if host_request and not occupied:
        return None
    if occupied and game.NumPlayers!=len(players):
        return None
    if any(0 in ids or len(set(ids))!=len(players) for ids in zip(*(m[:4] for m in members))):
        return None
    owners = {member[1] for member in members}
    initiator = None if origin is None else _address(origin)
    if _address(pc) in owners and (origin is None or initiator in owners):
        return session,tuple(members)


class HostMenu:
    """Exclude teammates' menu depths only during BL2's synchronous travel check.

    Never open/close a movie, synthesize a request or override BL2's return value.
    Install the unconditional post-hook first. Calls may be nested by the game.
    """
    def __init__(self):
        self.stack = []

    def begin(self, name, get_pc, game, args, allowed):
        self.stack.append((name,None))
        if allowed() is not True:
            return
        pc = get_pc()
        world = pc.WorldInfo
        players = tuple(world.GRI.PRIArray)
        if (_address(game)!=_address(world.Game) or game.Class.Name!="WillowCoopGameInfo"
                or game.TravelPostCountdownTime or game.NumPlayers!=len(players)
                or any(pri is None for pri in players)):
            return
        depths = tuple(p.bGFxMenuOpen for p in players)
        if not any(depths) or pc.bReturningToMenu or pc.IsLoadingMoviePlaying():
            return
        station = getattr(args,"StationDefinition",None)
        if station is not None and (not _address(station) or station.Class.Name not in _STATIONS):
            return
        origin = None if name=="TravelCountdown" else getattr(args,"InstigatingPlayer",None)
        # Some level exits omit the instigator even in InitiateTravel. Only
        # accept that native request with an explicit level-exit definition.
        exit_request = (name=="InitiateTravel" and station is not None
                        and station.Class.Name=="LevelTravelStationDefinition")
        if name=="TravelCountdown" or (origin is None and not exit_request):
            if not 1<=game.TravelCountdownTime<=5:
                return
            route = _observed_route(pc,game,host_menu=True)
            if not route or (station is not None and route.station!=_address(station)):
                return
            session,members = route.session,route.members
        else:
            level_exit = (station.Class.Name=="LevelTravelStationDefinition" if station is not None
                          else name=="CheckMapChangeConditions")
            group = _group(pc,game,origin,True,level_exit=level_exit)
            if not group:
                return
            session,members = group
        roster = tuple(map(_address,players))
        if (allowed() is not True or _session(pc)!=session or roster!=tuple(m[0] for m in members)
                or tuple(map(_address,world.GRI.PRIArray))!=roster
                or tuple(p.bGFxMenuOpen for p in players)!=depths):
            return
        stamp = tuple(map(_address,(pc,world,world.GRI,game)))
        changed = []
        self.stack[-1] = name,(stamp,changed)
        try:
            for pri,depth in zip(players,depths):
                if not depth:
                    continue
                changed.append((_address(pri),_address(pri.Owner),depth))
                pri.bGFxMenuOpen = 0
                if pri.bGFxMenuOpen!=0:
                    raise ValueError("Stato del menu non confermato.")
        except Exception:
            # Keep the stack entry for the unconditional post-hook.
            self._restore(get_pc,stamp,changed)
            self.stack[-1] = name,None
            raise

    def end(self, name, get_pc):
        if not self.stack or self.stack[-1][0]!=name:
            return
        _,change = self.stack.pop()
        if change is not None:
            self._restore(get_pc,*change)
            return len(change[1])

    @staticmethod
    def _restore(get_pc,stamp,changed):
        pc = get_pc()
        world = pc.WorldInfo
        if stamp!=tuple(map(_address,(pc,world,world.GRI,world.Game))):
            return
        # Resolve live records again. A player can leave during the native call.
        players = {_address(p):p for p in world.GRI.PRIArray if p is not None}
        failed = None
        for player,controller,depth in changed:
            try:
                pri = players.get(player)
                if (pri is None or pri.bDeleteMe or _address(pri.Owner)!=controller
                        or pri.Owner.bDeleteMe or _address(pri.Owner.PlayerReplicationInfo)!=player
                        or pri.bGFxMenuOpen!=0):
                    continue
                pri.bGFxMenuOpen = depth
                if pri.bGFxMenuOpen!=depth:
                    raise ValueError("Ripristino del menu non confermato.")
            except Exception as exc:
                failed = exc
        if failed is not None:
            raise failed


def _timer(game):
    timers = game.Timers
    if len(timers)>256:
        return None
    matches = [t for t in timers if t.FuncName==_NAME and _address(t.TimerObj)==_address(game)]
    if len(matches)==1 and game.IsTimerActive(_NAME,game):
        return matches[0]
    return None


def _running(timer,speed):
    return (timer is not None and not timer.bPaused and timer.TimerTimeDilation==speed
            and 0.<timer.Rate<=1.1)


def _host_in_menu(pc,ticket):
    return getattr(ticket,"movie",0) and (pc.CurrentThirdPersonMovie is not None
            or pc.PlayerReplicationInfo.bGFxMenuOpen or pc.bViewingThirdPersonMenu)


def _route(pc,game,ticket):
    remaining = game.TravelCountdownTime
    if type(remaining) is not int or not 1<=remaining<=5 or game.TravelPostCountdownTime:
        return None
    if isinstance(ticket,_Observed):
        try:
            return ticket if _observed_route(pc,game,host_menu=ticket.host_menu)==ticket else None
        except Exception:
            return None
    station = _address(game.TravelStationDef)
    instigator = _address(game.TravelInstigator)
    if station and station in ticket.station[4:6] and instigator in (0,ticket.identity[1]):
        return station,instigator


class FastTravel:
    """Worker tickets have priority over passive observation on the game thread."""
    def __init__(self):
        self._request = self._seen = self._changed = None
        self.host_menu = False
        self._observed = self._candidate = None
        self._used = False
        self._reported = False

    def arm(self,ticket):
        self._observed = self._candidate = None
        self._request = (ticket,monotonic())

    def cancel(self):
        self._request = None
        self._observed = self._candidate = None

    def _observe(self,pc):
        previous,self._candidate = self._candidate,None
        world = getattr(pc,"WorldInfo",None)
        if world is None or world.NetMode!=2 or world.Game is None:
            return
        game = world.Game
        remaining = game.TravelCountdownTime
        if remaining==0 and not game.TravelPostCountdownTime:
            self._used = self._reported = False
            return
        if self._used or type(remaining) is not int or not 2<=remaining<=5:
            return
        try:
            ticket = _observed_route(pc,game,host_menu=self.host_menu)
            timer = _timer(game) if ticket is not None else None
            if not _running(timer,1.):
                # Log at most once, late enough to ignore transient setup frames.
                if (remaining==2 and not self._reported and game.TravelInstigator is None
                        and game.TravelStationDef is not None
                        and game.TravelStationDef.Class.Name=="LevelTravelStationDefinition"):
                    self._reported = True
                    reason = ("Timer di viaggio non riconosciuto." if ticket is not None
                              else "Gruppo o stato del viaggio non confermati.")
                    return "Uscita tra mappe. "+reason+" Durata normale."
                return
            rate = timer.Rate
        except Exception as exc:
            if not self._reported:
                self._reported = True
                return "Viaggio del gruppo non verificato · "+type(exc).__name__+". Durata normale."
            return
        now = monotonic()
        if (previous and previous[0]==ticket and now-previous[1]<.4
                and previous[2]-remaining in (0,1) and previous[3]==rate):
            self._observed = ticket,now
            self._used = True
        else:
            self._candidate = ticket,now,remaining,rate

    def _current(self):
        return self._request or self._observed

    def update(self,get_pc,*,team=False):
        if team is not True or self._request is not None:
            self._observed = self._candidate = None
        elif self._changed is None:
            self._observed = None
            try:
                notice = self._observe(get_pc())
                if notice:
                    return notice
            except Exception:
                # Incomplete SDK data during loading must leave native timing intact.
                self._candidate = None
        request = self._current()
        if self._changed is None and (request is None or request is self._seen):
            return
        try:
            if self._changed is not None:
                ticket,started = self._changed
                pc = get_pc()
                game = _game(pc,ticket)
                if (game is not None and request is self._changed and _route(pc,game,ticket)
                        and monotonic()-started<1.):
                    return
                self._changed = None
                if game is not None:
                    timer = _timer(game)
                    if timer is not None and timer.TimerTimeDilation==FACTOR:
                        game.ResetTimerTimeDilation(_NAME,game)
                return
            self._seen = request
            ticket,started = request
            if monotonic()-started>.4:
                return
            pc = get_pc()
            game = _game(pc,ticket)
            route = _route(pc,game,ticket) if game is not None else None
            if not route:
                return
            if _host_in_menu(pc,ticket):
                return "Menu dell’host aperto. Durata normale."
            timer = _timer(game)
            if not _running(timer,1.) or self._current() is not request:
                return "Timer di viaggio non riconosciuto. Durata normale."
            rate = timer.Rate
            self._changed = request
            game.ModifyTimerTimeDilation(_NAME,FACTOR,game)
            # Reacquire the live host and timer after the native call. Never start a
            # countdown, call its callback or write the post-travel countdown.
            pc = get_pc()
            game = _game(pc,ticket)
            if game is None or self._current() is not request:
                return
            current = _timer(game)
            if not _running(current,FACTOR) or current.Rate!=rate:
                return "Accelerazione del timer non confermata."
            same = _route(pc,game,ticket)==route
            blocked = _host_in_menu(pc,ticket)
            if blocked or (isinstance(ticket,_Observed) and not same):
                game.ResetTimerTimeDilation(_NAME,game)
                self._changed = None
                return ("Menu dell’host aperto. Durata normale." if blocked
                        else "Gruppo o viaggio cambiati. Durata normale.")
            if (not same or game.TravelCountdownTime<=1
                    or monotonic()-started>.4 or self._current() is not request):
                return _BOOSTED
            try:
                game.TravelCountdownTime = 1
                if game.TravelCountdownTime==1:
                    return "Conto alla rovescia ridotto a 1. Ultimo scatto gestito da BL2."
            except Exception:
                # Read-only SDK properties still benefit from timer dilation.
                pass
            return _BOOSTED
        except Exception as exc:
            return "Timer di viaggio non verificato · "+type(exc).__name__
