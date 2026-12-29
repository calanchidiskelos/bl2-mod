"""Exercise the coordinator without any game, disk, Tk window or worker threads."""
from contextlib import nullcontext
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, call, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
import engine
from deathtrap import PatchError


class HeadlessEngineTests(unittest.TestCase):
    def test_portable_runner_needs_neither_tk_nor_site_packages(self):
        script = """
import sys
sys.path.insert(0, sys.argv[1])
sys.modules["tkinter"] = None
sys.modules["_tkinter"] = None
import independent_session
engine = independent_session.engine.Engine(remember_farm=False, fixed_farm=True)
assert not engine.active
engine.stop()
"""
        app = str(Path(engine.__file__).resolve().parent)
        probe = subprocess.run([sys.executable, "-I", "-S", "-B", "-c", script, app],
                               capture_output=True, text=True, timeout=15)
        self.assertEqual(probe.returncode, 0, probe.stderr)


class EngineTests(unittest.TestCase):
    def setUp(self):
        def fake(module, name, **kwargs):
            return self.enterContext(patch.object(module, name, **kwargs))

        self.steam = {"pid":55, "folder":"fixture", "status":"running", "build":"9218157"}
        self.session = Mock(pid=55)
        self.session.player.return_value = (1, 2, 3)
        self.session._uint.side_effect = lambda a: 12 if a==3+0x420 else 0
        self.session._class.return_value = "Level"
        self.session._path.return_value = "Ice_P.TheWorld.PersistentLevel"
        self.session.vehicle_driver.return_value = None
        self.stamp = fake(engine.auto_collect, "_process",return_value=(55,1))
        fake(engine.mission_auto,"_process",return_value=(55,1))
        self.connect = fake(engine.live, "_session", return_value=nullcontext(self.session))
        self.backup = fake(engine.save_backup, "snapshot", return_value="Backup verificato")
        self.write = fake(engine.mod_config, "write")
        self.read = fake(engine.mod_config, "read")
        self.observe = fake(engine.mob_observer, "observe", return_value=SimpleNamespace(total=6,common=4))
        self.coordinator = engine.Engine()
        self.travel = self.coordinator.travel = Mock()
        self.travel.move.return_value = "Posizione riletta"
        self.travel.inspect.return_value = object()
        self.events = Mock()
        for label, func in (("player", self.session.player), ("backup", self.backup),
                            ("save", self.write), ("travel", self.travel)):
            self.events.attach_mock(func, label)

        def module(label):
            m = Mock(active=False)
            self.events.attach_mock(m, label)

            def start(*args):
                m.active = True
                return label+" on"

            def stop(**options):
                m.active = False
                return engine.gear_pools._STOP if label=="loot" else label+" off"
            m.start.side_effect = start
            m.stop.side_effect = stop
            m.tick.return_value = label+" tick"
            return m

        self.gate = self.coordinator._gate = module("gate")
        self.mods = self.coordinator._mods = {k:module(k) for k in ("enemies","loot","chance","collect")}
        self.farm = self.coordinator.farm
        self.choice = engine.FarmSettings()

    def test_validate_types_and_ranges(self):
        for invalid in ({"enemies":True},{"enemies":0},{"loot":4},{"loot":1.0},
                        {"variants":1},{"collect":"yes"},{"randomize":None}):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                engine.FarmSettings(**invalid)

    def test_container_pickups_require_active_collector_for_same_character(self):
        c = self.coordinator
        self.assertIsNone(c.collection_identity)
        self.farm(self.steam,self.choice)
        self.mods["collect"]._player = (1,2,3)
        self.assertEqual(c.collection_identity,(1,2,3,12))
        self.mods["collect"]._player = (1,4,3)
        self.assertIsNone(c.collection_identity)
        self.mods["collect"]._player = (1,2,3)
        self.mods["collect"].active = False
        self.assertIsNone(c.collection_identity)
        self.mods["collect"].active = True
        self.farm(self.steam,None)
        self.assertIsNone(c.collection_identity)

    def test_enemy_drop_rules_exclude_mission_tables_and_previous_map(self):
        c = self.coordinator
        self.assertIsNone(c.enemy_drop_rules)
        self.farm(self.steam,self.choice)
        loot = self.mods["loot"]
        loot._player = self.mods["collect"]._player = (1,2,3)
        loot._quantity = 4
        loot._money = [SimpleNamespace(table=i,name=str(i)) for i in (10,11,12)]
        loot._guard = SimpleNamespace(level=12,blocked=frozenset({10}),sources=((11,),))
        self.assertEqual(c.enemy_drop_rules,((1,2,3,12),4,{"12"},{10,11}))
        self.mods["collect"].active = False
        self.assertIsNone(c.collection_identity)
        self.assertEqual(c.enemy_drop_rules,((1,2,3,12),4,{"12"},{10,11}))
        c._load_until = 1.
        self.assertIsNone(c.enemy_drop_rules)
        c._load_until = None
        loot._guard.level = 13
        self.assertIsNone(c.enemy_drop_rules)
        loot._guard.level = 12
        self.farm(self.steam,None)
        self.assertIsNone(c.enemy_drop_rules)

    def test_vendor_rules_keep_mission_exclusions_without_ordinary_money_lists(self):
        c = self.coordinator
        self.assertIsNone(c.vendor_rules)
        self.farm(self.steam,self.choice)
        loot = self.mods["loot"]
        loot._player,loot._quantity = (1,2,3),2
        guard = loot._guard = SimpleNamespace(level=12,blocked=frozenset({10}),sources=((11,),))
        for money in ([],[SimpleNamespace(table=i,name=str(i)) for i in (10,11)]):
            with self.subTest(money=money):
                loot._money = money
                self.assertIsNone(c.enemy_drop_rules)
                self.assertEqual(c.vendor_rules,((1,2,3,12),2,frozenset(),frozenset({10,11})))
        for obj,key,value in ((c,"_load_until",1.),(c,"_choice",engine.FarmSettings(randomize=False)),
                              (loot,"_player",(1,4,3)),(loot,"active",False),
                              (loot,"_guard",None),(guard,"level",13)):
            with self.subTest(field=key),patch.object(obj,key,value):
                self.assertIsNone(c.vendor_rules)
        self.farm(self.steam,None)
        self.assertIsNone(c.vendor_rules)

    def test_read_and_passive_poll_never_activate_anything(self):
        self.read.return_value = self.choice
        self.assertEqual(engine.read_farm(), self.choice)
        self.read.assert_called_once_with("farm", engine.FarmSettings)
        self.coordinator.poll(self.steam)
        self.assertEqual(self.events.mock_calls, [])
        report = self.coordinator.poll(self.steam, observe=True, travel=True)
        self.observe.assert_called_once_with(self.session, 3)
        self.assertIn("6",report.info)
        self.assertIn("4",report.info)
        self.assertIs(report.travel, self.travel.inspect.return_value)
        self.travel.move.assert_not_called()
        self.assertFalse(self.coordinator.active)
        self.assertFalse(self.coordinator.poll({}).info)
        self.backup.assert_not_called()
        self.write.assert_not_called()

    def test_background_map_checks_use_the_light_reader_even_in_a_vehicle(self):
        for paused in (False,True):
            with patch.object(self.coordinator, "_check_zone", return_value=paused):
                result = self.coordinator.poll(self.steam, travel="watch")
                self.assertIs(result.travel, self.travel.watch.return_value)
        self.assertEqual(self.travel.watch.call_count, 2)
        self.travel.inspect.assert_not_called()
        self.travel.move.assert_not_called()

    def test_preflight_backup_then_enable_and_reverse_shutdown(self):
        r = self.farm(self.steam, self.choice)
        self.assertEqual(self.events.mock_calls, [
            call.player(), call.backup(all_characters=True), call.save("farm",self.choice),
            call.enemies.start(self.steam,3,True), call.loot.start(self.steam,3,True),
            call.chance.start(self.steam), call.collect.start(self.steam)])
        self.assertIn("Backup", r.message)
        self.assertTrue(self.coordinator.farm_active)
        updated = self.coordinator.poll(self.steam)
        self.assertEqual(updated.farm["loot"], "loot tick")
        self.assertEqual(r.farm["loot"], "loot on")
        self.farm(self.steam, None)
        self.coordinator.stop()
        self.assertFalse(self.coordinator.active)
        self.assertEqual(self.events.mock_calls[-4:],
                         [call.collect.stop(), call.chance.stop(), call.loot.stop(), call.enemies.stop()])
        for mod in self.mods.values():
            mod.stop.assert_called_once()
        self.backup.assert_called_once()
        self.write.assert_called_once()

    def test_independent_filter_collection_and_count(self):
        for config, name, args in (
                (engine.FarmSettings(1,1,True,False,False), "loot", (1,True)),
                (engine.FarmSettings(1,1,False,False,True), "collect", ()),
                (engine.FarmSettings(2,1,False,False,False), "enemies", (2,False)),
                (engine.FarmSettings(1,3,False,False,False), "loot", (3,False))):
            with self.subTest(option=name):
                r = self.farm(self.steam, config)
                self.assertEqual(set(r.farm), {name,"chance"} if config.loot>1 else {name})
                self.mods[name].start.assert_called_with(self.steam, *args)
                self.coordinator.stop()

    def test_auto_missions_is_independent_of_farm_but_excludes_party_mode(self):
        c = self.coordinator
        with patch.object(engine.mission_auto.mission_offer,"journal",return_value={}):
            c.set_missions(self.steam,True)
            self.assertTrue(c.active and c.missions_active)
            self.backup.assert_called_once()
            self.farm(self.steam,self.choice)
            self.farm(self.steam,None)
            self.assertTrue(c.missions_active)
            with self.assertRaises(PatchError):
                c.gate(self.steam,True)
            c.set_missions(self.steam,False)
            c.gate(self.steam,True)
            with self.assertRaises(PatchError):
                c.set_missions(self.steam,True)
            c.stop()
            self.assertFalse(c.active)

    def test_mission_panel_cancel_before_arming_and_stop_during_poll(self):
        panel = engine.EnginePanel()
        panel.init_engine()
        panel.page, panel.root = 9,object()
        panel.busy = panel.escaping = panel.confirming = panel.closing = False
        panel.steam, panel.add, panel.tell = self.steam,Mock(),Mock()
        with patch("tkinter.messagebox.askokcancel",return_value=False),patch.object(engine,"Thread") as thread:
            panel.request_missions()
            thread.assert_not_called()
        with patch.object(engine.mission_auto.mission_offer,"journal",return_value={}):
            panel.engine.set_missions(self.steam,True)
        panel.busy = True
        panel.request_missions()
        self.assertFalse(panel.engine.missions_active)

    def test_noop_invalid_or_changed_session_fails_before_backup(self):
        for choice in (object(), engine.FarmSettings(1,1,False,False,False)):
            with self.assertRaises(PatchError):
                self.farm(self.steam,choice)
        self.connect.assert_not_called()
        with self.assertRaises(PatchError):
            self.farm(dict(self.steam,pid=44),self.choice)
        self.session.player.side_effect = PatchError("Cooperativa")
        with self.assertRaises(PatchError):
            self.farm(self.steam,self.choice)
        self.backup.assert_not_called()
        self.write.assert_not_called()
        self.assertFalse(self.coordinator.active)

    def test_failed_backup_blocks_farm_and_teleport(self):
        self.backup.side_effect = OSError("Backup non disponibile")
        with self.assertRaises(OSError):
            self.farm(self.steam,self.choice)
        with self.assertRaises(OSError):
            self.coordinator.jump(self.steam,object())
        self.write.assert_not_called()
        self.travel.move.assert_not_called()
        for mod in self.mods.values():
            mod.start.assert_not_called()

    def test_world_mods_can_coexist_only_with_verified_host(self):
        from test_shared_host import Session
        s = Session()
        s.pid = self.steam["pid"]
        self.connect.return_value = nullcontext(s)
        c = self.coordinator
        for gate_first in (True,False):
            if gate_first:
                c.gate(self.steam,True)
            self.farm(self.steam,self.choice)
            if not gate_first:
                c.gate(self.steam,True)
            self.assertTrue(c.farm_active and c.gate_active)
            point = object()
            c.jump(self.steam,point)
            self.travel.move.assert_called_with(self.steam,point)
            with patch.dict(s.memory,{s.world+0x370:3}), self.assertRaises(PatchError):
                c.jump(self.steam,None)
            self.travel.move.assert_called_with(self.steam,point)
            c.stop()
        self.assertFalse(s.writes)
        self.backup.reset_mock()
        s.memory[s.world+0x370]=3
        with self.assertRaises(PatchError):
            self.farm(dict(self.steam,role="host"),self.choice)
        self.backup.assert_not_called()

    def test_unverified_host_cannot_combine_mods(self):
        c = self.coordinator
        c.gate(self.steam,True)
        with self.assertRaises(PatchError):
            self.farm(self.steam,self.choice)
        for point in (object(),None):
            with self.assertRaises(PatchError):
                c.jump(self.steam,point)
        self.backup.assert_not_called()
        self.travel.move.assert_not_called()
        self.assertEqual(c.poll(self.steam).gate,"gate tick")
        c.gate(self.steam,False)
        self.gate.stop.assert_called_once_with(manual=True)
        self.farm(self.steam,self.choice)
        with self.assertRaises(PatchError):
            c.gate(self.steam,True)
        with self.assertRaises(PatchError):
            self.farm(self.steam,self.choice)
        self.backup.assert_called_once()
        self.gate.start.assert_called_once()

    def test_partial_failure_restores_started_modules(self):
        self.mods["loot"].start.side_effect = RuntimeError("Simulazione")
        with self.assertRaises(RuntimeError):
            self.farm(self.steam,self.choice)
        self.mods["collect"].start.assert_not_called()
        self.mods["enemies"].stop.assert_called_once()
        self.assertFalse(self.coordinator.active)

    def test_driver_in_same_solo_game_keeps_filter_until_return_on_foot(self):
        self.farm(self.steam,self.choice)
        self.session.vehicle_driver.return_value = (1,2,3)
        r = self.coordinator.poll(self.steam,observe=True)
        self.assertIn("veicolo",r.info)
        for mod in self.mods.values():
            mod.tick.assert_not_called()
            mod.stop.assert_not_called()
        self.session.vehicle_driver.return_value = None
        self.coordinator.poll(self.steam,observe=True)
        for mod in self.mods.values():
            mod.tick.assert_called_once()
            mod.start.assert_called_once()

    def test_never_increase_drop_rate_if_loot_cannot_start(self):
        self.mods["loot"].start.side_effect = lambda *args: "Indisponibile"
        r = self.farm(self.steam,self.choice)
        self.assertIn("Solo alcune",r.message)
        self.mods["chance"].start.assert_not_called()
        self.assertIn("spento",self.coordinator.poll(self.steam,observe=True).info)

    def test_only_active_enemy_limits_and_blue_filter_rescan_on_zone_change(self):
        self.farm(self.steam,self.choice)
        self.session._path.return_value = "Dust_P.TheWorld.PersistentLevel"
        self.coordinator.poll(self.steam)
        self.mods["enemies"].stop.assert_called_once()
        self.assertEqual(self.mods["enemies"].start.call_count,2)
        self.mods["loot"].stop.assert_called_once()
        self.assertEqual(self.mods["loot"].start.call_count,2)
        self.mods["chance"].start.assert_called_once()
        self.mods["collect"].start.assert_called_once()
        self.coordinator.poll(self.steam)
        self.assertEqual(self.mods["enemies"].start.call_count,2)
        self.stamp.return_value = (55,2)
        self.session._path.return_value = "Cove_P.TheWorld.PersistentLevel"
        self.coordinator.poll(self.steam)
        self.assertEqual(self.mods["enemies"].start.call_count,2)
        self.assertEqual(self.mods["loot"].start.call_count,2)

    def test_if_filter_stops_do_not_continue_chance_boost(self):
        self.farm(self.steam,self.choice)
        self.mods["loot"].tick.side_effect = lambda *_: self.mods["loot"].stop()
        self.coordinator.poll(self.steam)
        self.mods["chance"].stop.assert_called_once()
        self.mods["chance"].tick.assert_not_called()

    def test_incomplete_restore_aborts_subsequent_activation(self):
        self.mods["loot"].start.side_effect = None
        self.mods["loot"].start.return_value = "Ripristino incompleto"
        r = self.farm(self.steam,self.choice)
        self.assertIn("Ripristino",r.farm["loot"])
        self.assertIn("Ripristino",r.message)
        self.mods["collect"].start.assert_not_called()
        self.mods["enemies"].stop.assert_called_once()
        self.assertFalse(self.coordinator.active)

    def test_poll_error_releases_affected_module_and_reports_restore_failure(self):
        self.farm(self.steam,self.choice)
        self.mods["loot"].tick.side_effect = ValueError()
        self.mods["loot"].stop.side_effect = OSError()
        r = self.coordinator.poll(self.steam)
        self.assertIn("Ripristino",r.farm["loot"])
        self.assertEqual(r.farm["collect"], "collect tick")
        self.coordinator.stop()
        self.mods["enemies"].stop.assert_called_once()
        self.mods["collect"].stop.assert_called_once()

    def test_gate_error_and_shutdown(self):
        c = self.coordinator
        c.gate(self.steam,True)
        self.gate.tick.side_effect = RuntimeError()
        self.assertEqual(c.poll(self.steam).gate, "gate off")
        self.assertFalse(c.active)
        c.gate(self.steam,True)
        self.assertEqual(c.stop().gate, "gate off")
        self.assertFalse(c.active)

    def test_teleport_orders_backup_move_refresh_and_return(self):
        point = object()
        report = self.coordinator.jump(self.steam,point)
        self.assertEqual(self.events.mock_calls,[call.backup(all_characters=True),call.travel.move(self.steam,point),
                                                 call.travel.inspect(self.steam)])
        self.assertEqual(report.message,"Posizione riletta")
        self.assertIs(report.travel,self.travel.inspect.return_value)
        self.coordinator.jump(self.steam,None)
        self.travel.move.assert_called_with(self.steam,None)
        self.backup.assert_called_once()
        self.write.assert_not_called()

    def test_invalid_or_unconfirmed_travel_never_reaches_engine(self):
        panel = engine.EnginePanel()
        point = SimpleNamespace(allowed=True,label="Obiettivo",kind="Rombo",distance=25,reason="Verificato")
        panel.engine = self.coordinator
        panel.page, panel.travel = 8, SimpleNamespace(points=(),can_return=False)
        panel.action_pending = panel.busy = panel.escaping = panel.confirming = panel.closing = False
        panel.root = object()
        with patch("tkinter.messagebox.askokcancel",return_value=False) as confirm:
            panel.request_travel(None)
            panel.request_travel(point)
            panel.travel.points = (point,)
            point.allowed = False
            panel.request_travel(point)
            confirm.assert_not_called()
            point.allowed = True
            panel.request_travel(point)
            confirm.assert_called_once()
            self.assertFalse(panel.confirming or panel.action_pending)
        self.assertFalse(self.events.mock_calls)
