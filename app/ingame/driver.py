"""Native BL2 event transport. Optional game provider for synchronous engine calls."""
import ctypes as ct
from hashlib import sha256
from threading import get_ident

from .events import Phase
from .objects import GameObjects


HASHES = {
    "x64": "740b19e83508d1a729a3ce3d3cf865ccb57c9b14423a505f0ea9a5ed789eac70",
    "x86": "0aad44e73b362af389886aaa14ac909179ac35a7a3ae9fdfee88b2b6ef8f8f9c",
}
_PHASE = {Phase.PRE: 0, Phase.POST: 1, Phase.POST_UNCONDITIONAL: 2}
_BY_PHASE = {i: phase for phase, i in _PHASE.items()}
_COMMAND = 3
_SLOTS = 96
_WORDS = 2+3*_SLOTS
_U = ct.c_uint32
_P = ct.POINTER(_U)
_INVALID = "Collegamento nativo non verificato."
_VERSION = "0.3.0"


def _library(folder):
    arch = {4:"x86", 8:"x64"}[ct.sizeof(ct.c_void_p)]
    path = folder / arch / "bl2_driver.dll"
    if (not path.is_absolute() or path.resolve(strict=True) != path
            or path.stat().st_size > 65536 or sha256(path.read_bytes()).hexdigest() != HASHES[arch]):
        raise ValueError(_INVALID)
    # The DLL is freestanding. No process access, callbacks to Python or blocking
    # calls in these functions. Keep the GIL for short, synchronous operations.
    lib = ct.PyDLL(str(path), winmode=0x800)
    for name, args in (("driver_abi", ()), ("driver_words", ()),
                       ("open", (_P,_U)), ("close", (_P,_U)),
                       ("listen", (_P,_U,_U,_U)), ("forget", (_P,_U,_U)),
                       ("routes", (_P,_U,_U,_U,_P,_U)),
                       ("host_changes", (_P,_P,_U))):
        fn = getattr(lib, "bl2_"+name)
        fn.argtypes, fn.restype = args, ct.c_int32
    if lib.bl2_driver_abi() != 1 or lib.bl2_driver_words() != _WORDS:
        raise ValueError(_INVALID)
    return lib


class Driver:
    """Session-scoped native subscriptions, dispatch and anonymous host changes."""
    def __init__(self, folder, *, provider=None, offline=False):
        if provider is not None and offline:
            raise ValueError(_INVALID)
        self._owner = get_ident()
        self._lib = _library(folder)
        self._state = (_U*_WORDS)()
        self._topics = {}
        self._keys = {}
        self._sources = {}
        self._pending = set()
        self._callbacks = {}
        self._offline = offline
        self._provider = provider
        self.closed = False
        if provider is not None:
            if not isinstance(provider.objects, GameObjects):
                raise ValueError(_INVALID)
            self.objects, self.log = provider.objects, provider.log
        if self._lib.bl2_open(self._state, _WORDS) != 0:
            raise RuntimeError(_INVALID)

    @property
    def count(self):
        return len(self._keys)

    def _require(self):
        if self.closed or get_ident() != self._owner:
            raise RuntimeError("Sessione nativa non disponibile.")

    def _add(self, name, phase, ident, handler):
        self._require()
        key = name, phase, ident
        if (not callable(handler) or not isinstance(name, str) or not name
                or not isinstance(ident, str) or not ident or key in self._keys):
            return False
        if self._provider is None and not self._offline and (name, phase) != ("host.roster", 1):
            # Finding a method in a snapshot never grants a live subscription.
            return False
        topic = self._topics.setdefault(name, len(self._topics)+1)
        ticket = self._lib.bl2_listen(self._state, _WORDS, topic, phase)
        if ticket < 0:
            raise RuntimeError("Limite di eventi nativi raggiunto.")
        if not ticket:
            return False
        self._keys[key] = ticket
        self._callbacks[ticket] = handler
        return True

    def _remove(self, key):
        self._require()
        ticket = self._keys.pop(key, None)
        if ticket is None:
            return
        self._callbacks.pop(ticket)
        if self._lib.bl2_forget(self._state, _WORDS, ticket) != 1:
            raise RuntimeError(_INVALID)

    def _dispatch(self, name, phase, args):
        if self.closed or get_ident() != self._owner:
            return
        topic = self._topics.get(name)
        if topic is None:
            return
        tickets = (_U*_SLOTS)()
        n = self._lib.bl2_routes(self._state, _WORDS, topic, phase, tickets, _SLOTS)
        if not 0 <= n <= _SLOTS:
            raise RuntimeError(_INVALID)
        # Keep a separate ticket buffer for nested game calls. A handler may
        # also remove itself or shut down the session during dispatch.
        for i in range(n):
            fn = self._callbacks.get(tickets[i])
            if fn is not None:
                value = fn(*args)
                if value is not None:
                    return value

    def _source(self, name, phase, ident, handler):
        """One game subscription per name and phase, with fanout in our DLL."""
        if (name,phase) in self._pending:
            return False
        first = not any(k[:2] == (name, phase) for k in self._keys)
        if not self._add(name, phase, ident, handler):
            return False
        if self._provider is None or not first:
            return True
        key = name, phase
        generation = self._keys[name, phase, ident]
        self._pending.add(key)
        self._sources[key] = (ident, generation)
        accepted = False

        def receive(*args):
            if accepted and self._sources.get(key) == (ident, generation):
                return self._dispatch(name, phase, args)

        try:
            if phase == _COMMAND:
                accepted = bool(self._provider.claim(name, receive))
            else:
                accepted = bool(self._provider.watch(name, _BY_PHASE[phase], ident, receive))
            return accepted
        finally:
            self._pending.discard(key)
            if not accepted:
                self._sources.pop(key, None)
                self._remove((name,phase,ident))

    def _detach(self, name, phase, ident):
        if (name, phase) in self._pending:
            raise RuntimeError("Registrazione nativa in corso.")
        self._remove((name, phase, ident))
        key = name, phase
        if key not in self._sources or any(k[:2] == key for k in self._keys):
            return
        original, _ = self._sources.pop(key)
        if phase == _COMMAND:
            self._provider.release(name)
        else:
            self._provider.forget(name, _BY_PHASE[phase], original)

    def watch(self, name, phase, ident, handler):
        return self._source(name, _PHASE[phase], ident, handler)

    def forget(self, name, phase, ident):
        self._detach(name, _PHASE[phase], ident)

    def claim(self, name, handler):
        return self._source(name, _COMMAND, name, handler)

    def release(self, name):
        self._detach(name, _COMMAND, name)

    def emit(self, name, phase, obj, args):
        self._require()
        if self._provider is not None:
            raise RuntimeError("Simulazione disabilitata in gioco.")
        return self._dispatch(name, _PHASE[phase], (obj,args))

    def invoke(self, name, line, length):
        self._require()
        if not self._offline:
            raise RuntimeError("Simulazione disabilitata in gioco.")
        return self._dispatch(name, _COMMAND, (line,length))

    def changes(self, previous, current):
        self._require()
        def buffer(values):
            if (type(values) is not tuple or len(values) != 16
                    or any(type(v) is not int or not 0 <= v <= 0xffffffff for v in values)):
                raise ValueError("Osservazione non valida.")
            return (_U*16)(*values)

        old = None if previous is None else buffer(previous)
        changes = self._lib.bl2_host_changes(old, buffer(current), 16)
        if changes < 0:
            raise ValueError("Osservazione non valida.")
        return changes

    def close(self):
        if self.closed:
            return
        self._require()
        if self._keys:
            raise RuntimeError("Registrazioni native ancora attive.")
        self.closed = True
        self._topics.clear()
        if self._lib.bl2_close(self._state, _WORDS) != 0:
            raise RuntimeError(_INVALID)


def hybrid(provider, appdata):
    """Use the installed, pinned driver only on the PC that owns the server."""
    folder = appdata / "Programs" / "BL2 Mod" / "Indipendente" / _VERSION / "native"
    if not appdata.is_absolute() or not folder.exists():
        return provider
    try:
        driver = Driver(folder, provider=provider)
    except (OSError, ValueError, RuntimeError, AttributeError):
        provider.log.warning("BL2 Mod | Driver nativo non verificato. Uso il collegamento precedente.")
        return provider
    provider.log.info("BL2 Mod | Driver nativo 1 attivo | sorgente eventi BL2 e oggetti tramite UnrealSDK")
    return driver
