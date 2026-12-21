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
    runtime = Runtime()
    bridge = Bridge(runtime,Menu(runtime),unrealsdk,hooks,commands,unreal,logging)
    try:
        bridge.start()
    except Exception:
        bridge.shutdown()
        raise
    atexit.register(bridge.shutdown)
    logging.info(f"BL2 Mod {VERSION} | F8 pronto | nessuna mod attivata")
    return bridge
