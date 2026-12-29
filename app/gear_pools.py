"""Manage existing BL2 equipment draws. No gear creation or save manipulation."""
from dataclasses import dataclass, replace
import math
import re
import struct
import threading

from auto_collect import _process
import bl2_objects as objects
import enemy_loot
import loot_filter
import mission_loot
from deathtrap import PatchError
import solo_bl2 as live
import standard_ammo
import standard_money
import steam_bl2

# Only regular equipment selectors. A selector may feed multiple sources.
# Its children must be the game's tier-specific equipment pools, never another
# selector, a particular weapon balance, a story item, currency or ammunition.
# The two Iris sniper tables also contain a dedicated Cobra balance.
_IRIS = "gd_iris_itempools.weaponpools.pool_weapons_"
_IRIS_TIERS = {"01_common","02_uncommon","04_rare","05_veryrare","05_veryrare_alien","06_legendary"}
_PARENT = re.compile(
    r"GD_Itempools\.(?:WeaponPools\.Pool_Weapons_(?:All|AssaultRifles|Launchers|Pistols|Shotguns|SMG|SniperRifles)"
    r"|GrenadeModPools\.Pool_GrenadeMods_All|ClassModPools\.Pool_ClassMod_All"
    r"|ArtifactPools\.Pool_Artifacts_All"
    r"|ShieldPools\.Pool_Shields_(?:All|Absorption|Booster|Chimera|Impact|Juggernaut|NovaShields_All|Roid|SpikeShields|Standard)"
    r"|Treasure_ChestPools\.Pool_(?:EpicChest|WeaponChest)_(?:Weapons_(?:LongGuns|Pistols|Launchers)"
    r"|Shields|GrenadeMods|ClassMods|Artifacts|Items))"
    r"|" + re.escape(_IRIS) + r"(?:AngelGang_(?:Pistols|Shotguns|SMG)|DragonGang_(?:Pistols|SMG)"
    r"|TorgueGang_(?:AR|Pistols|Shotguns))", re.I)
_CHILD = re.compile(
    r"GD_(?:Gladiolus_)?Itempools\.(?:WeaponPools\.Pool_Weapons_(?:All|AssaultRifles|Launchers|Pistols|Shotguns|SMG|SniperRifles)"
    r"|GrenadeModPools\.Pool_GrenadeMods|ClassModPools\.Pool_ClassMod|ArtifactPools\.Pool_Artifacts"
    r"|ShieldPools\.Pool_Shields_(?:All|Absorption|Booster|Chimera|Impact|Juggernaut|NovaShields_All|Roid|SpikeShields_All|Standard))_"
    r"(01_Common|02_Uncommon|03_Rare|04_Rare|04_VeryRare|05_VeryRare(?:_Alien)?|05_Legendary|06_Legendary|07_LegendaryPlusPearl)", re.I)
_LOW = {"01_common", "02_uncommon"}
_WEAPON_LOW = {"01_common":2, "02_uncommon":3}
_WEAPON_HIGH = 4
_WEAPONS = "gd_itempools.weaponpools.pool_weapons_"
_PISTOLS, _SMG = _WEAPONS+"pistols", _WEAPONS+"smg"
_CHESTS = "gd_itempools.treasure_chestpools.pool_"
_CHECK_WEAPONS = {_WEAPONS+"all", _PISTOLS, _SMG, _CHESTS+"weaponchest_weapons_pistols",
                  _CHESTS+"epicchest_weapons_pistols"}
# These source tables are observed only. Never include them in _PARENT.
_LOCKERS = {"gd_itempools.lootablepools.pool_locker_items":(_PISTOLS,),
            "gd_itempools.lootablepools.pool_locker_items_smgsandpistols":(_PISTOLS,_SMG)}
_DUMPSTER = "gd_itempools.lootablepools.pool_dumpster_guns"
_DUMPSTER_GUNS = (_PISTOLS,_SMG,_WEAPONS+"shotguns",_WEAPONS+"assaultrifles",_WEAPONS+"sniperrifles")
_NEST = "gd_itempools.treasure_nestpools.pool_nest_items"
_GEAR = "gd_itempools.generalitempools.pool_gunsandgear"
_GROUP_GEAR = _GEAR+"dropnumplayersplusone"
_BLUE_GEAR = "gd_itempools.enemydroppools.pool_gunsandgear_04_rare"
_WEAPON_DRAWS = {_WEAPONS+"all_"+tier:tier for tier in
                 ("01_common","02_uncommon","04_rare","05_veryrare")}
_WEAPON_ROWS = (("pistols",100.),("assaultrifles",80.),("smg",80.),
                ("shotguns",80.),("sniperrifles",55.),("launchers",20.))
_SOURCES = {*_LOCKERS,_DUMPSTER,_NEST,_GEAR,_GROUP_GEAR,_BLUE_GEAR,*_WEAPON_DRAWS}
_SHARES = {"03_rare":50, "04_rare":50, "04_veryrare":35, "05_veryrare":35,
           "05_veryrare_alien":35, "05_legendary":15, "06_legendary":15,
           "07_legendarypluspearl":15}
_QUANTITY, _ROWS, _STRIDE, _SCALE = 0x5C, 0x50, 28, 20
_UNSAFE = "Tabella di equipaggiamento non riconosciuta."
_STOP = "Bottino disattivato."
_RESTART = "Ripristino del bottino incompleto. Riavvia BL2 prima di continuare."


def _check(ok):
    if not ok:
        raise PatchError(_UNSAFE)


def _weapons(name):
    # Only for paths accepted by _PARENT / _CHILD, including Iris and chests.
    return "_weapons_" in name.casefold()


def _tier(s, ptr, name, child):
    path = objects.path(s,child).casefold()
    family = name.casefold()
    if family in enemy_loot.WEAPON_TABLES or family.startswith(_IRIS):
        # Reject auto-equipped and shop items on both ends of the link.
        _check(not (s._uint(ptr+0x4C) | s._uint(child+0x4C)) & (2|8))
    if family.startswith(_IRIS):
        prefix = family+"_"
        tier = path[len(prefix):]
        _check(path.startswith(prefix) and tier in _IRIS_TIERS)
        return tier
    match = _CHILD.fullmatch(path)
    _check(match and (not path.startswith("gd_gladiolus_") or match[1] == "07_legendarypluspearl"))
    _check(_weapons(family) == _weapons(path))
    return match[1]


def _f32(value):
    return struct.unpack("<f", struct.pack("<f", value))[0]


_FACTORS = {"gd_balance.weighting.weight_4_rare":1.,
            "gd_balance.weighting.weight_5_veryrare":_f32(0.1),
            "gd_balance.weighting.weight_6_legendary":_f32(0.01)}


def _factor(s, init, tier, base):
    if tier in _LOW and not init:
        _check(base == 1.)
        return 1.
    _check(init and s._object(s._uint(init+0x20)) == init
           and s._class(init) == "AttributeInitializationDefinition")
    name = objects.path(s, init).casefold()
    if tier in _LOW:
        if name == "gd_balance.weighting.weight_1_common_raremod" and tier == "01_common":
            # The stock dynamic formula can apply the player's rarity bonus.
            # Scale against the nominal common weight, leaving that bonus live.
            if not s._uint(init+0x40) & 1:
                return 100.
            factor = 100.
        elif name == "gd_balance.weighting.weight_1_common" and tier == "01_common":
            factor = 100.
        else:
            # Weapon chests use the uncommon initializer even for white guns.
            _check(name == "gd_balance.weighting.weight_2_uncommon")
            factor = 10.
    else:
        factor = _FACTORS.get(name)
    _check(factor and s._uint(init+0x40) & 1
           and s._unpack("fIIf", init+0x44) == (factor,0,0,1.))
    return factor


def _targets(s, children, scales, weapons):
    # The child determines rarity. Even a purple chest row can use a
    # legendary initializer. Change only the row's scale, never that object.
    low, high = {}, {}
    for i, (_,base,att,init,tier) in enumerate(children):
        if not scales[i] or (tier in _LOW and not weapons):
            continue
        _check(base in (0.,1.) and not att)
        rows = low.setdefault(tier,[]) if tier in _LOW else high.setdefault(_SHARES[tier],[])
        rows.append((i,_factor(s,init,tier,base)))
    if not high or len(high) + len(low) < 2:
        return {}
    # Keep the whole blue+ allocation even when a chest has no legendary row.
    # Split each band across its active families and variants exactly once.
    total = _WEAPON_HIGH + sum(_WEAPON_LOW[t] for t in low)
    groups = [(_WEAPON_LOW[t],rows) for t,rows in low.items()]
    groups.extend((_WEAPON_HIGH * weight / sum(high),rows) for weight,rows in high.items())
    result = {}
    for share, rows in groups:
        for i, factor in rows:
            wanted = _f32(share / total / len(rows) / factor)
            _check(0. < wanted <= 100.)
            result[i] = (factor,wanted)
    return result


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
    scales: tuple
    targets: dict

    def valid(self, s):
        _check(s._object(self.index) == self.ptr and s._uint(self.ptr+0x20) == self.index
               and s._uint(self.ptr+0x34) == self.cls and objects.path(s, self.ptr) == self.name
               and _PARENT.fullmatch(self.name))
        a, n, cap = s._unpack("III", self.ptr+_ROWS)
        _check(a == self.array and n == len(self.children) and n <= cap <= 128)

    def validate_children(self, s, applied=False):
        # A compatible-looking parent can still have been edited in place.
        current = _inspect(s, self.ptr, self.cls, bool(self.targets))
        _check(current and current.array == self.array and current.index == self.index
               and current.children == self.children and current.name == self.name
               and current.targets == self.targets)
        for i, (_,wanted) in self.targets.items():
            _check(current.scales[i] == (wanted if applied else self.scales[i]))
        return current

    def slot(self, s, row):
        self.valid(s)
        if row == -1:
            _check(not self.name.casefold().startswith(_IRIS))
            value, att, init, scale = s._unpack("fIIf", self.ptr+_QUANTITY)
            _check(not att and not init and scale == 1.0 and value in (1., 2., 3., 4., 5., 6., 7.))
            return self.ptr+_QUANTITY, value
        _check(row in self.low or row in self.targets)
        entry = self.array + row*_STRIDE
        child, balance, base, att, init, scale, flags = s._unpack("IIfIIfI", entry)
        _check(not balance and flags & 1 and child and s._object(s._uint(child+0x20)) == child
               and s._uint(child+0x34) == self.cls)
        tier = _tier(s,self.ptr,self.name,child)
        _check((child,base,att,init,tier) == self.children[row])
        if row in self.targets:
            _check(_factor(s, init, tier, base) == self.targets[row][0])
        return entry+_SCALE, scale


def _inspect(s, ptr, cls, rebalance=False, lockers=None):
    name = objects.path(s, ptr)
    if lockers is not None and name.casefold() in _SOURCES:
        key = name.casefold()
        lockers[key] = (s._uint(ptr+0x20), ptr) if key not in lockers else (0,0)
        return None
    if not _PARENT.fullmatch(name):
        return None
    address, count, cap = s._unpack("III", ptr+_ROWS)
    _check(2 <= count <= cap <= 128 and address >= 65536 and address % 4 == 0)
    children, low, high, scales = [], [], False, []
    for i in range(count):
        child, balance, base, att, init, scale, flags = s._unpack("IIfIIfI", address+i*_STRIDE)
        _check(child and not balance and s._uint(child+0x34) == cls
               and math.isfinite(base) and 0 <= scale <= 100 and flags & 1)
        tier = _tier(s,ptr,name,child)
        children.append((child, base, att, init, tier))
        scales.append(scale)
        if tier in _LOW:
            if scale > 0:
                low.append((i,scale))
        elif tier in ("03_rare","04_rare","04_veryrare","05_veryrare") and scale > 0 and (base > 0 or att or init):
            high = True
    _check(high)
    if name.casefold().startswith(_IRIS):
        _check(count == len(_IRIS_TIERS) and {row[-1] for row in children} == _IRIS_TIERS)
    targets = {}
    if rebalance:
        try:
            targets = _targets(s, children, scales, _weapons(name))
        except (KeyError, *live._ERRORS):
            # Keep the entire native weapon mix when any active factor is unknown.
            pass
    pool = _Pool(s._uint(ptr+0x20), ptr, cls, name, address, tuple(children),
                 dict(low), tuple(scales), targets)
    pool.valid(s)
    return pool


@dataclass(frozen=True)
class _Change:
    pool: _Pool
    row: int
    original: float
    wanted: float

    def switch(self, s, undo=False, owned=None, *, player=None):
        address, current = self.pool.slot(s, self.row)
        before, after = (self.wanted,self.original) if undo else (self.original,self.wanted)
        if undo and current == after:
            return
        _check(current == before)
        if not undo:
            _check(owned is not None and player is not None and live.authority(s) == player)
        try:
            s._float_change(address, before, after)
        except live._FloatUnconfirmed:
            # A completed write must also be considered for guarded rollback.
            if not undo and owned is not None:
                owned.append(self)
            raise
        if not undo and owned is not None:
            owned.append(self)


def plan(s, quantity, blue, lockers=None, guard=None):
    """Read-only plan, applied only after revalidating the exact session."""
    _check(type(quantity) is int and quantity in (1,2,3) and type(blue) is bool)
    cls = _layout(s)
    guard = guard or mission_loot.Guard.scan(s)
    changes = []
    for ptr in objects.instances(s,"ItemPoolDefinition"):
        if ptr in guard.blocked:
            continue
        try:
            pool = _inspect(s, ptr, cls, blue, lockers if blue else None)
            if pool is None:
                continue
            iris = pool.name.casefold().startswith(_IRIS)
            if iris and (not blue or not pool.low):
                continue
            if quantity > 1 and not iris:
                try:
                    if pool.slot(s,-1)[1] == 1.:
                        changes.append(_Change(pool,-1,1.,float(quantity)))
                except live._ERRORS:
                    # Dynamic quantity is independent of rarity.
                    pass
            if blue:
                # Both the stock roll and the bonus use these same selectors.
                # Only non-weapons have a blue floor. Never enable a zero row.
                if not _weapons(pool.name):
                    changes.extend(_Change(pool,i,v,0.) for i,v in pool.low.items())
                changes.extend(_Change(pool,i,pool.scales[i],wanted)
                               for i,(_,wanted) in pool.targets.items() if pool.scales[i] != wanted)
        except live._ERRORS:
            continue
    return tuple(changes)


def coverage(changes):
    return (len({c.pool.index for c in changes if c.row == -1}),
            len({c.pool.index for c in changes if c.row in c.pool.low and c.wanted == 0.}))


_FAMILIES = tuple("gd_itempools."+name for name in (
    "weaponpools.pool_weapons_all","shieldpools.pool_shields_all",
    "grenademodpools.pool_grenademods_all","classmodpools.pool_classmod_all",
    "artifactpools.pool_artifactsall"))


@dataclass(frozen=True)
class _Mix:
    """Two existing accessory rows in one stock world draw. Never touch quantity."""
    table: enemy_loot._Table
    children: tuple
    init: enemy_loot._Ref
    coefficient: float

    def slot(self,s,row):
        self.table.verify(s)
        _check(row in (3,4))
        child = self.children[row]
        child.verify(s,self.table.cls)
        ptr,bal,base,att,init,scale,flags = self.table.row(s,row)
        _check(ptr==child.ptr and (bal,base,att,init,flags)==(0,1.,0,self.init.ptr,1)
               and s._object(self.init.index)==init and s._class(init)=="AttributeInitializationDefinition"
               and enemy_loot._Ref.read(s,init)==self.init
               and s._unpack("fIIf",init+0x44)==(self.coefficient,0,0,1.))
        return self.table.header[0]+row*_STRIDE+_SCALE,scale


def _accessories(s,cls,sources,filtered,guard):
    """Require the map's own blue relic draw and a filtered class-mod selector."""
    def table(key,count):
        entry = sources.get(key)
        _check(entry and entry[1] and entry[1] not in guard.blocked)
        t = enemy_loot._Table.read(s,entry[1],cls)
        _check(t.ref.index==entry[0] and t.ref.name==key and t.header[1]==count)
        return t

    changes,links = [],[]
    try:
        enemy_loot._layout(s,cls)
        witness = table(_BLUE_GEAR,5)
        rare = enemy_loot._child(s,witness,4,"gd_itempools.artifactpools.pool_artifacts_03_rare")
        # A stock tier can also be used by a quest. Like enemy_loot._extra,
        # read that tier only. Never change its quantity, flags or contents.
        _check(not s._uint(rare.ptr+0x4C)&2)
    except (KeyError,*live._ERRORS):
        return (),()
    for key,count,weight,coefficient,scales in (
            (_GEAR,12,"2_uncommon",10.,(_f32(2.2),1.)),
            (_GROUP_GEAR,5,"3_uncommoner",5.,(1.,1.))):
        try:
            t = table(key,count)
            children = tuple(enemy_loot._child(s,t,i,name) for i,name in enumerate(_FAMILIES))
            _check(children[3].ptr in filtered and not s._uint(children[4].ptr+0x4C)&2)
            mod = filtered[children[3].ptr]
            _check(tuple(r[4] for r in mod.children)==(
                "01_common","02_uncommon","04_rare","05_veryrare","06_legendary"))
            init = enemy_loot._Ref.read(s,t.row(s,3)[4])
            _check(init.name=="gd_balance.weighting.weight_"+weight)
            mix = _Mix(t,children,init,coefficient)
            _check(tuple(mix.slot(s,i)[1] for i in (3,4))==scales)
            # Only the existing relic row changes destination. The blue pool
            # retains its own minimum stage, DLC rules and item definitions.
            fields = t.row(s,4)[1:]
            link = enemy_loot.Link(t,4,children[4],rare,witness,4,fields)
            _check(link.current(s)==children[4].ptr)
            links.append(replace(link,fields=(*fields[:4],4.,fields[5])))
            changes.extend(_Change(mix,i,scale,4.) for i,scale in enumerate(scales,3))
        except (KeyError,*live._ERRORS):
            continue
    return tuple(changes),tuple(links)


@dataclass(frozen=True)
class _LauncherMix:
    """One family choice inside a fixed rarity. Its children are read-only."""
    table: enemy_loot._Table
    children: tuple

    def _scale(self,s,i):
        child = self.children[i]
        child.verify(s,self.table.cls)
        ptr,bal,base,att,init,scale,flags = self.table.row(s,i)
        _check(s._uint(child.ptr+0x4C)==4 and (ptr,bal,base,att,init,flags)==(
            child.ptr,0,_WEAPON_ROWS[i][1],0,0,1))
        return scale

    def slot(self,s,row):
        # Rollback depends only on our row, not on subsequent edits to siblings.
        self.table.verify(s)
        _check(row==5 and s._uint(self.table.ref.ptr+0x4C)==4)
        return self.table.header[0]+row*_STRIDE+_SCALE,self._scale(s,row)

    def verify(self,s,guard,expected):
        ptr = self.table.ref.ptr
        _check(ptr not in guard.blocked and self.slot(s,5)[1]==expected
               and s._unpack("fIIf",ptr+_QUANTITY)==(1.,0,0,1.)
               and all(self._scale(s,i)==1. for i in range(5)))


def _launcher_changes(s,sources,guard,*,fixed=False):
    if _WEAPON_DRAWS.keys().isdisjoint(sources):
        return ()
    try:
        cls = _layout(s)
        enemy_loot._layout(s,cls)
    except (KeyError,*live._ERRORS):
        return ()
    changes = []
    for key,tier in _WEAPON_DRAWS.items():
        index,ptr = sources.get(key,(0,0))
        if not ptr or ptr in guard.blocked:
            continue
        try:
            table = enemy_loot._Table.read(s,ptr,cls)
            _check(table.ref.index==index and table.ref.name==key and table.header[1]==6)
            children = tuple(enemy_loot._child(s,table,i,_WEAPONS+family+"_"+tier)
                             for i,(family,_) in enumerate(_WEAPON_ROWS))
            mix = _LauncherMix(table,children)
            mix.verify(s,guard,1.)
            # The server already has a separate drought recovery for bonus rolls.
            changes.append(_Change(mix,5,1.,2. if fixed else 4.))
        except (KeyError,*live._ERRORS):
            continue
    return tuple(changes)


def _weapon_pools(s, changes, current):
    # Compare managed rows with the new scales and other rows with their originals.
    pools = {c.pool.ptr:c.pool for c in changes if _weapons(c.pool.name)}
    by_name = {}
    for pool in pools.values():
        name = pool.name.casefold()
        observed = current[pool.ptr] if current is not None else pool.validate_children(s,applied=True)
        expected = {i:pool.targets[i][1] if i in pool.targets else v for i,v in pool.low.items()}
        if name in by_name or not expected or observed.low != expected:
            by_name[name] = None
        else:
            by_name[name] = pool
    return {name:pool for name,pool in by_name.items() if pool is not None}


def _containers_verified(s, weapons, lockers, *, dumpster=False):
    sources = {_DUMPSTER:_DUMPSTER_GUNS} if dumpster else _LOCKERS
    expected = set(_DUMPSTER_GUNS) if dumpster else _CHECK_WEAPONS
    if not (expected <= weapons.keys() and sources.keys() <= lockers.keys()):
        return False
    try:
        # Reuse the references from the initial scan. A locker can also
        # offer non-weapons. Its pistol links can have bDropOnDeath cleared.
        for name, destinations in sources.items():
            index, ptr = lockers[name]
            _check(s._object(index) == ptr and s._uint(ptr+0x20) == index
                   and s._uint(ptr+0x34) == weapons[_PISTOLS].cls
                   and objects.path(s, ptr).casefold() == name)
            address, count, cap = s._unpack("III", ptr+_ROWS)
            _check(1 <= count <= cap <= 128 and address >= 65536 and address % 4 == 0)
            if dumpster:
                _check(count==len(destinations) and not s._uint(ptr+0x4C)&(2|8))
            children = set()
            for i in range(count):
                child,balance,_,_,_,scale,_ = s._unpack("IIfIIfI", address+i*_STRIDE)
                if child and not balance and math.isfinite(scale) and scale > 0.:
                    children.add(child)
            _check(all(weapons[dest].ptr in children for dest in destinations))
        return True
    except (KeyError, *live._ERRORS):
        return False


def _junk_verified(s,weapons,sources):
    # StandardPile uses Nest_Items[2] -> GunsAndGear[0] -> Weapons_All.
    # Do not infer the rarity of relics or other non-weapon draws from that.
    try:
        pool = weapons[_WEAPONS+"all"]
        for name,count,row,target in ((_NEST,5,2,sources[_GEAR][1]),(_GEAR,12,0,pool.ptr)):
            index,ptr = sources[name]
            table = enemy_loot._Table.read(s,ptr,pool.cls)
            _check(table.ref.index==index and table.ref.name==name and table.header[1]==count)
            child,balance,base,att,init,scale,flags = table.row(s,row)
            _check(child==target and not balance and flags==1 and math.isfinite(base)
                   and (base>0 or att or init) and math.isfinite(scale) and scale>0)
        return True
    except (KeyError,*live._ERRORS):
        return False


class _Rollback:
    """Retire only the objects BL2 has actually unloaded. No state across sessions."""
    def __init__(self,s):
        self.s = s
        self.absent = set()
        self.failed = set()
        self.snapshot = None

    def _removed(self,index,ptr):
        s = self.s
        _check(0<=index<1200000 and 0x10000<=ptr<2**32 and ptr%4==0)
        current = s._object(index) if index<s.count else 0
        if current==ptr:
            _check(ptr not in self.absent)
            return False
        # A missing index alone is insufficient. The old address could be
        # live in another slot. Only this exceptional path reads the whole
        # object table, once per rollback, never during an ordinary poll.
        if self.snapshot is None:
            _check(0<s.count<=1200000)
            # Keep a compact byte buffer, not up to 1.2 million Python ints
            # inside the 32-bit game. Search each discarded address only once.
            self.snapshot, = s._unpack(f"{4*s.count}s",s.objects)
        _check(len(self.snapshot)==4*s.count and (index>=s.count or
               struct.unpack_from("<I",self.snapshot,4*index)[0]==current==s._object(index)))
        if current:
            _check(current>=0x10000 and current%4==0 and s._uint(current+0x20)==index)
        if ptr not in self.absent:
            value = struct.pack("<I",ptr)
            at = self.snapshot.find(value)
            while at>=0 and at%4:
                at = self.snapshot.find(value,at+1)
            _check(at<0)
            self.absent.add(ptr)
        return True

    def undo(self,label,index,ptr,action,item):
        try:
            if not self._removed(index,ptr):
                action(self.s,item)
        except standard_money._ERRORS:
            # A failed read or a live, changed row is never evidence of
            # unloading. Continue restoring unrelated rows and report failure.
            self.failed.add(label)

    @property
    def status(self):
        return _RESTART if self.failed else _STOP

    @property
    def detail(self):
        if self.failed:
            return "Bottino extra · verifica non riuscita · "+", ".join(sorted(self.failed))
        if self.absent:
            return f"Bottino extra · tabelle scaricate da BL2 {len(self.absent)}"
        return ""


def _restore_resource(s,item):
    change = item.change if isinstance(item,standard_money.Link) else item
    # Verify the parent before Link.current can read the cached row address.
    rows = s._unpack("III",change.table+0x48)
    if rows!=change.signature[1]:
        # A new list is only evidence of cleanup if the complete original
        # plan, except its storage, matches and our multiplier is already gone.
        layout,old,*rest = change.signature
        _check(old[1]==rows[1])
        moved = replace(change,address=change.address-old[0]+rows[0],signature=(layout,rows,*rest))
        _check(moved.current(s)==change.original)
        return
    if change is not item:
        item.switch(s,undo=True)
    else:
        value = change.current(s)
        if value!=change.original:
            _check(value==change.wanted)
            s._float_change(change.address,value,change.original)


def _restore_link(s,link):
    table = link.table
    table.ref.verify(s,table.cls)
    link.original.verify(s,table.cls)
    current = enemy_loot._Table.read(s,table.ref.ptr,table.cls)
    _check(current.ref==table.ref and current.header[1]==table.header[1])
    if current.row(s,link.row)[0]==link.original.ptr:
        # BL2 already put the original child back. The temporary target
        # need no longer exist, and no pointer or sibling should be touched.
        return
    _check(current==table)
    link.switch(s,undo=True)


def _restore_scale(s,change):
    pool = change.pool
    if isinstance(pool,_Pool):
        array = s._uint(pool.ptr+_ROWS)
        if array!=pool.array:
            # A rebuilt array may be accepted only as a read-only proof of
            # a complete reset. Never relocate an edit to the new storage.
            current = _inspect(s,pool.ptr,pool.cls,bool(pool.targets))
            _check(current==replace(pool,array=array)
                   and current.slot(s,change.row)[1]==change.original)
            return
    else:
        table = pool.table
        if s._unpack("III",table.ref.ptr+_ROWS)!=table.header:
            current = enemy_loot._Table.read(s,table.ref.ptr,table.cls)
            _check(current.ref==table.ref and current.header[1]==table.header[1]
                   and replace(pool,table=current).slot(s,change.row)[1]==change.original)
            return
    change.switch(s,True)


def _vendor_candidates(s,world,level):
    """Optional hints from Guard.scan's existing snapshot, never permission to edit a shop."""
    kind = "WillowVendingMachine"
    if (not world or not level or not getattr(s,"_bl2_rows",None)
            or kind not in (getattr(s,"_bl2_types",None) or {})):
        return ()
    found = []
    try:
        if (s._uint(world+0x420)!=level or s._uint(world+0x418)
                or s._class(level)!="Level" or s._object(s._uint(level+0x20))!=level):
            return ()
        name = objects.path(s,level)
        if name.startswith("Loader.") or not re.fullmatch(r"[A-Za-z0-9_]+\.TheWorld\.PersistentLevel",name):
            return ()
        prefix = name.replace(".TheWorld.",".TheWorld:")+"."+kind+"_"
        for ptr in objects.instances(s,kind):
            try:
                if (not 0x10000<=ptr<=0xFFFFFFFF or ptr%4 or s._uint(ptr+0x28)!=level
                        or s._uint(ptr+0xE0)!=world or s._uint(ptr+0xB8)&0x10):
                    continue
                path = objects.path(s,ptr)
                if (not path.startswith(prefix) or not path[len(prefix):].isdigit()
                        or any(ptr==p or path==n for p,n in found)):
                    continue
                found.append((ptr,path))
                if len(found)==64:
                    break
            except standard_money._ERRORS:
                continue
        if s._uint(world+0x420)!=level or s._uint(world+0x418):
            return ()
    except standard_money._ERRORS:
        return ()
    return tuple(found)


class GearPools:
    def __init__(self, *, fixed=False):
        self._fixed = fixed
        self._lock = threading.RLock()
        self.restore_detail = ""
        self._clear()

    def _clear(self):
        self._owner = self._folder = self._player = None
        self._guard = None
        self._vendor_candidates = ()
        self._changed = []
        self._mix = []
        self._launchers = []
        self._money = []
        self._big_cash = []
        self._ammo = []
        self._links = []
        self._original_pools = {}
        self._lockers = {}
        self._base = self._quantity = self._blue = None
        self._status = _STOP

    def _report(self, s, current=None):
        amounts, filters = coverage(self._changed)
        parts = [f"×{self._quantity} · {amounts} tabelle equipaggiamento"] if self._quantity > 1 else []
        if self._money:
            parts.append(f"Denaro 100% {len(self._money)}/3, mazzetta grande {len(self._big_cash)}/3")
            parts.append(f"Munizioni in base alle scorte {len(self._ammo)//2}/3 liste")
        elif self._blue and self._quantity > 1:
            parts.append("Risorse extra non disponibili · 0/3 liste")
        if self._blue:
            balanced = len({c.pool.index for c in self._changed if c.row in c.pool.targets})
            weapons = _weapon_pools(s, self._changed, current)
            verified = _containers_verified(s, weapons, self._lockers)
            regular = {link.table.ref.name for link in self._links if link.regular}
            families = weapons.keys() & enemy_loot.WEAPON_TABLES
            bonus = {link.table.ref.ptr for link in self._links if not link.regular
                     and link.table.ref.name not in (_GEAR,_GROUP_GEAR)}
            parts.extend((f"Altri oggetti Blu+ {filters}", f"Mix {balanced}", f"Armi {len(families)}/7",
                          f"Extra {len(bonus)}/3",
                          "Casse e armadietti ✓" if verified else "Casse e armadietti parziali"))
            if regular:
                parts.append(f"Casse e granate · {len(regular)} tabelle")
            if self._mix:
                parts.append(f"Reliquie e mod di classe · {len(self._mix)//2} tabelle, livello richiesto invariato")
            if self._launchers:
                weight = int(_WEAPON_ROWS[5][1]*self._launchers[0].wanted)
                parts.append(f"Lanciarazzi · peso {weight} in {len(self._launchers)}/4 tabelle")
            if _DUMPSTER in self._lockers:
                guns = _containers_verified(s,weapons,self._lockers,dumpster=True)
                parts.append("Armi nei cassonetti ✓" if guns else "Armi nei cassonetti parziali")
            if _NEST in self._lockers or _GEAR in self._lockers:
                guns = _junk_verified(s,weapons,self._lockers)
                parts.append("Armi nei mucchi ✓" if guns else "Armi nei mucchi parziali")
            if current and any(p.low and not _weapons(p.name) for p in current.values()):
                parts.insert(0,"Filtro parziale")
        else:
            parts.append("Blu+ spento")
        self._status = " · ".join(parts)
        return self._status

    @property
    def active(self):
        return bool(self._owner)

    def _apply_links(self,s,links,player):
        # All original scale changes have already been applied. Validate the
        # zero-weight rows again before replacing their fallback destinations.
        updated = {}
        self._original_pools = {c.pool.ptr:c.pool for c in self._changed}
        for link in links:
            link.switch(s,owned=self._links,player=player)
            if link.regular:
                ptr = link.table.ref.ptr
                pool = self._original_pools[ptr]
                children = updated.setdefault(ptr,list(pool.children))
                _,base,att,init,_ = children[link.row]
                children[link.row] = (link.target.ptr,base,att,init,"04_rare")
        # Later verification sees the blue child even on a formerly white
        # row. Keep the original table snapshot separately for rollback.
        pools = {p:replace(self._original_pools[p],children=tuple(rows)) for p,rows in updated.items()}
        for pool in pools.values():
            _check(not pool.validate_children(s,applied=True).low)
        self._changed = [replace(c,pool=pools[c.pool.ptr]) if c.pool.ptr in pools else c
                         for c in self._changed]

    def _verify_links(self,s):
        cash = {link.change.table:link for link in self._big_cash}
        for change in self._money:
            link = cash.get(change.table)
            if link:
                _check(link.change==change and link.allowed(self._guard))
                link.verify(s)
            else:
                _check(change.allowed(self._guard) and change.current(s)==change.wanted)
        for change in self._ammo:
            _check(change.allowed(self._guard) and change.current(s)==change.wanted)
        for link in self._links:
            _check(link.table.ref.ptr not in self._guard.blocked and link.current(s)==link.target.ptr)
        for change in self._mix:
            # Link.current already verifies the redirected relic row at its new weight.
            if change.row==3:
                _check(change.pool.slot(s,3)[1]==change.wanted)
        for change in self._launchers:
            change.pool.verify(s,self._guard,change.wanted)

    def _apply_scales(self,s,changes,player,owned):
        for change in changes:
            _check(change.allowed(self._guard) and change.current(s)==change.original)
            _check(live.authority(s)==player and s._uint(player[2]+0x420)==self._guard.level)
            try:
                s._float_change(change.address,change.original,change.wanted)
            except live._FloatUnconfirmed:
                owned.append(change)
                raise
            owned.append(change)

    def _apply_money(self,s,changes,player,*,ammo=(),big=()):
        # Switch money only after updating the list's original probability.
        # No shared resource pool or currency attribute is modified.
        self._apply_scales(s,changes,player,self._money)
        self._apply_scales(s,ammo,player,self._ammo)
        for link in big:
            _check(link.change in self._money and link.allowed(self._guard)
                   and s._uint(player[2]+0x420)==self._guard.level)
            link.switch(s,player=player,owned=self._big_cash)

    def _restore_money(self,s,rollback=None):
        rollback = rollback or _Rollback(s)
        for items,label in ((self._big_cash,"mazzette"),(self._ammo,"munizioni"),(self._money,"denaro")):
            for item in reversed(items):
                change = item.change if isinstance(item,standard_money.Link) else item
                # Both resource planners record the list first in their immutable references.
                ptr,index,_ = change.signature[-1][0]
                rollback.undo(label,index,ptr,_restore_resource,item)
        return rollback.status

    def start(self, steam, quantity, blue):
        with self._lock:
            if self.active:
                return self.tick(steam)
            self.restore_detail = ""
            if (not steam.get("pid") or not steam.get("folder") or steam.get("status") != "running"
                    or steam.get("build") != "9218157"):
                return "Carica una partita Steam in singolo o come host."
            try:
                with live._session(steam["folder"]) as s:
                    _check(s.pid == steam["pid"])
                    owner, player = _process(s), live.authority(s)
                    lockers = {}
                    guard = mission_loot.Guard.scan(s,player[2])
                    vendors = _vendor_candidates(s,player[2],guard.level) if blue else ()
                    changes = plan(s, quantity, blue, lockers,guard)
                    launchers = _launcher_changes(s,lockers,guard,fixed=self._fixed) if blue else ()
                    # The verified enemy lists also feed the per-kill resource
                    # multiplier, even if no gear selector needs an edit.
                    money = standard_money.plan(s,guard) if quantity>1 and blue else ()
                    ammo = standard_ammo.plan(s,guard,money)
                    big = standard_money.plan_big(s,guard,money)
                    filtered = {c.pool.ptr:c.pool for c in changes if c.row in c.pool.low
                                and c.wanted==0. and not _weapons(c.pool.name)}
                    links = enemy_loot.plan(s,_layout(s),guard) if blue and changes else ()
                    mix = ()
                    if blue and filtered:
                        links += loot_filter.plan(s,_layout(s),guard,filtered)
                        mix,extra = _accessories(s,_layout(s),lockers,filtered,guard)
                        links += extra
                    _check(live.authority(s) == player)
                    count = live.party_size(s,player)
                    target = live.group_multiplier(quantity,count,fixed=self._fixed)
                if not changes and not money and not launchers:
                    return "Nessuna tabella compatibile. Bottino invariato."
                with live._session(steam["folder"], change=True) as s:
                    _check(owner == _process(s) and player == live.authority(s)
                           and live.party_size(s,player) == count)
                    cls = _layout(s)
                    if launchers:
                        enemy_loot._layout(s,cls)
                    _check(guard.verify(s,player[2]) is guard)
                    self._guard = guard
                    self._folder, self._owner, self._player = steam["folder"],owner,player
                    self._base,self._quantity = quantity,target
                    self._blue, self._lockers = blue, lockers
                    checked = set()
                    for change in changes:
                        if change.row == -1:
                            change = replace(change,wanted=float(target))
                        if change.pool.ptr not in checked:
                            change.pool.validate_children(s)
                            checked.add(change.pool.ptr)
                        change.switch(s, owned=self._changed, player=player)
                    for change in mix:
                        change.switch(s,owned=self._mix,player=player)
                    for change in launchers:
                        change.pool.verify(s,guard,change.original)
                        _check(s._uint(player[2]+0x420)==guard.level)
                        change.switch(s,owned=self._launchers,player=player)
                    if links:
                        enemy_loot._layout(s,_layout(s))
                        self._apply_links(s,links,player)
                    if money:
                        self._apply_money(s,money,player,ammo=ammo,big=big)
                    self._verify_links(s)
                    _check(live.authority(s) == player and live.party_size(s,player) == count)
                    report = self._report(s)
                self._vendor_candidates = vendors
                return report
            except (KeyError, *live._ERRORS) as exc:
                if self.active and self.stop() == _RESTART:
                    return _RESTART
                return str(exc) if isinstance(exc, PatchError) else "Tabelle non disponibili. Riprova in partita."

    def _resize(self, count, target):
        """Only resize owned, fixed-quantity selectors. Keep their unmodified baseline."""
        with live._session(self._folder,change=True) as s:
            _check(self._owner == _process(s) and self._player == live.authority(s)
                   and live.party_size(s,self._player) == count)
            _layout(s)
            _check(self._guard.verify(s,self._player[2]) is self._guard)
            self._verify_links(s)
            for index,old in enumerate(self._changed):
                if old.row != -1:
                    continue
                old.pool.validate_children(s,applied=True)
                _check(live.party_size(s,self._player) == count)
                updated = replace(old,wanted=float(target))
                completed = []
                try:
                    replace(updated,original=old.wanted).switch(s,owned=completed,player=self._player)
                finally:
                    # Including a completed write whose readback failed. stop()
                    # must compare each row with its own last written value.
                    if completed:
                        self._changed[index] = updated
            _check(self._player == live.authority(s) and live.party_size(s,self._player) == count
                   and all(c.pool.slot(s,c.row)[1] == c.wanted for c in self._changed))
            self._quantity = target
            return self._report(s)

    def _travel_started(self,steam):
        # A countdown can start between Engine._check_zone and this module's
        # poll. Leave the grant to the coordinator's bounded travel check;
        # do not race level unloading by opening a writer in the failed poll.
        if not self._fixed or not self._guard or not self._guard.level:
            return False
        if (steam.get("role") not in ("host","solo","waiting") or steam.get("pid")!=self._owner[0]
                or steam.get("folder")!=self._folder or steam.get("status")!="running"
                or steam.get("build")!="9218157"):
            return False
        try:
            with live._session(self._folder) as s:
                pc,_,world = self._player
                _check(_process(s)==self._owner and s._uint(pc+0xE0)==world
                       and s._uint(world+0x370)&255 in (0,2))
                game = s._uint(world+0x398)
                for ptr,kind in ((pc,"WillowPlayerController"),(world,"WorldInfo"),(game,"WillowCoopGameInfo")):
                    _check(ptr and s._object(s._uint(ptr+0x20))==ptr and s._class(ptr)==kind)
                _check(s._uint(game+0xE0)==world)
                return bool(s._uint(world+0x418) or s._uint(world+0x420)!=self._guard.level
                            or s._uint(game+0x48C) or s._uint(game+0x490))
        except standard_money._ERRORS:
            return False

    def tick(self, steam):
        with self._lock:
            if not self.active:
                return _STOP
            try:
                _check(steam.get("pid") == self._owner[0] and steam.get("folder") == self._folder
                       and steam.get("status") == "running" and steam.get("build") == "9218157")
                with live._session(self._folder) as s:
                    _check(self._owner == _process(s) and self._player == live.authority(s))
                    if self._fixed:
                        _check(s._uint(self._player[2]+0x420)==self._guard.level)
                    pools = {c.pool.ptr:c.pool for c in self._changed}
                    verified = self._guard.verify(s,self._player[2])
                    _check(not self._fixed or verified is self._guard)
                    if verified is not self._guard:
                        self._vendor_candidates = ()
                    self._guard = verified
                    _check(self._guard.blocked.isdisjoint(pools))
                    self._verify_links(s)
                    current = {ptr:pool.validate_children(s, applied=True) for ptr,pool in pools.items()}
                    _check(all(c.pool.slot(s,c.row)[1] == c.wanted for c in self._changed))
                    _check(self._player == live.authority(s))
                    count = live.party_size(s,self._player)
                    target = live.group_multiplier(self._base,count,fixed=self._fixed)
                    if target == self._quantity or not any(c.row == -1 for c in self._changed):
                        # The enemy drop hook also consumes this multiplier in
                        # resource-only sessions with no owned gear rows.
                        self._quantity = target
                        return self._report(s, current)
                return self._resize(count,target)
            except (KeyError, *live._ERRORS):
                self._vendor_candidates = ()
                if self._travel_started(steam):
                    return "Caricamento della mappa · Bottino in attesa di verifica."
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
                    rollback = _Rollback(s)
                    self._restore_money(s,rollback)
                    for link in reversed(self._links):
                        ref = link.table.ref
                        rollback.undo("collegamenti",ref.index,ref.ptr,_restore_link,link)
                    for change in reversed(self._mix+self._launchers):
                        ref = change.pool.table.ref
                        rollback.undo("pesi",ref.index,ref.ptr,_restore_scale,change)
                    for change in reversed(self._changed):
                        if change.pool.ptr in self._original_pools:
                            change = replace(change,pool=self._original_pools[change.pool.ptr])
                        rollback.undo("equipaggiamento",change.pool.index,change.pool.ptr,_restore_scale,change)
                    self.restore_detail = rollback.detail
                    return rollback.status
            except standard_money._ERRORS:
                self.restore_detail = "Bottino extra · sessione o struttura non verificabile"
                return _RESTART
            finally:
                self._clear()
