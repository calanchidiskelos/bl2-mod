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
        self.AttachmentPointName = "None"
        self.PoolProbability = Row(BaseValueConstant=1.,BaseValueScaleConstant=1.,
                                   InitializationDefinition=None,BaseValueAttribute=None)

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
        init = Actor("AttributeInitializationDefinition","GD_Balance.RandomNumbers.Random_03-06")
        self.stock.Quantity = Row(BaseValueConstant=1. if kind==1 else 7.,BaseValueScaleConstant=1.,
                                  BaseValueAttribute=None,InitializationDefinition=init if kind==1 else None)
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
        self.assertEqual(self.vm.Loot[1].ItemAttachments,[*self.supplies,self.inventory])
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
                with patch.object(vendors,"randint",return_value=6):
                    self.begin()
                calls = [call(self.sdk,categories[0],True)]
                tiers = ("purple","etech","blue") if kind==0 else ("purple","blue")
                for tier in tiers:
                    calls.extend(call(self.sdk,c,False,family=families[i] if kind==0 else None,
                                      tier=tier,owner=self.vm) for i,c in enumerate(categories))
                self.assertEqual(self.choose.call_args_list,calls)
                self.assertEqual(self.sdk.construct_object.call_args_list,
                                 [call("ItemPoolDefinition",self.vm)]*len(tiers))
                self.assertIs(self.featured.ItemPool,self.legendary)
                private = self.inventory.ItemPool
                self.assertIsNot(private,self.stock)
                self.assertIs(self.stock.Quantity,quantity)
                batches = self.vm.Loot[1].ItemAttachments[len(supplies):]
                self.assertEqual([slot.ItemPool.Quantity.BaseValueConstant for slot in batches],
                                 ([3,3,1],[3,3],[3,4])[kind])
                self.assertTrue(all(slot.ItemPool.Quantity.InitializationDefinition is None for slot in batches))
                self.assertEqual(quantity.BaseValueConstant,1. if kind==1 else 7.)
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
        self.assertEqual(self.sdk.construct_object.call_count,3)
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
        def roll(sdk,kind,featured,*,family=None,**kw):
            if family!="Launchers":
                return self.legendary if featured else self.blue
        self.choose.side_effect = roll
        self.sdk.construct_object.side_effect = lambda *args:self.stock
        self.begin()
        self.choose.assert_has_calls([call(self.sdk,"weapon",False,family="Launchers",
                                           tier="purple",owner=self.vm),
                                     call(self.sdk,"weapon",False,tier="purple",owner=self.vm)])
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
        self.assertEqual(self.sdk.construct_object.call_count,3)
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
        self.assertEqual(self.sdk.construct_object.call_count,3)

    def loaded(self,kind=2):
        self.machine(kind)
        self.sdk.weak = lambda obj:lambda:obj
        self.pc.IsLoadingMoviePlaying = self.pc.IsPaused = lambda:False
        self.pc.bDeleteMe = False
        for i,pri in enumerate(self.world.GRI.PRIArray):
            pri.Owner = self.pc if i==0 else Actor(WorldInfo=self.world,Pawn=Actor(),bReturningToMenu=False)
            pri.Owner.Pawn.Controller = pri.Owner
            pri.bIsSaving,pri.bSaveGameLoaded,pri.bGFxMenuOpen = False,True,0
        self.user = self.world.GRI.PRIArray[1].Owner.Pawn
        self.vm.BuyBackInventory = []
        self.vm.LastInventoryResetTime = 0.
        gear = ("WillowWeapon","WillowGrenadeMod","WillowShield")[kind]
        self.vm.ShopInventory = [Actor(gear,RarityLevel=1) for _ in range(7 if kind==0 else 5)]
        if kind==2:
            self.vm.ShopInventory.extend([Actor("WillowClassMod",RarityLevel=1),Actor(gear,RarityLevel=1)])
        self.vm.ShopInventory.append(Actor("WillowUsableItem",RarityLevel=1))
        self.vm.ShopInventory += [None]*(30-len(self.vm.ShopInventory))
        self.vm.FeaturedItem = Actor(gear,RarityLevel=2,DefinitionData=Row(BalanceDefinition=Actor(path="ordinary")))
        self.vm.ResetInventory = Mock(side_effect=self.refill)

    def refill(self):
        self.assertIs(self.featured.ItemPool,self.legendary)
        self.assertIsNot(self.inventory.ItemPool,self.stock)
        self.begin()  # The engine can emit ResetInventory and GenerateInventory synchronously.
        self.begin()
        try:
            for row in self.vm.ShopInventory:
                if row and row.Class.Name!="WillowUsableItem":
                    row.RarityLevel = 3
            self.vm.FeaturedItem.RarityLevel = 9
            self.vm.FeaturedItem.DefinitionData.BalanceDefinition = Actor(path=(
                "GD_Weap_Launchers.A_Weapons_Legendary.RL_Tediore_5_Bunny",
                "GD_GrenadeMods.A_Item_Legendary.GM_Leech",
                "GD_ItemGrades.Shields.ItemGrade_Gear_Shield_Chimera_05_Legendary")[self.vm.ShopType])
            self.vm.LastInventoryResetTime += 42.
        finally:
            self.guard.end()
            self.guard.end()

    def open_shop(self):
        return self.guard.opening(self.vm,self.user,lambda:self.pc,self.sdk,self.rules)

    def early(self):
        self.guard.begin(self.vm,lambda:self.pc,self.sdk,None)
        self.guard.end()

    def service(self):
        return self.guard.service(lambda:self.pc,self.sdk,self.rules)

    def test_first_inventory_during_loading_is_recovered_once_after_profile_ready(self):
        self.loaded()
        with patch.object(vendors,"monotonic",return_value=1.) as clock:
            self.early()
            self.early()
            self.assertEqual(vendors._inventory(self.vm,2),(7,7,2))
            with patch.object(self,"rules",None):
                self.service()
            self.world.GRI.PRIArray[1].bGFxMenuOpen = 1
            clock.return_value += 1
            self.service()
            self.vm.ResetInventory.assert_not_called()
            self.world.GRI.PRIArray[1].bGFxMenuOpen = 0
            clock.return_value += 1
            self.assertIn("7/7",self.service())
            self.assertFalse(self.guard.pending(10.))
            self.assertEqual(vendors._inventory(self.vm,2),(7,0,9))
            self.assertEqual(self.vm.ShopInventory[7].RarityLevel,1)
            self.open_shop()
            self.vm.ResetInventory.assert_called_once_with()
            self.original()

    def test_first_use_without_initial_callback_and_no_reroll_on_purchase_or_reopen(self):
        for kind in range(3):
            self.loaded(kind)
            self.open_shop()
            self.assertEqual(vendors._inventory(self.vm,kind)[1:],(0,9))
            self.assertTrue(vendors.shop_pools.legendary(self.vm.FeaturedItem))
            self.vm.ShopInventory[0].RarityLevel = 1
            self.vm.ShopInventory[2] = None
            self.vm.FeaturedItem = None
            self.open_shop()
            self.vm.ResetInventory.assert_called_once_with()
            self.original()

    def test_low_daily_alone_and_stock_alone_are_detected_and_valid_stock_is_kept(self):
        for low,offer in ((False,2),(False,5),(True,9),(False,9)):
            self.loaded(1)
            self.vm.FeaturedItem.RarityLevel = offer
            if offer==9:
                self.vm.FeaturedItem.DefinitionData.BalanceDefinition.path = "GD_GrenadeMods.A_Item_Legendary.GM_Leech"
            if not low:
                for i,item in enumerate(self.vm.ShopInventory[:5]):
                    item.RarityLevel = 4 if i<2 else 3
                    item.DefinitionData = Row(BalanceDefinition=Actor("InventoryBalanceDefinition",
                        "GD_GrenadeMods.A_Item.GM_Standard_"+("4_VeryRare" if i<2 else "3_Rare")))
            self.open_shop()
            self.assertEqual(self.vm.ResetInventory.call_count,int(low or offer!=9))
            self.original()

    def test_no_refill_if_last_item_is_missing_from_fixed_stock(self):
        for kind in (0,2):
            self.loaded(kind)
            del self.vm.ShopInventory[6]
            self.open_shop()
            self.vm.ResetInventory.assert_not_called()
            self.original()

    def test_already_legendary_with_only_blue_grenades_needs_one_correction(self):
        self.loaded(1)
        self.vm.FeaturedItem.RarityLevel = 9
        self.vm.FeaturedItem.DefinitionData.BalanceDefinition.path = "GD_GrenadeMods.A_Item_Legendary.GM_Leech"
        for item in self.vm.ShopInventory[:5]:
            item.RarityLevel = 3
            item.DefinitionData = Row(BalanceDefinition=Actor("InventoryBalanceDefinition",
                "GD_GrenadeMods.A_Item.GM_Standard_3_Rare"))
        self.assertIn("quota viola non raggiunta 0/5",self.open_shop())
        self.open_shop()
        self.vm.ResetInventory.assert_called_once_with()
        self.original()

    def test_native_append_and_failure_on_second_group_are_reversible(self):
        class Rows(list):
            def emplace_struct(self):
                row = Slot(None)
                row.PoolProbability.BaseValueScaleConstant = 0.
                self.append(row)
                if fail and len(self)==6:
                    raise RuntimeError("failed after resize")
        for fail in (True,False):
            self.machine(0)
            config = self.vm.Loot[1]
            rows = config.ItemAttachments = Rows(config.ItemAttachments)
            self.begin()
            self.assertEqual(len(rows),4 if fail else 6)
            self.assertTrue(all(vendors._certain(row) for row in rows[4:]))
            self.guard.end()
            self.original()

    def test_unknown_attachment_is_not_removed_on_unwind(self):
        self.begin()
        rows = self.vm.Loot[1].ItemAttachments
        other = pool("third party")
        rows[-1].ItemPool = other
        self.assertIn("sospeso",self.guard.end())
        self.assertIs(rows[-1].ItemPool,other)
        self.assertIs(self.inventory.ItemPool,self.stock)
        self.assertIs(self.featured.ItemPool,self.offer)

    def test_no_initial_reset_during_trade_use_or_loading_or_when_stock_is_incomplete(self):
        for detail in ("shop","saving","sale","currency","buyback","travel","user","profile","unknown","empty"):
            with self.subTest(detail=detail):
                self.loaded()
                self.early()
                if detail=="shop": self.pc.bIsShopping = True
                if detail=="saving": self.pc.PlayerReplicationInfo.bIsSaving = True
                if detail=="sale": self.vm.FeaturedItem = None
                if detail=="currency": self.vm.FormOfCurrency = 1
                if detail=="buyback": self.vm.BuyBackInventory = [Actor()]
                if detail=="travel": self.game.TravelCountdownTime = 3
                if detail=="user": self.user = Actor()
                if detail=="unknown": self.vm.ShopInventory[0] = Actor("Unknown",RarityLevel=1)
                if detail=="empty": self.vm.ShopInventory = [None]*30
                with patch.object(self,"rules",None if detail=="profile" else self.rules):
                    self.open_shop()
                self.game.TravelCountdownTime = 0
                self.pc.bIsShopping = self.pc.PlayerReplicationInfo.bIsSaving = False
                self.service()
                self.open_shop()
                self.vm.ResetInventory.assert_not_called()
                self.original()

    def test_partial_pool_failure_does_not_force_a_new_inventory(self):
        self.loaded()
        self.sdk.construct_object.side_effect = RuntimeError
        self.open_shop()
        self.vm.ResetInventory.assert_not_called()
        self.original()

    def test_incomplete_deferred_stock_does_not_consume_first_open(self):
        self.loaded()
        self.early()
        with patch.object(self.vm,"ShopInventory",[]):
            self.service()
        self.open_shop()
        self.vm.ResetInventory.assert_called_once_with()

    def test_interaction_inside_generation_cancels_pending_recovery(self):
        self.loaded()
        self.early()
        self.begin()
        self.open_shop()
        self.guard.end()
        self.service()
        self.open_shop()
        self.vm.ResetInventory.assert_not_called()
        self.original()

    def test_changed_identity_with_same_rarity_or_sold_slot_blocks_refresh(self):
        self.loaded()
        def swap(kind,owner):
            owner.FeaturedItem = Actor("WillowShield",RarityLevel=2)
            return pool("private")
        self.sdk.construct_object.side_effect = swap
        self.open_shop()
        self.vm.ResetInventory.assert_not_called()
        self.original()
        self.loaded()
        self.sdk.construct_object.side_effect = lambda kind,owner:pool("private")
        self.vm.ShopInventory[2] = None
        self.open_shop()
        self.vm.ResetInventory.assert_not_called()

    def test_failed_native_call_restores_both_and_never_retries_the_same_stock(self):
        self.loaded()
        self.vm.ResetInventory.side_effect = RuntimeError
        self.open_shop()
        self.open_shop()
        self.vm.ResetInventory.assert_called_once()
        self.original()
        self.assertFalse(self.guard._frames)

    def test_expired_and_wrong_map_references_never_reach_a_vendor(self):
        self.loaded()
        with patch.object(vendors,"monotonic",return_value=1.) as clock:
            self.early()
            clock.return_value += 61
            self.service()
            self.early()
            self.vm.WorldInfo = Actor()
            clock.return_value += 1
            self.service()
            self.assertFalse(self.guard.pending(99.))
            self.vm.ResetInventory.assert_not_called()

    def test_map_snapshot_recovers_all_three_even_without_a_native_event(self):
        with patch.object(vendors,"monotonic",return_value=1.) as clock:
            for kind in range(3):
                self.loaded(kind)
                vm = self.vm
                vm.path = f"Cove_P.TheWorld:PersistentLevel.WillowVendingMachine_{kind}"
                self.sdk.find_object = Mock(return_value=vm)
                index = self.rules[0],((id(vm),vm.path),)
                self.guard.observe(index)
                clock.return_value += 1
                self.assertIn("leggendaria",self.service())
                self.sdk.find_object.assert_called_once_with("WillowGame.WillowVendingMachine",vm.path)
                self.guard.observe(index)
                self.assertFalse(self.guard.pending(1000.))
                self.open_shop()
                vm.ResetInventory.assert_called_once()
                self.assertEqual(vendors._inventory(vm,kind)[1:],(0,9))
                self.original()

    def test_warmup_retries_missing_pools_without_consuming_or_repeating_a_refresh(self):
        for kind in range(3):
            with self.subTest(kind=kind),patch.object(vendors,"monotonic",return_value=1.) as clock:
                self.guard = vendors.Vendors()
                self.loaded(kind)
                with patch.object(self.choose,"side_effect",lambda *args,**kwargs:None):
                    self.begin()
                    self.guard.end()
                    self.assertTrue(self.guard.pending(1.))
                    self.service()
                    self.original()
                    self.vm.ResetInventory.assert_not_called()
                    self.assertNotIn(id(self.vm),self.guard._visited)
                clock.return_value += 1
                self.service()
                self.open_shop()
                self.vm.ResetInventory.assert_called_once()
                self.assertFalse(self.guard.pending(10.))
                self.original()

    def test_pending_stock_cannot_be_rerolled_after_purchase_open_or_replacement(self):
        for change in ("purchase","sold_last","opening","changed"):
            with self.subTest(change=change),patch.object(vendors,"monotonic",return_value=1.) as clock:
                self.guard = vendors.Vendors()
                self.loaded()
                self.early()
                with patch.object(self.choose,"side_effect",lambda *args,**kwargs:None):
                    self.service()
                    if change=="opening":
                        self.open_shop()
                    if change=="changed":
                        self.vm.ShopInventory[0] = Actor("WillowShield",RarityLevel=1)
                    if change=="sold_last":
                        self.vm.ShopInventory[6:8] = [None,None]
                    if change=="purchase":
                        self.guard.purchased(self.vm,self.sdk)
                clock.return_value += 1
                self.service()
                self.open_shop()
                self.vm.ResetInventory.assert_not_called()

    def test_late_tables_stop_after_bounded_retries_and_still_allow_first_use(self):
        self.loaded()
        with patch.object(vendors,"monotonic",return_value=1.) as clock:
            self.early()
            with patch.object(self.sdk,"construct_object",side_effect=RuntimeError) as failed:
                for _ in range(12):
                    self.service()
                    clock.return_value += 1
            self.assertEqual(failed.call_count,5)
            self.assertFalse(self.guard.pending(100.))
            self.vm.ResetInventory.assert_not_called()
            self.open_shop()
            self.vm.ResetInventory.assert_called_once()

    def test_unrelated_menu_is_not_a_purchase_and_active_shop_is_protected(self):
        self.loaded()
        self.early()
        pri = self.pc.PlayerReplicationInfo
        pri.bGFxMenuOpen = 1
        self.pc.bIsShopping = self.pc.bUsingVendingMachine = False
        self.pc.ActiveShop = self.vm
        self.service()
        self.vm.ResetInventory.assert_not_called()
        self.pc.ActiveShop = None
        user = self.user.Controller
        self.guard.opening(self.vm,user,lambda:self.pc,self.sdk,self.rules)
        self.vm.ResetInventory.assert_called_once()

    def test_ref_reuse_and_map_change_do_not_hide_first_check(self):
        self.loaded()
        self.early()
        old = self.vm
        self.loaded()
        self.vm._get_address = old._get_address
        self.early()
        self.assertIn("7/7",self.service())
        old.ResetInventory.assert_not_called()
        self.vm.ResetInventory.assert_called_once()
        self.loaded()
        self.world.CommittedPersistentLevel = Actor()
        self.rules = ((*self.rules[0][:3],id(self.world.CommittedPersistentLevel)),*self.rules[1:])
        self.assertIn("7/7",self.open_shop())

    def test_index_cannot_authorize_a_stale_path_address_or_purchase(self):
        for failure in ("path","address","purchase","world"):
            with self.subTest(failure=failure):
                self.guard = vendors.Vendors()
                self.loaded()
                vm = self.vm
                vm.path = "Cove_P.TheWorld:PersistentLevel.WillowVendingMachine_0"
                self.sdk.find_object = Mock(return_value=vm)
                if failure=="purchase":
                    self.guard.purchased(vm,self.sdk)
                if failure=="world":
                    vm.WorldInfo = Actor()
                key = id(vm)+int(failure=="address")
                self.guard.observe((self.rules[0],((key,vm.path+("1" if failure=="path" else "")),)))
                self.service()
                vm.ResetInventory.assert_not_called()
