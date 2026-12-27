"""Install the in-game package from fixed local inputs. No process launches."""
import ctypes
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import re
import tempfile
from threading import RLock
from zipfile import BadZipFile, ZipFile, ZIP_DEFLATED, ZIP_STORED
from zlib import error as ZlibError

import console_config
from controls import VERSION
from deathtrap import PatchError
import legacy_files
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
_CHANGED = "I file sono cambiati. Premi Verifica prima di continuare."
_DETAILS = {
    "missing":"Installa il menu interno e i soli componenti necessari del runtime locale Willow2 3.8.",
    "current":"Avvia il gioco da Steam e premi F8 per aprire il menu. Le mod partono disattivate.",
    "damaged":"Alcuni file mancano. Puoi ripristinarli con il gioco chiuso.",
    "outdated":"È disponibile una nuova versione del menu interno.",
    "cleanup":"La versione installata è aggiornata. Puoi rimuovere i file delle vecchie mod riconosciute.",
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


def _package(version,bundle,boot):
    if boot.count(_digest(bundle).encode("ascii"))!=1:
        raise PatchError("Pacchetto del menu incompleto. Estrai di nuovo l’installatore.")
    files = {_BUNDLE:bundle,_START:boot}
    files[_MARKER] = _manifest(version,{k:_digest(v) for k,v in files.items()})
    return files


def _own():
    if (_HERE/"ingame").is_dir():
        from runtime_build import bundle
        package = bundle(("__init__","runtime","bridge","menu","panel","panel_input","map_target",
                          "system_pointer","fast_travel","container_loot","enemy_drops","arena_gather",
                          "coop","lobby","hosting","server_frontend","server_mode","dialog_skip",
                          "guest_teleport","revive","voice","rank50","fifth_damage"),VERSION)
        boot = save_backup._read(_HERE/"ingame/bootstrap.py",65536)[1]
        boot = boot.replace(b"__BUNDLE_SHA__",_digest(package).encode("ascii"))
    else:
        package = save_backup._read(_HERE/"bl2_mod.zip",4<<20)[1]
        boot = save_backup._read(_HERE/"bootstrap.py",65536)[1]
    return _package(VERSION,package,boot)


def _inputs(release):
    """The caller verifies the release source. Check its menu without importing it."""
    if release is None:
        return VERSION,_own()
    version,bundle,boot = release
    try:
        if (not isinstance(version,str) or not re.fullmatch(r"(?:0|[1-9][0-9]*)(?:\.(?:0|[1-9][0-9]*)){2}",version)
                or not isinstance(bundle,bytes) or not 0<len(bundle)<=4<<20
                or not isinstance(boot,bytes) or not 0<len(boot)<=65536):
            raise ValueError
        with ZipFile(BytesIO(bundle)) as archive:
            names = archive.namelist()
            if (len(names)!=len(set(name.casefold() for name in names))
                    or "bl2_mod/__init__.py" not in names
                    or sum(item.file_size for item in archive.infolist())>16<<20
                    or any(item.orig_filename!=item.filename
                           or not re.fullmatch(r"bl2_mod/[a-zA-Z_][a-zA-Z_0-9]*\.py",item.filename)
                           or item.compress_type not in (ZIP_STORED,ZIP_DEFLATED)
                           for item in archive.infolist())
                    or archive.read("bl2_mod/version.py")!=f"VERSION = {version!r}\n".encode("ascii")
                    or archive.testzip() is not None):
                raise ValueError
    except (ValueError,KeyError,OSError,RuntimeError,EOFError,BadZipFile,ZlibError):
        raise PatchError("Pacchetto di aggiornamento non valido o versione diversa da quella prevista.") from None
    return version,_package(version,bundle,boot)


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
                raise PatchError(f"File estraneo in Win32/Plugins, conservato senza modifiche. {path.name}")
    return {name:_read(game/name) for name in (*loader_files.FILES,_BUNDLE,_START,_MARKER)}


def _version(value):
    return tuple(map(int,value.split(".")))


def _state(current,own,target_version):
    """Return a version only for an intact, verified installation."""
    marker = current[_MARKER]
    if not marker:
        occupied = next((name for name,data in current.items() if data is not None),None)
        if occupied:
            raise PatchError(f"Installazione senza manifesto. File conservato in {occupied}.")
        return "missing",""
    try:
        doc = json.loads(marker)
        version,hashes = doc["version"],doc["files"]
        if (not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+",version) or
                not isinstance(hashes,dict) or set(hashes)!={_START,_BUNDLE} or
                not all(re.fullmatch("[0-9a-f]{64}",v) for v in hashes.values()) or
                _manifest(version,hashes)!=marker):
            raise ValueError
        if _version(version)>_version(target_version):
            raise PatchError("Versione installata più recente. Usa il relativo installatore.")
    except PatchError:
        raise
    except (ValueError,TypeError,KeyError,AttributeError):
        raise PatchError(_CONFLICT) from None
    for key,digest in {**loader_files.HASHES,**hashes}.items():
        if current[key] is not None and _digest(current[key])!=digest:
            raise PatchError(f"File modificato, conservato senza sostituzione. {key}")
    if None in current.values():
        return "damaged",""
    return ("current" if own[_MARKER]==marker else "outdated"),version


def _runtime(current,source):
    if all(current[k] is not None for k in loader_files.FILES):
        return {k:current[k] for k in loader_files.FILES}
    if not source:
        embedded = _HERE/"runtime"
        if embedded.is_dir():
            return loader_files.embedded(embedded)
        source = _HERE.parent/"componenti/willow2-sdk.zip"
        if not source.is_file():
            raise PatchError("Scegli lo ZIP originale di Willow2 3.8 già presente sul PC.")
    return loader_files.payload(source)


def _plan(current,own,obsolete,protected):
    """Summarize only known game files and bind confirmations to this snapshot."""
    desired = {**loader_files.HASHES,**{name:_digest(data) for name,data in own.items()}}
    present = {name:_digest(data) if data is not None else None
               for name,data in {**current,**obsolete}.items()}
    token = _digest(json.dumps([present,desired,protected],sort_keys=True).encode("utf-8"))
    return dict(add=tuple(sorted(k for k in desired if present[k] is None)),
                update=tuple(sorted(k for k in desired if present[k] and present[k]!=desired[k])),
                obsolete=tuple(sorted(obsolete)),protected=protected,token=token)


def inspect(source=None):
    return _inspect(source,None)


def inspect_update(version,bundle,boot):
    """Inspect an already verified release against the installed game."""
    return _inspect(None,(version,bundle,boot))


def _inspect(source,release):
    info = dict(state="unavailable",busy=False,detail="",dependency="",path="",installed_version="")
    try:
        with _LOCK:
            game = _game()
            info.update(busy=_busy(),path=str(game))
            version,own = _inputs(release)
            info["state"] = "conflict"
            current = _read_all(game)
            state,installed = _state(current,own,version)
            obsolete,protected = legacy_files.scan(game)
            info.update(_plan(current,own,obsolete,protected))
            if state=="current" and obsolete:
                state = "cleanup"
            info.update(state=state,detail=_DETAILS[state],installed_version=installed)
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


def _backup_obsolete(obsolete):
    folder = save_backup._directory(Path(os.environ.get("LOCALAPPDATA","")))
    for part in ("BL2 Mod","Backup","Installazione"):
        folder = folder/part
        folder.mkdir(exist_ok=True)
        save_backup._directory(folder)
    with tempfile.NamedTemporaryFile(dir=folder,prefix="BL2-Mod-",suffix=".zip",delete=False) as f:
        path = Path(f.name)
        with ZipFile(f,"w",compression=ZIP_DEFLATED) as z:
            for name,data in obsolete.items():
                z.writestr(name,data)
        f.flush()
        os.fsync(f.fileno())
    with ZipFile(path) as z:
        if {key:z.read(key) for key in z.namelist()}!=obsolete:
            raise PatchError("Copia dei vecchi file non riuscita. Nessuna rimozione.")
    return path


def _commit(game,current,target,obsolete=None):
    # Disable the loader first and only publish it when every other file is in place.
    obsolete = obsolete or {}
    changes = []
    change_package = current!=target
    if change_package and current[_LOADER] is not None:
        changes.append((_LOADER,current[_LOADER],None))
    changes.extend((k,v,target[k]) for k,v in current.items() if k!=_LOADER and v!=target[k])
    changes.extend((key,data,None) for key,data in obsolete.items())
    if change_package and target[_LOADER] is not None:
        changes.append((_LOADER,None,target[_LOADER]))
    done = []
    try:
        if _game()!=game or _busy() or _read_all(game)!=current:
            raise PatchError(_BUSY)
        if obsolete and legacy_files.scan(game)[0]!=obsolete:
            raise PatchError(_CHANGED)
        for key,before,after in changes:
            if key==_LOADER and after is not None:
                if _busy() or _read_all(game)!={**target,_LOADER:None}:
                    raise PatchError(_BUSY)
            _write(game/key,before,after)
            done.append((key,before,after))
        if _read_all(game)!=target or any(_read(game/key) is not None for key in obsolete):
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


def _change(source,remove,expected=None,*,update_path=None,release=None,server_path=None):
    with _LOCK:
        game = _game()
        if update_path is not None and str(game)!=update_path:
            raise PatchError(_CHANGED)
        if _busy():
            raise PatchError(_BUSY)
        version,own = _inputs(release)
        current = _read_all(game)
        state,installed = _state(current,own,version)
        obsolete,protected = legacy_files.scan(game)
        if expected is not None and _plan(current,own,obsolete,protected)["token"]!=expected:
            raise PatchError(_CHANGED)
        if server_path is not None and (server_path!=str(game) or obsolete or protected
                                         or state not in {"missing","outdated","current"}):
            raise PatchError(_CHANGED)
        if update_path is not None:
            # Keep same-version replacements, repairs and legacy cleanup manual.
            if state!="outdated" or _version(installed)>=_version(version):
                raise PatchError("Serve un’installazione integra di una versione precedente.")
            obsolete = {}
        if remove:
            if state not in {"current","outdated"}:
                raise PatchError(_CONFLICT)
            target = dict.fromkeys(current)
            obsolete = {}
        else:
            if state=="current" and not obsolete:
                return _DETAILS[state]
            target = {**own,**_runtime(current,source)}
            if _state(target,own,version)!=("current",version):
                raise PatchError(_CONFLICT)
        if obsolete:
            _backup_obsolete(obsolete)
        _commit(game,current,target,obsolete)
        if server_path is not None:
            return f"BL2 Mod Server {version} installato e verificato."
        if update_path is not None:
            return f"Menu F8 aggiornato alla versione {version} e verificato."
        console_config.migrate_native(remove=remove)
        if obsolete:
            return (f"Menu F8 verificato. Rimossi {len(obsolete)} file obsoleti. "
                    r"Copia in %LOCALAPPDATA%\BL2 Mod\Backup\Installazione.")
        return "BL2 Mod e il suo runtime sono stati rimossi." if remove else "Menu F8 installato e verificato."


def install(source=None,*,expected=None):
    return _change(source,False,expected)


def install_server(expected,expected_path):
    """Only install the inspected runtime. Do not migrate console bindings or clean up files."""
    if not isinstance(expected,str) or not isinstance(expected_path,str):
        raise PatchError(_CHANGED)
    return _change(None,False,expected,server_path=expected_path)


def update_only(expected,expected_path,*,version=None,bundle=None,boot=None):
    """Upgrade the inspected game only, leaving legacy files and settings alone."""
    if not isinstance(expected,str) or not isinstance(expected_path,str):
        raise PatchError(_CHANGED)
    release = None if version is None and bundle is None and boot is None else (version,bundle,boot)
    return _change(None,False,expected,update_path=expected_path,release=release)


def remove(*,expected=None):
    return _change(None,True,expected)
