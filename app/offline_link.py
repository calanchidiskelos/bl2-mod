"""One local, short-lived request to ask the BL2 mod to go offline.

The Windows session-local mapping has no file backing or network transport.
It contains only a protocol identifier, numeric tokens, monotonic timestamps
and a fixed result code. The callable is supplied by the game mod, never IPC.
"""
import mmap
import os
import struct
import threading
import time


_NAME = "Local\\BL2ModOffline.v1."
_MAGIC = b"BL2O"
_HEADER = struct.Struct("<4sIQ")   # signature, listener generation, heartbeat
_REQUEST = struct.Struct("<IIQ")  # publication token, generation, timestamp
_ANSWER = struct.Struct("<II")    # publication token, result
_SIZE = _HEADER.size + _REQUEST.size + _ANSWER.size
_PULSE_NS = 1_500_000_000
_LIFETIME_NS = 2_000_000_000
_RESULTS = ("error", "sent", "alone_required", "unavailable", "already", "busy")
_asking = threading.Lock()


def _open(pid):
    if os.name != "nt" or type(pid) is not int or not 0 < pid <= 0xFFFFFFFF:
        raise ValueError("Invalid local game session")
    return mmap.mmap(-1, _SIZE, tagname=_NAME + str(pid))


def _token():
    return int.from_bytes(os.urandom(4), "little") or 1


def _live_generation(page):
    magic, generation, heartbeat = _HEADER.unpack_from(page)
    if magic == _MAGIC and heartbeat and 0 <= time.monotonic_ns() - heartbeat < _PULSE_NS:
        return generation
    return 0


def is_ready(pid: int) -> bool:
    """Require evidence of a recent game tick, not just an installed archive."""
    try:
        with _open(pid) as page:
            return bool(_live_generation(page))
    except (OSError, ValueError, OverflowError):
        return False


def _exchange(page, stop):
    generation = _live_generation(page)
    if not generation:
        return "unavailable"
    started = time.monotonic_ns()
    old, owner, when = _REQUEST.unpack_from(page, 16)
    if old and owner == generation and 0 <= started - when < _LIFETIME_NS:
        return "busy"
    if stop.is_set():
        return "cancelled"
    token = _token()
    if token == _ANSWER.unpack_from(page, 32)[0]:
        token = token % 0xFFFFFFFF + 1
    # Publish the aligned 32-bit token last, after all dependent fields.
    _REQUEST.pack_into(page, 16, 0, generation, started)
    struct.pack_into("<I", page, 16, token)
    try:
        while True:
            if _HEADER.unpack_from(page)[:2] != (_MAGIC, generation):
                return "unavailable"
            if _REQUEST.unpack_from(page, 16)[0] != token:
                return "busy"
            answer, result = _ANSWER.unpack_from(page, 32)
            if answer == token:
                return _RESULTS[result] if result < len(_RESULTS) else "error"
            if time.monotonic_ns() - started >= _LIFETIME_NS:
                return "timeout"
            if stop.wait(.025):
                return "cancelled"
    finally:
        # A caller that times out or cancels must leave no queued action.
        if _REQUEST.unpack_from(page, 16) == (token, generation, started):
            struct.pack_into("<I", page, 16, 0)


def ask(pid: int, stop: threading.Event) -> str:
    """Wait in the panel's worker thread. 'sent' is not proof of offline mode."""
    if stop.is_set():
        return "cancelled"
    if not _asking.acquire(blocking=False):
        return "busy"
    try:
        with _open(pid) as page:
            return _exchange(page, stop)
    except (OSError, ValueError, OverflowError):
        return "unavailable"
    finally:
        _asking.release()


class Listener:
    """Game side. Call tick on the game thread and close on mod disable."""

    def __init__(self):
        self._page = _open(os.getpid())
        self._generation = _token()
        self._last = 0
        self._page[:] = bytes(_SIZE)
        _HEADER.pack_into(self._page, 0, _MAGIC, self._generation, 0)

    def tick(self, action):
        page = self._page
        if page is None or _HEADER.unpack_from(page)[:2] != (_MAGIC, self._generation):
            return
        now = time.monotonic_ns()
        struct.pack_into("<Q", page, 8, now)
        request = _REQUEST.unpack_from(page, 16)
        token, generation, started = request
        if not token or token == self._last or generation != self._generation:
            return
        if not 0 <= now - started < _LIFETIME_NS or _REQUEST.unpack_from(page, 16) != request:
            return
        self._last = token  # prevent duplicate or re-entrant game ticks
        try:
            code = _RESULTS.index(action())
        except Exception:
            code = 0
        if (self._page is page and _HEADER.unpack_from(page)[:2] == (_MAGIC, generation)
                and _REQUEST.unpack_from(page, 16) == request):
            _ANSWER.pack_into(page, 32, 0, code)
            struct.pack_into("<I", page, 32, token)

    def close(self):
        page, self._page = self._page, None
        if page is not None:
            if _HEADER.unpack_from(page)[:2] == (_MAGIC, self._generation):
                page[:] = bytes(_SIZE)
            page.close()
