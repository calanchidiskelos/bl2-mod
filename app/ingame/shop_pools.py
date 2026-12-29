"""Read-only selection of resident BL2 equipment pools for standard vending machines.

Only terminal pools are eligible. No shared weights, mission tables or inventory
objects are changed. The caller owns the vending machine and performs the draw.
"""
from random import random
from typing import NamedTuple


_ERRORS = (AttributeError,LookupError,OverflowError,ReferenceError,RuntimeError,TypeError,ValueError)
_SOURCES = {"weapon":"WeaponBalanceDefinition","shield":"InventoryBalanceDefinition",
            "classmod":"ClassModBalanceDefinition","grenade":"InventoryBalanceDefinition"}
_COMMON = "GD_Balance.Weighting.Weight_1_Common"
_TIERS = (("04_Rare","03_Rare"),("05_VeryRare","04_VeryRare"),("06_Legendary","05_Legendary"))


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
_FAMILY = {gun[0]:i for i,gun in enumerate(_GUNS)}
_LEGENDARY = frozenset(path.casefold() for tiers in _POOLS.values()
                       for spec in tiers[2] for path,_ in spec.rows)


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


def _verified(pool,kind,spec):
    # AutoReady is native on shield and class-mod branches, unlike weapons.
    auto = kind in ("shield","classmod")
    if (_path(pool,"ItemPoolDefinition")!=spec.path.casefold()
            or pool.bShopsHaveInfiniteQuantity is not False
            or pool.bAutoReadyItems is not auto):
        return False
    rows = pool.BalancedItems
    if len(rows)!=len(spec.rows):
        return False
    expected = {path.casefold():weight for path,weight in spec.rows}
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


def choose(sdk,kind,featured,*,family=None):
    """Keep a requested gun family across stock tiers. Never downgrade the daily offer."""
    if type(kind) is not str or kind not in _POOLS or type(featured) is not bool:
        return
    if family is not None and (kind!="weapon" or type(family) is not str or family not in _FAMILY):
        return
    tiers = (2,) if featured else ((0,1) if random()<.65 else (1,0))
    for tier in tiers:
        candidates = _POOLS[kind][tier]
        options = list(candidates) if family is None else [candidates[_FAMILY[family]]]
        # The daily offer has just one tier. Check all known candidates (up
        # to seven for shields). Stock keeps its six probes per tier because
        # it is drawn repeatedly and has a second tier to fall back on.
        for _ in range(min(7 if featured else 6,len(options))):
            draw = random()*sum(opt.weight for opt in options)
            for i,spec in enumerate(options):
                draw -= spec.weight
                if draw<0:
                    break
            options.pop(i)
            try:
                pool = sdk.find_object("WillowGame.ItemPoolDefinition",spec.path)
                if _verified(pool,kind,spec):
                    return pool
            except _ERRORS:
                continue
