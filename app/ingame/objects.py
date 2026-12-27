"""Small, thread-bound object API shared by built-in mods and game drivers."""
from threading import get_ident


class GameObjects:
    __slots__ = ("_thread", "_ops")

    def __init__(self, *, find_object, find_class, find_enum, construct_object, make_struct, weak):
        self._thread = get_ident()
        self._ops = (find_object, find_class, find_enum, construct_object, make_struct, weak)
        if not all(map(callable, self._ops)):
            raise TypeError("Servizi di gioco incompleti.")

    def _call(self, index, *args):
        if get_ident() != self._thread or not self._ops:
            raise RuntimeError("Oggetti di gioco non disponibili in questo contesto.")
        return self._ops[index](*args)

    def find_object(self, kind, path):
        return self._call(0, kind, path)

    def find_class(self, name):
        return self._call(1, name)

    def find_enum(self, name):
        return self._call(2, name)

    def construct_object(self, kind, owner):
        return self._call(3, kind, owner)

    def make_struct(self, kind):
        return self._call(4, kind)

    def weak(self, obj):
        return self._call(5, obj)

    def close(self):
        if get_ident() != self._thread:
            raise RuntimeError("Chiusura richiesta da un thread diverso.")
        self._ops = ()
