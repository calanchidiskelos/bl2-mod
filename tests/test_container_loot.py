"""Replay opened BL2 containers with synthetic actors. No game, SDK or input."""
from itertools import count
from pathlib import Path
import sys
from types import SimpleNamespace as Record
import unittest
from unittest.mock import Mock, call, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
from ingame import container_loot as loot


MONEY = "GD_Currency.A_Item.Currency_Big"
ERIDIUM = "GD_Currency.A_Item.EridiumStick"
AMMO = "GD_Ammodrops.Pickups.AmmoDrop_Repeater_Pistol_Clip"
HEALTH = "GD_BuffDrinks.A_Item.BuffDrink_HealingInstant"


def pos(x=0., y=0., z=0.):
    return Record(X=x, Y=y, Z=z)


class Actor:
    """Keep UObject-like identity semantics even when coordinates are identical."""
    addresses = count(0x100000, 0x1000)

    def __init__(self, kind, **fields):
        self.addr = next(self.addresses)
        self.Class = Record(Name=kind)
        self.bDeleteMe = self.bHidden = False
        self.__dict__.update(fields)

    def _get_address(self):
        return self.addr


class ContainerLootTests(unittest.TestCase):
    def setUp(self):
        self.now = 50.
        self.enterContext(patch.object(loot, "monotonic", side_effect=lambda: self.now))
        self.level = Actor("Level")
        self.world = Actor("WorldInfo", NetMode=2, CommittedPersistentLevel=self.level,
                           PreparingLevelNames=[])
        self.pawn = Actor("WillowPlayerPawn", WorldInfo=self.world, Location=pos(100, 100),
                          InjuredState=0, GetHealth=Mock(return_value=100.),
                          GetMaxHealth=Mock(return_value=100.), FastTrace=Mock(return_value=True))
        self.settings = Record(PlayerInteractionDistance=300.)
        self.pickups = []
        globals_ = Record(PickupList=self.pickups, GetGlobalsDefinition=lambda: self.settings)
        self.take = Mock()
        self.pc = Actor("WillowPlayerController", WorldInfo=self.world, Pawn=self.pawn,
                        CalcViewActorLocation=pos(100, 100, 60), IsPaused=Mock(return_value=False),
                        GetWillowGlobals=lambda: globals_, GetCurrentPickupable=Mock(return_value=None),
                        HasRoomInInventoryFor=Mock(return_value=True), PickupPickupable=self.take)
        self.get_pc = Mock(return_value=self.pc)
        self.identity = tuple(a.addr for a in (self.pc, self.pawn, self.world, self.level))
        self.collector = loot.ContainerLoot()

    def item(self, name=MONEY, distance=183.):
        definition = Actor("UsableItemDefinition", _path_name=lambda: name)
        inv = Actor("WillowUsableItem", WorldInfo=self.world, MissionDenyPickup=Mock(return_value=False),
                    DefinitionData=Record(ItemDefinition=definition))
        box = Actor("WillowInteractiveObject", WorldInfo=self.world, LastUsedComponent=object(),
                    FastTrace=Mock(return_value=False),
                    bCanBeUsed=[0, 0], Location=pos(280, 100))
        pickup = Actor("WillowPickup", WorldInfo=self.world, Base=box, bIsPickupAttachedToSomething=True,
                       bPickupAtRest=True,
                       bPickupable=True, bIsMissionItem=False, bIsMissionDirector=False, bCostsToPickUp=False,
                       Location=pos(100+distance, 100), PickedUpByActor=None, Inventory=inv,
                       Pickupable_IsEnabled=Mock(return_value=True), DenyPickupAttempt=Mock(return_value=False))
        self.pickups.append(pickup)
        return pickup

    def step(self, elapsed=.25):
        self.now += elapsed
        return self.collector.update(self.get_pc, self.identity)

    def test_open_dumpster_money_at_183_units_attempted_once_then_cooldown(self):
        money = self.item()
        status = self.step()
        self.take.assert_called_once_with(money, False)
        self.assertIsInstance(status, str)
        self.assertLess(len(status), 240)
        self.assertNotIn(MONEY, status)
        self.assertIsNone(self.step())
        self.take.assert_called_once()
        self.assertIsNone(self.step(2.1))
        self.assertEqual(self.take.call_args_list, [call(money, False)] * 2)

    def test_disabled_never_resolves_player_and_identity_changes_block_pickup(self):
        self.item()
        self.collector.update(self.get_pc, None)
        self.get_pc.assert_not_called()
        for i in range(4):
            stale = list(self.identity)
            stale[i] += 1
            self.now += .25
            self.collector.update(self.get_pc, tuple(stale))
        self.take.assert_not_called()

    def test_solo_can_collect_resources_but_not_full_health(self):
        self.world.NetMode = 0
        ammo = self.item(AMMO)
        eridium = self.item(ERIDIUM)
        health = self.item(HEALTH)
        self.step()
        self.assertCountEqual(self.take.call_args_list, [call(ammo, False), call(eridium, False)])
        self.pawn.GetHealth.return_value = 73.
        self.step()
        self.take.assert_called_with(health, False)

    def test_player_must_be_local_authority_on_foot_in_the_same_world(self):
        self.item()
        for obj, key, bad in (
                (self.world, "NetMode", 3), (self.world, "NetMode", 1),
                (self.world, "PreparingLevelNames", ["another map"]),
                (self.pc, "bDeleteMe", True), (self.pc, "Pawn", None),
                (self.pawn, "bDeleteMe", True), (self.pawn, "InjuredState", 1),
                (self.pawn, "WorldInfo", Actor("WorldInfo")),
                (self.pawn.Class, "Name", "WillowVehicle")):
            with self.subTest(field=key, bad=bad), patch.object(obj, key, bad):
                self.step()
                self.take.assert_not_called()
        self.pc.IsPaused.return_value = True
        self.step()
        self.take.assert_not_called()

    def test_opening_must_have_finished_and_pickup_must_be_attached(self):
        money = self.item()
        for obj, key, bad in (
                (money, "Base", None), (money, "bIsPickupAttachedToSomething", False),
                (money.Base.Class, "Name", "WillowAIPawn"), (money.Base, "bDeleteMe", True),
                (money.Base, "WorldInfo", Actor("WorldInfo")), (money.Base, "LastUsedComponent", None),
                (money.Base, "bCanBeUsed", [1, 0]), (money.Base, "bCanBeUsed", [])):
            with self.subTest(field=key), patch.object(obj, key, bad):
                self.step()
                self.take.assert_not_called()
        self.step()
        self.take.assert_called_once_with(money, False)

    def test_rejects_equipment_echo_mission_and_imprecise_resource_names(self):
        for name in ("GD_Weap_Pistol.A_Weapons.Pistol_Vladof",
                     "GD_LevelEchoChallenges.ItemDefs.ID_LevelEchoChallenge",
                     ERIDIUM+"_Mission", "Other."+MONEY):
            self.item(name)
        self.item().Inventory.Class.Name = "WillowMissionItem"
        self.item().Inventory.MissionDenyPickup.return_value = True
        self.item().Inventory.DefinitionData.ItemDefinition.Class.Name = "MissionItemDefinition"
        self.item().Inventory.WorldInfo = Actor("WorldInfo")
        self.item().Inventory.bDeleteMe = True
        self.item().bIsMissionDirector = True
        self.item().bIsMissionItem = True
        self.assertIsNone(self.step())
        self.take.assert_not_called()

    def test_disabled_hidden_deleted_claimed_paid_and_full_are_not_collected(self):
        self.item().bPickupable = False
        self.item().bHidden = True
        self.item().bDeleteMe = True
        self.item().PickedUpByActor = Actor("WillowPlayerPawn")
        self.item().bCostsToPickUp = True
        self.item().WorldInfo = Actor("WorldInfo")
        self.item().Pickupable_IsEnabled.return_value = False
        self.item().DenyPickupAttempt.return_value = True
        self.assertIsNone(self.step())
        self.take.assert_not_called()
        self.pickups.clear()
        self.item(AMMO)
        self.pc.HasRoomInInventoryFor.return_value = False
        self.step()
        self.take.assert_not_called()

    def test_reach_is_bounded_even_when_native_interaction_distance_is_large(self):
        self.item(distance=220.)
        self.settings.PlayerInteractionDistance = 150.
        self.step()
        self.take.assert_not_called()
        self.pickups.clear()
        self.item(distance=550.)
        self.settings.PlayerInteractionDistance = 2000.
        self.step()
        self.take.assert_not_called()
        self.pickups.clear()
        self.item()
        self.pc.CalcViewActorLocation = pos(330, 100)
        self.step()
        self.take.assert_not_called()
        self.pc.CalcViewActorLocation = pos(100, 100, 60)
        self.settings.PlayerInteractionDistance = float("nan")
        self.step()
        self.take.assert_not_called()

    def test_open_lip_can_pass_its_own_trace_without_aim_but_walls_still_block(self):
        money = self.item()
        self.item(ERIDIUM)
        self.pawn.FastTrace.return_value = False
        self.step()
        self.take.assert_not_called()
        money.Base.FastTrace.return_value = True
        self.step()
        self.take.assert_called_once_with(money, False)
        self.pc.GetCurrentPickupable.assert_not_called()

    def ground(self,name=MONEY):
        drop = self.item(name)
        drop.Base = None
        drop.bIsPickupAttachedToSomething = False
        return drop

    def test_loose_resources_behind_beside_and_in_front_use_player_radius_without_aim(self):
        self.settings.PlayerInteractionDistance = 350.
        behind = self.ground(AMMO)
        behind.Location = pos(-250,100)
        side = self.ground(ERIDIUM)
        side.Location = pos(100,300)
        front = self.ground()
        self.step()
        self.assertCountEqual(self.take.call_args_list,[call(p,False) for p in (behind,side,front)])
        self.pc.GetCurrentPickupable.assert_not_called()

    def test_loose_drop_must_be_at_rest_free_reachable_and_eligible(self):
        self.ground().bPickupAtRest = False
        self.ground().bIsMissionItem = True
        self.ground().bCostsToPickUp = True
        self.ground().Location = pos(-201,100)
        self.ground("GD_Weap_Pistol.A_Weapons.Pistol_Vladof")
        self.ground(AMMO).DenyPickupAttempt.return_value = True
        self.step()
        self.take.assert_not_called()
        self.pickups.clear()
        drop = self.ground()
        self.pawn.FastTrace.return_value = False
        self.step()
        self.take.assert_not_called()
        self.pawn.FastTrace.side_effect = [False,True]
        self.step()
        self.take.assert_called_once_with(drop,False)
        self.pc.GetCurrentPickupable.assert_not_called()

    def test_per_pass_cap_throttle_and_cooldown_leave_room_for_other_pickups(self):
        items = [self.item(AMMO) for _ in range(5)]
        self.step()
        self.assertEqual(self.take.call_count, 3)
        self.step(.045)
        self.assertEqual(self.take.call_count, 3)
        self.step()
        self.assertCountEqual(self.take.call_args_list, [call(p, False) for p in items])

    def test_scanning_resumes_after_the_first_48_world_entries(self):
        self.pickups.extend([None] * 48)
        last = self.item()
        self.step()
        self.take.assert_not_called()
        self.step()
        self.take.assert_called_once_with(last, False)

    def test_game_can_remove_pickups_during_the_pass(self):
        items = [self.item(AMMO), self.item(ERIDIUM), self.item()]
        self.take.side_effect = lambda pickup, ready: self.pickups.remove(pickup)
        self.step()
        self.assertEqual(self.pickups, [])
        self.assertCountEqual(self.take.call_args_list, [call(p, False) for p in items])
        self.step()
        self.assertEqual(self.take.call_count, 3)

    def test_changed_authority_is_rechecked_before_each_attempt(self):
        first = self.item(AMMO)
        self.item(ERIDIUM)
        self.take.side_effect = lambda *_: setattr(self.world, "NetMode", 3)
        self.step()
        self.take.assert_called_once_with(first, False)

    def test_disabled_then_new_map_does_not_inherit_the_previous_cooldown(self):
        first = self.item()
        self.step()
        self.collector.update(self.get_pc, None)
        new_level = Actor("Level")
        self.world.CommittedPersistentLevel = new_level
        self.identity = (*self.identity[:3], new_level.addr)
        self.pickups.clear()
        second = self.item(ERIDIUM)
        second.addr = first.addr
        self.step(.045)
        self.assertEqual(self.take.call_args_list, [call(first, False), call(second, False)])

    def test_server_error_is_sanitized_and_not_repeated_every_frame(self):
        self.item()
        self.take.side_effect = RuntimeError("private path or player details")
        status = self.step()
        self.assertIsInstance(status, str)
        self.assertNotIn("private", status)
        self.assertLess(len(status), 240)
        self.assertIsNone(self.step())
        self.take.assert_called_once()
