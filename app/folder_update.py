"""Manual, versioned updates of a managed BL2 MOD folder. No game launches."""
from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import re
import tempfile
from zipfile import ZipFile, BadZipFile

from deathtrap import PatchError
import game_install
import github_release
import save_backup


INVENTORY = "BL2-Mod.files.json"
_LIMIT = 32 << 20
_BAD = "Pacchetto di aggiornamento non valido."
_CHANGED = "La cartella o la versione è cambiata. Ripeti la verifica."
_LOCAL = "Apri Updater.exe nella cartella BL2 MOD completa di BL2-Mod.files.json."
_REQUIRED = {"app/controls.py","app/bl2_mod.zip","app/bootstrap.py","app/__main__.py",
             "app/installer_ui.py","app/game_install.py","Avvia BL2 Mod.cmd","README.md"}


def _check(condition, detail=_BAD):
    if not condition:
        raise PatchError(detail)


def number(version):
    _check(isinstance(version,str) and re.fullmatch(r"(?:0|[1-9][0-9]{0,5})(?:\.(?:0|[1-9][0-9]{0,5})){2}",version))
    return tuple(map(int,version.split(".")))


def _setup(version):
    return f"BL2-Mod-Setup-{version}.exe"


def _allowed(name):
    return (name in _REQUIRED or bool(re.fullmatch(r"app/[a-z_][a-z0-9_]*\.py",name))
            and name[4:-3] not in {"aux","con","prn","nul",*(f"{n}{i}" for n in ("com","lpt") for i in range(1,10))})


def _read(path):
    try:
        return save_backup._read(path,_LIMIT)[1]
    except FileNotFoundError:
        return None


def _digest(data):
    return sha256(data).hexdigest()


def package(version,data):
    """Only take the fixed local installer layout. No extractall or imported release scripts."""
    number(version)
    _check(0<len(data)<=4<<20)
    files = {}
    try:
        with ZipFile(BytesIO(data)) as archive:
            _check(len(archive.filelist)<=100 and sum(i.file_size for i in archive.filelist)<=12<<20)
            for entry in archive.filelist:
                root,_,name = entry.filename.partition("/")
                _check(root=="BL2 Mod" and entry.filename==entry.orig_filename and _allowed(name)
                       and name not in files and 0<entry.file_size<=4<<20
                       and not entry.flag_bits&1 and (entry.external_attr>>28) in (0,8))
                files[name] = archive.read(entry)
        _check(_REQUIRED<=files.keys())
        _check(files["app/controls.py"]==f'VERSION = "{version}"\n'.encode("ascii"))
        digest = _digest(files["app/bl2_mod.zip"]).encode("ascii")
        _check(files["app/bootstrap.py"].count(digest)==1)
        with ZipFile(BytesIO(files["app/bl2_mod.zip"])) as bundle:
            _check(len(bundle.filelist)<=160 and sum(i.file_size for i in bundle.filelist)<=12<<20)
            _check(len(set(bundle.namelist()))==len(bundle.filelist) and
                   all(re.fullmatch(r"bl2_mod/[a-z_][a-z0-9_]*\.py",name) for name in bundle.namelist()))
            _check(bundle.read("bl2_mod/version.py")==f"VERSION = '{version}'\n".encode("ascii"))
            _check(bundle.testzip() is None)
    except (BadZipFile,KeyError,RuntimeError,NotImplementedError) as exc:
        raise PatchError(_BAD) from exc
    return files


def inventory(version,files):
    """Also used to provision the updater once, from an exact known local build."""
    number(version)
    _check(_REQUIRED|{_setup(version)}<=files.keys())
    _check(all(_allowed(name) or name==_setup(version) for name in files))
    return json.dumps(dict(program="BL2 Mod",format=1,version=version,
                           files={name:_digest(data) for name,data in files.items()}),
                      sort_keys=True,indent=2).encode("ascii")


def local(root):
    save_backup._directory(root)
    save_backup._directory(root/"app")
    raw = _read(root/INVENTORY)
    _check(raw and len(raw)<=65536,_LOCAL)
    try:
        manifest = json.loads(raw)
        version,hashes = manifest["version"],manifest["files"]
        number(version)
        _check(isinstance(hashes,dict) and len(hashes)<=101,_LOCAL)
    except (TypeError,KeyError,ValueError) as exc:
        raise PatchError(_LOCAL) from exc
    before = {}
    for name,digest in hashes.items():
        _check(_allowed(name) or name==_setup(version),_LOCAL)
        data = _read(root/name)
        _check(data is not None and _digest(data)==digest,
               f"File mancante o modificato. Nessuna sostituzione di {name}.")
        before[name] = data
    _check(inventory(version,before)==raw,_LOCAL)
    _check(before["app/controls.py"]==f'VERSION = "{version}"\n'.encode("ascii"),_LOCAL)
    before[INVENTORY] = raw
    return version,before


@dataclass(frozen=True)
class Plan:
    current: str
    receipt: str
    release: github_release.Release
    files: dict
    game: dict

    @property
    def desktop(self):
        return number(self.release.version)>number(self.current)

    @property
    def steam(self):
        g = self.game
        return bool(g["state"]=="outdated" and not g["busy"] and not g["dependency"]
                    and g.get("path") and g.get("token") and g.get("installed_version")
                    and number(g["installed_version"])<number(self.release.version))


def _inputs(version,files):
    return version,files["app/bl2_mod.zip"],files["app/bootstrap.py"]


def check(root):
    current,before = local(root)
    # A previous run may already have updated the desktop while BL2 was open.
    release = github_release.latest("0.0.0")
    _check(release is not None,"Nessuna versione stabile disponibile su GitHub.")
    _check(number(release.version)>=number(current),"La copia locale è più recente. Nessun aggiornamento.")
    _check(release.setup is not None,"Alla release manca l’installatore per Windows.")
    files = package(release.version,github_release.download(release))
    if release.version==current:
        _check(_digest(before[_setup(current)])==release.setup.digest and
               {k:v for k,v in before.items() if k not in (INVENTORY,_setup(current))}==files,
               "La stessa versione su GitHub ha file diversi. Verifica la release.")
    game = game_install.inspect_update(*_inputs(release.version,files))
    return Plan(current,_digest(before[INVENTORY]),release,files,game)


def _write(path,before,after):
    _check(_read(path)==before,_CHANGED)
    if after is None:
        path.unlink()
        return
    save_backup._directory(path.parent)
    stream = tempfile.NamedTemporaryFile(dir=path.parent,delete=False,suffix=".tmp")
    tmp = Path(stream.name)
    stamp = os.fstat(stream.fileno())
    try:
        with stream:
            stream.write(after)
            stream.flush()
            os.fsync(stream.fileno())
        _check(_read(tmp)==after and _read(path)==before,_CHANGED)
        if before is None:
            tmp.rename(path)  # On Windows this refuses to replace an unexpected file.
        else:
            os.replace(tmp,path)
    finally:
        if tmp.exists() and os.path.samestat(tmp.lstat(),stamp):
            tmp.unlink()


def _commit(root,before,after):
    changed = [name for name in sorted(before.keys()|after.keys())
               if name!=INVENTORY and before.get(name)!=after.get(name)]
    changed.sort(key=lambda k:k not in after)
    changed.append(INVENTORY)
    for name in changed:
        _check(_read(root/name)==before.get(name),f"File da conservare. Controlla {name}.")
    done = []
    try:
        for name in changed:
            _write(root/name,before.get(name),after.get(name))
            done.append(name)
        _check(local(root)[1]==after,_CHANGED)
    except Exception as exc:
        try:
            for name in reversed(done):
                _write(root/name,after.get(name),before.get(name))
        except Exception as restore:
            raise PatchError("Ripristino incompleto. Verifica la cartella BL2 MOD.") from restore
        raise PatchError("Aggiornamento annullato. Controlla spazio e permessi della cartella.") from exc


def apply(root,plan,include_game):
    """Called only by the explicit confirmation. Never execute a downloaded setup."""
    _check(plan.desktop or (include_game and plan.steam),_CHANGED)
    _check(not include_game or plan.steam,_CHANGED)
    fresh = check(root)
    _check((plan.current,plan.receipt,plan.release,plan.files)==
           (fresh.current,fresh.receipt,fresh.release,fresh.files),_CHANGED)
    if include_game:
        _check(fresh.steam and fresh.game["token"]==plan.game["token"]
               and fresh.game["path"]==plan.game["path"],"Stato di BL2 cambiato. Ripeti la verifica.")
    version = fresh.release.version
    if fresh.desktop:
        exe = github_release.download(fresh.release.setup)
        _check(exe.startswith(b"MZ") and _digest(exe)==fresh.release.setup.digest)
        try:
            with ZipFile(BytesIO(exe)) as setup:
                _check(sum(z.file_size for z in setup.filelist)<=96<<20)
                for name,data in fresh.files.items():
                    if name.startswith("app/"):
                        _check(setup.read(name)==data)
        except (BadZipFile,KeyError,RuntimeError) as exc:
            raise PatchError(_BAD) from exc
        current,before = local(root)
        _check(current==plan.current and _digest(before[INVENTORY])==plan.receipt,_CHANGED)
        after = {**fresh.files,_setup(version):exe}
        after[INVENTORY] = inventory(version,after)
        _commit(root,before,after)
    if include_game:
        try:
            game_install.update_only(plan.game["token"],plan.game["path"],version=version,
                                     bundle=fresh.files["app/bl2_mod.zip"],boot=fresh.files["app/bootstrap.py"])
            result = game_install.inspect_update(*_inputs(version,fresh.files))
            _check(result.get("installed_version")==version and result["state"] in ("current","cleanup"))
        except Exception as exc:
            raise PatchError(f"Cartella aggiornata alla {version}. Menu F8 da verificare a gioco chiuso.") from exc
        return f"Cartella e menu F8 aggiornati alla {version}."
    return f"Cartella aggiornata alla {version}. I file in Steam sono rimasti invariati."
