"""Map transitions with a simulated host, real authority checks and fake mods."""
import unittest
from unittest.mock import Mock, call, patch

from test_shared_host import Session
import engine


class ZoneLootTests(unittest.TestCase):
    def setUp(self):
        self.s = s = Session()
        self.steam = dict(pid=s.pid,folder="fixture",status="running",build="9218157",role="host")
        self.enterContext(patch.object(engine.live,"_session",side_effect=s.session))
        self.enterContext(patch.object(engine.auto_collect,"_process",side_effect=lambda s:s.identity))
        self.enterContext(patch.object(engine.save_backup,"snapshot",return_value="Backup"))
        self.enterContext(patch.object(engine.mod_config,"write"))
        self.coordinator = engine.Engine()
        def fake_mod():
            mod = Mock(active=False)
            def start(*args):
                mod.active = True
                return "Attivo"
            def stop():
                mod.active = False
                return engine.gear_pools._STOP
            mod.start.side_effect = start
            mod.tick.return_value = "Attivo"
            mod.stop.side_effect = stop
            return mod
        self.coordinator._mods = {key:fake_mod() for key in self.coordinator._mods}
        self.loot = self.coordinator._mods["loot"]
        self.chance = self.coordinator._mods["chance"]
        self.zone("Ice_P")

    def zone(self,name):
        self.s.memory[self.s.world+0x420] = self.s.add("Level",name+".TheWorld.PersistentLevel")

    def start(self,quantity=2,blue=True):
        self.coordinator.farm(self.steam,engine.FarmSettings(enemies=1,loot=quantity,randomize=blue))

    def poll(self):
        return self.coordinator.poll(self.steam)

    def test_host_resets_old_tables_once_before_replanning_and_keeps_base(self):
        self.start()
        self.loot.reset_mock()
        self.zone("Loader")
        self.poll()
        self.zone("Dust_P")
        with patch.dict(self.s.memory,{self.s.world+0x418:1}):
            self.poll()
        with patch.dict(self.s.memory):
            self.s.drive()
            self.poll()
        self.assertFalse(self.loot.mock_calls)
        self.poll()
        self.poll()
        self.assertEqual(self.loot.mock_calls,[call.stop(),call.start(self.steam,2,True),
                                              call.tick(self.steam),call.tick(self.steam)])
        self.chance.start.assert_called_once()
        self.chance.stop.assert_not_called()

    def test_solo_filter_without_multiplier_reapplies_on_each_transition(self):
        self.s.memory.update({self.s.world+0x370:0,self.s.gri+0x1C8:1})
        self.steam["role"] = "solo"
        self.start(1)
        for name in ("Ice_P","Dust_P","Dust_P","Ice_P"):
            self.zone(name)
            self.poll()
        self.assertEqual(self.loot.start.call_args_list,[call(self.steam,1,True)]*3)
        self.assertEqual(self.loot.stop.call_count,2)
        self.chance.start.assert_not_called()

    def test_no_rescan_from_unknown_zone_or_for_disabled_filter(self):
        self.zone("Loader")
        self.start()
        self.zone("Dust_P")
        self.poll()
        self.loot.stop.assert_not_called()
        self.coordinator.farm(self.steam,None)
        self.start(blue=False)
        self.zone("Ice_P")
        self.poll()
        self.loot.stop.assert_called_once()
        self.assertEqual(self.loot.start.call_count,2)

    def test_never_reenable_a_stopped_filter_or_a_manually_stopped_farm(self):
        self.start()
        self.loot.stop()
        self.zone("Dust_P")
        self.poll()
        self.chance.stop.assert_called_once()
        self.coordinator.farm(self.steam,None)
        self.zone("Cove_P")
        self.poll()
        self.loot.start.assert_called_once()

    def test_changed_process_or_guest_cannot_rescan(self):
        self.start()
        self.zone("Dust_P")
        with patch.object(self.s,"identity",(self.s.pid,7,8,9)):
            self.poll()
        with patch.dict(self.s.memory,{self.s.world+0x370:3}):
            self.poll()
        self.loot.stop.assert_not_called()
        self.loot.start.assert_called_once()

    def test_recheck_authority_after_retiring_tables_and_stop_chance(self):
        self.start()
        self.zone("Dust_P")
        restore = self.loot.stop.side_effect
        def lose_host():
            self.s.memory[self.s.world+0x370] = 3
            return restore()
        with patch.dict(self.s.memory):
            self.loot.stop.side_effect = lose_host
            self.poll()
        self.poll()
        self.loot.start.assert_called_once()
        self.loot.stop.assert_called_once()
        self.chance.stop.assert_called_once()
        self.chance.tick.assert_not_called()

    def test_incomplete_restore_never_retries_on_later_maps(self):
        self.start()
        def incomplete():
            self.loot.active = False
            return engine.gear_pools._RESTART
        self.loot.stop.side_effect = incomplete
        for name in ("Dust_P","Dust_P","Cove_P"):
            self.zone(name)
            self.assertEqual(self.poll().farm["loot"],engine.gear_pools._RESTART)
        self.loot.start.assert_called_once()
        self.loot.stop.assert_called_once()
        self.chance.stop.assert_called_once()

    def test_zone_changed_during_restore_never_starts_on_another_map(self):
        self.start()
        self.zone("Dust_P")
        restore = self.loot.stop.side_effect
        def load_another_map():
            self.zone("Cove_P")
            return restore()
        self.loot.stop.side_effect = load_another_map
        self.poll()
        self.poll()
        self.loot.start.assert_called_once()
        self.loot.stop.assert_called_once()
        self.chance.stop.assert_called_once()

    def test_interrupted_replan_releases_partial_edits_and_stops_chance(self):
        self.start()
        self.zone("Dust_P")
        def interrupted(*args):
            self.loot.active = True
            raise RuntimeError("Simulazione")
        self.loot.start.side_effect = interrupted
        self.poll()
        self.poll()
        self.assertEqual(self.loot.start.call_count,2)
        self.assertEqual(self.loot.stop.call_count,2)
        self.assertFalse(self.loot.active)
        self.chance.stop.assert_called_once()
        self.chance.tick.assert_not_called()

    def test_protected_map_no_eligible_tables_disables_chance_without_retry(self):
        self.start()
        self.loot.start.side_effect = lambda *args: "Nessuna tabella compatibile."
        for name in ("Dust_P","Dust_P","Cove_P"):
            self.zone(name)
            self.assertIn("Nessuna tabella",self.poll().farm["loot"])
        self.assertEqual(self.loot.start.call_count,2)
        self.chance.stop.assert_called_once()
        self.chance.tick.assert_not_called()
