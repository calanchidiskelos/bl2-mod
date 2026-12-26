"""BL2 Mod. Only start when the installed entry point asks for it."""


def start():
    import atexit
    import unrealsdk
    from unrealsdk import commands, hooks, logging, unreal
    from .bridge import Bridge
    from .runtime import Runtime
    from .menu import Menu
    from .local_session import probe
    from .version import VERSION

    probe()
    runtime = Runtime(weak=getattr(unreal,"WeakPointer",None))
    bridge = None
    try:
        bridge = Bridge(runtime,Menu(runtime),unrealsdk,hooks,commands,unreal,logging)
        bridge.start()
        atexit.register(bridge.shutdown,exiting=True)
    except Exception:
        if bridge is None:
            runtime.close(timeout=1.)
        else:
            bridge.shutdown()
        raise
    logging.info(f"BL2 Mod {VERSION} | F8 pronto | nessuna mod attivata")
    return bridge
