"""Accelerate one verified UE3 travel timer. Only update() touches SDK objects."""
from dataclasses import dataclass
from time import monotonic

from .coop import guest_pawn, valid_size


FACTOR = 32.
_NAME = "TravelCountdown"
_BOOSTED = "Conto alla rovescia accelerato."


def _address(obj):
    return obj._get_address() if obj is not None else 0


@dataclass(frozen=True)
class _Observed:
    session: tuple
    station: int
    kind: str
    initiator: int | None
    members: tuple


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


def _observed_route(pc,game):
    """Observe a guest request or a level exit that BL2 did not attribute to anyone."""
    origin,station = game.TravelInstigator,game.TravelStationDef
    if (not _address(station) or game.Class.Name!="WillowCoopGameInfo" or game.TravelPostCountdownTime):
        return None
    kind = station.Class.Name
    if kind not in ("LevelTravelStationDefinition","FastTravelStationDefinition"):
        return None
    # BL2 can leave TravelInstigator empty throughout a normal [E] exit.
    # Never infer a player from proximity or apply this exception to fast travel.
    if origin is None:
        if kind!="LevelTravelStationDefinition":
            return None
    elif _address(origin)==_address(pc):
        return None
    session = _session(pc)
    if (not session or not all(session) or session[-1]!=_address(game) or pc.IsPaused()
            or pc.CurrentThirdPersonMovie is not None or pc.bViewingThirdPersonMenu):
        return None
    world = pc.WorldInfo
    gri = world.GRI
    players = gri.PRIArray
    if not valid_size(pc,len(players)) or any(gri.PotentialDuels) or any(gri.ActiveDuels):
        return None
    if origin is None and (game.NumPlayers!=len(players) or game.TravelCountdownInProcess() is not True
                           or game.TravelPostCountdownInProcess() is not False):
        return None
    members = []
    for pri in players:
        if (pri is None or pri.bGFxMenuOpen!=0 or pri.bIsSaving or not pri.bSaveGameLoaded
                or pri.InjuredState or pri.InjuredDeadState):
            return None
        owner = pri.Owner
        if owner is None or owner.TradeManager is not None:
            return None
        pawn = owner.Pawn
        if origin is None and (owner.CurrentThirdPersonMovie is not None or owner.bViewingThirdPersonMenu
                               or pawn is None or pawn.bViewingThirdPersonMenu):
            return None
        identity = _address(pri),_address(owner),_address(pawn)
        if owner==pc:
            if (pri!=pc.PlayerReplicationInfo or pri.bDeleteMe or pri.WorldInfo!=world
                    or pc.bDeleteMe or pawn is None or pawn.bDeleteMe or pawn.Class.Name!="WillowPlayerPawn"
                    or pawn.WorldInfo!=world or pawn.Controller!=pc or pawn.PlayerReplicationInfo!=pri
                    or pawn.InjuredState or not pawn.GetHealth()>0):
                return None
        elif guest_pawn(pc,identity) is None:
            return None
        members.append(identity)
    if any(0 in ids or len(set(ids))!=len(players) for ids in zip(*members)):
        return None
    owners = {member[1] for member in members}
    initiator = None if origin is None else _address(origin)
    if _address(pc) in owners and (origin is None or initiator in owners):
        return _Observed(session,_address(station),kind,initiator,tuple(members))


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
            return ticket if _observed_route(pc,game)==ticket else None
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
            ticket = _observed_route(pc,game)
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
