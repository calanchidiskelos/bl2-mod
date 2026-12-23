"""Host recovery with a synthetic player graph and no live module writes."""
import unittest
from unittest.mock import call, patch

import test_engine as fixtures
from test_engine import engine
from test_shared_host import Session


class FarmRepairTests(unittest.TestCase):
    def setUp(self):
        fixtures.EngineTests.setUp(self)
        self.s = Session()
        self.s.pid = self.steam["pid"]
        self.steam["role"] = "host"
        self.connect.side_effect = self.s.session
        self.repair = self.coordinator.repair_farm

    def enable(self, *missing):
        self.farm(self.steam,self.choice)
        for key in missing:
            self.coordinator._notes[key] = self.mods[key].stop()
        self.events.reset_mock()
        self.connect.reset_mock()

    def tearDown(self):
        self.assertFalse(any(self.s.calls))
        self.assertFalse(self.s.writes)
        self.backup.assert_not_called()
        self.write.assert_not_called()

    def test_only_collector_survived_join(self):
        self.enable("enemies","loot","chance")
        self.coordinator._notes["enemies"] = engine.live._SHARED
        self.coordinator.poll(self.steam)
        self.assertIn("spento",self.coordinator.report().info)
        self.events.reset_mock()
        result = self.repair(self.steam,self.choice)
        self.assertEqual(self.events.mock_calls, [
            call.enemies.start(self.steam,3,True),call.loot.start(self.steam,3,True),
            call.chance.start(self.steam)])
        self.assertFalse(self.coordinator.farm_warning)
        self.assertFalse(result.info)
        self.assertEqual(result.farm["collect"],"collect tick")
        self.events.reset_mock()
        self.connect.reset_mock()
        self.repair(self.steam,self.choice)
        self.connect.assert_not_called()
        self.assertFalse(self.events.mock_calls)

    def test_respects_original_settings_and_lone_host(self):
        self.choice = engine.FarmSettings(2,1,False,False,True)
        self.steam["role"] = "solo"
        self.s.memory[self.s.gri+0x1C8] = 1
        self.enable("enemies")
        self.repair(self.steam,self.choice)
        self.assertEqual(self.events.mock_calls,[call.enemies.start(self.steam,2,False)])
        self.assertFalse(self.coordinator.farm_warning)

    def test_loot_unavailable_skips_chance_but_allows_independent_collector(self):
        self.enable("loot","chance","collect")
        self.mods["loot"].start.side_effect = lambda *_: "Nessuna tabella compatibile."
        result = self.repair(self.steam,self.choice)
        self.assertEqual(self.events.mock_calls,[call.loot.start(self.steam,3,True),
                                                 call.collect.start(self.steam)])
        self.assertIn("Nessuna tabella",result.farm["loot"])
        self.assertIn("rilascio standard",self.coordinator.farm_warning)

    def test_changed_request_stopped_or_fully_inactive_never_restarts(self):
        self.enable("enemies","loot","chance")
        self.repair(self.steam,None)
        self.repair(self.steam,engine.FarmSettings(2))
        self.mods["collect"].active = False
        self.repair(self.steam,self.choice)
        self.farm(self.steam,None)
        self.repair(self.steam,self.choice)
        self.connect.assert_not_called()
        self.assertFalse(self.events.mock_calls)

    def test_explicit_off_after_a_partial_report_cancels_queued_repair(self):
        self.enable("loot","chance")
        self.assertTrue(self.coordinator.farm_warning)
        self.farm(self.steam,None)
        self.events.reset_mock()
        self.repair(self.steam,self.choice)
        self.connect.assert_not_called()
        self.assertFalse(self.events.mock_calls)
        self.assertFalse(self.coordinator.farm_active)

    def test_preexisting_uncertain_rollback_blocks_all_recovery(self):
        self.enable("enemies","loot","chance")
        self.coordinator._notes["loot"] = engine.gear_pools._RESTART
        result = self.repair(self.steam,self.choice)
        self.assertIn("Ripristino",result.farm["loot"])
        self.connect.assert_not_called()
        self.assertFalse(self.events.mock_calls)

    def test_failed_rollback_aborts_remaining_steps_and_future_attempts(self):
        self.enable("loot","chance","collect")
        self.mods["loot"].start.side_effect = lambda *_: engine.gear_pools._RESTART
        result = self.repair(self.steam,self.choice)
        self.assertIn("Ripristino",result.message)
        self.repair(self.steam,self.choice)
        self.assertEqual(self.events.mock_calls,[call.loot.start(self.steam,3,True)])
        self.assertTrue(self.mods["enemies"].active)

    def test_unexpected_partial_start_isolated_from_active_components(self):
        self.enable("loot","chance","collect")
        def fail(*_):
            self.mods["loot"].active = True
            raise RuntimeError()
        self.mods["loot"].start.side_effect = fail
        result = self.repair(self.steam,self.choice)
        self.assertIn("Ripristino",result.message)
        self.repair(self.steam,self.choice)
        self.assertEqual(self.events.mock_calls,[call.loot.start(self.steam,3,True),call.loot.stop()])
        self.assertTrue(self.mods["enemies"].active)

    def test_invalid_context_cannot_start_or_retire_any_component(self):
        self.enable("loot","chance")
        for change in (dict(pid=1),dict(folder="other"),dict(build="old"),dict(status="waiting"),
                       dict(role="waiting"),dict(role="guest"),dict(role="solo")):
            with self.subTest(change=change):
                self.repair(dict(self.steam,**change),self.choice)
                self.assertFalse(self.events.mock_calls)
        with patch.object(self.coordinator,"_load_until",45.):
            self.repair(self.steam,self.choice)
        with patch.object(self.s,"pid",123):
            self.repair(self.steam,self.choice)
        self.stamp.return_value = (55,2)
        self.repair(self.steam,self.choice)
        self.assertFalse(self.events.mock_calls)
        self.assertTrue(self.coordinator.farm_warning)

    def test_changed_graph_zone_or_roster_blocks_before_first_module(self):
        self.enable("enemies","loot","chance")
        s = self.s
        other = s.add("Level","Dust_P.TheWorld.PersistentLevel")
        for address,value in ((s.world+0x370,3),(s.world+0x284,0x80000),(s.world+0x36C,0),
                              (s.pc+0x194,s.guest),(s.pc+0x190,0),(s.pc+0x20,103),
                              (s.world+0x418,1),(s.world+0x420,other),(s.level+0x20,100),
                              (s.gri+0x1C8,1),(s.guest+0x1C4,0x100)):
            with self.subTest(address=address), patch.dict(s.memory,{address:value}):
                self.repair(self.steam,self.choice)
                self.assertFalse(self.events.mock_calls)
        s.drive()
        self.repair(self.steam,self.choice)
        self.assertFalse(self.events.mock_calls)

    def test_equal_size_guest_replacement_stops_before_next_component(self):
        self.enable("enemies","loot","chance")
        s = self.s
        replacement = s.add("WillowPlayerReplicationInfo")
        s.memory[replacement+0xE0] = s.world
        activate = self.mods["enemies"].start.side_effect
        def replace_guest(*args):
            s.memory[0x12004] = replacement
            return activate(*args)
        self.mods["enemies"].start.side_effect = replace_guest
        self.repair(self.steam,self.choice)
        self.assertEqual(self.events.mock_calls,[call.enemies.start(self.steam,3,True)])
        self.assertIn("bottino",self.coordinator.farm_warning)

    def test_reused_pid_between_loot_and_chance_stops_at_last_verified_start(self):
        self.enable("loot","chance","collect")
        activate = self.mods["loot"].start.side_effect
        def renew_process(*args):
            self.stamp.return_value = (55,2)
            return activate(*args)
        self.mods["loot"].start.side_effect = renew_process
        self.repair(self.steam,self.choice)
        self.assertEqual(self.events.mock_calls,[call.loot.start(self.steam,3,True)])
        self.assertIn("rilascio standard",self.coordinator.farm_warning)


if __name__ == "__main__":
    unittest.main()
