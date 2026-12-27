"""Drive the real external Engine against synthetic sessions and inert modules."""
from pathlib import Path
from tempfile import TemporaryDirectory
import sys
import unittest
from unittest.mock import MagicMock, Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"app"))
import independent_session as runner
from test_host_snapshot import Host
import teleport


class Module:
    active = False

    def __init__(self, name, log):
        self.name, self.log = name, log

    def start(self, steam, *args):
        self.log.append(("start", self.name, args))
        self.active = True
        return "on"

    def tick(self, steam):
        self.log.append(("tick", self.name))
        return "on"

    def stop(self):
        self.active = False
        self.log.append(("stop", self.name))
        return "off"


class IndependentSessionTests(unittest.TestCase):
    def setUp(self):
        self.s = s = Host()
        self.size(2)
        self.steam = dict(status="running", pid=s.pid, folder="fixture", exe="fixture/exe", build="9218157")
        self.win = MagicMock()
        self.win.processes.return_value = ([s.pid], [])
        self.win.exit_code.return_value = None
        self.enterContext(patch.object(runner.server_watch, "_Windows", return_value=self.win))
        self.enterContext(patch.object(runner.steam_bl2, "probe", return_value=self.steam))
        self.enterContext(patch.object(runner.live, "_session", side_effect=s.session))
        self.files = self.enterContext(patch.object(runner, "_check_files"))
        self.core = Mock()
        self.core.plan.side_effect = lambda n, slot: {"loot_factor": 2, "enemy_factor": 2}
        self.event = self.enterContext(patch.object(runner, "Event")).return_value
        self.event.wait.return_value = True
        self.event.is_set.return_value = False
        self.log = []
        self.mods = {key: Module(key, self.log) for key in ("enemies", "loot", "chance", "collect")}
        self.gate = Module("gate", self.log)
        self.enterContext(patch.object(runner.engine.Engine, "_new_modules", return_value=self.mods))
        self.enterContext(patch.object(runner.engine.party_gate, "PartyGate", return_value=self.gate))
        self.enterContext(patch.object(runner.engine.auto_collect, "_process", return_value=s.identity))
        self.config = self.enterContext(patch.object(runner.engine.mod_config, "write"))
        self.backup = self.enterContext(patch.object(runner.engine.save_backup, "snapshot",
                                                 side_effect=lambda **kw: self.log.append("backup") or "ok"))

    def size(self, count):
        s = self.s
        s.memory.update({s.gri+0x1C8: count, s.game+0x200: count, s.game+0x204: count,
                         0x12000: s.pri if count == 1 else s.guest})

    def start(self, modules=("collect",)):
        runner.run_session("fixture", modules, self.core, emit=lambda msg: None)

    def test_explicit_choices_polling_and_cleanup(self):
        self.event.wait.side_effect = [False, True]
        self.start(("enemies", "loot", "gate"))
        self.assertEqual(self.log[0], "backup")
        self.backup.assert_called_once_with(all_characters=True)
        self.assertIn(("start", "enemies", (2, True)), self.log)
        self.assertIn(("start", "loot", (2, True)), self.log)
        for key in ("loot", "chance", "enemies", "gate"):
            self.assertIn(("tick", key), self.log)
            self.assertIn(("stop", key), self.log)
        self.assertNotIn(("start", "collect", ()), self.log)
        self.core.plan.assert_called_with(2, 1)
        self.config.assert_not_called()
        self.assertFalse(any(self.s.calls))
        self.win.lock.return_value.__exit__.assert_called_once()

    def test_only_collect_on_single_listen_host(self):
        self.size(1)
        s = self.s
        s.player = lambda: (s.pc, s.pawn, s.world)
        self.start()
        self.assertEqual(self.log, ["backup", ("start", "collect", ()), ("stop", "collect")])
        self.core.plan.assert_called_once_with(1, 0)
        with self.assertRaises(runner.PatchError):
            self.start(("gate",))

    def test_recheck_scaling_when_roster_changes(self):
        self.size(4)
        signals = iter((False, True))

        def poll(_):
            self.size(3)
            return next(signals)

        self.event.wait.side_effect = poll
        self.start(("loot",))
        self.assertEqual([call.args for call in self.core.plan.call_args_list], [(4, 1), (3, 1)])
        self.assertIn(("start", "loot", (2, True)), self.log)
        self.assertNotIn(("start", "enemies", (2, True)), self.log)

    def test_gate_alone_has_backup_and_refuses_missing_backup(self):
        self.start(("gate",))
        self.assertEqual(self.log, ["backup", ("start", "gate", ()), ("stop", "gate")])
        self.log.clear()
        self.backup.side_effect = OSError("disk")
        for modules in (("gate",), ("loot", "gate")):
            with self.assertRaises(OSError):
                self.start(modules)
        self.assertFalse(self.log)

    def test_refuse_unsupported_requests_host_build_and_core(self):
        s = self.s
        for modules in ((), "loot", ("enemy",), ("loot", "loot"), ("collect", 1)):
            with self.assertRaises(runner.PatchError):
                self.start(modules)
        cases = ((self.steam, "build", "old"), (s.memory, s.world+0x370, 3),
                 (s.memory, s.world+0x370, 0), (s.memory, s.pc+0x194, s.guest))
        for obj, key, value in cases:
            with patch.dict(obj, {key: value}), self.assertRaises(runner.PatchError):
                self.start()
        self.size(5)
        with self.assertRaises(runner.PatchError):
            self.start()
        self.size(2)
        self.core.plan.side_effect = lambda *_: {"loot_factor": 9}
        with self.assertRaises(runner.PatchError):
            self.start()
        self.assertFalse(self.log)

    def test_monitor_and_installation_conflicts(self):
        self.win.lock.return_value.__enter__.side_effect = runner.server_watch._Refused("busy")
        with self.assertRaises(runner.PatchError):
            self.start()
        self.win.lock.return_value.__enter__.side_effect = None
        self.files.side_effect = [None, runner.PatchError("loader")]
        self.event.wait.return_value = False
        with self.assertRaises(runner.PatchError):
            self.start()
        self.assertEqual(self.log[-1], ("stop", "collect"))

    def test_interrupt_and_lost_authority_restore_active_modules(self):
        self.event.wait.side_effect = KeyboardInterrupt
        with self.assertRaises(KeyboardInterrupt):
            self.start()
        self.assertEqual(self.log[-1], ("stop", "collect"))
        self.event.wait.side_effect = lambda _: self.size(5)
        with self.assertRaises(runner.PatchError):
            self.start()
        self.assertEqual(self.log.count(("stop", "collect")), 2)

    def test_missions_use_the_engine_backup_and_wait_for_foreground(self):
        auto = runner.engine.mission_auto
        missions = auto.SideQuests()
        self.enterContext(patch.object(auto, "SideQuests", return_value=missions))
        self.enterContext(patch.object(auto, "_process", return_value=self.s.identity))
        self.enterContext(patch.object(auto.mission_offer, "journal", return_value={}))
        self.enterContext(patch.object(auto.willow_console, "closed", return_value=True))
        inspect = self.enterContext(patch.object(auto.mission_offer, "inspect"))
        focus = self.enterContext(patch.object(auto.live, "in_foreground", return_value=False))
        self.event.wait.side_effect = [False, True]
        self.start(("missions",))
        focus.assert_called_once_with(self.s.pid)
        inspect.assert_not_called()
        self.backup.assert_called_once_with(all_characters=True)
        self.assertEqual(self.log, ["backup"])
        self.assertFalse(missions.active)
        self.backup.side_effect = OSError("disk")
        with self.assertRaises(OSError):
            self.start(("missions",))
        self.assertFalse(missions.active)

    def test_robot_requires_explicit_module_and_typed_values(self):
        for modules, value in ((("deathtrap",), None), (("deathtrap",), (3, 4, 15)),
                               (("loot",), runner.deathtrap.DEFAULT)):
            with self.assertRaises(runner.PatchError):
                runner.run_session("fixture", modules, self.core, robot=value)
        self.win.lock.assert_not_called()

    def robot_states(self):
        dt = runner.deathtrap
        initial = dt.State(dt.Tuning(2, 3, 10), "old", "before")
        applied = dt.State(dt.Tuning(4, 5, 15), "new", "after")
        self.enterContext(patch.object(dt, "inspect_game", return_value=dt.State(dt.DEFAULT, "ok")))
        self.enterContext(patch.object(runner.live, "inspect", return_value=(initial, "", False)))

        def update(folder, choice, digest):
            self.assertEqual(folder, "fixture")
            self.log.append(("robot", choice, digest))
            return applied if choice == applied.tuning else initial

        apply = self.enterContext(patch.object(runner.live, "apply_robot", side_effect=update))
        return initial, applied, apply

    def test_deathtrap_restores_owned_values_on_interrupt_and_skips_an_unchanged_preset(self):
        initial, applied, apply = self.robot_states()
        self.event.wait.side_effect = KeyboardInterrupt
        with self.assertRaises(KeyboardInterrupt):
            runner.run_session("fixture", ("deathtrap",), self.core, robot=applied.tuning, emit=Mock())
        self.assertEqual(self.log, ["backup", ("robot", applied.tuning, "before"),
                                    ("robot", initial.tuning, "after")])
        apply.reset_mock()
        self.event.wait.side_effect = None
        runner.run_session("fixture", ("deathtrap",), self.core, robot=initial.tuning, emit=Mock())
        apply.assert_not_called()

    def test_robot_failure_does_not_skip_farm_cleanup_or_overwrite_unknown_values(self):
        _, applied, apply = self.robot_states()
        apply.side_effect = [applied, runner.PatchError("changed")]
        with self.assertRaisesRegex(runner.PatchError, "Ripristino di Deathtrap"):
            runner.run_session("fixture", ("collect", "deathtrap"), self.core, robot=applied.tuning, emit=Mock())
        self.assertEqual(apply.call_count, 2)
        self.assertIn(("stop", "collect"), self.log)

    def test_cleanup_reports_both_failures_and_checks_original_identity(self):
        before, applied, apply = self.robot_states()
        self.mods["collect"].stop = Mock(side_effect=OSError("offline"))
        apply.side_effect = [applied, runner.deathtrap.State(before.tuning, "changed", "other")]
        with self.assertRaisesRegex(runner.PatchError, "Ripristino dei moduli.*Ripristino di Deathtrap"):
            runner.run_session("fixture", ("collect", "deathtrap"), self.core, robot=applied.tuning, emit=Mock())
        self.assertEqual(apply.call_count, 2)
        self.win.lock.return_value.__exit__.assert_called_once()

    def test_robot_does_not_claim_unconfirmed_changes_for_restore(self):
        before, applied, apply = self.robot_states()
        apply.side_effect = [before]
        with self.assertRaisesRegex(runner.PatchError, "Ripristino"):
            runner.run_session("fixture", ("deathtrap",), self.core, robot=applied.tuning, emit=Mock())
        apply.assert_called_once_with("fixture", applied.tuning, before.digest)

    def test_no_robot_write_if_backup_unavailable_or_game_exits(self):
        _, applied, apply = self.robot_states()
        self.backup.side_effect = OSError("failed")
        with self.assertRaises(OSError):
            runner.run_session("fixture", ("deathtrap",), self.core, robot=applied.tuning, emit=Mock())
        apply.assert_not_called()
        self.backup.side_effect = None
        self.backup.return_value = "verified"
        self.win.exit_code.side_effect = [None, None, 0]
        with self.assertRaisesRegex(runner.PatchError, "Ripristino di Deathtrap"):
            runner.run_session("fixture", ("deathtrap",), self.core, robot=applied.tuning, emit=Mock())
        apply.assert_called_once_with("fixture", applied.tuning, "before")

    def travel(self, action, ask):
        runner.run_action("fixture", action, self.core, emit=Mock(), ask=ask)

    def navigator(self):
        nav = self.enterContext(patch.object(teleport, "Navigator")).return_value
        blocked = teleport.Point("locked", (1,2,3), "A", "quest", 5, False, "occupied", ())
        point = teleport.Point("valid", (7,8,9), "B", "quest", 6, True, "", (4,5,6))
        nav.inspect.return_value = teleport.View("ready", points=(blocked,point), can_return=True)
        nav.move.side_effect = lambda steam, selection: self.log.append(("jump", selection)) or "done"
        return nav, point

    def test_local_teleport_only_selected_valid_point_and_explicit_return(self):
        nav, point = self.navigator()
        self.travel("teleport", Mock(side_effect=["1", "back"]))
        self.assertEqual(self.log, ["backup", ("jump", point), ("jump", None)])
        self.assertEqual(nav.move.call_count, 2)
        self.log.clear()
        self.travel("teleport", Mock(side_effect=["1", ""]))
        self.assertEqual(self.log, ["backup", ("jump", point)])

    def test_interrupted_teleport_does_not_block_on_a_return_prompt(self):
        nav, point = self.navigator()
        self.event.is_set.side_effect = [False, True]
        ask = Mock(return_value="1")
        self.travel("teleport", ask)
        self.assertEqual(self.log, ["backup", ("jump", point)])
        self.assertEqual(ask.call_count, 1)
        nav.move.assert_called_once()

    def test_unconfirmed_change_or_failed_backup_cancels_local_jump(self):
        nav, _ = self.navigator()
        self.travel("teleport", Mock(side_effect=EOFError))
        with self.assertRaises(runner.PatchError):
            self.travel("teleport", Mock(return_value="2"))
        self.backup.assert_not_called()
        self.backup.side_effect = OSError("disk")
        with self.assertRaises(OSError):
            self.travel("teleport", Mock(return_value="1"))
        nav.move.assert_not_called()

    def test_exit_requires_visible_preview_explicit_confirmation_and_same_host(self):
        ticket = object()
        preview = self.enterContext(patch.object(runner.party_exit, "inspect", return_value=("gate", ticket)))
        attempt = self.enterContext(patch.object(runner.party_exit, "attempt", return_value="ok"))
        self.travel("exit", Mock(return_value=""))
        self.backup.assert_not_called()
        self.travel("exit", Mock(return_value="exit"))
        attempt.assert_called_once_with(dict(self.steam, role="host", console_f6=True), ticket, self.event)
        self.assertEqual(self.log, ["backup"])

        def changed(_):
            self.s.memory[self.s.world+0x370] = 3
            return "exit"

        with self.assertRaises(runner.PatchError):
            self.travel("exit", changed)
        self.assertEqual(attempt.call_count, 1)
        self.s.memory[self.s.world+0x370] = 2
        preview.return_value = ("not aimed", None)
        with self.assertRaisesRegex(runner.PatchError, "not aimed"):
            self.travel("exit", Mock(return_value="exit"))
        self.assertEqual(attempt.call_count, 1)


class RuntimeFilesTests(unittest.TestCase):
    def test_no_runtime_files_even_when_loader_is_absent(self):
        with TemporaryDirectory() as tmp:
            game = Path(tmp).resolve()
            (game/"Binaries/Win32/Plugins").mkdir(parents=True)
            runner._check_files(game)
            for rel in ("sdk_mods", runner.loader_files.LOADER, runner.loader_files.CONFIG):
                item = game/rel
                item.touch()
                with self.assertRaises(runner.PatchError):
                    runner._check_files(game)
                item.unlink()
