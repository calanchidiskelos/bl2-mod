"""Anonymous synthetic observations only. No Steam, game or plugin required."""
from copy import deepcopy
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, call

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
import independent_lobby as lobby


def snapshot(teams, limit=6, allowed=6, host=0, operators=(5, 5, 5, 5)):
    return dict(players=len(teams), host_slot=host, team_indices=teams, effective_players=len(teams),
                max_players=limit, max_players_allowed=allowed,
                damage_rules=[1+i/32 for i in range(16)],
                damage_operators=[v for op in operators for v in (0, 0, 0, op)],
                player_name="private-name", address="private-address")


class LobbyAuditTests(unittest.TestCase):
    def test_limits_only_use_existing_reader_and_integer_fields(self):
        read = Mock(side_effect=[6, 8])
        game = object()
        self.assertEqual(lobby.read_limits(read, game), dict(max_players=6, max_players_allowed=8))
        self.assertEqual(read.call_args_list, [call(game, "MaxPlayers", "IntProperty"),
                                               call(game, "MaxPlayersAllowed", "IntProperty")])

    def test_all_host_positions_and_fifth_guest_positions(self):
        for host in range(6):
            for extra in range(6):
                if host == extra:
                    continue
                teams = [2 if i in (host, extra) else 0 for i in range(6)]
                data = snapshot(teams, host=host, allowed=8)
                original = deepcopy(data)
                with self.subTest(host=host, extra=extra):
                    audit = lobby.inspect(data)
                    self.assertTrue(audit["ok"])
                    self.assertEqual(audit["host_team"], 2)
                    self.assertEqual(audit["guest_teams"], teams[:host]+teams[host+1:])
                    self.assertEqual(data, original)
                    self.assertNotIn("private-", json.dumps(audit))
                    self.assertNotIn("private-", lobby.summary(audit))

    def test_occupied_slot_count_is_distinct_from_the_local_limit_and_ceiling(self):
        audit = lobby.inspect(snapshot([2, 0], allowed=8))
        self.assertTrue(audit["capacity_ok"])
        self.assertEqual((audit["max_players"], audit["max_players_allowed"]), (6, 8))
        self.assertIn("Posti locali 6", lobby.summary(audit))
        self.assertIn("limite 8", lobby.summary(audit))
        self.assertNotIn("liberi", lobby.summary(audit))

    def test_stock_host_with_one_to_four_slots_or_default_zero(self):
        for n in range(1, 5):
            for maximum, allowed in ((0, 0), (n, n), (4, 0), (4, 8)):
                with self.subTest(n=n, maximum=maximum, allowed=allowed):
                    data = snapshot([0]*n, maximum, allowed, operators=(0,)*4)
                    data["effective_players"] = 4
                    audit = lobby.inspect(data)
                    self.assertTrue(audit["ok"])
                    self.assertFalse(any(row["covers_extra"] for row in audit["damage_rows"]))

    def test_manual_fifth_and_split_after_guest_leaves_have_valid_sizes(self):
        for teams, maximum in (([0, 0, 0, 0, 2], 5), ([2, 0, 0, 0, 0], 6),
                               ([2, 0, 0, 0, 2], 6), ([0, 0, 0, 0, 2, 2], 6)):
            with self.subTest(teams=teams):
                self.assertTrue(lobby.inspect(snapshot(teams, maximum))["ok"])

    def test_overfilled_team_foreign_team_and_excess_extra_guests_are_flagged(self):
        for teams, limit in (([0]*5, 6), ([2, 0, 0, 1], 6), ([2, 2, 2, 0, 0, 0], 6),
                             ([2, 2, 0, 0], 5), ([2], 4)):
            with self.subTest(teams=teams):
                audit = lobby.inspect(snapshot(teams, limit))
                self.assertFalse(audit["teams_ok"])
                self.assertFalse(audit["ok"])

    def test_inconsistent_limits_are_reported_without_changing_them(self):
        for n, effective, maximum, allowed in ((6, 6, 5, 6), (1, 6, 5, 5), (2, 2, 6, 5),
                                               (1, 1, 6, 0), (5, 5, 0, 6), (2, 2, 7, 8)):
            with self.subTest(n=n, maximum=maximum, allowed=allowed):
                data = snapshot([2, 0, 0, 0, 0, 2][:n], maximum, allowed)
                data["effective_players"] = effective
                audit = lobby.inspect(data)
                self.assertFalse(audit["capacity_ok"])
                self.assertFalse(audit["ok"])
                self.assertEqual(audit["max_players"], maximum)
                self.assertIn("da verificare", lobby.summary(audit))

    def test_each_extra_damage_row_is_needed_before_extra_guests_arrive(self):
        expected = [(3, 1, False), (7, 1, True), (11, 2, False), (15, 2, True)]
        for maximum in (5, 6):
            for index, play, champion in expected:
                data = snapshot([0], maximum)
                data["damage_operators"][index] = 0
                audit = lobby.inspect(data)
                missing = [row for row in audit["damage_rows"] if not row["covers_extra"]]
                self.assertEqual(missing, [dict(index=index, playthrough=play, champion=champion,
                                                operator=0, covers_extra=False, value=1+index/32)])
                self.assertFalse(audit["damage_ok"])
                self.assertFalse(audit["ok"])
                self.assertIn(f"verificare {index}", lobby.summary(audit))
            self.assertFalse(lobby.inspect(snapshot([0], maximum, operators=(0,)*4))["damage_ok"])

    def test_legacy_snapshots_do_not_invent_limits_or_ignore_effective_players(self):
        data = snapshot([2, 0], operators=(0,)*4)
        del data["max_players"], data["max_players_allowed"]
        audit = lobby.inspect(data)
        self.assertIsNone(audit["capacity_ok"])
        self.assertTrue(audit["damage_ok"])
        self.assertIn("non rilevati", lobby.summary(audit))
        data["effective_players"] = 5
        self.assertFalse(lobby.inspect(data)["damage_ok"])

    def test_invalid_or_partial_fields_do_not_leak_into_a_report(self):
        data = snapshot([2, 0])
        for field in ("max_players", "max_players_allowed", "effective_players", "players", "host_slot"):
            for value in (True, None, -1, 2**31, 1.0, "private-name"):
                with self.subTest(field=field, value=value), self.assertRaises(lobby.PatchError):
                    lobby.inspect(dict(data, **{field: value}))
            with self.assertRaises(lobby.PatchError):
                lobby.inspect({k: v for k, v in data.items() if k != field})
        for field, value in (("host_slot", 2), ("players", 7), ("team_indices", [2, True]),
                             ("team_indices", [2]), ("team_indices", [0, 3]),
                             ("damage_rules", [1]*15), ("damage_operators", [0]*17)):
            with self.subTest(field=field), self.assertRaises(lobby.PatchError):
                lobby.inspect(dict(data, **{field: value}))

    def test_all_sixteen_rows_validated_even_for_an_empty_extra_seat(self):
        for i in range(16):
            for key, value in (("damage_rules", False), ("damage_rules", float("nan")),
                               ("damage_rules", 0), ("damage_rules", 10),
                               ("damage_operators", False), ("damage_operators", 5 if i%4 != 3 else 1)):
                data = snapshot([2])
                data[key][i] = value
                with self.subTest(i=i, key=key, value=value), self.assertRaises(lobby.PatchError):
                    lobby.inspect(data)


if __name__ == "__main__":
    unittest.main()
