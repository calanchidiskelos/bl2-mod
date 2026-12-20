"""Drive one selected quest using a synthetic dialogue, SDK, clock and key queue."""
from contextlib import nullcontext
from dataclasses import replace
from pathlib import Path
import sys
from threading import Event, Thread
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
        self.quest = sq.sdk.Quest("selected",self.marker.title,"Personaggio",115,True)
        self.nav = Mock()
        self.mod = sq.SingleQuest(self.nav)
        self.backup = Mock(return_value="Backup")
        self.open = self.enterContext(patch.object(sq.live,"_session",return_value=nullcontext(s)))
        self.focus = self.enterContext(patch.object(sq.live,"in_foreground",return_value=True))
        self.clock = self.enterContext(patch.object(sq,"monotonic",return_value=100.))
        self.keys = self.enterContext(patch.object(sq,"MissionKeys"))
        self.press = self.keys.return_value.press
        self.context = self.enterContext(patch.object(sq.sdk,"context",return_value=(self.identity,self.origin)))
        self.resolve = self.enterContext(patch.object(sq.sdk,"resolve",return_value=self.marker))
        self.close = self.enterContext(patch.object(sq.sdk,"nearby",return_value=True))
        self.clear = self.enterContext(patch.object(sq.mission_use,"clear",return_value=True))
        self.ready = self.enterContext(patch.object(sq.mission_use,"ready",return_value=True))
        self.stationary = self.enterContext(patch.object(sq.sdk.tp,"_stationary",return_value=80.))
        self.trip = ((205.,20.,30.),(self.identity,self.origin))
        self.go = self.enterContext(patch.object(sq.sdk,"travel_to_offer",return_value=self.trip))
        self.home = self.enterContext(patch.object(sq.sdk,"return_from_offer"))

    def start(self):
        return self.mod.start(self.steam,self.quest,self.backup)

    def tick(self,elapsed=1.):
        self.clock.return_value += elapsed
        self.mod.tick(self.steam)

    def hide(self):
        self.s.put(self.s.manager+0x58,"III",0,0,0)

    def show(self):
        self.s.put(self.s.manager+0x58,"III",self.s.stack,1,1)

    def start_far(self):
        self.hide()
        self.close.return_value = False
        self.quest = replace(self.quest,distance=1250)
        self.start()

    def reach_return(self):
        self.start_far()
        self.tick()
        self.go.assert_not_called()
        self.tick()
        self.go.assert_called_once()
        self.close.return_value = True
        self.show()
        self.tick()
        self.tick()
        self.press.assert_called_once_with("accept")
        self.s.journal((self.s.side,1,1))
        self.tick()
        self.assertTrue(self.mod.active)
        self.assertIn(self.quest.title,self.mod.last)
        self.home.assert_not_called()
        self.hide()

    def test_host_trip_is_limited_to_the_selected_offer_then_returns(self):
        self.steam["role"] = "host"
        self.reach_return()
        self.tick()
        self.home.assert_called_once()
        self.assertEqual(self.home.call_args.args[2],self.identity)
        self.assertFalse(self.mod.active)

    def test_f8_already_open_offer_never_turns_or_moves_even_when_distance_is_large(self):
        self.close.return_value = False
        quest = replace(self.quest,dialog=True,distance=834)
        with patch.object(sq.sdk,"face_offer") as turn:
            self.mod.start(self.steam,quest,self.backup,orient=True)
            self.tick()
            self.tick()
            self.press.assert_called_once_with("accept")
            self.s.journal((self.s.side,1,1))
            self.tick()
            self.assertFalse(self.mod.active)
            self.assertIn(quest.title,self.mod.last)
            turn.assert_not_called()
            self.go.assert_not_called()
            self.home.assert_not_called()
            self.assertFalse(any(c.kwargs.get("change") for c in self.open.call_args_list))

    def test_closed_selected_dialog_never_falls_back_to_an_interaction(self):
        self.mod.start(self.steam,replace(self.quest,dialog=True),self.backup,orient=True)
        self.hide()
        self.tick()
        self.tick(3)
        self.assertFalse(self.mod.active)
        self.press.assert_not_called()
        self.go.assert_not_called()

    def test_auto_orient_only_once_and_only_prompt_authorizes_interaction(self):
        self.hide()
        self.ready.return_value = False
        self.mod.start(self.steam,self.quest,self.backup,orient=True)
        with patch.object(sq.sdk,"face_offer") as turn:
            self.focus.return_value = False
            self.tick()
            self.tick()
            turn.assert_not_called()
            self.focus.return_value = True
            self.tick()
            turn.assert_not_called()
            self.tick()
            self.assertTrue(self.open.call_args.kwargs["change"])
            turn.assert_called_once()
            self.assertEqual(turn.call_args.args[1:4],(self.identity,self.quest,self.marker))
            self.assertTrue(turn.call_args.args[-1]())
            self.tick()
            self.tick()
            turn.assert_called_once()
            self.press.assert_not_called()
            self.assertFalse(self.open.call_args.kwargs["change"])
            self.ready.return_value = True
            self.tick()
            self.tick()
            self.press.assert_called_once_with("use")
            self.show()
            with patch.object(sq.mission_offer,"inspect",return_value=None):
                self.tick()
            self.assertTrue(self.mod.active)
            self.tick()
            self.tick()
            self.assertEqual(self.press.call_args_list,[call("use"),call("accept")])
            self.s.journal((self.s.side,1,1))
            self.tick()
            self.assertFalse(self.mod.active)

    def test_auto_orient_never_moves_while_running_or_after_party_acceptance(self):
        self.hide()
        self.ready.return_value = False
        self.mod.start(self.steam,self.quest,self.backup,orient=True)
        self.stationary.side_effect = PatchError("Movimento")
        with patch.object(sq.sdk,"face_offer") as turn:
            self.tick()
            self.tick()
            turn.assert_not_called()
            self.assertIn("Fermati",self.mod.note)
            self.stationary.side_effect = None
            self.tick()
            self.s.journal((self.s.side,1,1))
            self.tick()
            self.assertFalse(self.mod.active)
            turn.assert_not_called()
            self.press.assert_not_called()

    def test_external_acceptance_in_aim_opening_or_dialog_ends_even_without_focus(self):
        s = self.s
        self.steam["role"] = "host"
        for phase,status in (("aim",1),("opening",2),("dialog",3),("confirm",4)):
            with self.subTest(phase=phase):
                self.press.reset_mock()
                self.focus.return_value = True
                s.journal((s.side,0,1))
                if phase in ("aim","opening"):
                    self.hide()
                else:
                    self.show()
                self.start()
                if phase != "aim":
                    self.tick()
                if phase in ("opening","confirm"):
                    self.tick()
                self.assertEqual(self.mod.phase,phase)
                previous = self.press.call_args_list.copy()
                self.hide()
                self.focus.return_value = False
                s.journal((s.side,status,1))
                self.tick()
                self.assertFalse(self.mod.active)
                self.assertIn(self.quest.title,self.mod.last)
                self.tick()
                self.assertEqual(self.press.call_args_list,previous)
        self.go.assert_not_called()
        self.home.assert_not_called()

    def test_external_acceptance_before_travel_prevents_both_directions(self):
        self.start_far()
        self.tick()
        self.s.journal((self.s.side,1,1))
        self.tick()
        self.assertFalse(self.mod.active)
        self.assertIn(self.quest.title,self.mod.last)
        self.go.assert_not_called()
        self.home.assert_not_called()
        self.press.assert_not_called()

    def test_external_acceptance_after_travel_preserves_single_authorized_return(self):
        self.start_far()
        self.tick()
        self.tick()
        self.go.assert_called_once()
        self.s.journal((self.s.side,1,1))
        self.focus.return_value = False
        self.tick()
        self.assertEqual(self.mod.phase,"return")
        self.assertIn(self.quest.title,self.mod.last)
        self.tick()
        self.assertIn("accettata",self.mod.note)
        self.home.assert_not_called()
        self.focus.return_value = True
        self.tick()
        self.tick()
        self.home.assert_called_once()
        self.assertFalse(self.mod.active)
        self.press.assert_not_called()

    def test_closed_dialog_allows_late_journal_update_but_never_reopens(self):
        self.start()
        self.tick()
        self.hide()
        self.tick()
        self.assertEqual(self.mod.phase,"confirm")
        self.assertIn("chiusa",self.mod.note)
        self.show()
        self.tick(.6)
        self.s.journal((self.s.side,1,1))
        self.tick(2.)
        self.assertFalse(self.mod.active)
        self.assertIn(self.quest.title,self.mod.last)
        self.press.assert_not_called()

    def test_closed_dialog_without_acceptance_expires_promptly(self):
        self.start()
        self.tick()
        self.hide()
        self.tick()
        self.s.journal((self.s.side,0,1),(self.s.other,1,1))
        self.tick(2.1)
        self.assertFalse(self.mod.active)
        self.assertIn("non confermata",self.mod.note)
        self.assertFalse(self.mod.last)
        self.press.assert_not_called()
        self.home.assert_not_called()

    def test_acceptance_during_final_recheck_prevents_use_and_accept(self):
        for stage in ("aim","dialog"):
            with self.subTest(stage=stage):
                self.s.journal((self.s.side,0,1))
                if stage == "aim":
                    self.hide()
                    module,fn = sq.mission_use,"ready"
                else:
                    self.show()
                    module,fn = sq.mission_offer,"inspect"
                self.start()
                self.tick()
                original = getattr(module,fn)
                def complete(*args,**kwargs):
                    result = original(*args,**kwargs)
                    if check.call_count == 2:
                        self.s.journal((self.s.side,1,1))
                    return result
                with patch.object(module,fn,side_effect=complete) as check:
                    self.tick()
                    self.assertEqual(check.call_count,2)
                self.assertFalse(self.mod.active)
                self.assertIn(self.quest.title,self.mod.last)
                self.press.assert_not_called()

    def test_reused_mission_reference_cannot_authorize_return(self):
        self.start_far()
        self.tick()
        self.tick()
        self.s.journal((self.s.side,1,1))
        self.s.put(self.s.side+0x20,"I",self.s._uint(self.s.other+0x20))
        self.tick()
        self.assertFalse(self.mod.active)
        self.assertFalse(self.mod.last)
        self.home.assert_not_called()
        self.press.assert_not_called()

    def test_return_timeout_preserves_confirmation_and_recovery(self):
        self.reach_return()
        self.tick(36.)
        self.assertFalse(self.mod.active)
        self.assertIn(self.quest.title,self.mod.last)
        self.assertIn("rientro",self.mod.note)
        self.assertIn("Torna alla partenza",self.mod.note)
        self.home.assert_not_called()

    def test_expired_trip_can_confirm_the_journal_but_cannot_resume_travel(self):
        self.start_far()
        self.tick()
        self.tick()
        self.s.journal((self.s.side,1,1))
        self.tick(60.)
        self.assertFalse(self.mod.active)
        self.assertIn(self.quest.title,self.mod.last)
        self.assertIn("Torna alla partenza",self.mod.note)
        self.assertFalse(self.open.call_args.kwargs["change"])
        self.home.assert_not_called()
        self.press.assert_not_called()

    def test_idle_start_backup_and_exclusive_choice(self):
        self.tick()
        self.open.assert_not_called()
        self.start()
        self.assertTrue(self.mod.active)
        self.assertEqual(self.mod.title,self.quest.title)
        self.resolve.assert_called_with(self.s,self.identity,self.origin,self.quest)
        self.backup.assert_called_once_with()
        self.keys.assert_not_called()
        self.go.assert_not_called()
        with self.assertRaises(PatchError):
            self.mod.start(self.steam,replace(self.quest,key="other"),self.backup)
        self.assertEqual(self.mod.quest,self.quest)
        self.backup.assert_called_once_with()

    def test_invalid_selection_distance_or_backup_never_arms(self):
        self.resolve.side_effect = PatchError("Scelta scaduta")
        with self.assertRaises(PatchError):
            self.start()
        self.resolve.side_effect = None
        self.close.return_value = False
        with self.assertRaises(PatchError):
            self.start()
        self.backup.assert_not_called()
        self.close.return_value = True
        self.backup.side_effect = OSError("Backup")
        with self.assertRaises(OSError):
            self.start()
        self.tick()
        self.assertFalse(self.mod.active)
        self.go.assert_not_called()
        self.keys.assert_not_called()

    def test_stop_during_backup_cancels_pending_start(self):
        self.backup.side_effect = self.mod.stop
        self.start()
        self.tick()
        self.assertFalse(self.mod.active)
        self.go.assert_not_called()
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
        self.go.assert_not_called()
        self.home.assert_not_called()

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

    def test_use_once_after_stable_unobstructed_prompt(self):
        self.hide()
        self.start()
        self.clear.return_value = False
        self.tick()
        self.ready.assert_not_called()
        self.clear.return_value = True
        self.ready.return_value = False
        self.tick()
        self.ready.return_value = True
        self.tick()
        self.tick(.2)
        self.press.assert_not_called()
        self.tick(.3)
        self.press.assert_called_once_with("use")
        for _ in range(12):
            self.tick()
        self.assertFalse(self.mod.active)
        self.press.assert_called_once_with("use")
        self.go.assert_not_called()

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

    def test_stop_during_last_prompt_or_dialog_check_blocks_all_future_commands(self):
        for stage in ("use","accept"):
            with self.subTest(stage=stage):
                if stage == "use":
                    self.hide()
                else:
                    self.show()
                self.start()
                self.tick()
                module,fn = ((sq.mission_use,"ready") if stage=="use" else (sq.mission_offer,"inspect"))
                original = getattr(module,fn)
                reads = []

                def stop_on_recheck(*args,**kwargs):
                    result = original(*args,**kwargs)
                    reads.append(result)
                    if len(reads) == 2:
                        self.mod.stop()
                    return result

                with patch.object(module,fn,side_effect=stop_on_recheck):
                    self.tick()
                self.assertEqual(len(reads),2)
                self.assertFalse(self.mod.active)
                self.tick()
        self.press.assert_not_called()

    def test_deadline_expires_during_final_check_before_use_or_accept(self):
        for stage in ("use","accept"):
            with self.subTest(stage=stage):
                if stage == "use":
                    self.hide()
                else:
                    self.show()
                self.start()
                self.tick()
                module,fn = ((sq.mission_use,"ready") if stage=="use" else (sq.mission_offer,"inspect"))
                original = getattr(module,fn)

                def stall(*args,**kwargs):
                    self.clock.return_value += 75.
                    return original(*args,**kwargs)

                with patch.object(module,fn,side_effect=stall):
                    self.tick()
                self.tick()
                self.assertFalse(self.mod.active)
                self.press.assert_not_called()

    def test_cancel_during_destination_check_revokes_authorization(self):
        def interrupt(*args):
            allowed = args[-1]
            self.assertTrue(allowed())
            self.mod.stop()
            self.assertFalse(allowed())
            raise PatchError("Interruzione")

        self.go.side_effect = interrupt
        self.start_far()
        self.tick()
        self.tick()
        self.tick()
        self.go.assert_called_once()
        self.assertFalse(self.mod.active)
        self.home.assert_not_called()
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

    def test_stop_after_accept_does_not_repeat_or_automatically_return(self):
        self.start_far()
        self.tick()
        self.tick()
        self.show()
        self.tick()
        self.tick()
        self.mod.stop()
        self.s.journal((self.s.side,1,1))
        self.tick()
        self.assertFalse(self.mod.active)
        self.press.assert_called_once_with("accept")
        self.home.assert_not_called()
        self.assertIn("Torna alla partenza",self.mod.note)

    def test_trip_waits_for_focus_and_closed_menus_before_returning_once(self):
        self.reach_return()
        self.focus.return_value = False
        self.tick()
        self.focus.return_value = True
        self.clear.return_value = False
        self.tick()
        self.home.assert_not_called()
        self.clear.return_value = True
        self.tick()
        self.tick()
        self.assertEqual(self.home.call_args.args[:4],(self.s,self.nav,self.identity,self.trip))
        self.home.assert_called_once()
        self.assertFalse(self.mod.active)
        self.press.assert_called_once_with("accept")

    def test_return_is_cancellable_during_sdk_verification(self):
        self.reach_return()
        stopped = Event()

        def stop():
            self.mod.stop()
            stopped.set()

        def interrupt(*args):
            allowed = args[-1]
            self.assertTrue(allowed())
            worker = Thread(target=stop,daemon=True)
            worker.start()
            self.assertTrue(stopped.wait(1.),"Stop blocked behind the SDK verification")
            worker.join(1.)
            self.assertFalse(allowed())
            raise PatchError("Rientro interrotto")

        self.home.side_effect = interrupt
        self.tick()
        self.home.assert_called_once()
        self.assertFalse(self.mod.active)
        self.assertIn("Torna alla partenza",self.mod.note)

    def test_return_refuses_session_change_and_preserves_manual_recovery(self):
        self.reach_return()
        self.context.side_effect = PatchError("Sessione cambiata")
        self.tick()
        self.assertFalse(self.mod.active)
        self.home.assert_not_called()
        self.assertIn("Torna alla partenza",self.mod.note)
