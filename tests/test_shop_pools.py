"""Resident vending selector fixtures. No game, packages or live data files required."""
from pathlib import Path
import sys
from types import SimpleNamespace as Obj
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"app"))
from ingame import shop_pools as shop


_WEIGHT = "GD_Balance.Weighting.Weight_1_Common"
_LAUNCHER = "GD_Itempools.WeaponPools.Pool_Weapons_Launchers_"
_SHIELD = "GD_Itempools.ShieldPools.Pool_Shields_"
_SHIELD_ITEM = "GD_ItemGrades.Shields.ItemGrade_Gear_Shield_"


def asset(cls,name,**attrs):
    obj = Obj(Class=Obj(Name=cls),path=name,**attrs)
    obj._get_address = lambda:id(obj)
    obj._path_name = lambda:obj.path
    return obj


def row(name,cls="InventoryBalanceDefinition",init=None):
    weight = asset("AttributeInitializationDefinition",init) if init else None
    prob = Obj(BaseValueAttribute=None,InitializationDefinition=weight,
               BaseValueConstant=0. if init==_WEIGHT else 1.,BaseValueScaleConstant=1.)
    return Obj(ItmPoolDefinition=None,InvBalanceDefinition=asset(cls,name),bDropOnDeath=True,Probability=prob)


def pool(path,rows,auto=False):
    return asset("ItemPoolDefinition",path,BalancedItems=rows,
                 bShopsHaveInfiniteQuantity=False,bAutoReadyItems=auto)


def launcher(tier):
    makers = ("Bandit","Tediore","Vladof","Maliwan","Torgue")
    if tier=="06_Legendary":
        prefix = "GD_Weap_Launchers.A_Weapons_Legendary.RL_"
        models = ("Bandit_5_BadaBoom","Tediore_5_Bunny","Vladof_5_Mongol",
                  "Maliwan_5_Pyrophobia","Torgue_5_Nukem")
    else:
        prefix = "GD_Weap_Launchers.A_Weapons.RL_"
        grade = "_3_Rare" if tier=="04_Rare" else "_4_VeryRare"
        models = [maker+grade for maker in makers]
    return pool(_LAUNCHER+tier,[row(prefix+name,"WeaponBalanceDefinition",_WEIGHT) for name in models])


class ShopPoolTests(unittest.TestCase):
    def setUp(self):
        self.pools = {}
        def find(cls,path):
            self.assertEqual(cls,"WillowGame.ItemPoolDefinition")
            return self.pools.get(path)
        self.sdk = Obj(find_object=Mock(side_effect=find))
        self.draw = self.enterContext(patch.object(shop,"random",return_value=.999))

    def put(self,obj):
        self.pools[obj.path] = obj
        return obj

    def test_invalid_requests_never_access_sdk(self):
        for kind,featured in (("weapon",1),("grenade",None),("ammo",True),
                              ("relic",False),("buyback",False),([],True)):
            self.assertIsNone(shop.choose(self.sdk,kind,featured))
        self.sdk.find_object.assert_not_called()
        self.draw.assert_not_called()

    def test_stock_weights_and_featured_are_separate(self):
        blue,purple,orange = [self.put(launcher(t)) for t in ("04_Rare","05_VeryRare","06_Legendary")]
        self.draw.side_effect = [.64999,.999,.65,.999,.999]
        self.assertIs(shop.choose(self.sdk,"weapon",False),blue)
        self.assertIs(shop.choose(self.sdk,"weapon",False),purple)
        self.assertIs(shop.choose(self.sdk,"weapon",True),orange)
        self.assertEqual(self.sdk.find_object.call_count,3)

    def test_unavailable_stock_can_fall_back_but_never_downgrades_featured(self):
        blue = self.put(launcher("04_Rare"))
        self.assertIs(shop.choose(self.sdk,"weapon",False),blue)
        self.sdk.find_object.reset_mock()
        self.assertIsNone(shop.choose(self.sdk,"weapon",True))
        calls = [call.args[1] for call in self.sdk.find_object.call_args_list]
        self.assertEqual(len(set(calls)),6)
        self.assertTrue(all(name.endswith("_06_Legendary") and "_All_" not in name for name in calls))

    def test_stock_preserves_the_named_weapon_family_even_across_tier_fallback(self):
        blue = self.put(launcher("04_Rare"))
        for family in ("AssaultRifles","Launchers","Pistols","Shotguns","SMG","SniperRifles"):
            self.sdk.find_object.reset_mock()
            result = shop.choose(self.sdk,"weapon",False,family=family)
            self.assertIs(result,blue if family=="Launchers" else None)
            names = [c.args[1] for c in self.sdk.find_object.call_args_list]
            self.assertEqual(names,["GD_Itempools.WeaponPools.Pool_Weapons_"+family+"_"+tier
                                    for tier in ("05_VeryRare","04_Rare")])
        purple = self.put(launcher("05_VeryRare"))
        self.assertIs(shop.choose(self.sdk,"weapon",False,family="Launchers"),purple)
        self.assertIsNone(shop.choose(self.sdk,"weapon",True,family="Launchers"))
        self.sdk.find_object.reset_mock()
        for kind,family in (("shield","Launchers"),("weapon","All"),("weapon",[]),("weapon","Mission")):
            self.assertIsNone(shop.choose(self.sdk,kind,False,family=family))
        self.sdk.find_object.assert_not_called()

    def test_no_combined_dlc_selector_or_nested_mission_rows(self):
        target = self.put(launcher("06_Legendary"))
        leaf = target.BalancedItems[0]
        bal,p = leaf.InvBalanceDefinition,leaf.Probability
        for obj,field,value in (
                (target,"path","GD_Gladiolus_Itempools.WeaponPools.Pool_Weapons_Launchers_07_LegendaryPlusPearl"),
                (target.Class,"Name","KeyedItemPoolDefinition"),
                (target,"bAutoReadyItems",True),(target,"bShopsHaveInfiniteQuantity",True),
                (target,"BalancedItems",target.BalancedItems[:-1]),
                (target,"BalancedItems",[target.BalancedItems[1],*target.BalancedItems[1:]]),
                (leaf,"ItmPoolDefinition",target),(leaf,"bDropOnDeath",False),
                (bal,"path","GD_Mission.Reward.RL_Bandit_5_BadaBoom"),
                (bal.Class,"Name","InventoryBalanceDefinition"),(bal,"_get_address",lambda:0),
                (p,"BaseValueConstant",1.),(p,"BaseValueScaleConstant",0.),
                (p,"BaseValueAttribute",bal),(p,"InitializationDefinition",None),
                (p.InitializationDefinition,"path","GD_Quest.Weighting.Weight_1_Common")):
            with self.subTest(field=field),patch.object(obj,field,value):
                self.assertIsNone(shop.choose(self.sdk,"weapon",True))
        self.assertIs(shop.choose(self.sdk,"weapon",True),target)

    def test_purple_sniper_accepts_only_the_four_stock_alien_variants(self):
        prefix = "GD_Weap_SniperRifles.A_Weapons.Sniper_"
        makers = ("Dahl","Vladof","Maliwan","Jakobs","Hyperion")
        rows = [row(prefix+maker+"_4_VeryRare","WeaponBalanceDefinition",_WEIGHT) for maker in makers]
        rows += [row(prefix+maker+"_5_Alien","WeaponBalanceDefinition") for maker in makers if maker!="Jakobs"]
        target = self.put(pool("GD_Itempools.WeaponPools.Pool_Weapons_SniperRifles_05_VeryRare",rows))
        self.assertIs(shop.choose(self.sdk,"weapon",False),target)
        rows[-1].InvBalanceDefinition.path = prefix+"Jakobs_5_Alien"
        self.assertIsNone(shop.choose(self.sdk,"weapon",False))

    def test_shields_keep_native_flags_and_only_known_legendary_rows(self):
        blue = self.put(pool(_SHIELD+"Standard_04_Rare",[row(_SHIELD_ITEM+"Standard_03_Rare")],True))
        self.draw.return_value = 0.
        self.assertIs(shop.choose(self.sdk,"shield",False),blue)
        blue.bAutoReadyItems = False
        self.assertIsNone(shop.choose(self.sdk,"shield",False))
        self.draw.return_value = .999
        rows = [row(_SHIELD_ITEM+"Absorption_05_Legendary"+name) for name in ("Normal","Shock")]
        orange = self.put(pool(_SHIELD+"Absorption_06_Legendary",rows,True))
        self.assertIs(shop.choose(self.sdk,"shield",True),orange)
        rows[-1].InvBalanceDefinition.path = _SHIELD_ITEM+"Nova_Explosive_DeadlyBloom"
        self.assertIsNone(shop.choose(self.sdk,"shield",True))

    def test_daily_shield_finds_the_only_resident_pool_on_the_seventh_draw(self):
        # A high draw takes the last remaining candidate, leaving Standard last.
        self.draw.return_value = .999
        standard = self.put(pool(_SHIELD+"Standard_06_Legendary",
                                 [row(_SHIELD_ITEM+"Standard_05_Legendary")],True))
        self.assertIs(shop.choose(self.sdk,"shield",True),standard)
        names = [c.args[1] for c in self.sdk.find_object.call_args_list]
        self.assertEqual(len(names),7)
        self.assertEqual(names[-1],standard.path)
        self.assertTrue(all(name.startswith(_SHIELD) and name.endswith("_06_Legendary") for name in names))

    def test_named_class_mod_balances_and_weights(self):
        merc = row("GD_ItemGrades.ClassMods.BalDef_ClassMod_Mercenary_03_Rare",
                   "ClassModBalanceDefinition","GD_Balance.Weighting.Weight_4_Rare")
        blue = self.put(pool("GD_Itempools.ClassModPools.Pool_ClassMod_Merc_03_Rare",[merc],True))
        self.draw.return_value = .2
        self.assertIs(shop.choose(self.sdk,"classmod",False),blue)
        merc.Probability.InitializationDefinition = None
        self.assertIsNone(shop.choose(self.sdk,"classmod",False))
        psycho = row("GD_Lilac_ClassMods.BalanceDefs.BalDef_ClassMod_Psycho_05_Legendary",
                     "ClassModBalanceDefinition")
        orange = self.put(pool("GD_Lilac_Itempools.ClassModPools.Pool_ClassMod_LilacPlayerClass_05_Legendary",
                               [psycho],True))
        self.assertIs(shop.choose(self.sdk,"classmod",True),orange)
        psycho.InvBalanceDefinition.path = "GD_ItemGrades.ClassMods.BalDef_ClassMod_Siren_05_Legendary"
        self.assertIsNone(shop.choose(self.sdk,"classmod",True))

    def test_grenade_mods_never_accept_ammo_or_unverified_extras(self):
        names = ("Standard","Mirv","BouncingBetty","Singularity","AreaEffect","Transfusion")
        rows = [row("GD_GrenadeMods.A_Item.GM_"+name+"_4_VeryRare",init=_WEIGHT) for name in names]
        purple = self.put(pool("GD_Itempools.GrenadeModPools.Pool_GrenadeMods_05_VeryRare",rows))
        self.assertIs(shop.choose(self.sdk,"grenade",False),purple)
        rows[0].InvBalanceDefinition.path = "GD_ItemGrades.Ammo.ItemGrade_Ammo_Grenade"
        self.assertIsNone(shop.choose(self.sdk,"grenade",False))
        self.assertIsNone(shop.choose(self.sdk,"grenade",True))

    def test_missing_or_stale_objects_never_trigger_global_search_or_unbounded_reads(self):
        self.sdk.find_object.side_effect = ReferenceError
        for kind,daily_count in (("weapon",6),("shield",7),("grenade",1),("classmod",6)):
            for featured in (False,True):
                self.sdk.find_object.reset_mock()
                self.assertIsNone(shop.choose(self.sdk,kind,featured))
                names = [c.args[1] for c in self.sdk.find_object.call_args_list]
                self.assertEqual(len(names),len(set(names)))
                if featured:
                    self.assertEqual(len(names),daily_count)
                else:
                    self.assertLessEqual(len(names),12)
