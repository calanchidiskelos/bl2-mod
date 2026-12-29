"""Multiply actual ordinary resource drops, keeping gear and quest items separate."""
from collections import OrderedDict, deque
from copy import copy
from math import cos, isfinite, sin
from random import choice, random
from time import monotonic, perf_counter_ns
from typing import NamedTuple

import auto_collect
import mob_observer
from solo_bl2 import group_multiplier
import standard_money as stock
from . import container_loot, gear_rewards, supply_needs
from .coop import valid_size


_ALWAYS = stock._RES+"Ammo_All_DropAlways"
_ROCKET = stock._RES+"AmmoDropAlways_RocketLauncher"
_HEAL = stock._RES+"Health_Instant"
_STICK = stock._RES+"Eridium_Stick"
_GEAR = stock._BASE+"GeneralItemPools.Pool_GunsAndGear"
_RARE = stock._BASE+"EnemyDropPools.Pool_GunsAndGear_04_Rare"
_VERY_RARE = stock._BASE+"EnemyDropPools.Pool_GunsAndGear_05_VeryRare"
_RESOURCES = frozenset((stock._MONEY,stock._BIG,stock._HEALTH,*stock._AMMO,_ALWAYS,
                        stock._RES+"Eridium_Bar",stock._RES+"Eridium_Stick"))
_AMMO_SOURCES = frozenset((*stock._AMMO,_ALWAYS))
_STOCK_FIRST = {items[0]:name for name,(_,items) in stock._LISTS.items()}
_BADASS_LISTS = {
    package+".ListDefs."+name: (tier,size)
    for package in ("GD_Itempools","GD_Anemone_ItemPools")
    for name,tier,size in (("BadassEnemyGunsAndGear",1,12),("BadassEnemyWeightedShotgun",1,12),
                           ("SuperBadassEnemyGunsAndGear",2,12),("UltimateBadassEnemyGunsAndGear",3,18))
}
# Some ordinary heavy units use a StandardEnemy list, even NoGunsOrGear.
# Match whole balance paths. Champion alone also includes NPCs and named enemies.
_HEAVY = {
    f"GD_Population_{family}.Balance.PawnBalance_{family}{variant}": stock._LIST+table
    for family,variant,table in (("Marauder","Elite","NoGunsOrGear"),("Loader","WAR","GunsAndGear"),
                                 ("Bruiser","","GunsAndGear"),("Goliath","","GunsAndGear"),
                                 ("Psycho","Armored","GunsAndGear"))
}
_CONSTRUCTOR = "GD_Population_Constructor.Balance.PawnBalance_Constructor"
_GEAR_BONUS = (.10,.15,.30,.45)
_SPECIAL = ("boss","mission","quest","unique","named","script","tutorial")
_EXCLUDED = object()


def _address(obj):
    return obj._get_address() if obj is not None else 0


def _signature(row):
    p = row.PoolProbability
    return (_address(row.ItemPool),p.BaseValueConstant,_address(p.BaseValueAttribute),
            _address(p.InitializationDefinition),p.BaseValueScaleConstant)


def _roll(row,pool,chance):
    # WrappedStruct.copy owns its storage. Never edit a borrowed array element.
    result = copy(row)
    probability = copy(row.PoolProbability)
    probability.BaseValueConstant = chance
    probability.BaseValueAttribute = None
    probability.InitializationDefinition = None
    probability.BaseValueScaleConstant = 1.
    result.PoolProbability = probability
    result.ItemPool = pool
    return result


def _eligible_actor(pawn,world):
    return pawn.Class.Name=="WillowAIPawn" and not pawn.bDeleteMe and pawn.WorldInfo==world


def _roster(pawn,pc,identity,count,base,fixed):
    """Check the current multiplier and keep identities across the native drop."""
    if _eligible_actor(pawn,pc.WorldInfo):
        return _party(pc,identity,count,base,fixed)


def _party(pc,identity,count,base,fixed):
    """A delayed resource can outlive the corpse, but never its host or party."""
    world = pc.WorldInfo
    if (world is None or world.NetMode not in (0,2) or type(count) is not int or not 2<=count<=7
            or pc.bDeleteMe or pc.Pawn is None or pc.Pawn.bDeleteMe or pc.Pawn.WorldInfo!=world
            or not world.CommittedPersistentLevel or len(world.PreparingLevelNames)
            or identity!=tuple(map(_address,(pc,pc.Pawn,world,world.CommittedPersistentLevel)))):
        return None
    if world.NetMode==0:
        return frozenset() if count==base else None
    players = world.GRI.PRIArray
    size = len(players)
    if ((size!=1 and not valid_size(pc,size)) or group_multiplier(base,size,fixed=fixed)!=count
            or pc.PlayerReplicationInfo not in players):
        return None
    roster = frozenset(_address(p) for p in players)
    return roster if len(roster)==size and 0 not in roster else None


def _hostile_balance(pawn,pc,blocked):
    """Explicit exclusions veto a standard list. Missing metadata cannot promote it."""
    try:
        if (getattr(pawn,"MissionObjectiveToUpdateOnDeath",None) is not None
                or getattr(pawn,"MissionDirectives",None) is not None):
            return _EXCLUDED
        balance = getattr(getattr(pawn,"BalanceDefinitionState",None),"BalanceDefinition",None)
        if balance is not None:
            if _address(balance) in blocked:
                return _EXCLUDED
            name = balance._path_name().rsplit(".",1)[-1].casefold()
            if any(word in name for word in _SPECIAL):
                return _EXCLUDED
            tables = getattr(balance,"DefaultItemPoolIncludedLists",())
            if len(tables)>64 or any(_address(t) in blocked for t in tables):
                return _EXCLUDED
        hostile = pawn.IsEnemy(pc.Pawn)
        if hostile is False or type(hostile) is int and hostile==0:
            return _EXCLUDED
        if (hostile is not True or balance is None or balance.Class.Name!="AIPawnBalanceDefinition"
                or pawn.MissionObjectiveToUpdateOnDeath is not None or pawn.MissionDirectives is not None):
            return None
        return balance
    except _ERRORS:
        return None


def _common(balance):
    try:
        return (type(balance.Champion) in (bool,int) and not balance.Champion
                and balance._path_name().casefold() in mob_observer._COMMON)
    except _ERRORS:
        return False


def _matches_stock(row,original,name,blocked):
    # A pawn spawned before activation can still reference the old cash pool
    # or the original cash and need-based ammo weights.
    if _address(original.ItemPool) in blocked or _address(row.ItemPool) in blocked:
        return False
    current,stock_row = _signature(row),_signature(original)
    if current==stock_row:
        return True
    if current[1:4]!=stock_row[1:4]:
        return False
    if name==stock._MONEY:
        return (original.ItemPool.Class.Name=="ItemPoolDefinition"
                and original.ItemPool._path_name() in (stock._MONEY,stock._BIG)
                and current[4] in (1.,4.) and stock_row[4] in (1.,4.))
    return (name in stock._AMMO and current[0]==stock_row[0]
            and 0<current[4]<=5 and 0<stock_row[4]<=5)


def _vitals(pawn):
    try:
        stage = pawn.GetGameStageForSpawnedInventory()
        health = pawn.GetMaxHealth()
        if type(stage) is int and 1<=stage<=100 and _positive_hp(health):
            return stage,float(health)
    except _ERRORS:
        return None


def _health_sample(vitals,balance,rows,name,blocked,*,strong=False):
    """Badass tables were checked in _strong_source. Validate standard lists here."""
    try:
        if not strong and not _common(balance):
            return None
        if name is not None:
            tables = balance.DefaultItemPoolIncludedLists
            if len(tables)!=1:
                return None
            table = tables[0]
            if table.Class.Name!="ItemPoolListDefinition" or table._path_name()!=name:
                return None
            original = table.ItemPools
            expected = stock._LISTS[name][1]
            if (len(original)!=len(expected)
                    or any(not _matches_stock(rows[i],row,expected[i],blocked) for i,row in enumerate(original))):
                return None
        return vitals
    except _ERRORS:
        return None


def _median_health(history,stage):
    values = sorted(history.get(stage,()))
    n = len(values)
    if n>=3:
        return (values[(n-1)//2]+values[n//2])/2.


def _health_band(history,sample):
    """Compare maximum HP before death against prior common kills only."""
    if not sample:
        return None
    stage,health = sample
    baseline = _median_health(history,stage)
    if baseline is None:
        return None
    for factor,band in ((3.,3),(2.,2),(1.5,1),(1.,0)):
        if health>=factor*baseline:
            return band
    return -1


def _bonus(row,general,chance,sdk,blocked,tier=1):
    """Replace just the optional draw, keeping BL2's regular and dedicated drops."""
    pool = _pool(sdk,_VERY_RARE if tier==3 else _RARE,blocked)
    return _roll(row,general if pool is None else pool,chance)


def _source(rows,names,blocked):
    # The three stock lists have distinct first pools. Stop on a mismatch
    # instead of walking Badass rows twice or touching a scripted tail.
    prefix = []
    for row in rows:
        pool = row.ItemPool
        if pool is None or pool.Class.Name!="ItemPoolDefinition":
            return None
        path = pool._path_name()
        if path==stock._BIG:
            path = stock._MONEY
        if not prefix:
            source = _STOCK_FIRST.get(path)
            if source is None or source not in names:
                return None
            expected = stock._LISTS[source][1]
        if path!=expected[len(prefix)]:
            return None
        prefix.append((row,pool))
        if len(prefix)==len(expected):
            break
    else:
        return None
    resources,gear = set(),None
    for name,(row,pool) in zip(expected,prefix):
        if _address(pool) in blocked:
            continue
        p = row.PoolProbability
        chance = p.BaseValueConstant
        if not (isfinite(chance) and 0<=chance<=1 and 0<p.BaseValueScaleConstant<=5):
            continue
        if name in _RESOURCES:
            resources.add(name)
        elif name==_GEAR:
            gear = row
    return (resources,gear,source) if resources else None


def _strong_source(balance,rows,names,blocked,standard):
    """Verify the enemy and its own included list, never patch shared Badass pools."""
    try:
        path = balance._path_name()
        heavy = _HEAVY.get(path)
        if not heavy and path!=_CONSTRUCTOR:
            family,sep,kind = path.partition(".Balance.PawnBalance_")
            family = family.removeprefix("GD_Population_")
            if not (sep and path.startswith("GD_Population_") and family and "." not in family
                    and kind.startswith(family) and "." not in kind
                    and type(balance.Champion) in (bool,int) and balance.Champion==1):
                return None
        lists = balance.DefaultItemPoolIncludedLists
        if len(lists)!=1:
            return None
        table = lists[0]
        if (table is None or table.Class.Name!="ItemPoolListDefinition" or _address(table) in blocked):
            return None
        name = table._path_name()
        if heavy:
            if name!=heavy or name not in names:
                return None
            if not len(rows):
                return set(),None,1
            if not standard or standard[2]!=name:
                return None
            resources,gear,_ = standard
            return resources,gear,1

        if name not in _BADASS_LISTS or standard:
            return None
        tier,size = _BADASS_LISTS[name]
        stock_rows = table.ItemPools
        if len(stock_rows)!=size:
            return None
        if not len(rows):
            # No native items to copy. Supply the minimum only.
            return set(),None,tier
        if len(rows)<size:
            return None
        resources,gear = set(),None
        for i in range(size):
            row = rows[i]
            pool = row.ItemPool
            if pool is None or _signature(row)!=_signature(stock_rows[i]):
                return None
            # Cosmetics (including the keyed Head10), loadouts and the tail
            # never contribute to the bonus. Eridium can have a scale of 100.
            if pool.Class.Name!="ItemPoolDefinition" or _address(pool) in blocked:
                continue
            key = pool._path_name()
            if key in _RESOURCES:
                resources.add(key)
            elif key==_GEAR:
                gear = row
        return (resources,gear,tier) if resources else None
    except _ERRORS:
        return None


def _gear_draw(gear,rows,name,names,blocked,sdk,count,tier,band):
    # Use exactly one extra row. Never replace a native or protected gear roll.
    rank = tier if band is None else band
    if rank==0:
        # Keep the conservative party-scaled fallback before calibration.
        chance = .15/count if band is None else _GEAR_BONUS[0]
        return _roll(gear,gear.ItemPool,chance) if gear is not None else None
    chance = _GEAR_BONUS[rank]
    if gear is not None:
        return _bonus(gear,gear.ItemPool,chance,sdk,blocked,rank)
    if (not len(rows) or name is None or name==stock._LIST+"GunsAndGear"
            or stock._LIST+"GunsAndGear" not in names):
        return None
    general = _pool(sdk,_GEAR,blocked)
    if general is None:
        return None
    if band is None and tier==1 and name==stock._LIST+"NoGunsOrGear":
        # Legacy Marauder Elite fallback while the reference is unavailable.
        chance = 1.-(1.-.15)*(1.-chance)
    return _bonus(rows[0],general,chance,sdk,blocked,rank)


# Only the normal, consumable grades seen on these stock lists. Never copy
# equipment, its saved unique ID, ECHOs, keys, boss ammo or special currencies.
_GRADES = {
    **{"GD_ItemGrades.Ammo.ItemGrade_Ammo_"+suffix:"ammo" for suffix in
       ("CombatRifle","Grenade","RepeaterPistol","RocketLauncher","Shotgun","SMG","SniperRifle")},
    **{"GD_ItemGrades.BuffDrink.ItemGrade_BuffDrink_Healing"+suffix:stock._HEALTH
       for suffix in ("Instant","Regen")},
    **{"GD_ItemGrades.Currency.ItemGrade_Currency_Money_"+suffix:stock._MONEY
       for suffix in ("Big","Little")},
    **{"GD_ItemGrades.Currency.ItemGrade_Currency_Eridium_"+suffix:stock._RES+"Eridium_"+suffix
       for suffix in ("Bar","Stick")},
}
_ERRORS = (ValueError,TypeError,AttributeError,RuntimeError,LookupError,ReferenceError,OverflowError)


def _pickups(pc):
    live = pc.GetWillowGlobals().PickupList
    if len(live)>4096:
        raise ValueError("Troppi oggetti a terra per verificare il rilascio.")
    return live


def _new_pickups(pc,previous,inventory=None):
    live = _pickups(pc)
    if previous is None and inventory is None:
        return ()
    # BL2 can reorder or replace entries. Gear rolls need every original
    # inventory identity, including quest items. Collect those in the same
    # post-death traversal. Resource-only kills still skip stale flags.
    current = {}
    if inventory is not None:
        inventory.size = len(live)
    for pickup in live:
        if pickup is None:
            continue
        try:
            key = _address(pickup)
        except _ERRORS:
            # A discarded wrapper may no longer expose a usable address.
            if pickup.bDeleteMe:
                continue
            raise
        fresh = previous is not None and key not in previous
        if (not fresh and inventory is None) or pickup.bDeleteMe:
            continue
        if inventory is not None:
            try:
                inventory.keys.add(_address(pickup.Inventory))
            except _ERRORS:
                # Preserve the resource path on an inconclusive gear read.
                # Gear must re-scan the live list before any equipment draw.
                inventory.complete = False
        if fresh:
            current[key] = pickup
    return current.values()


class _Inventory:
    """One synchronous call only. Never retained by the queue."""
    def __init__(self):
        self.keys = set()
        self.size = 0
        self.complete = True


def _grade(item,world,blocked,definitions):
    if (item is None or item.Class.Name!="WillowUsableItem" or item.bDeleteMe
            or item.WorldInfo!=world):
        return None
    data = item.DefinitionData
    grade,definition = data.BalanceDefinition,data.ItemDefinition
    if grade is None or definition is None:
        return None
    key = _address(grade),_address(definition)
    if not all(key) or key[0] in blocked:
        return None
    # Only cache the immutable asset classification within this death.
    # Never reuse eligibility, ownership or mission checks from another item.
    kind = definitions.get(key)
    if kind is None:
        if (grade.Class.Name!="InventoryBalanceDefinition" or definition.Class.Name!="UsableItemDefinition"
                or definition._path_name().casefold() not in auto_collect._ALLOWED):
            return None
        kind = _GRADES.get(grade._path_name())
        if kind is None:
            return None
        definitions[key] = kind
    return grade,kind


def _resource(pickup,pawn,resources,blocked,definitions):
    if (pickup.Class.Name!="WillowPickup" or pickup.WorldInfo!=pawn.WorldInfo
            or pickup.bHidden or pickup.bIsMissionItem or pickup.bIsMissionDirector
            or pickup.bCostsToPickUp or pickup.bIsPickupAttachedToSomething or pickup.Base is not None):
        return None
    pos,origin = pickup.Location,pawn.Location
    distance2 = (pos.X-origin.X)**2+(pos.Y-origin.Y)**2+(pos.Z-origin.Z)**2
    if not distance2<=768**2:
        return None
    item = pickup.Inventory
    result = _grade(item,pawn.WorldInfo,blocked,definitions)
    if result is None or item.MissionDenyPickup():
        return None
    grade,kind = result
    if kind in resources or kind=="ammo" and not resources.isdisjoint(_AMMO_SOURCES):
        return grade,kind
    return None


def _pool(sdk,name,blocked):
    try:
        pool = sdk.find_object("WillowGame.ItemPoolDefinition",name)
        if (pool is not None and pool.Class.Name=="ItemPoolDefinition"
                and pool._path_name()==name and _address(pool) not in blocked):
            return pool
    except _ERRORS:
        pass
    return None


def _scatter(pawn,items,blocked,offset,known,definitions):
    # Only new items returned by our own call. Keep the pawn and all native
    # pickups untouched. A different direction lets BL2 separate the stacks.
    placed = 0
    for item in items:
        key = _address(item)
        if not key or key in known or item.Owner is not None:
            continue
        known.add(key)
        if (_grade(item,pawn.WorldInfo,blocked,definitions) is None
                or item.MissionDenyPickup()):
            continue
        position = copy(pawn.Location)
        position.Z += 20.
        angle = (offset+placed)*2.39996323
        velocity = copy(position)
        velocity.X,velocity.Y,velocity.Z = 145.*cos(angle),145.*sin(angle),205.
        dropped = item.DropFrom(position,velocity)
        if (dropped is not None and not dropped.bDeleteMe and dropped.Class.Name=="WillowPickup"
                and dropped.WorldInfo==pawn.WorldInfo and dropped.Inventory==item):
            placed += 1
    return placed


def _split_host(pc):
    return (pc.WorldInfo.NetMode==2 and
            getattr(getattr(pc.PlayerReplicationInfo,"Team",None),"TeamIndex",None)==2)


def _need(pc,index):
    """Sample at most one active player per interval, never the idle split host."""
    try:
        players = container_loot._collectors(pc)
        if _split_host(pc):
            players = players[1:]
        if not players:
            return
        player = players[index%len(players)][0]
        hp,maximum = player.Pawn.GetHealth(),player.Pawn.GetMaxHealth()
        if _positive_hp(hp) and _positive_hp(maximum) and hp<=.4*maximum:
            return _HEAL
        rockets = container_loot._unique_counts(
            container_loot._ammo_pools(player),container_loot._ROCKET_POOL)
        if rockets and rockets[0]<=.25*rockets[1]:
            return _ROCKET
    except _ERRORS:
        pass


def _bonus_sources(first,need=None):
    """One choice per bonus slot. Limit the extra eridium roll to once per kill."""
    draw = random()
    if isinstance(need,supply_needs.Hint):
        # Only the first extra can be directed or replaced with eridium.
        # Stock drops, dedicated boss drops and direct copies remain intact.
        if first and draw<(.15 if need.full_ammo else .05):
            return _STICK,_ALWAYS,stock._BIG
        if first and need.urgent and draw<.80:
            if need.urgent=="heal":
                return _HEAL,_ALWAYS,stock._BIG
            if need.urgent=="RocketLauncher":
                return _ROCKET,_ALWAYS,stock._BIG
            return ("GD_ItemGrades.Ammo.ItemGrade_Ammo_"+need.urgent,stock._AMMO[0],_ALWAYS,stock._BIG)
        if need.full_ammo:
            return (stock._BIG,) if need.full_hp else (_HEAL,stock._BIG)
        if draw<.20:
            return _ROCKET,_ALWAYS,stock._BIG
        if draw<.40 and not need.full_hp:
            return _HEAL,_ALWAYS,stock._BIG
        return _ALWAYS,stock._BIG
    if draw<.20:
        return _ROCKET,_ALWAYS,stock._BIG
    if draw<.40:
        return _HEAL,_ALWAYS,stock._BIG
    if first and draw<.45:
        return _STICK,_ALWAYS,stock._BIG
    if first and draw<.70 and need in (_HEAL,_ROCKET):
        return need,_ALWAYS,stock._BIG
    return _ALWAYS,stock._BIG


def _multiply(pawn,pc,sdk,previous,resources,tier,inventory,budget,rules,roster):
    # Snapshot before creating anything. Our own bonus must never feed back
    # into the multiplier, even if the native list changes on every DropFrom.
    _,count,_,blocked = rules
    grades,known,definitions = [],set(),{}
    for pickup in _new_pickups(pc,previous,inventory):
        try:
            grade = _resource(pickup,pawn,resources,blocked,definitions)
            if grade is not None:
                grades.append(grade)
                known.add(_address(pickup.Inventory))
        except _ERRORS:
            continue
    stage = pawn.GetGameStageForSpawnedInventory()
    if not 1<=stage<=100:
        stage = pc.Pawn.GetGameStage()
    if not 1<=stage<=100 or len(grades)>16:
        return None,0
    api = sdk.find_class("WillowGame.ItemPool").ClassDefaultObject
    placed = 0
    for grade,kind in grades:
        copies = count-1
        # Keep the original cash. Occasionally exchange half of its extra
        # copies for supplies within the very same budget.
        if kind==stock._MONEY and random()<.5:
            copies -= copies//2
        ok,items = api.SpawnBalancedInventoryFromInventoryBalanceDefinition(grade,copies,stage,0,pc,[])
        if ok:
            placed += _scatter(pawn,tuple(items),blocked,placed,known,definitions)
    # A kill with no normal resources gets a minimum batch. The last pickup
    # is the independent bonus, even when the ordinary roll already succeeded.
    # One additional batch per rank, independent of the original rolls.
    target = max(1,len(grades))*count + 1 - len(grades) + tier*(count+1)
    # Original resources and their direct copies are synchronous. Only
    # additional draws from the generic supply pools can move to later frames.
    extra = max(0,target-placed)
    limit = budget.allow(extra)
    need = budget.need(pc,rules[0],roster) if extra else None
    delivered,spent = _supplies(pawn,pc,sdk,api,stage,blocked,placed,known,definitions,limit,True,need)
    placed += delivered
    waiting = 0
    if limit<extra and spent==limit:
        pending = budget.pending_limit(extra-limit)
        if pending and budget.defer(pawn,pc,sdk,stage,placed,pending,not limit,known,rules,roster):
            waiting = pending
        elif pending:
            # No safe way to resume later. Honour the original batch now.
            delivered,_ = _supplies(pawn,pc,sdk,api,stage,blocked,placed,known,definitions,
                                    pending,not limit,need)
            placed += delivered
    if inventory is not None:
        inventory.keys.update(known)
        inventory.size += placed
    budget.placed += placed
    result = len(grades),placed,target,tier
    return result,waiting


def _supplies(pawn,pc,sdk,api,stage,blocked,offset,known,definitions,limit,first,need=None):
    """Count deliveries separately from slots spent on one-shot targeted draws."""
    # Resolve the fallback only if ammo fails. Never reuse SDK objects across kills.
    pools = {}
    placed = spent = 0
    while spent<limit:
        start = placed
        targeted = False
        for name in _bonus_sources(first,need):
            if _GRADES.get(name)=="ammo":
                # Resolve only an already loaded, explicitly approved stock grade.
                try:
                    grade = sdk.find_object("WillowGame.InventoryBalanceDefinition",name)
                    if (grade is None or grade.Class.Name!="InventoryBalanceDefinition"
                            or grade._path_name()!=name or not _address(grade) or _address(grade) in blocked):
                        continue
                except _ERRORS:
                    continue
                targeted = True
                ok,items = api.SpawnBalancedInventoryFromInventoryBalanceDefinition(grade,1,stage,0,pc,[])
                if ok and len(items)==1 and items[0].DefinitionData.BalanceDefinition==grade:
                    placed += _scatter(pawn,(items[0],),blocked,offset+placed,known,definitions)
                # A native call may succeed without a usable receipt. Do not repeat it.
                break
            if name not in pools:
                pools[name] = _pool(sdk,name,blocked)
            pool = pools[name]
            if pool is None:
                continue
            ok,items = api.SpawnBalancedInventoryFromPool(pool,stage,0,pc,[],None,1.,False)
            if ok and len(items):
                placed += _scatter(pawn,(items[0],),blocked,offset+placed,known,definitions)
            if placed>start:
                break
        if placed==start and not targeted:
            break
        spent += 1
        first = False
    return placed,spent


# Total generic resource draws available per render interval, across kills.
# The queue never owns a game actor, inventory, SDK container or borrowed vector.
_DRAW_LIMITS = (3,2,1)
_MAX_SLOTS = 36
_MAX_AGE = 3.


class _Batch(NamedTuple):
    level: object  # weak
    rules: tuple
    roster: frozenset
    xyz: tuple
    stage: int
    offset: int
    remaining: int
    first: bool
    known: set
    expires: float


class _Origin(NamedTuple):
    WorldInfo: object
    Location: object


class _SupplyBudget:
    def __init__(self,fixed=False):
        self.team = supply_needs.TeamNeeds() if fixed else None
        self.left = None  # Synchronous until the first real frame.
        self.queue = deque()
        self.waiting = 0
        self.placed = 0
        self.full = 0
        self._sample_at = 0.
        self._sample_for = self._preference = None
        self._cursor = 0
        self._pressure = 0

    def need(self,pc,identity,roster):
        # Keep only primitive values for up to two seconds. Changing party
        # invalidates the hint without paying for a new scan on every kill.
        if self._pressure>=2:
            return
        now = monotonic()
        if self.team is not None:
            return self.team.current(identity,roster,now)
        key = identity,roster
        if now>=self._sample_at:
            self._sample_at = now+2.
            self._sample_for = key
            self._preference = _need(pc,self._cursor)
            self._cursor += 1
        if key==self._sample_for:
            return self._preference

    def allow(self,requested):
        if self.left is None:
            return requested
        granted = min(requested,self.left)
        self.left -= granted
        return granted

    def pending_limit(self,requested):
        # Keep the legacy synchronous fallback. On the fixed host a full
        # queue must never push surplus generic draws into the current frame.
        if self.team is None:
            return requested
        granted = min(requested,max(0,_MAX_SLOTS-self.waiting))
        self.full += requested-granted
        return granted

    def defer(self,pawn,pc,sdk,stage,offset,remaining,first,known,rules,roster):
        if self.waiting+remaining>_MAX_SLOTS or type(stage) is not int:
            return False
        try:
            current = pc.WorldInfo.CommittedPersistentLevel
            level = sdk.weak(current)
            pos = pawn.Location
            xyz = tuple(float(n) for n in (pos.X,pos.Y,pos.Z))
            if (not all(map(isfinite,xyz)) or level()!=current
                    or pc.Pawn.Location is None):
                return False
            frozen = (rules[0],rules[1],frozenset(rules[2]),frozenset(rules[3]))
            batch = _Batch(level,frozen,roster,xyz,stage,offset,remaining,first,known,
                           monotonic()+_MAX_AGE)
        except _ERRORS:
            return False
        self.waiting += remaining
        self.queue.append(batch)
        return True

    def pump(self,get_pc,sdk,rules,level,base,fixed):
        self._pressure = level if type(level) is int and 0<=level<=2 else 2
        self.left = _DRAW_LIMITS[level] if type(level) is int and 0<=level<=2 else 1
        if self.team is not None:
            self.team.update(get_pc,rules,monotonic(),self._pressure,
                             lambda pc:_party(pc,*rules[:2],base,fixed))
        if not self.queue:
            return 0,""
        if not rules:
            cancelled = self.waiting
            self.waiting = 0
            self.queue.clear()
            return 0,f"Regole di rilascio inattive · bonus risorse annullati {cancelled}."
        batch = self.queue.popleft()
        self.waiting -= batch.remaining
        try:
            pc = get_pc() if rules==batch.rules else None
            if (pc is None or monotonic()>batch.expires or getattr(pc,"bReturningToMenu",False)
                    or batch.level()!=pc.WorldInfo.CommittedPersistentLevel
                    or _party(pc,*rules[:2],base,fixed)!=batch.roster):
                return self.waiting,f"Bonus risorse scaduti o sessione cambiata · annullati {batch.remaining}."
            game = getattr(pc.WorldInfo,"Game",None)
            if getattr(game,"TravelCountdownTime",0) or getattr(game,"TravelPostCountdownTime",0):
                return self.waiting,f"Cambio mappa · bonus risorse annullati {batch.remaining}."
            _pickups(pc)  # Also apply the hard list cap to delayed rolls.
            pos = copy(pc.Pawn.Location)
            pos.X,pos.Y,pos.Z = batch.xyz
            origin = _Origin(pc.WorldInfo,pos)
            api = sdk.find_class("WillowGame.ItemPool").ClassDefaultObject
            limit = self.allow(batch.remaining)
            need = self.need(pc,rules[0],batch.roster) if batch.first or self.team is not None else None
            placed,spent = _supplies(origin,pc,sdk,api,batch.stage,rules[3],batch.offset,
                                     batch.known,{},limit,batch.first,need)
            self.placed += placed
        except _ERRORS:
            # An exception can occur after BL2 spawned an item. Never retry an
            # ambiguous draw. Discard only this batch and report the uncertainty.
            return self.waiting,f"Bonus risorse non verificati · fino a {batch.remaining}."
        remaining = batch.remaining-spent
        if spent<limit:
            return self.waiting,f"Bonus risorse non disponibili · mancanti {batch.remaining-placed}."
        if remaining:
            self.queue.append(batch._replace(first=False,offset=batch.offset+placed,
                                             remaining=remaining))
            self.waiting += remaining
        if placed<spent:
            return self.waiting,f"Bonus risorse non disponibili · mancanti {spent-placed}."
        return self.waiting,""


class _GearDraw(NamedTuple):
    stage: int
    health: float
    baseline: float
    label: str
    rules: tuple
    roster: frozenset
    boss: bool
    ratio: float = 0.
    raid: bool = False


def _is_boss(pawn):
    # Both signals come from BL2. A mission directive, Champion or a name
    # containing "boss" is insufficient, including for scripted friendlies.
    try:
        if pawn.IsBoss() is True:
            return True
    except _ERRORS:
        pass
    return getattr(getattr(pawn.WorldInfo,"GRI",None),"BossPawn",None)==pawn


def _positive_hp(value):
    return type(value) in (float,int) and isfinite(value) and value>0


def _guest_health(pc):
    # Used only in a boss arena without same-stage enemy samples. The idle
    # server character can be many levels away from the active party.
    values = []
    try:
        if not _split_host(pc):
            return
        for player,guest in container_loot._collectors(pc):
            if guest is not None:
                try:
                    hp = player.Pawn.GetMaxHealth()
                    if _positive_hp(hp):
                        values.append(hp)
                except _ERRORS:
                    continue
    except _ERRORS:
        return
    if values:
        values.sort()
        n = len(values)
        return (values[(n-1)//2]+values[n//2])/2.


def _equipment_draw(pawn,pc,history,rules,roster,vitals,boss,*,fixed=False):
    """A hostile pawn can qualify even when its own loot is entirely scripted."""
    if not vitals:
        return
    stage,health = vitals
    baseline = _median_health(history,stage)
    if baseline is None and (boss or fixed):
        baseline = _guest_health(pc)
    if baseline is None:
        # A separate arena often has no same-stage ordinary enemies.
        try:
            baseline = pc.Pawn.GetMaxHealth()
        except _ERRORS:
            baseline = None
    if not _positive_hp(baseline):
        baseline = 0.
    ratio,raid = 0.,False
    if fixed:
        ratio = gear_rewards.strength(pawn,pc,stage,health,baseline) if baseline else 0.
        raid = gear_rewards.is_raid(pawn,boss)
        if not raid and (not _positive_hp(ratio) or ratio<1.5):
            return
    elif not boss and (not baseline or health<2*baseline):
        return
    try:
        if pawn.IsEnemy(pc.Pawn) is not True:
            return
        balance = getattr(getattr(pawn,"BalanceDefinitionState",None),"BalanceDefinition",None)
        if boss and (balance is None or balance.Class.Name!="AIPawnBalanceDefinition"
                     or _address(balance) in rules[3]):
            return
    except _ERRORS:
        return
    label = "WillowAIPawn"
    try:
        asset = balance._path_name().rsplit(".",1)[-1]
        if asset.isascii() and asset.replace("_","").isalnum():
            label = asset[:96]
    except _ERRORS:
        pass
    return _GearDraw(stage,health,baseline,label,rules,roster,boss,ratio,raid)


def _boss_children(name):
    suffix,artifact = ("04_Rare","03_Rare") if name==_RARE else ("05_VeryRare","04_VeryRare")
    return tuple(stock._BASE+kind+"_"+suffix for kind in (
        "WeaponPools.Pool_Weapons_All","ShieldPools.Pool_Shields_All",
        "GrenadeModPools.Pool_GrenadeMods","ClassModPools.Pool_ClassMod"
    ))+(stock._BASE+"ArtifactPools.Pool_Artifacts_"+artifact,)


_GEAR_CLASSES = {"WillowWeapon":"gear_weapons","WillowShield":"gear_shields",
                 "WillowGrenadeMod":"gear_grenades","WillowClassMod":"gear_mods",
                 "WillowArtifact":"gear_relics"}
_WEAPONS = (("Pistols",100.),("AssaultRifles",80.),("SMG",80.),
            ("Shotguns",80.),("SniperRifles",55.),("Launchers",20.))


def _weighted(row):
    weight = row.Probability
    return (row.bDropOnDeath is True and weight.BaseValueAttribute is None
            and weight.InitializationDefinition is None
            and _positive_hp(weight.BaseValueConstant) and _positive_hp(weight.BaseValueScaleConstant))


def _launcher_pool(weapons,blocked):
    # Match the same six stock weapon rows as gear_pools. Never search for
    # siblings in unloaded packages or bypass a blocked / disabled branch.
    if len(weapons.BalancedItems)!=len(_WEAPONS):
        return
    path = weapons._path_name()
    for row,(family,weight) in zip(weapons.BalancedItems,_WEAPONS):
        child = row.ItmPoolDefinition
        if (row.InvBalanceDefinition is not None or child is None or not _weighted(row)
                or row.Probability.BaseValueConstant!=weight or _address(child) in blocked
                or child.Class.Name!="ItemPoolDefinition" or child.bAutoReadyItems
                or child.bShopsHaveInfiniteQuantity
                or child._path_name().casefold()!=path.replace("_All_","_"+family+"_").casefold()):
            return
    return child  # Launchers is the last verified row.


class _GearHistory:
    """Scalar session totals and short streaks for independent, verified rolls."""
    def __init__(self):
        self.totals = dict.fromkeys((*_GEAR_CLASSES.values(),"gear_blue","gear_purple",
                                     "gear_launchers","bosses"),0)
        self.last = None
        self.run = self.misses = 0

    def prefer(self,pool,children,blocked,stage):
        # Keep BL2's normal weighting on most draws. Never upgrade rarity,
        # retry an unsuccessful slot, or edit any table to break a streak.
        if stage<12 or (self.run<2 and self.misses<7):
            return pool
        try:
            rows = pool.BalancedItems
            if self.misses>=7 and _weighted(rows[0]):
                launcher = _launcher_pool(children[0],blocked)
                if launcher is not None:
                    return launcher
            if self.run>=2:
                options = [child for kind,child,row in zip(_GEAR_CLASSES,children,rows)
                           if kind!=self.last and _weighted(row)]
                if options:
                    return choice(options)
        except _ERRORS:
            pass  # Unknown layouts keep the original selector.
        return pool

    def record(self,kind,launcher,tier):
        self.totals[_GEAR_CLASSES[kind]] += 1
        self.totals["gear_purple" if tier==_VERY_RARE else "gear_blue"] += 1
        self.totals["gear_launchers"] += int(launcher)
        self.misses = 0 if launcher else self.misses+1
        self.run = self.run+1 if kind==self.last else 1
        self.last = kind


def _boss_table(sdk,name,blocked):
    # A generic pool can also contain links used by mission rewards. In
    # that case select only a verified free branch, never edit the tree.
    pool = _pool(sdk,name,blocked)
    if (pool is None or pool.bAutoReadyItems or pool.bShopsHaveInfiniteQuantity
            or len(pool.BalancedItems)!=5):
        return
    children = []
    for row,expected in zip(pool.BalancedItems,_boss_children(name)):
        child = row.ItmPoolDefinition
        if (row.InvBalanceDefinition is not None or child is None
                or child.Class.Name!="ItemPoolDefinition" or child._path_name()!=expected):
            return
        children.append(child)
    return pool,children


def _boss_pool(sdk,name,blocked,history=None,stage=0):
    table = _boss_table(sdk,name,blocked)
    if not table:
        return
    pool,children = table
    if isinstance(history,gear_rewards.History):
        return history.prefer(pool,children,blocked,stage)
    free = [child for child in children if _address(child) not in blocked
            and not child.bAutoReadyItems and not child.bShopsHaveInfiniteQuantity]
    if len(free)==5:
        return pool if history is None else history.prefer(pool,free,blocked,stage)
    if free and name==_VERY_RARE and children[0] not in free:
        # On story maps the ordinary purple weapon branch can be reserved.
        alien = _pool(sdk,stock._BASE+"WeaponPools.Pool_Weapons_All_05_VeryRare_Alien",blocked)
        if alien is not None and not alien.bAutoReadyItems and not alien.bShopsHaveInfiniteQuantity:
            free.append(alien)
    return choice(free) if free else None


def _boss_gear(item,world,blocked):
    """Classify before DropFrom. No asset reads are needed after the native call."""
    if (item is None or item.bDeleteMe or item.Owner is not None or item.WorldInfo!=world
            or item.Class.Name not in _GEAR_CLASSES):
        return False
    balance = item.DefinitionData.BalanceDefinition
    if (balance is None or _address(balance) in blocked or balance.Class.Name not in
            ("WeaponBalanceDefinition","ItemBalanceDefinition","ClassModBalanceDefinition",
             "InventoryBalanceDefinition")):
        return False
    path = balance._path_name().casefold()
    if not path or any(word in path for word in ("mission","quest","reward","objective","_plot")):
        return False
    kind = item.Class.Name
    if kind=="WillowWeapon":
        if balance.Class.Name!="WeaponBalanceDefinition" or item.IsMissionWeapon() is not False:
            return False
    deny = getattr(item,"MissionDenyPickup",None)
    if (deny() is False if callable(deny) else kind=="WillowWeapon"):
        return kind,kind=="WillowWeapon" and path.startswith("gd_weap_launchers.")


def _equipment_bonus(pawn,pc,sdk,draw,history,resources=None,inventory=None):
    blocked = draw.rules[3]
    ratio = draw.health/draw.baseline if draw.baseline else 0.
    target = 1+int(ratio>=5)+int(ratio>=10) if draw.boss else 1
    purple = not draw.boss and ratio>=3
    placed = 0
    # Never use any native drop as a template. Guard against accidental
    # reuse of a live inventory object, including the just-dropped quest item.
    live = _pickups(pc)
    if inventory is not None and inventory.complete and len(live)==inventory.size:
        known = inventory.keys
    else:
        # Boss/gear-only death, or native scripts changed the list during
        # resource creation. Never trust a partial inventory in those cases.
        known = {_address(p.Inventory) for p in live if p is not None and not p.bDeleteMe}
    api = sdk.find_class("WillowGame.ItemPool").ClassDefaultObject
    if draw.boss:
        history.totals["bosses"] += 1
    for slot in range(target):
        try:
            tier = _VERY_RARE if slot or purple else _RARE
            pool = _boss_pool(sdk,tier,blocked,history,draw.stage)
            if pool is None and slot:
                tier = _RARE
                pool = _boss_pool(sdk,tier,blocked,history,draw.stage)
            if pool is None:
                continue
            ok,items = api.SpawnBalancedInventoryFromPool(pool,draw.stage,0,pc,[],None,1.,False)
            if not ok or len(items)!=1:
                continue
            item = items[0]
            key = _address(item)
            if not key or key in known:
                continue
            category = _boss_gear(item,pawn.WorldInfo,blocked)
            if not category:
                continue
            known.add(key)
            position = copy(pawn.Location)
            position.Z += 32.
            velocity = copy(position)
            angle = slot*2.39996323
            velocity.X,velocity.Y,velocity.Z = 170.*cos(angle),170.*sin(angle),230.
            pickup = item.DropFrom(position,velocity)
            if (pickup is not None and pickup.Class.Name=="WillowPickup" and not pickup.bDeleteMe
                    and pickup.WorldInfo==pawn.WorldInfo and pickup.Inventory==item
                    and not pickup.bIsMissionItem and not pickup.bIsMissionDirector):
                placed += 1
                history.record(*category,tier)
        except _ERRORS:
            # An uncertain roll must never trigger a retry of the same slot.
            continue
    kind = "Boss" if draw.boss else "Resistente · tiro "+("viola" if purple else "blu")
    note = (f"{kind} {draw.label} · salute massima {draw.health:.0f} · riferimento "
            f"{draw.baseline:.0f} · equipaggiamenti extra confermati {placed}/{target}")
    if resources:
        base,added,total,_ = resources
        note += f" · risorse normali {base} · aggiunte {added}/{total}"
    return note


# Each outstanding native call can retain a snapshot of 4096 pickup addresses.
# Refuse more nesting before editing a row, never evict a live rollback record.
_MAX_PENDING = 32
_PRUNE_PENDING = 4
_PRUNE_AWARDS = 16
_UNKNOWN_OWNER = object()


def _resolve(ref):
    try:
        return ref()
    except ReferenceError:
        return None
    except _ERRORS:
        # An inconclusive SDK read is not evidence that the pawn is gone.
        return _UNKNOWN_OWNER


def _sweep(entries,limit,*,pending=False):
    for _ in range(min(limit,len(entries))):
        key = next(iter(entries))
        ref = entries[key][0] if pending else entries[key]
        if _resolve(ref) is None:
            del entries[key]
        else:
            entries.move_to_end(key)
    if not entries:
        entries.clear()  # Also release the empty dictionary's allocated buckets.


# Equipment is queued by slot, not by inventory. No actor or borrowed array
# crosses a frame. A single weak reference pins identity, never lifetime.
_GEAR_CAP = 48
_GEAR_TTL = 4.
_GEAR_INTERVAL = (0.,.020,.050)
_RESERVED_BLUE = object()


class _Ticket(NamedTuple):
    level: object
    draw: _GearDraw
    xyz: tuple
    plan: tuple
    slot: int
    expires: float


class _RewardQueue:
    def __init__(self):
        self.queue = deque()
        self.rewards = gear_rewards.History()
        self.waiting = 0
        self.next_at = 0.
        self.peak = 0
        self.counts = dict.fromkeys(("roll_missing","roll_reserved","roll_blocked","roll_refused",
                                     "roll_expired","roll_full","roll_ok","roll_fallback"),0)

    def stats(self):
        peak,self.peak = self.peak,0
        return dict(self.rewards.totals,**self.counts,roll_pending=self.waiting,gear_peak_us=peak)

    def add(self,pawn,pc,sdk,draw,history):
        if draw.boss:
            history.totals["bosses"] += 1
        plan = gear_rewards.plan(draw.ratio,draw.boss,draw.raid,self.rewards.dry)
        if not plan:
            return
        if self.waiting+len(plan)>_GEAR_CAP:
            self.counts["roll_full"] += len(plan)
            return
        try:
            current = pc.WorldInfo.CommittedPersistentLevel
            level = sdk.weak(current)
            pos = pawn.Location
            xyz = tuple(float(v) for v in (pos.X,pos.Y,pos.Z))
            if not all(map(isfinite,xyz)) or level()!=current:
                raise ValueError
            rules = draw.rules
            frozen = (rules[0],rules[1],frozenset(rules[2]),frozenset(rules[3]))
            ticket = _Ticket(level,draw._replace(rules=frozen),xyz,plan,0,monotonic()+_GEAR_TTL)
        except _ERRORS:
            self.counts["roll_expired"] += len(plan)
            return
        self.rewards.begin(draw.ratio,draw.boss)
        self.queue.append(ticket)
        self.waiting += len(plan)

    def _select(self,sdk,pc,name,stage,blocked):
        """Check alternate selectors before BL2 rolls once. No inventory retries."""
        if name=="legendary":
            # Keep the original special draw and its validation budget. If no
            # eligible table is resident, use the ordinary selectors below.
            special = gear_rewards.special_pool(sdk,name,stage,blocked,pc,self.rewards)
            if special is not None:
                return special,None
        preference = self.rewards.request(stage)
        if name=="purple" and not preference:
            special = gear_rewards.special_pool(sdk,name,stage,blocked,pc,self.rewards)
            if special is not None:
                return special,None
        tiers = (_VERY_RARE,_RARE) if name in ("purple","legendary") else (_RARE,)
        tables = {}
        # With a long launcher drought and no weapons at all, try a normal
        # weapon if every safe launcher branch is absent or reserved.
        goals = [preference] if preference else []
        if preference=="launcher" and self.rewards.no_weapon>=2:
            goals.append("weapon")
        repeated = None
        for goal in (*goals,""):
            for tier in tiers:
                if tier not in tables:
                    tables[tier] = _boss_table(sdk,tier,blocked)
                table = tables[tier]
                if table:
                    pool = self.rewards.prefer(*table,blocked,stage,request=goal,
                            exclude="WillowGrenadeMod" if repeated is not None else None)
                    # Only a reduced selector can explicitly repeat a grenade
                    # mod here. Keep a full native draw intact. Look for other
                    # safe purple items before allowing a blue alternative.
                    if (not goal and name=="purple" and tier==_VERY_RARE
                            and self.rewards.last=="WillowGrenadeMod" and pool is table[1][2]
                            and type(stage) is int and 12<=stage<=100):
                        repeated = pool
                        pool = self.rewards.prefer(*table,blocked,stage,request="",exclude="WillowGrenadeMod")
                    if pool is not None:
                        return pool,tier
            # Directed E-tech bypasses the ordinary 12% chance. Exhaust the
            # matching ordinary families in both tiers before that recovery.
            if name=="purple" and goal:
                alien = gear_rewards.special_pool(sdk,name,stage,blocked,pc,self.rewards,request=goal)
                if alien is not None:
                    return alien,None
        if repeated is not None:
            return repeated,_VERY_RARE
        if name=="blue" and tables[_RARE] and gear_rewards.reserved_blue(*tables[_RARE],blocked):
            return None,_RESERVED_BLUE
        return None,None

    def _award(self,ticket,pc,sdk,history):
        draw,slot = ticket.draw,ticket.slot
        blocked = draw.rules[3]
        requested = ticket.plan[slot]
        pool,tier = self._select(sdk,pc,requested,draw.stage,blocked)
        if pool is None:
            return "roll_reserved" if tier is _RESERVED_BLUE else "roll_missing"
        if not _address(pool) or _address(pool) in blocked:
            return "roll_blocked"
        live = _pickups(pc)
        # The previous inventory may be reordered between frames. Validate
        # fresh identities only when there is a usable pool, once per frame.
        known = {_address(p.Inventory) for p in live if p is not None and not p.bDeleteMe}
        origin = copy(pc.Pawn.Location)
        origin.X,origin.Y,origin.Z = ticket.xyz
        origin.Z += 32.
        velocity = copy(origin)
        angle = slot*2.39996323
        velocity.X,velocity.Y,velocity.Z = 170.*cos(angle),170.*sin(angle),230.
        api = sdk.find_class("WillowGame.ItemPool").ClassDefaultObject
        ok,items = api.SpawnBalancedInventoryFromPool(pool,draw.stage,0,pc,[],None,1.,False)
        if not ok or len(items)!=1:
            return "roll_refused"
        item = items[0]
        key = _address(item)
        if not key or key in known:
            return "roll_blocked"
        category = _boss_gear(item,pc.WorldInfo,blocked)
        if not category:
            return "roll_blocked"
        details = self.rewards.describe(item)
        pickup = item.DropFrom(origin,velocity)
        if (pickup is None or pickup.Class.Name!="WillowPickup" or pickup.bDeleteMe
                or pickup.WorldInfo!=pc.WorldInfo or pickup.Inventory!=item
                or pickup.bIsMissionItem or pickup.bIsMissionDirector):
            return "roll_refused"
        self.rewards.record(*category,details)
        kind,launcher = category
        history.totals[_GEAR_CLASSES[kind]] += 1
        history.totals["gear_launchers"] += int(launcher or details.family=="launcher")
        if tier is not None:
            history.totals["gear_purple" if tier==_VERY_RARE else "gear_blue"] += 1
            # Subset of successful drops only. The tier describes the source
            # table. Actual colour and the orange drought use the item itself.
            if requested=="legendary" or (requested=="purple" and tier==_RARE):
                self.counts["roll_fallback"] += 1
        return "roll_ok"

    def pump(self,get_pc,sdk,rules,pressure,base,history):
        if not self.queue:
            return
        if not rules:
            self.counts["roll_expired"] += self.waiting
            self.queue.clear()
            self.waiting = 0
            return
        now = monotonic()
        if now<self.next_at:
            return
        job = self.queue.popleft()
        left = len(job.plan)-job.slot
        self.waiting -= left
        try:
            pc = get_pc() if rules==job.draw.rules else None
            if (pc is None or now>job.expires or getattr(pc,"bReturningToMenu",False)
                    or job.level()!=pc.WorldInfo.CommittedPersistentLevel
                    or _party(pc,*rules[:2],base,True)!=job.draw.roster
                    or getattr(pc.WorldInfo.Game,"TravelCountdownTime",0)
                    or getattr(pc.WorldInfo.Game,"TravelPostCountdownTime",0)):
                self.counts["roll_expired"] += left
                return
        except _ERRORS:
            self.counts["roll_expired"] += left
            return
        # Claim the slot before invoking the game. Never retry on an
        # ambiguous failure, including exceptions raised after DropFrom.
        if left>1:
            self.queue.append(job._replace(slot=job.slot+1))
            self.waiting += left-1
        started = perf_counter_ns()
        try:
            status = self._award(job,pc,sdk,history)
        except _ERRORS:
            status = "roll_refused"
        finally:
            cost = (perf_counter_ns()-started)//1000
            self.peak = max(self.peak,cost)
            self.next_at = monotonic()+max(_GEAR_INTERVAL[pressure],.04 if cost>3500 else 0.)
        self.counts[status] += 1


class EnemyDrops:
    def __init__(self, *, base=2, fixed=False):
        self._fixed = fixed
        self._base = base
        self._active = OrderedDict()
        self._session = None
        self._health = {}
        self._awards = OrderedDict()
        self._supplies = _SupplyBudget(fixed)
        self._gear = _GearHistory()
        self._rewards = _RewardQueue() if fixed else None

    def stats(self):
        stats = dict(self._gear.totals,bonus_resources=self._supplies.placed)
        if self._rewards is not None:
            stats.update(self._rewards.stats())
        return stats

    def pump(self,get_pc,sdk,rules,level):
        """Run once per rendered frame on the game thread, outside native drops."""
        pending,note = self._supplies.pump(get_pc,sdk,rules,level,self._base,self._fixed)
        if self._rewards is not None:
            self._rewards.pump(get_pc,sdk,rules,self._supplies._pressure,self._base,self._gear)
            pending += self._rewards.waiting
        return pending,note

    def prune(self,rules=None):
        """Game thread only. Retain live award identities even while disabled."""
        _sweep(self._active,_PRUNE_PENDING,pending=True)
        _sweep(self._awards,_PRUNE_AWARDS)
        # The rolling samples are already bounded to 100 stages × 15 values.
        # Keep the current map's baseline during a lull in combat.
        if not rules or (self._session and rules[0]!=self._session[0]):
            self._session = None
            self._health.clear()

    def before(self,pawn,pc,sdk,rules):
        if not rules or pc is None or pawn is None:
            return
        identity,count,names,blocked = rules
        roster = _roster(pawn,pc,identity,count,self._base,self._fixed)
        # DropLootOnDeath also fires for players and actors being removed.
        # They provide no evidence of a change of map, host or party.
        if roster is None and not _eligible_actor(pawn,pc.WorldInfo):
            return
        session = (identity,roster) if roster is not None else None
        if session!=self._session:
            self._health.clear()
            self._session = session
        if roster is None:
            return
        key = _address(pawn)
        if key in self._active:
            if _resolve(self._active[key][0]) is not None:
                return
            del self._active[key]
        if len(self._active)>=_MAX_PENDING:
            _sweep(self._active,_PRUNE_PENDING,pending=True)
            if len(self._active)>=_MAX_PENDING:
                return
        if not names:
            return
        if key in self._awards:
            if _resolve(self._awards[key]) is not None:
                return
            del self._awards[key]
        boss = _is_boss(pawn)
        vitals = _vitals(pawn)
        draw = _equipment_draw(pawn,pc,self._health,rules,roster,vitals,boss,fixed=self._fixed)
        if draw:
            # One independent draw per hostile, including short, protected
            # and empty lists. Bosses never enter the resource multiplier.
            # Rotate through weak pointers rather than rechecking the entire
            # map's kill history on every award. The exact pawn was checked above.
            _sweep(self._awards,4)
            owner = self._awards[key] = sdk.weak(pawn)
            self._active[key] = owner,draw
            if boss:
                return
        elif boss:
            return "Boss · ostilità, livello o salute non verificati. Nessuna aggiunta."
        rows = pawn.ItemPoolList
        size = len(rows)
        if not (size==0 or 5<=size<=64):
            return
        balance = _hostile_balance(pawn,pc,blocked)
        if balance is _EXCLUDED:
            return
        standard = _source(rows,names,blocked) if size else None
        source = _strong_source(balance,rows,names,blocked,standard) if balance is not None else None
        name = standard[2] if standard else None
        sample = None
        if balance is not None and (source or standard or size==0):
            sample = _health_sample(vitals,balance,rows,name,blocked,strong=bool(source))
        band = _health_band(self._health,sample)
        if source or not size:
            sample = None  # Only verified, populated common tables train the reference.
        if not source and standard:
            source = (standard[0],standard[1],0)
        if not source and size==0 and balance is not None and _common(balance):
            source = (set(),None,0)
        if not source:
            return
        if not draw:
            owner = sdk.weak(pawn)
        resources,gear,tier = source
        if band==-1 and not (self._fixed and draw):
            # No bonus, even for a low-HP champion. A weak common still has
            # to train the window or the median would drift steadily upwards.
            if sample:
                self._active[key] = owner,(size,None,None,None,rules,tier,roster,sample,None)
            return "Salute sotto la mediana · solo tiri ordinari."
        gear = None if draw or self._fixed else _gear_draw(gear,rows,name,names,blocked,sdk,count,tier,band)
        # A minimum-only reward cannot copy native drops. Still enforce the
        # size limit in both hooks, but avoid two walks of the entire map.
        live = _pickups(pc)
        previous = (frozenset(_address(p) for p in live if p is not None and not p.bDeleteMe)
                    if resources else None)
        signature = None
        if gear is not None:
            # WrappedArray.extend can grow this array with empty structs on
            # Steam BL2. Populate the one optional gear row in its own storage.
            try:
                if hasattr(rows,"emplace_struct"):
                    rows.emplace_struct()
                    entry = rows[size]
                    entry.ItemPool = gear.ItemPool
                    probability = entry.PoolProbability
                    probability.BaseValueConstant = gear.PoolProbability.BaseValueConstant
                    probability.BaseValueAttribute = probability.InitializationDefinition = None
                    probability.BaseValueScaleConstant = 1.
                else:
                    rows.append(gear)
                signature = _signature(rows[size])
                expected = _signature(gear)
                if (signature[0]!=expected[0] or abs(signature[1]-expected[1])>1e-6
                        or signature[2:]!=expected[2:]):
                    raise ValueError("Riga bonus non verificata.")
            except Exception:
                if len(rows)==size+1:
                    del rows[size]
                raise
        self._active[key] = owner,(size,signature,previous,resources,rules,tier,roster,sample,draw)
        if band is not None and signature:
            return (f"Salute massima · fascia {band} · probabilità del tiro extra "
                    f"{signature[1]*100:.2f}%.")

    def after(self,pawn,pc=None,sdk=None,rules=None):
        key = _address(pawn)
        pending = self._active.get(key)
        if not pending or _resolve(pending[0])!=pawn:
            return
        owner,record = self._active.pop(key)
        if isinstance(record,_GearDraw):
            if (pc is not None and sdk is not None and rules==record.rules
                    and self._awards.get(key) is owner
                    and _roster(pawn,pc,*rules[:2],self._base,self._fixed)==record.roster):
                if self._rewards is not None:
                    return self._rewards.add(pawn,pc,sdk,record,self._gear)
                return _equipment_bonus(pawn,pc,sdk,record,self._gear)
            return
        size,signature,previous,resources,original,tier,roster,sample,draw = record
        if signature is not None:
            rows = pawn.ItemPoolList
            if len(rows)!=size+1 or _signature(rows[size])!=signature:
                return
            del rows[size]
        if (rules!=original or pc is None or sdk is None
                or draw and self._awards.get(key) is not owner):
            return
        identity,count = rules[:2]
        if _roster(pawn,pc,identity,count,self._base,self._fixed)!=roster:
            self._session = None
            self._health.clear()
            return
        inventory = _Inventory() if not self._fixed and draw and resources is not None else None
        result,waiting = (_multiply(pawn,pc,sdk,previous,resources,tier,
                                    inventory,self._supplies,rules,roster)
                          if resources is not None else (None,0))
        if (result or resources is None) and sample and self._session==(identity,roster):
            stage,health = sample
            self._health[stage] = (*self._health.get(stage,())[-14:],health)
        if (draw and self._awards.get(key) is owner and _resolve(owner)==pawn
                and _roster(pawn,pc,identity,count,self._base,self._fixed)==roster):
            if self._rewards is not None:
                self._rewards.add(pawn,pc,sdk,draw,self._gear)
            else:
                result = _equipment_bonus(pawn,pc,sdk,draw,self._gear,result,inventory)
        if waiting:
            if not isinstance(result,str):
                normal,placed,target,_ = result
                result = f"Risorse normali {normal} · aggiunte {placed}/{target}"
            return result+f" · bonus in coda {waiting}"
        return result
