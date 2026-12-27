"""Drive the real external Engine against synthetic sessions and inert modules."""
from pathlib import Path
from tempfile import TemporaryDirectory
import sys
import unittest
from unittest.mock import MagicMock, Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"app"))
import independent_session as runner
from test_host_snapshot import Host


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
