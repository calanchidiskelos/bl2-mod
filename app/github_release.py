"""BL2 Mod releases. Only the server also accepts an in-memory GitHub token."""
from dataclasses import dataclass
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import subprocess
from threading import Timer

from deathtrap import PatchError
import save_backup


_REPO = "calanchidiskelos/bl2-mod"
_REPO_ID = 1504258493
_ENDPOINT = f"repos/{_REPO}/releases"
_API = f"https://api.github.com/{_ENDPOINT}"
_WEB = f"https://github.com/{_REPO}/releases"
_VERSION = re.compile(r"(?:0|[1-9][0-9]*)(?:\.(?:0|[1-9][0-9]*)){2}")
_SHA = re.compile(r"[0-9a-f]{64}")
_ZIP_TYPES = {"application/zip", "application/x-zip-compressed", "application/octet-stream"}
_EXE_TYPES = {"application/x-msdownload", "application/x-msdos-program", "application/octet-stream",
              "application/vnd.microsoft.portable-executable", "application/x-ms-dos-executable"}
_MISSING = "Installa GitHub CLI in Program Files e accedi a github.com con gh auth login."
_UNAVAILABLE = "GitHub non disponibile. Controlla la connessione e l’accesso al progetto con GitHub CLI."
_INVALID = "La versione pubblicata su GitHub non contiene un pacchetto di BL2 Mod verificabile."
_CORRUPT = "Dimensione o impronta SHA-256 del download non valida. Nessun file aggiornato."
_SERVER_INVALID = "Versione server non verificabile nel repository privato di BL2 Mod."
_SERVER_ABSENT = "Nessuna versione stabile del server pubblicata su GitHub."
_SERVER_ACCESS = "Verifica la connessione e l’accesso in lettura al repository privato di BL2 Mod."
_SERVER_TAG = "server-v"
_PAGE_SIZE = 50
_MAX_PAGES = 10
_ASSET_HOST = "release-assets.githubusercontent.com"


@dataclass(frozen=True)
class Setup:
    version: str
    asset_id: int
    size: int
    digest: str


@dataclass(frozen=True)
class Release:
    version: str
    asset_id: int
    size: int
    digest: str
    setup: Setup | None = None


def _executable():
    # Read the machine's x64 installation directory, ignoring PATH and ProgramFiles overrides.
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows\CurrentVersion",
                            0, winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as key:
            folder, kind = winreg.QueryValueEx(key, "ProgramFilesDir")
        if kind != winreg.REG_SZ:
            raise ValueError
        directory = save_backup._directory(Path(folder) / "GitHub CLI")
        exe = directory / "gh.exe"
        info = exe.lstat()
        save_backup._safe(info, False)
        if not info.st_size or exe.resolve(strict=True) != exe:
            raise ValueError
        return exe
    except (ImportError, OSError, TypeError, ValueError, RuntimeError):
        raise PatchError(_MISSING) from None


def _environment():
    # Keep the user's normal gh config and Windows credential store. Do not pass
    # token overrides, debug flags, git configuration, pagers or proxy credentials.
    keep = ("SYSTEMROOT", "WINDIR", "USERPROFILE", "APPDATA", "LOCALAPPDATA", "TMP", "TEMP")
    env = {key: os.environ[key] for key in keep if key in os.environ}
    config = os.environ.get("GH_CONFIG_DIR")
    if config and Path(config).is_absolute() and not config.startswith(("\\\\", "//")):
        env["GH_CONFIG_DIR"] = config
    env.update(GH_PROMPT_DISABLED="1", GH_NO_UPDATE_NOTIFIER="1",
               GH_NO_EXTENSION_UPDATE_NOTIFIER="1", GH_PAGER="")
    return env


def _api(endpoint, limit, *, binary=False):
    exe = _executable()
    args = [str(exe), "api", "--hostname", "github.com"]
    if binary:
        args += ["-H", "Accept:application/octet-stream"]
    args.append(endpoint)
    try:
        with subprocess.Popen(args, cwd=str(exe.parent), env=_environment(), shell=False,
                              stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL,
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)) as proc:
            # A timeout on wait() alone cannot interrupt a blocked pipe read.
            timer = Timer(60 if binary else 20, proc.kill)
            timer.daemon = True
            try:
                timer.start()
                data = proc.stdout.read(limit + 1)
                if len(data) > limit:
                    raise PatchError(_CORRUPT if binary else _INVALID)
                if proc.wait() != 0:
                    raise PatchError(_UNAVAILABLE)
                return data
            finally:
                timer.cancel()
                if proc.poll() is None:
                    proc.kill()
    except PatchError:
        raise
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError):
        raise PatchError(_UNAVAILABLE) from None


def _number(version):
    if not isinstance(version, str) or not _VERSION.fullmatch(version):
        raise PatchError(_INVALID)
    try:
        return tuple(map(int, version.split(".")))
    except ValueError:
        raise PatchError(_INVALID) from None


def _valid_id(value):
    return type(value) is int and 0 < value < 1 << 63


def _validate(asset):
    if type(asset) not in (Release, Setup):
        raise PatchError(_INVALID)
    _number(asset.version)
    maximum = (32 if type(asset) is Setup else 4) << 20
    if (not _valid_id(asset.asset_id) or type(asset.size) is not int or not 0 < asset.size <= maximum
            or not isinstance(asset.digest, str) or not _SHA.fullmatch(asset.digest)):
        raise PatchError(_INVALID)
    return asset


def _asset(item, version, kind, *, prefix="v"):
    digest = item["digest"]
    if (item["state"] != "uploaded" or item["url"] != f"{_API}/assets/{item['id']}"
            or item["browser_download_url"] != f"{_WEB}/download/{prefix}{version}/{item['name']}"
            or item["content_type"] not in (_EXE_TYPES if kind is Setup else _ZIP_TYPES)
            or not isinstance(digest, str) or not digest.startswith("sha256:")):
        raise PatchError(_INVALID)
    return _validate(kind(version, item["id"], item["size"], digest[7:]))


def _unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise PatchError(_INVALID)
    return result


def latest(current_version):
    """Return a newer stable release, or None if the local version is current."""
    current = _number(current_version)
    data = _api(f"{_ENDPOINT}/latest", 1 << 20)
    try:
        doc = json.loads(data.decode("utf-8"), object_pairs_hook=_unique)
        tag = doc["tag_name"]
        if (doc["draft"] is not False or doc["prerelease"] is not False
                or not isinstance(tag, str) or not tag.startswith("v")
                or not _valid_id(doc["id"]) or doc["url"] != f"{_API}/{doc['id']}"
                or doc["html_url"] != f"{_WEB}/tag/{tag}"):
            raise PatchError(_INVALID)
        version = tag[1:]
        if _number(version) <= current:
            return None
        items = doc["assets"]
        if not isinstance(items, list):
            raise PatchError(_INVALID)
        names, ids = set(), set()
        package = setup = None
        for item in items:
            name, number = item["name"], item["id"]
            if (not isinstance(name, str) or not name or name.casefold() in names
                    or not _valid_id(number) or number in ids):
                raise PatchError(_INVALID)
            names.add(name.casefold())
            ids.add(number)
            if name == f"BL2-Mod-{version}.zip":
                package = _asset(item, version, Release)
            elif name == f"BL2-Mod-Setup-{version}.exe":
                setup = _asset(item, version, Setup)
        if package is None:
            raise PatchError(_INVALID)
        return Release(version, package.asset_id, package.size, package.digest, setup)
    except (KeyError, TypeError, ValueError, RecursionError):
        raise PatchError(_INVALID) from None


def download(release):
    """Fetch only the numeric asset ID from this repo and verify the exact bytes."""
    asset = _validate(release)
    data = _api(f"{_ENDPOINT}/assets/{asset.asset_id}", asset.size, binary=True)
    if len(data) != asset.size or sha256(data).hexdigest() != asset.digest:
        raise PatchError(_CORRUPT)
    return data


def _https_api(endpoint, limit, token, *, binary):
    # The desktop CLI bundle does not require the Python TLS libraries.
    import http.client
    import ssl

    if type(token) is not str or not re.fullmatch(r"github_pat_[A-Za-z0-9_-]{20,244}", token):
        raise PatchError("Inserisci un token GitHub fine-grained valido.")
    try:
        # No proxy, netrc, automatic redirects or SSLKEYLOGFILE from the environment.
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        context.load_default_certs()
        host, path = "api.github.com", "/" + endpoint
        for hop in range(2):
            headers = {"User-Agent": "BL2-Mod-Server",
                       "Accept": "application/octet-stream" if binary else "application/vnd.github+json"}
            if not hop:
                headers["Authorization"] = "Bearer " + token
            conn = http.client.HTTPSConnection(host, timeout=60 if binary else 20, context=context)
            try:
                conn.set_debuglevel(0)
                conn.request("GET", path, headers=headers)
                response = conn.getresponse()
                if response.status == 200:
                    data = response.read(limit + 1)
                    if len(data) > limit:
                        raise PatchError(_CORRUPT if binary else _SERVER_INVALID)
                    return data
                if not binary or hop or response.status not in (301, 302, 303, 307, 308):
                    raise PatchError(_SERVER_ACCESS)
                # Only a binary download may cross hosts, once, with fresh headers.
                # Never pass an untrusted URL to a client as a hostname or absolute URI.
                locations = response.headers.get_all("Location", [])
                prefix = "https://" + _ASSET_HOST
                if (len(locations) != 1 or not locations[0].startswith(prefix + "/")
                        or len(locations[0]) > 16384 or not locations[0].isascii()
                        or not locations[0].isprintable() or any(c in locations[0] for c in " #\\")
                        or locations[0].startswith(prefix + "//")):
                    raise PatchError(_SERVER_INVALID)
                host, path = _ASSET_HOST, locations[0][len(prefix):]
            finally:
                conn.close()
    except PatchError:
        raise
    except (OSError, ValueError, http.client.HTTPException):
        # Do not expose HTTP bodies, signed redirect URLs or exception details.
        raise PatchError(_SERVER_ACCESS) from None


def _server_api(endpoint, limit, token, *, binary=False):
    if type(token) is str and token == "":
        return _api(endpoint, limit, binary=binary)
    return _https_api(endpoint, limit, token, binary=binary)


def _server_json(endpoint, token):
    data = _server_api(endpoint, 2 << 20, token)
    try:
        return json.loads(data.decode("utf-8"), object_pairs_hook=_unique)
    except (TypeError, ValueError, RecursionError):
        raise PatchError(_SERVER_INVALID) from None


def _server_repo(token):
    endpoint = "repos/" + _REPO
    repo = _server_json(endpoint, token)
    if (type(repo) is not dict or repo.get("private") is not True
            or type(repo.get("id")) is not int or repo["id"] != _REPO_ID
            or repo.get("full_name") != _REPO or repo.get("url") != "https://api.github.com/" + endpoint):
        raise PatchError(_SERVER_INVALID)


def _server_asset(doc, version):
    tag = _SERVER_TAG + version
    try:
        if (not _valid_id(doc["id"]) or doc["url"] != f"{_API}/{doc['id']}"
                or doc["html_url"] != f"{_WEB}/tag/{tag}" or type(doc["assets"]) is not list):
            raise PatchError(_SERVER_INVALID)
        names, ids = set(), set()
        setup = None
        for item in doc["assets"]:
            name, number = item["name"], item["id"]
            if (type(name) is not str or not name or name.casefold() in names
                    or not _valid_id(number) or number in ids):
                raise PatchError(_SERVER_INVALID)
            names.add(name.casefold())
            ids.add(number)
            if name == f"BL2-Mod-Server-{version}.exe":
                setup = _asset(item, version, Setup, prefix=_SERVER_TAG)
        if setup is None:
            raise PatchError(_SERVER_INVALID)
        return setup
    except (KeyError, TypeError, ValueError):
        raise PatchError(_SERVER_INVALID) from None


def latest_server(token=""):
    """Return the highest stable server Setup, independently of the desktop channel."""
    _server_repo(token)
    best = None
    seen = set()
    for page in range(1, _MAX_PAGES + 1):
        docs = _server_json(f"{_ENDPOINT}?per_page={_PAGE_SIZE}&page={page}", token)
        if type(docs) is not list or len(docs) > _PAGE_SIZE:
            raise PatchError(_SERVER_INVALID)
        for doc in docs:
            if type(doc) is not dict or type(doc.get("tag_name")) is not str:
                raise PatchError(_SERVER_INVALID)
            tag = doc["tag_name"]
            if (not tag.startswith(_SERVER_TAG) or not _VERSION.fullmatch(tag[len(_SERVER_TAG):])
                    or doc.get("draft") is True or doc.get("prerelease") is True):
                continue
            if doc.get("draft") is not False or doc.get("prerelease") is not False or tag in seen:
                raise PatchError(_SERVER_INVALID)
            seen.add(tag)
            version = tag[len(_SERVER_TAG):]
            if best is None or _number(version) > best[0]:
                best = _number(version), doc, version
        if len(docs) < _PAGE_SIZE:
            break
    else:
        # An incomplete scan cannot establish which stable release is newest.
        raise PatchError(_SERVER_INVALID)
    if best is None:
        raise PatchError(_SERVER_ABSENT)
    return _server_asset(best[1], best[2])


def download_server(asset, token=""):
    """Recheck repository identity and verify bytes before handing them to the monitor."""
    if type(asset) is not Setup:
        raise PatchError(_SERVER_INVALID)
    _validate(asset)
    _server_repo(token)
    data = _server_api(f"{_ENDPOINT}/assets/{asset.asset_id}", asset.size, token, binary=True)
    if len(data) != asset.size or sha256(data).hexdigest() != asset.digest:
        raise PatchError(_CORRUPT)
    return data
