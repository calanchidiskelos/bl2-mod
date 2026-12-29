"""Replay stock enemy loot requests with value-like structs and synthetic UE3 objects."""
from collections import Counter
from copy import copy
from itertools import count
from pathlib import Path
import sys
from types import SimpleNamespace as Record
import unittest
from unittest.mock import Mock, patch
import weakref

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
from ingame import enemy_drops as d
import party_size
import standard_money as stock


_ARMED = stock._LIST+"GunsAndGear"
_SUPPLIES = stock._LIST+"HealthCashAmmoOnly"
_UNARMED = stock._LIST+"NoGunsOrGear"
_GEAR = "GD_Itempools.GeneralItemPools.Pool_GunsAndGear"
_SKINS = "GD_Itempools.VehicleSkins.Pool_VehicleSkins_All"
_ALWAYS = stock._RES+"Ammo_All_DropAlways"
_MISSION = "GD_QuestItems.Mission.Pool_MissionReward"
_CASH = ("GD_Currency.A_Item.Currency_Big", "GD_ItemGrades.Currency.ItemGrade_Currency_Money_Big")
_SMG = ("GD_Ammodrops.Pickups.AmmoDrop_Patrol_SMG_Clip", "GD_ItemGrades.Ammo.ItemGrade_Ammo_SMG")
_BAR = ("GD_Currency.A_Item.EridiumBar", "GD_ItemGrades.Currency.ItemGrade_Currency_Eridium_Bar")
_RESOURCES = (stock._MONEY, stock._HEALTH, *stock._AMMO,
              stock._RES+"Eridium_Bar", stock._RES+"Eridium_Stick")

# Stock list order matters. Repeated entries are independent native draws.
_HEAD = "GD_CustomItemPools_MainGame.Rewards.Head10"
_EPIC = "GD_Itempools.Treasure_ChestPools.Pool_EpicChest_Weapons_GunsAndGear"
_DROP = "GD_Itempools.EnemyDropPools.Pool_GunsAndGear_"
_GREEN, _BLUE = _DROP+"02_Uncommon", _DROP+"04_Rare"
_ERIDIUM = stock._RES+"Eridium_Bar", stock._RES+"Eridium_Stick"
_BADASS = "BadassEnemyGunsAndGear"
_SHOTGUN = "BadassEnemyWeightedShotgun"
_SUPER = "SuperBadassEnemyGunsAndGear"
_ULTIMATE = "UltimateBadassEnemyGunsAndGear"
_BADASS_TAIL = (_GEAR, _BLUE, _SKINS, _HEAD, stock._MONEY, *_ERIDIUM, stock._HEALTH, *stock._AMMO)
_STRONG_ROWS = {
    _BADASS: (_GREEN, _GREEN, *_BADASS_TAIL),
    _SHOTGUN: (_GREEN, _DROP+"WeightedShotguns", *_BADASS_TAIL),
    _SUPER: (_BLUE, _GREEN, _GEAR, _EPIC, stock._MONEY, _SKINS, *_ERIDIUM,
             _ERIDIUM[1], stock._HEALTH, *stock._AMMO),
    _ULTIMATE: (_DROP+"05_VeryRare", _BLUE, _GREEN, _GREEN, _GEAR, _EPIC, stock._MONEY,
                stock._MONEY, stock._MONEY, _SKINS, *_ERIDIUM, _ERIDIUM[1], stock._HEALTH,
                _ALWAYS, _ALWAYS, *stock._AMMO),
}


class Object:
    addresses = count(0x100000, 0x1000)

    def __init__(self, kind, path="", **fields):
        self.addr = next(self.addresses)
        self.Class = Record(Name=kind)
        self.path = path
        self.bDeleteMe = False
        self.__dict__.update(fields)

    def _get_address(self):
        return self.addr

    def _path_name(self):
        return self.path


class Row(Record):
    def __copy__(self):
        # A UE3 struct owns a copy of the probability but references the same pool.
        return Row(ItemPool=self.ItemPool, PoolProbability=copy(self.PoolProbability))


def snapshot_rows(rows):
    return tuple((row.ItemPool, tuple(vars(row.PoolProbability).items()))
                 for row in rows)


def snapshot(pawn):
    return snapshot_rows(pawn.ItemPoolList)


def draws(pawn):
    return Counter(row.ItemPool.path for row in pawn.ItemPoolList)


class EnemyDropTests(unittest.TestCase):
    def setUp(self):
        # Existing tests exercise the standard ammo path and unreduced cash.
        self.draw = self.enterContext(patch.object(d,"random",return_value=.99))
        self.drops = d.EnemyDrops(base=3)
        self.level = Object("Level")
        self.world = Object("WorldInfo", NetMode=0, CommittedPersistentLevel=self.level,
                            PreparingLevelNames=[], GRI=Object("WillowGameReplicationInfo"))
        self.player = Object("WillowPlayerPawn", WorldInfo=self.world)
        self.pri = Object("WillowPlayerReplicationInfo")
        self.pc = Object("WillowPlayerController", WorldInfo=self.world, Pawn=self.player,
                         PlayerReplicationInfo=self.pri)
        self.player.Controller = self.pc
        self.identity = tuple(o.addr for o in (self.pc, self.player, self.world, self.level))
        self.position = Record(X=10., Y=200., Z=150.)
        self.pickups = []
        self.pc.GetWillowGlobals = lambda: Record(PickupList=self.pickups)
        self.balances = {path:Object("InventoryBalanceDefinition", path) for _,path in (_CASH,_SMG)}
        self.pools = {}
        self.sdk = Mock()
        self.sdk.find_object.side_effect = lambda cls,path: self.pool(path)
        api = self.sdk.find_class.return_value.ClassDefaultObject
        self.spawn = api.SpawnBalancedInventoryFromInventoryBalanceDefinition
        self.spawn.side_effect = lambda balance,n,*args: (True, [self.item(balance) for _ in range(n)])
        self.roll = api.SpawnBalancedInventoryFromPool
        self.roll.side_effect = self.bonus
        self.rules = self.party(1)
        self.equipment_pools()

    def item(self, balance):
        path = next(name for name,grade in (_CASH,_SMG,_BAR) if self.balances[grade] is balance)
        data = Record(BalanceDefinition=balance, ItemDefinition=Object("UsableItemDefinition", path))
        item = Object("WillowUsableItem", WorldInfo=self.world, DefinitionData=data,
                      Owner=None, MissionDenyPickup=lambda: False)
        item.DropFrom = lambda position,velocity: self.pickup(item,position)
        return item

    def pickup(self,item,position=None):
        pickup = Object("WillowPickup", WorldInfo=self.world, Inventory=item, bHidden=False,
                        bIsMissionItem=False, bIsMissionDirector=False, bCostsToPickUp=False,
                        Base=None, Location=position or self.position, bIsPickupAttachedToSomething=False)
        self.pickups.append(pickup)
        return pickup

    def bonus(self,pool,*args):
        if pool.path in (d._RARE,d._VERY_RARE):
            return True,[self.boss_weapon()]
        self.assertIn(pool.path, (_ALWAYS,stock._BIG))
        _,grade = _SMG if pool.path == _ALWAYS else _CASH
        return True, [self.item(self.balances[grade])]

    def party(self, size):
        self.world.NetMode = 0 if size == 1 else 2
        self.world.GRI.PRIArray = [self.pri] + [
            Object("WillowPlayerReplicationInfo") for _ in range(size-1)]
        return self.identity, size+2, frozenset(stock._LISTS), frozenset()

    def pool(self, path):
        if path not in self.pools:
            self.pools[path] = Object("ItemPoolDefinition", path)
        return self.pools[path]

    def row(self, path):
        probability = Record(BaseValueConstant=1., BaseValueAttribute=None,
                             InitializationDefinition=None, BaseValueScaleConstant=1.)
        if path in (_GEAR, stock._MONEY, stock._BIG):
            probability.BaseValueConstant = 0.
            probability.BaseValueAttribute = Object("AttributeDefinition")
            probability.BaseValueScaleConstant = 1. if path == _GEAR else 4.
        elif path == stock._AMMO[0]:
            probability.InitializationDefinition = Object("AttributeInitializationDefinition")
        elif path == stock._AMMO[1]:
            probability.BaseValueConstant, probability.BaseValueScaleConstant = .2, 5.
        return Row(ItemPool=self.pool(path), PoolProbability=probability)

    def enemy(self, name=_ARMED):
        return Object("WillowAIPawn", WorldInfo=self.world,
                      Location=self.position, GetGameStageForSpawnedInventory=lambda: 14,
                      ItemPoolList=[self.row(path) for path in stock._LISTS[name][1]])

    def hostile(self, family, variant, name, package="GD_Itempools", champion=True):
        pawn = self.enemy()
        if name in _STRONG_ROWS:
            pawn.ItemPoolList = [self.row(path) for path in _STRONG_ROWS[name]]
            name = package+".ListDefs."+name
            for row in pawn.ItemPoolList:
                if row.ItemPool.path == _HEAD:
                    row.ItemPool.Class.Name = "KeyedItemPoolDefinition"
                if row.ItemPool.path in _ERIDIUM:
                    row.PoolProbability.BaseValueScaleConstant = 100.
        else:
            pawn.ItemPoolList = [self.row(path) for path in stock._LISTS[name][1]]
        table = Object("ItemPoolListDefinition", name, ItemPools=[copy(r) for r in pawn.ItemPoolList])
        path = f"GD_Population_{family}.Balance.PawnBalance_{family}{variant}"
        balance = Object("AIPawnBalanceDefinition", path, Champion=champion,
                         DefaultItemPoolIncludedLists=[table])
        pawn.BalanceDefinitionState = Record(BalanceDefinition=balance)
        pawn.IsEnemy = lambda player: player is self.player
        pawn.MissionObjectiveToUpdateOnDeath = pawn.MissionDirectives = None
        return pawn, balance, table

    def boss_weapon(self):
        balance = Object("WeaponBalanceDefinition","GD_Weap_Shotgun.A_Weapons.WT_Bandit")
        item = Object("WillowWeapon",WorldInfo=self.world,Owner=None,
                      DefinitionData=Record(BalanceDefinition=balance),
                      IsMissionWeapon=lambda:False,MissionDenyPickup=lambda:False)
        item.DropFrom = Mock(side_effect=lambda pos,velocity:self.pickup(item,pos))
        return item

    def boss(self,health=400.,*,reported=True):
        pawn,_,table = self.hostile("Synthetic","Boss",_ARMED,champion=False)
        pawn.ItemPoolList = [self.row(_MISSION)]
        table.path = "GD_Quest.ListDefs.MissionReward"
        table.ItemPools = [copy(pawn.ItemPoolList[0])]
        pawn.MissionDirectives = Object("MissionDirectivesDefinition")
        pawn.MissionObjectiveToUpdateOnDeath = Object("MissionObjectiveDefinition")
        pawn.IsBoss = lambda:reported
        self.world.GRI.BossPawn = None
        pawn.GetMaxHealth = lambda:health
        self.equipment_pools()
        self.roll.side_effect = lambda pool,*args:(True,[self.boss_weapon()])
        return pawn

    def equipment_pools(self):
        self.sdk.weak = weakref.ref
        for name in (d._RARE,d._VERY_RARE):
            pool = self.pool(name)
            pool.bAutoReadyItems = pool.bShopsHaveInfiniteQuantity = False
            pool.BalancedItems = []
            for path in d._boss_children(name):
                child = self.pool(path)
                child.bAutoReadyItems = child.bShopsHaveInfiniteQuantity = False
                pool.BalancedItems.append(Record(InvBalanceDefinition=None,ItmPoolDefinition=child))
            self.assertEqual(len(pool.BalancedItems),5)

    def boss_drop(self,pawn,rules=None):
        rules = rules or self.rules
        original = snapshot(pawn)
        self.roll.reset_mock()
        self.drops.before(pawn,self.pc,self.sdk,rules)
        self.assertEqual(snapshot(pawn),original)
        self.roll.assert_not_called()
        note = self.drops.after(pawn,self.pc,self.sdk,rules)
        self.assertEqual(snapshot(pawn),original)
        self.spawn.assert_not_called()
        return note

    def weighted_pool(self,tier):
        pool = self.pool(tier)
        for row in pool.BalancedItems:
            row.bDropOnDeath = True
            row.Probability = Record(BaseValueConstant=1.,BaseValueAttribute=None,
                                     InitializationDefinition=None,BaseValueScaleConstant=1.)
        weapons = pool.BalancedItems[0].ItmPoolDefinition
        weapons.BalancedItems = []
        for family,weight in d._WEAPONS:
            child = self.pool(weapons.path.replace("_All_","_"+family+"_"))
            child.bAutoReadyItems = child.bShopsHaveInfiniteQuantity = False
            probability = Record(BaseValueConstant=weight,BaseValueScaleConstant=1.,
                                 BaseValueAttribute=None,InitializationDefinition=None)
            weapons.BalancedItems.append(Record(InvBalanceDefinition=None,ItmPoolDefinition=child,
                                               Probability=probability,bDropOnDeath=True))
        return pool,weapons.BalancedItems[-1].ItmPoolDefinition

    def test_verified_bonus_favors_launchers_without_new_roll_or_new_rarity(self):
        pawn = self.boss()
        pool,launcher = self.weighted_pool(d._RARE)
        history = self.drops._gear
        for _ in range(7):
            history.record("WillowWeapon",False,d._RARE)
        weapon = self.boss_weapon()
        weapon.DefinitionData.BalanceDefinition.path = "GD_Weap_Launchers.A_Weapons.RL_Torgue_3"
        self.roll.side_effect = lambda *args:(True,[weapon])
        self.assertIn("1/1",self.boss_drop(pawn))
        self.roll.assert_called_once_with(launcher,14,0,self.pc,[],None,1.,False)
        self.assertEqual(len(self.pickups),1)
        self.assertEqual(history.misses,0)
        self.drops.prune(None)
        stats = self.drops.stats()
        self.assertEqual([stats[k] for k in ("gear_blue","gear_purple","gear_weapons",
                                             "gear_launchers","bosses")],[8,0,8,1,1])
        stats["gear_launchers"] = 99
        self.assertEqual(self.drops.stats()["gear_launchers"],1)
        self.assertEqual(d.EnemyDrops().stats()["gear_launchers"],0)

    def test_bonus_diversity_respects_disabled_blocked_and_unknown_branches(self):
        history = d._GearHistory()
        history.misses = 7
        for tier in (d._RARE,d._VERY_RARE):
            pool,launcher = self.weighted_pool(tier)
            def selected(stage=14,blocked=()):
                return d._boss_pool(self.sdk,tier,blocked,history,stage)
            self.assertIs(selected(),launcher)
            self.assertIs(selected(stage=11),pool)
            self.assertIs(selected(blocked=(launcher.addr,)),pool)
            row = pool.BalancedItems[0].ItmPoolDefinition.BalancedItems[-1]
            row.Probability.BaseValueScaleConstant = 0.
            self.assertIs(selected(),pool)
            row.Probability.BaseValueScaleConstant = 1.
            row.InvBalanceDefinition = Object("WeaponBalanceDefinition")
            self.assertIs(selected(),pool)
            row.InvBalanceDefinition = None
            row.ItmPoolDefinition = self.pool(_MISSION)
            self.assertIs(selected(),pool)

    def test_streak_uses_only_enabled_alternatives_at_same_tier(self):
        history = d._GearHistory()
        pool,_ = self.weighted_pool(d._VERY_RARE)
        for row in pool.BalancedItems[2:]:
            row.Probability.BaseValueConstant = 0.
        history.record("WillowWeapon",False,d._VERY_RARE)
        self.assertIs(d._boss_pool(self.sdk,d._VERY_RARE,(),history,14),pool)
        history.record("WillowWeapon",False,d._VERY_RARE)
        self.assertIs(d._boss_pool(self.sdk,d._VERY_RARE,(),history,14),
                      pool.BalancedItems[1].ItmPoolDefinition)
        pool.BalancedItems[1].bDropOnDeath = False
        self.assertIs(d._boss_pool(self.sdk,d._VERY_RARE,(),history,14),pool)

    def test_repeated_grenade_fallback_has_one_native_call_and_counts_only_success(self):
        purple,_ = self.weighted_pool(d._VERY_RARE)
        blue,_ = self.weighted_pool(d._RARE)
        blocked = frozenset(row.ItmPoolDefinition.addr for table in (purple,blue)
                            for i,row in enumerate(table.BalancedItems)
                            if i!=2 and not (table is blue and i==0))
        draw = Record(stage=35,rules=(*self.rules[:3],blocked))
        ticket = d._Ticket(None,draw,(4.,5.,6.),("purple",),0,0.)
        queue = d._RewardQueue()
        queue.rewards.record("WillowGrenadeMod",False,d.gear_rewards.Details("purple"))
        self.player.Location = self.position
        for ok in (False,True):
            self.roll.reset_mock()
            self.roll.side_effect = lambda *args:(ok,[self.boss_weapon()] if ok else [])
            with patch.object(d.gear_rewards,"random",return_value=.99):
                result = queue._award(ticket,self.pc,self.sdk,self.drops._gear)
            self.assertEqual(result,"roll_ok" if ok else "roll_refused")
            self.roll.assert_called_once_with(blue.BalancedItems[0].ItmPoolDefinition,35,0,self.pc,[],None,1.,False)
            self.assertEqual(len(self.pickups),int(ok))
            self.assertEqual(queue.counts["roll_fallback"],int(ok))
            self.assertEqual(queue.rewards.last,"WillowWeapon" if ok else "WillowGrenadeMod")

    def test_split_boss_reference_uses_eligible_guest_median_only_as_arena_fallback(self):
        self.rules = self.party(3)
        self.pri.Team = Record(TeamIndex=2)
        self.player.GetMaxHealth = lambda:2000.
        def guest(hp):
            return Record(Pawn=Record(GetMaxHealth=lambda:hp)),(1,2,3)
        group = [(self.pc,None),guest(50.),guest(150.),guest(float("nan"))]
        with patch.object(d.container_loot,"_collectors",return_value=group):
            note = self.boss_drop(self.boss(1000.))
            self.assertIn("riferimento 100 ",note)
            self.assertIn("3/3",note)
            self.drops._health[14] = (450.,400.,300.)
            self.assertIn("riferimento 400 ",self.boss_drop(self.boss(1000.)))
            self.drops._health.clear()
            group.clear()
            self.assertIn("riferimento 2000 ",self.boss_drop(self.boss(1000.)))
        self.assertEqual(self.drops.stats()["bosses"],3)
        self.assertEqual(self.drops.stats()["gear_blue"],3)
        self.assertEqual(self.drops.stats()["gear_purple"],2)

    def test_adaptive_supply_prefers_one_guest_and_throttles_under_load(self):
        self.rules = self.party(3)
        self.pri.Team = Record(TeamIndex=2)
        self.player.GetHealth = Mock(side_effect=AssertionError("idle host"))
        first = Record(Pawn=Record(GetHealth=lambda:10.,GetMaxHealth=lambda:100.))
        second = Record(Pawn=Record(GetHealth=lambda:90.,GetMaxHealth=lambda:100.))
        rocket = Object("AmmoResourcePool",CurrentValue=2.,MaxValue=8.,
                        Definition=Object("ResourcePoolDefinition",d.container_loot._ROCKET_POOL))
        second.ResourcePoolManager = Record(ResourcePools=[rocket])
        group = [(self.pc,None),(first,(1,2,3)),(second,(4,5,6))]
        stockpile = self.drops._supplies
        roster = frozenset(pri.addr for pri in self.world.GRI.PRIArray)
        with patch.object(d,"monotonic",return_value=100.) as clock, \
                patch.object(d.container_loot,"_collectors",return_value=group) as scan:
            self.assertEqual(stockpile.need(self.pc,self.identity,roster),d._HEAL)
            self.assertEqual(stockpile.need(self.pc,self.identity,roster),d._HEAL)
            self.assertIsNone(stockpile.need(self.pc,self.identity,frozenset()))
            scan.assert_called_once_with(self.pc)
            clock.return_value += 2.
            self.assertEqual(stockpile.need(self.pc,self.identity,roster),d._ROCKET)
            self.pump(2)
            clock.return_value += 10.
            self.assertIsNone(stockpile.need(self.pc,self.identity,roster))
            self.assertEqual(scan.call_count,2)
            self.player.GetHealth.assert_not_called()

    def test_supply_hint_only_converts_generic_first_bonus_without_extra_rolls(self):
        self.draw.return_value = .50
        self.roll.side_effect = lambda *args:(True,[self.item(self.balances[_SMG[1]])])
        with patch.object(d,"_need",return_value=d._ROCKET):
            self.assertEqual(self.kill(),(0,4,4,0))
        self.assertEqual([c.args[0].path for c in self.roll.call_args_list],
                         [d._ROCKET,_ALWAYS,_ALWAYS,_ALWAYS])
        self.assertEqual(self.drops.stats()["bonus_resources"],4)
        self.draw.return_value = .42
        self.assertEqual(d._bonus_sources(True,d._HEAL)[0],d._STICK)
        self.assertEqual(d._bonus_sources(False,d._HEAL)[0],_ALWAYS)

    def test_boss_uses_previous_common_hp_median_at_exact_boundaries_without_training(self):
        self.drops._session = self.identity,frozenset()
        history = (80.,100.,450.)
        self.drops._health[14] = history
        self.player.GetMaxHealth = lambda:2000.
        for health,purple in ((499.99,0),(500.,1),(999.99,1),(1000.,2),(100000.,2)):
            with self.subTest(health=health):
                self.pickups.clear()
                note = self.boss_drop(self.boss(health))
                self.assertIn("Boss",note)
                self.assertIn(f"{1+purple}/{1+purple}",note)
                self.assertCountEqual([c.args[:2] for c in self.roll.call_args_list],
                                      [(self.pool(d._RARE),14)]+[(self.pool(d._VERY_RARE),14)]*purple)
                self.assertEqual(len(self.pickups),1+purple)
                self.assertEqual(self.drops._health[14],history)

    def test_gri_boss_with_empty_native_list_uses_player_hp_then_minimum_if_unknown(self):
        self.drops._session = self.identity,frozenset()
        self.drops._health.update({14:(100.,100.),15:(100.,)*3})
        for fallback,expected in ((200.,2),(None,1)):
            with self.subTest(fallback=fallback):
                pawn = self.boss(1000.,reported=False)
                self.world.GRI.BossPawn = pawn
                pawn.ItemPoolList.clear()
                self.player.GetMaxHealth = lambda:fallback
                self.pickups.clear()
                self.boss_drop(pawn)
                self.assertEqual(len(self.pickups),expected)
                self.assertEqual(self.roll.call_count,expected)

    def test_mission_boss_adds_only_after_native_drop_once_per_pawn(self):
        pawn = self.boss()
        table = pawn.BalanceDefinitionState.BalanceDefinition.DefaultItemPoolIncludedLists[0]
        original = snapshot(pawn)
        rules = (*self.party(2)[:3],frozenset({self.pool(_MISSION).addr,table.addr}))
        for _ in range(2):
            self.drops.before(pawn,self.pc,self.sdk,rules)
            self.assertEqual(snapshot(pawn),original)
        self.roll.assert_not_called()
        native = self.pickup(self.boss_weapon())
        native.bIsMissionItem = True
        self.drops.after(pawn,self.pc,self.sdk,rules)
        self.roll.assert_called_once()
        self.assertIs(self.roll.call_args.args[0],self.pool(d._RARE))
        self.drops.after(pawn,self.pc,self.sdk,rules)
        self.drops.before(pawn,self.pc,self.sdk,rules)
        self.drops.after(pawn,self.pc,self.sdk,rules)
        self.roll.assert_called_once()
        self.spawn.assert_not_called()
        self.assertEqual(len(self.pickups),2)
        self.assertIs(self.pickups[0],native)
        self.assertTrue(native.bIsMissionItem)
        native.Inventory.DropFrom.assert_not_called()
        self.assertEqual(snapshot(pawn),original)
        self.assertEqual(snapshot_rows(table.ItemPools),original)

    def test_boss_requires_explicit_identity_hostility_balance_stage_and_finite_hp(self):
        for key,value in (("IsBoss",lambda:False),("IsBoss",lambda:1),
                          ("IsEnemy",lambda player:False),("IsEnemy",lambda player:1),
                          ("BalanceDefinitionState",Record(BalanceDefinition=Object("MissionDefinition"))),
                          ("GetMaxHealth",lambda:0.),("GetMaxHealth",lambda:float("nan")),
                          ("GetGameStageForSpawnedInventory",lambda:0),
                          ("GetGameStageForSpawnedInventory",lambda:101)):
            with self.subTest(key=key):
                pawn = self.boss()
                self.world.GRI.BossPawn = self.enemy()
                setattr(pawn,key,value)
                self.boss_drop(pawn)
                self.roll.assert_not_called()
                self.assertFalse(self.pickups)

    def test_boss_never_draws_from_blocked_pools_or_untrusted_child_rows(self):
        for mode in ("pool","children","shop","equipped","balance","replacement"):
            with self.subTest(mode=mode):
                pawn = self.boss()
                pool = self.pool(d._RARE)
                row = pool.BalancedItems[-1]
                blocked = ()
                if mode=="pool":
                    blocked = (pool.addr,)
                if mode=="children":
                    blocked = tuple(r.ItmPoolDefinition.addr for r in pool.BalancedItems)
                if mode=="shop":
                    pool.bShopsHaveInfiniteQuantity = True
                if mode=="equipped":
                    pool.bAutoReadyItems = True
                if mode=="balance":
                    row.InvBalanceDefinition = Object("InventoryBalanceDefinition")
                if mode=="replacement":
                    row.ItmPoolDefinition = self.pool(_MISSION)
                self.boss_drop(pawn,(*self.rules[:3],frozenset(blocked)))
                self.roll.assert_not_called()
                self.assertFalse(self.pickups)

    def test_boss_draws_only_the_verified_free_child_when_other_branches_are_protected(self):
        pawn = self.boss()
        pool = self.pool(d._RARE)
        first,*protected = [row.ItmPoolDefinition for row in pool.BalancedItems]
        rules = (*self.rules[:3],frozenset(child.addr for child in protected))
        self.assertIn("1/1",self.boss_drop(pawn,rules))
        self.roll.assert_called_once()
        self.assertIs(self.roll.call_args.args[0],first)
        self.assertEqual(len(self.pickups),1)

    def test_boss_rejects_protected_or_owned_weapons_and_reports_partial_success(self):
        self.player.GetMaxHealth = lambda:100.
        for field,value in (("IsMissionWeapon",lambda:True),("MissionDenyPickup",lambda:True),
                            ("Owner",self.player),("WorldInfo",Object("WorldInfo")),("bDeleteMe",True)):
            with self.subTest(field=field):
                pawn = self.boss(1000.)
                self.pickups.clear()
                first,bad,last = (self.boss_weapon() for _ in range(3))
                setattr(bad,field,value)
                self.roll.side_effect = [(True,[item]) for item in (first,bad,last)]
                self.assertIn("2/3",self.boss_drop(pawn))
                bad.DropFrom.assert_not_called()
                self.assertEqual([pickup.Inventory for pickup in self.pickups],[first,last])

    def test_boss_rejects_existing_quest_pickup_repeated_object_and_mission_balance(self):
        self.player.GetMaxHealth = lambda:100.
        pawn = self.boss(1000.)
        existing,new = self.boss_weapon(),self.boss_weapon()
        self.pickup(existing).bIsMissionItem = True
        self.roll.side_effect = [(True,[item]) for item in (existing,new,new)]
        self.assertIn("1/3",self.boss_drop(pawn))
        existing.DropFrom.assert_not_called()
        new.DropFrom.assert_called_once()
        pawn = self.boss(200.)
        mission = self.boss_weapon()
        mission.DefinitionData.BalanceDefinition.Class.Name = "MissionWeaponBalanceDefinition"
        self.roll.side_effect = [(True,[mission])]
        self.assertIn("0/1",self.boss_drop(pawn))
        mission.DropFrom.assert_not_called()

    def test_award_cleanup_bounds_weak_reads_without_repeating_a_live_award(self):
        enemies = [self.boss() for _ in range(24)]
        checks = []
        expired = set()
        def weak(pawn):
            def read():
                checks.append(pawn.addr)
                return None if pawn.addr in expired else pawn
            return read
        self.sdk.weak = weak
        for pawn in enemies:
            checks.clear()
            self.drops.before(pawn,self.pc,self.sdk,self.rules)
            self.assertLessEqual(len(checks),4)
            self.drops.after(pawn,self.pc,self.sdk,self.rules)
        self.assertEqual(self.roll.call_count,len(enemies))
        for pawn in enemies:
            self.drops.before(pawn,self.pc,self.sdk,self.rules)
            self.drops.after(pawn,self.pc,self.sdk,self.rules)
        self.assertEqual(self.roll.call_count,len(enemies))
        expired.update(p.addr for p in enemies[::2])
        for _ in range(8):
            pawn = self.boss()
            self.sdk.weak = weak
            self.drops.before(pawn,self.pc,self.sdk,self.rules)
            self.drops.after(pawn,self.pc,self.sdk,self.rules)
        self.assertTrue(expired.isdisjoint(self.drops._awards))
        self.assertTrue(all(p.addr in self.drops._awards for p in enemies[1::2]))

    def test_idle_prune_keeps_live_award_and_never_reads_or_removes_pickups(self):
        boss = self.boss()
        self.boss_drop(boss)
        self.assertEqual(len(self.pickups),1)
        ground = tuple(self.pickups)
        self.drops._health[14] = (100.,)*3
        with patch.object(self.pc,"GetWillowGlobals",side_effect=AssertionError):
            self.drops.prune(self.rules)
            self.assertEqual(self.drops._health[14],(100.,)*3)
            self.drops.prune()
            self.assertFalse(self.drops._health)
            self.assertIsNone(self.drops._session)
        self.assertIsNone(self.boss_drop(boss))
        self.roll.assert_not_called()
        self.assertEqual(tuple(self.pickups),ground)
        self.assertFalse(ground[0].bDeleteMe)

    def test_prune_reclaims_unfinished_calls_and_awards_without_another_kill(self):
        pawn,boss = self.enemy(),self.boss()
        self.drops.before(pawn,self.pc,self.sdk,self.rules)
        self.drops.before(boss,self.pc,self.sdk,self.rules)
        self.assertEqual(len(self.drops._active),2)
        self.assertIn(boss.addr,self.drops._awards)
        old = weakref.ref(pawn),weakref.ref(boss)
        del pawn,boss
        self.assertTrue(all(ref() is None for ref in old))
        self.drops.prune(self.rules)
        self.assertFalse(self.drops._active)
        self.assertFalse(self.drops._awards)
        self.roll.assert_not_called()
        self.spawn.assert_not_called()

    def test_prune_budget_and_uncertain_references(self):
        dead = Mock(return_value=None)
        transient = Mock(side_effect=RuntimeError("loading"))
        gone = Mock(side_effect=ReferenceError)
        self.drops._awards.update({1:transient,2:gone})
        self.drops._awards.update((100+i,dead) for i in range(d._PRUNE_AWARDS*2))
        self.drops.prune()
        self.assertEqual(dead.call_count,d._PRUNE_AWARDS-2)
        self.assertIn(1,self.drops._awards)
        self.assertNotIn(2,self.drops._awards)
        self.drops.prune()
        self.drops.prune()
        self.assertEqual(list(self.drops._awards),[1])

    def test_prune_retains_rollback_until_the_matching_native_call_finishes(self):
        pawn = self.enemy()
        original = snapshot(pawn)
        self.drops.before(pawn,self.pc,self.sdk,self.rules)
        self.assertEqual(len(pawn.ItemPoolList),len(original)+1)
        foreign = self.enemy()
        foreign.addr = pawn.addr
        foreign.ItemPoolList = list(pawn.ItemPoolList)
        before = snapshot(foreign)
        self.drops.prune()
        self.drops.after(foreign)
        self.assertEqual(snapshot(foreign),before)
        self.assertIn(pawn.addr,self.drops._active)
        self.drops.after(pawn)
        self.assertEqual(snapshot(pawn),original)

    def test_nested_drop_limit_refuses_extra_edits_and_preserves_all_restores(self):
        pawns = [self.enemy() for _ in range(d._MAX_PENDING+1)]
        originals = [snapshot(pawn) for pawn in pawns]
        for pawn in pawns:
            self.drops.before(pawn,self.pc,self.sdk,self.rules)
        self.assertEqual(len(self.drops._active),d._MAX_PENDING)
        self.assertEqual(snapshot(pawns[-1]),originals[-1])
        for pawn in pawns:
            self.drops.after(pawn)
        self.assertEqual([snapshot(pawn) for pawn in pawns],originals)

    def test_boss_bonus_cancelled_by_rule_party_or_map_change_after_native_drop(self):
        for mode in ("rules","party","map"):
            with self.subTest(mode=mode):
                pawn = self.boss()
                original = snapshot(pawn)
                rules = self.party(2)
                self.drops.before(pawn,self.pc,self.sdk,rules)
                if mode=="rules":
                    rules = (*rules[:3],frozenset({self.pool(_MISSION).addr}))
                elif mode=="party":
                    self.party(2)
                else:
                    self.world.CommittedPersistentLevel = Object("Level")
                self.drops.after(pawn,self.pc,self.sdk,rules)
                self.roll.assert_not_called()
                self.assertFalse(self.pickups)
                self.assertEqual(snapshot(pawn),original)

    def test_badass_rewards_by_stock_list_and_party_size(self):
        self.enterContext(patch.object(party_size,"_host",((self.pc.addr,self.world.addr,self.world.GRI.addr),5)))
        for package in ("GD_Itempools", "GD_Anemone_ItemPools"):
            for name, family, variant, chance, batches in (
                    (_BADASS, "Psycho", "Badass", .15, 2), (_SHOTGUN, "Nomad", "Badass", .15, 2),
                    (_SUPER, "Loader", "SuperBadass", .30, 3), (_SUPER, "Constructor", "Badass", .30, 3),
                    (_ULTIMATE, "Loader", "UltimateBadass", .45, 4)):
                for size in (1, 2, 3, 4, 5):
                    with self.subTest(package=package, name=name, family=family, players=size):
                        rules = self.party(size)
                        self.pickups.clear()
                        pawn, _, table = self.hostile(family, variant, name, package)
                        original = snapshot(pawn)
                        self.drops.before(pawn, self.pc, self.sdk, rules)
                        self.assertEqual(snapshot(pawn)[:-1], original)
                        gear = pawn.ItemPoolList[-1]
                        self.assertIs(gear.ItemPool, self.pool(_DROP+"05_VeryRare" if name==_ULTIMATE else _BLUE))
                        self.assertEqual(gear.PoolProbability, Record(
                            BaseValueConstant=chance, BaseValueAttribute=None,
                            InitializationDefinition=None, BaseValueScaleConstant=1.))
                        self.assertEqual(snapshot_rows(table.ItemPools), original)
                        cash = self.balances[_CASH[1]]
                        self.pickup(self.item(cash))
                        self.drops.after(pawn, self.pc, self.sdk, rules)
                        self.assertEqual(snapshot(pawn), original)
                        self.assertEqual(snapshot_rows(table.ItemPools), original)
                        grades = [p.Inventory.DefinitionData.BalanceDefinition for p in self.pickups]
                        self.assertEqual(grades.count(cash), size+2)
                        self.assertEqual(len(grades), batches*(size+3))

    def test_empty_badass_list_yields_only_supplies_once_for_verified_hostiles(self):
        for name, variant, minimum in ((_BADASS, "Badass", 8), (_SUPER, "SuperBadass", 12),
                                       (_ULTIMATE, "UltimateBadass", 16)):
            with self.subTest(name=name):
                self.pickups.clear()
                pawn, _, table = self.hostile("Loader", variant, name)
                original = snapshot_rows(table.ItemPools)
                pawn.ItemPoolList.clear()
                self.drops.before(pawn, self.pc, self.sdk, self.rules)
                self.assertFalse(pawn.ItemPoolList)
                self.drops.after(pawn, self.pc, self.sdk, self.rules)
                self.drops.after(pawn, self.pc, self.sdk, self.rules)
                self.assertEqual(len(self.pickups), minimum)
                self.spawn.assert_not_called()
                self.assertEqual(snapshot_rows(table.ItemPools), original)
                self.assertFalse(pawn.ItemPoolList)

    def test_badass_eridium_uses_party_multiplier_and_bonus_cannot_copy_quest_or_gear(self):
        pawn, _, _ = self.hostile("Psycho", "Badass", _BADASS)
        pawn.ItemPoolList.extend([self.row(_MISSION), self.row(_GEAR)])
        original = snapshot(pawn)
        bar = self.balances[_BAR[1]] = Object("InventoryBalanceDefinition", _BAR[1])
        cash = self.balances[_CASH[1]]
        self.pickup(self.item(bar))  # Already on the ground.
        self.drops.before(pawn, self.pc, self.sdk, self.rules)
        self.drops.before(pawn, self.pc, self.sdk, self.rules)
        self.assertEqual(snapshot(pawn)[:-1], original)
        self.assertEqual(draws(pawn)[_HEAD], 1)
        self.assertEqual(draws(pawn)[_MISSION], 1)
        self.pickup(self.item(bar))
        self.pickup(self.item(cash))
        self.pickup(self.item(bar)).bIsMissionItem = True
        self.pickup(Object("WillowWeapon", WorldInfo=self.world))
        self.drops.after(pawn, self.pc, self.sdk, self.rules)
        self.drops.after(pawn, self.pc, self.sdk, self.rules)
        self.assertEqual(snapshot(pawn), original)
        self.assertCountEqual([c.args[:2] for c in self.spawn.call_args_list], [(cash,2), (bar,2)])
        self.assertEqual(self.roll.call_count, 5)
        self.assertEqual(len(self.pickups), 14)  # 2 x 3 ordinary, 5 extra, 3 excluded.

    def test_badass_rejects_unverified_hostility_missions_and_modified_tables(self):
        pawn, balance, table = self.hostile("Psycho", "Badass", _BADASS)
        rows = pawn.ItemPoolList
        for obj, attr, value in (
                (pawn, "IsEnemy", lambda player: False),
                (pawn, "MissionDirectives", object()),
                (pawn, "MissionObjectiveToUpdateOnDeath", object()),
                (balance, "Champion", False),
                (balance, "path", "GD_Population_Psycho.Balance.Unique.PawnBalance_PsychoBadass"),
                (balance, "path", "GD_Population_Psycho.Balance.PawnBalance_Boss"),
                (balance, "path", "GD_Population_Boss.Balance.PawnBalance_BossBadass"),
                (balance, "path", "GD_Population_Psycho.Balance.PawnBalance_PsychoMissionBadass"),
                (balance, "DefaultItemPoolIncludedLists", [table, table]),
                (table, "path", "GD_Quest.ListDefs."+_BADASS),
                (table.Class, "Name", "ItemPoolDefinition"),
                (table, "ItemPools", table.ItemPools[:-1]),
                (pawn, "ItemPoolList", rows[:-1]),
                (rows[0], "ItemPool", self.pool(_MISSION)),
                (rows[-1].PoolProbability, "BaseValueScaleConstant", 2.)):
            with self.subTest(field=attr, value=value):
                old = getattr(obj, attr)
                setattr(obj, attr, value)
                original = snapshot(pawn)
                self.drops.before(pawn, self.pc, self.sdk, self.rules)
                self.assertEqual(snapshot(pawn), original)
                self.drops.after(pawn, self.pc, self.sdk, self.rules)
                self.assertFalse(self.pickups)
                setattr(obj, attr, old)
        self.sdk.find_class.assert_not_called()

    def test_badass_blocked_list_and_pools_never_supply_extra_draws(self):
        pawn, _, table = self.hostile("Psycho", "Badass", _BADASS)
        original = snapshot(pawn)
        for blocked in ((table.addr,), tuple(self.pool(p).addr for p in _RESOURCES)):
            rules = (*self.rules[:3], frozenset(blocked))
            self.drops.before(pawn, self.pc, self.sdk, rules)
            self.assertEqual(snapshot(pawn), original)
            self.drops.after(pawn, self.pc, self.sdk, rules)
            self.assertFalse(self.pickups)
        blocked = frozenset(self.pool(p).addr for p in (_GEAR, _ALWAYS, stock._MONEY))
        rules = (*self.rules[:3], blocked)
        self.drops.before(pawn, self.pc, self.sdk, rules)
        self.assertEqual(snapshot(pawn), original)
        self.pickup(self.item(self.balances[_CASH[1]]))
        self.drops.after(pawn, self.pc, self.sdk, rules)
        self.spawn.assert_not_called()
        self.assertEqual({c.args[0] for c in self.roll.call_args_list}, {self.pool(stock._BIG)})
        self.assertEqual(len(self.pickups), 9)

    def test_badass_host_change_during_drop_restores_owned_row_and_cancels_bonus(self):
        pawn, _, _ = self.hostile("Psycho", "Badass", _BADASS)
        original = snapshot(pawn)
        rules = self.party(3)
        self.drops.before(pawn, self.pc, self.sdk, rules)
        self.assertEqual(snapshot(pawn)[:-1], original)
        self.world.NetMode = 3
        self.drops.after(pawn, self.pc, self.sdk, rules)
        self.assertEqual(snapshot(pawn), original)
        self.assertFalse(self.pickups)
        self.sdk.find_class.assert_not_called()

    def test_heavy_units_use_their_own_standard_list_and_ordinary_units_keep_base_rate(self):
        for family, variant, name, chance, minimum in (
                ("Marauder", "Elite", _UNARMED, .2775, 8),
                ("Loader", "WAR", _ARMED, .15, 8),
                ("Bruiser", "", _ARMED, .15, 8),
                ("Goliath", "", _ARMED, .15, 8),
                ("Psycho", "Armored", _ARMED, .15, 8),
                ("Marauder", "Regular", _UNARMED, None, 4),
                ("Loader", "GUN", _ARMED, .15/3, 4)):
            with self.subTest(family=family, variant=variant):
                self.pickups.clear()
                pawn, _, table = self.hostile(family, variant, name, champion=False)
                original = snapshot(pawn)
                self.drops.before(pawn, self.pc, self.sdk, self.rules)
                if chance is None:
                    self.assertEqual(snapshot(pawn), original)
                else:
                    self.assertEqual(snapshot(pawn)[:-1], original)
                    gear = pawn.ItemPoolList[-1]
                    self.assertIs(gear.ItemPool, self.pool(_BLUE if minimum==8 else _GEAR))
                    self.assertAlmostEqual(gear.PoolProbability.BaseValueConstant, chance)
                self.drops.after(pawn, self.pc, self.sdk, self.rules)
                self.assertEqual(snapshot(pawn), original)
                self.assertEqual(snapshot_rows(table.ItemPools), original)
                self.assertEqual(len(self.pickups), minimum)

    def test_marauder_elite_requires_verified_gear_pool_to_add_equipment(self):
        for names, blocked in ((frozenset({_UNARMED}), frozenset()),
                               (self.rules[2], frozenset({self.pool(_GEAR).addr}))):
            with self.subTest(names=names, blocked=blocked):
                self.pickups.clear()
                rules = (*self.rules[:2], names, blocked)
                pawn, _, _ = self.hostile("Marauder", "Elite", _UNARMED, champion=False)
                original = snapshot(pawn)
                self.drops.before(pawn, self.pc, self.sdk, rules)
                self.assertEqual(snapshot(pawn), original)
                self.drops.after(pawn, self.pc, self.sdk, rules)
                self.assertEqual(len(self.pickups), 8)

    def test_marauder_elite_with_mismatched_list_keeps_only_ordinary_supplies(self):
        pawn, _, _ = self.hostile("Marauder", "Elite", _UNARMED, champion=False)
        pawn.ItemPoolList = self.enemy(_SUPPLIES).ItemPoolList
        original = snapshot(pawn)
        self.drops.before(pawn, self.pc, self.sdk, self.rules)
        self.assertEqual(snapshot(pawn), original)
        self.drops.after(pawn, self.pc, self.sdk, self.rules)
        self.assertEqual(len(self.pickups), 4)

    def test_empty_heavy_list_only_gets_supplies_on_verified_hostile(self):
        for family, variant, name in (("Loader","WAR",_ARMED), ("Marauder","Elite",_UNARMED)):
            self.pickups.clear()
            pawn, _, _ = self.hostile(family, variant, name, champion=False)
            pawn.ItemPoolList.clear()
            pawn.MissionDirectives = object()
            self.drops.before(pawn, self.pc, self.sdk, self.rules)
            self.assertIsNone(self.drops.after(pawn, self.pc, self.sdk, self.rules))
            pawn.MissionDirectives = None
            self.drops.before(pawn, self.pc, self.sdk, self.rules)
            self.assertEqual(pawn.ItemPoolList, [])
            self.assertEqual(self.drops.after(pawn, self.pc, self.sdk, self.rules), (0,8,8,1))
            self.assertEqual(len(self.pickups), 8)

    def test_standard_constructor_uses_badass_table_without_champion_flag(self):
        pawn, _, _ = self.hostile("Constructor","",_BADASS,champion=False)
        self.drops.before(pawn, self.pc, self.sdk, self.rules)
        self.assertAlmostEqual(pawn.ItemPoolList[-1].PoolProbability.BaseValueConstant, .15)
        self.assertEqual(self.drops.after(pawn, self.pc, self.sdk, self.rules), (0,8,8,1))

    def common_draw(self,health,*,name=_ARMED,stage=14,rules=None,configure=None,suppressed=False,
                    resistant=False):
        pawn,balance,table = self.hostile("Loader","GUN",name,champion=False)
        pawn.GetMaxHealth = lambda: health
        pawn.GetGameStageForSpawnedInventory = lambda: stage
        if configure:
            configure(pawn,balance,table)
        rules = rules or self.rules
        original = snapshot(pawn)
        stock_rows = snapshot_rows(table.ItemPools)
        self.drops.before(pawn,self.pc,self.sdk,rules)
        draw = None
        if len(pawn.ItemPoolList)>len(original):
            self.assertEqual(snapshot(pawn)[:-1],original)
            gear = pawn.ItemPoolList[-1]
            draw = gear.ItemPool.path,gear.PoolProbability.BaseValueConstant
        added = rules[1]+1
        expected = None if suppressed else (0,added,added,0)
        result = self.drops.after(pawn,self.pc,self.sdk,rules)
        if resistant:
            self.assertIsNone(draw)
            self.assertIn("tiro viola",result)
            self.assertIn("1/1",result)
            self.assertIn(f"aggiunte {added}/{added}",result)
        else:
            self.assertEqual(result,expected)
        self.assertEqual(snapshot(pawn),original)
        self.assertEqual(snapshot_rows(table.ItemPools),stock_rows)
        return draw

    def health_drop(self,family,variant,name,health,draw,tier,*,stage=14,rules=None,protect=False):
        """Replay one native cash drop and verify both sides of the death hook."""
        pawn,_,table = self.hostile(family,variant,name,champion=name in _STRONG_ROWS)
        pawn.GetMaxHealth = lambda: health
        pawn.GetGameStageForSpawnedInventory = lambda: stage
        rules = rules or self.rules
        if protect:
            rules = (*rules[:3],frozenset({table.addr}))
        original = snapshot(pawn)
        self.pickups.clear()
        self.roll.reset_mock()
        self.spawn.reset_mock()
        self.drops.before(pawn,self.pc,self.sdk,rules)
        if draw is None or isinstance(draw,str):
            self.assertEqual(snapshot(pawn),original)
        else:
            self.assertEqual(snapshot(pawn)[:-1],original)
            row = pawn.ItemPoolList[-1]
            self.assertIs(row.ItemPool,self.pool(draw[0]))
            self.assertAlmostEqual(row.PoolProbability.BaseValueConstant,draw[1])
            self.assertIsNone(row.PoolProbability.BaseValueAttribute)
            self.assertIsNone(row.PoolProbability.InitializationDefinition)
            self.assertEqual(row.PoolProbability.BaseValueScaleConstant,1.)
        self.assertEqual(snapshot_rows(table.ItemPools),original)
        cash = self.balances[_CASH[1]]
        native = self.pickup(self.item(cash))
        result = self.drops.after(pawn,self.pc,self.sdk,rules)
        self.assertEqual(snapshot(pawn),original)
        self.assertEqual(snapshot_rows(table.ItemPools),original)
        extra = 0
        if isinstance(draw,str):
            extra = int(draw!="blocked")
            self.assertIn(f"equipaggiamenti extra confermati {extra}/1",result)
            self.assertIn("tiro blu" if draw==d._RARE else "tiro viola",result)
            pools = [c.args[0].path for c in self.roll.call_args_list if c.args[0].path in (d._RARE,d._VERY_RARE)]
            self.assertEqual(pools,[draw] if extra else [])
            if extra:
                self.assertEqual(self.pickups[-1].Inventory.Class.Name,"WillowWeapon")
        if tier is None:
            if not extra:
                self.assertIsNone(result)
                self.roll.assert_not_called()
            self.assertIs(self.pickups[0],native)
            self.assertEqual(len(self.pickups),1+extra)
            self.spawn.assert_not_called()
        else:
            target = (tier+1)*(rules[1]+1)-1
            if isinstance(draw,str):
                self.assertIn(f"risorse normali 1 · aggiunte {target}/{target}",result)
            else:
                self.assertEqual(result,(1,target,target,tier))
            self.assertIs(self.pickups[0],native)
            self.assertEqual(len(self.pickups),target+1+extra)
            self.spawn.assert_called_once()
            self.assertEqual(self.spawn.call_args.args[:2],(cash,rules[1]-1))

    def test_health_grade_thresholds_use_previous_median_and_only_one_extra_roll(self):
        self.rules = self.party(3)
        for health,draw in ((99.99,None),(100,(_GEAR,.10)),(149.99,(_GEAR,.10)),
                            (150,(_BLUE,.15)),(199.99,(_BLUE,.15)),(200,d._RARE),
                            (299.99,d._RARE),(300,d._VERY_RARE)):
            with self.subTest(health=health):
                self.drops = d.EnemyDrops(base=3)
                for value in (75,100,500):
                    self.common_draw(value)
                self.health_drop("Loader","GUN",_ARMED,health,draw,None if health<100 else 0)

    def test_elemental_skag_champions_keep_badass_supplies_and_one_separate_gear_roll(self):
        self.rules = self.party(3)
        for _ in range(3):
            self.common_draw(100)
        for suffix in ("Slag","Shock","Fire","Corrosive"):
            with self.subTest(suffix=suffix):
                self.health_drop("Skag","Badass"+suffix,_BADASS,300,d._VERY_RARE,1)
        self.assertEqual(self.drops._health[14],(100.,)*3)

    def test_resistant_quest_hostile_uses_host_reference_without_touching_custom_loot(self):
        self.player.GetMaxHealth = lambda:100.
        for size in (0,1,3,5,65):
            with self.subTest(size=size):
                pawn = self.boss(200.,reported=False)
                balance = pawn.BalanceDefinitionState.BalanceDefinition
                balance.path = "GD_Custom.Named.PawnBalance_QuestTarget"
                pawn.ItemPoolList = [self.row(_MISSION) for _ in range(size)]
                rules = (*self.rules[:3],frozenset({self.pool(_MISSION).addr}))
                note = self.boss_drop(pawn,rules)
                self.assertIn("Resistente · tiro blu PawnBalance_QuestTarget",note)
                self.assertIn("salute massima 200 · riferimento 100",note)
                self.assertIn("1/1",note)
                self.roll.assert_called_once()
                self.assertIs(self.roll.call_args.args[0],self.pool(d._RARE))
                self.assertFalse(self.drops._health)

    def test_resistant_custom_drop_requires_verified_hostility_health_and_stage(self):
        self.player.GetMaxHealth = lambda:100.
        for attr,value in (("IsEnemy",lambda _:False),("IsEnemy",lambda _:1),
                           ("IsEnemy",Mock(side_effect=ReferenceError)),("GetMaxHealth",lambda:199.99),
                           ("GetMaxHealth",lambda:float("inf")),("GetGameStageForSpawnedInventory",lambda:0)):
            with self.subTest(attr=attr):
                pawn = self.boss(300.,reported=False)
                setattr(pawn,attr,value)
                self.boss_drop(pawn)
                self.roll.assert_not_called()
                self.assertFalse(self.pickups)

    def test_resistant_no_duplicate_or_stale_award_when_party_changes(self):
        self.player.GetMaxHealth = lambda:100.
        rules = self.party(2)
        pawn = self.boss(300.,reported=False)
        self.drops.before(pawn,self.pc,self.sdk,rules)
        self.party(2)
        self.drops.after(pawn,self.pc,self.sdk,rules)
        self.roll.assert_not_called()
        pawn = self.boss(300.,reported=False)
        self.boss_drop(pawn,rules)
        self.roll.assert_called_once()
        self.assertIs(self.roll.call_args.args[0],self.pool(d._VERY_RARE))
        self.boss_drop(pawn,rules)
        self.roll.assert_not_called()
        self.assertEqual(len(self.pickups),1)

    def test_below_median_strong_units_keep_only_native_draws_and_do_not_train(self):
        for _ in range(3):
            self.common_draw(100)
        for family,variant,name in (("Marauder","Elite",_UNARMED),("Loader","WAR",_ARMED),
                                    ("Psycho","Badass",_BADASS),("Loader","SuperBadass",_SUPER),
                                    ("Loader","UltimateBadass",_ULTIMATE)):
            with self.subTest(variant=variant):
                self.health_drop(family,variant,name,40,None,None)
        # Five weak elites would have moved the median below 99 if admitted.
        self.health_drop("Loader","GUN",_ARMED,99,None,None)

    def test_empty_lists_below_median_do_not_receive_the_minimum_batch(self):
        for _ in range(3):
            self.common_draw(100)
        for family,variant,name,tier in (("Loader","GUN",_ARMED,0),
                                          ("Marauder","Elite",_UNARMED,1),
                                          ("Loader","WAR",_ARMED,1),
                                          ("Loader","SuperBadass",_SUPER,2),
                                          ("Loader","UltimateBadass",_ULTIMATE,3)):
            with self.subTest(variant=variant):
                pawn,_,table = self.hostile(family,variant,name,champion=name in _STRONG_ROWS)
                original = snapshot_rows(table.ItemPools)
                pawn.ItemPoolList.clear()
                self.pickups.clear()
                self.roll.reset_mock()
                pawn.GetMaxHealth = lambda: 40
                self.drops.before(pawn,self.pc,self.sdk,self.rules)
                self.assertIsNone(self.drops.after(pawn,self.pc,self.sdk,self.rules))
                self.roll.assert_not_called()
                self.assertFalse(self.pickups)
                # A qualifying enemy still gets the category's normal minimum.
                pawn.GetMaxHealth = lambda: 300
                self.drops.before(pawn,self.pc,self.sdk,self.rules)
                self.assertFalse(pawn.ItemPoolList)
                expected = 4*(tier+1)
                note = self.drops.after(pawn,self.pc,self.sdk,self.rules)
                self.assertIn(f"risorse normali 0 · aggiunte {expected}/{expected}",note)
                self.assertIn("tiro viola",note)
                self.assertEqual(len(self.pickups),expected+1)
                self.assertEqual(self.pickups[-1].Inventory.Class.Name,"WillowWeapon")
                self.assertEqual(snapshot_rows(table.ItemPools),original)

    def test_strong_health_changes_gear_only_and_cannot_raise_the_common_median(self):
        self.rules = self.party(2)
        for _ in range(3):
            self.common_draw(100)
        for family,variant,name,tier,health,draw in (
                ("Loader","UltimateBadass",_ULTIMATE,3,100,(_GEAR,.10)),
                ("Marauder","Elite",_UNARMED,1,149,None),
                ("Marauder","Elite",_UNARMED,1,150,(_BLUE,.15)),
                ("Marauder","Elite",_UNARMED,1,200,d._RARE),
                ("Loader","WAR",_ARMED,1,300,d._VERY_RARE),
                ("Loader","SuperBadass",_SUPER,2,150,(_BLUE,.15)),
                ("Psycho","Badass",_BADASS,1,200,d._RARE),
                ("Loader","UltimateBadass",_ULTIMATE,3,200,d._RARE)):
            with self.subTest(variant=variant,health=health):
                self.health_drop(family,variant,name,health,draw,tier)
        self.assertEqual(self.common_draw(150),(_BLUE,.15))

    def test_health_falls_back_to_category_with_too_few_samples_other_stage_or_invalid_hp(self):
        for _ in range(2):
            self.common_draw(100)
        self.health_drop("Marauder","Elite",_UNARMED,20,(_BLUE,.2775),1)
        self.health_drop("Loader","SuperBadass",_SUPER,400,(_BLUE,.30),2)
        self.common_draw(100)
        self.health_drop("Loader","SuperBadass",_SUPER,40,(_BLUE,.30),2,stage=15)
        for invalid in (None,0,True,float("nan"),float("inf")):
            with self.subTest(health=invalid):
                self.health_drop("Marauder","Elite",_UNARMED,invalid,(_BLUE,.2775),1)
        self.health_drop("Loader","WAR",_ARMED,40,None,None)

    def test_health_bonus_respects_protected_table_and_gear_selectors(self):
        for _ in range(3):
            self.common_draw(100)
        self.health_drop("Psycho","Badass",_BADASS,500,d._VERY_RARE,None,protect=True)
        self.health_drop("Loader","WAR",_ARMED,500,d._VERY_RARE,None,protect=True)
        blocked = (*self.rules[:3],frozenset({self.pool(_GEAR).addr}))
        self.health_drop("Marauder","Elite",_UNARMED,500,d._VERY_RARE,1,rules=blocked)
        self.health_drop("Loader","SuperBadass",_SUPER,500,d._VERY_RARE,2,rules=blocked)
        no_selector = (*self.rules[:2],frozenset({_UNARMED}),frozenset())
        self.health_drop("Marauder","Elite",_UNARMED,500,d._VERY_RARE,1,rules=no_selector)
        purple = (*self.rules[:3],frozenset({self.pool(_DROP+"05_VeryRare").addr}))
        self.health_drop("Loader","WAR",_ARMED,300,"blocked",1,rules=purple)

    def test_resistant_common_uses_previous_median_for_one_rare_roll_without_extra_resources(self):
        rules = self.party(2)
        ordinary = (_GEAR,.15/4)
        for health in (80,100,500):
            self.assertEqual(self.common_draw(health,rules=rules),ordinary)
        self.assertEqual(self.common_draw(150,rules=rules),(_BLUE,.15))
        # The four previous values have median 125. A value just below 187.5 is ordinary.
        self.assertEqual(self.common_draw(187.49,rules=rules),(_GEAR,.10))
        self.assertEqual(len(self.pickups),25)

    def test_health_window_uses_only_last_fifteen_verified_common_drops_at_same_stage(self):
        for _ in range(8):
            self.common_draw(300)
        for _ in range(8):
            self.assertIsNone(self.common_draw(100,suppressed=True))
        # Suppressed common deaths still train. Only seven old samples remain.
        self.assertEqual(self.common_draw(150),(_BLUE,.15))
        self.assertEqual(self.common_draw(500,stage=15),(_GEAR,.15/3))
        self.assertEqual(self.common_draw(150),(_BLUE,.15))

    def test_unrelated_death_notifications_do_not_erase_the_common_median(self):
        for value in (80,100,120):
            self.common_draw(value)
        for event in ("player","deleted","other_world"):
            with self.subTest(event=event):
                pawn = self.enemy()
                if event=="player":
                    pawn.Class.Name = "WillowPlayerPawn"
                elif event=="deleted":
                    pawn.bDeleteMe = True
                else:
                    pawn.WorldInfo = Object("WorldInfo")
                original = snapshot(pawn)
                self.drops.before(pawn,self.pc,self.sdk,self.rules)
                self.assertIsNone(self.drops.after(pawn,self.pc,self.sdk,self.rules))
                self.assertEqual(snapshot(pawn),original)
                self.assertEqual(self.drops._health.get(14),(80.,100.,120.))
        self.assertEqual(self.common_draw(150),(_BLUE,.15))

    def test_healthy_common_history_never_crosses_map_or_same_size_party_replacement(self):
        rules = self.party(2)
        for _ in range(3):
            self.common_draw(100,rules=rules)
        rules = self.party(2)
        self.assertEqual(self.common_draw(500,rules=rules),(_GEAR,.15/4))
        for _ in range(3):
            self.common_draw(100,rules=rules)
        self.world.CommittedPersistentLevel = Object("Level")
        identity = (*self.identity[:3],self.world.CommittedPersistentLevel.addr)
        self.assertEqual(self.common_draw(500,rules=(identity,*rules[1:])),(_GEAR,.15/4))

    def test_only_verified_commons_train_but_all_verified_hostiles_are_eligible(self):
        ordinary = (_GEAR,.15/3)
        for value in (0,-1,True,float("inf"),float("nan"),None):
            self.assertEqual(self.common_draw(value),ordinary)
        for _ in range(3):
            self.common_draw(100,configure=lambda p,b,t: setattr(b,"path","GD_Other.Balance.Unknown"))
        self.assertEqual(self.common_draw(500),ordinary)
        for _ in range(3):
            self.common_draw(100)
        for edit in (lambda p,b,t: setattr(t,"path",_UNARMED),
                     lambda p,b,t: setattr(t.ItemPools[1].PoolProbability,"BaseValueConstant",.1),
                     lambda p,b,t: setattr(b,"Champion",True),
                     lambda p,b,t: setattr(b,"path","GD_Other.Balance.Unknown"),
                     lambda p,b,t: setattr(p.BalanceDefinitionState,"BalanceDefinition",None)):
            before = self.drops._health[14]
            self.common_draw(500,configure=edit,resistant=True)
            self.assertEqual(self.drops._health[14],before)
        for edit in (lambda p,b,t: setattr(p,"IsEnemy",Mock(side_effect=ReferenceError)),
                     lambda p,b,t: setattr(p,"GetMaxHealth",Mock(side_effect=ReferenceError))):
            self.assertEqual(self.common_draw(500,configure=edit),ordinary)

    def test_copied_standard_list_remains_eligible_after_known_cash_and_ammo_changes(self):
        def change(pawn,balance,table):
            balance.Champion = 0
            cash = table.ItemPools[2]
            cash.ItemPool = self.pool(stock._BIG)
            pawn.ItemPoolList[2].PoolProbability.BaseValueScaleConstant = 1.
            pawn.ItemPoolList[-1].PoolProbability.BaseValueScaleConstant = 1.
        for _ in range(3):
            self.common_draw(100,configure=change)
        self.assertEqual(self.common_draw(150,configure=change),(_BLUE,.15))

    def test_resistant_common_without_gear_requires_approved_standard_selector(self):
        for _ in range(3):
            self.assertIsNone(self.common_draw(100,name=_UNARMED))
        restricted = (*self.rules[:2],frozenset({_UNARMED}),frozenset())
        self.assertIsNone(self.common_draw(150,name=_UNARMED,rules=restricted))
        blocked = (*self.rules[:3],frozenset({self.pool(_GEAR).addr}))
        self.assertIsNone(self.common_draw(150,name=_SUPPLIES,rules=blocked))
        self.assertEqual(self.common_draw(150,name=_UNARMED),(_BLUE,.15))

    def test_special_gear_falls_back_to_general_if_target_is_missing_or_protected(self):
        for name,variant,target,chance in ((_BADASS,"Badass",_BLUE,.15),
                                           (_ULTIMATE,"UltimateBadass",_DROP+"05_VeryRare",.45)):
            for missing in (True,False):
                with self.subTest(name=name,missing=missing):
                    pawn,_,_ = self.hostile("Loader",variant,name)
                    original = snapshot(pawn)
                    blocked = () if missing else (self.pool(target).addr,)
                    rules = (*self.rules[:3],frozenset(blocked))
                    self.sdk.find_object.side_effect = lambda cls,path: (
                        None if missing and path==target else self.pool(path))
                    self.drops.before(pawn,self.pc,self.sdk,rules)
                    self.assertEqual(snapshot(pawn)[:-1],original)
                    gear = pawn.ItemPoolList[-1]
                    self.assertIs(gear.ItemPool,self.pool(_GEAR))
                    self.assertEqual(gear.PoolProbability.BaseValueConstant,chance)
                    self.drops.after(pawn,self.pc,self.sdk,rules)
                    self.assertEqual(snapshot(pawn),original)

    def test_standard_rows_never_authorize_fallback_for_allies_bosses_missions_or_blocked_lists(self):
        for variant in ("WAR","GUN"):
            pawn,balance,table = self.hostile("Loader",variant,_ARMED,champion=False)
            pawn.GetMaxHealth = lambda: 9000.
            original = snapshot(pawn)
            for obj,field,value in ((pawn,"IsEnemy",lambda _:False),
                                    (pawn,"MissionDirectives",object()),
                                    (pawn,"MissionObjectiveToUpdateOnDeath",object()),
                                    (balance,"path","GD_Population_Loader.Balance.PawnBalance_LoaderBoss")):
                with patch.object(obj,field,value):
                    self.drops.before(pawn,self.pc,self.sdk,self.rules)
                    self.assertEqual(snapshot(pawn),original)
                    self.assertIsNone(self.drops.after(pawn,self.pc,self.sdk,self.rules))
            for protected in (table,balance):
                rules = (*self.rules[:3],frozenset({protected.addr}))
                self.drops.before(pawn,self.pc,self.sdk,rules)
                self.assertEqual(snapshot(pawn),original)
                self.assertIsNone(self.drops.after(pawn,self.pc,self.sdk,rules))
        self.assertFalse(self.pickups)

    def test_server_resources_stay_double_with_one_to_six_including_normal_drop(self):
        from ingame.menu import _FARM
        self.assertEqual((_FARM.loot, _FARM.enemies), (2,2))
        self.enterContext(patch.object(party_size,"_host",None))
        party_size.authorize((self.pc.addr,self.world.addr,self.world.GRI.addr),6)
        drops = d.EnemyDrops(base=_FARM.loot,fixed=True)
        for size in (1,2,3,4,5,6,5,1):
            with self.subTest(players=size):
                identity,_,names,blocked = self.party(size)
                rules = identity,2,names,blocked
                self.pickups.clear()
                pawn = self.enemy()
                original = snapshot(pawn)
                drops.before(pawn,self.pc,self.sdk,rules)
                cash = self.balances[_CASH[1]]
                self.pickup(self.item(cash))
                drops.after(pawn,self.pc,self.sdk,rules)
                self.assertEqual(snapshot(pawn),original)
                self.assertEqual(sum(p.Inventory.DefinitionData.BalanceDefinition==cash
                                     for p in self.pickups),2)

    def test_solo_and_host_multiply_actual_resources_once_and_add_separate_bonus(self):
        self.enterContext(patch.object(party_size,"_host",((self.pc.addr,self.world.addr,self.world.GRI.addr),5)))
        for size in (1, 2, 3, 4, 5):
            with self.subTest(players=size):
                rules = self.party(size)
                self.pickups.clear()
                self.sdk.reset_mock()
                pawn = self.enemy()
                original = snapshot(pawn)
                self.drops.before(pawn, self.pc, self.sdk, rules)
                self.assertEqual(snapshot(pawn)[:-1], original)
                gear = pawn.ItemPoolList[-1]
                self.assertIs(gear.ItemPool, self.pool(_GEAR))
                self.assertEqual(gear.PoolProbability, Record(
                    BaseValueConstant=.15/(size+2), BaseValueAttribute=None,
                    InitializationDefinition=None, BaseValueScaleConstant=1.))
                self.spawn.assert_not_called()
                self.roll.assert_not_called()
                cash = self.balances[_CASH[1]]
                self.pickup(self.item(cash))
                self.drops.after(pawn, self.pc, self.sdk, rules)
                self.assertEqual(snapshot(pawn), original)
                self.sdk.find_class.assert_called_with("WillowGame.ItemPool")
                self.spawn.assert_called_once_with(cash, size+1, 14, 0, self.pc, [])
                self.roll.assert_called_once_with(self.pool(_ALWAYS), 14, 0, self.pc, [], None, 1., False)
                grades = [p.Inventory.DefinitionData.BalanceDefinition for p in self.pickups]
                self.assertEqual(grades.count(cash), size+2)
                self.assertEqual(grades.count(self.balances[_SMG[1]]), 1)

    def test_fifth_requires_active_lobby_and_exact_current_multiplier(self):
        rules = self.party(5)
        pawn = self.enemy()
        original = snapshot(pawn)
        self.drops.before(pawn, self.pc, self.sdk, rules)
        self.assertEqual(snapshot(pawn), original)
        with patch.object(party_size,"_host",((self.pc.addr,self.world.addr,self.world.GRI.addr),5)):
            for size in (4,5,4):
                previous,rules = rules,self.party(size)
                self.drops.before(pawn, self.pc, self.sdk, previous)
                self.assertEqual(snapshot(pawn),original)
                self.drops.before(pawn, self.pc, self.sdk, rules)
                self.assertEqual(snapshot(pawn)[:-1],original)
                minimum = size+3
                self.assertEqual(self.drops.after(pawn, self.pc, self.sdk, rules),(0,minimum,minimum,0))
                self.assertEqual(snapshot(pawn),original)
            self.party(6)
            self.drops.before(pawn, self.pc, self.sdk, rules)
            self.assertEqual(snapshot(pawn), original)

    def test_party_change_or_revocation_cancels_fifth_bonus(self):
        pawn = self.enemy()
        original = snapshot(pawn)
        for event in ("leave","change","revoke"):
            with self.subTest(event=event),patch.object(
                    party_size,"_host",((self.pc.addr,self.world.addr,self.world.GRI.addr),5)):
                rules = self.party(5)
                self.drops.before(pawn, self.pc, self.sdk, rules)
                self.assertEqual(snapshot(pawn)[:-1], original)
                if event=="leave":
                    self.world.GRI.PRIArray.pop()
                elif event=="change":
                    self.world.GRI.PRIArray[-1] = Object("WillowPlayerReplicationInfo")
                else:
                    party_size.authorize(None)
                self.assertIsNone(self.drops.after(pawn, self.pc, self.sdk, rules))
                self.assertEqual(snapshot(pawn), original)
                self.assertFalse(self.pickups)

    def test_zero_original_drops_still_yields_minimum_plus_bonus_without_gear(self):
        for name in (_UNARMED, _SUPPLIES):
            with self.subTest(name=name):
                self.pickups.clear()
                pawn = self.enemy(name)
                original = snapshot(pawn)
                self.drops.before(pawn, self.pc, self.sdk, self.rules)
                self.assertEqual(snapshot(pawn), original)
                self.drops.after(pawn, self.pc, self.sdk, self.rules)
                self.assertEqual(len(self.pickups), 4)
                self.assertEqual(snapshot(pawn), original)

    def test_empty_list_only_for_recognized_common_hostiles_without_mission(self):
        pawn = self.enemy()
        pawn.ItemPoolList = []
        balance = Object("AIPawnBalanceDefinition","GD_Population_Loader.Balance.PawnBalance_LoaderGUN",
                         Champion=False)
        pawn.BalanceDefinitionState = Record(BalanceDefinition=balance)
        pawn.IsEnemy = lambda player: player is self.player
        pawn.MissionObjectiveToUpdateOnDeath = pawn.MissionDirectives = None
        for obj,attr,other in ((balance,"Champion",True),(balance,"path","GD_Quest.Unknown"),
                               (pawn,"IsEnemy",lambda player:False),(pawn,"MissionDirectives",object()),
                               (pawn,"MissionObjectiveToUpdateOnDeath",object())):
            original = getattr(obj,attr)
            setattr(obj,attr,other)
            self.drops.before(pawn,self.pc,self.sdk,self.rules)
            self.drops.after(pawn,self.pc,self.sdk,self.rules)
            self.assertFalse(self.pickups)
            setattr(obj,attr,original)
        self.drops.before(pawn,self.pc,self.sdk,self.rules)
        self.assertEqual(self.drops.after(pawn,self.pc,self.sdk,self.rules),(0,4,4,0))
        self.assertEqual(len(self.pickups),4)
        self.assertFalse(pawn.ItemPoolList)

    def test_one_weighted_choice_per_slot_and_only_one_eridium_opportunity(self):
        for first in (True,False):
            self.draw.side_effect = (i/100 for i in range(100))
            pools = Counter(d._bonus_sources(first)[0] for _ in range(100))
            self.assertEqual(pools,Counter({d._ROCKET:20,d._HEAL:20,d._STICK:5 if first else 0,
                                            d._ALWAYS:55 if first else 60}))

    def test_specialized_supplies_keep_original_cash_and_same_pickup_budget(self):
        self.draw.side_effect = [0.,.42,.10,.25]
        rules = self.party(3)
        pawn = self.enemy()
        cash = self.balances[_CASH[1]]
        self.drops.before(pawn,self.pc,self.sdk,rules)
        original = self.pickup(self.item(cash))
        self.roll.side_effect = lambda *_: (True,[self.item(self.balances[_SMG[1]])])
        self.assertEqual(self.drops.after(pawn,self.pc,self.sdk,rules),(1,5,5,0))
        self.assertIs(self.pickups[0],original)
        self.assertEqual(len(self.pickups),6)
        self.spawn.assert_called_once_with(cash,2,14,0,self.pc,[])
        self.assertEqual([c.args[0].path for c in self.roll.call_args_list],
                         [d._STICK,d._ROCKET,d._HEAL])

    def test_unavailable_or_protected_special_slots_fall_back_without_an_extra_drop(self):
        self.draw.side_effect = [.41,.19,.29,.8]
        rules = (*self.rules[:3],frozenset({self.pool(d._STICK).addr}))
        def find(cls,name):
            if name==d._ROCKET:
                raise ValueError("absent")
            return self.pool(name)
        self.sdk.find_object.side_effect = find
        self.roll.side_effect = lambda pool,*args: (False,[]) if pool.path==d._HEAL else self.bonus(pool)
        pawn = self.enemy()
        self.drops.before(pawn,self.pc,self.sdk,rules)
        self.assertEqual(self.drops.after(pawn,self.pc,self.sdk,rules),(0,4,4,0))
        self.assertEqual([c.args[0].path for c in self.roll.call_args_list],
                         [_ALWAYS,_ALWAYS,d._HEAL,_ALWAYS,_ALWAYS])

    def test_failed_bonus_is_bounded_and_reported_only_after_a_real_drop(self):
        pawn = self.enemy()
        self.roll.side_effect = lambda *args: (False, [])
        self.drops.before(pawn,self.pc,self.sdk,self.rules)
        self.assertEqual(self.drops.after(pawn,self.pc,self.sdk,self.rules),(0,0,4,0))
        self.assertEqual(self.roll.call_count,2)
        self.assertFalse(self.pickups)

    def test_only_new_nonmission_resources_are_multiplied(self):
        pawn = self.enemy()
        cash,ammo = (self.balances[path] for _,path in (_CASH,_SMG))
        self.pickup(self.item(cash))
        self.drops.before(pawn, self.pc, self.sdk, self.rules)
        self.pickup(self.item(cash)).bIsMissionItem = True
        self.pickup(self.item(cash)).bIsMissionDirector = True
        self.pickup(self.item(cash)).bCostsToPickUp = True
        self.pickup(self.item(cash)).bIsPickupAttachedToSomething = True
        self.pickup(self.item(ammo))
        self.drops.after(pawn, self.pc, self.sdk, self.rules)
        self.spawn.assert_called_once_with(ammo, 2, 14, 0, self.pc, [])
        self.assertEqual(len(self.pickups), 9)

    def test_crowded_map_checks_old_flags_once_and_finds_new_pickup_after_reorder(self):
        class OldPickup:
            reads = 0

            def __init__(self, address):
                self.address = address

            def _get_address(self):
                return self.address

            @property
            def bDeleteMe(self):
                OldPickup.reads += 1
                return False

        self.pickups.extend(OldPickup(i) for i in range(1,1001))
        pawn = self.enemy()
        self.drops.before(pawn, self.pc, self.sdk, self.rules)
        self.assertEqual(OldPickup.reads, 1000)
        ammo = self.balances[_SMG[1]]
        self.pickup(self.item(ammo))
        self.pickups.reverse()
        self.assertEqual(self.drops.after(pawn,self.pc,self.sdk,self.rules), (1,3,3,0))
        self.assertEqual(OldPickup.reads, 1000)
        self.spawn.assert_called_once_with(ammo, 2, 14, 0, self.pc, [])
        self.sdk.find_object.assert_called_once_with("WillowGame.ItemPoolDefinition", _ALWAYS)

    def test_sevenfold_ultimate_reuses_only_static_asset_checks_within_one_death(self):
        self.enterContext(patch.object(party_size,"_host",((self.pc.addr,self.world.addr,self.world.GRI.addr),5)))
        rules = self.party(5)
        self.player.GetMaxHealth = lambda:100.
        pawn,_,_ = self.hostile("Loader","UltimateBadass",_ULTIMATE)
        pawn.GetMaxHealth = lambda:350.
        original = snapshot(pawn)
        grade = self.balances[_SMG[1]]
        definition = Object("UsableItemDefinition",_SMG[0])
        grade._path_name = Mock(return_value=_SMG[1])
        definition._path_name = Mock(return_value=_SMG[0])
        def ammo():
            item = self.item(grade)
            item.DefinitionData.ItemDefinition = definition
            return item
        self.spawn.side_effect = lambda balance,n,*args: (True,[ammo() for _ in range(n)])
        self.roll.side_effect = lambda pool,*args: (True,[self.boss_weapon() if pool.path==d._VERY_RARE else ammo()])
        self.drops.before(pawn,self.pc,self.sdk,rules)
        self.pickup(ammo())
        self.pickup(ammo()).bIsMissionItem = True
        denied = ammo()
        denied.MissionDenyPickup = Mock(return_value=True)
        self.pickup(denied)
        different = ammo()
        different.DefinitionData.ItemDefinition = Object("UsableItemDefinition","GD_Quest.Special")
        self.pickup(different)
        note = self.drops.after(pawn,self.pc,self.sdk,rules)
        self.assertEqual(snapshot(pawn),original)
        self.assertIn("tiro viola",note)
        self.assertIn("equipaggiamenti extra confermati 1/1",note)
        self.assertIn("risorse normali 1 · aggiunte 31/31",note)
        self.spawn.assert_called_once_with(grade,6,14,0,self.pc,[])
        self.assertEqual(len(self.pickups),4+31+1)
        self.assertEqual(self.pickups[-1].Inventory.Class.Name,"WillowWeapon")
        denied.MissionDenyPickup.assert_called_once_with()
        definition._path_name.assert_called_once_with()
        grade._path_name.assert_called_once_with()
        # Even a new kill in the same map must recheck the definition pair.
        self.spawn.reset_mock()
        definition._path_name.return_value = "GD_Quest.Changed"
        self.roll.side_effect = self.bonus
        second = self.enemy()
        self.drops.before(second,self.pc,self.sdk,rules)
        self.pickup(ammo())
        self.assertEqual(self.drops.after(second,self.pc,self.sdk,rules),(0,8,8,0))
        self.spawn.assert_not_called()
        self.assertEqual(definition._path_name.call_count,2)

    def test_stock_lookup_stops_before_unrelated_or_scripted_tail(self):
        def rows(prefix):
            yield from prefix
            self.fail("read past a complete stock prefix or a rejected list")
        names,blocked = self.rules[2:]
        for name in stock._LISTS:
            with self.subTest(name=name):
                found = d._source(rows(self.enemy(name).ItemPoolList),names,blocked)
                self.assertEqual(found[2],name)
        self.assertIsNone(d._source(rows([self.row(_BLUE)]),names,blocked))
        self.assertIsNone(d._source(rows([self.row(_GEAR),self.row(_MISSION)]),names,blocked))

    def test_minimum_only_reward_checks_both_sizes_without_walking_the_map(self):
        class CountedPickups(list):
            visits = checks = 0

            def __len__(self):
                self.checks += 1
                return super().__len__()

            def __iter__(self):
                for pickup in super().__iter__():
                    self.visits += 1
                    yield pickup

        self.pickups = CountedPickups([None]*1000)
        pawn, _, _ = self.hostile("Loader", "UltimateBadass", _ULTIMATE)
        pawn.ItemPoolList.clear()
        rules = self.party(2)
        self.drops.before(pawn, self.pc, self.sdk, rules)
        self.assertEqual(self.pickups.checks, 1)
        self.assertEqual(self.drops.after(pawn, self.pc, self.sdk, rules), (0,20,20,3))
        self.assertEqual(self.pickups.checks, 2)
        self.assertEqual(self.pickups.visits, 0)
        self.assertEqual(len(self.pickups), 1020)
        self.spawn.assert_not_called()

    def test_minimum_only_reward_still_rejects_oversized_lists_before_and_after(self):
        pawn, _, _ = self.hostile("Loader", "UltimateBadass", _ULTIMATE)
        pawn.ItemPoolList.clear()
        self.pickups.extend([None]*4097)
        with self.assertRaises(ValueError):
            self.drops.before(pawn, self.pc, self.sdk, self.rules)
        self.pickups.pop()
        self.drops.before(pawn, self.pc, self.sdk, self.rules)
        self.pickups.append(None)
        with self.assertRaises(ValueError):
            self.drops.after(pawn, self.pc, self.sdk, self.rules)
        self.spawn.assert_not_called()
        self.roll.assert_not_called()

    def test_same_size_replacement_duplicates_and_deleted_entries(self):
        pawn = self.enemy()
        cash,ammo = (self.balances[path] for _,path in (_CASH,_SMG))
        old = self.pickup(self.item(cash))
        deleted = self.pickup(self.item(cash))
        deleted.bDeleteMe = True
        self.pickups.extend([None, None, None])
        self.drops.before(pawn, self.pc, self.sdk, self.rules)
        self.pickups.clear()
        fresh = self.pickup(self.item(ammo))
        fresh.addr = deleted.addr
        self.pickups.extend([fresh, None])
        self.pickup(self.item(cash)).addr = old.addr
        self.pickup(self.item(cash)).bDeleteMe = True
        self.assertEqual(self.drops.after(pawn,self.pc,self.sdk,self.rules), (1,3,3,0))
        self.spawn.assert_called_once_with(ammo, 2, 14, 0, self.pc, [])

    def test_full_list_limit_applies_before_and_after_native_drop(self):
        pawn = self.enemy()
        original = snapshot(pawn)
        self.pickups.extend([None]*4097)
        with self.assertRaises(ValueError):
            self.drops.before(pawn, self.pc, self.sdk, self.rules)
        self.assertEqual(snapshot(pawn), original)
        self.pickups.pop()
        self.drops.before(pawn, self.pc, self.sdk, self.rules)
        self.pickup(self.item(self.balances[_CASH[1]]))
        with self.assertRaises(ValueError):
            self.drops.after(pawn, self.pc, self.sdk, self.rules)
        self.assertEqual(snapshot(pawn), original)
        self.spawn.assert_not_called()
        self.roll.assert_not_called()

    def test_two_successful_resource_drops_are_both_multiplied_gear_remains_single(self):
        pawn = self.enemy()
        self.drops.before(pawn, self.pc, self.sdk, self.rules)
        for balance in self.balances.values():
            self.pickup(self.item(balance))
        self.pickup(Object("WillowWeapon", WorldInfo=self.world))
        self.drops.after(pawn, self.pc, self.sdk, self.rules)
        self.assertCountEqual([c.args[:2] for c in self.spawn.call_args_list],
                              [(balance,2) for balance in self.balances.values()])
        self.roll.assert_called_once()
        self.assertEqual(len(self.pickups), 8)

    def test_changing_maps_between_hooks_restores_the_list_without_spawning(self):
        pawn = self.enemy()
        original = snapshot(pawn)
        self.drops.before(pawn, self.pc, self.sdk, self.rules)
        self.world.CommittedPersistentLevel = Object("Level")
        self.drops.after(pawn, self.pc, self.sdk, self.rules)
        self.assertEqual(snapshot(pawn), original)
        self.spawn.assert_not_called()
        self.roll.assert_not_called()

    def test_custom_lists_and_lists_not_in_the_verified_set_stay_unchanged(self):
        custom = self.enemy()
        custom.ItemPoolList[0] = self.row(_MISSION)
        partial = self.enemy()
        partial.ItemPoolList = partial.ItemPoolList[-3:]
        for pawn, rules in ((custom, self.rules), (partial, self.rules),
                            (self.enemy(), (self.identity, 3, frozenset({_SUPPLIES}), frozenset()))):
            original = snapshot(pawn)
            self.drops.before(pawn, self.pc, self.sdk, rules)
            self.assertEqual(snapshot(pawn), original)
            self.drops.after(pawn, self.pc, self.sdk, rules)
            self.assertEqual(snapshot(pawn), original)
        self.assertFalse(self.pickups)

    def test_inactive_rules_invalid_multipliers_and_missing_resources_are_noops(self):
        pawn = self.enemy()
        original = snapshot(pawn)
        blocked = frozenset(self.pool(path).addr for path in _RESOURCES)
        for rules in (None, (self.identity, 2, *self.rules[2:]), (self.identity, 3., *self.rules[2:]),
                      (self.identity, 8, *self.rules[2:]), (*self.rules[:3], blocked)):
            self.drops.before(pawn, self.pc, self.sdk, rules)
            self.assertEqual(snapshot(pawn), original)
            self.drops.after(pawn)
        self.sdk.find_object.assert_not_called()

    def test_never_duplicates_mission_rows_or_uses_a_protected_pool(self):
        pawn = self.enemy()
        # A quest can add both custom and otherwise ordinary pools after the list.
        pawn.ItemPoolList.extend([self.row(_MISSION), self.row(stock._MONEY)])
        original = snapshot(pawn)
        blocked = frozenset(self.pool(p).addr for p in (stock._HEALTH, _ALWAYS, _GEAR, _MISSION))
        rules = (*self.rules[:3], blocked)
        self.drops.before(pawn, self.pc, self.sdk, rules)
        counts = draws(pawn)
        for path in (stock._HEALTH, _GEAR, _MISSION, _SKINS):
            self.assertEqual(counts[path], 1)
        self.assertEqual(counts[stock._MONEY], 2)
        self.assertEqual(counts[_ALWAYS], 0)
        self.drops.after(pawn, self.pc, self.sdk, rules)
        self.assertNotIn(self.pool(_ALWAYS), [c.args[0] for c in self.roll.call_args_list])
        self.assertEqual(snapshot(pawn), original)

    def test_reentrant_request_does_not_multiply_twice(self):
        pawn = self.enemy()
        original = snapshot(pawn)
        self.drops.before(pawn, self.pc, self.sdk, self.rules)
        once = snapshot(pawn)
        self.assertGreater(len(once), len(original))
        self.drops.before(pawn, self.pc, self.sdk, self.rules)
        self.assertEqual(snapshot(pawn), once)
        self.drops.after(pawn, self.pc, self.sdk, self.rules)
        self.assertEqual(snapshot(pawn), original)
        total = len(self.pickups)
        self.assertEqual(total, 4)
        self.drops.after(pawn, self.pc, self.sdk, self.rules)
        self.assertEqual(len(self.pickups), total)
        self.assertEqual(snapshot(pawn), original)

    def test_missing_ammo_pool_falls_back_to_big_cash(self):
        pawn = self.enemy(_UNARMED)
        pawn.ItemPoolList[1] = self.row(stock._BIG)
        original = snapshot(pawn)

        def find(cls,path):
            if path == _ALWAYS:
                raise ValueError("unloaded")
            return self.pool(path)

        self.sdk.find_object.side_effect = find
        self.drops.before(pawn, self.pc, self.sdk, self.rules)
        self.assertEqual(snapshot(pawn), original)
        self.drops.after(pawn, self.pc, self.sdk, self.rules)
        self.assertEqual(len(self.pickups), 4)
        self.assertEqual({c.args[0].path for c in self.roll.call_args_list}, {stock._BIG})
        self.assertEqual([c.args[1] for c in self.sdk.find_object.call_args_list], [_ALWAYS, stock._BIG])
        self.assertEqual(snapshot(pawn), original)

    def test_preserve_foreign_changes_to_tail_and_restore_other_enemy_independently(self):
        pawn, other = self.enemy(), self.enemy()
        original = snapshot(other)
        self.drops.before(pawn, self.pc, self.sdk, self.rules)
        self.drops.before(other, self.pc, self.sdk, self.rules)
        self.assertGreater(len(other.ItemPoolList), len(original))
        pawn.ItemPoolList[-1] = self.row(_MISSION)
        changed = snapshot(pawn)
        self.drops.after(pawn)
        self.assertEqual(snapshot(pawn), changed)
        self.drops.after(other)
        self.assertEqual(snapshot(other), original)

    def test_wrapped_array_fills_empty_gear_row_in_place_and_cleans_up(self):
        class WrappedArray(list):
            def emplace_struct(self):
                probability = Record(BaseValueConstant=0., BaseValueAttribute=None,
                                     InitializationDefinition=None, BaseValueScaleConstant=0.)
                super().append(Row(ItemPool=None, PoolProbability=probability))

            def append(self, value):
                raise AssertionError("A copied row may be zeroed in a native array")

            extend = append

        pawn = self.enemy()
        pawn.ItemPoolList = WrappedArray(pawn.ItemPoolList)
        original = snapshot(pawn)
        self.drops.before(pawn, self.pc, self.sdk, self.rules)
        self.assertEqual(snapshot(pawn)[:-1], original)
        bonus = pawn.ItemPoolList[-1]
        self.assertIs(bonus.ItemPool, self.pool(_GEAR))
        self.assertEqual(bonus.PoolProbability, Record(
            BaseValueConstant=.15/3, BaseValueAttribute=None,
            InitializationDefinition=None, BaseValueScaleConstant=1.))
        self.drops.after(pawn)
        self.assertEqual(snapshot(pawn), original)

    def test_partial_append_failure_restores_owned_rows_and_permits_retry(self):
        class ShortWrite(list):
            def append(self, row):
                super().append(row)
                raise RuntimeError("interrupted")

        pawn = self.enemy()
        original = snapshot(pawn)
        pawn.ItemPoolList = ShortWrite(pawn.ItemPoolList)
        with self.assertRaises(RuntimeError):
            self.drops.before(pawn, self.pc, self.sdk, self.rules)
        self.assertEqual(snapshot(pawn), original)
        pawn.ItemPoolList = list(pawn.ItemPoolList)
        self.drops.before(pawn, self.pc, self.sdk, self.rules)
        self.assertEqual(draws(pawn)[_GEAR], 2)
        self.drops.after(pawn)
        self.assertEqual(snapshot(pawn), original)

    def test_guests_wrong_actor_and_stale_identity_do_not_change_any_row(self):
        pawn = self.enemy()
        original = snapshot(pawn)
        for i in range(4):
            identity = list(self.identity)
            identity[i] += 4
            self.drops.before(pawn, self.pc, self.sdk, (tuple(identity), *self.rules[1:]))
            self.assertEqual(snapshot(pawn), original)
        for obj, attr, value in ((self.world,"NetMode",3), (pawn,"WorldInfo",Object("WorldInfo")),
                                 (pawn,"bDeleteMe",True), (pawn.Class,"Name","WillowPlayerPawn"),
                                 (self.world,"PreparingLevelNames",["NextMap"])):
            previous = getattr(obj, attr)
            setattr(obj, attr, value)
            self.drops.before(pawn, self.pc, self.sdk, self.rules)
            self.assertEqual(snapshot(pawn), original)
            setattr(obj, attr, previous)

    def test_party_change_and_missing_host_cancel_bonus(self):
        pawn = self.enemy()
        original = snapshot(pawn)
        rules = self.party(2)
        guest = self.world.GRI.PRIArray[1]
        for players in ([self.pri, guest, Object("WillowPlayerReplicationInfo")],
                        [guest, Object("WillowPlayerReplicationInfo")], [self.pri, self.pri]):
            self.world.GRI.PRIArray = players
            self.drops.before(pawn, self.pc, self.sdk, rules)
            self.assertEqual(snapshot(pawn), original)

    def pump(self,level=0):
        self.player.Location = Record(X=910.,Y=500.,Z=50.)
        return self.drops.pump(lambda:self.pc,self.sdk,self.rules,level)

    def kill(self,pawn=None):
        pawn = pawn or self.enemy()
        original = snapshot(pawn)
        self.drops.before(pawn,self.pc,self.sdk,self.rules)
        result = self.drops.after(pawn,self.pc,self.sdk,self.rules)
        self.assertEqual(snapshot(pawn),original)
        return result

    def test_draws_shared_across_burst_then_drain_from_original_positions(self):
        self.drops = d.EnemyDrops(base=2,fixed=True)
        self.rules = self.identity,2,*self.party(2)[2:]
        self.assertEqual(self.pump(),(0,""))
        self.assertEqual(self.kill(),(0,3,3,0))
        second = self.enemy()
        second.Location = Record(X=800.,Y=1.,Z=-20.)
        self.assertIn("in coda 3",self.kill(second))
        ref = weakref.ref(second)
        del second
        self.assertIsNone(ref())
        self.assertEqual(len(self.pickups),3)
        self.assertEqual(self.drops.stats()["bonus_resources"],3)
        self.assertEqual(self.pump(2),(2,""))
        self.assertEqual(self.drops.stats()["bonus_resources"],4)
        self.assertEqual(self.pump(1),(0,""))
        self.assertEqual(len(self.pickups),6)
        self.assertEqual(self.drops.stats()["bonus_resources"],6)
        for pickup in self.pickups[3:]:
            self.assertEqual(pickup.Location,Record(X=800.,Y=1.,Z=0.))
        self.assertEqual(self.player.Location,Record(X=910.,Y=500.,Z=50.))
        self.assertEqual(self.pump(),(0,""))
        self.assertEqual(self.roll.call_count,6)

    def test_five_players_burst_uses_one_global_budget_and_preserves_the_total(self):
        self.enterContext(patch.object(party_size,"_host",None))
        party_size.authorize((self.pc.addr,self.world.addr,self.world.GRI.addr),5)
        self.rules = self.identity,2,*self.party(5)[2:]
        for level,limit in enumerate((3,2,1)):
            with self.subTest(level=level):
                self.pickups.clear()
                self.drops = d.EnemyDrops(base=2,fixed=True)
                self.pump(level)
                for _ in range(10):
                    self.kill()
                self.assertEqual(len(self.pickups),limit)
                for _ in range(30):
                    before = len(self.pickups)
                    pending,note = self.pump(level)
                    self.assertFalse(note)
                    self.assertLessEqual(len(self.pickups)-before,limit)
                    self.assertEqual(pending+len(self.pickups),30)
                    if not pending:
                        break
                self.assertEqual(len(self.pickups),30)
                self.assertEqual(self.pump(level),(0,""))

    def test_direct_copies_and_gear_immediate_but_bonus_eridium_only_once(self):
        self.pump(2)
        self.player.GetMaxHealth = lambda:100.
        pawn,_,_ = self.hostile("Loader","UltimateBadass",_ULTIMATE)
        pawn.GetMaxHealth = lambda:350.
        self.draw.return_value = .42
        self.roll.side_effect = lambda pool,*args: (True,[
            self.boss_weapon() if pool.path==d._VERY_RARE else self.item(self.balances[_SMG[1]])])
        self.drops.before(pawn,self.pc,self.sdk,self.rules)
        original = self.pickup(self.item(self.balances[_SMG[1]]))
        note = self.drops.after(pawn,self.pc,self.sdk,self.rules)
        self.assertIn("tiro viola",note)
        self.assertIn("in coda 12",note)
        self.assertIs(self.pickups[0],original)
        self.assertEqual(len(self.pickups),5)
        self.assertEqual(self.pickups[-1].Inventory.Class.Name,"WillowWeapon")
        self.spawn.assert_called_once()
        for n in range(9,-1,-3):
            self.assertEqual(self.pump(0),(n,""))
        self.assertEqual(len(self.pickups),17)
        self.assertEqual(Counter(c.args[0].path for c in self.roll.call_args_list),
                         Counter({d._STICK:1,d._VERY_RARE:1,_ALWAYS:12}))

    def test_merged_inventory_sees_original_and_reordered_quest_gear_in_two_passes(self):
        class Counted(list):
            passes = 0
            def __iter__(self):
                self.passes += 1
                return super().__iter__()
        self.pickups = Counted()
        self.player.GetMaxHealth = lambda:100.
        pawn,_,_ = self.hostile("Loader","WAR",_ARMED,champion=False)
        pawn.GetMaxHealth = lambda:200.
        existing = self.boss_weapon()
        self.pickup(existing)
        self.drops.before(pawn,self.pc,self.sdk,self.rules)
        native = self.pickup(self.item(self.balances[_SMG[1]]))
        quest = self.boss_weapon()
        self.pickup(quest).bIsMissionItem = True
        self.pickups.reverse()
        self.roll.side_effect = lambda pool,*args: (
            (True,[quest]) if pool.path==d._RARE else self.bonus(pool))
        note = self.drops.after(pawn,self.pc,self.sdk,self.rules)
        self.assertIn("equipaggiamenti extra confermati 0/1",note)
        self.assertEqual(self.pickups.passes,2)
        self.assertIs(self.pickups[1],native)
        self.spawn.assert_called_once()
        quest.DropFrom.assert_not_called()
        existing.DropFrom.assert_not_called()

    def test_changed_inventory_during_multiplication_rechecks_live_gear(self):
        self.player.GetMaxHealth = lambda:100.
        pawn,_,_ = self.hostile("Loader","WAR",_ARMED,champion=False)
        pawn.GetMaxHealth = lambda:200.
        quest = self.boss_weapon()
        def issue(balance,n,*args):
            self.pickup(quest).bIsMissionItem = True
            return True,[self.item(balance) for _ in range(n)]
        self.spawn.side_effect = issue
        self.roll.side_effect = lambda pool,*args: (
            (True,[quest]) if pool.path==d._RARE else self.bonus(pool))
        self.drops.before(pawn,self.pc,self.sdk,self.rules)
        self.pickup(self.item(self.balances[_SMG[1]]))
        note = self.drops.after(pawn,self.pc,self.sdk,self.rules)
        self.assertIn("equipaggiamenti extra confermati 0/1",note)
        quest.DropFrom.assert_not_called()

    def test_deferred_supply_rechecks_active_roster_rules_level_and_travel(self):
        for change in ("party","rules","level","travel","countdown","menu","disabled","expired","cap"):
            with self.subTest(change=change):
                self.drops = d.EnemyDrops(base=3)
                self.pickups.clear()
                self.world.PreparingLevelNames = []
                self.world.Game = Record(TravelCountdownTime=0)
                self.pc.bReturningToMenu = False
                self.world.CommittedPersistentLevel = self.level
                self.rules = self.party(2)
                self.pump(2)
                self.assertIn("in coda 4",self.kill())
                self.roll.reset_mock()
                if change=="party":
                    self.party(2)
                if change=="rules":
                    self.rules = (*self.rules[:3],frozenset({42}))
                if change=="level":
                    self.world.CommittedPersistentLevel = Object("Level",addr=self.level.addr)
                if change=="travel":
                    self.world.PreparingLevelNames = ["Next"]
                if change=="countdown":
                    self.world.Game.TravelCountdownTime = 1
                if change=="menu":
                    self.pc.bReturningToMenu = True
                if change=="disabled":
                    self.rules = None
                if change=="cap":
                    self.pickups.extend([None]*4096)
                now = d.monotonic()+(10 if change=="expired" else 0)
                with patch.object(d,"monotonic",return_value=now):
                    pending,note = self.pump()
                self.assertEqual(pending,0)
                self.assertTrue(note)
                self.assertEqual(self.pump(),(0,""))
                self.roll.assert_not_called()

    def test_disabled_farm_clears_all_queued_batches_without_a_game_call(self):
        self.pump(2)
        self.kill()
        self.kill()
        get_pc = Mock()
        remaining,note = self.drops.pump(get_pc,self.sdk,None,0)
        self.assertEqual(remaining,0)
        self.assertIn("annullati 7",note)
        get_pc.assert_not_called()
        self.assertEqual(self.pump(),(0,""))
        self.assertEqual(len(self.pickups),1)

    def test_no_weak_level_or_unusable_location_falls_back_to_sync_supply(self):
        for reason in ("weak","location"):
            with self.subTest(reason=reason):
                self.pump(2)
                self.pickups.clear()
                if reason=="location":
                    self.player.Location = None
                self.sdk.weak = lambda obj: (
                    (lambda:None) if obj is self.level and reason=="weak" else weakref.ref(obj))
                self.assertEqual(self.kill(),(0,4,4,0))
                self.assertEqual(len(self.pickups),4)
                self.assertEqual(self.pump(),(0,""))

    def test_full_queue_preserves_all_requested_extras_without_unbounded_growth(self):
        self.pump(2)
        with patch.object(d,"_MAX_SLOTS",3):
            self.assertIn("in coda 3",self.kill())
            self.assertEqual(self.kill(),(0,4,4,0))
            self.assertEqual(len(self.pickups),5)
            self.assertEqual(self.pump(),(0,""))
            self.assertEqual(len(self.pickups),8)

    def test_ambiguous_native_error_retires_only_affected_batch_and_no_retry(self):
        self.pump(2)
        self.kill()
        self.kill()
        self.roll.side_effect = RuntimeError("delivery unknown")
        remaining,note = self.pump()
        self.assertEqual(remaining,4)
        self.assertIn("non verificati",note)
        self.roll.side_effect = self.bonus
        self.assertEqual(self.pump(),(1,""))
        self.assertEqual(self.pump(),(0,""))
        self.assertEqual(self.roll.call_count,6)
        self.assertEqual(len(self.pickups),5)

    def test_deferred_duplicate_or_denied_item_does_not_spawn_again(self):
        self.pump(2)
        original = self.item(self.balances[_SMG[1]])
        denied = self.item(self.balances[_SMG[1]])
        denied.MissionDenyPickup = lambda:True
        denied.DropFrom = Mock()
        self.roll.side_effect = [(True,[i]) for i in (original,original,denied)]
        self.kill()
        remaining,note = self.pump()
        self.assertEqual(remaining,0)
        self.assertIn("mancanti 3",note)
        self.assertEqual(len(self.pickups),1)
        denied.DropFrom.assert_not_called()
