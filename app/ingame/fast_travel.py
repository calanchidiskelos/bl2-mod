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
class _Guest:
    session: tuple
    station: int
    initiator: int
    members: tuple


def _session(pc):
    world = pc.WorldInfo
    if world.NetMode==2 and not len(world.PreparingLevelNames):
        return tuple(map(_address,(pc,pc.Pawn,world,world.GRI,world.CommittedPersistentLevel,world.Game)))


def _game(pc,ticket):
    if isinstance(ticket,_Guest):
        expected = ticket.session
    else:
        level,player,pawn,world_id,gri = ticket.identity
        expected = player,pawn,world_id,gri,level[1],ticket.game
    if _session(pc)==expected:
        return pc.WorldInfo.Game


def _guest_route(pc,game):
    """Observe only a native travel request already attributed to a connected guest."""
    origin,station = game.TravelInstigator,game.TravelStationDef
    if (origin is None or _address(origin)==_address(pc) or not _address(station)
            or station.Class.Name not in ("LevelTravelStationDefinition","FastTravelStationDefinition")
            or game.Class.Name!="WillowCoopGameInfo" or game.TravelPostCountdownTime):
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
    members = []
    for pri in players:
        if (pri is None or pri.bGFxMenuOpen or pri.bIsSaving or not pri.bSaveGameLoaded
                or pri.InjuredState or pri.InjuredDeadState):
            return None
        owner = pri.Owner
        if owner is None or owner.TradeManager is not None:
            return None
        pawn = owner.Pawn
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
    if _address(pc) in owners and _address(origin) in owners:
        return _Guest(session,_address(station),_address(origin),tuple(members))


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
    if isinstance(ticket,_Guest):
        try:
            return ticket if _guest_route(pc,game)==ticket else None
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
        self._guest = self._candidate = None
        self._used = False

    def arm(self,ticket):
        self._guest = self._candidate = None
        self._request = (ticket,monotonic())

    def cancel(self):
        self._request = None
        self._guest = self._candidate = None

    def _observe_guest(self,pc):
        # A missing instigator on a level exit cannot be attributed to a guest.
        # Never infer one from proximity or initiate a trip on their behalf.
        previous,self._candidate = self._candidate,None
        world = getattr(pc,"WorldInfo",None)
        if world is None or world.NetMode!=2 or world.Game is None:
            return
        game = world.Game
        remaining = game.TravelCountdownTime
        if remaining==0 and not game.TravelPostCountdownTime:
            self._used = False
            return
        if self._used or type(remaining) is not int or not 2<=remaining<=5:
            return
        ticket = _guest_route(pc,game)
        if ticket is None or not _running(_timer(game),1.):
            return
        now = monotonic()
        if previous and previous[0]==ticket and now-previous[1]<.4:
            self._guest = ticket,now
            self._used = True
        else:
            self._candidate = ticket,now

    def _current(self):
        return self._request or self._guest

    def update(self,get_pc,*,team=False):
        if team is not True or self._request is not None:
            self._guest = self._candidate = None
        elif self._changed is None:
            self._guest = None
            try:
                self._observe_guest(get_pc())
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
            if blocked or (isinstance(ticket,_Guest) and not same):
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
