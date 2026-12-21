"""Install the in-game package from fixed local inputs. No process launches."""
import ctypes
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import tempfile
from threading import RLock

import console_config
from controls import VERSION
from deathtrap import PatchError
import loader_files
import panel_install
import save_backup
import steam_bl2

_HERE = Path(__file__).absolute().parent
_BUNDLE = "sdk_mods/bl2_mod.zip"
_START = "sdk_mods/__main__.py"
_MARKER = "sdk_mods/bl2_mod.install.json"
_LOADER = loader_files.LOADER
_LOCK = RLock()
_CONFLICT = "File diversi da quelli di BL2 Mod. Nessun file personale sarà sostituito."
_BUSY = "Chiudi BL2 e i vecchi pannelli prima di modificare i file."
_DETAILS = {
    "missing":"Installa il menu interno e i soli componenti necessari del runtime locale Willow2 3.8.",
    "current":"Avvia il gioco da Steam e premi F8 per aprire il menu. Le mod partono disattivate.",
    "damaged":"Alcuni file mancano. Puoi ripristinarli con il gioco chiuso.",
    "outdated":"È disponibile una nuova versione del menu interno.",
}


def _game():
    return panel_install._destination(steam_bl2.probe()).parent


def _busy():
    if steam_bl2._process_id(strict=True):
        return True
    from ctypes import wintypes as w
    find = ctypes.WinDLL("user32").FindWindowW
    find.argtypes,find.restype = (w.LPCWSTR,w.LPCWSTR),w.HWND
    for v in ("0.6.1","0.6.0",*(f"0.5.{i}" for i in range(8))):
        if find(None,f"Gestore BL2 Mod {v}") or find(None,f"BL2 Mod {v}   •   F8   •   Borderlands 2"):
            return True
    return False


def _digest(data):
    return sha256(data).hexdigest()


def _manifest(version,hashes):
    return json.dumps(dict(program="BL2 Mod",format=2,version=version,files=hashes),
                      sort_keys=True,indent=2).encode("ascii")


def _own():
    if (_HERE/"ingame").is_dir():
        from runtime_build import bundle
        package = bundle(("__init__","runtime","bridge","menu","panel","panel_input","map_target",
                          "system_pointer","fast_travel","container_loot","arena_gather"),VERSION)
        boot = save_backup._read(_HERE/"ingame/bootstrap.py",65536)[1]
        boot = boot.replace(b"__BUNDLE_SHA__",_digest(package).encode("ascii"))
    else:
        package = save_backup._read(_HERE/"bl2_mod.zip",4<<20)[1]
        boot = save_backup._read(_HERE/"bootstrap.py",65536)[1]
    if boot.count(_digest(package).encode("ascii"))!=1:
        raise PatchError("Pacchetto del menu incompleto. Estrai di nuovo l’installatore.")
    files = {_BUNDLE:package,_START:boot}
    files[_MARKER] = _manifest(VERSION,{k:_digest(v) for k,v in files.items()})
    return files


def _read(path):
    try:
        return save_backup._read(path,8<<20)[1]
    except FileNotFoundError:
        return None


def _read_all(game):
    save_backup._directory(game)
    plugins = game/"Binaries/Win32/Plugins"
    try:
        save_backup._directory(plugins)
    except FileNotFoundError:
        pass
    else:
        allowed = {Path(key).name.casefold() for key in loader_files.FILES if Path(key).parent.name=="Plugins"}
        for path in plugins.iterdir():
            if path.name.casefold() not in allowed and path.suffix.casefold() in {
                    ".dll",".asi",".pyd",".toml","._pth"}:
                raise PatchError("Altri plugin o configurazioni sono presenti in Win32/Plugins.")
    return {name:_read(game/name) for name in (*loader_files.FILES,_BUNDLE,_START,_MARKER)}


def _state(current,own):
    marker = current[_MARKER]
    if not marker:
        if any(data is not None for data in current.values()):
            raise PatchError(_CONFLICT)
        return "missing"
    try:
        doc = json.loads(marker)
        version,hashes = doc["version"],doc["files"]
        if (not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+",version) or
                set(hashes)!={_START,_BUNDLE} or
                not all(re.fullmatch("[0-9a-f]{64}",v) for v in hashes.values()) or
                _manifest(version,hashes)!=marker):
            raise ValueError
        if tuple(map(int,version.split(".")))>tuple(map(int,VERSION.split("."))):
            raise PatchError("Versione installata più recente. Usa il relativo installatore.")
    except (ValueError,TypeError,KeyError,AttributeError):
        raise PatchError(_CONFLICT) from None
    for key,digest in {**loader_files.HASHES,**hashes}.items():
        if current[key] is not None and _digest(current[key])!=digest:
            raise PatchError(_CONFLICT)
    if None in current.values():
        return "damaged"
    return "current" if own[_MARKER]==marker else "outdated"


def _runtime(current,source):
    if all(current[k] is not None for k in loader_files.FILES):
        return {k:current[k] for k in loader_files.FILES}
    if not source:
        source = _HERE.parent/"componenti/willow2-sdk.zip"
        if not source.is_file():
            raise PatchError("Scegli lo ZIP originale di Willow2 3.8 già presente sul PC.")
    return loader_files.payload(source)


def inspect(source=None):
    info = dict(state="unavailable",busy=False,detail="",dependency="",path="")
    try:
        with _LOCK:
            game = _game()
            info.update(busy=_busy(),path=str(game))
            own = _own()
            info["state"] = "conflict"
            current = _read_all(game)
            state = _state(current,own)
            info.update(state=state,detail=_DETAILS[state])
            try:
                _runtime(current,source)
            except PatchError as e:
                info["dependency"] = str(e)
    except (OSError,ValueError,RuntimeError,PatchError) as e:
        info["detail"] = str(e) if isinstance(e,PatchError) else (
            _CONFLICT if info["path"] else "Verifica la cartella Steam e i permessi di lettura.")
    return info


def _write(path,before,after):
    if _read(path)!=before:
        raise PatchError(_CONFLICT)
    if after is None:
        path.unlink()
        return
    missing = []
    for parent in path.parents:
        if parent.exists():
            save_backup._directory(parent)
            break
        missing.append(parent)
    for folder in reversed(missing):
        folder.mkdir()
        save_backup._directory(folder)
    save_backup._directory(path.parent)
    f = tempfile.NamedTemporaryFile(dir=path.parent,delete=False,suffix=".tmp")
    temp = Path(f.name)
    try:
        with f:
            f.write(after)
            f.flush()
            os.fsync(f.fileno())
        if _read(temp)!=after or _read(path)!=before:
            raise PatchError(_CONFLICT)
        if before is None:
            temp.rename(path)  # On Windows this refuses to overwrite an existing file.
        else:
            temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)


def _commit(game,current,target):
    # Disable the loader first and only publish it when every other file is in place.
    changes = []
    if current[_LOADER] is not None:
        changes.append((_LOADER,current[_LOADER],None))
    changes.extend((k,v,target[k]) for k,v in current.items() if k!=_LOADER and v!=target[k])
    if target[_LOADER] is not None:
        changes.append((_LOADER,None,target[_LOADER]))
    done = []
    try:
        if _game()!=game or _busy() or _read_all(game)!=current:
            raise PatchError(_BUSY)
        for key,before,after in changes:
            if key==_LOADER and after is not None:
                if _busy() or _read_all(game)!={**target,_LOADER:None}:
                    raise PatchError(_BUSY)
            _write(game/key,before,after)
            done.append((key,before,after))
        if _read_all(game)!=target:
            raise PatchError(_CONFLICT)
    except Exception as exc:
        try:
            for key,before,after in reversed(done):
                _write(game/key,after,before)
        except Exception:
            raise PatchError("Ripristino incompleto. Lascia BL2 chiuso e verifica i file.") from None
        if isinstance(exc,PatchError):
            raise
        raise PatchError("Operazione annullata. Verifica spazio e permessi della cartella.") from None


def _change(source,remove):
    with _LOCK:
        game = _game()
        if _busy():
            raise PatchError(_BUSY)
        own = _own()
        current = _read_all(game)
        state = _state(current,own)
        if remove:
            if state not in {"current","outdated"}:
                raise PatchError(_CONFLICT)
            target = dict.fromkeys(current)
        else:
            if state=="current":
                return _DETAILS[state]
            target = {**own,**_runtime(current,source)}
            if _state(target,own)!="current":
                raise PatchError(_CONFLICT)
        _commit(game,current,target)
        console_config.migrate_native(remove=remove)
        return "BL2 Mod e il suo runtime sono stati rimossi." if remove else "Menu F8 installato e verificato."


def install(source=None):
    return _change(source,False)


def remove():
    return _change(None,True)
