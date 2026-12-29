"""Prove each private selector's composition using synthetic terminal BL2 balances."""
from types import SimpleNamespace as Row
import unittest
from unittest.mock import patch

from test_shop_pools import launcher, row, shop
from test_vendors import Actor, pool, vendors


def value(n,init=None):
    return Row(BaseValueConstant=float(n),BaseValueScaleConstant=1.,
               BaseValueAttribute=None,InitializationDefinition=init)


class VendorQuota(unittest.TestCase):
    def setUp(self):
        self.loaded = {}
        self.sdk = Row(find_object=self.find,construct_object=self.construct)
        self.enterContext(patch.object(shop,"random",return_value=0.))

    def find(self,cls,path):
        self.assertEqual(cls,"WillowGame.ItemPoolDefinition")
        return self.loaded.get(path)

    def construct(self,cls,owner):
        self.assertEqual(cls,"ItemPoolDefinition")
        self.assertIs(owner,self.vm)
        obj = pool("private")
        obj.Outer = owner
        return obj

    def stock(self,kind):
        self.vm = Actor("WillowVendingMachine",ShopType=kind)
        source = pool("GD_ItemPools_Shop."+vendors._MODELS[kind][1])
        source.MinGameStageRequirement,source.MaxGameStageRequirement = 4,60
        source.bAutoReadyItems = kind==2
        source.Quantity = (value(1,Actor("AttributeInitializationDefinition",
                                          "GD_Balance.RandomNumbers.Random_03-06"))
                           if kind==1 else value(7))
        source.BalancedItems = [
            Row(InvBalanceDefinition=None,ItmPoolDefinition=pool(path),
                Probability=value(i+1),bDropOnDeath=False)
            for i,(path,_,_) in enumerate(vendors._STOCK[kind])]
        return source

    def leaf(self,path,rows,auto=False):
        obj = pool(path)
        obj.BalancedItems = rows
        obj.Quantity = value(1)
        obj.MinGameStageRequirement,obj.MaxGameStageRequirement = 4,60
        obj.bAutoReadyItems = auto
        self.loaded[path] = obj
        return obj

    def guns(self,*,alien=True):
        # Only the real mixed sniper selector is available for purple.
        # Every other family must use a same-colour fallback or decline.
        blue = launcher("04_Rare")
        self.leaf(blue.path,blue.BalancedItems)
        base = "GD_Weap_SniperRifles.A_Weapons.Sniper_"
        makers = ("Dahl","Vladof","Maliwan","Jakobs","Hyperion")
        rows = [row(base+m+"_4_VeryRare","WeaponBalanceDefinition",shop._COMMON) for m in makers]
        rows += [row(base+m+"_5_Alien","WeaponBalanceDefinition") for m in makers if m!="Jakobs"]
        mixed = self.leaf("GD_Itempools.WeaponPools.Pool_Weapons_SniperRifles_05_VeryRare",rows)
        if alien:
            self.leaf("GD_Itempools.WeaponPools.Pool_Weapons_Launchers_05_VeryRare_Alien",
                      [row("GD_Weap_Launchers.A_Weapons.RL_"+m+"_5_Alien",
                           "WeaponBalanceDefinition",shop._COMMON)
                       for m in ("Bandit","Tediore","Vladof","Maliwan")])
        return mixed

    def supplies(self):
        for tier,grade in (("04_Rare","03_Rare"),("05_VeryRare","04_VeryRare")):
            self.leaf("GD_Itempools.ShieldPools.Pool_Shields_Standard_"+tier,
                      [row("GD_ItemGrades.Shields.ItemGrade_Gear_Shield_Standard_"+grade)],True)
            self.leaf("GD_Itempools.ClassModPools.Pool_ClassMod_Assassin_"+grade,
                      [row("GD_ItemGrades.ClassMods.BalDef_ClassMod_Assassin_"+grade,
                           "ClassModBalanceDefinition")],True)
            self.leaf("GD_Itempools.GrenadeModPools.Pool_GrenadeMods_"+tier,
                      [row("GD_GrenadeMods.A_Item.GM_"+m+"_"+grade[1:],init=shop._COMMON)
                       for m in ("Standard","Mirv","BouncingBetty","Singularity","AreaEffect","Transfusion")])

    def check_plan(self,source,expected,count=None):
        kind = self.vm.ShopType
        before = vars(source.Quantity).copy()
        originals = [r.ItmPoolDefinition for r in source.BalancedItems]
        plan = vendors._plan(self.vm,self.sdk,kind,source,count=count)
        self.assertEqual(len(plan),len(expected))
        for group,(number,colour) in zip(plan,expected):
            self.assertIsNot(group,source)
            self.assertIsNot(group.Quantity,source.Quantity)
            self.assertEqual(vars(group.Quantity),vars(value(number)))
            self.assertEqual(len(group.BalancedItems),len(originals))
            for branch,original in zip(group.BalancedItems,source.BalancedItems):
                self.assertIsNot(branch,original)
                self.assertEqual(branch.Probability,original.Probability)
                leaf = branch.ItmPoolDefinition
                self.assertTrue(leaf.BalancedItems)
                for entry in leaf.BalancedItems:
                    balance = entry.InvBalanceDefinition
                    cls = ("WillowWeapon" if kind==0 else "WillowGrenadeMod" if kind==1 else
                           "WillowClassMod" if balance.Class.Name=="ClassModBalanceDefinition" else "WillowShield")
                    # Give blue, purple and E-Tech identical numeric rarity.
                    item = Actor(cls,RarityLevel=4,DefinitionData=Row(BalanceDefinition=balance))
                    self.assertEqual(shop.grade(item),colour,balance.path)
        self.assertEqual(vars(source.Quantity),before)
        self.assertEqual([r.ItmPoolDefinition for r in source.BalancedItems],originals)

    def test_minimum_is_the_smallest_integer_covering_two_fifths(self):
        for count in range(1,31):
            with self.subTest(count=count):
                required = vendors._minimum(count)
                self.assertIs(type(required),int)
                self.assertGreaterEqual(5*required,2*count)
                self.assertLess(5*(required-1),2*count)

    def test_mixed_snipers_produce_three_true_purples_and_separate_etech(self):
        mixed = self.guns()
        before = [r.InvBalanceDefinition for r in mixed.BalancedItems]
        self.check_plan(self.stock(0),((3,"purple"),(3,"blue"),(1,"etech")))
        self.assertEqual([r.InvBalanceDefinition for r in mixed.BalancedItems],before)
        self.assertEqual(len(before),9)

    def test_missing_etech_preserves_quantity_without_counting_alien_as_purple(self):
        self.guns(alien=False)
        self.check_plan(self.stock(0),((3,"purple"),(4,"blue")))

    def test_missing_blue_uses_purple_for_spare_slots_and_at_most_one_etech(self):
        self.guns()
        del self.loaded["GD_Itempools.WeaponPools.Pool_Weapons_Launchers_04_Rare"]
        self.check_plan(self.stock(0),((6,"purple"),(1,"etech")))

    def test_actual_grade_tally_ignores_supplies_featured_buybacks_and_unknown_lookalikes(self):
        mixed = self.guns()
        def weapon(balance):
            return Actor("WillowWeapon",RarityLevel=4,DefinitionData=Row(BalanceDefinition=balance))
        purple = weapon(mixed.BalancedItems[0].InvBalanceDefinition)
        alien = weapon(mixed.BalancedItems[-1].InvBalanceDefinition)
        unknown = weapon(Actor("WeaponBalanceDefinition","GD_Quest.Sniper_Dahl_4_VeryRare"))
        supply = Actor("WillowUsableItem",RarityLevel=4,DefinitionData=purple.DefinitionData)
        vm = Actor("WillowVendingMachine",ShopInventory=[purple,alien,unknown,supply,None],
                   BuyBackInventory=[purple],FeaturedItem=purple)
        self.assertEqual(vendors._colours(vm),(1,1))

    def test_unknown_sniper_branch_cannot_be_substituted_with_blue_or_etech(self):
        mixed = self.guns()
        mixed.BalancedItems[-1].InvBalanceDefinition.path = "GD_Mission.Reward.Sniper_Dahl_4_VeryRare"
        source = self.stock(0)
        with self.assertRaises(ValueError):
            vendors._plan(self.vm,self.sdk,0,source)

    def test_health_equipment_counts_shields_and_class_mods_together(self):
        self.supplies()
        self.check_plan(self.stock(2),((3,"purple"),(4,"blue")))

    def test_grenade_sizes_round_up_per_refill_without_rerolling_known_counts(self):
        self.supplies()
        source = self.stock(1)
        for n,purple in ((3,2),(4,2),(5,2),(6,3)):
            expected = ((purple,"purple"),(n-purple,"blue"))
            with self.subTest(count=n),patch.object(vendors,"randint",return_value=n) as draw:
                self.check_plan(source,expected,count=n)
                draw.assert_not_called()
                self.check_plan(source,expected)
                draw.assert_called_once_with(3,6)

    def test_grenade_unknown_random_source_or_invalid_count_cannot_trigger_a_new_roll(self):
        self.supplies()
        source = self.stock(1)
        with patch.object(vendors,"randint") as draw:
            for n in (0,2,7,4.,True):
                with self.subTest(count=n),self.assertRaises(ValueError):
                    vendors._plan(self.vm,self.sdk,1,source,count=n)
            source.Quantity.InitializationDefinition.path = "GD_Custom.RandomNumbers.Random_03-06"
            with self.assertRaises(ValueError):
                vendors._plan(self.vm,self.sdk,1,source)
            draw.assert_not_called()
