"""Reversible F6 and autocomplete entries in the player's WillowInput.ini.

status() only reads. install() and restore() require a closed game. Restore
edits only our recognized lines in the current file, never an old INI image.
"""
import codecs
from hashlib import sha256
import os
from pathlib import Path
import re
import tempfile
from threading import RLock

from console_hints import NATIVE, PREVIOUS_NATIVE, RENAMED, SUGGESTIONS
from deathtrap import PatchError
import map_bl2
import save_backup
import steam_bl2


_LIMIT = 2 * 1024 * 1024
_LOCK = RLock()
_ERROR = "WillowInput.ini non disponibile. Avvia BL2 almeno una volta e controlla i permessi."
_CONFLICT = "Tasto o suggerimenti personalizzati in WillowInput.ini. Nessuna modifica."
_CHANGED = "WillowInput.ini è cambiato. Aggiorna il gestore e riprova."
_HEADER = re.compile(r'\s*\[([^\]]+)\]\s*(?:[;#].*)?')
_KEY = re.compile(r'\s*ConsoleKey\s*=\s*(\w+)\s*(?:[;#].*)?',re.I)
_BOUND = re.compile(r'\s*[+.]?(?:(?:Bindings\s*=\s*\(.*?\bName|TypeKey|ConsoleKey)'
                    r'\s*=\s*"?F6"?\s*(?:[,);#]|$)|F6\s*=)',re.I)
_ENTRY = re.compile(r'\s*ManualAutoCompleteList\s*=\s*\(\s*Command\s*=\s*"([^"]+)"'
                    r'\s*,\s*Desc\s*=\s*"([^"]*)"\s*\)\s*',re.I)
_CUSTOM = re.compile(r'\s*[+.!-]?ManualAutoCompleteList\s*=.*\bCommand\s*=\s*"?bl2\b',re.I)


def _decode(data):
    # All edits use ASCII. A one-byte mapping preserves both ANSI and UTF-8
    # without guessing the Windows locale or normalizing the player's text.
    for bom,codec in ((codecs.BOM_UTF16_LE,"utf-16-le"), (codecs.BOM_UTF16_BE,"utf-16-be"),
                      (codecs.BOM_UTF8,"utf-8")):
        if data.startswith(bom):
            return bom,codec,data[len(bom):].decode(codec)
    if data[1:128:2].count(0)>20:
        return b"","utf-16-le",data.decode("utf-16-le")
    if data[:128:2].count(0)>20:
        return b"","utf-16-be",data.decode("utf-16-be")
    return b"","latin-1",data.decode("latin-1")


def _plan(data, hints=SUGGESTIONS, *, migrate=False):
    """Return state and its inverse image, or migrate one complete recognized set."""
    bom,codec,text = _decode(data)
    if "\0" in text:
        raise ValueError
    # Do not use ConfigParser. UE3 repeats the same key for each list item.
    lines = re.findall(r'[^\r\n]*(?:\r\n?|\n|\Z)',text)[:-1]
    expected = dict(hints)
    if not expected or len(expected)!=len(hints):
        raise ValueError
    changes = dict(NATIVE) if migrate else {}
    inside = found = False
    section = ""
    key = None
    entries = {}
    for i,raw in enumerate(lines):
        line = raw.rstrip("\r\n")
        header = _HEADER.fullmatch(line)
        if header:
            section = header[1].strip().casefold()
            inside = section=="engine.console"
            if inside and found:
                return "conflict",None
            found = found or inside
            continue
        if inside and re.match(r'\s*[+.!-]?ConsoleKey\b',line,re.I):
            match = _KEY.fullmatch(line)
            if key is not None or not match:
                return "conflict",None
            key = i,match
        # Stock UnrealEd has two F6 bindings for its editor viewport.
        # They are not player controls and stay untouched.
        elif section!="unrealed.editorviewportinput" and _BOUND.match(line):
            return "conflict",None
        elif inside and _CUSTOM.match(line):
            entry = _ENTRY.fullmatch(line)
            if (not entry or entry[1] in entries
                    or expected.get(entry[1])!=entry[2].rstrip(" ")):
                return "conflict",None
            entries[entry[1]] = i
            if migrate:
                # Edit only the two quoted values. Preserve padding in Desc,
                # spacing outside the quotes, row order and line endings.
                cmd = RENAMED.get(entry[1],entry[1])
                pos = entry.start(2)
                lines[i] = (raw[:entry.start(1)]+cmd+raw[entry.end(1):pos]
                            +changes[cmd]+raw[pos+len(expected[entry[1]]):])
    if not key:
        return "unavailable",None
    i,match = key
    a,b = match.span(1)
    if match[1]=="Undefine" and not entries:
        state = "missing"
        lines[i] = lines[i][:a]+"F6"+lines[i][b:]
        newline = re.search(r'\r\n?|\n',lines[i]) or re.search(r'\r\n?|\n',text)
        # Insert before the key so even a file with no final newline round-trips.
        lines[i:i] = [f'ManualAutoCompleteList=(Command="{cmd}",Desc="{hint}")'+newline[0]
                      for cmd,hint in hints]
    elif match[1]=="F6" and entries.keys()==expected.keys():
        state = "ready"
        if not migrate:
            lines[i] = lines[i][:a]+"Undefine"+lines[i][b:]
            removed = set(entries.values())
            lines = [line for j,line in enumerate(lines) if j not in removed]
    else:
        return "conflict",None
    return state,bom+"".join(lines).encode(codec)


def _path():
    return map_bl2._directory().parent/"Config"/"WillowInput.ini"


def status():
    with _LOCK:
        try:
            return _plan(save_backup._read(_path(),_LIMIT)[1])[0]
        except (OSError,ValueError):
            return "unavailable"


def _backup(data):
    folder = save_backup._directory(Path(os.environ.get("LOCALAPPDATA","")))
    for name in ("BL2 Mod","Backup","Console"):
        folder = folder/name
        try:
            save_backup._safe(folder.lstat(),True)
        except FileNotFoundError:
            folder.mkdir()
        save_backup._directory(folder)
    target = folder/f"WillowInput-{sha256(data).hexdigest()}.ini"
    try:
        stream = target.open("xb")
    except FileExistsError:
        pass
    else:
        with stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
    if save_backup._read(target,_LIMIT)[1]!=data:
        raise PatchError("Copia di WillowInput.ini non verificata. Nessuna modifica.")


def _closed():
    try:
        pid = steam_bl2._process_id(strict=True)
    except OSError:
        raise PatchError("Impossibile verificare se Borderlands 2 è chiuso.") from None
    if pid is not None:
        raise PatchError("Chiudi Borderlands 2 prima di modificare la console.")


def _replace(path,stamp,before,after):
    save_backup._directory(path.parent)
    stream = tempfile.NamedTemporaryFile(dir=path.parent,prefix=".bl2-console-",delete=False)
    temp = Path(stream.name)
    try:
        with stream:
            stream.write(after)
            stream.flush()
            os.fsync(stream.fileno())
        if save_backup._read(temp,_LIMIT)[1]!=after:
            raise PatchError(_CHANGED)
        _closed()
        if path!=_path() or save_backup._read(path,_LIMIT,stamp)[1]!=before:
            raise PatchError(_CHANGED)
        os.replace(temp,path)
    except BaseException:
        temp.unlink(missing_ok=True)
        raise
    if save_backup._read(path,_LIMIT)[1]!=after:
        raise PatchError("Verifica la console nel gestore. File modificato dopo la scrittura.")


def _change(enable):
    with _LOCK:
        try:
            _closed()
            path = _path()
            stamp,before = save_backup._read(path,_LIMIT)
            state,after = _plan(before)
            if state=="conflict":
                raise PatchError(_CONFLICT)
            if state=="unavailable":
                raise PatchError(_ERROR)
            if enable==(state=="ready"):
                return "Console F6 già configurata." if enable else "Console F6 già disattivata."
            if _plan(after)[0]!=("ready" if enable else "missing"):
                raise PatchError(_CONFLICT)
            if enable:
                _backup(before)
            _replace(path,stamp,before,after)
            return ("Console F6 configurata. Backup di WillowInput.ini verificato." if enable else
                    "Tasto della console ripristinato. Suggerimenti BL2 Mod rimossi.")
        except PatchError:
            raise
        except (OSError,ValueError):
            raise PatchError(_ERROR) from None


def install():
    return _change(True)


def restore():
    return _change(False)


def migrate_native(remove=False):
    """Best effort. Never enable an unconfigured console or alter custom bindings."""
    with _LOCK:
        try:
            _closed()
            path = _path()
            stamp,before = save_backup._read(path,_LIMIT)
            state,after = _plan(before,NATIVE)
            if remove:
                if state!="ready":
                    state,after = _plan(before,PREVIOUS_NATIVE)
                if state!="ready" or _plan(after,NATIVE)[0]!="missing":
                    return False
            elif state=="ready":
                return True
            else:
                # Match a whole version at a time. Never combine partial
                # matches from different releases or edit a user's aliases.
                legacy,after = _plan(before,PREVIOUS_NATIVE,migrate=True)
                if legacy!="ready":
                    legacy,after = _plan(before,SUGGESTIONS,migrate=True)
                if legacy!="ready" or _plan(after,NATIVE)[0]!="ready":
                    return False
            _backup(before)
            _replace(path,stamp,before,after)
            return True
        except (OSError,ValueError,RuntimeError):
            return False
