"""Read-only reward policy for the fixed server preset.

Only scalar observations survive a call. Choosing a loaded pool here never
spawns an item, loads a package, writes a table or retries a native operation.
"""
from math import isfinite
from random import choice, random
from typing import NamedTuple

import loot_catalog
import mob_observer


_ERRORS = (ValueError,TypeError,AttributeError,RuntimeError,LookupError,ReferenceError,OverflowError)
_KINDS = ("WillowWeapon","WillowShield","WillowGrenadeMod","WillowClassMod","WillowArtifact")
_FAMILIES = ("pistol","rifle","smg","shotgun","sniper","launcher")
_WEAPONS = (("Pistols",100.),("AssaultRifles",80.),("SMG",80.),("Shotguns",80.),
            ("SniperRifles",55.),("Launchers",20.))
_WEAPON_ROOT = "gd_itempools.weaponpools.pool_weapons_all_"
_RARITIES = ("white","green","blue","purple","etech","orange","pearl","seraph","unknown")
_CATALOG = {entry.path.casefold():entry for entry in loot_catalog.SPECIALS}
_ORANGE_KINDS = {row.path:row.kind for row in loot_catalog.POOLS
                 if row.tier=="legendary" and row.source=="base"}
_ORANGE = tuple(_ORANGE_KINDS)
_ETECH = "GD_Itempools.WeaponPools.Pool_Weapons_All_05_VeryRare_Alien"
_PEARL = "GD_Gladiolus_Itempools.WeaponPools.Pool_Weapons_All_07_LegendaryPlusPearl"
_ARENAS = ("thresherraid_p","sandwormlair_p")
_RANKS = {"badassenemygunsandgear":"badass","badassenemyweightedshotgun":"badass",
          "superbadassenemygunsandgear":"super","ultimatebadassenemygunsandgear":"super"}


def _path(obj):
    if obj is None:
        return ""
    try:
        name = obj._path_name()
        if type(name) is str and 0<len(name)<=240:
            return name.casefold()
    except _ERRORS:
        pass
    return ""


def _map(pc):
    try:
        world = pc.WorldInfo
        zone,_,level = _path(world.CommittedPersistentLevel).partition(".")
        if not len(world.PreparingLevelNames) and level in ("theworld:persistentlevel","theworld.persistentlevel"):
            return zone
    except _ERRORS:
        pass
    return ""


def is_raid(pawn,boss):
    """Never promote a mob just because its name or level looks like a raid."""
    if boss is not True:
        return False
    try:
        if pawn.Class.Name!="WillowAIPawn":
            return False
        # Only dedicated arenas. Multi-encounter zones require an explicit flag.
        if _map(pawn) in _ARENAS:
            return True
        return getattr(pawn,"bIsRaidBoss",None) is True
    except _ERRORS:
        return False


def enemy_kind(pawn):
    """Classification only. The kill observer independently verifies hostility."""
    try:
        if pawn.Class.Name!="WillowAIPawn":
            return "unknown"
        try:
            boss = pawn.IsBoss() is True
        except _ERRORS:
            boss = False
        if boss or getattr(getattr(pawn.WorldInfo,"GRI",None),"BossPawn",None)==pawn:
            return "raid" if is_raid(pawn,True) else "boss"
        balance = pawn.BalanceDefinitionState.BalanceDefinition
        if balance.Class.Name!="AIPawnBalanceDefinition":
            return "unknown"
        if _path(balance) in mob_observer._COMMON and not balance.Champion:
            return "common"
        if type(balance.Champion) in (bool,int) and balance.Champion==1:
            tables = balance.DefaultItemPoolIncludedLists
            if len(tables)==1 and tables[0].Class.Name=="ItemPoolListDefinition":
                parent,_,name = _path(tables[0]).rpartition(".")
                if parent in ("gd_itempools.listdefs","gd_anemone_itempools.listdefs"):
                    return _RANKS.get(name,"unknown")
    except _ERRORS:
        pass
    return "unknown"


def _level(player):
    try:
        value = player.Pawn.GetGameStageForSpawnedInventory()
        if type(value) is int and 1<=value<=100:
            return value
    except _ERRORS:
        pass


def _party_level(pc):
    try:
        world = pc.WorldInfo
        if world.NetMode==0:
            return _level(pc)
        if world.NetMode!=2 or len(world.GRI.PRIArray)>5:
            return
        values = []
        for pri in world.GRI.PRIArray:
            if (pri is None or pri==pc.PlayerReplicationInfo or pri.bDeleteMe or pri.bIsInactive
                    or pri.bIsSpectator or pri.bOnlySpectator or pri.bBot or pri.bFromPreviousLevel
                    or not pri.bSaveGameLoaded or pri.Team is None or pri.Team.TeamIndex!=0):
                continue
            guest = pri.Owner
            if (guest is None or guest.bDeleteMe or guest.WorldInfo!=world
                    or guest.PlayerReplicationInfo!=pri or guest.Pawn is None
                    or guest.Pawn.bDeleteMe or guest.Pawn.WorldInfo!=world):
                continue
            value = _level(guest)
            if value:
                values.append(value)
        if values:
            values.sort()
            n = len(values)
            return (values[(n-1)//2]+values[n//2])/2
    except _ERRORS:
        pass


def _valid(value):
    return type(value) in (int,float) and 0<value<=1e15 and isfinite(value)


def strength(pawn,pc,stage,health,baseline):
    """Effective maximum health vs the caller's same-stage common HP median."""
    if not (_valid(health) and _valid(baseline) and type(stage) is int and 1<=stage<=100):
        return 0.
    shield = 0.
    try:
        getter = getattr(pawn,"GetMaxShieldStrength",None)
        value = getter() if callable(getter) else pawn.ShieldResourcePool.MaxValue
        # An unreadable pool or a sentinel cannot turn a weak mob into a boss.
        if _valid(value) and value<=health*10:
            shield = min(value,health)
    except _ERRORS:
        pass
    # Preserve the established HP floors. Modest level differences can raise
    # the score by at most 15%, regardless of the idle host's own progression.
    players = _party_level(pc)
    extra = min(3,max(0,stage-players)) if players else 0
    return min(100.,(health+shield)/baseline*(1+.05*extra))


def plan(ratio,boss,raid,dry):
    """Select a finite number of independent bonus slots once per death."""
    if boss is True and raid is True:
        slots,chance = 3,.50
    elif not _valid(ratio) or ratio<1.5:
        return ()
    elif ratio<2:
        return ("blue",) if random()<.30 else ()
    elif ratio<3:
        slots,chance = 0,0.
    elif ratio<5:
        slots,chance = 1,0.
    elif ratio<10:
        slots,chance = 2,0.
    elif ratio<20:
        slots,chance = 2,.15
    else:
        slots,chance = 3,.30
    # After 15 resistant kills without a confirmed orange roll add 1 point
    # per qualifying kill, capped at 15 points. No guarantee of pool availability.
    if type(dry) is int:
        chance += min(15,max(0,dry-14))*.01
    result = ("purple",)*slots if slots else ("blue",)
    return result+("legendary",) if chance and random()<chance else result


def _active(row):
    p = row.Probability
    return (row.bDropOnDeath is True and p.BaseValueAttribute is None
            and p.InitializationDefinition is None and _valid(p.BaseValueConstant)
            and _valid(p.BaseValueScaleConstant))


def _allowed(pool,blocked):
    return (pool is not None and pool.Class.Name=="ItemPoolDefinition" and pool._get_address()
            and pool._get_address() not in blocked and pool.bAutoReadyItems is False
            and pool.bShopsHaveInfiniteQuantity is False)


def _families(weapons,blocked):
    """Same six known weapon rows as gear_pools. No unverified rerouting."""
    path = _path(weapons)
    if (not path.startswith(_WEAPON_ROOT) or path[len(_WEAPON_ROOT):] not in
            ("04_rare","05_veryrare","06_legendary") or len(weapons.BalancedItems)!=6):
        return
    options = {}
    for row,(suffix,weight),family in zip(weapons.BalancedItems,_WEAPONS,_FAMILIES):
        child = row.ItmPoolDefinition
        if (row.InvBalanceDefinition is not None or not _active(row)
                or row.Probability.BaseValueConstant!=weight or not _allowed(child,blocked)
                or _path(child)!=path.replace("_all_","_"+suffix.casefold()+"_")):
            return
        options[family] = child
    return options


class Details(NamedTuple):
    rarity: str = "unknown"
    family: str = "other"
    maker: str = ""
    element: str = ""


def _family(path):
    prefix = path.partition(".")[0]
    for key,family in (("pistol","pistol"),("assaultrifle","rifle"),("smg","smg"),
                       ("shotgun","shotgun"),("sniperrifles","sniper"),("launchers","launcher")):
        if prefix=="gd_weap_"+key:
            return family
    if path in _CATALOG:
        return {"pistol":"pistol","assaultrifle":"rifle","assaultrifles":"rifle","smg":"smg",
                "smgs":"smg","shotgun":"shotgun","shotguns":"shotgun","sniper":"sniper",
                "sniperrifles":"sniper","launchers":"launcher","rpg":"launcher",
                "launcher":"launcher"}.get(path.split(".")[1],"other")
    return "other"


def _rarity(item,path):
    # Raw numeric ranks vary between item classes. Only trust explicit
    # rarity names, known final weapon balances and unambiguous tier suffixes.
    names = {"common":"white","uncommon":"green","rare":"blue","veryrare":"purple",
             "legendary":"orange","pearlescent":"pearl","alien":"etech","e-tech":"etech"}
    value = getattr(item,"RarityLevel",None)
    label = getattr(value,"name",value)
    if type(label) is str:
        name = label.casefold().removeprefix("rarity_")
        if name in _RARITIES:
            return name
        if name in names:
            return names[name]
    special = _CATALOG.get(path)
    if special and special.kind=="weapon" and item.Class.Name=="WillowWeapon":
        tier = names.get(special.tier,special.tier)
        return tier if tier in _RARITIES else "unknown"
    if item.Class.Name=="WillowWeapon" and path.startswith("gd_weap_"):
        if path.endswith("_veryrare_alien"):
            return "etech"
        return names.get(path.rsplit("_",1)[-1],"unknown")
    return "unknown"


class History:
    """No retained item/controller references, no new scans or loot mutations."""
    def __init__(self):
        self.totals = dict.fromkeys(("rarity_"+key for key in _RARITIES),0)
        self.totals.update(dict.fromkeys(("weapon_"+key for key in (*_FAMILIES,"other")),0))
        self.dry = self.misses = self.run = 0
        self.last = None
        self._recent = {}
        self._previous = Details()
        self._repeat = False

    def begin(self,ratio,boss):
        if _valid(ratio) and ratio>=2:
            self.dry = min(self.dry+1,30)

    @staticmethod
    def describe(item):
        try:
            data = item.DefinitionData
            path = _path(data.BalanceDefinition)
            rarity = _rarity(item,path)
            if item.Class.Name!="WillowWeapon":
                return Details(rarity)
            return Details(rarity,_family(path),_path(getattr(data,"Manufacturer",None)),
                           _path(getattr(data,"ElementalPartDefinition",None)))
        except _ERRORS:
            return Details()

    def record(self,kind,launcher,metadata):
        """Called only after an independent, checked DropFrom succeeds."""
        self.totals["rarity_"+metadata.rarity] += 1
        if metadata.rarity=="orange":
            self.dry = 0
        self.run = self.run+1 if self.last==kind else 1
        self.last = kind
        if kind!="WillowWeapon":
            return
        family = "launcher" if launcher else metadata.family
        self.totals["weapon_"+family] += 1
        self.misses = 0 if family=="launcher" else min(self.misses+1,10)
        previous = self._previous
        self._repeat = bool((metadata.maker and previous.maker==metadata.maker)
                            or (metadata.element and previous.element==metadata.element))
        self._previous = metadata
        self._recent[family] = metadata

    def _prefer_weapon(self,weapons,blocked):
        if self.misses<5 and not self._repeat:
            return
        options = _families(weapons,blocked)
        if not options:
            return
        if self.misses>=10 or self.misses>=5 and random()<(self.misses-4)/6:
            return options["launcher"]
        if self._repeat:
            old = self._previous
            # Use the last observed maker/element per family as a soft hint.
            # BL2 retains the actual part roll. Never discard an undesired item.
            choices = [pool for family,pool in options.items() if family!=old.family
                       and (family not in self._recent
                            or not (old.maker and old.maker==self._recent[family].maker
                                    or old.element and old.element==self._recent[family].element))]
            if choices:
                return choice(choices)

    def prefer(self,pool,children,blocked,stage):
        # The caller already matched the exact five stock child paths.
        try:
            if (type(stage) is not int or not 12<=stage<=100 or len(children)!=5
                    or len(pool.BalancedItems)!=5 or not _allowed(pool,blocked)):
                return pool
            if self.run<2 and self.misses<5 and not self._repeat:
                return pool
            rows = pool.BalancedItems
            if _active(rows[0]) and _allowed(children[0],blocked):
                pick = self._prefer_weapon(children[0],blocked)
                if pick is not None:
                    return pick
            if self.run>=2:
                choices = [child for kind,child,row in zip(_KINDS,children,rows)
                           if kind!=self.last and _allowed(child,blocked) and _active(row)]
                if choices:
                    return choice(choices)
        except _ERRORS:
            pass
        return pool


def _expansion_balance(path,entry,stage,play,zone):
    """Opt in only on an existing eligible branch, never a standalone DLC roll."""
    if entry.tier=="pearlescent":
        return play==2 and stage>=(61 if path.startswith("gd_lobelia_") else 50)
    if entry.tier=="seraph":
        return (play==2 and stage>=50 and zone and
                any(zone.startswith(pack+"_") and path.startswith("gd_"+pack+"_")
                    for pack in ("orchid","iris","sage","aster")))
    return False


def _special_child(path,root):
    if root==_PEARL and path in (_ORANGE[0].casefold(),_PEARL.casefold().replace("legendarypluspearl","pearlescent")):
        return True
    label = root.casefold()
    return any(path==label.replace("_all_","_"+suffix.casefold()+"_") and path!=label
               for suffix,_ in _WEAPONS)


def _matches(entry,kind,root):
    if entry is None or entry.kind!=_ORANGE_KINDS.get(root,"weapon"):
        return False
    return kind==entry.cls or (entry.cls=="InventoryBalanceDefinition" and kind=="ItemBalanceDefinition")


def _checked(pool,root,stage,play,zone,blocked,budget,depth=0):
    """Bounded structural validation of already resident tier-specific selectors."""
    if depth>2 or not _allowed(pool,blocked):
        return False
    rows = pool.BalancedItems
    if not 1<=len(rows)<=budget[0]:
        return False
    budget[0] -= len(rows)
    for row in rows:
        balance,child = row.InvBalanceDefinition,row.ItmPoolDefinition
        if ((balance is None)==(child is None) or row.bDropOnDeath is not True
                or not _valid(row.Probability.BaseValueScaleConstant)):
            return False
        if child is not None:
            if (not _special_child(_path(child),root)
                    or not _checked(child,root,stage,play,zone,blocked,budget,depth+1)):
                return False
            continue
        if not balance._get_address() or balance._get_address() in blocked:
            return False
        path = _path(balance)
        if not path or any(key in path for key in ("mission","quest","objective","reward","_plot")):
            return False
        if root==_ETECH:
            if (balance.Class.Name!="WeaponBalanceDefinition" or _family(path)=="other"
                    or not path.startswith("gd_weap_")
                    or not (path.endswith("_veryrare_alien") or ".a_weapons_alien." in path)):
                return False
            continue
        entry = _CATALOG.get(path)
        if not _matches(entry,balance.Class.Name,root):
            return False
        if ((entry.tier!="legendary" or entry.source=="dlc")
                and not _expansion_balance(path,entry,stage,play,zone)):
            return False
    return True


def special_pool(sdk,tier,stage,blocked,pc,history):
    """Prefer an E-tech alternative or a validated special selector if present."""
    if type(stage) is not int or not 1<=stage<=100 or tier not in ("purple","legendary"):
        return
    if tier=="purple" and (stage<12 or history.misses>=5 or random()>=.12):
        return
    try:
        zone = _map(pc)
        if not zone:
            return
        play = pc.GetCurrentPlaythrough()
        if type(play) is not int or play not in (0,1,2):
            return
    except _ERRORS:
        return
    if tier=="purple":
        names = (_ETECH,)
    else:
        first = choice(_ORANGE)
        names = (first,*(name for name in _ORANGE if name!=first))
        if play==2 and stage>=50 and random()<.20:
            names = (_PEARL,*names)
    # A single aggregate cap applies even if several loaded candidates are
    # malformed. No map-wide enumeration or mutation and no draw here.
    budget = [72]
    for name in names:
        try:
            pool = sdk.find_object("WillowGame.ItemPoolDefinition",name)
            if (_path(pool)==name.casefold() and
                    _checked(pool,name,stage,play,zone,blocked,budget)):
                return pool
        except _ERRORS:
            continue
    return None
