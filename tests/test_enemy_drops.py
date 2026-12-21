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
        self.pools = {}
        self.sdk = Mock()
        self.sdk.find_object.return_value = self.pool(_ALWAYS)
        self.rules = self.party(1)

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
                      ItemPoolList=[self.row(path) for path in stock._LISTS[name][1]])

    def test_solo_and_host_add_resources_before_loot_then_restore_exactly(self):
        for size in (1, 2, 3, 4):
            with self.subTest(players=size):
                rules = self.party(size)
                pawn = self.enemy()
                original = snapshot(pawn)
                self.drops.before(pawn, self.pc, self.sdk, rules)
                counts = draws(pawn)
                for path in _RESOURCES:
                    self.assertEqual(counts[path], size+2, path)
                self.assertEqual(counts[_ALWAYS], 1)
                self.assertEqual(counts[_SKINS], 1)
                self.assertEqual(counts[_GEAR], 2)
                applied = snapshot(pawn)
                self.assertEqual(applied[:len(original)], original)
                for resource in original:
                    if resource[0].path in _RESOURCES:
                        self.assertEqual(applied.count(resource), size+2)
                bonus = next(row for row in pawn.ItemPoolList if row.ItemPool.path == _ALWAYS)
                self.assertIs(bonus.ItemPool, self.pool(_ALWAYS))
                self.assertEqual(vars(bonus.PoolProbability), dict(
                    BaseValueConstant=1., BaseValueAttribute=None,
                    InitializationDefinition=None, BaseValueScaleConstant=1.))
                gear = next(row for row in pawn.ItemPoolList[len(original):] if row.ItemPool.path == _GEAR)
                self.assertEqual(gear.PoolProbability, Record(
                    BaseValueConstant=.15/(size+2), BaseValueAttribute=None,
                    InitializationDefinition=None, BaseValueScaleConstant=1.))
                self.drops.after(pawn)
                self.assertEqual(snapshot(pawn), original)
        self.sdk.find_object.assert_called_with("WillowGame.ItemPoolDefinition", _ALWAYS)

    def test_unarmed_and_supply_lists_do_not_gain_gear_or_new_currencies(self):
        for name in (_UNARMED, _SUPPLIES):
            with self.subTest(name=name):
                pawn = self.enemy(name)
                original = snapshot(pawn)
                self.drops.before(pawn, self.pc, self.sdk, self.rules)
                counts = draws(pawn)
                self.assertEqual(counts[_GEAR], 0)
                self.assertEqual(counts[_SKINS], int(name == _UNARMED))
                for path in _RESOURCES:
                    self.assertEqual(counts[path], 3 if path in stock._LISTS[name][1] else 0)
                self.assertEqual(counts[_ALWAYS], 4 if name == _SUPPLIES else 1)
                self.drops.after(pawn)
                self.assertEqual(snapshot(pawn), original)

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
            self.drops.after(pawn)
            self.assertEqual(snapshot(pawn), original)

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
        self.drops.before(pawn, self.pc, self.sdk, (*self.rules[:3], blocked))
        counts = draws(pawn)
        for path in (stock._HEALTH, _GEAR, _MISSION, _SKINS):
            self.assertEqual(counts[path], 1)
        self.assertEqual(counts[stock._MONEY], 4)
        self.assertEqual(counts[_ALWAYS], 0)
        self.drops.after(pawn)
        self.assertEqual(snapshot(pawn), original)

    def test_reentrant_request_does_not_multiply_twice(self):
        pawn = self.enemy()
        original = snapshot(pawn)
        self.drops.before(pawn, self.pc, self.sdk, self.rules)
        once = snapshot(pawn)
        self.assertGreater(len(once), len(original))
        self.drops.before(pawn, self.pc, self.sdk, self.rules)
        self.assertEqual(snapshot(pawn), once)
        self.drops.after(pawn)
        self.assertEqual(snapshot(pawn), original)
        self.drops.after(pawn)
        self.assertEqual(snapshot(pawn), original)

    def test_big_cash_and_missing_bonus_pool_keep_stock_rolls(self):
        pawn = self.enemy(_UNARMED)
        pawn.ItemPoolList[1] = self.row(stock._BIG)
        original = snapshot(pawn)
        self.sdk.find_object.side_effect = ValueError("unloaded")
        self.drops.before(pawn, self.pc, self.sdk, self.rules)
        counts = draws(pawn)
        self.assertEqual(counts[stock._BIG], 3)
        self.assertEqual(counts[stock._MONEY], 0)
        self.assertEqual(counts[stock._AMMO[0]], 3)
        self.assertEqual(counts[_ALWAYS], 0)
        self.drops.after(pawn)
        self.assertEqual(snapshot(pawn), original)

    def test_preserve_foreign_changes_to_tail_and_restore_other_enemy_independently(self):
        pawn, other = self.enemy(), self.enemy(_UNARMED)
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

    def test_partial_append_failure_restores_owned_rows_and_permits_retry(self):
        class ShortWrite(list):
            def extend(self, rows):
                super().extend(rows[:2])
                raise RuntimeError("interrupted")

        pawn = self.enemy()
        original = snapshot(pawn)
        pawn.ItemPoolList = ShortWrite(pawn.ItemPoolList)
        with self.assertRaises(RuntimeError):
            self.drops.before(pawn, self.pc, self.sdk, self.rules)
        self.assertEqual(snapshot(pawn), original)
        pawn.ItemPoolList = list(pawn.ItemPoolList)
        self.drops.before(pawn, self.pc, self.sdk, self.rules)
        self.assertEqual(draws(pawn)[stock._MONEY], 3)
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
