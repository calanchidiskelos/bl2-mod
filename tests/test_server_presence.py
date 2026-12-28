"""Anonymous session snapshots from isolated lobby actors and temporary files."""
import json
import os
from pathlib import Path
import sys
import tempfile
from threading import Event
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"app"))
from ingame import server_mode as mode
import server_link as link
import test_fifth_lobby as lobby_scene


_PUBLIC = "Pubblica online"
_FRIENDS = "Solo amici online"
_MAX = 2**31-1
_FULL = (_MAX, 1, _MAX, _MAX, 1020, _MAX-1, 1020, _MAX-2, 1020, _MAX-3, 1020)
_EMPTY = (1, 1, 0) + (0,)*8


class PresenceTests(unittest.TestCase):
    def setUp(self):
        scene = self.scene = lobby_scene.SeparateHostTests()
        self.addCleanup(scene.doCleanups)
        scene.setUp()
        scene.enable(4)
        self.pc, self.world, self.game = scene.pc, scene.world, scene.game
        self.lobby = scene.lobby
        self.pc.IsLoadingMoviePlaying = self.pc.IsPaused = lambda: False
        self.refresh = self.pc.SetNeedsUpdateOnlineGameSettings
        self.refresh.reset_mock()
        self.game.ChangeTeam.reset_mock()
        self.host, *self.guests = scene.gri.PRIArray
        for i, player in enumerate(scene.gri.PRIArray):
            player.PlayerName = "private-name-"+str(i)
            player.UniqueId = 1234567890100+i
            player.Ping = (254, 1, 255, 0)[i]
        self.presence = mode.Presence()

    def read(self, now, network=_PUBLIC, zone="City_P", active=True):
        return self.presence.read(self.pc, zone, mode.lobby._members(self.pc), now,
                                  network, self.lobby if active else None)

    def leave(self, guest):
        self.scene.gri.PRIArray.remove(guest)
        self.game.NumPlayers -= 1
        guest.Team.Size -= 1

    def test_four_anonymous_slots_omit_host_and_preserve_position_across_roster_reorders(self):
        fourth = self.scene.member().PlayerReplicationInfo
        fourth.Ping = 32
        first = self.read(10)
        self.assertEqual(first, (1, 1, 0, 1, 4, 2, 1020, 3, 0, 4, 128))
        self.assertEqual(link.seats(first), first)
        self.scene.gri.PRIArray.reverse()
        fourth.Ping = 34
        self.assertEqual(self.read(11), first)
        self.assertEqual(self.read(12), first[:-1]+(136,))
        self.leave(self.guests[1])
        self.assertEqual(self.read(13)[3:], (1, 4, 0, 0, 3, 0, 4, 136))
        new = self.scene.member().PlayerReplicationInfo
        new.Ping = 32
        self.assertEqual(self.read(14)[3:], (1, 4, 5, 128, 3, 0, 4, 136))
        self.read(20)
        self.refresh.assert_not_called()  # full again

    def test_absent_ping_does_not_empty_a_seat_and_reuse_is_a_new_generation(self):
        guest = self.guests[0]
        for i, bad in enumerate((True, 0, -1, 256, 1.5, "name", None)):
            guest.Ping = bad
            self.assertEqual(self.read(i*2)[3:5], (1, 0))
        del guest.Ping
        self.assertEqual(self.read(14)[3:5], (1, 0))
        self.leave(guest)
        self.assertEqual(self.read(15)[3:5], (0, 0))
        replacement = self.scene.member().PlayerReplicationInfo
        replacement.addr = guest.addr
        replacement.Ping = 5
        self.assertEqual(self.read(16)[3:5], (4, 20))

    def test_rejected_rosters_do_not_count_as_departures(self):
        members = mode.lobby._members(self.pc)
        start = self.read(0)
        for invalid in ((), members[1:], members+(self.host,), members+(self.guests[0],),
                        members+(self.host, self.host)):
            self.assertIsNone(self.presence.read(self.pc, "City_P", invalid, 3, _PUBLIC, self.lobby))
        with patch.object(self.guests[0], "addr", 0):
            self.assertIsNone(self.presence.read(self.pc, "City_P", members, 4, _PUBLIC, self.lobby))
        with patch.object(self.world, "CommittedPersistentLevel", None):
            self.assertIsNone(self.read(5))
        self.assertEqual(self.read(20), start)
        self.refresh.assert_not_called()

    def test_loading_new_level_cancels_old_vacancies_and_rotates_seat_numbers(self):
        self.read(0)
        self.leave(self.guests[0])
        self.read(1)
        self.scene.level.addr += 1  # even a reload of the same zone is a boundary
        self.assertEqual(self.read(2), (2, 1, 0, 4, 1020, 5, 0, 0, 0, 0, 0))
        self.assertEqual(self.read(10, zone="Other_P")[:5], (3, 1, 0, 6, 1020))
        self.refresh.assert_not_called()

    def test_first_guest_and_further_joins_do_not_request_a_refresh(self):
        for guest in self.guests:
            self.leave(guest)
        self.assertEqual(self.read(0), _EMPTY)
        for i in range(4):
            self.scene.member()
            now = 10*i+1
            self.assertEqual(self.read(now)[3+2*i], i+1)
            self.assertEqual(self.read(now+8)[2], 0)
        self.refresh.assert_not_called()

    def test_lobby_validity_depends_on_capacity_host_and_guest_teams(self):
        for i, (obj, field, value) in enumerate((
                (self.game, "MaxPlayers", 4), (self.game, "MaxPlayersAllowed", 4),
                (self.host, "Team", self.scene.teams[0]), (self.guests[0], "Team", self.host.Team),
                (self.guests[0], "Team", None))):
            with self.subTest(field=field), patch.object(obj, field, value):
                self.assertEqual(self.read(2*i)[:3], (1, 0, 0))
        for guest in self.guests:
            self.leave(guest)
        self.assertEqual(self.read(12), _EMPTY)
        self.world.NetMode = 0
        self.assertEqual(self.read(20)[:3], (1, 0, 0))
        self.refresh.assert_not_called()

    def test_departures_coalesce_and_use_native_refresh_without_reassigning_seats_or_teams(self):
        baseline = vars(self.scene.settings).copy()
        self.read(0)
        self.read(10)
        self.leave(self.guests[1])
        self.read(11)
        self.leave(self.guests[2])
        self.read(14)
        self.read(17)
        self.refresh.assert_not_called()
        self.assertEqual(self.read(19, _FRIENDS)[2], 1)
        self.read(22)
        self.leave(self.guests[0])
        self.read(23)
        self.read(30)
        self.refresh.assert_called_once_with()
        self.assertEqual(self.read(50), (1, 1, 2) + (0,)*8)
        self.read(60)
        self.assertEqual(self.refresh.call_count, 2)
        self.assertEqual(vars(self.scene.settings), baseline)
        self.game.ChangeTeam.assert_not_called()
        self.assertEqual((self.game.MaxPlayers, self.game.MaxPlayersAllowed), (5, 5))

    def test_refresh_needs_verified_online_mode_active_controller_and_an_unexpired_departure(self):
        self.read(0)
        self.leave(self.guests[0])
        self.read(1)
        for i, network in enumerate(("", "LAN", "Privata")):
            self.assertEqual(self.read(6+2*i, network)[2], 0)
        self.read(13, active=False)
        with patch.object(self.game, "MaxPlayers", 4):
            self.read(20)
        self.read(47)
        self.refresh.assert_not_called()

    def test_native_failure_never_claims_success_or_retries_on_every_tick(self):
        self.read(0)
        self.leave(self.guests[0])
        self.read(1)
        self.refresh.side_effect = RuntimeError("private")
        for now in (6, 12, 40, 50):
            self.assertEqual(self.read(now)[2], 0)
        self.refresh.assert_called_once_with()

    def test_refresh_revalidates_runtime_settings_roster_and_session_before_calling_bl2(self):
        members = mode.lobby._members(self.pc)
        for obj, name, value in (
                (self.lobby, "separate_host", False), (self.lobby, "closing", True),
                (self.lobby, "changes", ()), (self.lobby, "identity", None),
                (self.world, "NetMode", 0), (self.world, "PreparingLevelNames", ["Other_P"]),
                (self.game, "NumPlayers", 3), (self.game, "TravelCountdownTime", 1),
                (self.game, "TravelPostCountdownTime", 1), (self.game, "MaxPlayers", 4),
                (self.pc, "bReturningToMenu", True), (self.pc, "IsPaused", lambda: True),
                (self.pc, "IsLoadingMoviePlaying", lambda: True), (self.host, "bGFxMenuOpen", True),
                (self.host, "Team", self.scene.teams[0]), (self.guests[1], "Team", self.host.Team),
                (self.guests[0], "bIsSaving", True), (self.scene.settings, "NumPrivateConnections", 4),
                (self.scene.settings, "addr", 999999), (self.world, "addr", 888888),
                (self.scene.gri, "PRIArray", members[::-1])):
            with self.subTest(field=name), patch.object(obj, name, value):
                self.assertFalse(self.lobby.refresh_vacancies(self.pc, members))
        self.refresh.assert_not_called()
        self.assertTrue(self.lobby.refresh_vacancies(self.pc, members))
        self.refresh.assert_called_once_with()

    def test_session_withholds_presence_during_saves_travel_and_roster_disagreement(self):
        client = Mock(network="", presence=None)
        client.connected.return_value = True
        game = mode.Session(Mock(lobby=self.lobby), Mock(), client)
        game.started = game.attempted = True
        game.todo = []
        client.expected.return_value = game.paired = game.expected = "b"*64
        game.last = Mock(farm_warning="")
        clock = self.enterContext(patch.object(mode, "monotonic", return_value=100.))
        self.enterContext(patch.object(mode.server_frontend, "character", return_value=game.expected))
        self.enterContext(patch.object(mode.server_frontend, "live_mode", return_value=_PUBLIC))
        for obj, name, value in (
                (self.game, "NumPlayers", 3), (self.game, "TravelCountdownTime", 1),
                (self.game, "TravelPostCountdownTime", 1), (self.guests[1], "bIsSaving", True),
                (self.world, "PreparingLevelNames", ["Other_P"]), (self.world, "CommittedPersistentLevel", None)):
            with self.subTest(field=name):
                clock.return_value += 3
                self.assertTrue(game.tick(lambda:self.pc, True))
                self.assertEqual(client.presence, (1, 1, 0, 1, 4, 2, 1020, 3, 0, 0, 0))
                with patch.object(obj, name, value):
                    clock.return_value += 3
                    self.assertTrue(game.tick(lambda:self.pc, True))
                    self.assertIsNone(client.presence)
        self.refresh.assert_not_called()


class SeatSchemaTests(unittest.TestCase):
    def test_bounds_empty_seats_and_duplicate_guest_tags(self):
        for packet in (_EMPTY, list(_FULL), (1, 0, 0, 1, 0, 0, 0, 3, 12, 0, 0)):
            self.assertEqual(link.seats(packet), tuple(packet))
        for packet in (None, b"12345678901", {}, _FULL[:-1], (*_FULL, 0)):
            self.assertIsNone(link.seats(packet))
        for position, value in ((0, 0), (0, -1), (1, 2), (1, True), (2, 2**31), (2, 1.0),
                                (3, 0), (3, "private"), (4, 1024), (6, 3), (7, _MAX), (10, False)):
            with self.subTest(index=position, value=value):
                invalid = list(_FULL)
                invalid[position] = value
                self.assertIsNone(link.seats(invalid))


@unittest.skipUnless(os.name=="nt", "Requires local Windows events.")
class HeartbeatTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.enterContext(patch.dict(os.environ, LOCALAPPDATA=str(root)))
        self.clock = self.enterContext(patch.object(link, "monotonic", return_value=200.))
        self.control = link.Control()
        self.addCleanup(self.control.end)
        self.control.start(os.getpid())
        self.client = link.Client(self.control.folder)
        self.assertTrue(self.client.connected())
        self.state = self.control.folder / "state.json"

    def test_background_writer_publishes_the_seats_of_the_queued_snapshot(self):
        writer = link.Client(self.control.folder, background=True)
        self.assertTrue(writer.connected())
        started, release, done = Event(), Event(), Event()
        put = link._put
        def delayed(folder, name, **values):
            started.set()
            if not release.wait(4):
                raise TimeoutError
            put(folder, name, **values)
            done.set()
        with patch.object(link, "_put", side_effect=delayed):
            writer.presence = _FULL
            writer.publish("Online")
            thread = writer._writer
            try:
                self.assertTrue(started.wait(2))
                writer.presence = _EMPTY
                release.set()
                self.assertTrue(done.wait(3))
            finally:
                release.set()
                writer.close()
                thread.join(3)
        self.assertFalse(thread.is_alive())
        self.assertEqual(self.control.status(), "Online")
        self.assertEqual(self.control.presence, (200., _FULL))

    def test_seats_use_original_heartbeat_stamp_and_expire_without_replaying_guest_data(self):
        self.client.presence = _FULL
        self.client.publish("Online")
        self.assertEqual(self.control.status(), "Online")
        self.assertEqual(self.control.presence, (200., _FULL))
        self.assertIsNone(self.control.metrics)
        self.clock.return_value = 202.
        self.client.presence = _EMPTY
        self.client.publish("Online")
        self.control.status()
        self.assertEqual(self.control.presence, (200., _FULL))
        self.clock.return_value = 203.
        self.client.publish("Online")
        self.control.status()
        self.assertEqual(self.control.presence, (203., _EMPTY))
        for now in (211., 202.):
            self.clock.return_value = now
            self.control.status()
            self.assertIsNone(self.control.presence)
        self.clock.return_value = 204.
        self.control.status()
        self.assertEqual(self.control.presence, (203., _EMPTY))
        self.control.end()
        self.assertIsNone(self.control.presence)
        self.control.start(os.getpid())
        self.control.status()
        self.assertIsNone(self.control.presence)

    def test_missing_or_malformed_seats_never_override_the_status_or_metrics(self):
        self.client.metrics = {"players": 1}
        for i, value in enumerate((_EMPTY, None, {"name": "private"}, [1]*11, "private")):
            self.clock.return_value += 3.
            self.client.presence = value
            self.client.publish("Online")
            self.assertEqual(self.control.status(), "Online")
            self.assertEqual(self.control.metrics, self.client.metrics)
            self.assertEqual(self.control.presence, (self.clock.return_value, _EMPTY) if i==0 else None)
            self.assertEqual("seats" in json.loads(self.state.read_bytes()), i==0)
            self.assertNotIn(b"private", self.state.read_bytes())
        link._put(self.control.folder, "state.json", token=self.control.token, time=self.clock.return_value,
                  message="Online", seats=[1]*11)
        self.assertEqual(self.control.status(), "Online")
        self.assertIsNone(self.control.presence)

    def test_maximal_seats_multibyte_message_and_counter_vector_stay_within_existing_limit(self):
        self.clock.return_value = 10000000.12345679
        self.client.presence = _FULL
        self.client.network = _FRIENDS
        self.client.metrics = dict(stats=dict.fromkeys(link.STAT_FIELDS, _MAX), padding="x"*1500,
                                   dens=[65535]*7+[1])
        message, candidate = "\U0001f642"*360, "b"*64
        self.client.publish(message, candidate)
        blob = self.state.read_bytes()
        self.assertLessEqual(len(blob), 4096)
        self.assertIn("stats_v1", json.loads(blob)["metrics"])
        self.assertEqual(self.control.status(), message)
        self.assertEqual(self.control.metrics, self.client.metrics)
        self.assertEqual(self.control.network, _FRIENDS)
        self.assertEqual(self.control.selection(), candidate)
        self.assertEqual(self.control.presence, (self.clock.return_value, _FULL))
        self.clock.return_value += 3
        self.client.metrics = dict(padding="x"*2650)
        self.client.publish(message, candidate)
        self.assertLessEqual(len(self.state.read_bytes()), 4096)
        self.assertEqual(self.control.status(), message)
        self.assertIsNone(self.control.metrics)
        self.assertEqual(self.control.presence, (self.clock.return_value, _FULL))
