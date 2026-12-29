"""Offline smoke test of the real handlers. Never start a Monitor or inspect BL2."""
from contextlib import contextmanager
from types import SimpleNamespace as Record

from . import server_frontend
from .bridge import Bridge
from .events import BLOCK, Events, Phase
from .menu import Menu
from .runtime import Runtime
from .server_mode import _PLAN
from .version import VERSION


def _require(condition):
    if not condition:
        raise RuntimeError("Prova degli eventi non superata.")


@contextmanager
def _session(driver=None, *, frontend=False):
    requests, errors = [], []
    host = Record(WorldInfo=Record(NetMode=2))
    engine = Record(GamePlayers=[Record(Actor=host)])
    objects = Record(find_object=lambda *_: engine)
    log = Record(info=lambda _: None, warning=errors.append, error=errors.append)
    events = Events(driver)
    runtime = Runtime(probe=lambda *_: _require(False))
    ui = None
    try:
        # Record menu requests without scheduling any operation on the game.
        runtime.request = lambda *args: requests.append(args) or True
        ui = Bridge(runtime, Menu(runtime), objects, events, log)
        ui.start(monitor=False)
        front, title = server_frontend.Frontend(), server_frontend.TitleScreen()
        if frontend:
            # Bind exactly what a paired Monitor observes without connecting
            # to the Monitor, polling a save or advancing the menu.
            _require(front.bind(ui._bind))
            title.bind(ui._bind)
            _require(title.ready)
        _require(not errors)
        _require(runtime.chat_filter_available and runtime.lobby.available)
        _require(_PLAN["rank50"][1] is True and "dialog_skip" not in _PLAN)
        _require(not runtime.commands_only and not runtime.rank50)
        yield Record(ui=ui, host=host, events=events, requests=requests, front=front, title=title)
        _require(not errors)
    finally:
        if ui is not None:
            ui.shutdown(exiting=True)
        else:
            runtime.close(timeout=1.)
    _require(events.closed and not events.handlers and not runtime._worker.is_alive())


def _exercise(session, emit):
    ui = session.ui
    ui.runtime._session_options["commands_only"] = True
    for rpc in ("ServerSay", "ServerTeamSay"):
        _require(emit("Engine.PlayerController:" + rpc, Phase.PRE,
                      session.host, Record(msg="offline")) is BLOCK)
    key = "WillowGame.FrontendGFxMovie:SharedHandleInputKey"
    for code in (0, 1, 0):
        _require(emit(key, Phase.PRE, None, Record(ukey="F8", uevent=code)) == (BLOCK, True))
    _require(not ui.controls.opened and session.requests == [("status", None)])
    ui._frames.start = 1
    ui._frames.ai_pending = 0
    emit("WillowGame.WillowAIPawn:PostBeginPlay", Phase.POST, None, None)
    _require(ui._frames.ai_pending == 1)
    damage = "WillowGame.WillowAIPawn:TakeDamage"
    for name in (damage, "WillowGame.WillowPawn:DropLootOnDeath",
                 "WillowGame.WillowPlayerController:PickupPickupable",
                 "WillowGame.WillowGameInfo:TravelCountdown"):
        _require({p for n,p,_ in session.events.handlers if n==name}
                 == {Phase.PRE, Phase.POST_UNCONDITIONAL})
    # Both observers must pass the call through. A successful registration
    # alone cannot tell whether the driver actually dispatched either phase.
    calls = []
    target, args = Record(), Record(Damage=42., InstigatedBy=session.host)
    original = ui._frames.hits
    try:
        ui._frames.hits = Record(begin=lambda pawn,params,seats: calls.append((pawn,params,seats)),
                                 end=lambda pawn,sdk,params: calls.append((pawn,sdk is ui.sdk,params)))
        _require(emit(damage, Phase.PRE, target, args) is None)
        _require(emit(damage, Phase.POST_UNCONDITIONAL, target, args) is None)
        _require(calls == [(target,args,None),(target,True,args)] and args.Damage == 42.)
    finally:
        ui._frames.hits = original


def self_test():
    with _session() as session:
        count = len(session.events.handlers)
        _exercise(session, session.events.replay)
    return dict(version=VERSION, handlers=count, preset=list(_PLAN),
                simulated=["ServerSay", "ServerTeamSay", "F8", "PostBeginPlay", "TakeDamage"])


def inventory():
    """Ordered gameplay registrations, excluding loader startup and the bl2 command."""
    with _session(frontend=True) as session:
        return tuple((name, phase.name, ident) for name, phase, ident in session.events.handlers)


def driver_test(driver):
    """Exercise a standalone test driver, including the Monitor's passive observers."""
    with _session(driver, frontend=True) as session:
        handlers = session.events.handlers
        _exercise(session, driver.emit)
        _require(driver.emit("WillowGame.WillowUIInteraction:InputKey", Phase.PRE,
                             None, Record(Key="F8", Event=1)) == (BLOCK, True))

        # A disabled collection still pushes a scope that the unconditional
        # post handler must unwind, even if another handler blocked the pickup.
        pickup = "WillowGame.WillowPlayerController:PickupPickupable"
        stack = session.ui.runtime._containers.party.stack
        driver.emit(pickup, Phase.PRE, session.host, Record())
        _require(len(stack) == 1)
        driver.emit(pickup, Phase.POST_UNCONDITIONAL, session.host, Record())
        _require(not stack)

        movie = Record(_get_address=lambda: 1)
        driver.emit("WillowGame.WillowGFxMoviePressStart:extBeginWait", Phase.POST, movie, None)
        _require(session.title.address == 1 and not session.title.done)
        driver.emit("WillowGame.WillowGFxMoviePressStart:OnClose", Phase.PRE, movie, None)
        _require(session.title.done)
        menu = Record(Class=Record(Name="FrontendGFxMovie"), _get_address=lambda: 2)
        items = menu.TheList = Record(MyOwnerMovie=menu, _get_address=lambda: 3)
        driver.emit("WillowGame.WillowScrollingList:AddListItem", Phase.PRE, items,
                    Record(EventID=0, bDisabled=False))
        _require(session.front._enabled == (2, 3))
        driver.emit("WillowGame.WillowScrollingList:ClearListItems", Phase.PRE, items, None)
        _require(session.front._enabled is None)
        driver.invoke("bl2", "bl2 stato", 3)
        _require(session.ui.pending == ("command", "bl2 stato"))

    return dict(handlers=len(handlers), events=len({name for name, _, _ in handlers}),
                commands=1, **{phase.name.lower(): sum(p is phase for _, p, _ in handlers)
                              for phase in Phase})
