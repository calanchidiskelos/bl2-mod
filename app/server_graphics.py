"""Private UE3 engine configuration for a windowed Monitor launch.

The caller checks the Steam build and that BL2 is closed. Leave the original
WillowEngine.ini in place even if Steam fails, BL2 crashes or the Monitor exits
first. The next ordinary launch has no ENGINEINI override.
"""
import os
from pathlib import Path
import re
import tempfile

import console_config
import map_bl2
import save_backup
import server_link


_LIMIT = 2 * 1024 * 1024
_OWNER = b"BL2 Mod Monitor graphics cache v1\n"
# The Steam build's DefaultCompat.ini uses 2 for low texture quality.
# SystemOptions[13] in WillowGame.int maps index 3 to the native 60 FPS cap.
# This is also the recovery profile, identical to 0.10.2.
_SETTINGS = {
    "systemsettings": {
        "frameratelocking": "3", "usevsync": "False", "bautodetectsettings": "False",
        "fullscreen": "False", "windowedfullscreen": "False", "busemaxqualitymode": "False",
        "texturequality": "2", "viewdistance": "0", "detailmode": "0",
        "foliagedrawradiusmultiplier": "0.500000", "physxlevel": "0",
        "maxanisotropy": "0", "fxaa": "False", "numberofdecals": "0",
        "dynamicdecals": "False", "dynamicshadows": "False",
        "lightenvironmentshadows": "False", "bloom": "False",
        "lensflares": "False", "ballowlightshafts": "False",
        "ambientocclusion": "False", "depthoffield": "False",
        "motionblur": "False", "distortion": "False", "filtereddistortion": "False",
    },
    "willowgame.willowgameengine": {"bpauselostfocuswindowed": "False"},
}
_HEADER = re.compile(r"\s*\[([^\]]+)\]\s*(?:[;#].*)?")
_VALUE = re.compile(r"(\s*\w+\s*=\s*)(true|false|\d+(?:\.\d+)?)(\s*(?:[;#].*)?)", re.I)


# Only touch present, unambiguous scalar options in the private PC profile.
# Never change physics, destruction, pawn visibility, animation, UI or AI.
_MINIMUM = {
    "staticdecals":"False", "unbatcheddecals":"False", "dynamiclights":"False",
    "shsecondarylighting":"False", "allowradialblur":"False",
    "allowsubsurfacescattering":"False", "allowimagereflections":"False",
    "allowimagereflectionshadowing":"False", "fogvolumes":"False",
    "speedtreeleaves":"False", "speedtreefronds":"False",
    "dropparticledistortion":"True", "ballowseparatetranslucency":"False",
    "ballowtemporalaa":"False", "ballowd3d9msaa":"False", "maxmultisamples":"1",
    "ballowhardwareshadowfiltering":"False", "benableforegroundshadowsonworld":"False",
    "benableforegroundselfshadowing":"False", "ballowwholescenedominantshadows":"False",
    "motionblurpause":"False", "motionblurskinning":"0", "trilinear":"False",
    "usehighqualitybloom":"False", "upscalescreenpercentage":"True",
    "screenpercentage":"50.000000",
}
_DEFAULT_POST = re.compile(r"(\s*DefaultPostProcessName\s*=\s*WillowEngineMaterials\.)"
                           r"WillowScenePostProcess(\s*(?:[;#].*)?)",re.I)


def _profile(data, *, minimum=True):
    """Change existing scalar fields only. UE3 arrays use repeated keys."""
    bom, codec, text = console_config._decode(data)
    if "\0" in text:
        raise ValueError
    remaining = {name: fields.copy() for name, fields in _SETTINGS.items()}
    seen = set()
    optional = {}
    section = ""
    lines = re.split(r"(\r\n?|\n)", text)
    for index in range(0, len(lines), 2):
        line = lines[index]
        if line.lstrip().startswith("["):
            header = _HEADER.fullmatch(line)
            if not header:
                raise ValueError
            section = header[1].strip().casefold()
            if section in remaining and section in seen:
                raise ValueError
            seen.add(section)
        elif (minimum and section=="engine.engine" and
              line.partition("=")[0].strip().lstrip("+-.!").casefold()=="defaultpostprocessname"):
            match = _DEFAULT_POST.fullmatch(line)
            key = "defaultpostprocessname"
            optional[key] = ((index,match[1]+"RyanScenePostProcess"+match[2])
                             if match and key not in optional else None)
        elif section in remaining:
            key = line.partition("=")[0].strip().lstrip("+-.!").strip().casefold()
            if minimum and section=="systemsettings" and key in _MINIMUM:
                match = _VALUE.fullmatch(line)
                value = _MINIMUM[key]
                flag = value in ("True","False")
                if (key in optional or not match or
                        flag != (match[2].lower() in ("true","false"))):
                    optional[key] = None
                else:
                    optional[key] = index, match[1]+value+match[3]
                continue
            if key not in _SETTINGS[section]:
                continue
            match = _VALUE.fullmatch(line)
            if not match or key not in remaining[section]:
                raise ValueError
            value = remaining[section].pop(key)
            if value.casefold() != match[2].casefold():
                lines[index] = match[1] + value + match[3]
    if any(remaining.values()) or not {"engine.engine", "iniversion"} <= seen:
        raise ValueError
    for key, entry in optional.items():
        if entry and (key!="screenpercentage" or optional.get("upscalescreenpercentage")):
            index, value = entry
            lines[index] = value
    return bom + "".join(lines).encode(codec)


def _single_token(path):
    # Steam forwards this as a single UE3 token. Do not depend on quotes
    # surviving a second command line parse, short names or shell expansion.
    return len(str(path)) < 240 and bool(re.fullmatch(r"(?:[A-Za-z]:)?[/\\][\w./\\-]+", str(path)))


def _destination():
    local = save_backup._directory(Path(os.environ.get("LOCALAPPDATA", "")))
    folder = local / "BL2ModHost"
    target = folder / "MonitorEngine.ini"
    if not _single_token(target):
        raise ValueError
    owner = folder / "cache-v1"
    try:
        folder.mkdir()
    except FileExistsError:
        save_backup._directory(folder)
    else:
        save_backup._directory(folder)
        with owner.open("xb") as stream:
            stream.write(_OWNER)
    if save_backup._read(owner, len(_OWNER))[1] != _OWNER:
        raise ValueError
    return target


_RECOVERY = "graphics-recovery-0103.json"


def recover():
    """Latch the previous preset for future launches. Never restart to apply it."""
    server_link._put(_destination().parent,_RECOVERY,previous=True)


def _prepare():
    source = map_bl2._directory().parent / "Config" / "WillowEngine.ini"
    original, data = save_backup._read(source, _LIMIT)
    prepared = _profile(data)
    target = _destination()
    if (target.parent/_RECOVERY).exists():
        target = target.with_name("MonitorSafe.ini")
        prepared = _profile(data,minimum=False)
    try:
        # UE3 can rewrite this private copy at exit. Start each new session
        # from the current personal configuration instead of the old copy.
        save_backup._safe(target.lstat(), False)
    except FileNotFoundError:
        pass
    stream = tempfile.NamedTemporaryFile(dir=target.parent, delete=False)
    temp = Path(stream.name)
    try:
        with stream:
            stream.write(prepared)
        if save_backup._read(temp, _LIMIT)[1] != prepared:
            raise ValueError
        save_backup._read(source, _LIMIT, original)
        os.replace(temp, target)
    finally:
        temp.unlink(missing_ok=True)
    return target


def launch_args(log):
    """Return one private override or preserve the existing windowed launch."""
    try:
        path = _prepare()
    except (OSError, ValueError, RuntimeError):
        log("Profilo grafico del Monitor non disponibile. Avvio con la grafica abituale.")
        return ()
    log("Ripristino del profilo 0.10.2 a 60 FPS." if path.name=="MonitorSafe.ini"
        else "Dettagli minimi richiesti a 60 FPS. Verifico la scala 3D in partita.")
    return ("-ENGINEINI=" + str(path),)
