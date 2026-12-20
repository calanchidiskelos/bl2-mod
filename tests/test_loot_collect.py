"""Fixture-only tests of the optional consumable collector."""
from pathlib import Path
import sys
from types import SimpleNamespace as Obj
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
import loot_collect as collect


_CASH = "GD_Currency.A_Item.Currency"
_MED = "GD_BuffDrinks.A_Item.BuffDrink_HealingInstant"


def _point(x=0):
    return Obj(X=x, Y=0, Z=0)


class CollectorTests(unittest.TestCase):
    def setUp(self):
        self.clock = self.enterContext(patch.object(collect, "monotonic", return_value=100.))
        self.collector = collect.Collector()
        self.world = object()
        self.pawn = Obj(
            WorldInfo=self.world, bDeleteMe=False, Class=Obj(Name="WillowPlayerPawn"),
            Location=_point(), InjuredState=0, FastTrace=Mock(return_value=True),
            GetHealth=Mock(return_value=40), GetMaxHealth=lambda: 50,
        )
        self.live = []
        self.pc = Obj(
            IsPaused=Mock(return_value=False), Pawn=self.pawn,
            GetWillowGlobals=lambda: Obj(PickupList=self.live),
            HasRoomInInventoryFor=Mock(return_value=True),
            PickupPickupable=Mock(side_effect=lambda pickup, ready: self.live.remove(pickup)),
        )

    def add(self, name=_CASH, x=10, **attrs):
        inventory = Obj(Class=Obj(Name="WillowUsableItem"), MissionDenyPickup=lambda: False,
                        DefinitionData=Obj(ItemDefinition=Obj(_path_name=lambda: name)))
        number = len(self.live)
        pickup = Obj(
            _path_name=lambda: f"World.WillowPickup_{number}",
            WorldInfo=self.world, bDeleteMe=False, bHidden=False, bPickupable=True,
            PickedUpByActor=None, bIsMissionItem=False, bIsMissionDirector=False,
            bCostsToPickUp=False, Location=_point(x), Inventory=inventory,
            Pickupable_IsEnabled=lambda: True, DenyPickupAttempt=lambda pc: False,
        )
        vars(pickup).update(attrs)
        self.live.append(pickup)
        return pickup

    def tick(self):
        self.collector.tick(self.pc, self.world)

    def test_allowed_types_and_array_shifts(self):
        for name in (_CASH, _MED, "GD_Currency.A_Item.EridiumStick",
                     "GD_Ammodrops.Pickups_BossOnly.AmmoDropBoss_Repeater_Pistol_Clip",
                     "GD_Aster_SeraphCrystal.UsableItems.Pickup_SeraphCrystal",
                     "GD_Iris_TorgueToken.UsableItems.Pickup_TorgueToken"):
            self.add(name, x=300)
        self.tick()
        self.assertEqual(self.live, [])
        self.assertEqual(self.pc.PickupPickupable.call_count, 6)
        for call in self.pc.PickupPickupable.call_args_list:
            self.assertIs(call.args[1], False)

    def test_reject_gear_keys_quests_payment_and_invalid_actors(self):
        self.live.append(None)
        self.add("GD_Currency.A_Item.GoldenKey")
        self.add("GD_Currency.A_Item.EridiumStick_Mission")
        self.add("GD_Test.Gun")
        self.add().Inventory.Class.Name = "WillowWeapon"
        self.add().Inventory.MissionDenyPickup = lambda: True
        self.add(bIsMissionItem=True)
        self.add(bIsMissionDirector=True)
        self.add(bCostsToPickUp=True)
        self.add(bPickupable=False)
        self.add(bDeleteMe=True)
        self.add(PickedUpByActor=object())
        self.add(DenyPickupAttempt=lambda pc: True)
        self.add(Pickupable_IsEnabled=lambda: False)
        self.add(WorldInfo=object())
        self.add(x=301)
        self.add(x=float("nan"))
        self.tick()
        self.pc.PickupPickupable.assert_not_called()

    def test_full_health_capacity_obstruction(self):
        self.add(_MED)
        self.pawn.GetHealth.return_value = 50
        self.tick()
        ammo = self.add("GD_Ammodrops.Pickups.AmmoDrop_Shotgun_Shells")
        self.pc.HasRoomInInventoryFor.return_value = False
        self.clock.return_value += .3
        self.tick()
        self.pc.HasRoomInInventoryFor.assert_called_once_with(ammo)
        self.pc.HasRoomInInventoryFor.return_value = True
        self.pawn.FastTrace.return_value = False
        self.clock.return_value += .3
        self.tick()
        self.pc.PickupPickupable.assert_not_called()

    def test_eridium_uses_native_currency_capacity_not_backpack(self):
        self.pc.HasRoomInInventoryFor.return_value = False
        stick = self.add("GD_Currency.A_Item.EridiumStick")
        bar = self.add("GD_Currency.A_Item.EridiumBar")
        ammo = self.add("GD_Ammodrops.Pickups.AmmoDrop_Shotgun_Shells")
        self.tick()
        self.assertEqual(self.live, [ammo])
        self.pc.HasRoomInInventoryFor.assert_called_once_with(ammo)
        self.assertEqual([c.args[0] for c in self.pc.PickupPickupable.call_args_list], [stick, bar])

    def test_eridium_visible_above_chest_edge_and_blocked_behind_wall(self):
        self.pc.CalcViewActorLocation = _point(4)
        self.add("GD_Currency.A_Item.EridiumStick")
        self.pawn.FastTrace.side_effect = [False,False,False,True]
        self.tick()
        self.pc.PickupPickupable.assert_not_called()
        self.clock.return_value += .3
        self.tick()
        self.assertEqual(self.live, [])

    def test_eridium_denied_by_game_stays_on_ground_without_request_spam(self):
        stick = self.add("GD_Currency.A_Item.EridiumStick")
        self.pc.PickupPickupable.side_effect = None
        self.tick()
        self.clock.return_value += .4
        self.tick()
        self.pc.PickupPickupable.assert_called_once_with(stick, False)
        self.assertEqual(self.live, [stick])
        self.clock.return_value += 2
        self.tick()
        self.assertEqual(self.pc.PickupPickupable.call_count, 2)

    def test_eridium_ignores_paid_hidden_mission_and_taken_items(self):
        for kw in [dict(bIsMissionItem=True), dict(bIsMissionDirector=True), dict(bHidden=True),
                   dict(bCostsToPickUp=True), dict(PickedUpByActor=object()), dict(x=320)]:
            self.add("GD_Currency.A_Item.EridiumStick", **kw)
        self.add("GD_Currency.A_Item.EridiumBar").Inventory.MissionDenyPickup = lambda: True
        self.tick()
        self.pc.PickupPickupable.assert_not_called()

    def test_pause_no_pawn_and_injured(self):
        self.add()
        self.pc.IsPaused.return_value = True
        self.tick()
        self.pc.IsPaused.return_value = False
        self.pawn.InjuredState = 1
        self.clock.return_value += .3
        self.tick()
        self.pc.Pawn = None
        self.clock.return_value += .3
        self.tick()
        self.pc.PickupPickupable.assert_not_called()

    def test_rotating_window_rate_limit_and_close(self):
        for _ in range(64):
            self.add("other")
        for _ in range(10):
            self.add()
        self.tick()
        self.tick()
        self.pc.PickupPickupable.assert_not_called()
        self.clock.return_value += .3
        self.tick()
        self.assertEqual(self.pc.PickupPickupable.call_count, 6)
        self.collector.close()
        self.assertEqual(self.collector._offset, 0)
        self.assertEqual(self.collector._next, 0)
