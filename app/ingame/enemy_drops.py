"""Multiply actual ordinary resource drops, keeping gear and quest items separate."""
from copy import copy
from math import cos, isfinite, sin

import auto_collect
import mob_observer
import standard_money as stock
from .coop import valid_size


_ALWAYS = stock._RES+"Ammo_All_DropAlways"
_GEAR = stock._BASE+"GeneralItemPools.Pool_GunsAndGear"
_RESOURCES = frozenset((stock._MONEY,stock._BIG,stock._HEALTH,*stock._AMMO,_ALWAYS,
                        stock._RES+"Eridium_Bar",stock._RES+"Eridium_Stick"))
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
_GEAR_BONUS = (0.,.15,.30,.45)
_SPECIAL = ("boss","mission","quest","unique","named","script","tutorial")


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


def _roster(pawn,pc,identity,count):
    """Check the current multiplier and keep identities across the native drop."""
    world = pc.WorldInfo
    if (world is None or world.NetMode not in (0,2) or type(count) is not int or not 3<=count<=7
            or pc.bDeleteMe or pc.Pawn is None or pc.Pawn.bDeleteMe or pc.Pawn.WorldInfo!=world
            or pawn.Class.Name!="WillowAIPawn" or pawn.bDeleteMe or pawn.WorldInfo!=world
            or not world.CommittedPersistentLevel or len(world.PreparingLevelNames)
            or identity!=tuple(map(_address,(pc,pc.Pawn,world,world.CommittedPersistentLevel)))):
        return None
    if world.NetMode==0:
        return frozenset() if count==3 else None
    players = world.GRI.PRIArray
    size = len(players)
    if ((size!=1 and not valid_size(pc,size)) or size!=count-2
            or pc.PlayerReplicationInfo not in players):
        return None
    roster = frozenset(_address(p) for p in players)
    return roster if len(roster)==size and 0 not in roster else None


def _empty_enemy(pawn,pc):
    """Without a stock list only a known hostile common pawn can get supplies."""
    try:
        balance = pawn.BalanceDefinitionState.BalanceDefinition
        return (balance is not None and balance.Class.Name=="AIPawnBalanceDefinition"
                and not balance.Champion and balance._path_name().casefold() in mob_observer._COMMON
                and pawn.MissionObjectiveToUpdateOnDeath is None and pawn.MissionDirectives is None
                and pawn.IsEnemy(pc.Pawn))
    except _ERRORS:
        return False


def _source(rows,names,blocked):
    # The tail may contain quests, enemy loadout, cosmetics or unique rewards.
    paths = []
    for row in rows:
        pool = row.ItemPool
        if pool is None or pool.Class.Name!="ItemPoolDefinition":
            break
        path = pool._path_name()
        paths.append(stock._MONEY if path==stock._BIG else path)
        if len(paths)>=8:
            break
    source = next((name for name,(_,items) in stock._LISTS.items()
                   if name in names and tuple(paths[:len(items)])==items),None)
    if not source:
        return None
    resources,gear = set(),None
    for i,name in enumerate(stock._LISTS[source][1]):
        row = rows[i]
        if _address(row.ItemPool) in blocked:
            continue
        p = row.PoolProbability
        if not (isfinite(p.BaseValueConstant) and 0<=p.BaseValueConstant<=1
                and 0<p.BaseValueScaleConstant<=5):
            continue
        if name in _RESOURCES:
            resources.add(name)
        elif name==_GEAR:
            gear = row
    return (resources,gear,source) if resources else None


def _strong_source(pawn,pc,sdk,rows,names,blocked,standard):
    """Verify the enemy and its own included list, never patch shared Badass pools."""
    try:
        balance = pawn.BalanceDefinitionState.BalanceDefinition
        if balance is None or balance.Class.Name!="AIPawnBalanceDefinition":
            return None
        path = balance._path_name()
        heavy = _HEAVY.get(path)
        if not heavy and path!=_CONSTRUCTOR:
            family,sep,kind = path.partition(".Balance.PawnBalance_")
            family = family.removeprefix("GD_Population_")
            if not (sep and path.startswith("GD_Population_") and family and "." not in family
                    and kind.startswith(family) and "." not in kind and kind.casefold().endswith("badass")
                    and not any(word in kind.casefold() for word in _SPECIAL) and balance.Champion):
                return None
        if (pawn.MissionObjectiveToUpdateOnDeath is not None or pawn.MissionDirectives is not None
                or not pawn.IsEnemy(pc.Pawn)):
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
            if gear is None and heavy==stock._LIST+"NoGunsOrGear" and stock._LIST+"GunsAndGear" in names:
                pool = _pool(sdk,_GEAR,blocked)
                if pool is not None:
                    # This list lacks the regular 15% general gear roll.
                    # Combine both chances in one row, leaving its special drops alone.
                    gear = _roll(rows[0],pool,1.-(1.-.15)*(1.-_GEAR_BONUS[1]))
            elif gear is not None:
                gear = _roll(gear,gear.ItemPool,_GEAR_BONUS[1])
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
                gear = _roll(row,pool,_GEAR_BONUS[tier])
        return (resources,gear,tier) if resources else None
    except _ERRORS:
        return None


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


def _new_pickups(pc,previous):
    live = _pickups(pc)
    if previous is None:
        return ()
    # BL2 can reorder or replace entries. Compare the entire list by address,
    # but only read the SDK deletion flag again for potential new drops.
    current = {}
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
        if key not in previous and not pickup.bDeleteMe:
            current[key] = pickup
    return current.values()


def _grade(item,world,blocked):
    if (item is None or item.Class.Name!="WillowUsableItem" or item.bDeleteMe
            or item.WorldInfo!=world):
        return None
    data = item.DefinitionData
    grade = data.BalanceDefinition
    if (grade is None or grade.Class.Name!="InventoryBalanceDefinition"
            or _address(grade) in blocked or grade._path_name() not in _GRADES
            or data.ItemDefinition is None or data.ItemDefinition.Class.Name!="UsableItemDefinition"
            or data.ItemDefinition._path_name().casefold() not in auto_collect._ALLOWED):
        return None
    return grade


def _resource(pickup,pawn,resources,blocked):
    if (pickup.Class.Name!="WillowPickup" or pickup.WorldInfo!=pawn.WorldInfo
            or pickup.bHidden or pickup.bIsMissionItem or pickup.bIsMissionDirector
            or pickup.bCostsToPickUp or pickup.bIsPickupAttachedToSomething or pickup.Base is not None):
        return None
    pos,origin = pickup.Location,pawn.Location
    distance2 = (pos.X-origin.X)**2+(pos.Y-origin.Y)**2+(pos.Z-origin.Z)**2
    if not distance2<=768**2:
        return None
    item = pickup.Inventory
    grade = _grade(item,pawn.WorldInfo,blocked)
    if grade is None or item.MissionDenyPickup():
        return None
    kind = _GRADES[grade._path_name()]
    if kind in resources or kind=="ammo" and resources.intersection((*stock._AMMO,_ALWAYS)):
        return grade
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


def _scatter(pawn,items,blocked,offset,known):
    # Only new items returned by our own call. Keep the pawn and all native
    # pickups untouched. A different direction lets BL2 separate the stacks.
    placed = 0
    for item in items:
        if item is None or _address(item) in known or item.Owner is not None:
            continue
        known.add(_address(item))
        if _grade(item,pawn.WorldInfo,blocked) is None:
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


def _multiply(pawn,pc,sdk,previous,resources,count,blocked,tier):
    # Snapshot before creating anything. Our own bonus must never feed back
    # into the multiplier, even if the native list changes on every DropFrom.
    grades,known = [],set()
    for pickup in _new_pickups(pc,previous):
        try:
            grade = _resource(pickup,pawn,resources,blocked)
            if grade is not None:
                grades.append(grade)
                known.add(_address(pickup.Inventory))
        except _ERRORS:
            continue
    stage = pawn.GetGameStageForSpawnedInventory()
    if not 1<=stage<=100:
        stage = pc.Pawn.GetGameStage()
    if not 1<=stage<=100 or len(grades)>16:
        return None
    api = sdk.find_class("WillowGame.ItemPool").ClassDefaultObject
    placed = 0
    for grade in grades:
        ok,items = api.SpawnBalancedInventoryFromInventoryBalanceDefinition(grade,count-1,stage,0,pc,[])
        if ok:
            placed += _scatter(pawn,tuple(items),blocked,placed,known)
    # A kill with no normal resources gets a minimum batch. The last pickup
    # is the independent bonus, even when the ordinary roll already succeeded.
    # One additional batch per rank, independent of the original rolls. Only
    # ordinary ammo/cash fills this bonus, never extra copies of rare drops.
    target = max(1,len(grades))*count + 1 - len(grades) + tier*(count+1)
    # Resolve the fallback only if ammo fails. Never reuse SDK objects across kills.
    pools = {}
    while placed<target:
        start = placed
        for name in (_ALWAYS,stock._BIG):
            if name not in pools:
                pools[name] = _pool(sdk,name,blocked)
            pool = pools[name]
            if pool is None:
                continue
            ok,items = api.SpawnBalancedInventoryFromPool(pool,stage,0,pc,[],None,1.,False)
            if ok:
                placed += _scatter(pawn,tuple(items),blocked,placed,known)
            if placed>start:
                break
        if placed==start:
            break
    return len(grades),placed,target,tier


class EnemyDrops:
    def __init__(self):
        self._active = {}

    def before(self,pawn,pc,sdk,rules):
        if not rules or pc is None or pawn is None:
            return
        identity,count,names,blocked = rules
        roster = _roster(pawn,pc,identity,count)
        if roster is None:
            return
        key = _address(pawn)
        if key in self._active:
            return
        rows = pawn.ItemPoolList
        size = len(rows)
        if not names or not (size==0 or 5<=size<=64):
            return
        standard = _source(rows,names,blocked) if size else None
        source = _strong_source(pawn,pc,sdk,rows,names,blocked,standard)
        if not source and standard:
            resources,gear,_ = standard
            # Standard gear selectors already apply the party multiplier.
            if gear is not None:
                gear = _roll(gear,gear.ItemPool,.15/count)
            source = (resources,gear,0)
        if not source and size==0 and _empty_enemy(pawn,pc):
            source = (set(),None,0)
        if not source:
            return
        resources,gear,tier = source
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
        self._active[key] = size,signature,previous,resources,rules,tier,roster

    def after(self,pawn,pc=None,sdk=None,rules=None):
        record = self._active.pop(_address(pawn),None)
        if not record:
            return
        size,signature,previous,resources,original,tier,roster = record
        if signature is not None:
            rows = pawn.ItemPoolList
            if len(rows)!=size+1 or _signature(rows[size])!=signature:
                return
            del rows[size]
        if rules!=original or pc is None or sdk is None:
            return
        identity,count,_,blocked = rules
        if _roster(pawn,pc,identity,count)==roster:
            return _multiply(pawn,pc,sdk,previous,resources,count,blocked,tier)
