"""Build optional SDK mods from fixed local sources, without importing them."""
from functools import lru_cache
from io import BytesIO
import os
from pathlib import Path
import stat
import tempfile
from zipfile import ZipFile, ZipInfo

from deathtrap import PatchError
import offline_component as offline
from offline_component import Status


_FILES = {
    "loot": ("loot_sdk.py", "mod_config.py", "loot_rules.py", "loot_runtime.py",
             "loot_catalog.py", "loot_collect.py"),
    "mobs": ("mob_sdk.py", "mod_config.py", "mob_rules.py", "mob_runtime.py"),
    "gate": ("gate_sdk.py", "mod_config.py", "gate_rules.py"),
}
_SOURCES = Path(__file__).resolve().parent


def _name(name):
    if name not in _FILES:
        raise PatchError("Mod sconosciuta.")
    return "bl2_mod_" + name


@lru_cache(maxsize=len(_FILES))
def package(name):
    """Return a reproducible .sdkmod with no preferences, logs or game assets."""
    module = _name(name)
    data = BytesIO()
    with ZipFile(data, "w") as archive:
        for index, filename in enumerate(_FILES[name]):
            path = _SOURCES / filename
            if not path.is_file() or path.resolve() != path or path.is_symlink():
                raise PatchError(f"Sorgente mancante o collegato in BL2 Mod · {filename}")
            try:
                text = path.read_text(encoding="utf-8")
                compile(text, filename, "exec")
            except (SyntaxError, UnicodeError) as exc:
                raise PatchError(f"Sorgente non valido in BL2 Mod · {filename}") from exc
            internal = filename if index else "__init__.py"
            entry = ZipInfo(f"{module}/{internal}", date_time=(2020, 1, 1, 0, 0, 0))
            entry.create_system = 3
            entry.external_attr = 0o100644 << 16
            archive.writestr(entry, text.encode("utf-8"))
    return data.getvalue()


def _exists(root, name):
    module = _name(name)
    directory = root / "sdk_mods"
    if os.path.lexists(directory / module):
        raise PatchError("Copia estratta già presente. Nessun file sostituito.")
    path = directory / (module + ".sdkmod")
    try:
        meta = path.lstat()
    except FileNotFoundError:
        return False
    if (not stat.S_ISREG(meta.st_mode) or meta.st_nlink != 1
            or getattr(meta, "st_file_attributes", 0) & 0x400 or path.resolve() != path
            or meta.st_size != len(package(name)) or path.read_bytes() != package(name)):
        raise PatchError("Il file esistente è diverso o collegato. È stato preservato.")
    return True


def _publish(name, folder, root):
    data = package(name)
    directory = root / "sdk_mods"
    directory.mkdir(exist_ok=True)
    target = directory / (_name(name) + ".sdkmod")
    stream = tempfile.NamedTemporaryFile(dir=directory, suffix=".tmp", delete=False)
    tmp = Path(stream.name)
    try:
        with stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        if offline._root(folder) != root or tmp.read_bytes() != data:
            raise PatchError("Installazione cambiata durante la preparazione.")
        if not _exists(root, name):
            try:
                # Both paths fail if another panel published a file after our check.
                if os.name == "nt":
                    os.rename(tmp, target)
                else:
                    os.link(tmp, target)
            except FileExistsError:
                pass
        if not _exists(root, name):
            raise PatchError("Impossibile verificare il componente creato.")
    finally:
        tmp.unlink(missing_ok=True)


def prepare(name, folder):
    try:
        root = offline._root(folder)
        exists = _exists(root, name)
        if not exists:
            _publish(name, folder, root)
        result = "File già presente. " if exists else "File creato. "
        return result + ("Serve il caricamento tramite PythonSDK."
                         if (root / offline._DLL).is_file() else offline._NEED_SDK)
    except (OSError, RuntimeError) as exc:
        raise PatchError("Verifica l’accesso alla cartella sdk_mods di Borderlands 2.") from exc


def inspect(name, steam):
    """Reading status never creates an archive or installs the SDK."""
    try:
        root = offline._root(steam.get("folder"))
        loader = (root / offline._DLL).is_file()
        if not _exists(root, name):
            note = "Prepara il componente e riavvia BL2." if loader else offline._NEED_SDK
            return Status("Componente da creare", note, can_create=True)
        pid = steam.get("pid")
        if pid:
            import mod_config
            if mod_config.ready(name, pid):
                return Status("Componente attivo", "Il gioco comunica con il pannello.", ready=True)
        if not loader:
            return Status("File creato · PythonSDK assente", offline._NEED_SDK)
        return Status("Componente non attivo", offline._PENDING)
    except PatchError as exc:
        return Status("Componente non disponibile", str(exc))
    except (OSError, RuntimeError, ValueError):
        return Status("Controllo non riuscito", "Verifica la cartella di installazione e aggiorna.")
