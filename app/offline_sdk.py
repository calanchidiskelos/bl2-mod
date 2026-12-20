"""Entry point inside the optional BL2 SDK mod. Never executed by the Tk panel."""
import time

from mods_base import ENGINE, Game, CoopSupport, build_mod, get_pc, hook
from .offline_link import Listener

_listener = None
_next_poll = 0.0
_next_request = 0.0


def _offline():
    """Ask the local controller once. No simulated keys or UI dependencies."""
    global _next_request
    now = time.monotonic()
    if now < _next_request:
        return "busy"
    pc = get_pc(possibly_loading=True)
    world = ENGINE.GetCurrentWorldInfo()
    if not pc or not world or pc.WorldInfo != world or pc.bDeleteMe:
        return "unavailable"
    if str(pc.Class.Name) != "WillowPlayerController":
        return "unavailable"

    # No pawn check: the frontend can have a local controller without a pawn.
    # Check for split-screen, remote clients and other participants separately.
    local = list(ENGINE.GamePlayers)
    if len(local) != 1 or local[0].Actor != pc or int(world.NetMode) not in (0, 2):
        return "alone_required"
    gri = world.GRI
    if gri is None:
        return "unavailable"
    others = list(gri.PRIArray)
    if len(others) > 1 or (others and (not others[0] or others[0] != pc.PlayerReplicationInfo)):
        return "alone_required"
    if not others and int(world.NetMode) != 0:
        return "unavailable"
    _next_request = now + 5.0
    # Native BL2 request, never mark completion or call a completion callback
    # ourselves. A blocked or already-pending transition may be ignored by BL2.
    pc.AttemptOfflineTransition(False)
    return "sent"


def _enable():
    global _listener
    if _listener is None:
        _listener = Listener()


def _disable():
    global _listener
    if _listener is not None:
        _listener.close()
        _listener = None


@hook("WillowGame.WillowGameViewportClient:Tick")
def _tick(_viewport, _args, _ret, _func):
    global _next_poll
    now = time.monotonic()
    if _listener is None or now < _next_poll:
        return
    _next_poll = now + .15
    _listener.tick(_offline)


mod = build_mod(
    name="BL2 Mod - Offline", author="BL2 Mod", version="0.1.0",
    description="Riceve dal pannello BL2 Mod solo la richiesta di passare offline in singolo.",
    supported_games=Game.BL2, coop_support=CoopSupport.HostOnly,
    hooks=[_tick], on_enable=_enable, on_disable=_disable, auto_enable=True,
)
# First launch only. Respect a later decision to turn off the mod in the SDK.
if not mod.is_enabled and mod.settings_file and not mod.settings_file.exists():
    mod.enable()
