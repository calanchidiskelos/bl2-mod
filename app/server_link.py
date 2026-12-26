"""Per-user rendezvous between the portable monitor and its single BL2 process."""
import ctypes
import json
import os
from pathlib import Path
import re
from threading import RLock
from time import monotonic

import save_backup


_INVALID = "Dati del monitor non validi. Verifica la cartella Server."
_RECORD = "bl2-host-1"


def _event(token, create=False):
    """Only the live monitor owns the manual-reset event. No process access in BL2."""
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    name = "Local\\BL2ModServer-" + token
    if create:
        k.CreateEventW.restype = ctypes.c_void_p
        ctypes.set_last_error(0)
        handle = k.CreateEventW(None, True, True, name)
        if not handle:
            raise OSError("Impossibile creare la sessione del monitor.")
        if ctypes.get_last_error() == 183:
            k.CloseHandle(ctypes.c_void_p(handle))
            raise ValueError("Identificativo di sessione già in uso.")
        return ctypes.c_void_p(handle)
    k.OpenEventW.restype = ctypes.c_void_p
    handle = k.OpenEventW(0x100000, False, name)
    if not handle:
        return False
    try:
        return k.WaitForSingleObject(ctypes.c_void_p(handle), 0) == 0
    finally:
        k.CloseHandle(ctypes.c_void_p(handle))


def _close(handle):
    k = ctypes.WinDLL("kernel32")
    k.ResetEvent(handle)
    k.CloseHandle(handle)


def _root(create=False):
    base = save_backup._directory(Path(os.environ.get("LOCALAPPDATA", "")))
    for name in ("BL2 Mod", "Server"):
        base = base / name
        if create:
            base.mkdir(exist_ok=True)
        save_backup._directory(base)
    return base


def _get(folder, name):
    try:
        blob = save_backup._read(folder / name, 2048)[1]
    except FileNotFoundError:
        return {}
    try:
        record = json.loads(blob)
    except (ValueError, RecursionError):
        raise ValueError(_INVALID) from None
    if type(record) is not dict or record.get("format") != _RECORD:
        raise ValueError(_INVALID)
    return record


def _put(folder, name, **values):
    dest = folder / name
    _get(folder, name)  # Do not replace unrelated files, hard links or junctions.
    data = json.dumps(dict(format=_RECORD, **values), ensure_ascii=False).encode("utf-8")
    if len(data) > 2048:
        raise ValueError(_INVALID)
    temp = folder / (os.urandom(16).hex() + ".tmp")
    stream = temp.open("xb")
    try:
        with stream as f:
            f.write(data)
        os.replace(temp, dest)
    finally:
        temp.unlink(missing_ok=True)


def _hash(value):
    return type(value) is str and bool(re.fullmatch("[a-f0-9]{64}", value))


def _expected(folder):
    digest = _get(folder, "character.json").get("save", "")
    if digest != "" and not _hash(digest):
        raise ValueError(_INVALID)
    return digest


class Control:
    def __init__(self):
        self.lock = RLock()
        self.token = self.shown = ""
        self.folder = None
        self.metrics = None

    def start(self, pid):
        with self.lock:
            if self.token:
                raise ValueError("Monitor già avviato.")
            folder = _root(True)
            if type(pid) is not int or not 0 < pid < 2**32:
                raise ValueError("Processo BL2 non disponibile.")
            token = os.urandom(16).hex()
            self.handle = _event(token, True)
            try:
                _put(folder, "session.json", token=token, game=pid)
            except Exception:
                _close(self.handle)
                raise
            self.folder, self.token, self.shown = folder, token, ""
            self.started_at = monotonic()
            self.received = False

    def end(self):
        with self.lock:
            token, self.token, self.shown = self.token, "", ""
            if token:
                _close(self.handle)
            if token and _get(self.folder, "session.json").get("token") == token:
                _put(self.folder, "session.json", token="")

    def bound(self):
        with self.lock:
            try:
                return bool(_expected(_root()))
            except FileNotFoundError:
                return False

    def forget(self):
        with self.lock:
            if self.token:
                raise ValueError("Ferma il monitor prima di scollegare il personaggio.")
            if self.bound():
                _put(_root(), "character.json", save="")

    def _active(self):
        if not self.token or _get(self.folder, "session.json").get("token") != self.token:
            return {}
        info = _get(self.folder, "state.json")
        stamp = info.get("time")
        if (info.get("token") != self.token or type(stamp) not in (int, float)
                or not 0 <= monotonic() - stamp <= 7):
            return {}
        return info

    def status(self):
        with self.lock:
            self.shown = ""
            self.metrics = None
            info = self._active()
            msg = info.get("message", "")
            if type(msg) is str and msg and len(msg) <= 360 and msg.isprintable():
                self.received = True
                self.metrics = info.get("metrics")
                self.shown = info.get("candidate", "")
                return msg
            if self.token and not self.received and monotonic() - self.started_at < 30:
                return "BL2 in avvio. Attendo il collegamento al menu del gioco."
            return "BL2 non risponde al monitor. Verifica il gioco." if self.token else "Monitor fermo."

    def selection(self):
        with self.lock:
            return self.shown if _hash(self.shown) else ""

    def pair(self, expected_hash):
        with self.lock:
            info = self._active()
            if self.bound():
                raise ValueError("Personaggio già abbinato.")
            if not _hash(self.shown) or info.get("candidate") != self.shown or expected_hash != self.shown:
                raise ValueError("Seleziona il personaggio, imposta «Solo amici online» o «Pubblica online» e attendi la conferma del monitor.")
            _put(self.folder, "character.json", save=self.shown)
            self.shown = ""


class Client:
    """The game only accepts a character fingerprint. No command channel."""
    def __init__(self, folder):
        self.folder, self.token = folder, ""
        self.last = None
        self.written = 0.
        self.metrics = None

    def connected(self):
        rec = _get(self.folder, "session.json")
        token, pid = rec.get("token"), os.getpid()
        if (type(token) is not str or not re.fullmatch("[0-9a-f]{32}", token)
                or (self.token and self.token != token) or type(rec.get("game")) is not int
                or rec["game"] != pid or not _event(token)):
            return False
        self.token = token
        return True

    def expected(self):
        return _expected(self.folder)

    def publish(self, message, candidate=""):
        now = monotonic()
        text = " ".join(message.split())[:360]
        if (text, candidate) == self.last and now - self.written < 3:
            return
        extra = {}
        if type(self.metrics) is dict:
            try:
                if len(json.dumps(self.metrics,allow_nan=False))<=640:
                    extra["metrics"] = self.metrics
            except (TypeError,ValueError):
                pass
        _put(self.folder, "state.json", token=self.token, time=now,
             message=text, candidate=candidate, **extra)
        self.written, self.last = now, (text, candidate)
