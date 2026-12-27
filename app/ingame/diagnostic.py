"""Offline smoke test of the real handlers. Never start a Monitor or inspect BL2."""
from types import SimpleNamespace as Record

from .bridge import Bridge
from .events import BLOCK, Events, Phase
from .menu import Menu
from .runtime import Runtime
from .server_mode import _PLAN
from .version import VERSION


def _require(condition):
    if not condition:
        raise RuntimeError("Prova degli eventi non superata.")


def self_test():
    requests, errors = [], []
    host = Record(WorldInfo=Record(NetMode=2))
    engine = Record(GamePlayers=[Record(Actor=host)])
    objects = Record(find_object=lambda *_: engine)
    log = Record(info=lambda _: None, warning=errors.append, error=errors.append)
    events = Events()
    runtime = Runtime(probe=lambda *_: _require(False))
    ui = None
    try:
        # Record menu requests without scheduling any operation on the game.
        runtime.request = lambda *args: requests.append(args) or True
        ui = Bridge(runtime, Menu(runtime), objects, events, log)
        ui.start(monitor=False)
        count = len(events.handlers)
        _require(runtime.chat_filter_available and runtime.lobby.available)
        _require("rank50" not in _PLAN and "dialog_skip" not in _PLAN)
        _require(not runtime.commands_only and not runtime.rank50)
        runtime._session_options["commands_only"] = True
        for rpc in ("ServerSay", "ServerTeamSay"):
            _require(events.replay("Engine.PlayerController:" + rpc, Phase.PRE,
                                   host, Record(msg="offline")) is BLOCK)
        key = "WillowGame.FrontendGFxMovie:SharedHandleInputKey"
        for code in (0, 1, 0):
            _require(events.replay(key, Phase.PRE, None, Record(ukey="F8", uevent=code))
                     == (BLOCK, True))
        _require(not ui.controls.opened and requests == [("status", None)])
        ui._frames.start = 1
        ui._frames.ai_pending = 0
        events.replay("WillowGame.WillowAIPawn:PostBeginPlay", Phase.POST, None, None)
        _require(ui._frames.ai_pending == 1 and not errors)
        for name in ("WillowGame.WillowPawn:DropLootOnDeath",
                     "WillowGame.WillowPlayerController:PickupPickupable",
                     "WillowGame.WillowGameInfo:TravelCountdown"):
            _require({p for n,p,_ in events.handlers if n==name}
                     == {Phase.PRE, Phase.POST_UNCONDITIONAL})
    finally:
        if ui is not None:
            ui.shutdown(exiting=True)
        else:
            runtime.close(timeout=1.)
    _require(events.closed and not events.handlers and not runtime._worker.is_alive())
    return dict(version=VERSION, handlers=count, preset=list(_PLAN),
                simulated=["ServerSay", "ServerTeamSay", "F8", "PostBeginPlay"])
