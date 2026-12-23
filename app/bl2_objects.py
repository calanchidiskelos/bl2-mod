"""Bounded read-only queries for data objects in the verified BL2 Steam session."""
from deathtrap import PatchError


def path(s, obj):
    """The engine adds numeric suffixes to repeated names within a level."""
    parts = []
    while obj and len(parts) < 14:
        name = s._name(obj)
        number = s._uint(obj + 0x30)
        if number:
            name += "_" + str(number - 1)
        parts.append(name)
        obj = s._uint(obj + 0x28)
    if obj or not parts:
        raise PatchError("Oggetto di gioco non riconosciuto.")
    return ".".join(reversed(parts)).replace(".TheWorld.PersistentLevel.", ".TheWorld:PersistentLevel.")


_TYPES = {"PopulationOpportunityDen", "ItemPoolDefinition", "MissionDefinition", "ItemPoolListDefinition",
          "WillowGlobals", "SeqAct_AllPlayersInVolume",
          "AttributeDefinition",
          "PopulationOpportunity", "PopulationPoint", "WillowPopulationPoint", "PopulationFactory",
          "PopulationFactoryWillowAIPawn", "AIPawnBalanceDefinition", "PawnAllegiance", "Pawn",
          "WillowAIPawn", "WillowPawn", "SequenceOp", "WillowPlayerController", "WillowPlayerReplicationInfo",
          "WillowInventory", "WillowWeapon", "WillowItem", "WillowPlayerPawn",
          "SeqAct_IsInVolume", "WillowInteractiveObject", "UsableItemDefinition", "WillowInventoryDefinition",
          "PopulationDefinition", "PopulationFactoryBalancedAIPawn", "WillowPickup",
          "WeaponBalanceDefinition", "InventoryBalanceDefinition", "ClassModBalanceDefinition"}


def _known_types(s, prefix, previous):
    """Revalidate every class in the same table prefix before reusing its index."""
    if not previous or previous[0] != prefix:
        return None
    found = {}
    for name,i,obj in previous[1]:
        if (s._object(i) != obj or s._uint(obj+0x20) != i
                or s._name(obj) != name or s._class(obj) != "Class"):
            return None
        found[name] = obj
    return found


def classes(s):
    if not hasattr(s, "_bl2_types"):
        hints = getattr(s, "_class_hints", None)
        limit = min(s.count, 6000)
        if hints is not None:
            try:
                # Compare the entire prefix, not merely the array address or size.
                prefix = (s.objects, s._read(s.objects, 4*limit))
                known = _known_types(s, prefix, hints.get("types"))
                if known:
                    s._bl2_types = known
                    return known
            except PatchError:
                hints = None
        found = {}
        indexes = {}
        for i in range(limit):
            try:
                obj = s._object(i)
                if obj:
                    name = s._name(obj)
                    if name in _TYPES and s._class(obj) == "Class" and s._uint(obj+0x20) == i:
                        found[name] = obj
                        indexes[name] = i
            except PatchError:
                hints = None
                continue
        if hints is not None and found:
            hints["types"] = prefix, tuple((name,indexes[name],obj) for name,obj in found.items())
        s._bl2_types = found
    return s._bl2_types


def instances(s, kind):
    """Snapshot the permitted classes once per handle and recheck each reference before use."""
    types = classes(s)
    if kind not in types:
        raise PatchError("Tipo di oggetto non disponibile in questa partita.")
    if not hasattr(s, "_bl2_rows"):
        rows = {ptr: [] for ptr in types.values()}
        objects = s._unpack(f"{s.count}I", s.objects)
        for i, obj in enumerate(objects):
            if obj:
                try:
                    pointer = s._uint(obj+0x34)
                    if pointer in rows:
                        rows[pointer].append((i,obj))
                except PatchError:
                    continue
        s._bl2_rows = rows
    for i, obj in s._bl2_rows[types[kind]]:
        try:
            if (s._object(i) == obj and s._uint(obj+0x20) == i and s._uint(obj+0x34) == types[kind]
                    and not s._name(obj).startswith("Default__")):
                yield obj
        except PatchError:
            continue


def properties(s, cls):
    """Iterate members of a BL2 class or structure, including released optional fields."""
    member = s._uint(cls+0x4C)
    for _ in range(2048):
        if not member:
            return
        if s._uint(member+0x28) != cls:
            raise PatchError("Campi di gioco non riconosciuti.")
        if s._class(member).endswith("Property"):
            yield s._name(member), member
        member = s._uint(member+0x3C)
    raise PatchError("Troppi campi nella struttura.")
