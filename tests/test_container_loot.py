"""Replay opened BL2 containers with synthetic actors. No game, SDK or input."""
from itertools import count
from pathlib import Path
import sys
from types import SimpleNamespace as Record
import unittest
from unittest.mock import Mock, call, patch
import weakref

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
from ingame import container_loot as loot
import party_size


MONEY = "GD_Currency.A_Item.Currency_Big"
ERIDIUM = "GD_Currency.A_Item.EridiumStick"
AMMO = "GD_Ammodrops.Pickups.AmmoDrop_Repeater_Pistol_Clip"
HEALTH = "GD_BuffDrinks.A_Item.BuffDrink_HealingInstant"


def pos(x=0., y=0., z=0.):
    return Record(X=x, Y=y, Z=z)


class CountedLocation:
    def __init__(self,point):
        self.original,self.reads = point,0

    def __getattr__(self,name):
        if name in ("X","Y","Z"):
            self.reads += 1
        return getattr(self.original,name)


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
    def test_cleanup_keeps_all_pickups_and_live_reservations_even_when_reordered(self):
        c = self.collector
        fail = Mock(side_effect=AssertionError("no SDK calls"))
        pickups = self.pickups
        pickups.extend([object(),object()])
        original = tuple(pickups)
        c._reserve[1] = (100.,fail,fail,fail,None,None)
        c._reserve[2] = (40.,fail,fail,fail,None,None)
        c._unseen.update((1,2))
        c._last.update((k,(39.,None)) for k in range(20))
        c._last[45] = (41.,None)
        c.party._pending.append((fail,"unused",0,1))
        c.prune(40.)
        self.assertEqual(len(c._last),5)
        c.prune(40.)
        self.assertEqual(list(c._last),[45])
        self.assertEqual(set(c._reserve),{1})
        self.assertEqual(c._unseen,{1})
        self.assertTrue(c.party._pending)
        self.assertEqual(tuple(pickups),original)
        self.take.assert_not_called()
        fail.assert_not_called()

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

    def test_sanctuary_smg_behind_player_is_visible_only_from_eye_height(self):
        self.settings.PlayerInteractionDistance = 350.
        self.pc.CalcViewActorLocation = self.pawn.Location
        self.pc.CalcViewLocation = pos(100, 100, 76)
        smg = self.item("GD_Ammodrops.Pickups.AmmoDrop_Patrol_SMG_Clip", distance=-189.)
        self.pawn.FastTrace.side_effect = lambda end, start: start.Z == 76
        self.step()
        self.take.assert_called_once_with(smg, False)
        self.pc.GetCurrentPickupable.assert_not_called()

    def test_radius_uses_pawn_not_camera_and_respects_full_then_reloaded(self):
        self.settings.PlayerInteractionDistance = 350.
        self.pc.CalcViewLocation = pos(100, 100, 76)
        self.item(AMMO).Location = pos(100, 100, 351)
        side = self.item(AMMO)
        side.Location = pos(100, -250)
        self.pc.HasRoomInInventoryFor.return_value = False
        self.step()
        self.take.assert_not_called()
        self.pc.HasRoomInInventoryFor.return_value = True
        self.step()
        self.take.assert_called_once_with(side, False)
        self.pc.GetCurrentPickupable.assert_not_called()

    def test_sanctuary_open_box_at_217_units_clear_despite_both_fast_traces(self):
        self.settings.PlayerInteractionDistance = 350.
        self.pc.CalcViewActorLocation = self.pawn.Location
        eye = self.pc.CalcViewLocation = pos(100, 100, 76)
        smg = self.item("GD_Ammodrops.Pickups.AmmoDrop_Patrol_SMG_Clip", distance=-217.)
        self.pawn.FastTrace.return_value = False
        self.pawn.Trace = Mock(return_value=(None, pos(), pos(), None))
        self.step()
        self.pawn.Trace.assert_called_once_with(eye, eye, smg.Location, eye, True)
        self.take.assert_called_once_with(smg, False)
        self.pc.GetCurrentPickupable.assert_not_called()

    def test_first_hit_can_be_the_exact_open_box_or_target_but_not_another_actor(self):
        money = self.item()
        eridium = self.ground(ERIDIUM)
        self.pawn.FastTrace.return_value = False
        self.pawn.Trace = Mock()
        for result in ((Actor("WorldInfo"),pos(),pos()), (Actor("WillowInteractiveObject"),pos(),pos()),
                       (None,), None, (False,pos(),pos())):
            with self.subTest(result=result):
                self.pawn.Trace.return_value = result
                self.step()
                self.take.assert_not_called()
        self.pawn.Trace.side_effect = [(money.Base,pos(),pos()),(eridium,pos(),pos())]
        self.step()
        self.assertEqual(self.take.call_args_list,[call(money,False),call(eridium,False)])

    def test_clear_actor_trace_cannot_override_full_reserve_or_other_exclusions(self):
        self.pawn.FastTrace.return_value = False
        self.pawn.Trace = Mock(return_value=(None,pos(),pos()))
        self.item(AMMO).Base.bCanBeUsed[0] = 1
        self.item(AMMO).bIsMissionItem = True
        self.item(AMMO, distance=400.)
        self.item(AMMO).DenyPickupAttempt.return_value = True
        self.item(AMMO)
        self.pc.HasRoomInInventoryFor.return_value = False
        self.step()
        self.take.assert_not_called()
        self.assertEqual(self.pawn.Trace.call_count,2)
        self.pc.CalcViewLocation = pos(100,100,300)
        self.pc.HasRoomInInventoryFor.return_value = True
        self.step()
        self.take.assert_not_called()

    def ground(self,name=MONEY,distance=183.):
        drop = self.item(name,distance)
        drop.Base = None
        drop.bIsPickupAttachedToSomething = False
        return drop

    def coop(self,players=2):
        self.settings.PlayerInteractionDistance = 350.
        self.world.GRI = Actor("WillowGameReplicationInfo",
                               PRIArray=[Actor("WillowPlayerReplicationInfo") for _ in range(players)])
        self.pc.CoopRange = 10000.
        self.pc.ShouldUseCoopRange = Mock(return_value=True)

    def team(self,players=2):
        self.coop(players)
        controllers = [self.pc]
        for i,pri in enumerate(self.world.GRI.PRIArray):
            pri.WorldInfo = self.world
            pri.bSaveGameLoaded = True
            pri.bIsSpectator = pri.bOnlySpectator = pri.bBot = False
            pri.bIsInactive = pri.bFromPreviousLevel = pri.bGFxMenuOpen = pri.bIsSaving = False
            if i:
                # Remote controllers deliberately have no local CalcView properties.
                body = Actor("WillowPlayerPawn",WorldInfo=self.world,Location=pos(100+1500*i,100),
                             InjuredState=0,GetHealth=Mock(return_value=100.),
                             GetMaxHealth=Mock(return_value=100.),FastTrace=Mock(return_value=True),
                             GetPawnViewLocation=Mock(return_value=pos(100+1500*i,100,75)))
                controllers.append(Actor("WillowPlayerController",WorldInfo=self.world,Pawn=body,
                                         CoopRange=10000.,ShouldUseCoopRange=Mock(return_value=True),
                                         HasRoomInInventoryFor=Mock(return_value=True),bReturningToMenu=False,
                                         PickupPickupable=Mock()))
            player = controllers[i]
            pri.Owner = player.Pawn.Controller = player
            player.PlayerReplicationInfo = player.Pawn.PlayerReplicationInfo = pri
        return controllers[1:]

    def test_one_roster_read_per_sample_and_fresh_membership_before_collection(self):
        class Roster(list):
            passes = 0
            def __iter__(self):
                self.passes += 1
                return super().__iter__()
        self.enterContext(patch.object(party_size,"_host",None))
        guests = self.team(6)
        party_size.authorize((self.pc.addr,self.world.addr,self.world.GRI.addr),6)
        roster = Roster(self.world.GRI.PRIArray)
        self.world.GRI.PRIArray = roster
        sample = loot._sample(self.pc)
        self.assertEqual([p for p,_ in sample[0]],[self.pc,*guests])
        self.assertEqual(roster.passes,1)
        departing,guest_id = sample[0][-1]
        roster.pop()
        self.assertIsNone(loot._guest(self.pc,guest_id))
        departing.PickupPickupable.assert_not_called()

    def test_distant_batch_reads_each_player_and_pickup_xyz_only_once(self):
        with patch.object(party_size,"_host",None):
            for count in (2,3,4,5):
                with self.subTest(players=count):
                    self.pickups.clear()
                    players = [self.pc]+self.team(count)
                    if count==5:
                        party_size.authorize((self.pc.addr,self.world.addr,self.world.GRI.addr))
                    locations = []
                    for i,pc in enumerate(players):
                        pc.Pawn.Location = CountedLocation(pos(100+1500*i,100))
                        locations.append(pc.Pawn.Location)
                    for i in range(48):
                        item = self.ground(AMMO,20000+i)
                        item.Location = CountedLocation(item.Location)
                        locations.append(item.Location)
                    self.step()
                    self.assertEqual([p.reads for p in locations],[3]*(48+count))
                    for pc in players:
                        pc.PickupPickupable.assert_not_called()

    def test_unreadable_guest_position_does_not_starve_host_or_other_guest(self):
        stale,other = self.team(3)
        class InvalidLocation:
            @property
            def X(self):
                raise ReferenceError("stale pawn")
        stale.Pawn.Location = InvalidLocation()
        self.ground(AMMO,1550)
        money = self.item(MONEY,3100)
        host = self.ground(ERIDIUM,100)
        self.step()
        self.take.assert_called_once_with(host,False)
        other.PickupPickupable.assert_called_once_with(money,False)
        stale.PickupPickupable.assert_not_called()

    def test_guest_moved_after_sample_still_needs_live_range(self):
        guest, = self.team()
        pickup = self.item(AMMO,1550)
        def move():
            guest.Pawn.Location = pos(9000,100)
            guest.Pawn.GetPawnViewLocation.return_value = pos(9000,100,75)
            return pickup.addr
        pickup._get_address = move
        self.step()
        guest.PickupPickupable.assert_not_called()
        self.take.assert_not_called()

    def test_native_pickup_refreshes_positions_within_same_pass(self):
        guest, = self.team()
        first = self.item()
        second = self.item(AMMO,3100)
        def move(*_):
            guest.Pawn.Location = pos(3100,100)
            guest.Pawn.GetPawnViewLocation.return_value = pos(3100,100,75)
        self.take.side_effect = move
        self.step()
        self.take.assert_called_once_with(first,False)
        guest.PickupPickupable.assert_called_once_with(second,False)

    def test_idle_scan_resamples_guest_and_tie_breaks_by_roster_order(self):
        first,second = self.team(3)
        item = self.item(AMMO,700)
        self.step()
        self.take.assert_not_called()
        first.PickupPickupable.assert_not_called()
        second.PickupPickupable.assert_not_called()
        for guest,x in ((first,700),(second,900)):
            guest.Pawn.Location = pos(x,100)
            guest.Pawn.GetPawnViewLocation.return_value = pos(x,100,75)
        self.step()
        first.PickupPickupable.assert_called_once_with(item,False)
        second.PickupPickupable.assert_not_called()

    def test_unreadable_guest_at_final_check_cancels_only_its_request(self):
        guest, = self.team()
        self.ground(AMMO,1550)
        host = self.ground(MONEY,100)
        with patch.object(loot,"_guest",side_effect=[guest,ReferenceError("stale guest"),None,None]):
            self.step()
        guest.PickupPickupable.assert_not_called()
        self.take.assert_called_once_with(host,False)

    def test_team_radius_follows_each_guest_with_one_scan_and_shared_cooldown(self):
        for count in (2,3,4):
            with self.subTest(players=count):
                self.pickups.clear()
                guests = self.team(count)
                boxes = [self.item(AMMO,i*1500+410) for i in range(1,count)]
                self.step()
                self.step()
                self.take.assert_not_called()
                for guest,box in zip(guests,boxes):
                    guest.PickupPickupable.assert_called_once_with(box,False)
                    guest.ShouldUseCoopRange.assert_called_once_with(box)
                    guest.Pawn.FastTrace.assert_called_once_with(box.Location,guest.Pawn.GetPawnViewLocation.return_value)

    def test_nearest_eligible_guest_wins_and_full_player_yields_to_teammate(self):
        first,nearest,other = self.team(4)
        nearest.Pawn.Location = pos(1700,100)
        nearest.Pawn.GetPawnViewLocation.return_value = pos(1700,100,70)
        # Both are within reach. Deduplicate the drop even if it is listed twice.
        drop = self.ground(AMMO,1610)
        self.pickups.append(drop)
        self.step()
        nearest.PickupPickupable.assert_called_once_with(drop,False)
        first.PickupPickupable.assert_not_called()
        nearest.HasRoomInInventoryFor.return_value = False
        second = self.item(AMMO,1610)
        self.step()
        first.PickupPickupable.assert_called_once_with(second,False)
        nearest.PickupPickupable.assert_called_once()
        other.PickupPickupable.assert_not_called()
        self.take.assert_not_called()

    def test_persistent_ammo_rotates_among_three_guests_after_silent_rejection(self):
        guests = self.team(4)
        for guest,x in zip(guests,(1600,1650,1700)):
            guest.Pawn.Location = pos(x,100)
            guest.Pawn.GetPawnViewLocation.return_value = pos(x,100,75)
        # Native calls return normally, but BL2 leaves the same pack in the world.
        pack = self.ground(AMMO,1500)
        for turn in range(1,4):
            self.step(2.1)
            self.assertEqual(sum(g.PickupPickupable.call_count for g in guests),turn)
            if turn==1:
                guests[0].PickupPickupable.assert_called_once_with(pack,False)
        for guest in guests:
            guest.PickupPickupable.assert_called_once_with(pack,False)
        self.take.assert_not_called()

    def test_guest_inventory_error_allows_next_nearby_guest_for_same_pack(self):
        stale,other = self.team(3)
        other.Pawn.Location = pos(1700,100)
        other.Pawn.GetPawnViewLocation.return_value = pos(1700,100,75)
        pack = self.ground(AMMO,1500)
        stale.HasRoomInInventoryFor.side_effect = ReferenceError("stale inventory")
        self.step()
        stale.HasRoomInInventoryFor.assert_called_once_with(pack)
        stale.PickupPickupable.assert_not_called()
        other.PickupPickupable.assert_called_once_with(pack,False)
        self.take.assert_not_called()

    def test_slow_roster_sample_still_reaches_guest_after_hundred_distant_drops(self):
        guest, = self.team()
        for i in range(100):
            self.ground(AMMO,10000+i)
        pack = self.ground(AMMO,1500)
        sample = loot._sample
        def slow_sample(pc):
            self.now += .002
            return sample(pc)
        with patch.object(loot,"_sample",slow_sample):
            for _ in range(15):
                self.step(.20)
                if guest.PickupPickupable.called:
                    break
        guest.PickupPickupable.assert_called_once_with(pack,False)
        self.take.assert_not_called()

    def _move_away(self,player):
        player.Pawn.Location = pos(23000,100)
        if player is self.pc:
            player.CalcViewActorLocation = pos(23000,100,60)
        else:
            player.Pawn.GetPawnViewLocation.return_value = pos(23000,100,75)

    def _hold_ammo(self,player):
        self.collector = loot.ContainerLoot(weakref.ref)
        player.HasRoomInInventoryFor.return_value = False
        pack = self.ground(AMMO,player.Pawn.Location.X-100)
        self.step()
        player.PickupPickupable.assert_not_called()
        self.assertIn("1/64",self.collector.summary(self.identity))
        self._move_away(player)
        return pack

    def test_full_solo_reserve_retries_original_pack_after_moving_away_and_reloading(self):
        self.world.NetMode = 0
        pack = self._hold_ammo(self.pc)
        self.step(.5)
        self.take.assert_not_called()
        self.pc.HasRoomInInventoryFor.return_value = True
        self.step(.5)
        self.take.assert_called_once_with(pack,False)
        self.step(.5)
        self.take.assert_called_once()
        pack.PickedUpByActor = self.pawn
        self.step(2.1)
        self.take.assert_called_once()
        self.assertIn("0/64",self.collector.summary(self.identity))

    def test_private_ammo_lines_only_report_current_owner_and_pending_checks(self):
        guest,other = self.team(3)
        self.collector = loot.ContainerLoot(weakref.ref)
        for player in (self.pc,guest,other):
            player.HasRoomInInventoryFor.return_value = False
        self.pool(guest,"Rocket_Launcher",8.,8.)
        self.pool(other,"Rocket_Launcher",2.,9.)
        self.pool(guest,"Repeater_Pistol",9999.,9999.)
        self.pool(guest,"Grenade_Protean",0.,6.)
        self.ground("GD_Ammodrops.Pickups.AmmoDrop_Rocket_Launcher",1500)
        self.ground(AMMO,1500)
        self.step()
        def lines(player):
            return self.collector.ammo_lines(self.pc,player,self.identity)
        shown = lines(guest)
        self.assertEqual(len(shown),3)
        self.assertTrue(all(line.isascii() and len(line)<=58 for line in shown))
        self.assertIn("Rockets 8/8",shown[0])
        self.assertIn("Gren 0/6",shown[0])
        self.assertIn("Pistol 9999/9999",shown[1])
        self.assertIn("Pending packs 2 | Rockets 1",shown[2])
        self.assertIn("Rockets 2/9",lines(other)[0])
        self.assertIn("Pending packs 0",lines(other)[2])
        self.assertIn("Pending packs 0",lines(self.pc)[2])
        self.now += 121.
        self.assertIn("Pending packs 0",lines(guest)[2])
        self.assertEqual(len(self.collector._reserve),2)
        guest.PickupPickupable.assert_not_called()
        self.world.GRI.PRIArray.remove(guest.PlayerReplicationInfo)
        self.assertIn("unavailable",lines(guest)[0])

    def test_private_ammo_does_not_guess_ambiguous_or_invalid_values(self):
        self.world.NetMode = 0
        self.pool(self.pc,"Rocket_Launcher",1.,8.)
        self.pool(self.pc,"Rocket_Launcher",2.,8.)
        self.pool(self.pc,"Grenade_Protean",float("nan"),8.)
        self.pool(self.pc,"Repeater_Pistol",100000.,100000.)
        lines = self.collector.ammo_lines(self.pc,self.pc,self.identity)
        self.assertEqual(lines[0],"Rockets ? Gren ? SR ?")
        self.assertIn("Pistol ?",lines[1])
        self.assertIn("inactive",lines[2])
        self.take.assert_not_called()

    def test_personal_reserve_rotates_largest_share_first_without_touching_ground_loot(self):
        guest, = self.team()
        self.collector = loot.ContainerLoot(weakref.ref)
        self.pc.HasRoomInInventoryFor.return_value = False
        guest.HasRoomInInventoryFor.return_value = False
        held = self.ground(AMMO,1500)
        for _ in range(68):
            self.ground(AMMO)
        self.step()
        self.step()
        self.assertEqual(len(self.pickups),69)
        self.assertEqual(len(self.collector._reserve),64)
        self.assertIn(held.addr,self.collector._reserve)
        self.take.assert_not_called()
        guest.PickupPickupable.assert_not_called()

    def test_pickup_stats_confirm_owner_only_and_survive_map_reset(self):
        guest, = self.team()
        self.pc.HasRoomInInventoryFor.return_value = False
        pack = self._hold_ammo(guest)
        pack.Inventory.DefinitionData.ItemDefinition.bUseCoopRange = False
        guest.HasRoomInInventoryFor.return_value = True
        self.collector.on_pickup = Mock(side_effect=RuntimeError("telemetry"))
        self.step()
        self.assertEqual(self.collector.stats(),dict(pickup_attempts=1,pickups=0,
                                                     reserve_used=0,shared_attempts=1))
        self.collector.on_pickup.assert_not_called()
        guest.PickupPickupable.side_effect = lambda p,*args:setattr(p,"PickedUpByActor",guest.Pawn)
        self.step(2.5)
        self.step(2.5)
        self.collector.on_pickup.assert_called_once_with(guest)
        self.assertFalse(self.collector._reserve)
        self.collector.update(self.get_pc,None)
        self.assertEqual(self.collector.stats(),dict(pickup_attempts=2,pickups=1,
                                                     reserve_used=1,shared_attempts=2))
        self.assertEqual(loot.ContainerLoot().stats()["pickups"],0)
        self.take.assert_not_called()

    def test_competing_claim_is_never_attributed_to_requester(self):
        guest, = self.team()
        self.collector = loot.ContainerLoot(weakref.ref)
        self.item()
        self.collector.on_pickup = Mock()
        self.take.side_effect = lambda p,*args:setattr(p,"PickedUpByActor",guest.Pawn)
        self.step()
        self.collector.on_pickup.assert_not_called()
        self.assertEqual(self.collector.stats()["pickups"],0)
        self.assertEqual(self.collector.stats()["pickup_attempts"],1)

    def test_expired_weak_identity_never_counts_as_proven_pickup(self):
        pickup = self.item()
        self.collector = loot.ContainerLoot(lambda obj:(lambda:None) if obj is pickup else weakref.ref(obj))
        self.collector.on_pickup = Mock()
        self.take.side_effect = lambda p,*args:setattr(p,"PickedUpByActor",self.pawn)
        self.step()
        self.collector.on_pickup.assert_not_called()
        self.assertEqual(self.collector.stats()["pickups"],0)
        self.take.assert_called_once_with(pickup,False)

    def test_explicit_full_inventory_never_asks_bl2_to_process_a_denial(self):
        guest, = self.team()
        self.pc.HasRoomInInventoryFor.return_value = False
        pack = self._hold_ammo(guest)
        for _ in range(4):
            self.step(2.1)
        pack.DenyPickupAttempt.assert_not_called()
        self.take.assert_not_called()
        guest.PickupPickupable.assert_not_called()
        guest.HasRoomInInventoryFor.return_value = True
        self.step()
        pack.DenyPickupAttempt.assert_called_once_with(guest)
        guest.PickupPickupable.assert_called_once_with(pack,False)

    def pool(self,player,name="Repeater_Pistol",value=720.,limit=720.):
        path = f"D_Resourcepools.AmmoPools.Ammo_{name}_Pool"
        definition = Actor("ResourcePoolDefinition",_path_name=Mock(return_value=path))
        pool = Actor("ResourcePool" if name=="Grenade_Protean" else "AmmoResourcePool",
                     Definition=definition,CurrentValue=value,MaxValue=limit)
        if not hasattr(player,"ResourcePoolManager"):
            player.ResourcePoolManager = Record(ResourcePools=[None])
        player.ResourcePoolManager.ResourcePools.append(pool)
        return pool

    def test_each_ammo_and_boss_pack_uses_the_corresponding_live_pool(self):
        self.assertEqual(loot._AMMO_POOLS.keys(),loot._AMMO)
        for drop,pool in (("Assault_Rifle_Bullets","Combat_Rifle"),("Grenade_Protean","Grenade_Protean"),
                          ("Patrol_SMG_Clip","Patrol_SMG"),("Repeater_Pistol_Clip","Repeater_Pistol"),
                          ("Shotgun_Shells","Combat_Shotgun"),("Rocket_Launcher","Rocket_Launcher"),
                          ("Sniper_Rifle_Cartridges","Sniper_Rifle")):
            current = self.pool(self.pc,pool)
            for prefix in ("Pickups.AmmoDrop_","Pickups_BossOnly.AmmoDropBoss_"):
                with self.subTest(drop=drop,prefix=prefix):
                    pack = self.ground("GD_Ammodrops."+prefix+drop)
                    self.assertFalse(loot._eligible(self.pc,pack,350.))
                    pack.DenyPickupAttempt.assert_not_called()
                    current.CurrentValue -= 1.
                    self.assertTrue(loot._eligible(self.pc,pack,350.))
                    current.CurrentValue += 1.

    def test_switching_weapons_while_full_never_submits_even_for_distant_reserve(self):
        guest, = self.team()
        self.collector = loot.ContainerLoot(weakref.ref)
        self.pool(self.pc)
        pistol = self.pool(guest)
        self.pool(guest,"Patrol_SMG",261.)
        pack = self.ground(AMMO,1500)
        self.step()
        self._move_away(guest)
        for _ in range(4):
            guest.Pawn.Weapon = Actor("WillowWeapon")
            self.step(2.1)
        self.assertIn("1/64",self.collector.summary(self.identity))
        pack.DenyPickupAttempt.assert_not_called()
        self.pc.HasRoomInInventoryFor.assert_not_called()
        guest.HasRoomInInventoryFor.assert_not_called()
        guest.PickupPickupable.assert_not_called()
        self.take.assert_not_called()
        pistol.CurrentValue -= 1.
        self.step()
        guest.PickupPickupable.assert_called_once_with(pack,False)
        self.take.assert_not_called()

    def test_full_player_yields_to_distant_teammate_then_rechecks_after_pickup(self):
        guest, = self.team()
        self.pool(guest)
        host = self.pool(self.pc,value=719.)
        self.collector = loot.ContainerLoot(weakref.ref)
        first = self.ground(AMMO,1500)
        second = self.ground(AMMO,1500)
        self.take.side_effect = lambda *_: setattr(host,"CurrentValue",720.)
        self.step()
        self.take.assert_called_once_with(first,False)
        guest.PickupPickupable.assert_not_called()
        second.DenyPickupAttempt.assert_not_called()

    def test_rocket_pack_waits_for_one_free_slot_on_guest_only(self):
        guest, = self.team()
        self.collector = loot.ContainerLoot(weakref.ref)
        self.pool(self.pc,"Rocket_Launcher",18.,18.)
        rockets = self.pool(guest,"Rocket_Launcher",18.,18.)
        self.pool(guest,"Patrol_SMG",261.,720.)
        pack = self.ground("GD_Ammodrops.Pickups.AmmoDrop_Rocket_Launcher",1500)
        self.step()
        self._move_away(guest)
        self.step(2.1)
        self.assertIn("1/64",self.collector.summary(self.identity))
        pack.DenyPickupAttempt.assert_not_called()
        guest.PickupPickupable.assert_not_called()
        rockets.CurrentValue = 17.
        self.step()
        self.step()
        guest.PickupPickupable.assert_called_once_with(pack,False)
        self.take.assert_not_called()

    def test_multiple_full_packs_sample_the_pool_once_per_pass(self):
        pool = self.pool(self.pc)
        for _ in range(8):
            self.ground(AMMO)
        self.step()
        self.take.assert_not_called()
        pool.Definition._path_name.assert_called_once()
        self.step()
        self.assertEqual(pool.Definition._path_name.call_count,2)

    def test_five_players_read_only_the_ammo_types_in_the_batch(self):
        self.enterContext(patch.object(party_size,"_host",None))
        players = [self.pc,*self.team(5)]
        party_size.authorize((self.pc.addr,self.world.addr,self.world.GRI.addr))
        self.collector = loot.ContainerLoot(weakref.ref)
        pools = []
        for player in players:
            for name in ("Combat_Rifle","Grenade_Protean","Patrol_SMG","Repeater_Pistol",
                         "Combat_Shotgun","Rocket_Launcher","Sniper_Rifle"):
                pool = self.pool(player,name,value=Record(),limit=Record())
                pool.GetCurrentValue = Mock(return_value=18.)
                pool.GetMaxValue = Mock(return_value=18.)
                pools.append((name,pool))
        for _ in range(4):
            self.ground(AMMO)
        self.step()
        for name,pool in pools:
            pool.Definition._path_name.assert_called_once()
            self.assertEqual(pool.GetCurrentValue.call_count,int(name=="Repeater_Pistol"))
            self.assertEqual(pool.GetMaxValue.call_count,int(name=="Repeater_Pistol"))
        self.ground("GD_Ammodrops.Pickups.AmmoDrop_Rocket_Launcher")
        self.ground("GD_Ammodrops.Pickups_BossOnly.AmmoDropBoss_Rocket_Launcher")
        self.step()
        for name,pool in pools:
            self.assertEqual(pool.Definition._path_name.call_count,2)
            reads = {"Repeater_Pistol":2,"Rocket_Launcher":1}.get(name,0)
            self.assertEqual(pool.GetCurrentValue.call_count,reads)
            self.assertEqual(pool.GetMaxValue.call_count,reads)
        self.assertIn("6/64",self.collector.summary(self.identity))
        for player in players:
            player.PickupPickupable.assert_not_called()

    def test_unreadable_or_partial_duplicate_does_not_mask_full_pool(self):
        broken = self.pool(self.pc,limit=Record())
        broken.GetMaxValue = Mock(side_effect=ReferenceError)
        self.pool(self.pc,value=10.)
        full = self.pool(self.pc)
        pack = self.ground(AMMO)
        self.step()
        pack.DenyPickupAttempt.assert_not_called()
        self.take.assert_not_called()
        full.CurrentValue -= 1.
        self.step()
        self.take.assert_called_once_with(pack,False)

    def test_wrapped_attribute_uses_effective_native_limit_and_current_value(self):
        pool = self.pool(self.pc,value=Record(),limit=Record())
        pool.GetMaxValue = Mock(return_value=720.)
        pool.GetCurrentValue = Mock(return_value=720.)
        pack = self.ground(AMMO)
        self.step()
        self.take.assert_not_called()
        pool.GetMaxValue.assert_called_once_with(False)
        pool.GetCurrentValue.assert_called_once_with()
        pool.GetCurrentValue.return_value = 719.
        self.step()
        self.take.assert_called_once_with(pack,False)

    def test_invalid_values_and_unrelated_full_pools_fall_back_to_native_checks(self):
        self.pool(self.pc,"Patrol_SMG")
        self.pool(self.pc,limit=0.)
        self.pool(self.pc,value=float("inf"))
        self.pool(self.pc,limit=float("nan"))
        self.pool(self.pc).Definition._path_name.side_effect = ReferenceError
        pack = self.ground(AMMO)
        self.step()
        self.take.assert_called_once_with(pack,False)
        pack.DenyPickupAttempt.assert_called_once_with(self.pc)

    def test_full_guest_redeems_after_moving_far_from_both_host_and_pack(self):
        guest, = self.team()
        self.pc.HasRoomInInventoryFor.return_value = False
        pack = self._hold_ammo(guest)
        guest.HasRoomInInventoryFor.return_value = True
        self.step(.5)
        guest.PickupPickupable.assert_called_once_with(pack,False)
        self.take.assert_not_called()

    def test_reserved_pack_waits_out_menu_save_and_injury_of_same_guest(self):
        guest, = self.team()
        self.pc.HasRoomInInventoryFor.return_value = False
        pack = self._hold_ammo(guest)
        guest.HasRoomInInventoryFor.return_value = True
        for obj,field,value in ((guest.PlayerReplicationInfo,"bGFxMenuOpen",True),
                                (guest.PlayerReplicationInfo,"bIsSaving",True),
                                (guest.Pawn,"InjuredState",1)):
            with self.subTest(field=field),patch.object(obj,field,value):
                self.step()
                self.assertIn("1/64",self.collector.summary(self.identity))
                guest.PickupPickupable.assert_not_called()
        self.step()
        guest.PickupPickupable.assert_called_once_with(pack,False)
        self.take.assert_not_called()

    def test_silent_rejection_can_be_retried_after_leaving_the_pack(self):
        self.collector = loot.ContainerLoot(weakref.ref)
        guest, = self.team()
        self.pc.HasRoomInInventoryFor.return_value = False
        pack = self.ground(AMMO,1500)
        self.assertEqual(self.step(),loot._ATTEMPT)
        guest.PickupPickupable.assert_called_once_with(pack,False)
        self._move_away(guest)
        self.step(.5)
        guest.PickupPickupable.assert_called_once()
        self.assertEqual(self.step(1.6),loot._REDEEM)
        self.assertEqual(guest.PickupPickupable.call_args_list,[call(pack,False)]*2)
        self.assertIn("Richieste a BL2 1",self.collector.summary(self.identity))
        self.take.assert_not_called()

    def test_reserved_pack_rotates_among_nearby_guests_after_silent_rejection(self):
        first,second,third = self.team(4)
        self.pc.HasRoomInInventoryFor.return_value = False
        second.HasRoomInInventoryFor.return_value = False
        third.HasRoomInInventoryFor.return_value = False
        pack = self._hold_ammo(first)
        for guest in (first,second,third):
            guest.Pawn.Location = pos(1600,100)
            guest.Pawn.GetPawnViewLocation.return_value = pos(1600,100,75)
            guest.HasRoomInInventoryFor.return_value = True
        for guest in (first,second,third):
            self.step(2.1)
            guest.PickupPickupable.assert_called_once_with(pack,False)
        self.take.assert_not_called()

    def test_reserved_pack_rotates_among_distant_beneficiaries_after_silent_rejection(self):
        first,second = self.team(3)
        self.pc.HasRoomInInventoryFor.return_value = False
        second.HasRoomInInventoryFor.return_value = False
        pack = self._hold_ammo(first)
        self.pc.HasRoomInInventoryFor.return_value = True
        second.HasRoomInInventoryFor.return_value = True
        self.step()
        self.take.assert_called_once_with(pack,False)
        self.step(2.1)
        second.PickupPickupable.assert_called_once_with(pack,False)
        self.take.assert_called_once()
        first.PickupPickupable.assert_not_called()

    def test_repeated_nearby_rejection_gives_distant_teammate_a_turn(self):
        guest, = self.team()
        self.collector = loot.ContainerLoot(weakref.ref)
        pack = self.ground(AMMO,1500)
        self.step()
        guest.PickupPickupable.assert_called_once_with(pack,False)
        self.step(2.1)
        self.take.assert_called_once_with(pack,False)
        guest.PickupPickupable.assert_called_once()

    def test_reserved_only_nearby_guest_needs_clear_path_again_after_silent_rejection(self):
        guest,other = self.team(3)
        self.collector = loot.ContainerLoot(weakref.ref)
        self.pc.HasRoomInInventoryFor.return_value = False
        other.HasRoomInInventoryFor.return_value = False
        pack = self.ground(AMMO,1500)
        self.step()
        guest.PickupPickupable.assert_called_once_with(pack,False)
        guest.Pawn.FastTrace.reset_mock()
        guest.Pawn.FastTrace.return_value = False
        self.step(2.1)
        self.assertTrue(guest.Pawn.FastTrace.called)
        guest.PickupPickupable.assert_called_once()
        self.take.assert_not_called()
        other.PickupPickupable.assert_not_called()
        guest.Pawn.FastTrace.return_value = True
        self.step()
        self.assertEqual(guest.PickupPickupable.call_args_list,[call(pack,False)]*2)

    def test_first_redemption_for_only_nearby_guest_waits_out_duels(self):
        guest, = self.team()
        self.collector = loot.ContainerLoot(weakref.ref)
        self.pc.HasRoomInInventoryFor.return_value = guest.HasRoomInInventoryFor.return_value = False
        pack = self.ground(AMMO,1500)
        self.step()
        guest.HasRoomInInventoryFor.return_value = True
        self.world.GRI.PotentialDuels = [True]
        self.step()
        self.world.GRI.PotentialDuels = []
        self.world.GRI.ActiveDuels = [True]
        self.step()
        guest.PickupPickupable.assert_not_called()
        self.world.GRI.ActiveDuels = []
        self.step()
        guest.PickupPickupable.assert_called_once_with(pack,False)

    def test_solo_reserved_pack_in_reach_cannot_be_redeemed_through_a_wall(self):
        self.world.NetMode = 0
        self.collector = loot.ContainerLoot(weakref.ref)
        self.pc.HasRoomInInventoryFor.return_value = False
        pack = self.ground(AMMO)
        self.step()
        self.pc.HasRoomInInventoryFor.return_value = True
        self.pawn.FastTrace.return_value = False
        self.step()
        self.take.assert_not_called()
        self.pawn.FastTrace.return_value = True
        self.step()
        self.take.assert_called_once_with(pack,False)

    def test_reserved_ammo_rotates_past_a_full_nearby_guest_to_distant_host(self):
        first,full = self.team(3)
        self.collector = loot.ContainerLoot(weakref.ref)
        full.Pawn.Location = pos(1600,100)
        full.Pawn.GetPawnViewLocation.return_value = pos(1600,100,75)
        full.HasRoomInInventoryFor.return_value = False
        pack = self.ground(AMMO,1500)
        self.step()
        first.PickupPickupable.assert_called_once_with(pack,False)
        self.step(1.9)
        self.take.assert_not_called()
        self.step(.2)
        self.take.assert_called_once_with(pack,False)
        first.PickupPickupable.assert_called_once()
        self.step(2.1)
        self.assertEqual(first.PickupPickupable.call_args_list,[call(pack,False)]*2)
        self.take.assert_called_once()
        full.PickupPickupable.assert_not_called()

    def test_reserved_ammo_rotates_across_both_nearby_guests_and_distant_players(self):
        first,second,distant = self.team(4)
        self.collector = loot.ContainerLoot(weakref.ref)
        second.Pawn.Location = pos(1610,100)
        second.Pawn.GetPawnViewLocation.return_value = pos(1610,100,75)
        pack = self.ground(AMMO,1500)
        players = (first,second,self.pc,distant)
        for attempt in range(1,5):
            self.step(2.1)
            self.assertEqual(sum(p.PickupPickupable.call_count for p in players),attempt)
        for player in players:
            player.PickupPickupable.assert_called_once_with(pack,False)

    def test_reserved_rotation_still_rejects_duels_blocked_nearby_and_denied_distant(self):
        first,blocked,distant = self.team(4)
        self.collector = loot.ContainerLoot(weakref.ref)
        blocked.Pawn.Location = pos(1610,100)
        blocked.Pawn.GetPawnViewLocation.return_value = pos(1610,100,75)
        blocked.Pawn.FastTrace.return_value = False
        pack = self.ground(AMMO,1500)
        self.step()
        first.HasRoomInInventoryFor.return_value = False
        pack.DenyPickupAttempt.side_effect = lambda pc:pc is distant
        self.world.GRI.ActiveDuels = [True]
        self.step(2.1)
        self.take.assert_not_called()
        self.world.GRI.ActiveDuels = []
        self.step()
        self.take.assert_called_once_with(pack,False)
        self.step(2.1)
        self.assertIn(call(distant),pack.DenyPickupAttempt.call_args_list)
        self.assertTrue(blocked.Pawn.FastTrace.called)
        blocked.PickupPickupable.assert_not_called()
        distant.PickupPickupable.assert_not_called()
        first.PickupPickupable.assert_called_once_with(pack,False)

    def test_first_native_removal_does_not_lose_the_next_reserved_pack(self):
        self.collector = loot.ContainerLoot(weakref.ref)
        self.pc.HasRoomInInventoryFor.return_value = False
        packs = [self.ground(AMMO) for _ in range(3)]
        self.step()
        self._move_away(self.pc)
        self.pc.HasRoomInInventoryFor.return_value = True
        self.take.side_effect = lambda pack,_: self.pickups.remove(pack)
        for _ in range(4):
            self.step()
        self.assertCountEqual(self.take.call_args_list,[call(pack,False) for pack in packs])
        self.assertFalse(self.collector._reserve)

    def test_reserved_pack_removed_from_live_list_is_not_reused_even_if_still_readable(self):
        for timing in ("before","during"):
            with self.subTest(timing=timing):
                self.pickups.clear()
                self.pawn.Location = pos(100,100)
                self.pc.CalcViewActorLocation = pos(100,100,60)
                self.pc.HasRoomInInventoryFor.side_effect = None
                pack = self._hold_ammo(self.pc)
                self.ground(MONEY,9000)
                self.pc.HasRoomInInventoryFor.return_value = True
                if timing=="before":
                    self.pickups.remove(pack)
                else:
                    def remove(pickup):
                        self.pickups.remove(pickup)
                        return True
                    self.pc.HasRoomInInventoryFor.side_effect = remove
                self.step()
                self.take.assert_not_called()
                self.assertFalse(self.collector._reserve)

    def test_full_queue_rechecks_every_live_pack_within_two_bounded_scans(self):
        self.collector = loot.ContainerLoot(weakref.ref)
        self.pc.HasRoomInInventoryFor.return_value = False
        packs = [self.ground(AMMO) for _ in range(64)]
        self.step()
        self.step()
        self.assertEqual(len(self.collector._reserve),64)
        self._move_away(self.pc)
        self.pc.HasRoomInInventoryFor.side_effect = lambda pickup: pickup is packs[31]
        self.step()
        self.step()
        self.take.assert_called_once_with(packs[31],False)

    def test_slow_reserve_checks_yield_and_resume_at_next_pack(self):
        self.collector = loot.ContainerLoot(weakref.ref)
        self.pc.HasRoomInInventoryFor.return_value = False
        first,second = self.ground(AMMO),self.ground(AMMO)
        self.step()
        self._move_away(self.pc)
        def slow_check(_):
            self.now += .003
            return True
        first.DenyPickupAttempt.side_effect = slow_check
        self.pc.HasRoomInInventoryFor.return_value = True
        self.step()
        self.take.assert_not_called()
        self.step()
        self.take.assert_called_once_with(second,False)

    def test_missing_or_unsupported_weak_pointer_is_reported_once_and_keeps_nearby_pickup(self):
        for weak in (None,Mock(side_effect=TypeError("unsupported"))):
            with self.subTest(weak=weak):
                self.pickups.clear()
                self.take.reset_mock()
                self.collector = loot.ContainerLoot(weak)
                self.pc.HasRoomInInventoryFor.return_value = False
                pack = self.ground(AMMO)
                self.assertIn("WeakPointer",self.step())
                self.assertIn("inattiva",self.collector.summary(self.identity))
                self.assertIsNone(self.step())
                self.assertFalse(self.collector._reserve)
                self.pc.HasRoomInInventoryFor.return_value = True
                self.step()
                self.take.assert_called_once_with(pack,False)

    def test_guest_reserve_is_not_transferred_to_replacement_guest(self):
        guest, = self.team()
        self.pc.HasRoomInInventoryFor.return_value = False
        self._hold_ammo(guest)
        guest.HasRoomInInventoryFor.return_value = True
        replacement, = self.team()
        self._move_away(replacement)
        self.step(.5)
        guest.PickupPickupable.assert_not_called()
        replacement.PickupPickupable.assert_not_called()
        self.take.assert_not_called()
        self.assertIn("0/64",self.collector.summary(self.identity))

    def test_full_guest_can_supply_distant_host_before_reserving_ammo(self):
        guest, = self.team()
        guest.HasRoomInInventoryFor.return_value = False
        self.collector = loot.ContainerLoot(weakref.ref)
        pack = self.ground(AMMO,1500)
        self.step()
        self.take.assert_called_once_with(pack,False)
        guest.PickupPickupable.assert_not_called()
        pack.PickedUpByActor = self.pawn
        self.step(.5)
        self.assertFalse(self.collector._reserve)

    def test_full_party_can_redeem_for_first_guest_who_reloads(self):
        guest, = self.team()
        guest.HasRoomInInventoryFor.return_value = False
        pack = self._hold_ammo(self.pc)
        guest.HasRoomInInventoryFor.return_value = True
        self.step(.5)
        guest.PickupPickupable.assert_called_once_with(pack,False)
        self.take.assert_not_called()

    def test_full_health_host_reaches_healing_for_distant_injured_guest(self):
        guest, = self.team()
        guest.Pawn.GetHealth.return_value = 20.
        pack = self.ground(HEALTH,70)
        definition = pack.Inventory.DefinitionData.ItemDefinition
        definition.bUseCoopRange = False
        self._move_away(guest)
        values = []
        guest.PickupPickupable.side_effect = lambda *_: values.append(
            (definition.bUseCoopRange,guest.CoopRange))
        self.step()
        self.take.assert_not_called()
        guest.PickupPickupable.assert_called_once_with(pack,False)
        self.assertEqual(values,[(True,262144.)])
        self.assertEqual(guest.CoopRange,10000.)
        self.assertIs(definition.bUseCoopRange,False)

    def test_full_host_can_share_healing_across_the_shortlist_boundary(self):
        guest, = self.team()
        guest.Pawn.GetHealth.return_value = 20.
        guest.ShouldUseCoopRange.return_value = False
        for distance in (250.,400.,510.,513.,1500.):
            with self.subTest(distance=distance):
                self.pickups.clear()
                guest.PickupPickupable.reset_mock()
                pack = self.ground(HEALTH,30.)
                pack.Inventory.DefinitionData.ItemDefinition.bUseCoopRange = False
                guest.Pawn.Location = pos(130+distance,100)
                guest.Pawn.GetPawnViewLocation.return_value = pos(130+distance,100,75)
                self.step()
                guest.PickupPickupable.assert_called_once_with(pack,False)
                self.take.assert_not_called()

    def test_shortlisted_ally_does_not_establish_contact_or_bypass_duels(self):
        guest, = self.team()
        guest.Pawn.GetHealth.return_value = 20.
        guest.ShouldUseCoopRange.return_value = False
        pack = self.ground(HEALTH,30.)
        guest.Pawn.Location = pos(530,100)
        guest.Pawn.GetPawnViewLocation.return_value = pos(530,100,75)
        self.pawn.FastTrace.return_value = False
        self.step()
        self.pawn.FastTrace.return_value = True
        self.world.GRI.ActiveDuels = [True]
        self.step()
        guest.PickupPickupable.assert_not_called()
        self.take.assert_not_called()
        self.world.GRI.ActiveDuels = []
        pack.DenyPickupAttempt.return_value = True
        self.step()
        guest.PickupPickupable.assert_not_called()
        pack.DenyPickupAttempt.assert_called_once_with(guest)

    def test_reserved_guest_at_400_units_can_redeem_even_near_a_full_host(self):
        guest, = self.team()
        self.pc.HasRoomInInventoryFor.return_value = False
        pack = self._hold_ammo(guest)
        guest.HasRoomInInventoryFor.return_value = True
        guest.ShouldUseCoopRange.return_value = False
        guest.Pawn.Location = pos(pack.Location.X+400,100)
        guest.Pawn.GetPawnViewLocation.return_value = pos(pack.Location.X+400,100,75)
        self.pawn.Location = pos(pack.Location.X,100)
        self.pc.CalcViewActorLocation = pos(pack.Location.X,100,75)
        self.step()
        guest.PickupPickupable.assert_called_once_with(pack,False)
        self.take.assert_not_called()

    def test_each_allowed_definition_shares_one_pickup_and_restores_every_active_controller(self):
        guest,other,unavailable = self.team(4)
        self.pc.CoopRange,guest.CoopRange,other.CoopRange = 4000.,5000.,6000.
        unavailable.PlayerReplicationInfo.bIsSaving = True
        guest.Pawn.GetHealth.return_value = 50.
        self.collector = loot.ContainerLoot(weakref.ref)
        controllers = self.pc,guest,other,unavailable
        def ranges():
            return tuple(pc.CoopRange for pc in controllers)
        before = ranges()
        for name in sorted(loot.auto_collect._ALLOWED):
            with self.subTest(resource=name):
                self.pickups.clear()
                guest.PickupPickupable.reset_mock()
                pack = self.ground(name,1500)
                self.pickups.append(pack)
                definition = pack.Inventory.DefinitionData.ItemDefinition
                initial = name not in loot._HEALING
                definition.bUseCoopRange = initial
                calls = []
                def native(*_):
                    calls.append((ranges(),definition.bUseCoopRange))
                    pack.PickedUpByActor = guest.Pawn
                guest.PickupPickupable.side_effect = native
                self.step()
                self.assertEqual(calls,[((262144.,262144.,262144.,10000.),True)])
                guest.PickupPickupable.assert_called_once_with(pack,False)
                self.take.assert_not_called()
                other.PickupPickupable.assert_not_called()
                unavailable.PickupPickupable.assert_not_called()
                self.assertEqual(ranges(),before)
                self.assertIs(definition.bUseCoopRange,initial)
                self.assertFalse(self.collector.party.stack)

    def test_rejected_shared_currency_or_healing_can_go_to_one_eligible_teammate_without_reserve(self):
        guest,other = self.team(3)
        self.collector = loot.ContainerLoot(weakref.ref)
        guest.Pawn.GetHealth.return_value = self.pawn.GetHealth.return_value = 50.
        for name in (MONEY,ERIDIUM,HEALTH,"GD_Iris_TorgueToken.UsableItems.Pickup_TorgueToken"):
            for denied in (False,True):
                with self.subTest(resource=name,denied=denied):
                    self.pickups.clear()
                    self.take.reset_mock()
                    pack = self.ground(name,1500)
                    pack.Inventory.DefinitionData.ItemDefinition.bUseCoopRange = name!=HEALTH
                    guest.HasRoomInInventoryFor.return_value = denied
                    pack.DenyPickupAttempt.side_effect = lambda pc: pc is guest and denied
                    self.step()
                    self.take.assert_called_once_with(pack,False)
                    guest.PickupPickupable.assert_not_called()
                    other.PickupPickupable.assert_not_called()
                    self.assertFalse(self.collector._reserve)

    def test_sharing_does_not_override_private_currency_or_allow_remote_pickups_during_duels(self):
        guest, = self.team()
        guest.HasRoomInInventoryFor.return_value = False
        pack = self.ground(ERIDIUM,1500)
        definition = pack.Inventory.DefinitionData.ItemDefinition
        definition.bUseCoopRange = False
        self.step()
        self.take.assert_not_called()
        definition.bUseCoopRange = True
        self.world.GRI.PotentialDuels = [True]
        self.step()
        self.take.assert_not_called()
        guest.HasRoomInInventoryFor.return_value = True
        calls = []
        guest.PickupPickupable.side_effect = lambda *_: calls.append((self.pc.CoopRange,guest.CoopRange))
        self.step()
        self.assertEqual(calls,[(10000.,10000.)])
        guest.PickupPickupable.assert_called_once_with(pack,False)

    def test_currency_pickup_rechecks_live_membership_after_callback(self):
        guest, = self.team()
        pack = self.ground(MONEY,1500)
        pack.Inventory.DefinitionData.ItemDefinition.bUseCoopRange = True
        def collected(pickup):
            self.pickups.remove(pickup)
            return True
        guest.HasRoomInInventoryFor.side_effect = collected
        self.step()
        guest.PickupPickupable.assert_not_called()
        self.take.assert_not_called()
        self.assertFalse(self.collector.party.stack)
        self.assertEqual((self.pc.CoopRange,guest.CoopRange),(10000.,10000.))

    def test_currency_becoming_disabled_or_protected_during_checks_stays_untouched(self):
        guest, = self.team()
        for protected in (True,False):
            with self.subTest(protected=protected):
                self.pickups.clear()
                pack = self.ground(ERIDIUM,1500)
                pack.Inventory.DefinitionData.ItemDefinition.bUseCoopRange = True
                def block(pickup):
                    if protected:
                        pickup.Inventory.MissionDenyPickup.return_value = True
                    else:
                        pickup.Pickupable_IsEnabled.return_value = False
                    return True
                guest.HasRoomInInventoryFor.side_effect = block
                self.step()
                guest.PickupPickupable.assert_not_called()
                self.take.assert_not_called()
                self.assertFalse(self.collector.party.stack)

    def test_failed_or_ignored_range_change_rolls_back_before_ordinary_pickup(self):
        class LimitedController(Actor):
            def __setattr__(self,name,value):
                if name=="CoopRange" and value==262144.:
                    if self.ignore:
                        return
                    super().__setattr__(name,value)
                    raise RuntimeError
                super().__setattr__(name,value)
        guest,other = self.team(3)
        other.__class__ = LimitedController
        guest.Pawn.GetHealth.return_value = 50.
        for ignored in (True,False):
            with self.subTest(ignored=ignored):
                other.ignore = ignored
                self.pickups.clear()
                pack = self.ground(HEALTH,1500)
                definition = pack.Inventory.DefinitionData.ItemDefinition
                definition.bUseCoopRange = False
                calls = []
                guest.PickupPickupable.side_effect = lambda *_: calls.append(
                    (definition.bUseCoopRange,self.pc.CoopRange,guest.CoopRange,other.CoopRange))
                self.step()
                self.assertEqual(calls,[(False,10000.,10000.,10000.)])
                self.assertFalse(self.collector.party.stack)

    def test_nested_currency_hooks_keep_outer_ranges_and_do_not_repeat_a_pickup(self):
        guest,other = self.team(3)
        other.CoopRange = 300000.
        pack = self.ground(ERIDIUM,1500)
        pack.Inventory.DefinitionData.ItemDefinition.bUseCoopRange = True
        party = self.collector.party
        def native(*_):
            party.begin(self.get_pc,self.identity,guest,pack)
            self.assertFalse(party.take(self.get_pc,self.identity,self.pc,pack))
            party.end()
            self.assertEqual((self.pc.CoopRange,guest.CoopRange,other.CoopRange),
                             (262144.,262144.,300000.))
            guest.CoopRange = 8000.
            raise RuntimeError
        guest.PickupPickupable.side_effect = native
        with self.assertRaises(RuntimeError):
            party.take(self.get_pc,self.identity,guest,pack)
        self.assertEqual((self.pc.CoopRange,guest.CoopRange,other.CoopRange),(10000.,8000.,300000.))
        self.assertFalse(party.stack)
        self.take.assert_not_called()
        guest.PickupPickupable.assert_called_once_with(pack,False)

    def test_failed_restore_retries_only_owned_fields_even_after_disable(self):
        class RejectRestore(Actor):
            def __setattr__(self,name,value):
                if name=="CoopRange" and value==10000. and self.reject:
                    raise RuntimeError
                super().__setattr__(name,value)
        guest,other = self.team(3)
        for player in (guest,other):
            player.__class__ = RejectRestore
            player.reject = True
        self.collector = loot.ContainerLoot(weakref.ref)
        party = self.collector.party
        pack = self.ground(AMMO)
        pack.Inventory.DefinitionData.ItemDefinition.bUseCoopRange = False
        party.begin(self.get_pc,self.identity,self.pc,pack)
        with self.assertRaises(ValueError):
            party.end()
        self.assertFalse(party.stack)
        self.assertEqual(self.pc.CoopRange,10000.)
        self.assertFalse(pack.Inventory.DefinitionData.ItemDefinition.bUseCoopRange)
        self.assertEqual(self.step(),loot._RESTORE)
        self.take.assert_not_called()
        other.CoopRange = 8000.
        guest.reject = other.reject = False
        self.collector.update(self.get_pc,None)
        self.assertEqual((guest.CoopRange,other.CoopRange),(10000.,8000.))
        self.assertFalse(party._pending)

    def test_single_restore_error_retries_in_place_without_weak_pointers(self):
        class RejectOnce(Actor):
            def __setattr__(self,name,value):
                if name=="CoopRange" and value==10000. and self.reject:
                    self.reject = False
                    raise RuntimeError
                super().__setattr__(name,value)
        guest, = self.team()
        guest.__class__ = RejectOnce
        guest.reject = True
        pack = self.ground(AMMO)
        pack.Inventory.DefinitionData.ItemDefinition.bUseCoopRange = True
        self.step()
        self.take.assert_called_once_with(pack,False)
        self.assertFalse(guest.reject)
        self.assertEqual(guest.CoopRange,10000.)
        self.assertTrue(self.collector.party.recover())

    def test_guest_inventory_callback_cannot_redirect_pickup_or_take_claimed_pack(self):
        guest, = self.team()
        for change in ("weapon","claimed","other_ammo"):
            with self.subTest(change=change):
                self.pickups.clear()
                pack = self.ground(AMMO,1500)
                replacement = self.ground(AMMO,9000).Inventory
                definition = replacement.DefinitionData.ItemDefinition
                definition.bUseCoopRange = False
                def change_pack(pickup):
                    if change=="weapon":
                        pickup.Inventory = Actor("WillowWeapon",WorldInfo=self.world)
                    elif change=="claimed":
                        pickup.PickedUpByActor = self.pawn
                    else:
                        pickup.Inventory = replacement
                    return True
                guest.HasRoomInInventoryFor.side_effect = change_pack
                self.assertIsNone(self.step())
                guest.HasRoomInInventoryFor.assert_called_with(pack)
                guest.PickupPickupable.assert_not_called()
                self.take.assert_not_called()
                self.assertFalse(self.collector.party.stack)
                self.assertFalse(definition.bUseCoopRange)
                self.assertEqual(guest.CoopRange,10000.)
                self.assertNotIn(pack.addr,self.collector._retry)
                self.assertNotIn(pack.addr,self.collector._last)

    def test_reserve_claim_during_sharing_is_dropped_and_restores_flags(self):
        guest, = self.team()
        self.pc.HasRoomInInventoryFor.return_value = False
        pack = self._hold_ammo(guest)
        definition = pack.Inventory.DefinitionData.ItemDefinition
        definition.bUseCoopRange = False
        guest.HasRoomInInventoryFor.return_value = True
        def enabled():
            if self.collector.party.stack:
                pack.PickedUpByActor = self.pawn
            return True
        pack.Pickupable_IsEnabled.side_effect = enabled
        self.assertIsNone(self.step(.5))
        self.assertIs(pack.PickedUpByActor,self.pawn)
        guest.PickupPickupable.assert_not_called()
        self.take.assert_not_called()
        self.assertFalse(self.collector._reserve)
        self.assertFalse(self.collector.party.stack)
        self.assertFalse(definition.bUseCoopRange)
        self.assertEqual(guest.CoopRange,10000.)

    def test_share_single_native_request_nested_hooks_restore_even_after_exception(self):
        guest, = self.team()
        guest.Pawn.GetHealth.return_value = 20.
        pack = self.ground(HEALTH,1500)
        definition = pack.Inventory.DefinitionData.ItemDefinition
        definition.bUseCoopRange = False
        party = self.collector.party
        def native(*_):
            party.begin(self.get_pc,self.identity,guest,pack)
            self.assertIs(definition.bUseCoopRange,True)
            party.end()
            self.assertIs(definition.bUseCoopRange,True)
            raise RuntimeError("native")
        guest.PickupPickupable.side_effect = native
        with self.assertRaises(RuntimeError):
            party.take(self.get_pc,self.identity,guest,pack)
        self.assertFalse(definition.bUseCoopRange)
        self.assertEqual(guest.CoopRange,10000.)
        self.assertFalse(party.stack)
        guest.PickupPickupable.assert_called_once()

    def test_native_ammo_sharing_not_duplicated_and_range_only_for_allowed_resources(self):
        guest, = self.team()
        party = self.collector.party
        pack = self.ground(AMMO,1500)
        definition = pack.Inventory.DefinitionData.ItemDefinition
        definition.bUseCoopRange = True
        party.begin(self.get_pc,self.identity,guest,pack)
        self.assertGreater(guest.CoopRange,30000.)
        party.end()
        self.assertIs(definition.bUseCoopRange,True)
        self.assertEqual(guest.CoopRange,10000.)
        for flag in ("bIsMissionItem","bIsMissionDirector","bCostsToPickUp","bHidden","bDeleteMe"):
            setattr(pack,flag,True)
            party.begin(self.get_pc,self.identity,guest,pack)
            self.assertEqual(guest.CoopRange,10000.)
            party.end()
            setattr(pack,flag,False)
        party.begin(self.get_pc,None,guest,pack)
        self.assertEqual(guest.CoopRange,10000.)
        party.end()
        self.world.GRI.ActiveDuels = [True]
        party.begin(self.get_pc,self.identity,guest,pack)
        self.assertEqual(guest.CoopRange,10000.)
        party.end()

    def test_denied_ammo_from_open_box_requires_new_native_permission(self):
        self.collector = loot.ContainerLoot(weakref.ref)
        pack = self.item(AMMO)
        pack.DenyPickupAttempt.return_value = True
        self.step()
        self._move_away(self.pc)
        self.step(.5)
        self.take.assert_not_called()
        pack.DenyPickupAttempt.return_value = False
        self.step(.5)
        self.take.assert_called_once_with(pack,False)

    def test_ammo_reserve_clears_on_map_change_host_change_and_disable(self):
        for change in ("level","identity","disable"):
            with self.subTest(change=change):
                self.pickups.clear()
                self.pawn.Location = pos(100,100)
                self.pc.CalcViewActorLocation = pos(100,100,60)
                self._hold_ammo(self.pc)
                self.pc.HasRoomInInventoryFor.return_value = True
                if change=="level":
                    self.world.CommittedPersistentLevel = Actor("Level")
                elif change=="identity":
                    self.pc.addr = next(Actor.addresses)
                else:
                    self.collector.update(self.get_pc,None)
                self.identity = (self.pc.addr,self.pawn.addr,self.world.addr,
                                 self.world.CommittedPersistentLevel.addr)
                self.step(.5)
                self.take.assert_not_called()
                self.assertIn("0/64",self.collector.summary(self.identity))

    def test_ammo_reserve_expires_at_two_minutes_without_duplicate_refresh(self):
        self.collector = loot.ContainerLoot(weakref.ref)
        self.pc.HasRoomInInventoryFor.return_value = False
        pack = self.ground(AMMO)
        self.pickups.append(pack)
        self.step()
        self.step(119.)
        self.assertEqual(len(self.collector._reserve),1)
        self._move_away(self.pc)
        self.pc.HasRoomInInventoryFor.return_value = True
        self.step(1.)
        self.take.assert_not_called()
        self.assertIn("0/64",self.collector.summary(self.identity))

    def test_ammo_reserve_has_at_most_64_distinct_slots(self):
        self.collector = loot.ContainerLoot(weakref.ref)
        self.pc.HasRoomInInventoryFor.return_value = False
        for _ in range(70):
            self.ground(AMMO)
        for _ in range(3):
            self.step(.5)
        self.assertEqual(len(self.collector._reserve),64)
        self.assertIn("64/64",self.collector.summary(self.identity))
        self.take.assert_not_called()

    def test_reserve_discards_pack_claimed_by_someone_else_or_no_longer_safe(self):
        for change in ("PickedUpByActor","bDeleteMe","bIsMissionItem","bCostsToPickUp","Inventory"):
            with self.subTest(change=change):
                self.pickups.clear()
                self.pawn.Location = pos(100,100)
                self.pc.CalcViewActorLocation = pos(100,100,60)
                pack = self._hold_ammo(self.pc)
                if change=="PickedUpByActor":
                    pack.PickedUpByActor = Actor("WillowPlayerPawn")
                elif change=="Inventory":
                    pack.Inventory = self.ground(AMMO).Inventory
                else:
                    setattr(pack,change,True)
                self.pc.HasRoomInInventoryFor.return_value = True
                self.step(.5)
                self.take.assert_not_called()
                self.assertIn("0/64",self.collector.summary(self.identity))

    def test_reserve_excludes_health_equipment_currency_and_ineligible_ammo(self):
        guest, = self.team()
        self.collector = loot.ContainerLoot(weakref.ref)
        guest.HasRoomInInventoryFor.return_value = False
        guest.Pawn.GetHealth.return_value = 50.
        for resource in (HEALTH,ERIDIUM,MONEY,"GD_Weap_Pistol.A_Weapons.Pistol_Vladof"):
            self.ground(resource,1500)
        self.ground(AMMO,1500).Inventory.Class.Name = "WillowWeapon"
        self.ground(AMMO,1500).bIsMissionItem = True
        self.ground(AMMO,1500).bCostsToPickUp = True
        self.ground(AMMO,1500).Inventory.MissionDenyPickup.return_value = True
        self.ground(AMMO,1500).Pickupable_IsEnabled.return_value = False
        self.item(AMMO,1500).Base.bCanBeUsed = [1]
        self.step()
        self.assertIn("0/64",self.collector.summary(self.identity))
        self._move_away(guest)
        guest.HasRoomInInventoryFor.return_value = True
        self.step(.5)
        self.take.assert_not_called()
        guest.PickupPickupable.assert_not_called()

    def test_fifth_seat_radius_requires_this_hosts_explicit_grant(self):
        guest = self.team(5)[-1]
        box = self.item(AMMO,6410)
        with patch.object(party_size,"_host",None):
            self.step()
            guest.PickupPickupable.assert_not_called()
            party_size.authorize((self.pc.addr,self.world.addr,self.world.GRI.addr))
            self.step()
            guest.PickupPickupable.assert_called_once_with(box,False)
            self.item(AMMO,6100)
            party_size.authorize(None)
            self.step()
            guest.PickupPickupable.assert_called_once()

    def test_guest_range_never_overrides_walls_mission_items_or_health(self):
        guest, = self.team()
        self.item(AMMO,1700).bIsMissionItem = True
        self.item(ERIDIUM,1700).Base.bCanBeUsed = [1]
        self.item(AMMO,1700).DenyPickupAttempt.return_value = True
        self.item(MONEY,2013)
        denied = self.ground(AMMO,1700)
        guest.Pawn.FastTrace.side_effect = lambda point,eye: point is not denied.Location
        health = self.ground(HEALTH,1700)
        self.step()
        guest.PickupPickupable.assert_not_called()
        guest.Pawn.GetHealth.return_value = 40.
        self.step()
        guest.PickupPickupable.assert_called_once_with(health,False)
        self.take.assert_not_called()

    def test_no_collection_for_guest_inactive_spectating_loading_or_not_on_foot(self):
        guest, = self.team()
        pri = guest.PlayerReplicationInfo
        self.item(AMMO,1600)
        for obj,name,bad in (
                (pri,"bBot",True),(pri,"bIsInactive",True),(pri,"bIsSpectator",True),
                (pri,"bOnlySpectator",True),(pri,"bFromPreviousLevel",True),
                (pri,"bGFxMenuOpen",1),(pri,"bIsSaving",True),(pri,"bSaveGameLoaded",False),
                (guest,"bReturningToMenu",True),(guest,"Pawn",None),
                (guest.Pawn,"InjuredState",1),(guest.Pawn,"Controller",self.pc),
                (guest.Pawn.Class,"Name","WillowVehicle"),(guest.Pawn,"GetHealth",lambda:0),
                (guest,"WorldInfo",Actor("WorldInfo")),(pri,"Owner",None),
                (self.pc.PlayerReplicationInfo,"Owner",guest),(self.world,"NetMode",3),
                (self.world,"NetMode",0),(self.world.GRI,"PRIArray",[pri,pri,self.pc.PlayerReplicationInfo])):
            with self.subTest(name=name),patch.object(obj,name,bad):
                self.step()
                guest.PickupPickupable.assert_not_called()
        self.take.assert_not_called()

    def test_guest_disconnect_during_eligibility_cancels_the_pickup(self):
        guest,other = self.team(3)
        self.ground(AMMO,1550)
        second = self.item(MONEY,3100)
        def leave(_):
            self.world.GRI.PRIArray.remove(guest.PlayerReplicationInfo)
            return True
        guest.HasRoomInInventoryFor.side_effect = leave
        self.step()
        guest.HasRoomInInventoryFor.assert_called_once()
        guest.PickupPickupable.assert_not_called()
        other.PickupPickupable.assert_called_once_with(second,False)
        self.take.assert_not_called()

    def test_whole_party_shares_scan_budget_and_drops_stale_controllers_between_requests(self):
        first,second,third = self.team(4)
        self.ground(AMMO,1500)
        self.ground(AMMO,1501)
        self.ground(MONEY,3100)
        self.ground(ERIDIUM,4600)
        near_host = self.item()
        first.PickupPickupable.side_effect = lambda *_: setattr(first,"Pawn",None)
        self.step()
        for guest in (first,second,third):
            guest.PickupPickupable.assert_called_once()
        self.take.assert_not_called()
        self.step()
        self.take.assert_called_once_with(near_host,False)

    def test_coop_ten_open_box_packs_just_beyond_interaction_distance(self):
        self.coop()
        packs = [self.item(AMMO,d) for d in (357.,364.,370.,378.,383.,392.,402.,409.,417.,426.)]
        # Replay the measured range with the normal distance first, then BL2 sharing.
        self.pc.ShouldUseCoopRange.return_value = False
        for pack in packs:
            self.assertFalse(loot._eligible(self.pc,pack,350.))
            self.assertTrue(loot._eligible(self.pc,pack,512.))
        self.pc.ShouldUseCoopRange.reset_mock()
        self.pc.ShouldUseCoopRange.return_value = True
        for total in (3,6,9,10):
            self.step()
            self.assertEqual(self.take.call_count,total)
        self.assertCountEqual(self.pc.ShouldUseCoopRange.call_args_list,[call(p) for p in packs])
        self.assertCountEqual(self.take.call_args_list,[call(p,False) for p in packs])
        self.pc.GetCurrentPickupable.assert_not_called()

    def test_coop_loose_and_attached_resources_respect_both_range_limits(self):
        for players,shared,limit in ((3,400.,400.),(4,10000.,512.)):
            with self.subTest(players=players):
                self.pickups.clear()
                self.take.reset_mock()
                self.coop(players)
                self.pc.CoopRange = shared
                behind = self.ground(AMMO)
                behind.Location = pos(100.-limit,100.)
                self.ground(MONEY).Location = pos(100.,100.,limit+1.)
                side = self.item(ERIDIUM,limit)
                self.item(AMMO,limit+1.)
                self.step()
                self.assertCountEqual(self.take.call_args_list,[call(behind,False),call(side,False)])

    def test_extended_radius_requires_coop_and_a_current_roster(self):
        self.coop()
        self.item(AMMO,400.)
        roster = self.world.GRI.PRIArray
        for mode,players in ((0,roster),(2,roster[:1]),(2,[]),(2,[roster[0],None]),
                             (2,roster*3),(3,roster)):
            with self.subTest(mode=mode,players=len(players)):
                self.world.NetMode = mode
                self.world.GRI.PRIArray = players
                self.step()
                self.take.assert_not_called()
        self.pc.ShouldUseCoopRange.assert_not_called()

    def test_invalid_coop_range_or_unconfirmed_sharing_cannot_extend_reach(self):
        self.coop()
        self.item(AMMO,375.)
        for shared in (0.,-1000.,float("nan"),float("inf"),374.):
            with self.subTest(shared=shared),patch.object(self.pc,"CoopRange",shared):
                self.step()
                self.take.assert_not_called()
        for signal in (False,None,1):
            with self.subTest(signal=signal):
                self.pc.ShouldUseCoopRange.return_value = signal
                self.step()
                self.take.assert_not_called()

    def test_coop_at_normal_range_needs_no_sharing_signal(self):
        self.coop()
        del self.pc.ShouldUseCoopRange
        self.item(AMMO,351.)
        near = self.item(AMMO,350.)
        self.step()
        self.take.assert_called_once_with(near,False)

    def test_shared_pickups_still_require_open_box_clear_path_and_available_space(self):
        self.coop()
        self.item(AMMO,357.).Base.bCanBeUsed[0] = 1
        self.item(AMMO,358.).Base.LastUsedComponent = None
        self.item(AMMO,359.).bIsMissionItem = True
        self.item(AMMO,360.).Inventory.MissionDenyPickup.return_value = True
        self.item(AMMO,361.).bCostsToPickUp = True
        self.item(AMMO,362.).DenyPickupAttempt.return_value = True
        self.item(AMMO,363.).Pickupable_IsEnabled.return_value = False
        blocked = self.item(AMMO,364.)
        full = self.item(AMMO,365.)
        private = self.item(AMMO,366.)
        ready = self.item(AMMO,367.)
        self.pc.ShouldUseCoopRange.side_effect = lambda p: p is not private
        self.pc.HasRoomInInventoryFor.side_effect = lambda p: p is not full
        self.pawn.FastTrace.side_effect = lambda end,start: end is not blocked.Location
        self.step()
        self.take.assert_called_once_with(ready,False)
        self.pc.HasRoomInInventoryFor.side_effect = None
        self.step()
        self.assertEqual(self.take.call_args_list,[call(ready,False),call(full,False)])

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

    def test_new_ground_drops_reach_stationary_host_and_guest_before_next_full_sweep(self):
        guest, = self.team()
        self.pickups.extend([None]*2000)
        self.step()
        host_pack = self.ground(ERIDIUM,0)
        guest_pack = self.ground(MONEY,1500)
        guest_pack.bPickupAtRest = False
        self.step(.04)
        self.take.assert_not_called()
        self.step()
        self.take.assert_called_once_with(host_pack,False)
        guest.PickupPickupable.assert_not_called()
        guest_pack.bPickupAtRest = True
        self.step()
        guest.PickupPickupable.assert_called_once_with(guest_pack,False)
        self.step()
        self.take.assert_called_once()
        guest.PickupPickupable.assert_called_once()

    def test_stationary_silent_rejection_retries_after_cooldown_without_another_notice(self):
        self.collector = loot.ContainerLoot(weakref.ref)
        self.pickups.extend([None]*2000)
        self.step()
        cash = self.ground()
        self.assertEqual(self.step(),loot._ATTEMPT)
        self.take.assert_called_once_with(cash,False)
        self.assertIsNone(self.step(1.75))
        self.take.assert_called_once()
        self.take.side_effect = lambda pack,_:setattr(pack,"PickedUpByActor",self.pawn)
        self.assertIsNone(self.step(.25))
        self.assertEqual(self.take.call_count,2)
        self.assertEqual(self.collector.stats()["pickups"],1)

    def test_stationary_guest_after_same_size_turnover_waits_for_capacity_and_shares_once(self):
        guest, = self.team()
        self.collector = loot.ContainerLoot(weakref.ref)
        self.pool(self.pc)
        ammo = self.pool(guest)
        self.pickups.extend([None]*2000)
        self.step()
        self.pickups.pop(0)
        pack = self.ground(AMMO,1500)
        definition = pack.Inventory.DefinitionData.ItemDefinition
        definition.bUseCoopRange = False
        self.assertEqual(self.step(),loot._RESERVED)
        self.assertIsNone(self.step(.75))
        pack.DenyPickupAttempt.assert_not_called()
        guest.PickupPickupable.assert_not_called()
        ammo.CurrentValue -= 1.
        def claim(item,_):
            self.assertTrue(definition.bUseCoopRange)
            self.assertEqual(guest.CoopRange,loot._SHARE_RANGE)
            item.PickedUpByActor = guest.Pawn
        guest.PickupPickupable.side_effect = claim
        self.step(.75)
        self.step(.75)
        self.take.assert_not_called()
        guest.PickupPickupable.assert_called_once_with(pack,False)
        self.assertEqual(self.collector.stats()["reserve_used"],1)
        self.assertEqual(self.collector.stats()["shared_attempts"],1)
        self.assertFalse(definition.bUseCoopRange)
        self.assertEqual(guest.CoopRange,10000.)

    def test_stationary_drop_rechecks_live_slot_and_never_takes_gear_or_full_ammo(self):
        self.collector = loot.ContainerLoot(weakref.ref)
        self.world.NetMode = 0
        self.pickups.extend([None]*2000)
        self.step()
        pack = self.ground(AMMO)
        self.pool(self.pc)
        self.ground("GD_Weap_Pistol.A_Weapons.Pistol_Vladof")
        self.ground(MONEY).bIsMissionItem = True
        self.ground(MONEY).bCostsToPickUp = True
        falling = self.ground()
        falling.bPickupAtRest = False
        self.assertEqual(self.step(),loot._RESERVED)
        self.pickups.pop()
        falling.bPickupAtRest = True
        for _ in range(5):
            self.assertIsNone(self.step())
        self.assertIn(pack.addr,self.collector._reserve)
        self.pc.HasRoomInInventoryFor.assert_not_called()
        pack.DenyPickupAttempt.assert_not_called()
        self.take.assert_not_called()

    def test_new_drops_share_pressure_limit_and_never_starve_older_slots(self):
        self.collector.pressure = 2
        self.pickups.extend([None]*2000)
        self.step()
        old = self.ground(ERIDIUM)
        self.pickups[16] = self.pickups.pop()
        fresh = self.ground(MONEY)
        self.step()
        self.take.assert_called_once_with(fresh,False)
        self.ground(MONEY)
        self.step()
        self.assertEqual(self.take.call_args_list,[call(fresh,False),call(old,False)])

    def test_drop_hints_are_bounded_and_cleared_with_the_map(self):
        self.pickups.extend([None]*2000)
        self.step()
        for _ in range(12):
            self.pickups.extend([None]*20)
            self.step()
            self.assertLessEqual(len(self.collector._hints),loot._HINT_LIMIT)
        self.assertTrue(self.collector._hints)
        self.collector.update(self.get_pc,None)
        self.assertFalse(self.collector._hints)
        self.take.assert_not_called()

    def test_slow_native_check_yields_before_next_item_and_resumes(self):
        first,second,third = self.item(),self.item(),self.item()
        def delayed(pc):
            self.now += .010
            return True
        first.DenyPickupAttempt.side_effect = delayed
        self.step()
        self.take.assert_not_called()
        second.DenyPickupAttempt.assert_not_called()
        self.step()
        self.assertEqual(self.take.call_args_list,[call(second,False),call(third,False)])

    def test_solo_skips_distant_resources_before_inventory_checks(self):
        self.world.NetMode = 0
        for _ in range(48):
            self.item(distance=5000)
        with patch.object(loot,"_eligible") as eligible:
            self.step()
            eligible.assert_not_called()
        self.take.assert_not_called()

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

    def test_unreadable_item_does_not_block_same_pass_before_or_after_travel(self):
        for level in (self.level, Actor("Level")):
            with self.subTest(level=level.addr):
                self.world.CommittedPersistentLevel = level
                self.identity = (*self.identity[:3], level.addr)
                self.take.reset_mock()
                self.pickups[:] = [None] * 45
                broken = self.item(AMMO)
                read_name = Mock(side_effect=ReferenceError("stale definition"))
                broken.Inventory.DefinitionData.ItemDefinition._path_name = read_name
                self.item(AMMO).bIsMissionItem = True
                valid = self.item(AMMO, distance=244.)

                self.step()

                read_name.assert_called_once_with()
                self.take.assert_called_once_with(valid, False)
