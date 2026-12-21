"""Verify a local Willow2 3.8 ZIP and return a fixed, in-memory runtime inventory."""
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import stat
from zipfile import BadZipFile, ZipFile, ZIP_DEFLATED
from zlib import error as ZlibError

from deathtrap import PatchError
import save_backup


ARCHIVE_SIZE = 12812753
ARCHIVE_SHA = "e1862ddb282cf845369c9ca1ca70ac180d6104cce25d8a133557fc74e157b4c7"
LOADER = "Binaries/Win32/ddraw.dll"
_PLUGINS = "Binaries/Win32/Plugins/"
CONFIG = _PLUGINS+"unrealsdk.toml"
# The original paths are relative to Plugins. Keep the two runtime sections
# only. The installer supplies our own sdk_mods/__main__.py separately.
TOML = br'''[unrealsdk]
locking_function_calls = true

[pyunrealsdk]
init_script = "..\\..\\..\\sdk_mods\\__main__.py"
pyexec_root = "..\\..\\..\\sdk_mods"
'''

# Hash the installed bytes, including the reduced configuration. Python 3.14
# provides zlib and SHA-256 internally. ctypes needs its extension and libffi.
HASHES = {
    _PLUGINS+"python3.dll": "a8dca7db879ada486d5d14c8c783c9d063f6caca2ef8376b3f6423593d8b1654",
    _PLUGINS+"python314.dll": "a91196b90f3e2b9b1e5bea226f3a2f904705d67085fabe5a3655300ceea06ea0",
    _PLUGINS+"python314.zip": "8a62f6ade04c8f0dd3b46162b8cf0c3378d7314af6e1f731a37005c92e35b1e2",
    _PLUGINS+"python314._pth": "352965caa51c6d24dc9efadd76b359a7012879b23d2c1e65b614b4eb5b580d7c",
    _PLUGINS+"DLLs/libffi-8.dll": "b982741576a050860c3f3608c7b269dbd35ab296429192b8afa53f1f190069c0",
    _PLUGINS+"DLLs/_ctypes.pyd": "859fa24b8fdf82d0bd4f4819e15e50806e894b48bf337b34638ac1630855337c",
    _PLUGINS+"unrealsdk.dll": "7921eca8e44d30db08d9741b70cfe8a19904cd52049f4a5ff98b0b0a88e2c05c",
    _PLUGINS+"pyunrealsdk.dll": "a1c4647367dd4828d6e3b87e9c8fad131d8c1fd6179512105c9631033aad652a",
    CONFIG: "13ee47f7b479998d0f350c2a817ed9c210a063ffa90967161fe97c82880fa62c",
    LOADER: "8700509ac7b502d3680dd47897e6c5af90ddb48eb607f4c3322d787d096c0c64",
}
FILES = tuple(HASHES)
_INVALID = "Archivio non riconosciuto. Seleziona lo ZIP originale di Willow2 3.8."


def embedded(folder):
    """Only our ten pinned game files, never a user-provided list of paths."""
    try:
        result = {}
        for key in FILES:
            data = save_backup._read(folder/key, 6*1024*1024)[1]
            if sha256(data).hexdigest()!=HASHES[key]:
                raise ValueError
            result[key] = data
        return result
    except (OSError,ValueError):
        raise PatchError("Componenti interni incompleti. Usa una copia integra dell’installatore.") from None


def payload(path):
    """Read only verified entries. Never extract, import or execute the archive."""
    try:
        _,raw = save_backup._read(Path(path),ARCHIVE_SIZE)
        if len(raw)!=ARCHIVE_SIZE or sha256(raw).hexdigest()!=ARCHIVE_SHA:
            raise ValueError
        out = {}
        with ZipFile(BytesIO(raw)) as archive:
            names = [entry.filename.casefold() for entry in archive.infolist()]
            if len(names)!=len(set(names)):
                raise ValueError
            for name in FILES:
                entry = archive.getinfo(name)
                if (entry.orig_filename!=name or entry.flag_bits or entry.compress_type!=ZIP_DEFLATED
                        or stat.S_IFMT(entry.external_attr>>16) not in (0,stat.S_IFREG)
                        or not 0<entry.file_size<=6*1024*1024):
                    raise ValueError
                data = archive.read(entry)
                if name==CONFIG:
                    if not data.startswith(TOML+b"\n[mod_manager]\n"):
                        raise ValueError
                    data = TOML
                if sha256(data).hexdigest()!=HASHES[name]:
                    raise ValueError
                out[name] = data
        return out
    except (OSError,ValueError,TypeError,KeyError,RuntimeError,BadZipFile,ZlibError,EOFError):
        raise PatchError(_INVALID) from None
