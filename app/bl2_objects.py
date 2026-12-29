"""Bounded read-only queries for data objects in the verified BL2 Steam session."""
from struct import unpack_from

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
          "WillowGlobals", "SeqAct_AllPlayersInVolume", "WillowVendingMachine",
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


def _individual(s, entries, first, rows):
    uint = s._uint
    for i, obj in enumerate(entries, first):
        if obj:
            try:
                pointer = uint(obj+0x34)
                if pointer in rows:
                    rows[pointer].append((i,obj))
            except PatchError:
                continue


def _clustered(entries):
    # Sample each block independently. Sparse regions keep the scalar scan.
    hits = 0
    for i in range(1,min(len(entries),33)):
        obj = entries[i]
        if obj and (obj+0x34)>>10 == (entries[i-1]+0x34)>>10:
            hits += 1
    return hits>=8


def _scan_local(s, objects, rows):
    """Batch adjacent class fields for discovery only, never identity checks."""
    for first in range(0,len(objects),2048):
        entries = objects[first:first+2048]
        if not _clustered(entries):
            _individual(s,entries,first,rows)
            continue
        i = 0
        while i<len(entries):
            obj = entries[i]
            if not obj:
                i += 1
                continue
            # Keep each read between two requested fields in the same aligned
            # 1 KiB block. No unbounded ranges or buffers retained between reads.
            block = (obj+0x34)>>10
            end = i+1
            while end<len(entries) and end-i<16 and (entries[end]+0x34)>>10 == block:
                end += 1
            group = entries[i:end]
            if len(group)==1 or obj<0x10000:
                _individual(s,group,first+i,rows)
            else:
                low,high = min(group),max(group)
                if (high+0x37)>>10 != block:
                    _individual(s,group,first+i,rows)
                    i = end
                    continue
                try:
                    data = s._read(low+0x34,high-low+4)
                except PatchError:
                    _individual(s,group,first+i,rows)
                else:
                    for index,addr in enumerate(group,first+i):
                        pointer, = unpack_from("<I",data,addr-low)
                        if pointer in rows:
                            rows[pointer].append((index,addr))
            i = end


def instances(s, kind, *, window=None):
    """Snapshot the permitted classes once per handle and recheck each reference before use.

    The in-game worker may instead request one uncached den discovery block.
    Nothing from a partial read can become the next caller's complete snapshot.
    """
    types = classes(s)
    if kind not in types:
        raise PatchError("Tipo di oggetto non disponibile in questa partita.")
    first = 0
    if window is not None:
        first, stop = window
        if (kind != "PopulationOpportunityDen" or not hasattr(s, "_class_hints")
                or getattr(s, "_put", True) is not None or type(first) is not int or type(stop) is not int
                or not 0 <= first < stop <= s.count or stop-first > 2048):
            raise PatchError("Intervallo non valido per i gruppi dei nemici.")
        rows = {types[kind]: []}
        _scan_local(s, s._unpack(f"{stop-first}I", s.objects+4*first), rows)
    elif hasattr(s, "_bl2_rows"):
        rows = s._bl2_rows
    else:
        rows = {ptr: [] for ptr in types.values()}
        objects = s._unpack(f"{s.count}I", s.objects)
        if hasattr(s, "_class_hints"):  # Only serialized, in-game read-only sessions.
            _scan_local(s,objects,rows)
        else:
            _individual(s,objects,0,rows)
        s._bl2_rows = rows
    for relative, obj in rows[types[kind]]:
        i = first + relative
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
