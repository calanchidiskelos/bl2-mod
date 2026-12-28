"""Reversible local viewport change. Never retain a UE object across ticks."""
from time import monotonic

from .session_tools import connections_ready


def _alone(pc):
    """Read the live roster too. The monitor packet can predate an incoming guest."""
    try:
        world = pc.WorldInfo
        return (world.NetMode==2 and world.Game.EffectiveNumPlayers==1
                and tuple(world.GRI.PRIArray)==(pc.PlayerReplicationInfo,)
                and connections_ready(world,(pc.PlayerReplicationInfo,)))
    except Exception:
        return False


class HostScene:
    def __init__(self):
        self.weak = None
        self.owner = None
        self.resume_after = 0.

    def joining(self):
        # BL2 caches muzzle positions by render frame. Restore before the
        # first shot, even if the new player has no replication entry yet.
        self.resume_after = monotonic()+10.
        return self.restore()

    def restore(self):
        if self.owner is None:
            return "normal"
        try:
            view = self.owner()
            if view is not None:
                if view.bDisableWorldRendering is True:
                    view.bDisableWorldRendering = False
                if view.bDisableWorldRendering is not False:
                    return "error"
            self.owner = None
            return "normal"
        except Exception:
            # Retry on the next tick. A dead weak pointer will resolve to None.
            return "error"

    def update(self, pc, requested):
        if not requested or monotonic()<self.resume_after or not _alone(pc):
            return self.restore()
        try:
            if (not self.weak or pc is None or pc.IsPrimaryPlayer() is not True
                    or pc.IsLoadingMoviePlaying() or pc.bReturningToMenu or pc.bCinematicMode
                    or pc.PlayerReplicationInfo.bGFxMenuOpen):
                return self.restore()
            player = pc.Player
            if player.Class.Name!="LocalPlayer" or player.Actor!=pc:
                return self.restore()
            view = player.ViewportClient
            if view is None or view.Class.Name!="WillowGameViewportClient":
                return self.restore()
            if self.owner and self.owner()!=view and self.restore()=="error":
                return "error"
            if view.bDisableWorldRendering is True:
                return "paused" if self.owner else "external"
            if view.bDisableWorldRendering is not False:
                return "error"
            # Never own a setting already enabled by another mod or by the game.
            handle = self.weak(view)
            if handle()!=view:
                return "error"
            self.owner = handle
            view.bDisableWorldRendering = True
            if view.bDisableWorldRendering is True:
                return "paused"
        except Exception:
            pass
        self.restore()
        return "error"
