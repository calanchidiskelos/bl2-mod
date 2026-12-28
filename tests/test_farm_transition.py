"""Synthetic farm transitions. No game, timers, configuration or save access."""
import unittest
from unittest.mock import patch

import test_engine as fixtures
from test_engine import engine, PatchError


class FarmTransitionTests(unittest.TestCase):
    def setUp(self):
        fixtures.EngineTests.setUp(self)
        self.clock = self.enterContext(patch.object(engine,"monotonic",return_value=100.))
        # A persistent listen server may keep its controller across level loads.
        pc,_,world = self.session.player.return_value
        self.memory = {world+0x420:12, world+0x370:2, world+0x36C:61,
                       pc+0x194:62, pc+0x20:101, world+0x20:103}
        self.session._uint.side_effect = lambda address: self.memory.get(address,0)
        self.steam["role"] = "host"
        # A restarted collector must observe the new pawn, just as the real one does.
        collector = self.mods["collect"]
        start = collector.start.side_effect

        def bind(*args):
            collector._player = self.session.player.return_value
            return start(*args)

        collector.start.side_effect = bind

    def enable(self):
        self.farm(self.steam,self.choice)
        self.assertTrue(self.coordinator.farm_active)
        self.assertEqual(self.coordinator.collection_identity,(1,2,3,12))
        self.assertEqual(self.coordinator.farm_warning,"")

    def enable_server(self):
        self.coordinator._fixed_farm = True
        self.game = 0x10000
        self.memory.update({3+0x398:self.game,self.game+0xE0:3})
        self.session._class.side_effect = lambda obj: "WillowCoopGameInfo" if obj==self.game else "Level"
        self.enable()

    def test_server_skips_native_countdown_before_persistent_level_changes(self):
        self.enable_server()
        for countdown,post in ((1,0),(0,1)):
            self.memory.update({self.game+0x48C:countdown,self.game+0x490:post})
            self.coordinator.poll(self.steam)
            self.assertIsNone(self.coordinator.collection_identity)
            self.assertIsNone(self.coordinator.enemy_drop_rules)
            self.assertIn("Caricamento",self.coordinator.farm_warning)
            for mod in self.mods.values():
                mod.tick.assert_not_called()
                mod.stop.assert_not_called()
        self.memory[self.game+0x490] = 0
        self.coordinator.poll(self.steam)
        self.assertEqual(self.coordinator.collection_identity,(1,2,3,12))
        for mod in self.mods.values():
            mod.tick.assert_called_once()
            mod.stop.assert_not_called()
            mod.start.assert_called_once()

    def test_server_rebind_requires_two_observations_of_same_level_and_pawn(self):
        self.enable_server()
        self.loading()
        self.arrive((1,4,3))
        self.arrive((1,5,3))
        self.memory[3+0x420] = 14
        self.coordinator.poll(self.steam)
        self.assertIsNone(self.coordinator.collection_identity)
        self.assertIn("Caricamento",self.coordinator.farm_warning)
        for mod in self.mods.values():
            mod.start.assert_called_once()
            mod.stop.assert_not_called()
        self.coordinator.poll(self.steam)
        self.coordinator.poll(self.steam)
        self.assertEqual(self.coordinator.collection_identity,(1,5,3,14))
        self.assertFalse(self.coordinator.farm_warning)
        for mod in self.mods.values():
            self.assertEqual(mod.start.call_count,2)
            mod.stop.assert_called_once()

    def test_server_travel_does_not_rewrite_a_failed_restore_on_manual_retry(self):
        self.enable_server()
        loot = self.mods["loot"]
        def fail():
            loot.active = False
            return engine.gear_pools._RESTART
        loot.stop.side_effect = fail
        loot.restore_detail = "Tabelle non confermate."
        self.arrive()
        self.arrive()
        self.assert_no_reactivation()
        report = self.coordinator.stop()
        self.assertEqual(report.farm["loot"],engine.gear_pools._RESTART)
        self.assertIn(loot.restore_detail,report.info)
        with self.assertRaisesRegex(PatchError,"Ripristino del bottino"):
            self.farm(self.steam,self.choice)
        loot.start.assert_called_once()

    def test_server_manual_off_during_settling_cancels_grant(self):
        self.enable_server()
        self.arrive()
        self.farm(self.steam,None)
        self.arrive()
        self.assert_no_reactivation()

    def loading(self):
        self.memory[3+0x418] = 1
        self.session.player.side_effect = PatchError("Personaggio in caricamento")
        self.coordinator.poll(dict(self.steam,role="waiting"))
        self.assertTrue(self.coordinator.farm_active)
        self.assertIsNone(self.coordinator.collection_identity)
        for mod in self.mods.values():
            mod.tick.assert_not_called()
            mod.stop.assert_not_called()
            mod.start.assert_called_once()

    def arrive(self, player=(1,2,3)):
        self.memory.update({3+0x418:0,3+0x420:13})
        self.session._path.return_value = "BanditSlaughter_P.TheWorld.PersistentLevel"
        self.session.player.side_effect = None
        self.session.player.return_value = player
        self.coordinator.poll(self.steam)

    def assert_no_reactivation(self):
        self.coordinator.poll(self.steam)
        for mod in self.mods.values():
            mod.start.assert_called_once()
        self.assertFalse(self.coordinator.farm_active)
        self.assertIsNone(self.coordinator.collection_identity)
        self.assertFalse(self.coordinator.farm_warning)

    def test_loading_waits_without_pawn_then_refreshes_zone_scoped_mods_once(self):
        self.enable()
        self.loading()
        self.clock.return_value += 59.
        self.loading()
        self.arrive()
        self.coordinator.poll(self.steam)
        for name,mod in self.mods.items():
            self.assertEqual(mod.start.call_count,2 if name in ("loot","enemies") else 1)
            self.assertTrue(mod.active)
        self.assertEqual(self.coordinator.collection_identity,(1,2,3,13))
        self.assertFalse(self.coordinator.farm_warning)
        self.backup.assert_called_once()

    def test_new_pawn_same_controller_and_world_rebinds_only_after_commit(self):
        self.enable()
        self.loading()
        self.arrive((1,4,3))
        self.coordinator.poll(self.steam)
        for mod in self.mods.values():
            mod.stop.assert_called_once()
            self.assertEqual(mod.start.call_count,2)
            self.assertTrue(mod.active)
        self.assertEqual(self.coordinator.collection_identity,(1,4,3,13))
        self.assertFalse(self.coordinator.farm_warning)
        self.backup.assert_called_once()
        self.write.assert_called_once()

    def test_manual_off_during_loading_cancels_the_transition(self):
        self.enable()
        self.loading()
        self.farm(self.steam,None)
        self.arrive((1,4,3))
        self.assert_no_reactivation()

    def test_timeout_does_not_extend_with_repeated_polls(self):
        self.enable()
        self.loading()
        self.clock.return_value += 59.
        self.loading()
        self.clock.return_value += 1.1
        self.coordinator.poll(dict(self.steam,role="waiting"))
        self.assertFalse(self.coordinator.farm_active)
        self.arrive()
        self.assert_no_reactivation()

    def test_guest_after_loading_cannot_reactivate_as_host_later(self):
        self.enable()
        self.loading()
        self.memory[3+0x370] = 3
        self.steam["role"] = "guest"
        self.arrive()
        self.steam["role"] = "host"
        self.memory[3+0x370] = 2
        self.assert_no_reactivation()

    def test_reused_pid_with_different_process_stamp_aborts(self):
        self.enable()
        self.loading()
        self.stamp.return_value = (55,2)
        self.arrive()
        self.assert_no_reactivation()

    def test_replaced_controller_is_a_new_session(self):
        self.enable()
        self.loading()
        self.memory.update({9+0x194:72,9+0x20:109})
        self.arrive((9,4,3))
        self.assert_no_reactivation()

    def test_controller_reuse_is_not_enough_when_the_session_signature_changes(self):
        self.enable()
        self.loading()
        self.memory.update({3+0x36C:71,1+0x194:72})
        self.arrive((1,4,3))
        self.assert_no_reactivation()

    def test_incomplete_rollback_prevents_rebinding_to_new_pawn(self):
        self.enable()
        self.loading()
        loot = self.mods["loot"]

        def failed_restore():
            loot.active = False
            return engine.gear_pools._RESTART

        loot.stop.side_effect = failed_restore
        self.arrive((1,4,3))
        loot.stop.assert_called_once()
        self.assert_no_reactivation()

    def test_inactive_blue_filter_is_reported_and_not_rearmed_on_travel(self):
        self.enable()
        loot = self.mods["loot"]
        loot.tick.side_effect = lambda *_: loot.stop()
        self.coordinator.poll(self.steam)
        self.assertFalse(loot.active)
        self.assertFalse(self.mods["chance"].active)
        self.assertTrue(self.coordinator.farm_active)
        self.assertIn("Blu+ (armi escluse dal filtro)",self.coordinator.farm_warning)
        self.arrive()
        loot.start.assert_called_once()
        self.assertIn("Blu+ (armi escluse dal filtro)",self.coordinator.farm_warning)
        self.farm(self.steam,None)
        self.assertFalse(self.coordinator.farm_active)
        self.assertEqual(self.coordinator.farm_warning,"")


if __name__ == "__main__":
    unittest.main()
