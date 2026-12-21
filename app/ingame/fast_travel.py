"""Accelerate one verified UE3 travel timer. Only update() touches SDK objects."""
from time import monotonic


FACTOR = 32.
_NAME = "TravelCountdown"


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


def _matches(game,ticket):
    return (1<=game.TravelCountdownTime<=5 and not game.TravelPostCountdownTime
            and _address(game.TravelStationDef) in ticket.station[4:6]
            and _address(game.TravelInstigator) in (0,ticket.identity[1]))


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
                if (game is not None and request is self._changed and _matches(game,ticket)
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
            game = _game(get_pc(),ticket)
            if game is None or not _matches(game,ticket):
                return
            timer = _timer(game)
            if (timer is None or timer.bPaused or timer.TimerTimeDilation!=1.
                    or not 0.<timer.Rate<=1.1 or self._request is not request):
                return "Timer di viaggio non riconosciuto. Durata normale."
            # Leave all checks, timer callbacks and post-travel logic to BL2.
            self._changed = request
            game.ModifyTimerTimeDilation(_NAME,FACTOR,game)
            current = _timer(game)
            if current is not None and current.TimerTimeDilation==FACTOR:
                return "Conto alla rovescia accelerato."
            return "Accelerazione del timer non confermata."
        except Exception as exc:
            return "Timer di viaggio non verificato · "+type(exc).__name__
