"""The only Python entry point loaded at startup. No mod discovery or launcher."""
from hashlib import sha256
from pathlib import Path
import sys
import traceback

from unrealsdk import logging


def _start():
    package = Path(__file__).absolute().with_name("bl2_mod.zip")
    if package.stat().st_size>4*1024*1024 or sha256(package.read_bytes()).hexdigest()!="__BUNDLE_SHA__":
        raise ValueError("Pacchetto BL2 Mod non verificato.")
    sys.path.insert(0,str(package))
    try:
        import bl2_mod
        return bl2_mod.start()
    finally:
        sys.path.remove(str(package))


try:
    _bl2_mod = _start()
except Exception:
    logging.error("Avvio di BL2 Mod interrotto.\n"+traceback.format_exc())
