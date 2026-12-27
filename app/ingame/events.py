"""Synchronous event routing. The backend never owns gameplay state."""
from enum import Enum
from threading import get_ident


class Phase(Enum):
    PRE = "before"
    POST = "after"
    POST_UNCONDITIONAL = "finally"


BLOCK = object()


class Events:
    """One session, one thread. A missing backend is for offline replay only."""

    def __init__(self, driver=None):
        self.driver = driver
        self._thread = get_ident()
        self._routes = {}
        self._commands = {}
        self._pending = set()
        self.closed = False

    @property
    def handlers(self):
        return tuple(self._routes)

    def _add(self, routes, key, handler, subscribe, undo):
        if self.closed or get_ident() != self._thread:
            raise RuntimeError("Sessione eventi non disponibile.")
        if key in routes or key in self._pending or not callable(handler):
            raise ValueError("Registrazione di evento non valida.")

        # A retained callback becomes inert even if detaching the driver fails.
        # Do not capture the handler or any game object in that callback.
        armed = False
        def deliver(*args):
            if armed and not self.closed and get_ident() == self._thread:
                target = routes.get(key)
                if target is not None:
                    return target(*args)

        if self.driver is not None:
            self._pending.add(key)
            try:
                if not subscribe(deliver):
                    return False
                if self.closed:
                    undo()
                    return False
            finally:
                self._pending.remove(key)
        routes[key] = handler
        armed = True
        return True

    def listen(self, name, phase, ident, handler):
        if not all(isinstance(s,str) and s for s in (name, ident)):
            raise ValueError("Nome o identificativo di evento non valido.")
        if not isinstance(phase, Phase):
            raise ValueError("Fase non valida.")
        key = name, phase, ident
        return self._add(self._routes, key, handler,
                         lambda cb: self.driver.watch(*key, cb),
                         lambda: self.driver.forget(*key))

    def command(self, name, handler):
        if not isinstance(name,str) or not name:
            raise ValueError("Nome di comando non valido.")
        return self._add(self._commands, name, handler,
                         lambda cb: self.driver.claim(name, cb),
                         lambda: self.driver.release(name))

    def replay(self, name, phase, obj, args):
        """Deliver one recorded event without connecting to a running game."""
        if self.driver is not None or self.closed or get_ident() != self._thread:
            raise RuntimeError("Simulazione non disponibile.")
        matches = [fn for (event, when, _), fn in self._routes.items()
                   if event == name and when is phase]
        if not matches:
            raise KeyError(name)
        for handler in matches:
            result = handler(obj, args)
            if result is not None or self.closed:
                return result

    def is_owner(self):
        return get_ident() == self._thread

    def require_owner(self):
        if not self.is_owner():
            raise RuntimeError("Operazione richiesta da un thread diverso.")

    def close(self):
        if self.closed:
            return
        self.require_owner()
        self.closed = True
        keys, commands = tuple(self._routes), tuple(self._commands)
        self._routes.clear()
        self._commands.clear()
        if self.driver is None:
            return
        for detach, owned in ((self.driver.release, [(n,) for n in commands]),
                              (self.driver.forget, keys)):
            for key in reversed(owned):
                try:
                    detach(*key)
                except Exception as exc:
                    log = getattr(self.driver,"log",None)
                    if log is not None:
                        log.warning("BL2 Mod | Rimozione evento | " + type(exc).__name__)
