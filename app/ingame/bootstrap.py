"""The only Python entry point loaded at startup. No mod discovery or launcher."""
from hashlib import sha256
from pathlib import Path
import os
import sys
import traceback

import atexit
import unrealsdk
from unrealsdk import logging, hooks, commands, unreal


class _Compatibility:
    """Only this adapter knows the third-party entry points and return types."""
    log = logging

    def __init__(self, api):
        if api.API_VERSION != 1:
            raise RuntimeError("Versione API incompatibile.")
        self.block = api.BLOCK
        self.objects = api.GameObjects(
            find_object=unrealsdk.find_object, find_class=unrealsdk.find_class,
            find_enum=unrealsdk.find_enum, construct_object=unrealsdk.construct_object,
            make_struct=unrealsdk.make_struct,
            weak=unreal.WeakPointer)

    def watch(self, name, phase, ident, handler):
        def callback(obj, args, ret, func):
            result = handler(obj, args)
            if result is self.block:
                return hooks.Block
            if isinstance(result, tuple) and result[0] is self.block:
                return hooks.Block, result[1]
            return result
        return hooks.add_hook(name, getattr(hooks.Type, phase.name), ident, callback)

    def forget(self, name, phase, ident):
        hooks.remove_hook(name, getattr(hooks.Type, phase.name), ident)

    def claim(self, name, handler):
        return not commands.has_command(name) and commands.add_command(name, handler)

    def release(self, name):
        commands.remove_command(name)


_FIRST_FRAME = ("WillowGame.WillowGameViewportClient:PostRender", hooks.Type.PRE, "bl2_mod.start")
_FIRST_TICK = ("Engine.PlayerController:PlayerTick", hooks.Type.PRE, "bl2_mod.start_tick")


class _Launch:
    """The loader thread only subscribes. The first valid game callback owns startup."""
    instance = None
    attempted = False

    def __init__(self, api):
        self.api = api
        self.vps = os.environ.get("BL2_MOD_VPS")=="1"
        # During early startup BL2 can queue the callback before the target
        # function exists. A false return alone does not mean it was rejected.
        # Only begin() can confirm delivery. The Monitor supervises its timeout.
        tick_queued = False
        if self.vps:
            try:
                hooks.add_hook(*_FIRST_TICK, self.player)
                tick_queued = True
            except Exception:
                logging.warning("BL2 Mod | Avvio da PlayerTick non disponibile.")
        try:
            if not self.attempted and not hooks.add_hook(*_FIRST_FRAME, self.begin):
                logging.info("BL2 Mod | Attendo il primo fotogramma di gioco.")
        except Exception:
            if not tick_queued:
                raise
            logging.warning("BL2 Mod | Avvio da PostRender non disponibile.")

    def player(self, obj, args, ret, func):
        if self.attempted:
            return
        from bl2_mod.bridge import _primary
        if _primary(obj):
            self.begin(obj, args, ret, func)

    def begin(self, obj, args, ret, func):
        if self.attempted:
            return
        self.attempted = True
        try:
            # PRE is only for startup. A delayed callback on either route is
            # inert even if the event is still queued while we detach it.
            for event in ((_FIRST_FRAME,_FIRST_TICK) if self.vps else (_FIRST_FRAME,)):
                try:
                    hooks.remove_hook(*event)
                except Exception:
                    logging.warning("BL2 Mod | Rimozione evento di avvio non confermata.")
            from bl2_mod.driver import hybrid
            provider = _Compatibility(self.api)
            backend = hybrid(provider, Path(os.environ.get("LOCALAPPDATA","")))
            self.instance = self.api.start(backend)
            atexit.register(self.instance.shutdown, exiting=True)
        except Exception:
            logging.error("Avvio di BL2 Mod interrotto nel gioco.\n"+traceback.format_exc())


def _start():
    package = Path(__file__).absolute().with_name("bl2_mod.zip")
    if package.stat().st_size>4*1024*1024 or sha256(package.read_bytes()).hexdigest()!="__BUNDLE_SHA__":
        raise ValueError("Pacchetto BL2 Mod non verificato.")
    sys.path.insert(0,str(package))
    try:
        import bl2_mod
        # Preload the modules here to avoid unzipping them during rendering.
        from bl2_mod import bridge, driver, runtime, server_mode
        return _Launch(bl2_mod)
    finally:
        sys.path.remove(str(package))


try:
    _bl2_mod = _start()
except Exception:
    logging.error("Avvio di BL2 Mod interrotto.\n"+traceback.format_exc())
