"""Selection of resident BL2 equipment pools for standard vending machines.

Only terminal pools are eligible. No shared weights, mission tables or inventory
objects are changed. The caller owns the vending machine and performs the draw.
"""
from copy import copy
from random import random
from typing import NamedTuple


_ERRORS = (AttributeError,LookupError,OverflowError,ReferenceError,RuntimeError,TypeError,ValueError)
_SOURCES = {"weapon":"WeaponBalanceDefinition","shield":"InventoryBalanceDefinition",
            "classmod":"ClassModBalanceDefinition","grenade":"InventoryBalanceDefinition"}
_ITEMS = {"WillowWeapon":"weapon","WillowShield":"shield",
          "WillowClassMod":"classmod","WillowGrenadeMod":"grenade"}
_COMMON = "GD_Balance.Weighting.Weight_1_Common"
_TIERS = (("04_Rare","03_Rare"),("05_VeryRare","04_VeryRare"),("06_Legendary","05_Legendary"))
_GRADES = ("blue","purple","legendary","etech")


class _Pool(NamedTuple):
    path: str
    weight: int
    rows: tuple


# The All_06_Legendary weapon selector can lead to mixed DLC/pearl pools.
# Use the six pure families, retaining their relative BL2 weights.
_GUNS = (
    ("Pistols",100,"Pistol","Pistol",(
        ("Bandit","Gub"),("Tediore","Gunerang"),("Dahl","Hornet"),("Vladof","Infinity"),
        ("Torgue","Calla"),("Maliwan","ThunderballFists"),("Jakobs","Maggie"),("Hyperion","LogansGun"))),
    ("AssaultRifles",80,"AssaultRifle","AR",(
        ("Bandit","Madhouse"),("Dahl","Veruc"),("Jakobs","HammerBuster"),
        ("Torgue","KerBlaster"),("Vladof","Sherdifier"))),
    ("SMG",80,"SMG","SMG",(
        ("Bandit","Slagga"),("Tediore","BabyMaker"),("Dahl","Emperor"),
        ("Maliwan","HellFire"),("Hyperion","Bitch"))),
    ("Shotguns",80,"Shotgun","SG",(
        ("Bandit","SledgesShotgun"),("Tediore","Deliverance"),("Torgue","Flakker"),
        ("Jakobs","Striker"),("Hyperion","ConferenceCall"))),
    ("SniperRifles",55,"SniperRifles","Sniper",(
        ("Dahl","Pitchfork"),("Vladof","Lyudmila"),("Maliwan","Volcano"),
        ("Jakobs","Skullmasher"),("Hyperion","Invader"))),
    ("Launchers",20,"Launchers","RL",(
        ("Bandit","BadaBoom"),("Maliwan","Pyrophobia"),("Tediore","Bunny"),
        ("Torgue","Nukem"),("Vladof","Mongol"))),
)


def _weapons(tier,grade):
    for family,weight,package,code,models in _GUNS:
        prefix = f"GD_Weap_{package}.A_Weapons"
        if tier=="06_Legendary":
            rows = [(f"{prefix}_Legendary.{code}_{maker}_5_{name}",_COMMON) for maker,name in models]
        elif tier=="05_VeryRare_Alien":
            # The six resident E-Tech leaves contain 6, 3, 5, 3, 4 and 4 balances.
            rows = [(f"{prefix}.{code}_{maker}_5_Alien",_COMMON)
                    for maker,_ in models if maker not in ("Jakobs","Torgue")]
        else:
            rows = [(f"{prefix}.{code}_{maker}_{grade[1:]}",_COMMON) for maker,_ in models]
            # The observed purple sniper selector also contains four E-tech rows.
            if family=="SniperRifles" and tier=="05_VeryRare":
                rows.extend((f"{prefix}.Sniper_{maker}_5_Alien",None)
                            for maker in ("Dahl","Vladof","Maliwan","Hyperion"))
        yield _Pool(f"GD_Itempools.WeaponPools.Pool_Weapons_{family}_{tier}",weight,tuple(rows))


def _shields(tier,grade):
    root = "GD_Itempools.ShieldPools.Pool_Shields_"
    base = "GD_ItemGrades.Shields.ItemGrade_Gear_Shield_"
    # Each elementary Nova/Spike branch gets one quarter of the family weight.
    for family in ("Standard","Juggernaut","Booster","Impact","Chimera"):
        yield _Pool(root+family+"_"+tier,4,((base+family+"_"+grade,None),))
    if tier=="06_Legendary":
        # Exclude Nova's mixed branch and the unverified legendary Roid balance.
        yield _Pool(root+"SpikeShields_All_"+tier,4,((base+"Spike_Acid_"+grade,None),))
        yield _Pool(root+"Absorption_"+tier,4,tuple((base+"Absorption_"+grade+name,None)
                    for name in ("Shock","Normal")))
    else:
        for family in ("Roid","Absorption"):
            yield _Pool(root+family+"_"+tier,4,((base+family+"_"+grade,None),))
        for family in ("Nova","Spike"):
            for element in ("Corrosive","Explosive","Fire","Shock"):
                part = "Acid" if element=="Corrosive" else element
                yield _Pool(root+family+"Shields_"+element+"_"+tier,1,
                            ((base+family+"_"+part+"_"+grade,None),))


def _classmods(tier,grade):
    weight = "GD_Balance.Weighting.Weight_"+("4_Rare" if tier=="04_Rare" else "5_VeryRare")
    for pack,role,balance in (("","Assassin","Assassin"),("","Merc","Mercenary"),
                              ("","Siren","Siren"),("","Soldier","Soldier"),
                              ("Lilac_","LilacPlayerClass","Psycho"),
                              ("Tulip_","Mechromancer","Mechromancer")):
        path = f"GD_{pack}Itempools.ClassModPools.Pool_ClassMod_{role}_{grade}"
        base = "ClassMods.BalanceDefs" if pack=="Lilac_" else "ItemGrades.ClassMods"
        item = f"GD_{pack}{base}.BalDef_ClassMod_{balance}_{grade}"
        yield _Pool(path,1,((item,weight if role in ("Merc","Siren","Soldier") else None),))


def _grenades(tier,grade):
    if tier=="06_Legendary":
        names = ("BonusPackage","BouncingBonny","Fastball","FireBee","Leech",
                 "Pandemic","Quasar","RollingThunder","StormFront","NastySurprise")
        rows = tuple(("GD_GrenadeMods.A_Item_Legendary.GM_"+name,_COMMON) for name in names)
    else:
        names = ("Standard","Mirv","BouncingBetty","Singularity","AreaEffect","Transfusion")
        rows = tuple((f"GD_GrenadeMods.A_Item.GM_{name}_{grade[1:]}",_COMMON) for name in names)
    yield _Pool("GD_Itempools.GrenadeModPools.Pool_GrenadeMods_"+tier,1,rows)


_POOLS = {kind:tuple(tuple(build(*tier)) for tier in _TIERS) for kind,build in (
    ("weapon",_weapons),("shield",_shields),("classmod",_classmods),("grenade",_grenades))}
_POOLS["weapon"] += (tuple(_weapons("05_VeryRare_Alien","05_Alien")),)
_FAMILY = {gun[0]:i for i,gun in enumerate(_GUNS)}
_SNIPERS = _POOLS["weapon"][1][_FAMILY["SniperRifles"]]
_PURPLE_SNIPERS = tuple(row for row in _SNIPERS.rows if row[0].endswith("_4_VeryRare"))
_BALANCES = {(kind,path.casefold()):name for kind,tiers in _POOLS.items()
             for name,specs in zip(_GRADES,tiers) for spec in specs
             for path,_ in (_PURPLE_SNIPERS if spec is _SNIPERS else spec.rows)}
_LEGENDARY = frozenset(path for (_,path),name in _BALANCES.items() if name=="legendary")


def legendary(item):
    """The engine's numeric rarity varies even within the same colour."""
    return item.DefinitionData.BalanceDefinition._path_name().casefold() in _LEGENDARY


def _path(obj,cls):
    if obj is not None and obj.Class.Name==cls:
        address = obj._get_address()
        if type(address) is int and address>0:
            path = obj._path_name()
            if type(path) is str and path.isascii():
                return path.casefold()


def grade(item):
    """Report only known shop balances, including the E-Tech rows in mixed sniper stock."""
    try:
        kind = _ITEMS[item.Class.Name]
        balance = _path(item.DefinitionData.BalanceDefinition,_SOURCES[kind])
        return _BALANCES.get((kind,balance))
    except _ERRORS:
        return None


def _single(pool):
    # Some SDK surfaces don't expose Quantity. When present it must be static.
    try:
        q = pool.Quantity
    except AttributeError:
        return True
    return (q.BaseValueAttribute is None and q.InitializationDefinition is None
            and type(q.BaseValueConstant) in (int,float) and q.BaseValueConstant==1.
            and type(q.BaseValueScaleConstant) in (int,float) and q.BaseValueScaleConstant==1.)


def _verified(pool,kind,spec):
    return (_path(pool,"ItemPoolDefinition")==spec.path.casefold()
            and _contents(pool,kind,spec.rows))


def _contents(pool,kind,allowed):
    # AutoReady is native on shield and class-mod branches, unlike weapons.
    auto = kind in ("shield","classmod")
    if (pool.bShopsHaveInfiniteQuantity is not False or not _single(pool)
            or pool.bAutoReadyItems is not auto):
        return False
    rows = pool.BalancedItems
    if len(rows)!=len(allowed):
        return False
    expected = {path.casefold():weight for path,weight in allowed}
    for row in rows:
        if row.ItmPoolDefinition is not None or row.bDropOnDeath is not True:
            return False
        path = _path(row.InvBalanceDefinition,_SOURCES[kind])
        if path not in expected:
            return False
        weight = expected.pop(path)
        p = row.Probability
        init = p.InitializationDefinition
        base,scale = p.BaseValueConstant,p.BaseValueScaleConstant
        if (p.BaseValueAttribute is not None or type(scale) not in (int,float) or scale!=1.
                or type(base) not in (int,float) or base!=(0. if weight==_COMMON else 1.)):
            return False
        if weight is None:
            if init is not None:
                return False
        elif _path(init,"AttributeInitializationDefinition")!=weight.casefold():
            return False
    return not expected


def _purple_snipers(sdk,owner,source):
    """Split the verified nine-row leaf without changing any shared BL2 object."""
    if (owner is None or owner.Class.Name!="WillowVendingMachine" or owner.bDeleteMe
            or owner.ShopType!=0 or not owner._get_address()):
        return
    rows = [copy(row) for row in source.BalancedItems
            if _path(row.InvBalanceDefinition,_SOURCES["weapon"]).endswith("_4_veryrare")]
    private = sdk.construct_object("ItemPoolDefinition",owner)
    if (private is None or private.Class.Name!="ItemPoolDefinition" or private.BalancedItems
            or private.bShopsHaveInfiniteQuantity is not False
            or private._get_address()<=0 or private._get_address()==source._get_address()
            or getattr(private,"Outer",owner)!=owner):
        return
    private.Quantity = copy(source.Quantity)
    private.MinGameStageRequirement = source.MinGameStageRequirement
    private.MaxGameStageRequirement = source.MaxGameStageRequirement
    private.bAutoReadyItems = source.bAutoReadyItems
    private.BalancedItems = rows
    if (private.MinGameStageRequirement==source.MinGameStageRequirement
            and private.MaxGameStageRequirement==source.MaxGameStageRequirement
            and _contents(private,"weapon",_PURPLE_SNIPERS)):
        return private


def choose(sdk,kind,featured,*,family=None,tier=None,owner=None):
    """Choose exact stock when tier is supplied. Never downgrade a daily offer."""
    if type(kind) is not str or kind not in _POOLS or type(featured) is not bool:
        return
    if family is not None and (kind!="weapon" or type(family) is not str or family not in _FAMILY):
        return
    if tier is not None:
        if (featured or type(tier) is not str or tier not in ("blue","purple","etech")
                or tier=="etech" and kind!="weapon"):
            return
        tiers = (_GRADES.index(tier),)
    else:
        tiers = (2,) if featured else ((0,1) if random()<.65 else (1,0))
    for index in tiers:
        candidates = _POOLS[kind][index]
        options = list(candidates) if family is None else [candidates[_FAMILY[family]]]
        # Exact requests have no second tier. Try each known path at most
        # once (up to 15 shield leaves). Mixed stock keeps six probes per tier.
        for _ in range(len(options) if len(tiers)==1 else min(6,len(options))):
            draw = random()*sum(opt.weight for opt in options)
            for i,spec in enumerate(options):
                draw -= spec.weight
                if draw<0:
                    break
            options.pop(i)
            try:
                pool = sdk.find_object("WillowGame.ItemPoolDefinition",spec.path)
                if _verified(pool,kind,spec):
                    if tier=="purple" and spec is _SNIPERS:
                        pool = _purple_snipers(sdk,owner,pool)
                        if pool is None:
                            continue
                    return pool
            except _ERRORS:
                continue
