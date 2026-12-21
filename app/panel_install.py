"""Install a standalone copy of the external panel beside the game's folders."""
from hashlib import sha256
import json
import os
from pathlib import Path
import tempfile
from threading import RLock

from deathtrap import PatchError
import save_backup
import steam_bl2


_ROOT = Path(__file__).absolute().parent.parent
_BUNDLE = "BL2 Mod"
_LAUNCHER = "Avvia BL2 Mod.cmd"
_MANIFEST = "BL2 Mod.install.json"
_GAME = Path("Binaries", "Win32", "Borderlands2.exe")
_PACKS = ("basta-uno", "deathtrap", "nemici-bottino")
# Explicit release inventory. Never install extra Python files from the manager.
_MODULES = frozenset("""
    __main__ admin_console art auto_collect bl2_objects bl2_offline bl2_sdk console_config console_hints
    controls deathtrap
    den_scale drop_chance enemy_loot engine farm_ui gate_ui gear_pools level_files loot_catalog
    loot_rules lzo1x manager map_bl2 mission_auto mission_keys mission_loot mission_map mission_offer
    mission_ui mission_unknown mission_use mob_observer mod_config overlay panel_install party_exit party_gate
    robot_ui save_backup session_ui single_quest solo_bl2 steam_bl2 steam_events
    surface teleport teleport_ui travel_echo travel_floor travel_route travel_stations willow_console
""".split())
_LOCK = RLock()
_ERRORS = (OSError, ValueError, TypeError, RuntimeError, AttributeError)
_UNAVAILABLE = "Verifica la cartella Steam di Borderlands 2 e la build 9218157."
_CONFLICT = "Copia non riconosciuta o modificata. Controlla la cartella BL2 Mod nel gioco."
_FAILED = "Installazione non riuscita. Controlla i permessi e lo spazio disponibile."


def location(steam) -> Path:
    try:
        game = Path(steam.get("folder") or "")
        if game.is_absolute() and not str(game).startswith(("\\\\", "//")) and ".." not in game.parts:
            return game / _BUNDLE
    except _ERRORS:
        pass
    raise PatchError(_UNAVAILABLE)


def is_installed_copy() -> bool:
    return (_ROOT.name.casefold() == _BUNDLE.casefold()
            and (_ROOT.parent / _GAME).is_file())


def _destination(steam):
    dest = location(steam)
    exe = dest.parent / _GAME
    save_backup._directory(exe.parent)
    save_backup._safe(exe.lstat(), False)
    for data in (steam, steam_bl2.probe()):
        if (data.get("status") not in {"installed", "running"} or data.get("build") != "9218157"
                or data.get("phase", "ready") != "ready" or location(data) != dest
                or Path(data.get("exe") or exe) != exe):
            raise PatchError(_UNAVAILABLE)
    return dest


def _read(path):
    # Same stable-read and link/reparse checks used for local save snapshots.
    return save_backup._read(path, 2 * 1024 * 1024)[1]


def _bundle(root, *, installed=False):
    app = save_backup._directory(root / "app")
    files = {_LAUNCHER: _read(root / _LAUNCHER)}
    modules = _MODULES
    if installed:
        # A previous release can contain fewer modules than this manager.
        modules = modules.intersection(p.stem for p in app.iterdir() if p.suffix == ".py")
    for module in sorted(modules):
        files[f"app/{module}.py"] = _read(app / f"{module}.py")
    if not {"app/__main__.py", "app/panel_install.py"} <= files.keys():
        raise ValueError
    for pack in _PACKS:
        name = f"mods/{pack}/mod.json"
        files[name] = _read(root / name)
        if json.loads(files[name]).get("id") != pack:
            raise ValueError
    hashes = {name: sha256(data).hexdigest() for name,data in files.items()}
    manifest = {"format": 1, "program": _BUNDLE, "files": hashes}
    files[_MANIFEST] = json.dumps(manifest, sort_keys=True, indent=2).encode("utf-8")
    return files


def _directories(files):
    tree = {Path(): set()}
    for name in files:
        path = Path(name)
        while path.parts:
            tree.setdefault(path.parent, set()).add(path.name)
            path = path.parent
    return tree


def _installed(root):
    try:
        root.lstat()
    except FileNotFoundError:
        return None
    try:
        save_backup._directory(root)
        marker = _read(root / _MANIFEST)
        files = _bundle(root, installed=True)
        # Compare canonical bytes, never take paths to open or remove from JSON.
        if files[_MANIFEST] != marker:
            raise ValueError
        for folder, names in _directories(files).items():
            path = save_backup._directory(root / folder)
            if {p.name for p in path.iterdir()} != names:
                raise ValueError
        return files
    except _ERRORS:
        raise PatchError(_CONFLICT) from None


def inspect(steam) -> str:
    with _LOCK:
        try:
            dest = _destination(steam)
            files = _bundle(_ROOT)
        except _ERRORS:
            return "unavailable"
        try:
            current = _installed(dest)
        except _ERRORS:
            return "conflict"
        if current is None:
            return "missing"
        return "current" if current == files else "outdated"


def _stage(root, files):
    root.mkdir()
    for name, data in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        save_backup._directory(path.parent)
        with path.open("xb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
    if _installed(root) != files:
        raise PatchError(_FAILED)


def _discard(root, files):
    """Only retire matching owned files inside our private staging directory."""
    for name, data in files.items():
        path = root / name
        try:
            if _read(path) == data:
                path.unlink()
        except FileNotFoundError:
            continue
    for folder in sorted(_directories(files), key=lambda p: len(p.parts), reverse=True):
        try:
            save_backup._directory(root / folder).rmdir()
        except FileNotFoundError:
            continue


def _publish(steam, dest, files, current):
    temp = Path(tempfile.mkdtemp(prefix=".bl2-mod-", dir=dest.parent))
    stage, previous = temp / "new", temp / "previous"
    try:
        _stage(stage, files)
        if (_destination(steam) != dest or _bundle(_ROOT) != files
                or _installed(dest) != current):
            raise PatchError(_CONFLICT)
        if current is not None:
            dest.rename(previous)
        published = False
        try:
            if current is not None and _installed(previous) != current:
                raise PatchError(_CONFLICT)
            stage.rename(dest)
            published = True
            if _installed(dest) != files:
                raise PatchError(_FAILED)
        except BaseException:
            if published:
                dest.rename(stage)
            if current is not None:
                previous.rename(dest)
            raise
        if current is not None:
            _discard(previous, current)
    finally:
        if stage.exists():
            _discard(stage, files)
        temp.rmdir()


def install(steam) -> str:
    """Called only after explicit user action in the manager copy."""
    with _LOCK:
        try:
            if is_installed_copy():
                raise PatchError("Apri il gestore originale per aggiornare la copia nel gioco.")
            dest = _destination(steam)
            if dest.is_relative_to(_ROOT) or _ROOT.is_relative_to(dest):
                raise PatchError(_CONFLICT)
            files, current = _bundle(_ROOT), _installed(dest)
            if current == files:
                return "BL2 Mod già installato e verificato."
            _publish(steam, dest, files, current)
            return ("BL2 Mod aggiornato e verificato." if current is not None
                    else "BL2 Mod installato e verificato nella cartella del gioco.")
        except PatchError:
            raise
        except _ERRORS:
            raise PatchError(_FAILED) from None
