"""Drive one selected quest using a synthetic dialogue, SDK, clock and key queue."""
from contextlib import nullcontext
from dataclasses import replace
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, call, patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"app"))
from test_mission_offer import Fixture
import single_quest as sq
from deathtrap import PatchError
from mission_map import Marker


class SingleQuestTests(unittest.TestCase):
    def setUp(self):
        s = self.s = Fixture()
        s.pid = 48
        self.steam = {"pid":s.pid,"folder":"fixture","build":"9218157","status":"running"}
        self.identity = (((48,1),s.level,3,"Ice_P.TheWorld.PersistentLevel"),*s.player(),s.gri)
        self.origin = (10.,20.,30.)
        self.marker = Marker(s.level,s.source,s.side,"Una città sul ghiaccio",(125.,20.,30.),True)
        self.quest = sq.sdk.Quest("selected",self.marker.title,"Personaggio",115,True,s.side,True)
        self.mod = sq.SingleQuest()
        self.backup = Mock(return_value="Backup")
        self.open = self.enterContext(patch.object(sq.live,"_session",return_value=nullcontext(s)))
        self.focus = self.enterContext(patch.object(sq.live,"in_foreground",return_value=True))
        self.clock = self.enterContext(patch.object(sq,"monotonic",return_value=100.))
        self.keys = self.enterContext(patch.object(sq,"MissionKeys"))
        self.press = self.keys.return_value.press
        self.context = self.enterContext(patch.object(sq.sdk,"context",return_value=(self.identity,self.origin)))
        self.resolve = self.enterContext(patch.object(sq.sdk,"resolve",return_value=self.marker))

    def start(self):
        return self.mod.start(self.steam,self.quest,self.backup)

    def tick(self,elapsed=1.):
        self.clock.return_value += elapsed
        self.mod.tick(self.steam)

    def hide(self):
        self.s.put(self.s.manager+0x58,"III",0,0,0)

    def show(self):
        self.s.put(self.s.manager+0x58,"III",self.s.stack,1,1)

    def test_no_automatic_enter_in_console(self):
        self.steam["console_f6"] = True
        self.start()
        with patch.object(sq.willow_console,"closed",return_value=False):
            self.tick()
            self.tick()
            self.keys.assert_not_called()
            self.assertIn("F6",self.mod.note)

    def test_idle_start_backup_and_exclusive_choice(self):
        self.tick()
        self.open.assert_not_called()
        self.start()
        self.assertTrue(self.mod.active)
        self.assertEqual(self.mod.title,self.quest.title)
        self.resolve.assert_called_with(self.s,self.identity,self.origin,self.quest)
        self.backup.assert_called_once_with()
        self.keys.assert_not_called()
        with self.assertRaises(PatchError):
            self.mod.start(self.steam,replace(self.quest,key="other"),self.backup)
        self.assertEqual(self.mod.title,self.quest.title)
        self.backup.assert_called_once_with()

    def test_stop_during_backup_cancels_pending_start(self):
        self.backup.side_effect = self.mod.stop
        self.start()
        self.tick()
        self.assertFalse(self.mod.active)
        self.keys.assert_not_called()

    def test_one_chosen_quest_among_several_waits_for_matching_journal(self):
        s = self.s
        rows = ((0,0,0),(s.other,0,0),(s.side,0,0),(s.plot,0,0))
        s.show(rows,selected=1,eligible=3)
        self.start()
        self.tick()
        self.tick(.2)
        self.press.assert_not_called()
        self.tick(.3)
        self.press.assert_called_once_with("down")
        self.tick()
        self.press.assert_called_once()
        s.show(rows,selected=2,eligible=3)
        self.tick()
        self.tick()
        self.assertEqual(self.press.call_args_list,[call("down"),call("accept")])
        s.show(rows,selected=1,eligible=3)
        s.journal((s.side,0,1),(s.other,1,1))
        self.tick()
        self.assertTrue(self.mod.active)
        self.assertFalse(self.mod.last)
        s.journal((s.side,1,1),(s.other,1,1))
        self.tick()
        self.tick()
        self.assertFalse(self.mod.active)
        self.assertIn(self.quest.title,self.mod.last)
        self.assertEqual(self.press.call_args_list,[call("down"),call("accept")])

    def test_unchanged_arrow_selection_expires_without_repeat(self):
        s = self.s
        s.show(((0,0,0),(s.side,0,0),(s.other,0,0)),selected=2,eligible=2)
        self.start()
        for _ in range(10):
            self.tick()
        self.press.assert_called_once_with("up")
        self.assertFalse(self.mod.active)

    def test_wrong_offer_or_unavailable_target_stops_without_acceptance(self):
        s = self.s
        self.start()
        self.tick()
        s.show(((0,0,0),(s.other,0,0)),single=True)
        self.tick()
        self.tick(3.1)
        self.assertFalse(self.mod.active)
        self.press.assert_not_called()

    def test_changed_dialog_during_last_read_prevents_acceptance(self):
        s = self.s
        self.start()
        self.tick()
        inspect = sq.mission_offer.inspect
        calls = []

        def recheck(*args,**kwargs):
            calls.append(kwargs["only"])
            if len(calls) == 2:
                s.put(s.side+0xA4,"I",3)
            return inspect(*args,**kwargs)

        with patch.object(sq.mission_offer,"inspect",side_effect=recheck):
            self.tick()
        self.assertEqual(calls,[self.marker,self.marker])
        self.press.assert_not_called()

    def test_expired_confirmation_and_uncertain_input_are_never_retried(self):
        self.start()
        self.tick()
        self.tick()
        self.tick(8.)
        self.assertFalse(self.mod.active)
        self.assertFalse(self.mod.last)
        self.press.assert_called_once_with("accept")
        self.press.reset_mock()
        self.press.side_effect = PatchError("Rilascio non confermato")
        self.start()
        for _ in range(4):
            self.tick()
        self.assertFalse(self.mod.active)
        self.press.assert_called_once_with("accept")

    def test_lost_focus_requires_fresh_observations(self):
        self.start()
        self.tick()
        self.focus.return_value = False
        self.tick()
        self.tick()
        self.focus.return_value = True
        self.tick()
        self.keys.assert_not_called()
        self.keys.side_effect = PatchError("Finestra cambiata")
        self.tick()
        self.keys.side_effect = None
        self.tick()
        self.press.assert_not_called()
        self.tick()
        self.press.assert_called_once_with("accept")

    def test_changed_session_process_map_or_player_stops_before_action(self):
        for index in (0,1,2,3,4):
            with self.subTest(index=index):
                self.start()
                self.tick()
                other = list(self.identity)
                other[index] = object()
                with patch.object(sq.sdk,"context",return_value=(tuple(other),self.origin)):
                    self.tick()
                self.assertFalse(self.mod.active)
        self.start()
        self.mod.tick(dict(self.steam,folder="changed"))
        self.assertFalse(self.mod.active)
        self.press.assert_not_called()

    def test_loss_of_focus_in_final_offer_read_blocks_input(self):
        self.start()
        self.tick()
        inspect = sq.mission_offer.inspect

        def lose_focus(*args,**kwargs):
            self.focus.return_value = False
            return inspect(*args,**kwargs)

        with patch.object(sq.mission_offer,"inspect",side_effect=lose_focus):
            self.tick()
        self.press.assert_not_called()

    def test_only_read_handles_and_enter_even_if_distant(self):
        self.steam["role"] = "host"
        self.quest = replace(self.quest,distance=12500)
        before = bytes(self.s.memory)
        self.start()
        self.tick()
        self.tick()
        self.press.assert_called_once_with("accept")
        self.assertEqual(self.mod.phase,"confirm")
        self.assertFalse(self.mod.last)
        self.assertEqual(self.open.call_args_list,[call("fixture")]*3)
        self.assertEqual(self.s.memory,before)

    def test_rejects_marker_only_closed_dialog_and_guest(self):
        with self.assertRaises(PatchError):
            self.mod.start(self.steam,replace(self.quest,dialog=False),self.backup)
        with self.assertRaises(PatchError):
            self.mod.start(dict(self.steam,role="guest"),self.quest,self.backup)
        self.open.assert_not_called()
        self.hide()
        with self.assertRaises(PatchError):
            self.start()
        self.backup.assert_not_called()
        self.assertFalse(self.mod.active)
        self.keys.assert_not_called()

    def test_selection_or_backup_failure_never_arms(self):
        self.resolve.side_effect = PatchError("Scelta scaduta")
        with self.assertRaises(PatchError):
            self.start()
        self.backup.assert_not_called()
        self.resolve.side_effect = None
        self.backup.side_effect = OSError("Backup")
        with self.assertRaises(OSError):
            self.start()
        self.tick()
        self.assertFalse(self.mod.active)
        self.keys.assert_not_called()

    def test_briefly_unreadable_dialog_is_reacquired_before_sending_enter(self):
        self.start()
        self.tick()
        self.hide()
        self.tick()
        self.assertEqual(self.mod.phase,"dialog")
        self.show()
        self.tick()
        self.press.assert_not_called()
        self.tick()
        self.press.assert_called_once_with("accept")
        self.hide()
        self.tick()
        self.s.journal((self.s.side,1,1))
        self.tick()
        self.assertFalse(self.mod.active)
        self.assertIn(self.quest.title,self.mod.last)
        self.press.assert_called_once_with("accept")

    def test_closed_dialog_never_claims_enter_or_reopens(self):
        self.start()
        self.hide()
        self.tick()
        self.tick(3)
        self.assertFalse(self.mod.active)
        self.assertIn("Nessun Invio",self.mod.note)
        self.assertFalse(self.mod.last)
        self.show()
        self.tick()
        self.tick()
        self.press.assert_not_called()

    def test_external_acceptance_while_unfocused_wins(self):
        self.start()
        self.focus.return_value = False
        self.hide()
        self.s.journal((self.s.side,1,1))
        self.tick()
        self.assertFalse(self.mod.active)
        self.assertIn(self.quest.title,self.mod.last)
        self.press.assert_not_called()

    def test_held_keys_message_is_visible_without_an_attempt(self):
        self.start()
        self.tick()
        self.keys.side_effect = PatchError("Rilascia il mouse")
        self.tick()
        self.assertIn("mouse",self.mod.note)
        self.assertEqual(self.mod.phase,"dialog")
        self.tick(30)
        self.assertFalse(self.mod.active)
        self.press.assert_not_called()

    def test_stop_or_timeout_during_final_check_prevents_acceptance(self):
        inspect = sq.mission_offer.inspect
        for event in ("stop","timeout","journal"):
            with self.subTest(event=event):
                self.start()
                self.tick()
                def final(*args,**kwargs):
                    offer = inspect(*args,**kwargs)
                    if self.keys.called:
                        if event=="stop":
                            self.mod.stop()
                        elif event=="timeout":
                            self.clock.return_value += 32
                        else:
                            self.s.journal((self.s.side,1,1))
                    return offer
                with patch.object(sq.mission_offer,"inspect",side_effect=final):
                    self.tick()
                self.tick()
                self.assertFalse(self.mod.active)
                self.press.assert_not_called()
                self.keys.reset_mock()

    def test_cancelled_confirmation_is_never_retried(self):
        self.start()
        self.tick()
        self.tick()
        self.mod.stop()
        self.assertIn("diario",self.mod.note)
        self.tick()
        self.press.assert_called_once_with("accept")

    def test_loss_of_authority_or_changed_mission_aborts(self):
        self.start()
        self.mod.tick(dict(self.steam,role="guest"))
        self.assertFalse(self.mod.active)
        self.start()
        self.s.put(self.s.side+0x20,"I",0)
        self.tick()
        self.assertFalse(self.mod.active)
        self.press.assert_not_called()
