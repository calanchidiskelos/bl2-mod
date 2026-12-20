"""Manage existing BL2 equipment draws. No gear creation or save manipulation."""
from dataclasses import dataclass
import math
import re
import threading

from auto_collect import _process
import bl2_objects as objects
from deathtrap import PatchError
import solo_bl2 as live
import steam_bl2

# Only regular equipment selectors. A selector may feed multiple sources.
# Its children must be the game's tier-specific equipment pools, never another
# selector, a particular weapon balance, a story item, currency or ammunition.
_PARENT = re.compile(
    r"GD_Itempools\.(?:WeaponPools\.Pool_Weapons_(?:All|AssaultRifles|Launchers|Pistols|Shotguns|SMG|SniperRifles)"
    r"|GrenadeModPools\.Pool_GrenadeMods_All|ClassModPools\.Pool_ClassMod_All"
    r"|ArtifactPools\.Pool_Artifacts_All"
    r"|ShieldPools\.Pool_Shields_(?:All|Absorption|Booster|Chimera|Impact|Juggernaut|NovaShields_All|Roid|SpikeShields|Standard)"
    r"|Treasure_ChestPools\.Pool_(?:EpicChest|WeaponChest)_(?:Weapons_(?:LongGuns|Pistols|Launchers)"
    r"|Shields|GrenadeMods|ClassMods|Artifacts|Items))", re.I)
_CHILD = re.compile(
    r"GD_(?:Gladiolus_)?Itempools\.(?:WeaponPools\.Pool_Weapons_(?:All|AssaultRifles|Launchers|Pistols|Shotguns|SMG|SniperRifles)"
    r"|GrenadeModPools\.Pool_GrenadeMods|ClassModPools\.Pool_ClassMod|ArtifactPools\.Pool_Artifacts"
    r"|ShieldPools\.Pool_Shields_(?:All|Absorption|Booster|Chimera|Impact|Juggernaut|NovaShields_All|Roid|SpikeShields_All|Standard))_"
    r"(01_Common|02_Uncommon|03_Rare|04_Rare|04_VeryRare|05_VeryRare(?:_Alien)?|05_Legendary|06_Legendary|07_LegendaryPlusPearl)", re.I)
_LOW = {"01_common", "02_uncommon"}
_QUANTITY, _ROWS, _STRIDE, _SCALE = 0x5C, 0x50, 28, 20
_UNSAFE = "Tabella di equipaggiamento non riconosciuta."
_STOP = "Bottino disattivato."
_RESTART = "Ripristino del bottino incompleto. Riavvia BL2 prima della cooperativa."


def _check(ok):
    if not ok:
        raise PatchError(_UNSAFE)


def _layout(s):
    cls = objects.classes(s)["ItemPoolDefinition"]
    _check(s._path(cls) == "WillowGame.ItemPoolDefinition")
    props = dict(objects.properties(s, cls))
    rows, quantity = props["BalancedItems"], props["Quantity"]
    _check(s._class(rows) == "ArrayProperty" and s._uint(rows+0x60) == _ROWS
           and s._class(quantity) == "StructProperty" and s._uint(quantity+0x60) == _QUANTITY
           and s._uint(quantity+0x44) == 16)
    inner = s._uint(rows+0x80)
    _check(s._class(inner) == "StructProperty" and s._uint(inner+0x44) == _STRIDE)
    for prop, name, offsets in (
            (inner, "BalancedInventoryData", {"ItmPoolDefinition":0, "InvBalanceDefinition":4,
                                              "Probability":8, "bDropOnDeath":24}),
            (quantity, "AttributeInitializationData", {"BaseValueConstant":0, "BaseValueAttribute":4,
                                                       "InitializationDefinition":8, "BaseValueScaleConstant":12})):
        struct = s._uint(prop+0x80)
        _check(s._class(struct) == "ScriptStruct" and s._name(struct) == name)
        fields = dict(objects.properties(s, struct))
        _check(all(s._uint(fields[k]+0x60) == offset for k,offset in offsets.items()))
    return cls


@dataclass(frozen=True)
class _Pool:
    index: int
    ptr: int
    cls: int
    name: str
    array: int
    children: tuple
    low: dict

    def valid(self, s):
        _check(s._object(self.index) == self.ptr and s._uint(self.ptr+0x20) == self.index
               and s._uint(self.ptr+0x34) == self.cls and objects.path(s, self.ptr) == self.name
               and _PARENT.fullmatch(self.name))
        a, n, cap = s._unpack("III", self.ptr+_ROWS)
        _check(a == self.array and n == len(self.children) and n <= cap <= 128)

    def validate_children(self, s):
        # A compatible-looking parent can still have been edited in place.
        current = _inspect(s, self.ptr, self.cls)
        _check(current and current.array == self.array and current.index == self.index
               and current.children == self.children and current.name == self.name)

    def slot(self, s, row):
        self.valid(s)
        if row == -1:
            value, att, init, scale = s._unpack("fIIf", self.ptr+_QUANTITY)
            _check(not att and not init and scale == 1.0 and value in (1., 2., 3.))
            return self.ptr+_QUANTITY, value
        _check(row in self.low)
        entry = self.array + row*_STRIDE
        child, balance, base, att, init, scale, _ = s._unpack("IIfIIfI", entry)
        _check((child, base, att, init) == self.children[row] and not balance
               and s._uint(child+0x34) == self.cls)
        match = _CHILD.fullmatch(objects.path(s, child))
        _check(match and match[1].casefold() in _LOW)
        return entry+_SCALE, scale


def _inspect(s, ptr, cls):
    name = objects.path(s, ptr)
    if not _PARENT.fullmatch(name):
        return None
    address, count, cap = s._unpack("III", ptr+_ROWS)
    _check(2 <= count <= cap <= 128 and address >= 65536 and address % 4 == 0)
    children, low, high = [], [], False
    for i in range(count):
        child, balance, base, att, init, scale, flags = s._unpack("IIfIIfI", address+i*_STRIDE)
        _check(child and not balance and s._uint(child+0x34) == cls
               and math.isfinite(base) and 0 <= scale <= 100 and flags & 1)
        match = _CHILD.fullmatch(objects.path(s, child))
        _check(match and (not match[0].lower().startswith("gd_gladiolus_")
                          or match[1].casefold() == "07_legendarypluspearl"))
        tier = match[1].casefold()
        children.append((child, base, att, init))
        if tier in _LOW:
            if scale > 0:
                low.append((i,scale))
        elif tier in ("03_rare","04_rare","04_veryrare","05_veryrare") and scale > 0 and (base > 0 or att or init):
            high = True
    _check(high)
    pool = _Pool(s._uint(ptr+0x20), ptr, cls, name, address, tuple(children), dict(low))
    pool.valid(s)
    return pool


@dataclass(frozen=True)
class _Change:
    pool: _Pool
    row: int
    original: float
    wanted: float

    def switch(self, s, undo=False, owned=None):
        address, current = self.pool.slot(s, self.row)
        before, after = (self.wanted,self.original) if undo else (self.original,self.wanted)
        if undo and current == after:
            return
        _check(current == before)
        try:
            s._float_change(address, before, after)
        except live._FloatUnconfirmed:
            # A completed write must also be considered for guarded rollback.
            if not undo and owned is not None:
                owned.append(self)
            raise
        if not undo and owned is not None:
            owned.append(self)


def plan(s, quantity, blue):
    """Read-only plan, applied only after revalidating the exact session."""
    _check(type(quantity) is int and quantity in (1,2,3) and type(blue) is bool)
    cls = _layout(s)
    changes = []
    for ptr in objects.instances(s,"ItemPoolDefinition"):
        try:
            pool = _inspect(s, ptr, cls)
            if pool is None:
                continue
            if quantity > 1 and pool.slot(s,-1)[1] == 1.:
                changes.append(_Change(pool,-1,1.,float(quantity)))
            if blue:
                changes.extend(_Change(pool,i,v,0.) for i,v in pool.low.items())
        except live._ERRORS:
            continue
    return tuple(changes)


def coverage(changes):
    return (len({c.pool.index for c in changes if c.row == -1}),
            len({c.pool.index for c in changes if c.row != -1}))


class GearPools:
    def __init__(self):
        self._lock = threading.RLock()
        self._clear()

    def _clear(self):
        self._owner = self._folder = self._player = None
        self._changed = []
        self._status = _STOP

    @property
    def active(self):
        return bool(self._owner)

    def start(self, steam, quantity, blue):
        with self._lock:
            if self.active:
                return self.tick(steam)
            if not steam.get("pid") or not steam.get("folder") or steam.get("build") != "9218157":
                return "Carica una partita Steam in singolo."
            try:
                with live._session(steam["folder"]) as s:
                    _check(s.pid == steam["pid"])
                    owner, player = _process(s), s.player()
                    changes = plan(s, quantity, blue)
                    _check(s.player() == player)
                if not changes:
                    return "Nessuna tabella compatibile. Bottino invariato."
                with live._session(steam["folder"], change=True) as s:
                    _check(owner == _process(s) and player == s.player())
                    _layout(s)
                    self._folder, self._owner, self._player = steam["folder"],owner,player
                    checked = set()
                    for change in changes:
                        if change.pool.ptr not in checked:
                            change.pool.validate_children(s)
                            checked.add(change.pool.ptr)
                        _check(player == s.player())
                        change.switch(s, owned=self._changed)
                    _check(s.player() == player)
                    amounts, filters = coverage(changes)
                    self._status = f"Tabelle con quantità ×{quantity} · {amounts}     Dal blu in su · {filters}"
                    return self._status
            except (KeyError, *live._ERRORS) as exc:
                if self.active and self.stop() == _RESTART:
                    return _RESTART
                return str(exc) if isinstance(exc, PatchError) else "Tabelle non disponibili. Riprova in partita."

    def tick(self, steam):
        with self._lock:
            if not self.active:
                return _STOP
            try:
                _check(steam.get("pid") == self._owner[0] and steam.get("folder") == self._folder)
                with live._session(self._folder) as s:
                    _check(self._owner == _process(s) and self._player == s.player())
                    for pool in {c.pool.ptr:c.pool for c in self._changed}.values():
                        pool.validate_children(s)
                    _check(all(c.pool.slot(s,c.row)[1] == c.wanted for c in self._changed))
                return self._status
            except live._ERRORS:
                return self.stop()

    def stop(self):
        with self._lock:
            if not self.active:
                return _STOP
            try:
                if steam_bl2._process_id(strict=True) != self._owner[0]:
                    return _STOP
                with live._session(self._folder, change=True) as s:
                    if _process(s) != self._owner:
                        return _STOP
                    _layout(s)
                    status = _STOP
                    for change in reversed(self._changed):
                        try:
                            change.switch(s, True)
                        except live._ERRORS:
                            status = _RESTART
                    return status
            except (KeyError, *live._ERRORS):
                return _RESTART
            finally:
                self._clear()
