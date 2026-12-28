"""Reversible local viewport change. Never retain a UE object across ticks."""
class HostScene:
    def __init__(self):
        self.weak = None
        self.owner = None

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
        if not requested:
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
