"""BL2 Mod. The game driver is provided by the launcher, never discovered."""
from .events import BLOCK, Events, Phase
from .objects import GameObjects
from .roster import HostFeed

API_VERSION = 1


def start(driver):
    """Start one verified, synchronous host session. Caller owns shutdown."""
    from .bridge import Bridge
    from .runtime import Runtime
    from .menu import Menu
    from .local_session import probe
    from .version import VERSION

    probe()
    events = Events(driver)
    objects = driver.objects
    if not isinstance(objects, GameObjects):
        raise TypeError("Servizi di gioco non compatibili.")
    runtime = Runtime(weak=objects.weak)
    bridge = None
    try:
        bridge = Bridge(runtime, Menu(runtime), objects, events, driver.log)
        bridge.start()
        from .driver import Driver
        if isinstance(driver, Driver):
            driver.log.info(f"BL2 Mod | Registrazioni native confermate {driver.count} inclusi i comandi")
        driver.log.info(f"BL2 Mod {VERSION} | F8 pronto | nessuna mod attivata")
    except Exception:
        if bridge is None:
            try:
                runtime.close(timeout=1.)
            finally:
                objects.close()
        else:
            bridge.shutdown()
        raise
    return bridge
