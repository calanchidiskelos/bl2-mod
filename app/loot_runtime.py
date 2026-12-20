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
_RARE = frozenset((3, 4, 5, 6, 7, 8, 9, 10, 500, 501, 503, 504, 506))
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
          "weaponcrate", "weaponbox", "itembox", "hyperionbox", "banditbox", "cardboardbox")
_EXCLUDED = ("vendor", "vendin", "slotmachine", "mission", "quest", "reward", "goldenchest",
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
        if any(word in path for word in _CHEST) or len(obj.Loot) > 0:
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
    return int(inv.GetRarityLevel())


def _level(inv):
    return int(inv.DefinitionData.ManufacturerGradeIndex)


class Roller:
    def __init__(self, sdk):
        self.sdk = sdk
        self.rng = random.Random()
        self.cache = {}
        self.busy = False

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
            except _ERRORS:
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
                chosen = self._replacement(kind, level, pc, inv)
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
            except _ERRORS:
                inv.InitializeFromDefinitionData(original, pc, False)
                return "low" if settings.randomize and quality in (1, 2) else "skip"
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

    def reset(self):
        self.stack.clear()
        self.seen.clear()
        self.roller.close()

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
        if not self.stack:
            self.roller.apply(inv, pc, settings, origin, pickup)
            return
        key = inv._path_name()
        if key not in self.seen:
            self.seen[key] = self.roller.apply(inv, pc, settings, origin, pickup)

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
