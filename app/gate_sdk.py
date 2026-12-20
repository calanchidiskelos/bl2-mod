"""Host-only Basta Uno. A single switch covers loaded and streamed map sections."""
import time

from mods_base import ENGINE, CoopSupport, Game, build_mod, get_pc, hook
import unrealsdk as sdk
from unrealsdk.unreal import WeakPointer

from .gate_rules import FIELDS, STALE, Settings, targets
from .mod_config import Config


_config = Config("gate", Settings)
_session = ()
_owned = {}
_next_scan = 0.0


def _host():
    pc = get_pc(possibly_loading=True)
    world = ENGINE.GetCurrentWorldInfo()
    if (not world or int(world.NetMode) != 2 or getattr(world, "bIsMenuLevel", False)
            or not pc or pc.bDeleteMe or pc.WorldInfo != world or not world.GRI
            or len(ENGINE.GamePlayers) != 1 or ENGINE.GamePlayers[0].Actor != pc):
        return ()
    players = [pri for pri in world.GRI.PRIArray if pri and not any(
        getattr(pri, attr, False) for attr in (
            "bDeleteMe", "bOnlySpectator", "bBot", "bIsInactive", "bFromPreviousLevel"))]
    host = pc.PlayerReplicationInfo
    if host in players and any(other != host for other in players):
        return world, world.GRI, pc
    return ()


def _restore(keep=None):
    """Restore only our own transitions, never a new object reusing the old path."""
    for path, (ref, field) in list(_owned.items()):
        try:
            node = ref()
            if node is not None and node._path_name() == path:
                if keep is not None and keep.get(path) == node:
                    continue
                if not getattr(node, field):
                    setattr(node, field, True)
                    if not getattr(node, field):
                        continue
            del _owned[path]
        except STALE:
            # Retry a transient read or write failure on the next pass.
            continue


def _scan(world):
    candidates = []
    for kind, field in FIELDS.items():
        for node in sdk.find_all(kind, exact=True):
            try:
                previous = _owned.get(node._path_name())
                if getattr(node, field) or (previous and previous[0]() == node):
                    candidates.append(node)
            except STALE:
                continue
    selected = targets(candidates, world)
    _restore(selected)
    for path, node in selected.items():
        try:
            field = FIELDS[str(node.Class.Name)]
            if getattr(node, field) and path not in _owned:
                _owned[path] = WeakPointer(node), field
                setattr(node, field, False)
                if getattr(node, field):
                    del _owned[path]
        except STALE:
            continue


def _stop():
    global _session, _next_scan
    _session = ()
    _next_scan = 0.0
    _restore()


def _disable():
    _stop()
    _config.close()
    if _owned:
        print("[Basta Uno] Ripristino incompleto. Ricarica la mappa.")


@hook("WillowGame.WillowGameViewportClient:Tick")
def _tick(_viewport, _args, _ret, _func):
    global _session, _next_scan
    try:
        current = _host() if _config.tick().enabled else ()
        if not current:
            if _session or _owned:
                _stop()
            return
        if tuple(ref() for ref in _session) != current:
            _stop()
            _session = tuple(WeakPointer(obj) for obj in current)
        now = time.monotonic()
        if now >= _next_scan:
            _next_scan = now + 1.5
            _scan(current[0])
    except STALE:
        _stop()


mod = build_mod(
    name="BL2 Mod - Basta Uno", author="BL2 Mod", version="0.1.0",
    description=("In cooperativa, consente all’host di richiedere un solo giocatore "
                 "nelle zone di raduno riconosciute. Si attiva dal pannello BL2 Mod."),
    supported_games=Game.BL2, coop_support=CoopSupport.HostOnly,
    hooks=[_tick], on_disable=_disable, auto_enable=True,
)
if not mod.is_enabled and mod.settings_file and not mod.settings_file.exists():
    mod.enable()
