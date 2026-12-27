"""Console tests with synthetic observations only. No Steam or BL2 access."""
from contextlib import redirect_stderr, redirect_stdout
from hashlib import sha256
from io import StringIO
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
import independent as cli
import independent_session


def observed(n, host, teams, operators=(5, 5, 5, 5)):
    return dict(players=n, host_slot=host, effective_players=n, team_indices=teams,
                damage_rules=[1+i/32 for i in range(16)], ping_ms=[0]*n,
                damage_operators=[v for op in operators for v in (0, 0, 0, op)],
                name="private-name", address="private-address")


class ConsoleTests(unittest.TestCase):
    def setUp(self):
        self.probe = self.enterContext(patch.object(cli.steam_bl2, "probe"))
        self.probe.return_value = dict(status="running", pid=111, folder="private-folder",
                                      exe="private-exe", build="9218157")
        self.snapshot = self.enterContext(patch.object(cli.host_snapshot, "read_host"))
        self.run_session = self.enterContext(patch.object(independent_session, "run_session"))
        self.run_action = self.enterContext(patch.object(independent_session, "run_action"))
        lib = self.enterContext(patch.object(cli, "_library")).return_value
        lib.bl2_loot_factor.return_value = 2
        lib.bl2_health_tier.side_effect = lambda mask, hp, base: min(hp // base - 1, 2)
        lib.bl2_team_slot.side_effect = lambda mask, n, role: 2 if role else 0
        lib.bl2_enemy_damage_slot.side_effect = lambda mask, n, play, elite: (
            (play - 1)*8 + elite*4 + min(n, 4) - 1)
        self.core = cli.Core()

    def call(self, status, *args):
        out = StringIO()
        with redirect_stdout(out):
            self.assertEqual(cli.main([*args, "--json"]), status)
        self.assertNotIn("private-", out.getvalue())
        return json.loads(out.getvalue())

    def test_catalog_does_not_require_game_or_dll(self):
        with patch.object(cli, "_library", side_effect=AssertionError):
            report = self.call(0, "--features")
        self.assertEqual([r["id"] for r in report["features"] if r["standalone"]=="module"],
                         list(independent_session.MODULES))
        self.probe.assert_not_called()
        self.run_session.assert_not_called()

    def test_missing_or_wrong_sdk_never_imported(self):
        with patch.object(cli.importlib, "import_module") as load, patch.object(cli, "_GAMEPLAY", "0"*64):
            self.assertFalse(self.call(2, "--self-test")["ok"])
            load.assert_not_called()
        self.probe.assert_not_called()

    def test_watch_only_reads_and_closes_when_interrupted(self):
        with patch.object(cli, "host_feed") as create, patch.object(cli, "sleep", side_effect=KeyboardInterrupt):
            with redirect_stdout(StringIO()):
                self.assertEqual(cli.main(["--watch"]), 0)
            create.return_value.poll.assert_called_once_with()
            create.return_value.close.assert_called_once_with()
        self.run_session.assert_not_called()
        self.probe.assert_not_called()

    def test_native_check_is_a_read_only_five_seat_check_not_a_claim_of_event_delivery(self):
        from unittest.mock import Mock
        from types import SimpleNamespace
        feed = Mock(mask=1)
        feed.poll.return_value = True
        api, driver = Mock(), Mock()
        api.HostFeed.return_value = feed
        diagnostic = Mock()
        diagnostic.inventory.return_value = (("A:x","PRE","a"),("A:x","POST","b"),("B:x","PRE","c"))
        with patch.object(cli, "sdk", return_value=api), patch.object(cli, "_driver", return_value=driver), \
             patch.object(cli.importlib, "import_module", return_value=diagnostic), \
             patch.object(cli.host_snapshot, "inspect_events", return_value=("A:x",)) as inspect:
            for limit, team, guests, status in [(5,2,(0,0,0,0),0),(5,2,(),0),(6,2,(),1),(5,0,(),1),(5,2,(2,),1)]:
                state = SimpleNamespace(ok=True, players=1+len(guests), max_players=limit,
                                        host_team=team, guest_teams=guests, damage_ok=True)
                feed.on_change.side_effect = lambda name, cb: cb(None,state)
                result = self.call(status, "--native-check")
                self.assertEqual(result["functions"],2)
                self.assertEqual(result["registrations"],3)
                self.assertEqual(result["unconfirmed"],["B:x"])
                self.assertTrue(result["requires_game_provider"])
            inspect.assert_called_with("private-folder", ("A:x","B:x"))
            self.assertEqual(feed.close.call_count,5)
        self.run_session.assert_not_called()

    def test_replay_never_probes_or_runs(self):
        for n in range(1, 6):
            plan = self.call(0, "--replay", str(n))["plan"]
            self.assertEqual((plan["loot_factor"], plan["enemy_factor"]), (2, 2))
            self.assertEqual(plan["team_indices"].count(2), 2 if n == 6 else 1)
            self.assertEqual(plan["health_tiers"], [0, 1, 2])
        self.probe.assert_not_called()
        self.snapshot.assert_not_called()
        self.run_session.assert_not_called()
        self.run_action.assert_not_called()

    def test_check_is_read_only_and_reports_no_names_or_paths(self):
        self.snapshot.return_value = observed(5, 2, [0, 0, 2, 0, 0])
        report = self.call(0, "--check", "--game", "chosen-folder")
        self.probe.assert_called_once_with("chosen-folder")
        self.snapshot.assert_called_once_with("private-folder")
        self.run_session.assert_not_called()
        self.assertEqual(report["damage_operators"], [5]*4)
        self.assertEqual(report["plan"]["damage_slots"], [3, 7, 11, 15])
        self.assertEqual(report["damage_values"], [1+i/32 for i in (3, 7, 11, 15)])
        self.assertIsNone(report["lobby"]["capacity_ok"])
        self.run_action.assert_not_called()

    def test_check_reports_local_lobby_and_checks_unoccupied_extra_seats(self):
        data = observed(2, 1, [0, 2])
        data.update(max_players=6, max_players_allowed=8)
        self.snapshot.return_value = data
        result = self.call(0, "--check")
        self.assertEqual(result["lobby"], cli.independent_lobby.inspect(data))
        out = StringIO()
        with redirect_stdout(out):
            self.assertEqual(cli.main(["--check"]), 0)
        self.assertIn(cli.independent_lobby.summary(result["lobby"]), out.getvalue())
        self.assertNotIn("private-", out.getvalue())
        data["max_players_allowed"] = 5
        self.assertFalse(self.call(1, "--check")["lobby"]["capacity_ok"])
        data.update(max_players_allowed=8, damage_operators=[0]*16)
        self.assertFalse(self.call(1, "--check")["damage_ok"])
        self.run_session.assert_not_called()
        self.run_action.assert_not_called()

    def test_check_requires_supported_running_host(self):
        for key, value in (("build", "unsupported"), ("status", "installed"),
                           ("pid", None), ("folder", ""), ("exe", "")):
            with patch.dict(self.probe.return_value, {key: value}):
                self.assertFalse(self.call(2, "--check")["ok"])
        self.snapshot.assert_not_called()
        self.run_session.assert_not_called()

    def test_extra_guest_can_occupy_any_slot_but_host_must_share_team_two(self):
        for host in range(6):
            for guest in range(6):
                teams = [2 if i in (host, guest) else 0 for i in range(6)]
                report = cli.compare(self.core, observed(6, host, teams))
                self.assertEqual(report["teams_ok"], guest != host)
        for teams in ([0, 0, 2, 2, 0, 0], [2, 0, 1, 0, 0, 2], [2, 2, 2, 0, 0, 0]):
            self.assertFalse(cli.compare(self.core, observed(6, 0, teams))["teams_ok"])

    def test_each_branch_must_cover_extra_seats(self):
        for i in range(4):
            ops = [5]*4
            ops[i] = 0
            self.snapshot.return_value = observed(6, 0, [2, 0, 0, 0, 0, 2], ops)
            self.assertFalse(self.call(1, "--check")["damage_ok"])
        data = observed(4, 0, [2, 0, 0, 0], [0]*4)
        self.assertTrue(cli.compare(self.core, data)["damage_ok"])
        data["effective_players"] = 5
        self.assertFalse(cli.compare(self.core, data)["damage_ok"])

    def test_invalid_input_does_not_reach_ctypes(self):
        for value in (-1, 0, 7, 2**32+1, True, 1.5):
            with self.assertRaises(cli.PatchError):
                self.core.plan(value, 0)
        for value in (-1, 3, False, "2"):
            with self.assertRaises(cli.PatchError):
                self.core.plan(3, value)
        for value in (-1, 0, True, 1.5, 2**32):
            with self.assertRaises(cli.PatchError):
                self.core.health_tier(value, 1)
            with self.assertRaises(cli.PatchError):
                self.core.health_tier(1, value)
        self.core.lib.bl2_loot_factor.assert_not_called()
        self.core.lib.bl2_health_tier.assert_not_called()

    def test_untrusted_or_incomplete_observations_are_not_printed(self):
        for key, value in (("damage_rules", [float("nan")]*16), ("damage_operators", [5]*16),
                           ("ping_ms", ["private-name"]), ("team_indices", [0, 1])):
            self.snapshot.return_value = dict(observed(1, 0, [2]), **{key: value})
            self.assertFalse(self.call(2, "--check")["ok"])
        self.snapshot.side_effect = OSError("private-folder")
        self.assertFalse(self.call(2, "--check")["ok"])

    def test_only_run_can_start_modules(self):
        self.call(0, "--run", "loot", "collect", "enemies", "gate", "--game", "fixture")
        self.run_session.assert_called_once()
        args = self.run_session.call_args.args
        self.assertEqual(args[:2], ("fixture", ("loot", "collect", "enemies", "gate")))
        self.assertIsInstance(args[2], cli.Core)
        self.assertNotIn("robot", self.run_session.call_args.kwargs)
        self.snapshot.assert_not_called()

    def test_explicit_tuning_and_missions_are_passed_through(self):
        self.call(0, "--run", "missions", "deathtrap", "--robot", "7", "9", "15")
        self.assertEqual(self.run_session.call_args.args[:2], (None, ("missions", "deathtrap")))
        self.assertEqual(self.run_session.call_args.kwargs["robot"], cli.Tuning(7, 9, 15))
        self.run_action.assert_not_called()
        self.probe.assert_not_called()

    def test_actions_dispatch_separately_without_starting_mods(self):
        for action in ("teleport", "exit"):
            with redirect_stdout(StringIO()):
                self.assertEqual(cli.main(["--action", action, "--game", "fixture"]), 0)
            args = self.run_action.call_args.args
            self.assertEqual(args[:2], ("fixture", action))
            self.assertIsInstance(args[2], cli.Core)
        self.run_session.assert_not_called()
        self.probe.assert_not_called()

    def test_ambiguous_or_invalid_commands_never_start_modules(self):
        commands = [[], ["--ru", "gate"], ["--run"], ["--run", "loot", "loot"],
                    ["--replay", "6"], ["--replay", "7"], ["--check", "--run", "gate"],
                    ["--run", "gate", "--replay", "4"], ["--run", "unknown"],
                    ["--run", "deathtrap"], ["--run", "missions", "--robot", "2", "2", "10"],
                    ["--run", "deathtrap", "--robot", "1", "1", "31"],
                    ["--run", "deathtrap", "--robot", "101", "1", "5"],
                    ["--run", "deathtrap", "--robot", "1", "0", "5"],
                    ["--run", "deathtrap", "--robot", "1", "1", "10", "--robot", "2", "2", "15"],
                    ["--action", "teleport", "--json"], ["--action", "exit", "--action", "teleport"],
                    ["--action", "exit", "--run", "gate"], ["--action", "exit", "--robot", "1", "1", "10"],
                    ["--action", "unknown"], ["--run", "exit"], ["--check", "--robot", "1", "1", "10"]]
        for args in commands:
            with redirect_stderr(StringIO()), self.assertRaises(SystemExit) as exc:
                cli.main(args)
            self.assertEqual(exc.exception.code, 2)
        self.run_session.assert_not_called()
        self.run_action.assert_not_called()
        self.snapshot.assert_not_called()
        self.probe.assert_not_called()


class LibraryTests(unittest.TestCase):
    def test_integrity_checked_before_loading_and_abi_checked_before_rules(self):
        with TemporaryDirectory() as temp, patch.object(cli, "NATIVE", Path(temp).resolve()), \
                patch.object(cli.sys, "platform", "win32"), patch.object(cli.ctypes, "CDLL") as load:
            arch = "x64" if cli.ctypes.sizeof(cli.ctypes.c_void_p) == 8 else "x86"
            path = cli.NATIVE / arch / "bl2_core.dll"
            path.parent.mkdir()
            path.write_bytes(b"fixture")
            with self.assertRaises(cli.PatchError):
                cli.Core()
            load.assert_not_called()
            load.return_value.bl2_core_abi.return_value = 2
            with patch.dict(cli.DLLS, {arch: sha256(b"fixture").hexdigest()}):
                with self.assertRaises(cli.PatchError):
                    cli.Core()
            load.assert_called_once_with(str(path), winmode=0x800)
            load.return_value.bl2_module_set.assert_not_called()

    @unittest.skipUnless(os.getenv("BL2_CORE_TEST_DIR"), "Set BL2_CORE_TEST_DIR to the build output")
    def test_verified_native_rules(self):
        with patch.object(cli, "NATIVE", Path(os.environ["BL2_CORE_TEST_DIR"]).resolve()):
            core = cli.Core()
            for n in range(1, 7):
                for host in range(n):
                    plan = core.plan(n, host)
                    self.assertEqual(plan["loot_factor"], 2)
                    self.assertEqual(plan["enemy_factor"], 2)
                    self.assertEqual(plan["team_indices"][host], 2)
                    self.assertEqual(plan["team_indices"].count(2), 2 if n == 6 else 1)
                    self.assertEqual(plan["damage_slots"], [min(n, 4)-1+4*i for i in range(4)])
                    self.assertEqual(plan["health_tiers"], [0, 1, 2])


if __name__ == "__main__":
    unittest.main()
