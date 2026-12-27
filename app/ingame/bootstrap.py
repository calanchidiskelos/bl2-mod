"""The only Python entry point loaded at startup. No mod discovery or launcher."""
from hashlib import sha256
from pathlib import Path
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


def _start():
    package = Path(__file__).absolute().with_name("bl2_mod.zip")
    if package.stat().st_size>4*1024*1024 or sha256(package.read_bytes()).hexdigest()!="__BUNDLE_SHA__":
        raise ValueError("Pacchetto BL2 Mod non verificato.")
    sys.path.insert(0,str(package))
    try:
        import bl2_mod
        instance = bl2_mod.start(_Compatibility(bl2_mod))
        atexit.register(instance.shutdown, exiting=True)
        return instance
    finally:
        sys.path.remove(str(package))


try:
    _bl2_mod = _start()
except Exception:
    logging.error("Avvio di BL2 Mod interrotto.\n"+traceback.format_exc())
