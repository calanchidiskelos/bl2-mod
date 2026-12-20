"""Local installation of missing mod files. No downloads or game commands."""
import os
from pathlib import Path
import threading

from deathtrap import PatchError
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


def sync(steam):
    """Check at launch, when the game closes, and on an explicit refresh."""
    if not enabled() or steam.get("status") not in {"installed", "running"}:
        return ""
    if not _lock.acquire(blocking=False):
        return ""
    try:
        if not enabled():
            return ""
        root = offline_component._root(steam.get("folder"))
        message = offline_component.prepare(root)
        # Only try the separately supplied, hash-verified offline distribution.
        # If absent, the new .sdkmod simply waits for the loader.
        archive = _FLAG.parent / "componenti" / "willow2-sdk.zip"
        if archive.is_file():
            from local_sdk import install_if_available
            note = install_if_available(root)
            if note:
                return note
        return message
    except PatchError as exc:
        return str(exc)
    except (OSError, ValueError, RuntimeError):
        return "Controllo dei file non riuscito. Consulta Sessione."
    finally:
        _lock.release()
