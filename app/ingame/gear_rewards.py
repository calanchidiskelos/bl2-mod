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
# The five enemy selector rows on the supported build use named weighting
# initializers, not constant probabilities. Do not treat arbitrary formulas
# or a nonzero scale on a disabled selector as permission to route a roll.
_GEAR_ROWS = ((0.,"1_common",1.), (0.,"1_common",.45), (0.,"2_uncommon",3.5),
              (1.,"2_uncommon",2.5), (1.,"2_uncommon",2.))
_RARITIES = ("white","green","blue","purple","etech","orange","pearl","seraph","unknown")
_COLORS = {"common":"white","uncommon":"green","rare":"blue","veryrare":"purple",
           "legendary":"orange","pearlescent":"pearl","alien":"etech","e-tech":"etech"}
_CATALOG_KINDS = dict(zip(_KINDS,("weapon","shield","grenade","classmod","relic")))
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


def _gear_row(row,index):
    if _active(row):
        return True
    base,weight,scale = _GEAR_ROWS[index]
    p = row.Probability
    init = p.InitializationDefinition
    return (row.bDropOnDeath is True and p.BaseValueAttribute is None and init is not None
            and init.Class.Name=="AttributeInitializationDefinition"
            and _path(init)=="gd_balance.weighting.weight_"+weight
            and p.BaseValueConstant==base and abs(p.BaseValueScaleConstant-scale)<1e-6)


def _allowed(pool,blocked):
    return (pool is not None and pool.Class.Name=="ItemPoolDefinition" and pool._get_address()
            and pool._get_address() not in blocked and pool.bAutoReadyItems is False
            and pool.bShopsHaveInfiniteQuantity is False)


def _families(weapons,blocked):
    """Same six known weapon rows as gear_pools. No unverified rerouting."""
    path = _path(weapons)
    if (not _allowed(weapons,blocked) or not path.startswith(_WEAPON_ROOT)
            or path[len(_WEAPON_ROOT):] not in ("04_rare","05_veryrare","06_legendary","05_veryrare_alien")
            or len(weapons.BalancedItems)!=6):
        return
    options = {}
    for row,(suffix,weight),family in zip(weapons.BalancedItems,_WEAPONS,_FAMILIES):
        child = row.ItmPoolDefinition
        if (row.InvBalanceDefinition is not None or not _active(row)
                or row.Probability.BaseValueConstant!=weight or not _allowed(child,())
                or _path(child)!=path.replace("_all_","_"+suffix.casefold()+"_")):
            return
        if child._get_address() not in blocked:
            options[family] = child
    return options


def reserved_blue(pool,children,blocked):
    """Only diagnose an exhausted, verified rare table. Never bypass the guard."""
    try:
        # _boss_table has already checked all five child identities. A missing
        # row, a disabled weapon draw or an unknown family is inconclusive.
        if not blocked or not _allowed(pool,blocked) or len(children)!=5:
            return False
        if not all(child._get_address() and child._get_address() in blocked for child in children[1:]):
            return False
        weapons = children[0]
        if weapons._get_address() and weapons._get_address() in blocked:
            return True
        # _families returns None for an invalid layout and {} only when all
        # six known, active families are reserved by mission references.
        return _gear_row(pool.BalancedItems[0],0) and _families(weapons,blocked)=={}
    except _ERRORS:
        return False


def _launcher(pool,blocked):
    """A directed launcher roll must end in an ordinary, resident BL2 balance."""
    if not _allowed(pool,blocked):
        return
    tier = _path(pool).partition(".pool_weapons_launchers_")[2]
    suffix = {"04_rare":"3_rare","05_veryrare":"4_veryrare",
              "05_veryrare_alien":"5_alien"}.get(tier)
    if not suffix:
        return
    makers = {"bandit","tediore","vladof","maliwan"}
    if suffix!="5_alien":
        makers.add("torgue")
    allowed = {"gd_weap_launchers.a_weapons.rl_"+maker+"_"+suffix for maker in makers}
    if len(pool.BalancedItems)!=len(allowed):
        return
    for row in pool.BalancedItems:
        balance = row.InvBalanceDefinition
        path = _path(balance)
        if (row.ItmPoolDefinition is not None or not _gear_row(row,0) or balance is None
                or balance.Class.Name!="WeaponBalanceDefinition" or not balance._get_address()
                or balance._get_address() in blocked or path not in allowed):
            return
        allowed.remove(path)
    return pool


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
    # Inspect the final inventory, never the tier requested from the pool.
    # A VeryRare selector can produce a Rare relic, for example.
    value = getattr(item,"RarityLevel",None)
    label = getattr(value,"name",value)
    if type(label) is str:
        name = label.casefold().removeprefix("rarity_")
        if name in _RARITIES:
            return name
        if name in _COLORS:
            return _COLORS[name]
    kind = item.Class.Name
    special = _CATALOG.get(path)
    if special and special.kind==_CATALOG_KINDS.get(kind):
        tier = _COLORS.get(special.tier,special.tier)
        return tier if tier in _RARITIES else "unknown"
    suffix = path.rsplit("_",1)[-1]
    if kind=="WillowWeapon" and path.startswith("gd_weap_"):
        if path.endswith(("_veryrare_alien","_5_alien")) or ".a_weapons_alien." in path:
            return "etech"
        return _COLORS.get(suffix,"unknown")
    prefix = {"WillowGrenadeMod":"gd_grenademods.a_item.gm_",
              "WillowArtifact":"gd_artifacts.a_item.a_",
              "WillowShield":"gd_shields.a_item.",
              "WillowClassMod":"gd_classmods.a_item."}.get(kind)
    if prefix and path.startswith(prefix) and suffix in ("common","uncommon","rare","veryrare","legendary"):
        return _COLORS[suffix]
    return "unknown"


class History:
    """No retained item/controller references, no new scans or loot mutations."""
    def __init__(self):
        self.totals = dict.fromkeys(("rarity_"+key for key in _RARITIES),0)
        self.totals.update(dict.fromkeys(("weapon_"+key for key in (*_FAMILIES,"other")),0))
        self.dry = self.misses = self.run = 0
        self.no_weapon = self.no_launcher = 0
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
        self.no_launcher = min(self.no_launcher+1,10)
        if kind!="WillowWeapon":
            self.no_weapon = min(self.no_weapon+1,2)
            return
        self.no_weapon = 0
        family = "launcher" if launcher else metadata.family
        self.totals["weapon_"+family] += 1
        self.misses = 0 if family=="launcher" else min(self.misses+1,10)
        if family=="launcher":
            self.no_launcher = 0
        previous = self._previous
        self._repeat = bool((metadata.maker and previous.maker==metadata.maker)
                            or (metadata.element and previous.element==metadata.element))
        self._previous = metadata
        self._recent[family] = metadata

    def request(self,stage):
        """One preference per slot, based only on confirmed equipment drops."""
        if type(stage) is not int or not 12<=stage<=100:
            return
        if self.no_launcher>=10 or self.misses>=10 or self.misses>=5 and random()<(self.misses-4)/6:
            return "launcher"
        if self.no_weapon>=2:
            return "weapon"

    def _prefer_weapon(self,weapons,blocked,request):
        options = _families(weapons,blocked)
        if not options:
            return
        if request=="launcher":
            return _launcher(options.get("launcher"),blocked)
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
        if request=="weapon":
            # Prefer the native weights unless a family is reserved.
            return weapons if len(options)==6 else choice(tuple(options.values()))

    def prefer(self,pool,children,blocked,stage,*,request=None,exclude=None):
        # The caller already matched the exact five child paths. Keep indices
        # aligned even when a mission reserves some of the five branches.
        directed = bool(request)
        fallback = None
        try:
            if (len(children)!=5 or len(pool.BalancedItems)!=5 or not _allowed(pool,blocked)):
                return
            free = [i for i,child in enumerate(children)
                    if _KINDS[i]!=exclude and _allowed(child,blocked)]
            if not free:
                return
            high = type(stage) is int and 12<=stage<=100
            # A free weapon selector can still point to a reserved family.
            # In that case neither the parent nor the whole weapon branch
            # can be used as a fallback. Keep the five original row indices.
            restricted = None
            if not directed and blocked and 0 in free:
                options = _families(children[0],blocked)
                if not options or len(options)<len(_WEAPONS):
                    restricted = tuple(p for family,p in (options or {}).items() if high or family!="launcher")
                    if not restricted:
                        free.remove(0)
            if len(free)==5 and not directed and restricted is None:
                fallback = pool
            if request is None:
                request = self.request(stage)
            if high and (request or self._repeat) and 0 in free and _gear_row(pool.BalancedItems[0],0):
                pick = self._prefer_weapon(children[0],blocked,request)
                if pick is not None:
                    return pick
            if directed:
                return
            if fallback is not None and (not high or self.run<2):
                return fallback
            choices = [i for i in free if _gear_row(pool.BalancedItems[i],i)]
            if self.run>=2:
                choices = [i for i in choices if _KINDS[i]!=self.last] or choices
            if choices:
                selected = choice(choices)
                return choice(restricted) if selected==0 and restricted else children[selected]
        except _ERRORS:
            pass
        return fallback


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
            # Some combined tables retain All_06_Legendary as an intermediate
            # selector. Its children must match that exact parent's families.
            parent = (_ORANGE[0] if root==_PEARL and depth==1
                      and _path(pool)==_ORANGE[0].casefold() else root)
            if (not _special_child(_path(child),parent)
                    or not _checked(child,root,stage,play,zone,blocked,budget,depth+1)):
                return False
            continue
        if not balance._get_address() or balance._get_address() in blocked:
            return False
        path = _path(balance)
        if not path or any(key in path for key in ("mission","quest","objective","reward","_plot")):
            return False
        if root==_ETECH:
            family = _family(path)
            if (balance.Class.Name!="WeaponBalanceDefinition" or family=="other" or not _gear_row(row,0)
                    or not path.startswith("gd_weap_")
                    or not (path.endswith(("_veryrare_alien","_5_alien")) or ".a_weapons_alien." in path)):
                return False
            if depth:
                expected = root.replace("_All_","_"+_WEAPONS[_FAMILIES.index(family)][0]+"_")
                if _path(pool)!=expected.casefold():
                    return False
            continue
        entry = _CATALOG.get(path)
        if not _matches(entry,balance.Class.Name,root):
            return False
        if ((entry.tier!="legendary" or entry.source=="dlc")
                and not _expansion_balance(path,entry,stage,play,zone)):
            return False
    return True


def _weapon_leaf(pool,family,tier,stage,play,zone,blocked,budget,*,mixed=False):
    """Validate every leaf of the selected family, including the optional pearl child."""
    if not _allowed(pool,blocked):
        return False
    rows = pool.BalancedItems
    if not 1<=len(rows)<=min(budget[0],16) or (mixed and len(rows)<2):
        return False
    budget[0] -= len(rows)
    for i,row in enumerate(rows):
        child,balance = row.ItmPoolDefinition,row.InvBalanceDefinition
        if mixed and i==len(rows)-1:
            p = row.Probability
            if (child is None or balance is not None or row.bDropOnDeath is not True
                    or _path(child)!=_path(pool).replace("legendarypluspearl","pearl")
                    or p.BaseValueAttribute is not None or p.BaseValueConstant!=0.
                    or p.BaseValueScaleConstant!=1.
                    or p.InitializationDefinition.Class.Name!="AttributeInitializationDefinition"
                    or _path(p.InitializationDefinition)!="gd_balance.weighting.weight_0_verycommon"
                    or not _weapon_leaf(child,family,"pearlescent",stage,play,zone,blocked,budget)):
                return False
            continue
        path = _path(balance)
        entry = _CATALOG.get(path)
        if (child is not None or balance is None or not balance._get_address()
                or balance._get_address() in blocked or not _gear_row(row,0)
                or not _matches(entry,balance.Class.Name,_ORANGE[0]) or entry.tier!=tier
                or _family(path)!=family):
            return False
        if tier=="legendary":
            if not path.startswith("gd_weap_") or ".a_weapons_legendary." not in path:
                return False
        elif not _expansion_balance(path,entry,stage,play,zone):
            return False
    return True


def _gladiolus(sdk,pool,stage,play,zone,blocked,budget,pearl):
    """BL2 can redirect all six orange rows to DLC selectors even in TVHM.

    Use a resident pure family on ordinary rolls. Never change the shared
    table or pass a mixed selector to the engine on an ineligible roll.
    """
    if (not _allowed(pool,blocked) or len(pool.BalancedItems)!=6 or budget[0]<6):
        return
    budget[0] -= 6
    options = []
    for row,(suffix,weight),family in zip(pool.BalancedItems,_WEAPONS,_FAMILIES):
        child = row.ItmPoolDefinition
        path = _PEARL.replace("_All_","_"+suffix+"_")
        if (not _active(row) or row.InvBalanceDefinition is not None
                or row.Probability.BaseValueConstant!=weight or row.Probability.BaseValueScaleConstant!=1.
                or not _allowed(child,()) or _path(child)!=path.casefold()):
            return
        if child._get_address() not in blocked:
            options.append((weight,suffix,family,child))
    # Preserve the relative family weights. At most six lookups, no inventory
    # creation until a single fully verified selector has been chosen.
    while options and budget[0]:
        draw = random()*sum(opt[0] for opt in options)
        for index,(weight,suffix,family,child) in enumerate(options):
            draw -= weight
            if draw<0:
                break
        options.pop(index)
        try:
            if pearl:
                candidate = child
            else:
                name = _ORANGE[0].replace("_All_","_"+suffix+"_")
                candidate = sdk.find_object("WillowGame.ItemPoolDefinition",name)
                if _path(candidate)!=name.casefold():
                    continue
            if _weapon_leaf(candidate,family,"legendary",stage,play,zone,blocked,budget,mixed=pearl):
                return candidate
        except _ERRORS:
            continue


def special_pool(sdk,tier,stage,blocked,pc,history,*,request=None):
    """Prefer an E-tech alternative or a validated special selector if present."""
    if type(stage) is not int or not 1<=stage<=100 or tier not in ("purple","legendary"):
        return
    if tier=="purple" and (stage<12 or not request and (history.misses>=5 or random()>=.12)):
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
    pearl = False
    if tier=="purple":
        names = (_ETECH,)
    else:
        first = choice(_ORANGE)
        names = (first,*(name for name in _ORANGE if name!=first))
        if play==2 and stage>=50 and random()<.20:
            pearl = True
            names = (_PEARL,*_ORANGE)
    # A single aggregate cap applies even if several loaded candidates are
    # malformed. No map-wide enumeration or mutation and no draw here.
    budget = [72]
    for name in names:
        try:
            pool = sdk.find_object("WillowGame.ItemPoolDefinition",name)
            if _path(pool)!=name.casefold():
                continue
            if (name==_ORANGE[0] and len(pool.BalancedItems)==6
                    and _path(pool.BalancedItems[0].ItmPoolDefinition).endswith("_07_legendarypluspearl")):
                family = _gladiolus(sdk,pool,stage,play,zone,blocked,budget,pearl)
                if family is not None:
                    return family
                continue
            if name==_ETECH and request:
                if request=="launcher":
                    return history._prefer_weapon(pool,blocked,request)
                options = _families(pool,blocked)
                if not options:
                    return
                if len(options)<len(_WEAPONS):
                    # Validate only the chosen family on the normal path.
                    # Other candidates are inspected solely on a failed check.
                    first = choice(tuple(options))
                    for family in (first,*(k for k in options if k!=first)):
                        candidate = options[family]
                        if _checked(candidate,name,stage,play,zone,blocked,budget,1):
                            return candidate
                    return
            if _checked(pool,name,stage,play,zone,blocked,budget):
                return pool
        except _ERRORS:
            continue
    return None
