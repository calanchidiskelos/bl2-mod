"""Assist native travel only from game-thread hooks on an opted-in host."""
from dataclasses import dataclass
from time import monotonic

from .coop import guest_pawn, respawning, valid_size
from .session_tools import connections_ready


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


def _observed_route(pc,game,*,host_menu=False,check_trade=False):
    """Watch native guest travel and level exits without an on-foot host ticket."""
    origin,station = game.TravelInstigator,game.TravelStationDef
    if (not _address(station) or game.Class.Name!="WillowCoopGameInfo" or game.TravelPostCountdownTime):
        return None
    kind = station.Class.Name
    if kind not in _STATIONS:
        return None
    # BL2 can clear the guest controller when its station movie closes.
    # Accept an anonymous station timer only through the opted-in host hooks,
    # with a concrete destination, stable connections and a native countdown.
    station_user = None
    if kind=="FastTravelStationDefinition" and host_menu:
        players = pc.WorldInfo.GRI.PRIArray
        if getattr(station,"bSendOnly",False) or not _settled(pc.WorldInfo,players):
            return None
        if origin is None:
            users = _station_users(players)
            if len(users)>1:
                return None
            origin = next(iter(users),None)
        if origin is not None:
            station_user = _station_screen(pc,players,origin,station,countdown=True)
    if origin is None:
        if kind!="LevelTravelStationDefinition" and not host_menu:
            return None
    elif _address(origin)==_address(pc) and kind!="LevelTravelStationDefinition":
        return None
    group = _group(pc,game,origin,host_menu,level_exit=kind=="LevelTravelStationDefinition",
                   station_user=station_user,check_trade=check_trade,observed=True)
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


def _station_users(players):
    # A precheck can omit InstigatingPlayer. Never pick the nearest player.
    return tuple(p.Owner for p in players if p is not None and p.Owner is not None
                 and getattr(p.Owner,"bUsingFastTravelStation",False) is True)


def _station_screen(pc,players,player,station,*,countdown=False):
    origin = _address(player)
    if not origin or origin==_address(pc):
        return None
    pri = next((p for p in players if p is not None and _address(p.Owner)==origin),None)
    if pri is None or type(pri.bGFxMenuOpen) is not int or not 1<=pri.bGFxMenuOpen<=255:
        return None
    owner = pri.Owner
    if (getattr(owner,"bUsingVehicleSpawnStation",False)
            or getattr(owner,"bCinematicMode",False) or getattr(owner,"bIsTyping",False)
            or getattr(owner,"bStatusMenuOpen",False) or _shopping(owner)
            or owner.TradeManager is not None
            or not (_settled(pc.WorldInfo,players) if countdown else connections_ready(pc.WorldInfo,players))):
        return None
    if station is not None and (not _address(station) or station.Class.Name!="FastTravelStationDefinition"
                                or getattr(station,"bSendOnly",False)):
        return None
    using = getattr(owner,"bUsingFastTravelStation",False) is True
    movie = owner.CurrentThirdPersonMovie
    if movie is not None:
        if (not using or pri.bGFxMenuOpen!=1
                or getattr(getattr(movie,"Class",None),"Name",None)!="FastTravelStationGFxMovie"
                or not _address(movie) or _address(getattr(movie,"WPCOwner",None))!=origin
                or getattr(movie,"bClosing",True)):
            return None
    elif not using:
        return None
    return origin,_address(station),_address(movie),pri.bGFxMenuOpen


def _station_user(pc,players,name,args):
    if name not in ("CheckMapChangeConditions","InitiateTravel"):
        return None
    origin = getattr(args,"InstigatingPlayer",None)
    if origin is None and name=="CheckMapChangeConditions":
        users = _station_users(players)
        if len(users)!=1:
            return None
        origin = users[0]
    return _station_screen(pc,players,origin,getattr(args,"StationDefinition",None))


def _shopping(owner):
    return (getattr(owner,"bIsShopping",False) is True
            or getattr(owner,"bUsingVendingMachine",False) is True)


def _settled(world,players):
    # connections_ready intentionally rejects an active countdown. During its
    # native callback we still need a stable roster and no outstanding joins.
    if not world.Game.TravelCountdownTime:
        return connections_ready(world,players)
    connections = getattr(getattr(world,"NetDriver",None),"ClientConnections",None)
    return ((connections is None or len(connections)==len(players)-1)
            and not any(getattr(world.Game,name,0) for name in (
                "NumTravellingPlayers","NumPendingPlayers","NumSpectators","NumBots")))


def _group(pc,game,origin,host_menu,*,level_exit=False,station_user=None,check_trade=False,observed=False):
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
        if owner is None:
            return None
        pawn = owner.Pawn
        depth = pri.bGFxMenuOpen
        trading = owner.TradeManager is not None
        shop = _shopping(owner)
        if trading and (not check_trade or owner==pc or shop):
            return None
        if _address(owner)==_address(origin):
            if trading or shop:
                return None
            allow = host_menu and station_user is not None and station_user[0]==_address(owner) and depth==station_user[3]
        elif shop or trading:
            if (not host_menu or not _settled(world,players) or pawn is None
                    or pawn.Class.Name!="WillowPlayerPawn" or getattr(owner,"bCinematicMode",False)
                    or getattr(owner,"bUsingFastTravelStation",False)
                    or getattr(owner,"bUsingVehicleSpawnStation",False)):
                return None
            # A vendor can stack several purchase, sale or buyback screens.
            # A trade is admitted ONLY for validating a possible cancellation.
            allow = type(depth) is int and 1<=depth<=255
        else:
            allow = host_menu and (depth in (1,2) or (
                type(depth) is int and 3<=depth<=255 and _settled(world,players)
                and (getattr(owner,"bStatusMenuOpen",False) is True
                     or getattr(owner,"bWantsToShowPauseMenu",False) is True
                     or owner.CurrentThirdPersonMovie is None and not getattr(owner,"bIsShopping",False))
                and not getattr(owner,"bCinematicMode",False)
                and not getattr(owner,"bUsingVehicleSpawnStation",False)))
        if (pawn is None or type(depth) is not int or (depth!=0 and not allow)
                or getattr(owner,"bReturningToMenu",False)):
            return None
        identity = _address(pri),_address(owner),_address(pawn)
        body,vehicle,seat = pawn,0,-1
        if pawn.Class.Name!="WillowPlayerPawn":
            # A verified rider elsewhere in the party need not exit the
            # vehicle for a guest on foot to operate a fast travel station.
            if not level_exit and (not host_menu or (origin is None and not observed) or owner==origin
                                   or host_request or not _settled(world,players)):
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
        members.append((*identity,_address(body),vehicle,seat,depth if shop else None))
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


def _trade_route(pc,game,name,args,*,check_trade):
    """Require the actual request or an active native countdown, never a preflight."""
    if name=="InitiateTravel":
        origin = getattr(args,"InstigatingPlayer",None)
        station = getattr(args,"StationDefinition",None)
        if (game.TravelCountdownTime or game.TravelCountdownInProcess() is not False
                or game.TravelPostCountdownInProcess() is not False):
            return None
    elif name=="TravelCountdown" and 1<=game.TravelCountdownTime<=5:
        origin,station = game.TravelInstigator,game.TravelStationDef
    else:
        return None
    if (not _address(origin) or _address(origin)==_address(pc)
            or game.TravelPostCountdownTime or pc.bReturningToMenu or pc.IsLoadingMoviePlaying()):
        return None
    players = pc.WorldInfo.GRI.PRIArray
    if not _settled(pc.WorldInfo,players):
        return None
    user = _station_user(pc,players,name,args)
    if station is None:
        # InitiateTravel accepts either the definition or an FName. A name
        # alone is insufficient unless its sender is using the travel station.
        destination = getattr(args,"StationDefinitionName",None)
        if (name!="InitiateTravel" or not user or type(destination) is not str
                or not 1<=len(destination)<=255 or destination.casefold()=="none"
                or not destination[0].isalnum()
                or not all(c.isalnum() or c in "._-" for c in destination)):
            return None
    else:
        destination = _address(station)
        if not destination or station.Class.Name not in _STATIONS or getattr(station,"bSendOnly",False):
            return None
    if name=="TravelCountdown":
        route = _observed_route(pc,game,host_menu=True,check_trade=check_trade)
        if not route or route.initiator!=_address(origin) or route.station!=_address(station):
            return None
        group = route.session,route.members
    else:
        level_exit = station is not None and station.Class.Name=="LevelTravelStationDefinition"
        group = _group(pc,game,origin,True,level_exit=level_exit,
                       station_user=user,check_trade=check_trade)
        if not group:
            return None
    return *group,_address(origin),destination,user


def _open_offer(pc,players):
    """One reciprocal guest pair, in TMS_Trading with no mutual commitment."""
    pair = [p for p in players if p.Owner.TradeManager is not None]
    if len(pair)!=2:
        return None
    pair.sort(key=_address)
    managers = tuple(p.Owner.TradeManager for p in pair)
    keys = tuple(map(_address,managers))
    if not all(keys) or keys[0]==keys[1]:
        return None
    for i,m in enumerate(managers):
        other = pair[1-i]
        # bAccepted can describe the invitation itself. Check the live states
        # of both offers. Neither duels nor two TradeReady sides are eligible.
        status,stance,partner = m.Status,m.Stance,m.PartnerStance
        if (any(not isinstance(v,int) or isinstance(v,bool) for v in (status,stance,partner))
                or status!=3 or stance not in (0,1) or partner not in (0,1)
                or stance==partner==1 or partner!=managers[1-i].Stance):
            return None
        if (m.Class.Name!="WillowTradeManager" or getattr(m,"bDeleteMe",False)
                or getattr(m,"WorldInfo",pc.WorldInfo)!=pc.WorldInfo
                or getattr(m,"Owner",pair[i].Owner)!=pair[i].Owner
                or _address(m.Partner)!=keys[1-i] or _address(m.PartnerPRI)!=_address(other)
                or _address(m.PartnerWPC)!=_address(other.Owner) or m.DuelInfo is not None
                or m.bInitialized is not True
                or m.UnresolvedFlags!=0 or m.IsTradeInitialized() is not True
                or m.IsDueling() is not False or m.IsResolving() is not False):
            return None
    return tuple(zip(map(_address,pair),keys)),managers[0]


class HostMenu:
    """Exclude teammates' menu depths only during BL2's synchronous travel check.

    Never open/close a movie, synthesize a request or override BL2's return value.
    Install the unconditional post-hook first. Calls may be nested by the game.
    """
    def __init__(self):
        self.stack = []
        self._masked = self._station = self._skipped = 0
        self._outcome = None
        self.refusal = None
        self._pending_trade = None
        self._cancelling = False

    def diagnostics(self):
        """Outer menu checks only. A mask never implies that travel succeeded."""
        return self._masked,self._station,self._skipped

    def _cancel_offer(self,name,get_pc,game,args,allowed,pc):
        # No player references survive this callback. A delayed cancellation
        # must not be submitted a second time, even through a nested hook.
        try:
            route = _trade_route(pc,game,name,args,check_trade=True)
            if not route:
                return False
            initial = _open_offer(pc,pc.WorldInfo.GRI.PRIArray)
            if not initial or self._pending_trade==(route[0],initial[0]) or allowed() is not True:
                return False
            pc = get_pc()
            if _trade_route(pc,game,name,args,check_trade=True)!=route:
                return False
            offer = _open_offer(pc,pc.WorldInfo.GRI.PRIArray)
            if not offer or offer[0]!=initial[0]:
                return False
            keys,manager = offer
            stamp = route[0],keys
            if self._pending_trade==stamp:
                return False
            self._pending_trade = stamp
            self._cancelling = True
            try:
                manager.CancelTrade()
            finally:
                self._cancelling = False
            # The native action can synchronously change both menus or may
            # still be pending. Do not hide a menu until both managers detach.
            if allowed() is not True or _trade_route(get_pc(),game,name,args,check_trade=False)!=route:
                return False
            self._pending_trade = None
            return True
        except Exception:
            return False

    def begin(self, name, get_pc, game, args, allowed):
        if not self.stack:
            self._outcome = self.refusal = None
        self.stack.append((name,None))
        if (self._cancelling or name not in ("InitiateTravel","CheckMapChangeConditions","TravelCountdown")
                or allowed() is not True):
            return
        pc = get_pc()
        world = pc.WorldInfo
        players = tuple(world.GRI.PRIArray)
        if (_address(game)!=_address(world.Game) or game.Class.Name!="WillowCoopGameInfo"
                or game.TravelPostCountdownTime or game.NumPlayers!=len(players)
                or any(pri is None for pri in players)):
            return
        depths = tuple(p.bGFxMenuOpen for p in players)
        trading = any(p.Owner is not None and p.Owner.TradeManager is not None for p in players)
        if not trading:
            self._pending_trade = None
        if not any(depths) and not trading:
            return
        if self._outcome is None and any(depths):
            self._outcome = "skipped"
        if pc.bReturningToMenu or pc.IsLoadingMoviePlaying():
            self.refusal = "caricamento o ritorno al menu"
            return
        if not _settled(world,players):
            self.refusal = "ingresso o cambio mappa in corso"
            return
        if trading:
            if not self._cancel_offer(name,get_pc,game,args,allowed,pc):
                self.refusal = "scambio non ancora concluso"
                return
            pc = get_pc()
            world = pc.WorldInfo
            players = tuple(world.GRI.PRIArray)
            depths = tuple(p.bGFxMenuOpen for p in players)
            if not any(depths):
                return
        self.refusal = "stazione o richiesta non riconosciuta"
        station_user = None
        station = getattr(args,"StationDefinition",None)
        if station is not None and (not _address(station) or station.Class.Name not in _STATIONS):
            return
        origin = None if name=="TravelCountdown" else getattr(args,"InstigatingPlayer",None)
        # Some level exits omit the instigator even in InitiateTravel. Only
        # accept that native request with an explicit level-exit definition.
        exit_request = (name=="InitiateTravel" and station is not None
                        and station.Class.Name=="LevelTravelStationDefinition")
        precheck = (name=="CheckMapChangeConditions" and origin is None and station is None
                    and not game.TravelCountdownTime and connections_ready(world,players))
        if precheck:
            users = _station_users(players)
            if len(users)>1:
                self.refusal = "più giocatori alla stazione"
                return
            origin = next(iter(users),None)
        countdown = name=="TravelCountdown" or (origin is None and not exit_request and not precheck)
        if countdown:
            self.refusal = "conto alla rovescia o destinazione non confermati"
            if not 1<=game.TravelCountdownTime<=5:
                return
            route = _observed_route(pc,game,host_menu=True)
            if not route or (station is not None and route.station!=_address(station)):
                return
            session,members = route.session,route.members
        else:
            station_user = _station_user(pc,players,name,args)
            level_exit = (station.Class.Name=="LevelTravelStationDefinition" if station is not None
                          else name=="CheckMapChangeConditions" and origin is not None and not station_user)
            group = _group(pc,game,origin,True,level_exit=level_exit,station_user=station_user)
            if not group:
                if any(p.bIsSaving or not p.bSaveGameLoaded for p in players):
                    self.refusal = "salvataggio o caricamento personaggio"
                elif any(p.InjuredState or p.InjuredDeadState for p in players):
                    self.refusal = "giocatore a terra o in attesa di rientro"
                elif origin is not None and not station_user and any(
                        p.Owner==origin and p.bGFxMenuOpen for p in players):
                    self.refusal = "menu dell’iniziatore non riconosciuto come stazione"
                else:
                    self.refusal = "gruppo, veicolo o menu non confermati"
                return
            session,members = group
        self.refusal = "sessione o menu cambiati durante il controllo"
        roster = tuple(map(_address,players))
        if (allowed() is not True or _session(pc)!=session or not _settled(world,players)
                or precheck and _station_users(players)!=users):
            return
        if (station_user or precheck or countdown or any(d>2 for d in depths)
                or any(member[-1] is not None for member in members)):
            if countdown:
                if (not 1<=game.TravelCountdownTime<=5 or _observed_route(pc,game,host_menu=True)!=route):
                    return
            elif (_station_user(pc,players,name,args)!=station_user
                    or _group(pc,game,origin,True,level_exit=level_exit,
                              station_user=station_user)!=(session,members)):
                return
        if (roster!=tuple(m[0] for m in members)
                or tuple(map(_address,world.GRI.PRIArray))!=roster
                or tuple(p.bGFxMenuOpen for p in players)!=depths or _session(pc)!=session):
            return
        stamp = tuple(map(_address,(pc,world,world.GRI,game,world.CommittedPersistentLevel)))
        changed = []
        self.stack[-1] = name,(stamp,changed)
        try:
            for pri,depth,member in zip(players,depths,members):
                if not depth:
                    continue
                changed.append((_address(pri),_address(pri.Owner),depth,member[-1] is not None))
                pri.bGFxMenuOpen = 0
                if pri.bGFxMenuOpen!=0:
                    raise ValueError("Stato del menu non confermato.")
            if station_user:
                self._outcome = "station"
            elif self._outcome!="station":
                self._outcome = "masked"
        except Exception:
            # Keep the stack entry for the unconditional post-hook.
            self._restore(get_pc,stamp,changed)
            self.stack[-1] = name,None
            raise

    def end(self, name, get_pc):
        if not self.stack or self.stack[-1][0]!=name:
            return
        _,change = self.stack.pop()
        if not self.stack and self._outcome is not None:
            if self._outcome=="skipped":
                self._skipped = min(65535,self._skipped+1)
            else:
                self.refusal = None
                self._masked = min(65535,self._masked+1)
                if self._outcome=="station":
                    self._station = min(65535,self._station+1)
            self._outcome = None
        if change is not None:
            self._restore(get_pc,*change)
            return len(change[1])

    @staticmethod
    def _restore(get_pc,stamp,changed):
        pc = get_pc()
        world = pc.WorldInfo
        if stamp!=tuple(map(_address,(pc,world,world.GRI,world.Game,world.CommittedPersistentLevel))):
            return
        # Resolve live records again. A player can leave during the native call.
        players = {_address(p):p for p in world.GRI.PRIArray if p is not None}
        failed = None
        for player,controller,depth,shop in changed:
            try:
                pri = players.get(player)
                if (pri is None or pri.bDeleteMe or _address(pri.Owner)!=controller
                        or pri.Owner.bDeleteMe or _address(pri.Owner.PlayerReplicationInfo)!=player
                        or pri.bGFxMenuOpen!=0 or shop and not _shopping(pri.Owner)):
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
                if (remaining==2 and not self._reported and game.TravelStationDef is not None
                        and (game.TravelInstigator is None and
                             game.TravelStationDef.Class.Name=="LevelTravelStationDefinition"
                             or self.host_menu and game.TravelStationDef.Class.Name=="FastTravelStationDefinition")):
                    self._reported = True
                    reason = ("Timer di viaggio non riconosciuto." if ticket is not None
                              else "Gruppo o stato del viaggio non confermati.")
                    label = ("Stazione di viaggio." if game.TravelStationDef.Class.Name=="FastTravelStationDefinition"
                             else "Uscita tra mappe.")
                    return label+" "+reason+" Durata normale."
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
