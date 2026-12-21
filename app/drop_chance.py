"""Reversible changes to the local host's standard GunsAndGear draw."""
from dataclasses import dataclass
from struct import pack, unpack
from threading import RLock

from auto_collect import _process
import bl2_objects as objects
from deathtrap import PatchError
import solo_bl2 as live
import steam_bl2


_PATH = "GD_Itempools.DropWeights.DropODDS_GunsAndGear"
_EXPECTED = unpack("<4f", pack("<4f", .085, .07, .06, .05))
_STRIDE = 28
# A successful equipment draw already rolls 3 to 6 items. The largest
# standard group thus averages 0.9 equipment rolls per eligible trigger.
_GEAR_CHANCE = unpack("<f",pack("<f",.15))[0]
_ON = "Equipaggiamento standard al 15%"
_OFF = "Rilascio standard disattivato."
_LAYOUT = "Probabilità di rilascio non riconosciute."
_SESSION = "Carica una partita Steam in singolo o come host."
_RESTART = "Ripristino del rilascio incompleto. Riavvia BL2 prima di continuare."
_ERRORS = live._ERRORS + (LookupError, TypeError, RuntimeError)


def _check(ok, message=_LAYOUT):
    if not ok:
        raise PatchError(message)


def _array(s, field, count):
    ptr, length, capacity = s._unpack("III", field)
    _check(0x10000 <= ptr < 2**32 - count*_STRIDE and ptr % 4 == 0
           and length == count and count <= capacity <= 128)
    return ptr


def _member(s, obj, name, kind, offset):
    matches = [p for key, p in objects.properties(s, obj)
               if (not name or key == name) and s._class(p) == kind and s._uint(p+0x60) == offset]
    _check(len(matches) == 1)
    return matches[0]


def _structure(s, prop, name, size):
    _check(s._class(prop) == "StructProperty" and s._uint(prop+0x44) == size)
    struct = s._uint(prop+0x80)
    _check(s._class(struct) == "ScriptStruct" and s._name(struct) == name)
    return struct


def _layout(s, resolver_class):
    _check(s._class(resolver_class) == "Class"
           and objects.path(s, resolver_class) == "GearboxFramework.ConditionalAttributeValueResolver")
    values = _member(s, resolver_class, "ValueExpressions", "StructProperty", 0x3C)
    group = _structure(s, values, "ConditionalInitializationExpressions", 32)
    rows = _member(s, group, None, "ArrayProperty", 4)
    row = _structure(s, s._uint(rows+0x80), "ConditionalValueExpression", _STRIDE)
    value = _member(s, row, None, "StructProperty", 0)
    init = _structure(s, value, "AttributeInitializationData", 16)
    _member(s, init, "BaseValueConstant", "FloatProperty", 0)
    _member(s, row, "Expressions", "ArrayProperty", 16)


def _identity(s, obj, kind):
    index = s._uint(obj+0x20)
    _check(s._object(index) == obj and s._class(obj) == kind)
    return index, s._uint(obj+0x34)


@dataclass(frozen=True)
class _Table:
    attribute: int
    attribute_id: tuple
    chain: int
    resolver: int
    resolver_id: tuple
    rows: int

    @classmethod
    def read(cls, s, attribute):
        aid = _identity(s, attribute, "AttributeDefinition")
        _check(objects.path(s, attribute) == _PATH and s._uint(attribute+0x3C) & 1)
        chain = _array(s, attribute+0x50, 1)
        resolver = s._uint(chain)
        rid = _identity(s, resolver, "ConditionalAttributeValueResolver")
        _check(s._uint(resolver+0x28) == attribute and s._uint(resolver+0x3C) & 1)
        rows = _array(s, resolver+0x40, 4)
        # The default branch remains untouched, even during rollback.
        _check(s._unpack("f", resolver+0x4C)[0] == 0.)
        return cls(attribute, aid, chain, resolver, rid, rows)

    def validate(self, s):
        _check(_Table.read(s, self.attribute) == self)
        _layout(s, self.resolver_id[1])


@dataclass(frozen=True)
class _Change:
    table: _Table
    index: int
    condition: int

    @property
    def original(self):
        return _EXPECTED[self.index]

    @property
    def wanted(self):
        return _GEAR_CHANCE

    @property
    def address(self):
        return self.table.rows + self.index*_STRIDE

    def current(self, s):
        _check(_array(s, self.address+16, 1) == self.condition)
        base, att, init, scale = s._unpack("fIIf", self.address)
        _check(not att and not init and scale == 1.)
        return base


def plan(s):
    """Read only. Require exactly one native attribute and four original rows."""
    matches = [obj for obj in objects.instances(s, "AttributeDefinition") if objects.path(s, obj) == _PATH]
    _check(len(matches) == 1)
    table = _Table.read(s, matches[0])
    table.validate(s)
    changes = tuple(_Change(table, i, _array(s, table.rows+i*_STRIDE+16, 1)) for i in range(4))
    _check(all(c.current(s) == c.original for c in changes))
    return changes


def _running(steam):
    return (steam.get("pid") and steam.get("folder") and steam.get("status") == "running"
            and steam.get("build") == "9218157")


class DropChance:
    def __init__(self):
        self._lock = RLock()
        self._reset()

    def _reset(self):
        self._owner = self._folder = self._player = None
        self._owned = []

    @property
    def active(self):
        return self._owner is not None

    def start(self, steam):
        with self._lock:
            if self.active:
                return self.tick(steam)
            if not _running(steam):
                return _SESSION
            try:
                with live._session(steam["folder"]) as s:
                    _check(s.pid == steam["pid"], _SESSION)
                    owner, player = _process(s), live.authority(s)
                    changes = plan(s)
                    _check(live.authority(s) == player, _SESSION)
                with live._session(steam["folder"], change=True) as s:
                    _check(_process(s) == owner and live.authority(s) == player, _SESSION)
                    self._owner, self._folder, self._player = owner, steam["folder"], player
                    for change in changes:
                        change.table.validate(s)
                        _check(all(c.current(s) == (c.wanted if c.index < change.index else c.original)
                                   for c in changes))
                        _check(live.authority(s) == player, _SESSION)
                        try:
                            s._float_change(change.address, change.original, change.wanted)
                        except live._FloatUnconfirmed:
                            self._owned.append(change)
                            raise
                        self._owned.append(change)
                    changes[0].table.validate(s)
                    _check(all(c.current(s) == c.wanted for c in changes) and live.authority(s) == player)
                return _ON
            except _ERRORS as exc:
                if self.active and self.stop() == _RESTART:
                    return _RESTART
                return str(exc) if isinstance(exc, PatchError) else _LAYOUT

    def tick(self, steam):
        with self._lock:
            if not self.active:
                return _OFF
            try:
                _check(_running(steam) and steam["pid"] == self._owner[0] and steam["folder"] == self._folder)
                with live._session(self._folder) as s:
                    _check(_process(s) == self._owner and self._player == live.authority(s))
                    self._owned[0].table.validate(s)
                    _check(all(c.current(s) == c.wanted for c in self._owned))
                return _ON
            except _ERRORS:
                return self.stop()

    def stop(self):
        with self._lock:
            try:
                if not self._owned or steam_bl2._process_id(strict=True) != self._owner[0]:
                    return _OFF
                with live._session(self._folder, change=True) as s:
                    if _process(s) != self._owner:
                        return _OFF
                    status = _OFF
                    for change in reversed(self._owned):
                        try:
                            change.table.validate(s)
                            current = change.current(s)
                            if current == change.original:
                                continue
                            _check(current == change.wanted)
                            s._float_change(change.address, change.wanted, change.original)
                        except _ERRORS:
                            status = _RESTART
                    return status
            except _ERRORS:
                return _RESTART
            finally:
                self._reset()
