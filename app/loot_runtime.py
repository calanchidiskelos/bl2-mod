"""New drops only. No persistent edits to shared pools or equipped items."""
import random
import time

if __package__:
    from .loot_catalog import POOLS, SPECIALS
    from .loot_rules import draw
else:  # standalone tests
    from loot_catalog import POOLS, SPECIALS
    from loot_rules import draw


_KINDS = {"WillowWeapon": "weapon", "WillowArtifact": "relic", "WillowShield": "shield",
          "WillowGrenadeMod": "grenade", "WillowClassMod": "classmod"}
_RARE = frozenset((3, 4, 5, 6, 7, 8, 9, 10, 500, 501, 503, 504, *range(506, 517)))
_WEAPON = ("WeaponTypeDefinition", "BodyPartDefinition", "GripPartDefinition", "BarrelPartDefinition",
           "SightPartDefinition", "StockPartDefinition", "ElementalPartDefinition",
           "Accessory1PartDefinition", "Accessory2PartDefinition", "MaterialPartDefinition",
           "PrefixPartDefinition", "TitlePartDefinition")
_ITEM = ("ItemDefinition", "AlphaItemPartDefinition", "BetaItemPartDefinition",
         "GammaItemPartDefinition", "DeltaItemPartDefinition", "EpsilonItemPartDefinition",
         "ZetaItemPartDefinition", "EtaItemPartDefinition", "ThetaItemPartDefinition",
         "MaterialItemPartDefinition", "PrefixItemNamePartDefinition", "TitleItemNamePartDefinition")
_COMMON = ("BalanceDefinition", "ManufacturerDefinition", "ManufacturerGradeIndex",
           "GameStage", "UniqueId")
_CHEST = ("chest", "locker", "lootable", "treasure", "safe_", "_safe", "strongbox",
          "weaponcrate", "weaponbox", "itembox", "hyperionbox", "banditbox", "cardboardbox",
          "toilet", "outhouse", "cooler", "metalcrate", "militarycrate", "minifridge", "dumpster")
_EXCLUDED = ("vendor", "vendin", "slotmachine", "mission", "quest", "reward", "golden",
             "goldenkey", "seraphvendor", "blackmarket", "mailbox", "bank", "stash")
_ERRORS = (ValueError, KeyError, LookupError, TypeError, ReferenceError, RuntimeError,
           AttributeError, OverflowError)


def _class(obj):
    return str(obj.Class.Name) if obj is not None else ""


def source(obj, pc):
    """Restrict the dynamic scope to hostile NPCs and actual loot containers."""
    if obj is None or getattr(obj, "WorldInfo", None) != pc.WorldInfo:
        return None
    kind = _class(obj)
    if kind == "WillowAIPawn":
        return "enemy" if obj.IsEnemy(pc.Pawn) else None
    if kind == "WillowInteractiveObject":
        definition = obj.InteractiveObjectDefinition
        path = definition._path_name().casefold()
        if any(word in path for word in _EXCLUDED):
            return None
        # GD_Balance_Treasure is shared with unrelated interactive objects.
        item = path.rsplit(".", 1)[-1]
        if any(word in item for word in _CHEST) or len(getattr(obj, "Loot", ())) > 0:
            return "chest"
    return None


def protected(inv, pc, pickup=None):
    if (inv is None or inv.bDeleteMe or _class(inv) not in _KINDS or
            inv.WorldInfo != pc.WorldInfo or inv.Owner in (pc, pc.Pawn) or
            getattr(inv, "Instigator", None) == pc.Pawn or inv.MissionDenyPickup()):
        return True
    if _class(inv) == "WillowWeapon" and inv.IsMissionWeapon():
        return True
    if pickup is not None and (pickup.bIsMissionItem or pickup.bIsMissionDirector
                               or pickup.bCostsToPickUp or pickup.bDeleteMe):
        return True
    data = inv.DefinitionData
    if data.BalanceDefinition is None:
        return True
    name = data.BalanceDefinition._path_name().casefold()
    return any(s in name for s in ("missionitem", "missionweapon", "grognozzle", "questitem"))


def _clone(sdk, data, kind, level=None):
    weapon = kind == "weapon"
    fields = _COMMON + (_WEAPON if weapon else _ITEM)
    values = {key: getattr(data, key) for key in fields}
    if level is not None:
        values.update(GameStage=level, ManufacturerGradeIndex=level)
    return sdk.make_struct("WeaponDefinitionData" if weapon else "ItemDefinitionData", **values)


def _usable(balance, pc):
    """Respect the content set of each balance and its parents."""
    for _ in range(10):
        if balance is None:
            return True
        content = balance.DlcItemSet
        if content is not None and not content.CanUse(pc):
            return False
        balance = balance.BaseDefinition
    return False


def _quality(inv):
    # Native getter can still return 0 while a weapon is being attached.
    return int(getattr(inv, "RarityLevel", 0) or inv.GetRarityLevel())


def _level(inv):
    return int(inv.DefinitionData.ManufacturerGradeIndex)


class Roller:
    def __init__(self, sdk):
        self.sdk = sdk
        self.rng = random.Random()
        self.cache = {}
        self.busy = False
        self.failures = set()

    def report(self, event):
        if event not in self.failures:
            self.failures.add(event)
            print("[Bottino] " + event)

    def close(self):
        # The cache only holds catalogue entries and timestamps, no UE objects.
        self.cache.clear()

    def _lookup(self, entry, pc):
        obj = self.sdk.find_object(entry.cls, entry.path)
        if obj is None or obj._path_name().casefold() != entry.path.casefold():
            return None
        if entry.cls == "ItemPoolDefinition":
            return obj if len(obj.BalancedItems) else None
        return obj if _usable(obj, pc) else None

    def _available(self, kind, pc):
        now = time.monotonic()
        if kind not in self.cache or self.cache[kind][0] <= now:
            options = []
            for entry in POOLS + SPECIALS:
                if entry.kind == kind:
                    try:
                        if self._lookup(entry, pc) is not None:
                            options.append(entry)
                    except _ERRORS:
                        continue
            self.cache[kind] = (now + 10, tuple(options))
        return list(self.cache[kind][1])

    def _generate(self, definition, entry, level, pc):
        pool = self.sdk.find_class("ItemPool").ClassDefaultObject
        if entry.cls == "ItemPoolDefinition":
            # Steam 9218157 reflects SpawnedInventory before the three
            # optional parameters, unlike the generated C++ wrapper.
            result = pool.SpawnBalancedInventoryFromPool(definition, level, 0, pc, [], None, 1.0, False)
        else:
            result = pool.SpawnBalancedInventoryFromInventoryBalanceDefinition(definition, 1, level, 0, pc, [])
        # One bool return plus the out array. Never replace an out parameter on
        # somebody else's spawn call, or modify the source pool definition.
        return tuple(result[1])

    def _replacement(self, kind, level, pc, original):
        options = self._available(kind, pc)
        api_failure = None
        for _ in range(10):
            entry = draw(options, self.rng)
            if entry is None:
                break
            options.remove(entry)
            generated = ()
            try:
                definition = self._lookup(entry, pc)
                if definition is None:
                    continue
                generated = self._generate(definition, entry, level, pc)
                for temp in generated:
                    if (temp is None or temp == original or _KINDS.get(_class(temp)) != kind
                            or protected(temp, pc) or _quality(temp) not in _RARE
                            or not temp.IsDLCRequirementMet(pc)
                            or not _usable(temp.DefinitionData.BalanceDefinition, pc)):
                        continue
                    return _clone(self.sdk, temp.DefinitionData, kind, level)
            except _ERRORS as exc:
                api_failure = exc
                self.report("Generazione " + entry.cls + " · " + type(exc).__name__)
                continue
            finally:
                # The pool call creates transient inventory actors, never pickups.
                # Only dispose of our own unused, unattached candidates.
                for temp in generated:
                    try:
                        if (temp is not None and temp != original and not temp.bDeleteMe
                                and temp.Owner is None and _class(temp) in _KINDS):
                            temp.Destroy()
                    except _ERRORS:
                        pass
        if api_failure is not None:
            raise RuntimeError("Generazione non riuscita") from api_failure
        return None

    def apply(self, inv, pc, settings, origin, pickup=None):
        """Return 'low' only for a verified plain white/green equipment drop."""
        if self.busy or not settings.applies(origin):
            return "skip"
        self.busy = True
        try:
            if protected(inv, pc, pickup):
                return "skip"
            kind = _KINDS[_class(inv)]
            quality = _quality(inv)
            if quality not in _RARE and quality not in (1, 2):
                return "skip"
            old_level = _level(inv)
            level = settings.stage(old_level)
            if not 1 <= level <= 90:
                return "skip"
            original = _clone(self.sdk, inv.DefinitionData, kind)
            chosen = None
            if settings.randomize:
                try:
                    chosen = self._replacement(kind, level, pc, inv)
                except _ERRORS:
                    return "skip"
                if chosen is None and quality in (1, 2):
                    return "low"
            if chosen is None:
                if old_level == level and int(original.GameStage) == level:
                    return "same"
                chosen = _clone(self.sdk, original, kind, level)
            try:
                inv.InitializeFromDefinitionData(chosen, pc, False)
                if (_level(inv) != level or (settings.randomize and _quality(inv) not in _RARE)
                        or not inv.IsDLCRequirementMet(pc)):
                    raise ValueError("Unconfirmed equipment")
            except _ERRORS as exc:
                self.report("Ripristino equipaggiamento · " + type(exc).__name__)
                inv.InitializeFromDefinitionData(original, pc, False)
                return "skip"
            return "changed"
        finally:
            self.busy = False


class Drops:
    """Scope hooks to a single spawning call. A nested call inherits its origin."""
    def __init__(self, sdk, context):
        self.roller = Roller(sdk)
        self.context = context
        self.stack = []
        self.seen = {}
        self.previous = None
        self.recent = {}
        self.next_scan = 0.
        self.world = None

    def reset(self):
        self.stack.clear()
        self.seen.clear()
        self.roller.close()
        self.forget_pickups()

    def forget_pickups(self):
        self.previous = None
        self.recent.clear()
        self.next_scan = 0.
        self.world = None

    def enter(self, actor):
        origin = self.stack[-1] if self.stack else None
        self.stack.append(origin)
        if self.roller.busy:
            return
        ctx = self.context()
        if ctx is not None and origin is None:
            _, pc = ctx
            self.stack[-1] = source(actor, pc)

    def leave(self):
        if self.stack:
            self.stack.pop()
        if not self.stack:
            self.seen.clear()

    def visit(self, inv, pickup=None, instigator=None):
        if inv is None or self.roller.busy:
            return
        ctx = self.context()
        if ctx is None:
            return
        settings, pc = ctx
        origin = self.stack[-1] if self.stack else None
        if not origin and instigator is not None and _class(instigator) == "WillowAIPawn":
            if instigator.GetHealth() <= 0:
                origin = source(instigator, pc)
        if not settings.applies(origin):
            return
        key = inv._path_name()
        if self.seen.get(key) in ("changed", "same", "low"):
            return
        if self.recent.get(key, 0) > time.monotonic():
            return
        result = self.roller.apply(inv, pc, settings, origin, pickup)
        if self.stack:
            self.seen[key] = result
        if result in ("changed", "same"):
            self._remember(key)

    def _remember(self, key):
        if len(self.recent) >= 512:
            self.recent.pop(next(iter(self.recent)))
        self.recent[key] = time.monotonic() + 5.

    def attached(self, pickup, fresh=False):
        """Recover calls made natively after the loot function returned."""
        if self.roller.busy or pickup is None or pickup.bDeleteMe:
            return
        ctx = self.context()
        if ctx is None:
            return
        settings, pc = ctx
        if (not settings.applies("chest") or pickup.WorldInfo != pc.WorldInfo
                or not pickup.bIsPickupAttachedToSomething or pickup.PickedUpByActor is not None
                or source(pickup.Base, pc) != "chest"):
            return
        inv = pickup.Inventory
        if (not inv or _class(inv) not in _KINDS or inv.Owner not in (None, pickup)
                or getattr(inv, "Base", None) not in (None, pickup) or protected(inv, pc, pickup)):
            return
        key = inv._path_name()
        result = self.seen.get(key)
        if result not in ("changed", "same") and self.recent.get(key, 0) <= time.monotonic():
            result = self.roller.apply(inv, pc, settings, "chest", pickup)
            if self.stack:
                self.seen[key] = result
            if result in ("changed", "same"):
                self._remember(key)
            elif result == "low":
                self.roller.report("Cassa · nessun sostituto valido per l’oggetto agganciato")
                if (fresh and settings.randomize and pickup.Inventory == inv
                        and inv.Owner is None and pickup.PickedUpByActor is None
                        and not protected(inv, pc, pickup) and _quality(inv) in (1, 2)):
                    pickup.Behavior_Destroy()
                return
            else:
                return
        # A late attachment may already have copied the old beam colour.
        # Only update it to match the verified replacement on the real item.
        quality = _quality(inv)
        if quality in _RARE and pickup.Inventory == inv and pickup.InventoryRarityLevel != quality:
            pickup.InventoryRarityLevel = quality
            pickup.DestroyPickupParticles()
            pickup.SpawnPickupParticles()

    def scan_attached(self, pc, world):
        """Compare successive pickup lists. Never re-roll a pre-existing pickup."""
        now = time.monotonic()
        if now < self.next_scan:
            return
        self.next_scan = now + .25
        world_key = world._path_name()
        if world_key != self.world:
            self.previous = None
            self.world = world_key
        self.recent = {key: expiry for key, expiry in self.recent.items() if expiry > now}
        current = set()
        new = []
        for pickup in pc.GetWillowGlobals().PickupList:
            try:
                if pickup is None or pickup.bDeleteMe or pickup.WorldInfo != world:
                    continue
                key = pickup._path_name()
                current.add(key)
                if self.previous is not None and key not in self.previous and pickup.bIsPickupAttachedToSomething:
                    new.append(pickup)
            except _ERRORS:
                continue
        self.previous = current
        for pickup in new:
            try:
                self.attached(pickup, fresh=True)
            except _ERRORS as exc:
                self.roller.report("Oggetto agganciato · " + type(exc).__name__)

    def finish_pickup(self, pickup, inv):
        # Last resort when no valid blue+ item could be rolled. The pickup must
        # still be a brand-new, unowned low-tier drop in the current loot scope.
        if self.roller.busy or not self.stack or inv is None:
            return
        if self.seen.get(inv._path_name()) != "low":
            return
        ctx = self.context()
        if ctx is None:
            return
        settings, pc = ctx
        if (settings.randomize and settings.applies(self.stack[-1])
                and pickup.Inventory == inv and pickup.PickedUpByActor is None
                and inv.Owner is None and not protected(inv, pc, pickup)
                and _quality(inv) in (1, 2)):
            pickup.Behavior_Destroy()
