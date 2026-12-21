"""Replay stock enemy loot requests with value-like structs and synthetic UE3 objects."""
from collections import Counter
from copy import copy
from itertools import count
from pathlib import Path
import sys
from types import SimpleNamespace as Record
import unittest
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
from ingame import enemy_drops as d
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
_RESOURCES = (stock._MONEY, stock._HEALTH, *stock._AMMO,
              stock._RES+"Eridium_Bar", stock._RES+"Eridium_Stick")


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


def snapshot(pawn):
    return tuple((row.ItemPool, tuple(vars(row.PoolProbability).items()))
                 for row in pawn.ItemPoolList)


def draws(pawn):
    return Counter(row.ItemPool.path for row in pawn.ItemPoolList)


class EnemyDropTests(unittest.TestCase):
    def setUp(self):
        self.drops = d.EnemyDrops()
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

    def item(self, balance):
        path = next(name for name,grade in (_CASH,_SMG) if self.balances[grade] is balance)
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

    def test_solo_and_host_multiply_actual_resources_once_and_add_separate_bonus(self):
        for size in (1, 2, 3, 4):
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
        self.assertEqual(self.drops.after(pawn,self.pc,self.sdk,self.rules),(0,4,4))
        self.assertEqual(len(self.pickups),4)
        self.assertFalse(pawn.ItemPoolList)

    def test_failed_bonus_is_bounded_and_reported_only_after_a_real_drop(self):
        pawn = self.enemy()
        self.roll.side_effect = lambda *args: (False, [])
        self.drops.before(pawn,self.pc,self.sdk,self.rules)
        self.assertEqual(self.drops.after(pawn,self.pc,self.sdk,self.rules),(0,0,4))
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
        for rules in (None, (self.identity, 2, *self.rules[2:]),
                      (self.identity, 7, *self.rules[2:]), (*self.rules[:3], blocked)):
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
