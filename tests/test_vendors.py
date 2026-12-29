"""Synthetic vendor refills. No BL2 objects, packages or running server required."""
from pathlib import Path
import sys
from types import SimpleNamespace as Row
import unittest
from unittest.mock import Mock, call, patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"app"))
from ingame import vendors


class Actor:
    """Native objects compare by identity, even when all fields are equal."""
    def __init__(self,kind="",path="",**fields):
        self.Class = Row(Name=kind)
        self.path = path
        self.bDeleteMe = False
        self.__dict__.update(fields)

    def _path_name(self):
        return self.path

    def _get_address(self):
        return id(self)


class Slot:
    def __init__(self,pool):
        self._pool = pool
        self.reject = self.fail_after = None

    @property
    def ItemPool(self):
        return self._pool

    @ItemPool.setter
    def ItemPool(self,pool):
        if pool is self.reject:
            raise RuntimeError("refused write")
        self._pool = pool
        if pool is self.fail_after:
            raise RuntimeError("write applied before error")


def pool(path):
    return Actor("ItemPoolDefinition",path,bShopsHaveInfiniteQuantity=False,BalancedItems=[])


class VendorTests(unittest.TestCase):
    def setUp(self):
        self.guard = vendors.Vendors()
        self.addCleanup(self.guard.close)
        self.game = Actor("WillowCoopGameInfo",NumPlayers=2,TravelCountdownTime=0)
        self.world = Actor(NetMode=2,PreparingLevelNames=[],Game=self.game,CommittedPersistentLevel=Actor(),
                           GRI=Actor(PRIArray=[Actor(),Actor()]),NetDriver=Actor(ClientConnections=[Actor()]))
        self.pc = Actor(WorldInfo=self.world,Pawn=Actor(),PlayerReplicationInfo=self.world.GRI.PRIArray[0],
                        bReturningToMenu=False)
        session = tuple(map(id,(self.pc,self.pc.Pawn,self.world,self.world.CommittedPersistentLevel)))
        self.rules = (session,2,frozenset(),frozenset())
        self.sdk = Row(construct_object=Mock(side_effect=lambda kind,outer:pool("private")))
        self.choose = self.enterContext(patch.object(vendors.shop_pools,"choose",autospec=True))
        self.enterContext(patch.object(vendors,"choice",side_effect=lambda categories:categories[0]))
        self.blue,self.legendary = pool("blue"),pool("legendary")
        self.choose.side_effect = lambda sdk,kind,featured,**kw:self.legendary if featured else self.blue
        self.machine(0)

    def machine(self,kind):
        model,inventory,featured,_ = vendors._MODELS[kind]
        self.stock = pool("GD_ItemPools_Shop."+inventory)
        self.offer = pool("GD_ItemPools_Shop."+featured)
        self.stock.Quantity = Row(BaseValueConstant=3.,InitializationDefinition=Actor())
        self.stock.MinGameStageRequirement = 4
        self.stock.MaxGameStageRequirement = 60
        self.stock.bAutoReadyItems = kind==2
        self.children = [pool(path) for path,_,_ in vendors._STOCK[kind]]
        self.stock.BalancedItems = [Row(ItmPoolDefinition=p,InvBalanceDefinition=None,
                                        Probability=Row(BaseValueConstant=i+1),bDropOnDeath=False)
                                    for i,p in enumerate(self.children)]
        self.inventory,self.featured = Slot(self.stock),Slot(self.offer)
        self.supplies = [Slot(pool(name)) for name in ("Ammo","Health","Upgrade")]
        self.supplies[0].ItemPool.bShopsHaveInfiniteQuantity = True
        loot = [Row(ConfigurationName="FeaturedItem",ItemAttachments=[self.featured]),
                Row(ConfigurationName="Inventory",ItemAttachments=[*self.supplies,self.inventory])]
        definition = Actor(path="GD_Balance_Shopping.VendingMachines."+model)
        self.vm = Actor("WillowVendingMachine",WorldInfo=self.world,ShopType=kind,Loot=loot,
                        InteractiveObjectDefinition=definition,InventoryConfigurationName="Inventory",
                        FeaturedItemConfigurationName="FeaturedItem",FormOfCurrency=0,FixedItemCost=-1,
                        FixedFeaturedItemCost=-1,Inventory=[Actor()],BuyBackInventory=[Actor()],FeaturedItem=Actor())

    def begin(self):
        return self.guard.begin(self.vm,lambda:self.pc,self.sdk,self.rules)

    def original(self):
        self.assertIs(self.inventory.ItemPool,self.stock)
        self.assertIs(self.featured.ItemPool,self.offer)
        self.assertEqual([row.ItmPoolDefinition for row in self.stock.BalancedItems],self.children)

    def test_three_cash_vendors_preserve_native_quantities_weights_purchases_and_other_slots(self):
        families = ("AssaultRifles","Launchers","Pistols","Shotguns","SMG","SniperRifles")
        for kind,categories in enumerate((("weapon",)*6,("grenade",)*2,("shield",)*2+("classmod",)*2)):
            with self.subTest(kind=kind):
                self.machine(kind)
                self.choose.reset_mock()
                self.sdk.construct_object.reset_mock()
                items = (self.vm.Inventory[:],self.vm.BuyBackInventory[:],self.vm.FeaturedItem)
                supplies = [slot.ItemPool for slot in self.supplies]
                quantity = self.stock.Quantity
                entries = tuple(self.stock.BalancedItems)
                self.begin()
                calls = [call(self.sdk,categories[0],True)]
                calls.extend(call(self.sdk,c,False,family=families[i] if kind==0 else None)
                             for i,c in enumerate(categories))
                self.assertEqual(self.choose.call_args_list,calls)
                self.sdk.construct_object.assert_called_once_with("ItemPoolDefinition",self.vm)
                self.assertIs(self.featured.ItemPool,self.legendary)
                private = self.inventory.ItemPool
                self.assertIsNot(private,self.stock)
                self.assertEqual(private.Quantity,quantity)
                self.assertIsNot(private.Quantity,quantity)
                self.assertEqual((private.MinGameStageRequirement,private.MaxGameStageRequirement,
                                  private.bAutoReadyItems),(4,60,kind==2))
                self.assertEqual(len(private.BalancedItems),len(entries))
                for i,(source,clone) in enumerate(zip(entries,private.BalancedItems)):
                    self.assertIsNot(source,clone)
                    self.assertIs(source.ItmPoolDefinition,self.children[i])
                    self.assertIs(clone.ItmPoolDefinition,self.blue)
                    self.assertEqual(clone.Probability.BaseValueConstant,i+1)
                    self.assertFalse(clone.bDropOnDeath)
                self.assertEqual([s.ItemPool for s in self.supplies],supplies)
                self.assertEqual((self.vm.Inventory,self.vm.BuyBackInventory,self.vm.FeaturedItem),items)
                # Native purchases made between pre and post must survive restoration.
                purchase = self.vm.Inventory.pop()
                self.vm.BuyBackInventory.append(purchase)
                self.guard.end()
                self.original()
                self.assertEqual(self.vm.Inventory,[])
                self.assertEqual(self.vm.BuyBackInventory,items[1]+[purchase])
                self.assertIs(self.vm.FeaturedItem,items[2])
                self.assertEqual([s.ItemPool for s in self.supplies],supplies)

    def test_nested_reset_and_generation_restore_only_at_outer_post_or_close(self):
        self.begin()
        private = self.inventory.ItemPool
        self.begin()
        self.guard.end()
        self.assertIs(self.inventory.ItemPool,private)
        self.assertIs(self.featured.ItemPool,self.legendary)
        self.sdk.construct_object.assert_called_once()
        self.guard.end()
        self.original()
        self.begin()
        self.begin()
        self.guard.close()
        self.guard.end()
        self.original()

    def test_wrong_world_special_currency_travel_and_unverified_tables_do_not_roll(self):
        for obj,key,value in ((self.vm,"WorldInfo",Actor()),(self.vm,"FormOfCurrency",1),
                              (self.vm,"FixedItemCost",15),(self.vm,"FixedFeaturedItemCost",20),
                              (self.vm,"ShopType",2),(self.vm.InteractiveObjectDefinition,"path","Mission"),
                              (self.vm,"InventoryConfigurationName","Quest"),(self.vm,"bDeleteMe",True),
                              (self.game,"TravelCountdownTime",3),(self.game,"NumPlayers",3),
                              (self.pc,"Pawn",Actor()),(self.world,"NetMode",3),
                              (self.stock,"bShopsHaveInfiniteQuantity",True),(self.offer,"path","Unknown"),
                              (self.vm,"Loot",self.vm.Loot*2),(self.vm.Loot[0],"ItemAttachments",[self.featured]*2)):
            with self.subTest(key=key),patch.object(obj,key,value):
                self.begin()
                self.original()
                self.guard.end()
        for rules in (None,(*self.rules[:3],{id(self.stock)}),(*self.rules[:3],{id(self.offer)})):
            with patch.object(self,"rules",rules):
                self.begin()
                self.original()
                self.guard.end()
        self.choose.assert_not_called()
        self.sdk.construct_object.assert_not_called()

    def test_stock_and_offer_fall_back_independently_or_both_remain_native(self):
        self.machine(2)
        self.choose.side_effect = lambda sdk,kind,featured,**kw:None if featured else self.blue
        self.begin()
        self.assertEqual(self.choose.call_args_list[:2],[call(self.sdk,"shield",True),call(self.sdk,"classmod",True)])
        self.assertIs(self.featured.ItemPool,self.offer)
        self.assertIsNot(self.inventory.ItemPool,self.stock)
        self.guard.end()
        self.original()
        self.choose.side_effect = lambda sdk,kind,featured,**kw:None if kind=="classmod" else self.legendary
        self.begin()
        self.assertIs(self.inventory.ItemPool,self.stock)
        self.assertIs(self.featured.ItemPool,self.legendary)
        self.guard.end()
        self.original()
        self.choose.side_effect = None
        self.choose.return_value = None
        self.begin()
        self.original()
        self.guard.end()

    def test_family_fallback_and_rejection_of_shared_object_as_private_copy(self):
        def roll(sdk,kind,featured,*,family=None):
            if family!="Launchers":
                return self.legendary if featured else self.blue
        self.choose.side_effect = roll
        self.sdk.construct_object.side_effect = lambda *args:self.stock
        self.begin()
        self.choose.assert_has_calls([call(self.sdk,"weapon",False,family="Launchers"),
                                     call(self.sdk,"weapon",False)])
        self.assertIs(self.inventory.ItemPool,self.stock)
        self.assertIs(self.featured.ItemPool,self.legendary)
        self.guard.end()
        self.original()

    def test_revalidate_after_construction_and_reject_nonstandard_stock(self):
        def stale(*args):
            self.world.PreparingLevelNames.append("Next")
            return pool("private")
        self.sdk.construct_object.side_effect = stale
        for row,key,value in ((self.stock.BalancedItems[0],"InvBalanceDefinition",Actor()),
                              (self.children[-1],"path","Other")):
            with patch.object(row,key,value):
                self.begin()
                self.assertIs(self.inventory.ItemPool,self.stock)
                self.assertIs(self.featured.ItemPool,self.legendary)
                self.guard.end()
                self.original()
        self.sdk.construct_object.assert_not_called()
        self.begin()
        self.sdk.construct_object.assert_called_once()
        self.original()
        self.guard.end()

    def test_partial_write_rolls_back_both_attachments_and_allows_retry(self):
        self.featured.fail_after = self.legendary
        self.begin()
        self.original()
        self.guard.end()
        self.featured.fail_after = None
        self.begin()
        self.assertIs(self.featured.ItemPool,self.legendary)
        self.guard.end()
        self.original()

    def test_failed_restore_suspends_future_swaps_and_preserves_third_party_changes(self):
        self.begin()
        foreign = self.featured.ItemPool = pool("external")
        self.inventory.reject = self.stock
        self.assertIn("sospeso",self.guard.end())
        self.assertIs(self.featured.ItemPool,foreign)
        self.inventory.reject = None
        self.inventory.ItemPool = self.stock
        self.featured.ItemPool = self.offer
        self.begin()
        self.original()
        self.guard.end()
        self.sdk.construct_object.assert_called_once()
