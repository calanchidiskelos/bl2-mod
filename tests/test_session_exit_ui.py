"""Co-op Session tab with a synthetic exit. No game, GUI, input or live threads."""
from dataclasses import replace
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
import party_exit
import session_ui as ui


class SessionExitTests(unittest.TestCase):
    def setUp(self):
        self.p = p = ui.SessionPanel()
        p.root = Mock()
        p.init_session()
        p.page, p.revision, p.w, p.h = 5, 0, 968, 650
        p.confirming = p.busy = p.action_pending = False
        p.engine = Mock(missions_active=False)
        p.steam = dict(pid=42,folder="fixture",status="running",build="9218157",role="host")
        for name in ("after", "add", "draw", "poll", "refresh_now", "title", "button",
                     "box", "oval", "txt", "tag", "switch"):
            setattr(p, name, Mock())
        self.enterContext(patch.object(ui,"icon"))
        self.confirm = self.enterContext(patch.object(ui.messagebox,"askokcancel",return_value=True))
        self.launch = self.enterContext(patch.object(ui.threading,"Thread"))
        self.recent = self.enterContext(patch.object(ui.steam_events,"recent"))
        self.pause = self.enterContext(patch.object(ui.bl2_offline,"inspect"))
        self.offline = self.enterContext(patch.object(ui.bl2_offline,"go_offline"))
        self.ticket = party_exit.Ticket("Sanctuary",(),7,(1,2,3),(),(6,))
        self.inspect = self.enterContext(patch.object(party_exit,"inspect",
                              return_value=("Verso Sanctuary · Compagni nei menu 1",self.ticket)))
        self.attempt = self.enterContext(patch.object(party_exit,"attempt",return_value="Comando inviato."))

    def refresh(self):
        p = self.p
        p.steam_event,p.offline_info,p.can_offline = p.read_network(p.steam)
        return self.buttons()

    def buttons(self):
        p = self.p
        p.button.reset_mock()
        p.txt.reset_mock()
        p.session_view()
        return {call.args[3]:call.args[4] for call in p.button.call_args_list}

    def labels(self):
        return " ".join(call.args[2] for call in self.p.txt.call_args_list)

    def finish(self):
        self.launch.return_value.start.assert_called_once()
        self.launch.call_args.kwargs["target"]()
        self.p._watch_escape()

    def test_host_poll_and_render_are_read_only(self):
        buttons = self.refresh()
        self.inspect.assert_called_once_with(self.p.steam)
        self.assertEqual(set(buttons),{"Aggiorna","Cambia mappa"})
        self.assertTrue(callable(buttons["Cambia mappa"]))
        self.assertIn("Sanctuary",self.labels())
        self.assertIn("Compagni nei menu 1",self.labels())
        self.p.request_offline()
        for fn in (self.recent,self.pause,self.confirm,self.launch,self.offline,self.attempt):
            fn.assert_not_called()

    def test_key_opt_in_does_not_require_aim_and_can_be_switched_off_without_confirmation(self):
        p = self.p
        self.inspect.return_value = ("Mira all’uscita.",None)
        self.assertIsNone(self.refresh()["Cambia mappa"])
        self.assertIn("Spostamento con E",self.labels())
        self.assertIsNone(p.exit_key_pid)
        self.assertFalse(p.switch.call_args.args[2])
        toggle = p.switch.call_args.args[3]
        self.confirm.return_value = False
        toggle()
        self.assertIsNone(p.exit_key_pid)
        self.assertEqual(self.confirm.call_args.kwargs["default"],"cancel")
        self.assertIn("senza altre conferme",self.confirm.call_args.args[1])
        self.confirm.return_value = True
        toggle()
        self.assertEqual(p.exit_key_pid,42)
        self.buttons()
        self.assertTrue(p.switch.call_args.args[2])
        toggle()
        self.assertIsNone(p.exit_key_pid)
        self.assertEqual(self.confirm.call_count,2)
        self.launch.assert_not_called()

    def test_key_skips_disabled_wrong_session_missions_and_pending_actions(self):
        p = self.p
        p.request_exit_key()
        p.exit_key_pid = 42
        for field,value in (("role","guest"),("role","solo"),("pid",43),("build","other"),("status","installed")):
            with patch.dict(p.steam,{field:value}):
                p.request_exit_key()
        for field in ("escaping","action_pending","closing","confirming","exit_pending","offline_pending"):
            with patch.object(p,field,True):
                p.request_exit_key()
        p.engine.missions_active = True
        p.request_exit_key()
        self.launch.assert_not_called()

    def test_key_operates_from_other_tab_without_opening_a_dialog_or_repeating(self):
        p = self.p
        p.page,p.exit_key_pid,p.busy = 4,42,True
        with patch.object(party_exit,"attempt_key",return_value="Caricamento rilevato.") as run:
            p.request_exit_key()
            p.request_exit_key()
            self.assertTrue(p.escaping and p.exit_key_pending)
            self.launch.assert_called_once()
            self.finish()
            run.assert_called_once()
            self.assertEqual(run.call_args.args[:2],(p.steam,p.stop_escape))
            self.assertIsNot(run.call_args.args[0],p.steam)
        self.assertEqual(p.exit_result,"E · Caricamento rilevato.")
        self.assertFalse(p.escaping or p.exit_pending or p.exit_key_pending)
        self.assertEqual(p.page,4)
        self.confirm.assert_not_called()
        self.attempt.assert_not_called()

    def test_ordinary_use_keeps_the_previous_result_and_log(self):
        p = self.p
        p.exit_key_pid,p.exit_result = 42,"Risultato precedente"
        with patch.object(party_exit,"attempt_key",return_value=""):
            p.request_exit_key()
            self.finish()
        self.assertFalse(p.escaping or p.exit_pending or p.exit_key_pending)
        self.assertEqual(p.exit_result,"Risultato precedente")
        p.add.assert_not_called()
        p.poll.assert_not_called()

    def test_close_cancels_pending_key_and_waits_for_cleanup(self):
        p = self.p
        p.exit_key_pid = 42
        with patch.object(party_exit,"attempt_key",return_value=""):
            p.request_exit_key()
            p.exit_app()
            self.assertTrue(p.stop_escape.is_set())
            p.root.destroy.assert_not_called()
            self.finish()
            p.root.destroy.assert_called_once()

    def test_guest_sees_only_notice_and_cannot_reuse_host_action(self):
        action = self.refresh()["Cambia mappa"]
        self.p.steam["role"] = "guest"
        action()
        self.assertEqual(self.refresh(),{})
        self.assertIn("Solo l’host",self.labels())
        self.p.request_offline()
        self.inspect.assert_called_once()
        for fn in (self.recent,self.pause,self.confirm,self.launch,self.attempt):
            fn.assert_not_called()

    def test_unavailable_exit_and_failed_inspection_disable_action(self):
        self.inspect.return_value = ("Mira all’uscita.",None)
        self.assertIsNone(self.refresh()["Cambia mappa"])
        self.assertIn("Mira all’uscita.",self.labels())
        for error in (ui.deathtrap.PatchError("Scambio in corso."),ValueError("private")):
            with self.subTest(error=type(error)):
                self.inspect.side_effect = error
                self.assertIsNone(self.refresh()["Cambia mappa"])
                self.assertNotIn("private",self.labels())
        self.launch.assert_not_called()

    def test_role_changes_never_reuse_steam_events_as_exits_or_the_reverse(self):
        p = self.p
        self.refresh()
        p.steam["role"] = "solo"
        self.assertIsNone(self.buttons()["Passa offline"])
        self.assertNotIn("Sanctuary",self.labels())
        self.recent.return_value = ui.steam_events.Event("Riconnesso","15:00")
        self.pause.return_value = ("Pausa",True)
        offline = self.refresh()["Passa offline"]
        p.steam["role"] = "host"
        self.assertIsNone(self.buttons()["Cambia mappa"])
        offline()
        self.confirm.assert_not_called()

    def test_stale_button_busy_panel_or_mission_automation_are_blocked(self):
        p = self.p
        action = self.refresh()["Cambia mappa"]
        for field,value in (("page",8),("busy",True),("closing",True),("action_pending",True),
                            ("can_offline",False),("confirming",True),("escaping",True),
                            ("steam_event",replace(self.ticket,label="Altra uscita"))):
            with self.subTest(field=field),patch.object(p,field,value):
                action()
        p.engine.missions_active = True
        self.assertIsNone(self.buttons()["Cambia mappa"])
        self.assertIn("missioni",self.labels())
        action()
        self.confirm.assert_not_called()
        self.launch.assert_not_called()

    def test_explicit_warning_defaults_to_cancel_and_runs_nothing(self):
        self.confirm.return_value = False
        self.refresh()["Cambia mappa"]()
        question = self.confirm.call_args.args[1]
        for item in ("Sanctuary","tutta la squadra","Accordati","PC dell’host","temporaneamente",
                     "menu","interrompere","scambi","salvataggi","DLC","Alt+Tab","15 secondi","premere E",
                     "in primo piano fino al caricamento"):
            self.assertIn(item,question)
        self.assertEqual(self.confirm.call_args.kwargs["default"],"cancel")
        self.launch.assert_not_called()
        self.assertFalse(self.p.confirming or self.p.escaping or self.p.exit_pending)

    def test_ticket_or_session_change_in_confirmation_invalidates_request(self):
        p = self.p
        for change in (lambda: setattr(p,"steam_event",None),lambda: p.steam.update(pid=51),
                       lambda: setattr(p.engine,"missions_active",True)):
            with self.subTest(change=change):
                self.confirm.side_effect = lambda *a,**kw: change() or True
                self.refresh()["Cambia mappa"]()
                self.assertFalse(p.can_offline)
        self.launch.assert_not_called()

    def test_confirmed_ticket_runs_once_and_never_switches_offline(self):
        p = self.p
        action = self.refresh()["Cambia mappa"]
        action()
        action()
        self.assertTrue(p.escaping and p.exit_pending)
        self.assertFalse(p.offline_pending or p.can_offline)
        self.assertIsNone(self.buttons()["Aggiorna"])
        self.assertIn("15 secondi",self.labels())
        p._watch_escape()
        p.after.assert_called_with(90,p._watch_escape)
        self.finish()
        self.attempt.assert_called_once_with(p.steam,self.ticket,p.stop_escape)
        self.assertIsNot(self.attempt.call_args.args[0],p.steam)
        self.offline.assert_not_called()
        self.assertEqual(p.exit_result,"Comando inviato.")
        self.assertEqual(p.offline_result,"")
        self.assertFalse(p.exit_pending or p.escaping or p.can_offline)
        self.assertIsNone(self.buttons()["Cambia mappa"])
        self.assertIn(p.exit_result,self.labels())
        p.poll.assert_called_once()

    def test_cancellation_and_error_release_the_pending_state(self):
        self.refresh()["Cambia mappa"]()
        self.buttons()["Annulla"]()
        self.assertTrue(self.p.stop_escape.is_set())
        self.attempt.side_effect = ui.deathtrap.PatchError("Uscita cambiata.")
        self.finish()
        self.assertEqual(self.p.exit_result,"Uscita cambiata.")
        self.assertFalse(self.p.exit_pending or self.p.escaping)
        self.p.poll.assert_called_once()

    def test_close_cancels_and_waits_for_worker(self):
        self.refresh()["Cambia mappa"]()
        self.p.exit_app()
        self.assertTrue(self.p.stop_escape.is_set())
        self.p.root.destroy.assert_not_called()
        self.finish()
        self.p.root.destroy.assert_called_once()
        self.p.poll.assert_not_called()
