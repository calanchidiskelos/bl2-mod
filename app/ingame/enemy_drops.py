"""Extend only the dying AI's native loot list for the duration of its drop."""
from copy import copy
from math import isfinite

import standard_money as stock


_ALWAYS = stock._RES+"Ammo_All_DropAlways"
_GEAR = stock._BASE+"GeneralItemPools.Pool_GunsAndGear"
_RESOURCES = frozenset((stock._MONEY,stock._BIG,stock._HEALTH,*stock._AMMO,_ALWAYS,
                        stock._RES+"Eridium_Bar",stock._RES+"Eridium_Stick"))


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


def _matches(pawn,pc,identity,count):
    world = pc.WorldInfo
    if (world is None or world.NetMode not in (0,2) or not 3<=count<=6
            or pc.bDeleteMe or pc.Pawn is None or pc.Pawn.bDeleteMe or pc.Pawn.WorldInfo!=world
            or pawn.Class.Name!="WillowAIPawn" or pawn.bDeleteMe or pawn.WorldInfo!=world
            or not world.CommittedPersistentLevel or len(world.PreparingLevelNames)
            or identity!=tuple(map(_address,(pc,pc.Pawn,world,world.CommittedPersistentLevel)))):
        return False
    if world.NetMode==0:
        return count==3
    players = world.GRI.PRIArray
    return (len(players)==count-2 and pc.PlayerReplicationInfo in players
            and all(p is not None for p in players)
            and len({_address(p) for p in players})==len(players))


def _extra(rows,sdk,count,names,blocked):
    # Match the complete standard prefix. The tail can contain quest items,
    # enemy loadout, cosmetics or unique rewards and is never copied.
    paths = []
    for row in rows:
        pool = row.ItemPool
        if pool is None or pool.Class.Name!="ItemPoolDefinition":
            break
        path = pool._path_name()
        paths.append(stock._MONEY if path==stock._BIG else path)
        if len(paths)>=8:
            break
    source = next((items for name,(_,items) in stock._LISTS.items()
                   if name in names and tuple(paths[:len(items)])==items),None)
    if not source:
        return []
    resources,gear = [],None
    for i,name in enumerate(source):
        row = rows[i]
        if _address(row.ItemPool) in blocked:
            continue
        p = row.PoolProbability
        if not (isfinite(p.BaseValueConstant) and 0<=p.BaseValueConstant<=1
                and 0<p.BaseValueScaleConstant<=5):
            continue
        if name in _RESOURCES:
            resources.append(copy(row))
        elif name==_GEAR:
            gear = copy(row)
    if not resources:
        return []
    # The original roll already exists. Independent rolls keep stock level,
    # health and Eridium requirements. Gear selectors already roll x3..x6.
    extra = resources*(count-1)
    try:
        ammo = sdk.find_object("WillowGame.ItemPoolDefinition",_ALWAYS)
    except (ValueError,RuntimeError,LookupError):
        ammo = None
    if (ammo is not None and ammo.Class.Name=="ItemPoolDefinition"
            and ammo._path_name()==_ALWAYS and _address(ammo) not in blocked):
        extra.append(_roll(resources[0],ammo,1.))
    if gear is not None:
        # A separate bonus draw, scaled to avoid multiplying gear twice.
        extra.append(_roll(gear,gear.ItemPool,.15/count))
    return extra


class EnemyDrops:
    def __init__(self):
        self._active = {}

    def before(self,pawn,pc,sdk,rules):
        if not rules or pc is None or pawn is None:
            return
        identity,count,names,blocked = rules
        if not _matches(pawn,pc,identity,count):
            return
        key = _address(pawn)
        if key in self._active:
            return
        rows = pawn.ItemPoolList
        size = len(rows)
        if not 5<=size<=64:
            return
        extra = _extra(rows,sdk,count,names,blocked)
        if not extra:
            return
        # Make independent copies before extending, since the engine may move
        # the array. Keep only scalar signatures for conditional cleanup.
        signatures = tuple(map(_signature,extra))
        self._active[key] = size,signatures
        try:
            rows.extend(extra)
        except Exception:
            self.after(pawn)
            raise
        return len(extra)

    def after(self,pawn):
        record = self._active.pop(_address(pawn),None)
        if record:
            size,signatures = record
            rows = pawn.ItemPoolList
            n = len(rows)-size
            if (0<n<=len(signatures)
                    and all(_signature(rows[size+i])==signatures[i] for i in range(n))):
                del rows[size:]
