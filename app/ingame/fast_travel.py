"""Accelerate one verified UE3 travel timer. Only update() touches SDK objects."""
from time import monotonic


FACTOR = 32.
_NAME = "TravelCountdown"
_BOOSTED = "Conto alla rovescia accelerato."


def _address(obj):
    return obj._get_address() if obj is not None else 0


def _game(pc,ticket):
    level,player,pawn,world_id,gri = ticket.identity
    world = pc.WorldInfo
    if (_address(pc)!=player or _address(pc.Pawn)!=pawn or _address(world)!=world_id
            or world.NetMode!=2 or len(world.PreparingLevelNames)
            or _address(world.GRI)!=gri or _address(world.CommittedPersistentLevel)!=level[1]
            or _address(world.Game)!=ticket.game):
        return None
    return world.Game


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


def _route(game,ticket):
    remaining = game.TravelCountdownTime
    if type(remaining) is not int or not 1<=remaining<=5 or game.TravelPostCountdownTime:
        return None
    station = _address(game.TravelStationDef)
    instigator = _address(game.TravelInstigator)
    if station and station in ticket.station[4:6] and instigator in (0,ticket.identity[1]):
        return station,instigator


class FastTravel:
    """The worker publishes a scalar ticket only after observing the native countdown."""
    def __init__(self):
        self._request = self._seen = self._changed = None

    def arm(self,ticket):
        self._request = (ticket,monotonic())

    def cancel(self):
        self._request = None

    def update(self,get_pc):
        request = self._request
        if self._changed is None and (request is None or request is self._seen):
            return
        try:
            if self._changed is not None:
                ticket,started = self._changed
                game = _game(get_pc(),ticket)
                if (game is not None and request is self._changed and _route(game,ticket)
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
            route = _route(game,ticket) if game is not None else None
            if not route:
                return
            if _host_in_menu(pc,ticket):
                return "Menu dell’host aperto. Durata normale."
            timer = _timer(game)
            if not _running(timer,1.) or self._request is not request:
                return "Timer di viaggio non riconosciuto. Durata normale."
            rate = timer.Rate
            self._changed = request
            game.ModifyTimerTimeDilation(_NAME,FACTOR,game)
            # Reacquire the live host and timer after the native call. Never start a
            # countdown, call its callback or write the post-travel countdown.
            pc = get_pc()
            game = _game(pc,ticket)
            if game is None or self._request is not request:
                return
            current = _timer(game)
            if not _running(current,FACTOR) or current.Rate!=rate:
                return "Accelerazione del timer non confermata."
            if _host_in_menu(pc,ticket):
                game.ResetTimerTimeDilation(_NAME,game)
                self._changed = None
                return "Menu dell’host aperto. Durata normale."
            if (_route(game,ticket)!=route or game.TravelCountdownTime<=1
                    or monotonic()-started>.4 or self._request is not request):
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
