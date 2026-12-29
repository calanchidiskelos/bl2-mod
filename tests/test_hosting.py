"""Synthetic listen-server lifecycle, SDK handoff and F8 routes."""
from contextlib import nullcontext
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import get_ident
from time import monotonic,sleep
from unittest.mock import Mock,patch
import unittest
from zipfile import ZipFile

import test_fifth_lobby as seats
import test_ingame_menu as menus
import test_ingame_runtime as workers
from test_shared_host import Session
from ingame import hosting
from deathtrap import PatchError


class HostIdentityTests(unittest.TestCase):
    def setUp(self):
        self.s = Session()
        self.data = {"folder":"fixture","pid":self.s.pid,"role":"host"}
        self.enterContext(patch.object(hosting.live,"_session",return_value=nullcontext(self.s)))
        self.copy = self.enterContext(patch.object(hosting.engine,"_backup",return_value="backup"))
        self.clock = self.enterContext(patch.object(hosting,"monotonic",return_value=42.))
        self.core = Mock(gate_active=False)

    def test_role_driver_level_and_pawn_may_change_in_same_session(self):
        host = hosting.Hosting.begin(self.data,self.core)
        self.assertTrue(host.verify(self.data))
        self.s.memory[self.s.gri+0x1C8] = 1
        self.assertTrue(host.verify(dict(self.data,role="solo")))
        self.assertIn("attesa",host.note)
        self.s.memory[self.s.gri+0x1C8] = 2
        self.s.memory[self.s.world+0x420] = self.s.add("Level","New_P.TheWorld.PersistentLevel")
        self.s.drive()
        self.assertTrue(host.verify(self.data))
        self.assertFalse(self.s.writes)

    def test_loading_is_bounded_even_if_controller_survives(self):
        host = hosting.Hosting.begin(self.data,self.core)
        with patch.dict(self.s.memory,{self.s.world+0x418:1}):
            self.assertFalse(host.verify(self.data))
            self.assertFalse(host.verify(dict(self.data,role="waiting")))
            self.clock.return_value += 61.
            with self.assertRaises(PatchError):
                host.verify(self.data)
        self.assertFalse(self.s.writes)

    def test_loading_at_activation_changed_session_and_client_are_rejected(self):
        with patch.dict(self.s.memory,{self.s.world+0x418:1}),self.assertRaises(PatchError):
            hosting.Hosting.begin(self.data,self.core)
        self.copy.assert_not_called()
        host = hosting.Hosting.begin(self.data,self.core)
        for data in (dict(self.data,pid=777),dict(self.data,role="guest")):
            with self.assertRaises(PatchError):
                host.verify(data)
        with patch.dict(self.s.memory,{self.s.world+0x370:3}),self.assertRaises(PatchError):
            host.verify(self.data)
        with patch.dict(self.s.memory,{self.s.world+0x420:self.s.add("Level","MenuMap.TheWorld.PersistentLevel")}),self.assertRaises(PatchError):
            host.verify(self.data)
        self.assertFalse(self.s.writes)

    def test_day_long_session_still_checks_every_quarter_hour_and_retries(self):
        host = hosting.Hosting.begin(self.data,self.core)
        self.assertFalse(host.backup())
        self.copy.side_effect = (f"Backup creato e verificato · Save0001-{n:020x}.zip" for n in range(96))
        for _ in range(96):
            self.clock.return_value += 899.
            self.assertFalse(host.backup())
            self.clock.return_value += 1.
            self.assertEqual(host.backup(),hosting.BACKUP_VERIFIED)
            self.assertLessEqual(len(host._recent),hosting._RECENT_LABELS)
        self.assertEqual(self.copy.call_count,97)
        self.clock.return_value += 900.
        self.copy.side_effect = ValueError("private path")
        self.assertEqual(host.backup(),hosting.BACKUP_FAILED)
        self.clock.return_value += 59.
        self.assertFalse(host.backup())
        self.copy.side_effect = None
        self.copy.return_value = "Backup già presente e verificato · "+host._recent[-1]
        self.clock.return_value += 1.
        self.assertEqual(host.backup(),hosting.BACKUP_VERIFIED)
        self.assertNotIn(hosting.BACKUP_FAILURE,host.note)
        self.assertEqual(self.copy.call_count,99)

    def test_archives_outlive_notification_history_and_are_reused(self):
        base = Path(self.enterContext(TemporaryDirectory())).resolve()
        saves = base/"WillowGame"/"SaveData"
        saves.mkdir(parents=True)
        main = saves/"Save0001.sav"
        main.write_bytes(b"initial")
        backup = hosting.engine.save_backup
        self.enterContext(patch.object(backup.map_bl2,"_directory",return_value=saves.parent/"Logs"))
        self.enterContext(patch.dict(os.environ,LOCALAPPDATA=str(base)))
        self.copy.side_effect = lambda:backup.snapshot(all_characters=True)
        host = hosting.Hosting.begin(self.data,self.core)
        folder = base/"BL2 Mod"/"Backup"/"Salvataggi"
        initial, = folder.glob("*.zip")
        before = initial.read_bytes()
        for n in range(10):
            main.write_bytes(bytes([n]))
            self.clock.return_value += 900.
            self.assertEqual(host.backup(),hosting.BACKUP_VERIFIED)
        self.assertNotIn(initial.name,host._recent)
        main.write_bytes(b"initial")
        self.clock.return_value += 900.
        host.backup()
        self.assertEqual(initial.read_bytes(),before)
        self.assertEqual(len(list(folder.glob("*.zip"))),11)
        with ZipFile(folder/host._recent[-1]) as archive:
            self.assertEqual(archive.read(main.name),b"initial")

    def test_idle_host_reuses_verified_copies_without_repeating_messages(self):
        first = "Save0001-1234567890abcdef1234.zip"
        self.copy.return_value = "Backup creato e verificato · "+first
        host = hosting.Hosting.begin(self.data,self.core)
        self.copy.return_value = "Backup già presente e verificato · "+first
        for _ in range(12):
            self.clock.return_value += 900.
            self.assertFalse(host.backup())
            self.assertFalse(host.backup())
        self.assertEqual(self.copy.call_count,13)
        self.assertEqual(len(host._recent),1)
        self.clock.return_value += 900.
        self.copy.return_value = "Backup creato e verificato · Save0001-ffffffffffffffffffff.zip"
        self.assertIn("verificato",host.backup())
        self.clock.return_value += 900.
        self.copy.return_value = "Backup già presente e verificato · "+first
        self.assertFalse(host.backup())
        self.assertEqual(len(host._recent),2)

    def test_periodic_failure_waits_one_minute_and_reverification_clears_warning(self):
        host = hosting.Hosting.begin(self.data,self.core)
        self.clock.return_value += 900.
        self.copy.side_effect = [OSError("private path"),ValueError("private path"),"backup","backup"]
        for _ in range(2):
            self.assertEqual(host.backup(),hosting.BACKUP_FAILED)
            self.assertEqual(len(host._recent),1)
            self.assertTrue(host.verify(self.data))
            self.assertIn(hosting.BACKUP_FAILED,host.note)
            self.assertNotIn("private",host.note)
            self.clock.return_value += 59.
            self.assertFalse(host.backup())
            self.clock.return_value += 1.
        self.assertEqual(host.backup(),hosting.BACKUP_VERIFIED)
        self.assertNotIn(hosting.BACKUP_FAILURE,host.note)
        self.assertEqual(len(host._recent),1)
        self.clock.return_value += 899.
        self.assertFalse(host.backup())
        self.assertEqual(self.copy.call_count,4)
        self.clock.return_value += 1.
        self.assertFalse(host.backup())
        self.assertEqual(self.copy.call_count,5)


class HostWorkerTests(unittest.TestCase):
    member = seats.LobbyTests.member
    change_team = seats.LobbyTests.change_team
    create_team = seats.LobbyTests.create_team
    send = workers.RuntimeTest.send
    wait = workers.RuntimeTest.wait
    host = workers.RuntimeTest.host

    def setUp(self):
        workers.RuntimeTest.setUp(self)
        self.identity = self.enterContext(patch.object(hosting,"_identity",return_value=((3,4,5),True)))

    def monitor(self):
        # A status request wakes the worker without calling engine APIs on this thread.
        self.app._next_tick = 0.
        self.send("status")
        self.send("status")
        return self.send("status")

    def test_solo_group_empty_rejoin_gate_only(self):
        first = self.send("hosting",True)
        self.assertTrue(first.ok and first.hosting)
        self.assertFalse(first.gate or first.farm or first.exit_key or first.missions)
        self.host()
        group = self.monitor()
        self.assertTrue(group.hosting and group.gate)
        self.send("exit_key",True)
        self.info.return_value = ("solo","Axton")
        empty = self.monitor()
        self.assertTrue(empty.hosting)
        self.assertFalse(empty.gate)
        self.assertFalse(self.app._can_travel())
        self.host()
        again = self.monitor()
        self.assertTrue(again.gate and again.hosting and again.exit_key)
        self.backup.assert_called_once()
        last = self.send("hosting",False)
        self.assertFalse(last.hosting or last.gate)
        self.assertTrue(last.exit_key)
        self.assertEqual(self.core.changes,[("gate",True),("gate",False)]*2)
        self.travel.assert_not_called()
        self.ghost.assert_not_called()

    def test_verified_map_load_suspends_engine_poll_and_then_resumes(self):
        self.send("hosting",True)
        self.send("farm",workers.rt.engine.FarmSettings())
        self.core.collection_identity = (100,110,120,130)
        self.identity.return_value = ((3,4,5),False)
        with patch.object(self.core,"poll",wraps=self.core.poll) as poll:
            loading = self.monitor()
            self.assertTrue(loading.hosting and loading.farm)
            self.assertIsNone(self.app._collect_for)
            poll.assert_not_called()
            self.identity.return_value = ((3,4,5),True)
            ready = self.monitor()
            self.assertTrue(ready.hosting and ready.farm)
            self.assertEqual(self.app._collect_for,self.core.collection_identity)
            poll.assert_called()

    def test_refused_gathering_after_join_does_not_stop_farm_or_retry_every_tick(self):
        self.send("hosting",True)
        self.send("farm",workers.rt.engine.FarmSettings())
        self.host()
        with patch.object(self.core,"gate",return_value=self.core.report(
                "Attendi il caricamento prima di attivare il raduno.")) as gate:
            for _ in range(2):
                result = self.monitor()
                self.assertTrue(result.hosting and result.farm and not result.gate)
                self.assertFalse(self.core.stopped.is_set())
            gate.assert_called_once()
        self.app._next_gate = 0.
        self.assertTrue(self.monitor().gate)

    def test_uncertain_gate_restore_is_never_an_ordinary_refusal(self):
        self.send("hosting",True)
        self.host()
        with patch.object(self.core,"gate",return_value=self.core.report(
                "Ripristino di Raduno con un giocatore non confermato.")):
            self.assertFalse(self.monitor().hosting)
            self.assertTrue(self.core.stopped.is_set())

    def test_switch_preserves_a_manual_gate_and_manual_off_disarms(self):
        self.host()
        self.assertTrue(self.send("gate",True).gate)
        self.assertTrue(self.send("hosting",True).hosting)
        self.assertTrue(self.send("hosting",False).gate)
        self.assertTrue(self.send("hosting",True).hosting)
        self.assertFalse(self.send("gate",False).hosting)
        self.assertFalse(self.monitor().gate)
        self.assertEqual(self.core.changes,[("gate",True),("gate",False)])

    def test_new_identity_or_guest_cannot_inherit_authority(self):
        self.host()
        self.assertTrue(self.send("hosting",True).hosting)
        self.identity.return_value = ((10,11,12),True)
        changed = self.send("status")
        self.assertFalse(changed.hosting or changed.gate)
        self.assertFalse(self.monitor().hosting)
        self.info.return_value = ("guest","Maya")
        self.assertFalse(self.send("hosting",True).ok)
        self.assertFalse(self.send("fifth",True).ok)
        self.assertEqual(self.core.changes,[("gate",True),("gate",False)])

    def test_backup_failure_precedes_changes(self):
        self.host()
        self.backup.side_effect = ValueError("private path")
        for action in ("hosting","fifth"):
            result = self.send(action,True)
            self.assertFalse(result.ok or result.gate or result.hosting or result.fifth)
            self.assertNotIn("private",result.message)
        self.assertIsNone(self.app._seat)
        self.assertEqual(self.core.changes,[])

    def test_periodic_failure_stays_in_f8_through_loading_until_the_next_good_copy(self):
        self.assertTrue(self.send("hosting",True).hosting)
        self.backup.side_effect = OSError("private path")
        self.app._hosting.next_backup = 0.
        self.assertIn(hosting.BACKUP_FAILED,self.monitor().hosting_note)
        self.identity.return_value = ((3,4,5),False)
        self.app._hosting.next_backup = 0.
        self.assertIn(hosting.BACKUP_FAILED,self.monitor().hosting_note)
        self.assertEqual(self.backup.call_count,2)
        self.identity.return_value = ((3,4,5),True)
        self.backup.side_effect = None
        self.assertNotIn(hosting.BACKUP_FAILED,self.monitor().hosting_note)
        self.assertEqual(self.backup.call_count,3)

    def test_stop_disarms_and_never_arms_on_a_new_session(self):
        self.host()
        self.send("hosting",True)
        self.send("exit_key",True)
        self.send("stop")
        stopped = self.monitor()
        self.assertFalse(stopped.hosting or stopped.exit_key or stopped.gate)
        self.assertEqual(self.core.changes,[("gate",True)])

    def test_native_guest_acceleration_requires_the_host_switch(self):
        self.host()
        self.app._fast_travel = Mock()
        player = Mock()
        for active in (False,True,False):
            self.send("exit_key",active)
            self.app.service_travel(player)
            self.app._fast_travel.update.assert_called_with(player,team=active)

    def test_game_thread_only_fifth_slot_and_stop_waits_if_occupied(self):
        seats.LobbyTests.setUp(self)
        self.app.lobby = self.lobby
        self.identity.return_value = (self.key+(self.pc.PlayerReplicationInfo.addr,),True)
        self.host()
        visitor = []
        def request(action,value=None):
            self.assertTrue(self.app.request(action,value))
            end = monotonic()+1.
            while self.app._seat is None and monotonic()<end:
                sleep(.002)
            self.assertIsNotNone(self.app._seat)
            self.app.service_lobby(lambda:visitor.append(get_ident()) or self.pc)
            return self.wait(action)
        self.assertTrue(request("fifth",True).fifth)
        fifth = self.member()
        result = request("stop")
        self.assertTrue(result.fifth)
        self.assertIn("occupato",result.message)
        self.gri.PRIArray.remove(fifth.PlayerReplicationInfo)
        self.game.NumPlayers = 4
        self.clock.return_value += 2.
        self.assertIn("OFF",self.app.service_lobby(lambda:self.pc))
        self.assertFalse(self.send("status").fifth)
        self.assertEqual(visitor,[get_ident(),get_ident()])
        self.backup.assert_called_once()

    def test_only_monitored_fifth_seat_separates_the_permanent_host(self):
        stamp = (11,12,13,14,15,16)
        self.identity.return_value = (stamp,True)
        self.assertTrue(self.send("hosting",True).hosting)
        with patch.object(self.app,"_seat_request",return_value="OK") as request:
            self.assertTrue(self.app.request("fifth",True,server_session=stamp[:4]))
            self.assertTrue(self.wait("fifth").ok)
            self.assertTrue(request.call_args.kwargs["separate_host"])
            self.assertTrue(self.send("fifth",True).ok)
            self.assertFalse(request.call_args.kwargs["separate_host"])

    def test_monitor_job_reaches_game_thread_separates_host_and_allows_four_guests(self):
        # Use the real queue, _ServerJob, _SeatRequest, Lobby and startup order.
        from ingame import server_mode
        scene = seats.SeparateHostTests()
        self.addCleanup(scene.doCleanups)
        scene.setUp()
        scene.others = []
        scene.gri.PRIArray = scene.gri.PRIArray[:1]
        scene.game.NumPlayers = scene.teams[0].Size = 1
        stamp = scene.key+(scene.pc.PlayerReplicationInfo.addr,)
        self.identity.return_value = (stamp+(7,8),True)
        self.app.lobby = scene.lobby
        self.app.chat_filter_available = True
        for action,(_,value) in server_mode._PLAN.items():
            self.assertTrue(self.app.request(action,value,server_session=stamp))
            if action=="fifth":
                break
            self.assertTrue(self.wait(action).ok)
        deadline = monotonic()+1.
        while self.app._seat is None and monotonic()<deadline:
            sleep(.002)
        self.assertIsNotNone(self.app._seat)
        self.assertTrue(self.app._seat.separate_host)
        note = self.app.service_lobby(lambda:scene.pc)
        result = self.wait("fifth")
        self.assertTrue(result.ok and result.hosting and result.fifth)
        self.assertEqual(note,result.message)
        scene.assert_limit(5)
        scene.game.ChangeTeam.assert_called_once_with(scene.pc,2,True)
        self.host()
        for team in (0,0,0,0):
            scene.join_guest(team)
        self.assertEqual([t.Size for t in scene.teams],[4,0,1])
        self.assertEqual(scene.game.NumPlayers,5)
        self.assertTrue(self.send("status").fifth)

    def test_monitor_seat_without_verified_permanent_host_never_opens_manual_lobby(self):
        stamp = (11,12,13,14,15,16)
        self.identity.return_value = (stamp,True)
        with patch.object(self.app,"_seat_request",return_value="OK") as request:
            self.assertTrue(self.app.request("fifth",True,server_session=stamp[:4]))
            self.assertFalse(self.wait("fifth").ok)
            request.assert_not_called()

    def test_change_during_backup_discards_activation_before_handoff(self):
        self.host()
        self.identity.side_effect = [((3,4,5,6),True),((3,7,8,9),True)]
        result = self.send("fifth",True)
        self.assertFalse(result.ok or result.fifth)
        self.assertIsNone(self.app._seat)
        self.backup.assert_called_once()


class MenuTests(unittest.TestCase):
    setUp = menus.NativeMenuTests.setUp
    start = menus.NativeMenuTests.start
    answer = menus.NativeMenuTests.answer
    display = menus.NativeMenuTests.display
    click = menus.NativeMenuTests.click

    def test_independent_toggles_and_return_to_coop(self):
        for role in ("solo","host"):
            self.start(role)
            self.m.select(4)
            self.m.select(3)
            self.m.select(0)
            self.request.assert_called_once_with("hosting",True)
            current = self.answer("hosting",role,hosting=True)
            self.assertIn("ON",current.buttons[0])
            self.assertIn("OFF",current.buttons[1])
            self.m.select(1)
            self.request.assert_called_with("fifth",True)
            page = self.answer("fifth",role,hosting=True,fifth=True,fifth_note="Limite locale 5")
            self.assertIn("Limite locale 5",page.message)
            self.assertIn("ON",page.buttons[1])
            self.m.select(1)
            self.request.assert_called_with("fifth",False)
            self.answer("fifth",role,hosting=True)
            self.request.reset_mock()
