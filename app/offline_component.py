"""Build the optional local BL2 offline mod. No downloads or game startup."""
from dataclasses import dataclass
from functools import lru_cache
from io import BytesIO
import os
from pathlib import Path
import tempfile
from zipfile import ZipFile, ZipInfo

from deathtrap import PatchError
import offline_link
import steam_bl2

_NAME = "bl2_mod_offline"
_FILE = _NAME + ".sdkmod"
_DLL = Path("Binaries", "Win32", "Plugins", "pyunrealsdk.dll")
_EXE = Path("Binaries", "Win32", "Borderlands2.exe")
_NEED_SDK = "Manca PythonSDK. Il gioco da solo non carica file .sdkmod."
_PENDING = "Componente pronto su disco. Deve essere caricato dal gioco e abilitato in MODS."
_CONFLICT = "Esiste una copia diversa. È stata lasciata intatta."
_REPLIES = {
    "sent": "Richiesta ricevuta da BL2. Il passaggio a Offline non è ancora confermato.",
    "already": "Il gioco segnala che la sessione è già offline.",
    "alone_required": "Operazione annullata. Devi essere da solo e ospitare la partita.",
    "unavailable": "Il gioco non ha ancora un controller o una sessione locale verificabile.",
    "error": "Errore nel componente interno. Cambio modalità non confermato.",
    "timeout": "Il gioco non ha risposto in tempo. Nessun nuovo tentativo automatico.",
    "cancelled": "Attesa annullata. Verifica lo stato del gioco.",
    "busy": "Una richiesta è stata inviata da poco. Attendi prima di riprovare.",
}


@dataclass(frozen=True)
class Status:
    title: str
    detail: str
    can_create: bool = False
    ready: bool = False


@lru_cache(maxsize=1)
def package():
    """Reproducible, uncompressed SDK archive containing only our own sources."""
    data = BytesIO()
    with ZipFile(data, "w") as archive:
        for local, internal in (("offline_sdk.py", "__init__.py"), ("offline_link.py", "offline_link.py")):
            source = Path(__file__).with_name(local).read_text(encoding="utf-8")
            compile(source, internal, "exec")
            entry = ZipInfo(f"{_NAME}/{internal}", date_time=(2020, 1, 1, 0, 0, 0))
            entry.create_system = 3
            entry.external_attr = 0o100644 << 16
            archive.writestr(entry, source.encode("utf-8"))
    return data.getvalue()


def _root(folder):
    if not folder:
        raise PatchError("Installazione Steam non trovata.")
    root = Path(folder)
    if not root.is_absolute() or str(root).startswith(("\\\\", "//")):
        raise PatchError("Serve un’installazione locale di Borderlands 2.")
    # Use Steam's own manifest, not just a user-supplied path.
    steam = steam_bl2.probe()
    if (not steam.get("folder") or root.resolve() != Path(steam["folder"]).resolve()
            or steam["build"] != "9218157" or steam["status"] not in ("installed", "running")
            or not (root / _EXE).is_file() or (root / _EXE).resolve() != root.resolve() / _EXE):
        raise PatchError("Serve la build Steam 9218157 riconosciuta.")
    root = root.resolve()
    target = root / "sdk_mods"
    if (target.resolve() != target or target.is_symlink() or
            (target.exists() and not target.is_dir())):
        raise PatchError("Cartella sdk_mods non valida o collegata.")
    return root


def _exists(root):
    folder = root / "sdk_mods"
    target = folder / _FILE
    if os.path.lexists(folder / _NAME):
        raise PatchError(_CONFLICT)
    if not os.path.lexists(target):
        return False
    if (target.is_symlink() or not target.is_file() or target.resolve() != target
            or target.stat().st_size != len(package()) or target.read_bytes() != package()):
        raise PatchError(_CONFLICT)
    return True


def prepare(folder):
    """Explicit local operation. Publish once, never replace any existing file."""
    try:
        root = _root(folder)
        exists = _exists(root)
        if not exists:
            directory = root / "sdk_mods"
            directory.mkdir(exist_ok=True)
            data = package()
            with tempfile.NamedTemporaryFile(dir=directory, suffix=".tmp", delete=False) as stream:
                tmp = Path(stream.name)
                try:
                    stream.write(data)
                    stream.flush()
                    os.fsync(stream.fileno())
                except Exception:
                    stream.close()
                    tmp.unlink(missing_ok=True)
                    raise
            try:
                if _root(folder) != root or tmp.read_bytes() != data:
                    raise PatchError("Cartella o pacchetto cambiato. Preparazione annullata.")
                if not _exists(root):
                    try:
                        # Both operations fail if a second process won the race.
                        if os.name == "nt":
                            os.rename(tmp, directory / _FILE)
                        else:
                            os.link(tmp, directory / _FILE)
                    except FileExistsError:
                        pass
                if not _exists(root):
                    raise PatchError("Creazione non verificata.")
            finally:
                tmp.unlink(missing_ok=True)
        result = "File già presente. " if exists else "File creato. "
        return result + ("Serve il caricamento tramite PythonSDK." if (root / _DLL).is_file() else _NEED_SDK)
    except OSError as exc:
        raise PatchError("Verifica l’accesso alla cartella sdk_mods di Borderlands 2.") from exc


def inspect(steam):
    try:
        root = _root(steam.get("folder"))
        present = _exists(root)
        loader = (root / _DLL).is_file()
        if not present:
            note = "Crea il modulo locale. Dopo la prima installazione riavvia BL2." if loader else _NEED_SDK
            return Status("Componente da creare", note, can_create=True)
        pid = steam.get("pid")
        if pid and offline_link.is_ready(pid):
            return Status("Componente attivo", "Richiesta diretta al gioco, senza aprire il menu.", ready=True)
        if not loader:
            return Status("File creato · PythonSDK assente", _NEED_SDK)
        return Status("Componente non attivo", _PENDING)
    except PatchError as exc:
        return Status("Componente non disponibile", str(exc))
    except (OSError, RuntimeError, ValueError):
        return Status("Controllo non riuscito", "Verifica la cartella di installazione e aggiorna.")


def request(folder, pid, stop):
    """Single supported action with fresh checks. Never fall back to menu input."""
    current = steam_bl2.probe()
    if not pid or current.get("pid") != pid or _root(folder) != Path(current["folder"]).resolve():
        raise PatchError("La sessione è cambiata. Aggiorna il pannello.")
    status = inspect(current)
    if not status.ready:
        raise PatchError(status.detail)
    if stop.is_set():
        return _REPLIES["cancelled"]
    response = offline_link.ask(pid, stop)
    return _REPLIES.get(response, _REPLIES["error"])
