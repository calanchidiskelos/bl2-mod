"""Use BL2's pickup-on-contact flag for known consumables in a locally hosted world."""
import ctypes as ct
from ctypes import wintypes as w
from dataclasses import dataclass
import threading

from deathtrap import PatchError
import solo_bl2 as live
import steam_bl2


_AMMO = ("Assault_Rifle_Bullets", "Grenade_Protean", "Patrol_SMG_Clip",
         "Repeater_Pistol_Clip", "Shotgun_Shells", "Rocket_Launcher", "Sniper_Rifle_Cartridges")
_ALLOWED = frozenset(name.casefold() for name in (
    *(f"GD_Ammodrops.Pickups.AmmoDrop_{name}" for name in _AMMO),
    *(f"GD_Ammodrops.Pickups_BossOnly.AmmoDropBoss_{name}" for name in _AMMO),
    *(f"GD_Currency.A_Item.{name}" for name in
      ("Currency", "Currency_Big", "Currency_Crystal", "EridiumStick", "EridiumBar")),
    *(f"GD_{pack}_SeraphCrystal.UsableItems.Pickup_SeraphCrystal"
      for pack in ("Orchid", "Iris", "Sage", "Aster")),
    "GD_Iris_TorgueToken.UsableItems.Pickup_TorgueToken",
    "GD_BuffDrinks.A_Item.BuffDrink_HealingInstant",
    "GD_BuffDrinks.A_Item.BuffDrink_HealingRegen",
))
_ERIDIUM = {"gd_currency.a_item.eridiumstick", "gd_currency.a_item.eridiumbar"}
_BASE = "Engine.WillowInventoryDefinition"
_ITEM = "WillowGame.UsableItemDefinition"
_ACTOR = "WillowGame.WillowUsableItem"
_LAYOUT = "Proprietà di raccolta non riconosciute."
_STALE = "La partita o le risorse sono cambiate."
_INCOMPLETE = "Ripristino della raccolta non confermato. Riavvia BL2 prima di continuare."
_OFF = "Raccolta al contatto disattivata."


def _check(test, reason=_STALE):
    if not test:
        raise PatchError(reason)


def _process(s):
    """PID reuse must never authorize a restoration in another game."""
    stamp = [w.FILETIME() for _ in range(4)]
    times = live._api(ct.WinDLL("kernel32").GetProcessTimes,
                      [w.HANDLE] + [ct.POINTER(w.FILETIME)] * 4, w.BOOL)
    _check(times(s.handle, *(ct.byref(value) for value in stamp)))
    return s.pid, s.base, s.engine, stamp[0].dwHighDateTime, stamp[0].dwLowDateTime


def _layout(s, base):
    """Cross-check the native field against neighbouring reflected properties."""
    _check(s._class(base) == "Class" and s._path(base) == _BASE, _LAYOUT)
    wanted = {"InventoryClass": 0x3C, "bAutomaticallyPickup": 0x40,
              "bPickupInBulk": 0x40, "bDisallowAIFromGrabbingPickup": 0x40,
              "PlayerDroppability": 0x44}
    props = {}
    field = s._uint(base + 0x4C)
    for _ in range(256):
        if not field or len(props) == len(wanted):
            break
        key = s._name(field)
        if key in wanted:
            _check(key not in props and s._uint(field + 0x28) == base, _LAYOUT)
            props[key] = field
        field = s._uint(field + 0x3C)
    _check(props.keys() == wanted.keys(), _LAYOUT)
    # UProperty's offset slot varies across UE builds. Accept only the layout
    # that describes the five named fields in the supported BL2 executable.
    _check(any(all(s._uint(props[k] + i) == off for k, off in wanted.items())
               for i in range(0x50, 0x80, 4)), _LAYOUT)
    for key, mask in (("bAutomaticallyPickup", 1), ("bPickupInBulk", 2),
                      ("bDisallowAIFromGrabbingPickup", 4)):
        _check(s._class(props[key]) == "BoolProperty" and s._uint(props[key] + 0x80) == mask, _LAYOUT)


@dataclass(frozen=True)
class _Resource:
    index: int
    obj: int
    kind: int
    name: str

    def flags(self, s):
        _check(self.name in _ALLOWED and s._object(self.index) == self.obj
               and s._uint(self.obj + 0x20) == self.index
               and s._uint(self.obj + 0x30) == 0
               and s._uint(self.obj + 0x34) == self.kind and s._class(self.kind) == "Class"
               and s._path(self.kind) == _ITEM and s._path(self.obj).casefold() == self.name)
        actor = s._uint(self.obj + 0x3C)
        _check(actor and s._class(actor) == "Class" and s._path(actor) == _ACTOR)
        return s._read(self.obj + 0x40, 1)[0]

    def contact(self, s, enabled, changed=None, *, player=None):
        # The only operation here is toggling bAutomaticallyPickup. Capacity,
        # touching, payment, use and the actual pickup remain the game's job.
        before = self.flags(s)
        if bool(before & 1) == enabled:
            return
        if enabled:
            _check(changed is not None and player is not None and live.authority(s) == player)
        target = self.obj + 0x40
        _check(s._read(target, 1)[0] == before)
        count = ct.c_size_t()
        _check(s._put(s.handle, target, bytes([before ^ 1]), 1, ct.byref(count))
               and count.value == 1, "Il gioco non ha confermato la raccolta.")
        if enabled:
            changed.append(self)
        _check(self.flags(s) == (before ^ 1),
               "Il gioco non ha confermato la raccolta.")


def _resources(s):
    # Resolve class names in the native class table. Header indices from other
    # game revisions are not a safe way to select the objects to change.
    objects = s._unpack(f"{s.count}I", s.objects)
    classes = {}
    for obj in objects[:6000]:
        try:
            if (obj and s._name(obj) in ("WillowInventoryDefinition", "UsableItemDefinition")
                    and s._class(obj) == "Class"):
                classes[s._path(obj)] = obj
        except PatchError:
            continue
    _check(_BASE in classes and _ITEM in classes, _LAYOUT)
    _layout(s, classes[_BASE])
    found = {}
    for index, obj in enumerate(objects):
        if not obj:
            continue
        try:
            # The panel's FName reader returns only the stem. Reject numbered
            # transient copies, even if they reuse an allowed definition name.
            if s._uint(obj + 0x34) != classes[_ITEM] or s._uint(obj + 0x30):
                continue
            name = s._path(obj).casefold()
        except PatchError:
            continue  # An unrelated object may have unloaded during the pass.
        if name in _ALLOWED:
            _check(name not in found, _LAYOUT)
            item = _Resource(index, obj, classes[_ITEM], name)
            item.flags(s)
            found[name] = item
    _check(found, "Nessuna risorsa riconosciuta. Riprova in partita.")
    return classes[_BASE], tuple(found.values())


class AutoCollect:
    """Only explicit start can opt in. Polling observes or releases our flags."""
    def __init__(self):
        self._lock = threading.RLock()
        self._reset()

    def _reset(self):
        self._owner = None
        self._folder = None
        self._player = None
        self._base = None
        self._items = ()
        self._changed = []
        self._status = _OFF

    @property
    def active(self):
        return self._owner is not None

    def start(self, steam):
        with self._lock:
            if self.active:
                return self.tick(steam)
            if (not steam.get("pid") or not steam.get("folder") or steam.get("status") != "running"
                    or steam.get("build") != "9218157"):
                return "Carica una partita Steam in singolo o come host."
            try:
                with live._session(steam["folder"]) as s:
                    _check(s.pid == steam["pid"])
                    owner, player = _process(s), live.authority(s)
                    base, items = _resources(s)
                    _check(player == live.authority(s))
                with live._session(steam["folder"], change=True) as s:
                    _check(_process(s) == owner and player == live.authority(s))
                    _layout(s, base)
                    self._folder, self._owner, self._player = steam["folder"], owner, player
                    self._base, self._items = base, items
                    for item in items:
                        if item.flags(s) & 1:
                            continue
                        item.contact(s, True, self._changed, player=player)
                    _check(all(item.flags(s) & 1 for item in items) and player == live.authority(s))
                    eridium = any(item.name in _ERIDIUM for item in items)
                    title = "Raccolta al contatto" if self._changed else "Raccolta già attiva nel gioco"
                    self._status = (f"{title} · {len(items)} tipi · "
                                    + ("eridio incluso" if eridium else "eridio non rilevato")
                                    + " · Effetto sugli ospiti non verificato")
                    return self._status
            except live._ERRORS as exc:
                if self.active and self.stop() == _INCOMPLETE:
                    return _INCOMPLETE
                return str(exc) if isinstance(exc, PatchError) else "Raccolta non disponibile in questa partita."

    def tick(self, steam):
        with self._lock:
            if not self.active:
                return _OFF
            try:
                _check(steam.get("pid") == self._owner[0] and steam.get("folder") == self._folder
                       and steam.get("status") == "running" and steam.get("build") == "9218157")
                with live._session(self._folder) as s:
                    _check(_process(s) == self._owner and live.authority(s) == self._player)
                    _check(all(item.flags(s) & 1 for item in self._items))
                    return self._status
            except live._ERRORS:
                if self.stop() == _INCOMPLETE:
                    return _INCOMPLETE
                return "Partita cambiata. Raccolta disattivata."

    def stop(self):
        with self._lock:
            if not self.active:
                return _OFF
            try:
                if not self._changed or steam_bl2._process_id(strict=True) != self._owner[0]:
                    return _OFF
                with live._session(self._folder, change=True) as s:
                    if _process(s) != self._owner:
                        return _OFF
                    _layout(s, self._base)
                    status = _OFF
                    # Permit rollback of our own flags even after losing authority.
                    for item in reversed(self._changed):
                        try:
                            item.contact(s, False)
                        except live._ERRORS:
                            status = _INCOMPLETE
                    return status
            except live._ERRORS:
                return _INCOMPLETE
            finally:
                self._reset()
