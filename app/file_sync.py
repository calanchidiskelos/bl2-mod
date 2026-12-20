"""Opt-in preparation of BL2 components and the official Willow2 SDK."""
import os
from pathlib import Path
import threading

from deathtrap import PatchError
import game_install
import local_sdk
import offline_component

_FLAG = Path(__file__).resolve().parents[1] / "automazione.local.json"
_ENABLED = b'{"offline":true}\n'
_lock = threading.Lock()


def enabled():
    try:
        return (not _FLAG.is_symlink() and _FLAG.is_file() and
                _FLAG.stat().st_size == len(_ENABLED) and _FLAG.read_bytes() == _ENABLED)
    except OSError:
        return False


def set_enabled(value):
    """The small local flag belongs only to this copy of BL2 Mod."""
    with _lock:
        try:
            if os.path.lexists(_FLAG) and not enabled():
                raise PatchError("Preferenza locale diversa. Non è stata modificata.")
            if value and not enabled():
                with _FLAG.open("xb") as f:
                    f.write(_ENABLED)
            elif not value and enabled():
                _FLAG.unlink()
        except OSError as exc:
            raise PatchError("Impossibile salvare la preferenza di automazione.") from exc


def sync(steam, progress=None):
    """Check at launch, when the game closes, and on an explicit refresh."""
    if not enabled() or steam.get("status") not in {"installed", "running"}:
        return ""
    if not _lock.acquire(blocking=False):
        return ""
    try:
        if not enabled():
            return ""
        root = offline_component._root(steam.get("folder"))
        results = []
        # A conflicting user copy of one mod must not prevent the others
        # from being prepared. Only replace known, unmodified older packages.
        for label, name in (("Offline", None), ("Bottino", "loot"), ("Nemici", "mobs"),
                            ("Basta Uno", "gate")):
            try:
                message = (offline_component.prepare(root) if name is None
                           else game_install.prepare(name, root))
                results.append(label + " · " + message.partition(". ")[0])
            except PatchError as exc:
                results.append(label + " · " + str(exc))
        try:
            note = local_sdk.ensure_installed(root, progress)
        except PatchError as exc:
            note = str(exc)
        results.insert(0, note)
        return "  /  ".join(results)
    except PatchError as exc:
        return str(exc)
    except (OSError, ValueError, RuntimeError):
        return "Controllo dei file non riuscito. Consulta Sessione."
    finally:
        _lock.release()
