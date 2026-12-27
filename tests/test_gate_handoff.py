"""Synthetic Bandit Slaughter entry and game-thread handoff. No BL2 or SDK."""
from threading import get_ident
from time import monotonic
import unittest
from unittest.mock import Mock, patch

# Borrow only setup and request helpers, without discovering the original tests twice.
import test_party_gate as hosts
import test_ingame_runtime as workers

gate = hosts.gate
rt = workers.rt


def bandit_arena(s):
    """A failed gathering check while the local pawn is still inside the trigger."""
    level = s.add("Level", "BanditSlaughter_P.TheWorld.PersistentLevel")
    layer = s.add("Level", "BanditSlaughter_Combat.TheWorld:PersistentLevel")
    node = s.node(gate.BANDIT_GATE)
    region = s.paths[gate._GATES[gate.BANDIT_GATE][3]]
    s.flags.append(node + 0xBC)
    s.memory.update({s.world+0x420: level, s.stream+0x44: layer,
                     node+0x84: 3, node+0xBC: 0x81})
    for owner, other, ptr in ((region, s.pawn, 0x1A000), (s.pawn, region, 0x1B000)):
        s.memory.update({owner+0xF0: ptr, owner+0xF4: 1, owner+0xF8: 1, ptr: other})
    return (s.world, s.gri, s.pc, s.pri), level, s.pawn, node, region, 3, gate.BANDIT_GATE, True


class BanditEntryTests(unittest.TestCase):
    def setUp(self):
        hosts.HostTests.setUp(self)
        self.addCleanup(self.mod.stop)
        self.entry = bandit_arena(self.s)
        _, self.level, self.pawn, self.node, self.region, *_ = self.entry
        self.flag = self.node + 0xBC

    def test_manual_start_captures_only_the_failed_presence_check(self):
        self.assertIsNone(self.mod.arena_entry)
        self.mod.start(self.steam)
        self.assertTrue(self.mod.active)
        self.assertEqual(self.mod.arena_entry, self.entry)
        self.assertEqual(self.s.writes, [(self.flag, 0x80)])
        self.mod.tick(self.steam)
        self.assertIsNone(self.mod.arena_entry)
        self.mod.start(self.steam)
        self.assertIsNone(self.mod.arena_entry)
        self.mod.stop()
        self.assertIsNone(self.mod.arena_entry)
        self.assertEqual(self.s.writes, [(self.flag, 0x80), (self.flag, 0x81)])

    def test_stop_discards_snapshot_and_new_manual_activation_can_capture_again(self):
        self.mod.start(self.steam)
        self.assertEqual(self.mod.arena_entry, self.entry)
        self.mod.stop()
        self.assertIsNone(self.mod.arena_entry)
        self.mod.tick(self.steam)
        self.assertIsNone(self.mod.arena_entry)
        self.mod.start(self.steam)
        self.assertEqual(self.mod.arena_entry, self.entry)

    def test_explicit_off_after_verified_restore_only(self):
        self.mod.start(self.steam)
        self.s.memory[self.flag] |= 2
        self.assertEqual(self.mod.stop(manual=True),gate._OFF)
        self.assertFalse(self.mod.active)
        self.assertEqual(self.mod.arena_entry,(*self.entry[:-1],False))
        self.assertEqual(self.s.writes,[(self.flag,0x80),(self.flag,0x83)])
        self.mod.stop(manual=True)
        self.assertIsNone(self.mod.arena_entry)

    def test_automatic_stop_negative_check_host_change_and_failed_restore_skip_recheck(self):
        for case in ("stop","negative","guest","failed","already restored"):
            with self.subTest(case=case),patch.dict(self.s.memory),patch.object(self.s,"reject",None):
                self.mod.start(self.steam)
                if case!="negative":
                    self.s.memory[self.flag] |= 2
                if case=="guest":
                    self.s.memory[self.s.world+0x370] = 3
                elif case=="failed":
                    self.s.reject = self.flag
                elif case=="already restored":
                    self.s.memory[self.flag] |= 1
                status = self.mod.stop(manual=case!="stop")
                self.assertEqual(status,gate._INCOMPLETE if case=="failed" else gate._OFF)
                self.assertIsNone(self.mod.arena_entry)

    def test_pandora_park_episode_ten_direct_touch(self):
        s = self.s
        path = "PandoraPark_Dynamic.TheWorld:PersistentLevel.Main_Sequence.Episode10.SeqAct_IsInVolume_0"
        level = s.add("Level","PandoraPark_P.TheWorld.PersistentLevel")
        layer = s.add("Level","PandoraPark_Dynamic.TheWorld:PersistentLevel")
        node = s.node(path)
        region = s.paths[gate._GATES[path][3]]
        s.flags.append(node+0xBC)
        s.memory.update({s.world+0x420:level,s.stream+0x44:layer,node+0x84:5,node+0xBC:1,
                         region+0xF0:0x1A000,region+0xF4:1,region+0xF8:1,0x1B000:region})
        self.mod.start(self.steam)
        self.assertEqual(self.mod.arena_entry,(self.entry[0],level,s.pawn,node,region,5,path,True))
        s.memory[node+0xBC] |= 2
        self.mod.stop(manual=True)
        self.assertEqual(self.mod.arena_entry,(self.entry[0],level,s.pawn,node,region,5,path,False))

    def test_on_and_off_handoff_with_one_to_three_teammates(self):
        s = self.s
        for size in (2,3,4):
            with self.subTest(players=size):
                if size>2:
                    pri = s.add("WillowPlayerReplicationInfo")
                    s.memory[0x12000+4*(size-1)] = pri
                    s.memory[pri+0xE0] = s.world
                s.memory[s.gri+0x1C8] = size
                s.memory[self.flag] = 0x81
                self.mod.start(self.steam)
                self.assertEqual(self.mod.arena_entry,self.entry)
                s.memory[self.flag] |= 2
                self.assertEqual(self.mod.stop(manual=True),gate._OFF)
                self.assertEqual(self.mod.arena_entry,(*self.entry[:-1],False))
                self.assertEqual(s.memory[self.flag],0x83)

    def guest_inside(self):
        s = self.s
        controller = s.add("WillowPlayerController")
        pawn = s.add("WillowPlayerPawn")
        s.memory.update({self.pawn+0xF4:0,0x1A000:pawn,s.guest+0xA4:controller,
                         controller+0x190:pawn,controller+0x194:s.guest,controller+0xE0:s.world,
                         pawn+0x1B0:controller,pawn+0x3EC:s.guest,pawn+0xE0:s.world,
                         pawn+0xF0:0x1C000,pawn+0xF4:1,pawn+0xF8:1,0x1C000:self.region})
        return s.guest,controller,pawn

    def test_guest_requires_explicit_opt_in_and_does_not_replace_host_identity(self):
        guest = self.guest_inside()
        self.mod.start(self.steam)
        self.assertIsNone(self.mod.arena_entry)
        self.s.memory[self.flag] |= 2
        self.mod.stop(manual=True)
        self.assertIsNone(self.mod.arena_entry)
        self.s.memory[self.flag] = 0x81
        self.mod.start(self.steam,allow_guest=True)
        self.assertEqual(self.mod.arena_entry,(*self.entry,guest))
        ticket = rt.arena_gather.Ticket(*self.mod.arena_entry)
        self.assertEqual(ticket.pawn,self.pawn)
        self.assertEqual(ticket.guest,guest)
        self.mod.tick(self.steam)
        self.assertIsNone(self.mod.arena_entry)
        self.s.memory[self.flag] |= 2
        self.assertEqual(self.mod.stop(manual=True,allow_guest=True),gate._OFF)
        self.assertEqual(self.mod.arena_entry,(*self.entry[:-1],False,guest))
        self.assertEqual(self.s.writes,[(self.flag,0x80),(self.flag,0x83)]*2)

    def test_guest_snapshot_requires_live_owner_pawn_and_reciprocal_touch(self):
        s = self.s
        pri,controller,pawn = self.guest_inside()
        for field,value in ((pri+0xA4,0),(controller+0x194,s.pri),(controller+0xB8,0x10),
                            (controller+0xE0,0),(controller+0x190,0),(pawn+0x1B0,s.pc),
                            (pawn+0x3EC,s.pri),(pawn+0xB8,0x10),(pawn+0xE0,0),
                            (pawn+0xF4,0),(self.region+0xF4,0)):
            with self.subTest(field=field),patch.dict(s.memory,{field:value}):
                self.mod.start(self.steam,allow_guest=True)
                self.assertTrue(self.mod.active)
                self.assertIsNone(self.mod.arena_entry)
                self.mod.stop()

    def test_wrong_map_unattempted_passed_or_outside_never_request_recheck(self):
        s = self.s
        for label, change in (
                ("other persistent map", {s.world+0x420: s.level}),
                ("never activated", {self.node+0x84: 0}),
                ("already passed", {self.flag: 0x83}),
                ("native single player", {self.flag: 0x80}),
                ("only volume sees player", {self.pawn+0xF4: 0}),
                ("only pawn sees volume", {self.region+0xF4: 0}),
                ("another actor in volume", {0x1A000: s.guest}),
                ("pawn in another volume", {0x1B000: s.layer})):
            with self.subTest(case=label), patch.dict(s.memory, change):
                self.mod.start(self.steam)
                self.assertTrue(self.mod.active)
                self.assertIsNone(self.mod.arena_entry)
                self.mod.stop()

    def test_streaming_in_valid_arena_during_tick_is_not_manual_approval(self):
        s = self.s
        with patch.dict(s.memory, {s.stream+0x44: 0}):
            self.mod.start(self.steam)
            self.assertTrue(self.mod.active)
            self.assertIsNone(self.mod.arena_entry)
        self.mod.tick(self.steam)
        self.assertEqual(s.writes, [(self.flag, 0x80)])
        self.assertIsNone(self.mod.arena_entry)

    def test_monitored_team_rechecks_one_missed_entry_on_fresh_stream(self):
        with patch.dict(self.s.memory,{self.s.stream+0x44:0}):
            self.mod.start(self.steam)
        live = dict(self.steam,recheck_team=True)
        self.mod.tick(live)
        self.assertEqual(self.mod.arena_entry,self.entry)
        self.mod.tick(live)
        self.assertIsNone(self.mod.arena_entry)
        self.assertEqual(self.s.writes,[(self.flag,0x80)])

    def test_failed_write_does_not_authorize_an_entry(self):
        self.s.reject = self.flag
        self.mod.start(self.steam)
        self.assertFalse(self.mod.active)
        self.assertIsNone(self.mod.arena_entry)
        self.assertFalse(self.s.writes)


class GateHandoffTests(unittest.TestCase):
    host = workers.RuntimeTest.host
    send = workers.RuntimeTest.send
    wait = workers.RuntimeTest.wait

    def setUp(self):
        workers.RuntimeTest.setUp(self)
        self.core.arena_entry = bandit_arena(hosts.Fixture())
        self.get_pc = Mock(return_value=object())
        self.sdk = object()
        self.recheck = self.enterContext(patch.object(rt.arena_gather, "recheck", return_value=True))

    def enable(self):
        self.host()
        self.assertTrue(self.send("gate", True).gate)
        self.assertTrue(self.core.tick.wait(2))
        self.get_pc.assert_not_called()
        self.recheck.assert_not_called()

    def service(self):
        return self.app.service_gate(self.get_pc, self.sdk)

    def assert_discarded(self):
        self.assertIsNone(self.service())
        self.assertIsNone(self.service())
        self.get_pc.assert_not_called()
        self.recheck.assert_not_called()

    def test_game_thread_claims_one_exact_ticket_without_replay_on_tick(self):
        self.assert_discarded()
        self.enable()
        calls = []
        self.recheck.side_effect = lambda *_: calls.append(get_ident()) or True
        self.assertTrue(self.service())
        self.assertIsNone(self.service())
        self.send("status")
        self.assertIsNone(self.service())
        self.assertEqual(calls, [get_ident()])
        self.assertNotIn(get_ident(), self.core.threads)
        self.get_pc.assert_called_once_with()
        self.recheck.assert_called_once_with(self.get_pc.return_value, self.sdk,
                                             rt.arena_gather.Ticket(*self.core.arena_entry))

    def test_host_without_a_missed_entry_does_not_call_sdk(self):
        self.core.arena_entry = None
        self.enable()
        self.assert_discarded()

    def test_guest_and_solo_cannot_arm_even_if_core_has_a_snapshot(self):
        for role in ("guest", "solo"):
            self.info.return_value = (role, "Maya")
            self.assertFalse(self.send("gate", True).ok)
            self.assert_discarded()
        self.assertEqual(self.core.changes, [])

    def test_lost_host_discards_job_even_after_return_to_host(self):
        self.enable()
        self.info.return_value = ("guest", "Maya")
        self.assertEqual(self.send("status").role, "guest")
        self.host()
        self.assertEqual(self.send("status").role, "host")
        self.assert_discarded()

    def test_gate_off_discards_unclaimed_job(self):
        self.enable()
        self.assertFalse(self.send("gate", False).gate)
        self.assert_discarded()

    def test_manual_off_overwrites_pending_on_without_replaying_it(self):
        self.enable()
        self.core.arena_entry = (*self.core.arena_entry[:-1],False)
        self.assertFalse(self.send("gate",False).gate)
        self.assertTrue(self.service())
        self.assertIsNone(self.service())
        self.recheck.assert_called_once_with(self.get_pc.return_value,self.sdk,
                                            rt.arena_gather.Ticket(*self.core.arena_entry))

    def test_wait_during_pause_and_claim_only_once_on_resume(self):
        self.enable()
        with patch.object(rt.arena_gather,"waiting",side_effect=[True,True,False]):
            self.assertIsNone(self.service())
            with patch.object(rt,"monotonic",return_value=monotonic()+8):
                self.assertIsNone(self.service())
                self.recheck.assert_not_called()
                self.assertTrue(self.service())
                self.assertIsNone(self.service())
        self.recheck.assert_called_once()

    def test_long_pause_expires_even_if_still_paused(self):
        self.enable()
        with patch.object(rt.arena_gather,"waiting",return_value=True):
            self.assertIsNone(self.service())
            with patch.object(rt,"monotonic",return_value=monotonic()+31):
                self.assertIn("Pausa",self.service())
            self.assertIsNone(self.service())
        self.recheck.assert_not_called()

    def test_global_stop_blocks_handoff_immediately_and_after_completion(self):
        self.enable()
        self.assertTrue(self.app.request("stop"))
        self.assert_discarded()
        self.assertTrue(self.wait("stop").ok)
        self.assert_discarded()

    def test_expired_ticket_is_discarded_without_resolving_controller(self):
        self.enable()
        with patch.object(rt, "monotonic", return_value=monotonic()+1.1):
            self.assert_discarded()
        self.assert_discarded()

    def test_failed_game_thread_check_is_not_replayed_or_logged_verbatim(self):
        self.enable()
        self.recheck.side_effect = RuntimeError("private data")
        result = self.service()
        self.assertTrue(result)
        self.assertNotIn("private", result)
        self.assertIsNone(self.service())
        self.recheck.assert_called_once()
