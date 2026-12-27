"""Synthetic host checks only. Never launch BL2 or attach a game driver."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import FrozenInstanceError, asdict
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
from ingame import roster
from ingame.events import BLOCK, Events, Phase


def report(guests=(0, 0), host=2):
    players = 1 + len(guests)
    return dict(mode="check", players=players, ok=True, damage_ok=True, teams_ok=True,
                ping_ms=[0]+[48]*len(guests), team_indices=[host, *guests],
                plan={"players": players, "team_indices": [host, *guests]},
                lobby=dict(host_team=host, guest_teams=list(guests), max_players=6,
                           max_players_allowed=8, capacity_ok=True, teams_ok=True,
                           damage_ok=True, address="private-address"), name="private-name")


class HostFeedTests(unittest.TestCase):
    def setUp(self):
        self.read = Mock(return_value=report())
        self.feed = roster.HostFeed(self.read)
        self.addCleanup(self.feed.close)
        self.listener = Mock()

    def test_initial_event_is_a_sorted_anonymous_immutable_snapshot(self):
        self.read.return_value = data = report((2, 0, 0, 0, 0))
        self.assertTrue(self.feed.on_change("ui", self.listener))
        self.assertTrue(self.feed.poll())
        previous, current = self.listener.call_args.args
        self.assertIsNone(previous)
        self.assertEqual(asdict(current), dict(players=6, host_team=2, guest_teams=(0, 0, 0, 0, 2),
                                               max_players=6, max_players_allowed=8, damage_ok=True,
                                               teams_ok=True, capacity_ok=True, ok=True))
        with self.assertRaises(FrozenInstanceError):
            current.players = 0
        with self.assertRaises(TypeError):
            current.guest_teams[0] = 2
        data["lobby"]["guest_teams"].clear()
        self.assertEqual(current.guest_teams, (0, 0, 0, 0, 2))
        self.assertNotIn("private-", repr(current))
        self.read.assert_called_once_with()

    def test_post_replay_ignores_ping_and_slot_reordering_but_tracks_joins_and_leaves(self):
        self.feed.on_change("ui", self.listener)
        self.read.side_effect = [report(()), report((2, 0)), dict(report((0, 2)), ping_ms=[880, 0, 4]),
                                 report((0, 0)), report((0, 0), host=0), report(())]
        with patch.object(Events, "replay", autospec=True, side_effect=Events.replay) as replay:
            self.assertEqual([self.feed.poll() for _ in range(6)], [True, True, False, True, True, True])
        self.assertEqual(self.read.call_count, 6)
        self.assertEqual(replay.call_count, 5)
        self.assertEqual(self.listener.call_count, 5)
        last = None
        for event, call in zip(replay.call_args_list, self.listener.call_args_list):
            self.assertEqual(event.args[1:3], ("host.roster", Phase.POST))
            previous, current = call.args
            self.assertIs(previous, last)
            last = current
        self.assertEqual(last.players, 1)

    def test_each_limit_and_check_flag_can_change_without_a_join(self):
        self.feed.on_change("ui", self.listener)
        self.assertTrue(self.feed.poll())
        data = self.read.return_value
        for field, value in (("max_players", 5), ("max_players_allowed", 6),
                             ("damage_ok", False), ("teams_ok", False),
                             ("capacity_ok", False), ("ok", False)):
            with self.subTest(field=field):
                target = data if field in data else data["lobby"]
                target[field] = value
                self.assertTrue(self.feed.poll())
                self.assertFalse(self.feed.poll())
                previous, current = self.listener.call_args.args
                self.assertNotEqual(getattr(previous, field), value)
                self.assertEqual(getattr(current, field), value)

    def test_actual_comparison_shape_without_native_or_game_access(self):
        from independent import compare
        core = Mock()
        core.plan.return_value = {"team_indices": [0, 2], "damage_slots": [1, 5, 9, 13]}
        data = dict(players=2, host_slot=1, effective_players=2, team_indices=[0, 2], ping_ms=[72, 0],
                    damage_operators=[0, 0, 0, 5]*4, damage_rules=[1.]*16,
                    max_players=6, max_players_allowed=8)
        self.read.return_value = compare(core, data)
        self.feed.on_change("ui", self.listener)
        self.assertTrue(self.feed.poll())
        data["damage_operators"][7] = 0
        self.read.return_value = compare(core, data)
        self.assertTrue(self.feed.poll())
        previous, current = self.listener.call_args.args
        self.assertTrue(previous.ok)
        self.assertFalse(current.ok)
        self.assertFalse(current.damage_ok)
        self.assertTrue(current.teams_ok)

    def test_no_handler_skips_replay_and_late_subscriber_gets_initial_state(self):
        with patch.object(Events, "replay") as replay:
            self.assertFalse(self.feed.poll())
            self.read.assert_called_once_with()
            replay.assert_not_called()
        self.feed.on_change("ui", self.listener)
        self.assertTrue(self.feed.poll())
        self.assertIsNone(self.listener.call_args.args[0])

    def test_listener_returns_cannot_block_other_observers(self):
        other = Mock(return_value=(BLOCK, True))
        self.listener.return_value = BLOCK
        self.feed.on_change("first", self.listener)
        self.feed.on_change("other", other)
        with self.assertRaises(ValueError):
            self.feed.on_change("first", other)
        with self.assertRaises(ValueError):
            self.feed.on_change("empty", None)
        self.assertTrue(self.feed.poll())
        self.listener.assert_called_once()
        other.assert_called_once_with(*self.listener.call_args.args)

    def test_read_error_propagates_unchanged_and_invalidates_previous(self):
        error = OSError("lettura interrotta")
        self.read.side_effect = [report(), error, report()]
        self.feed.on_change("ui", self.listener)
        self.assertTrue(self.feed.poll())
        with self.assertRaises(OSError) as raised:
            self.feed.poll()
        self.assertIs(raised.exception, error)
        self.listener.assert_called_once()
        self.assertTrue(self.feed.poll())
        self.assertIsNone(self.listener.call_args.args[0])
        self.assertEqual(self.read.call_count, 3)

    def test_callback_failure_propagates_without_committing_partial_delivery(self):
        self.listener.side_effect = [ValueError("listener failed"), None]
        self.feed.on_change("ui", self.listener)
        with self.assertRaisesRegex(ValueError, "listener failed"):
            self.feed.poll()
        self.assertTrue(self.feed.poll())
        self.assertIsNone(self.listener.call_args.args[0])

    def test_malformed_or_non_numeric_data_never_reaches_callback(self):
        self.feed.on_change("ui", self.listener)
        for key, value in (("players", True), ("players", 7), ("players", 0), ("host_team", 3),
                           ("guest_teams", [0, "private-name"]), ("guest_teams", [0]), ("guest_teams", [0, True]),
                           ("capacity_ok", 1), ("max_players", None), ("max_players_allowed", -1),
                           ("max_players", "private-address"), ("damage_ok", 1), ("teams_ok", 2), ("ok", None)):
            data = report()
            (data if key in data else data["lobby"])[key] = value
            self.read.return_value = data
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.feed.poll()
        self.listener.assert_not_called()
        self.read.return_value = report()
        self.assertTrue(self.feed.poll())
        self.assertIsNone(self.listener.call_args.args[0])

    def test_unknown_limits_stay_unknown_and_a_confirmed_limit_emits(self):
        data = self.read.return_value
        data["lobby"].update(max_players=None, max_players_allowed=None, capacity_ok=None)
        self.feed.on_change("ui", self.listener)
        self.assertTrue(self.feed.poll())
        self.read.return_value = report()
        self.assertTrue(self.feed.poll())
        previous, current = self.listener.call_args.args
        self.assertIsNone(previous.capacity_ok)
        self.assertIsNone(previous.max_players)
        self.assertIsNone(previous.max_players_allowed)
        self.assertTrue(current.capacity_ok)

    def test_close_during_read_skips_replay_and_preserves_reader_errors(self):
        def stop_reading():
            self.feed.close()
            raise OSError("read failed")

        self.read.side_effect = stop_reading
        self.feed.on_change("ui", self.listener)
        with self.assertRaisesRegex(OSError, "read failed"):
            self.feed.poll()
        with self.assertRaises(RuntimeError):
            self.feed.poll()
        self.listener.assert_not_called()
        self.read.assert_called_once_with()

    def test_recursive_poll_blocked_before_read_from_reader_and_callback(self):
        def check_reentry(*args):
            with self.assertRaises(RuntimeError):
                self.feed.poll()
            return report()

        self.read.side_effect = check_reentry
        self.listener.side_effect = check_reentry
        self.feed.on_change("ui", self.listener)
        self.assertTrue(self.feed.poll())
        self.read.assert_called_once_with()
        self.listener.assert_called_once()

    def test_wrong_thread_cannot_read_register_or_close(self):
        self.feed.on_change("ui", self.listener)
        with ThreadPoolExecutor(max_workers=1) as pool:
            for method, args in ((self.feed.poll, ()), (self.feed.close, ()),
                                 (self.feed.on_change, ("secondary", self.listener))):
                with self.assertRaises(RuntimeError):
                    pool.submit(method, *args).result()
        self.read.assert_not_called()
        self.assertTrue(self.feed.poll())
        self.listener.assert_called_once()

    def test_close_from_handler_stops_dispatch_and_prevents_further_reads(self):
        self.feed.on_change("stop", lambda *_: self.feed.close())
        self.feed.on_change("later", self.listener)
        self.assertTrue(self.feed.poll())
        self.listener.assert_not_called()
        self.feed.close()
        with self.assertRaises(RuntimeError):
            self.feed.on_change("ui", self.listener)
        with self.assertRaises(RuntimeError):
            self.feed.poll()
        self.read.assert_called_once_with()


if __name__ == "__main__":
    unittest.main()
