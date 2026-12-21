"""Deterministic side quest automation tests. No process, input, saves or sleeps."""
from contextlib import nullcontext
from dataclasses import replace
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, call, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
import mission_auto as auto
from deathtrap import PatchError
from mission_offer import Offer


class SideQuestTests(unittest.TestCase):
    def setUp(self):
        self.mod = auto.SideQuests()
        self.steam = {"folder":"fixture", "pid":42, "status":"running", "build":"9218157"}
        self.player = (11,12,13)
        self.session = Mock(pid=42)
        self.session.player.return_value = self.player
        self.session.vehicle_driver.return_value = None
        self.open = self.enterContext(patch.object(auto.live,"_session",return_value=nullcontext(self.session)))
        self.process = self.enterContext(patch.object(auto,"_process",return_value=(42,123)))
        self.focus = self.enterContext(patch.object(auto.live,"in_foreground",return_value=True))
        self.keys = self.enterContext(patch.object(auto,"MissionKeys"))
        self.press = self.keys.return_value.press
        self.clock = self.enterContext(patch.object(auto,"monotonic",return_value=100.))
        self.offers = self.enterContext(patch.object(auto,"mission_offer"))
        self.backup = Mock(return_value="Backup")
        self.book = {21:(0,1),22:(0,1)}
        self.offers.journal.return_value = self.book
        self.offers._screen.return_value = (2,3)
        rows = ((21,0,0),(22,0,0))
        self.first = Offer((1,2,3,4,5),0,0,21,"Prima proposta",rows)
        self.second = Offer(self.first.screen,0,1,22,"Seconda proposta",rows)
        self.offers.inspect.return_value = self.first

    def start(self):
        self.mod.start(self.steam,self.backup)

    def tick(self,elapsed=1.):
        self.clock.return_value += elapsed
        self.mod.tick(self.steam)

    def test_native_console_pauses_automatic_enter(self):
        self.steam["console_f6"] = True
        self.start()
        with patch.object(auto.willow_console,"closed",return_value=False):
            self.tick()
            self.tick()
            self.keys.assert_not_called()
            self.assertIn("F6",self.mod.note)

    def test_start_requires_explicit_activation_and_one_successful_backup(self):
        self.tick()
        self.open.assert_not_called()
        self.backup.side_effect = OSError("Backup non disponibile")
        with self.assertRaises(OSError):
            self.start()
        self.assertFalse(self.mod.active)
        self.tick()
        self.backup.side_effect = None
        self.start()
        self.start()
        self.assertTrue(self.mod.active)
        self.assertEqual(self.backup.call_count,2)
        self.offers.inspect.assert_not_called()
        self.keys.assert_not_called()
        self.assertEqual(self.open.call_args_list,[call("fixture"),call("fixture")])

    def test_session_change_during_backup_never_arms(self):
        self.backup.side_effect = lambda: setattr(self.process,"return_value",(42,456))
        with self.assertRaises(PatchError):
            self.start()
        self.tick()
        self.assertFalse(self.mod.active)
        self.keys.assert_not_called()

    def test_stop_during_backup_cancels_the_pending_start(self):
        self.backup.side_effect = self.mod.stop
        note = self.mod.start(self.steam,self.backup)
        self.assertFalse(self.mod.active)
        self.assertEqual(note,self.mod.note)
        self.tick()
        self.tick()
        self.offers.inspect.assert_not_called()
        self.keys.assert_not_called()

    def test_unchanged_selection_never_repeats_arrow_key(self):
        self.start()
        self.offers.inspect.return_value = self.second
        for _ in range(10):
            self.tick()
        self.press.assert_called_once_with("down")

    def test_uninitialized_dialog_waits_for_two_fresh_observations(self):
        self.start()
        self.tick()
        self.offers.inspect.side_effect = PatchError("Elenco non pronto")
        self.tick()
        self.assertTrue(self.mod.active)
        self.assertIn("Nessun comando",self.mod.note)
        self.offers.inspect.side_effect = None
        self.tick()
        self.keys.assert_not_called()
        self.tick()
        self.press.assert_called_once_with("accept")

    def test_read_retry_deadline_never_slides_or_permits_input_after_expiry(self):
        self.start()
        self.offers.inspect.side_effect = PatchError("Elenco non pronto")
        self.tick()
        self.tick(2.)
        self.assertTrue(self.mod.active)
        self.offers.inspect.side_effect = None
        self.tick(2.1)
        self.tick()
        self.assertFalse(self.mod.active)
        self.keys.assert_not_called()

    def test_failed_offer_with_lost_authority_immediately_disarms(self):
        self.start()
        self.offers.inspect.side_effect = PatchError("Elenco non pronto")
        with patch.object(auto.live,"authority",side_effect=[self.player,PatchError("Client")]):
            self.tick()
        self.assertFalse(self.mod.active)
        self.keys.assert_not_called()

    def test_final_offer_read_error_cannot_be_retried(self):
        self.start()
        self.offers.inspect.side_effect = [self.first,self.first,PatchError("Cambiata")]
        self.tick()
        self.tick()
        self.assertFalse(self.mod.active)
        self.press.assert_not_called()

    def test_no_retry_after_navigation_or_failed_confirmation(self):
        for offer in (self.first,self.second):
            with self.subTest(action=offer.action):
                self.start()
                self.offers.inspect.return_value = offer
                self.tick()
                self.tick()
                with patch.object(self.offers,"inspect",side_effect=PatchError("Cambiata")), \
                        patch.object(self.offers,"journal",side_effect=PatchError("Diario inaccessibile")):
                    self.tick()
                self.assertFalse(self.mod.active)
                self.press.assert_called_once_with(offer.action)
                self.press.reset_mock()

    def test_replaced_passive_overlay_requires_a_fresh_stable_candidate(self):
        self.start()
        self.offers.inspect.return_value = replace(self.first,stack=(11,12))
        self.tick()
        self.offers.inspect.return_value = replace(self.first,stack=(11,13))
        self.tick()
        self.keys.assert_not_called()
        self.tick()
        self.press.assert_called_once_with("accept")

    def test_two_offers_wait_for_journal_and_each_new_selection(self):
        self.start()
        self.tick()
        self.tick(.2)
        self.press.assert_not_called()
        self.tick(.4)
        self.press.assert_called_once_with("accept")
        self.offers.inspect.return_value = self.second
        self.book[22] = (1,1)  # A different quest cannot confirm the first.
        self.tick()
        self.assertFalse(self.mod.last)
        self.press.assert_called_once()
        self.book.update({21:(1,1),22:(0,1)})
        self.tick()
        self.assertIn(self.first.title,self.mod.last)
        self.offers.journal.assert_called_with(self.session,self.player[2])
        self.tick()
        self.offers.inspect.assert_called_with(self.session,self.player,{21})
        self.tick()
        self.assertEqual(self.press.call_args_list,[call("accept"),call("down")])
        self.offers.inspect.return_value = replace(self.second,selected=1)
        for _ in range(3):
            self.tick()
        self.assertEqual(self.press.call_args_list,[call("accept"),call("down"),call("accept")])
        self.book[22] = (1,1)
        self.offers.inspect.return_value = self.offers._screen.return_value = None
        self.tick()
        self.assertIn(self.second.title,self.mod.last)
        self.tick()
        self.tick()
        self.assertTrue(self.mod.active)
        self.assertEqual(self.press.call_count,3)
        self.backup.assert_called_once_with()

    def test_missing_journal_confirmation_disarms_without_retry(self):
        self.start()
        self.tick()
        self.tick()
        self.tick(3.)
        self.assertTrue(self.mod.active)
        self.press.assert_called_once_with("accept")
        self.book.pop(21)
        for _ in range(10):
            self.tick()
        self.assertFalse(self.mod.active)
        self.assertIn("diario",self.mod.note.lower())
        self.press.assert_called_once_with("accept")

    def test_already_started_mission_loses_eligibility_during_final_check(self):
        self.start()
        def recheck(*_):
            if self.offers.inspect.call_count == 3:
                self.book[21] = (1,1)
            # The reader returns no offer once the mission has started.
            return self.first if self.book[21] == (0,1) else None
        self.offers.inspect.side_effect = recheck
        for _ in range(5):
            self.tick()
        self.assertEqual(self.book[21],(1,1))
        self.press.assert_not_called()

    def test_unstable_selection_or_changed_source_requires_fresh_observations(self):
        self.start()
        self.tick()
        self.offers.inspect.return_value = replace(self.first,screen=(1,2,3,4,99))
        self.tick()
        self.offers.inspect.return_value = self.second
        self.tick()
        self.tick(9.)
        self.press.assert_not_called()
        self.offers.inspect.return_value = None
        self.offers._screen.return_value = None
        self.tick()
        self.offers.inspect.return_value = self.first
        self.tick()
        self.press.assert_not_called()

    def test_no_background_input_and_focus_return_requires_new_observation(self):
        self.start()
        self.tick()
        self.focus.return_value = False
        self.tick()
        self.tick()
        self.keys.assert_not_called()
        self.focus.return_value = True
        self.tick()
        self.keys.assert_not_called()
        self.keys.side_effect = PatchError("Finestra cambiata")
        self.tick()
        self.keys.assert_called_once_with(self.session.pid)
        self.press.assert_not_called()

    def test_guest_rejected_at_start_and_during_an_offer(self):
        self.enterContext(patch("party_gate._host",side_effect=PatchError("Client")))
        self.session.player.side_effect = PatchError("Cooperativa")
        with self.assertRaisesRegex(PatchError,"ospita"):
            self.start()
        self.backup.assert_not_called()
        self.session.player.side_effect = None
        self.start()
        self.tick()
        self.session.player.side_effect = PatchError("Cooperativa")
        self.tick()
        self.assertFalse(self.mod.active)
        self.assertIn("host",self.mod.note)
        self.keys.assert_not_called()

    def test_verified_host_uses_only_local_offer_and_waits_in_vehicle(self):
        self.session.player.side_effect = self.session.vehicle_driver.side_effect = PatchError("Cooperativa")
        with patch("party_gate._host",return_value=(self.player,False,2)) as host:
            self.start()
            self.tick()
            host.return_value = self.player,True,2
            self.tick()
            self.assertIn("a piedi",self.mod.note)
            host.return_value = self.player,False,2
            self.tick()
            self.press.assert_not_called()
            self.tick()
            self.assertEqual(self.offers.inspect.call_args.args[:2],(self.session,self.player))
            self.press.assert_called_once_with("accept")
            self.backup.assert_called_once_with()

    def test_lost_authority_after_offer_recheck_never_presses_key(self):
        self.start()
        self.tick()
        with patch.object(auto.live,"authority",side_effect=[self.player,PatchError("Client")]):
            self.tick()
        self.assertFalse(self.mod.active)
        self.press.assert_not_called()

    def test_changed_process_or_player_drops_candidate(self):
        for target,changed in ((self.process,(42,456)),(self.session.player,(11,12,14))):
            with self.subTest(changed=changed):
                self.start()
                self.tick()
                with patch.object(target,"return_value",changed):
                    self.tick()
                self.assertFalse(self.mod.active)
        self.keys.assert_not_called()

    def test_in_vehicle_never_sends_or_reuses_a_previous_candidate(self):
        self.start()
        self.tick()
        self.session.vehicle_driver.return_value = self.player
        self.tick()
        self.tick()
        self.session.vehicle_driver.return_value = None
        self.tick()
        self.keys.assert_not_called()

    def test_stop_during_final_offer_read_blocks_that_press_and_future_polls(self):
        self.start()
        self.tick()
        def stop_in_scan(*_):
            if self.offers.inspect.call_count == 3:
                self.mod.stop()
            return self.first
        self.offers.inspect.side_effect = stop_in_scan
        self.tick()
        self.assertFalse(self.mod.active)
        self.open.reset_mock()
        self.tick()
        self.open.assert_not_called()
        self.press.assert_not_called()

    def test_uncertain_key_press_stops_instead_of_resending(self):
        self.start()
        self.press.side_effect = PatchError("Rilascio non confermato")
        self.tick()
        self.tick()
        self.tick()
        self.assertFalse(self.mod.active)
        self.press.assert_called_once_with("accept")
