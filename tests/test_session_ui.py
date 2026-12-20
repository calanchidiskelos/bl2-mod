"""Headless tests of the external session panel, without input or a game process."""
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
import session_ui as ui


class SessionPanelTests(unittest.TestCase):
    def setUp(self):
        self.panel = p = ui.SessionPanel()
        p.root = Mock()
        p.init_session()
        p.page = 5
        p.confirming = p.busy = False
        p.steam = {"folder": "fixture", "pid": 42}
        p.revision = 0
        p.can_offline = True
        p.w, p.h = 968, 650
        for name in ("after", "add", "draw", "poll", "refresh_now", "title", "button",
                     "box", "oval", "txt", "tag"):
            setattr(p, name, Mock())
        self.enterContext(patch.object(ui, "icon"))
        self.confirm = self.enterContext(patch.object(ui.messagebox, "askokcancel", return_value=True))
        self.launch = self.enterContext(patch.object(ui.threading, "Thread"))
        self.offline = self.enterContext(patch.object(ui.bl2_offline, "go_offline", return_value="OK"))
        self.event = ui.steam_events.Event("Accesso a Steam registrato", "12:04")
        self.recent = self.enterContext(patch.object(ui.steam_events, "recent", return_value=self.event))
        self.inspect = self.enterContext(patch.object(ui.bl2_offline, "inspect", return_value=("Pausa", True)))

    def test_passive_poll_reads_only_game_and_steam_history(self):
        p = self.panel
        self.assertEqual(p.read_network(p.steam), (self.event, "Pausa", True))
        self.inspect.assert_called_once_with(p.steam)
        self.recent.assert_called_once_with()
        self.confirm.assert_not_called()
        self.launch.assert_not_called()
        self.offline.assert_not_called()

    def test_missing_history_and_blocked_pause_do_not_offer_an_action(self):
        p = self.panel
        self.recent.side_effect = OSError
        self.inspect.side_effect = ui.deathtrap.PatchError("Menu indisponibile")
        p.steam_event, p.offline_info, p.can_offline = p.read_network(p.steam)
        self.assertIsNone(p.steam_event)
        self.assertEqual(p.offline_info, "Menu indisponibile")
        p.session_view()
        self.assertEqual([(c.args[3], c.args[4]) for c in p.button.call_args_list],
                         [("Aggiorna", p.refresh_now), ("Passa offline", None)])
        self.assertTrue(any("Creazione sessione online" in c.args[2] for c in p.txt.call_args_list))
        p.request_offline()
        self.confirm.assert_not_called()
        self.launch.assert_not_called()

    def test_offline_action_requires_current_panel_available_session_and_idle_state(self):
        for name, value in (("page", 4), ("steam", {"pid": 42}), ("steam", {"folder": "fixture"}),
                            ("can_offline", False), ("confirming", True), ("escaping", True),
                            ("offline_pending", True)):
            with self.subTest(name=name), patch.object(self.panel, name, value):
                self.panel.request_offline()
        self.confirm.assert_not_called()
        self.launch.assert_not_called()

    def test_cancel_is_the_default_and_starts_no_action(self):
        self.confirm.return_value = False
        self.panel.request_offline()
        self.assertEqual(self.confirm.call_args.kwargs["default"], "cancel")
        self.launch.assert_not_called()
        self.assertFalse(self.panel.offline_pending or self.panel.confirming)

    def test_explicit_action_runs_once_and_returns_to_passive_monitoring(self):
        p = self.panel
        p.request_offline()
        p.request_offline()
        self.confirm.assert_called_once()
        self.launch.return_value.start.assert_called_once()
        self.assertTrue(p.offline_pending and p.escaping)
        self.launch.call_args.kwargs["target"]()
        self.offline.assert_called_once_with("fixture", 42, p.stop_escape)
        p._watch_escape()
        self.assertEqual(p.offline_result, "OK")
        self.assertFalse(p.offline_pending or p.escaping or p.can_offline)
        p.poll.assert_called_once()

    def test_pending_action_can_be_interrupted_and_error_is_visible(self):
        p = self.panel
        p.request_offline()
        p.session_view()
        buttons = {call.args[3]: call.args[4] for call in p.button.call_args_list}
        self.assertIsNone(buttons["Aggiorna"])
        self.assertNotIn("Passa offline", buttons)
        buttons["Annulla"]()
        self.assertTrue(p.stop_escape.is_set())
        self.offline.side_effect = ui.deathtrap.PatchError("Interrotto")
        self.launch.call_args.kwargs["target"]()
        p._watch_escape()
        self.assertEqual(p.offline_result, "Interrotto")
        self.assertFalse(p.escaping)
        p.add.assert_called_with("Interrotto")

    def test_closing_while_pending_waits_for_worker(self):
        p = self.panel
        p.request_offline()
        p.exit_app()
        self.assertTrue(p.stop_escape.is_set())
        p.root.destroy.assert_not_called()
        self.launch.call_args.kwargs["target"]()
        p._watch_escape()
        p.root.destroy.assert_called_once()
        p.poll.assert_not_called()


class NoclipPanelTests(unittest.TestCase):
    """Run the worker body synchronously and simulate callbacks from Tk."""
    def setUp(self):
        self.p = p = ui.SessionPanel()
        p.root = Mock()
        p.init_session()
        p.steam = dict(pid=42,role="host",folder="fixture")
        p.confirming = p.action_pending = p.busy = False
        p.page,p.revision,p.w,p.h = 6,0,968,650
        p.can_escape = True
        for key in ("draw","after","poll","add","tell","txt","tag","button","title","oval","box","nav"):
            setattr(p,key,Mock())
        p.size = Mock(return_value=100)
        self.enterContext(patch.object(ui,"icon"))
        self.confirm = self.enterContext(patch.object(ui.messagebox,"askokcancel",return_value=True))
        self.thread = self.enterContext(patch.object(ui.threading,"Thread"))
        self.focus = self.enterContext(patch.object(ui.solo_bl2,"in_foreground",return_value=True))
        self.ghost = self.enterContext(patch.object(ui.solo_bl2,"ghost_for_escape"))
        self.narrow = self.enterContext(patch.object(ui.solo_bl2,"narrow_for_escape",return_value=True))

    def controls(self):
        p = self.p
        p.txt.reset_mock()
        p.button.reset_mock()
        p.escape_view()
        return [(call.args[3],call.args[4]) for call in p.button.call_args_list[-2:]]

    def run_worker(self):
        p = self.p
        self.assertIs(self.thread.call_args.kwargs["daemon"],False)
        with patch.object(p.stop_ghost,"wait",side_effect=lambda _:p.stop_ghost.is_set()), \
                patch.object(p.stop_escape,"wait",side_effect=lambda _:p.stop_escape.is_set()):
            self.thread.call_args.kwargs["target"]()

    def test_guest_cancel_and_stale_confirmation_never_launch(self):
        p = self.p
        open_ghost = self.controls()[1][1]
        for field,value in (("role","guest"),("role","waiting"),("pid",None)):
            with patch.dict(p.steam,{field:value}):
                open_ghost()
        self.confirm.assert_not_called()
        self.confirm.return_value = False
        open_ghost()
        self.assertEqual(self.confirm.call_args.kwargs["default"],"cancel")
        self.confirm.side_effect = lambda *a,**k:p.steam.update(pid=45) or True
        open_ghost()
        self.thread.assert_not_called()
        self.assertFalse(p.ghost_pending or p.ghost_active)

    def test_pending_cancel_has_a_separate_event_and_blocks_both_start_buttons(self):
        p = self.p
        narrow,ghost = self.controls()
        ghost[1]()
        self.assertTrue(p.ghost_pending)
        self.assertFalse(p.escaping or p.ghost_active)
        p.can_escape = True
        narrow[1]()
        ghost[1]()
        self.thread.assert_called_once()
        self.confirm.assert_called_once()
        inactive,pending = self.controls()
        self.assertEqual(inactive,("Attiva",None))
        self.assertEqual(pending[0],"Annulla")
        pending[1]()
        self.assertTrue(p.stop_ghost.is_set())
        self.assertFalse(p.stop_escape.is_set())
        self.run_worker()
        p._watch_ghost(p.ghost_events)
        self.ghost.assert_not_called()
        self.narrow.assert_not_called()
        self.assertFalse(p.ghost_active or p.ghost_pending)
        self.assertIn("annullata",p.ghost_result)
        self.assertTrue(p.escape_events.empty())

    def test_only_initial_window_focus_is_timed(self):
        p = self.p
        p.request_escape(True)
        self.focus.return_value = False
        with patch.object(ui.time,"monotonic",side_effect=[0,5,21]):
            self.run_worker()
        p._watch_ghost(p.ghost_events)
        self.assertIn("Tempo scaduto",p.ghost_result)
        self.ghost.assert_not_called()
        self.assertFalse(p.ghost_pending or p.ghost_active)

    def test_disarm_available_after_other_pages_failed_read_and_lost_focus(self):
        p = self.p
        p.request_escape(True)
        def active(folder,stop,pid,*,on_active):
            self.assertEqual((folder,stop,pid),("fixture",p.stop_ghost,42))
            p.page = 4
            on_active()
            p._watch_ghost(p.ghost_events)
            self.assertTrue(p.ghost_active)
            self.assertFalse(p.escaping or p.ghost_pending)
            self.focus.return_value = False
            p.page,p.can_escape,p.steam = 6,False,{}
            off,active = self.controls()
            self.assertEqual(off,("Attiva",None))
            self.assertEqual(active[0],"Disattiva")
            active[1]()
            self.assertTrue(stop.is_set())
            self.assertIsNone(self.controls()[1][1])
            return True
        self.ghost.side_effect = active
        self.run_worker()
        p._watch_ghost(p.ghost_events)
        self.thread.return_value.join.assert_called_once()
        self.assertFalse(p.ghost_pending or p.ghost_active or p.escaping)
        self.assertIn("ripristinate",p.ghost_result)
        p.tell.assert_called_once_with(p.ghost_result)

    def test_report_errors_without_stealing_focus_and_ignore_stale_callbacks(self):
        p = self.p
        p.request_escape(True)
        old = p.ghost_events
        cancel = self.controls()[1][1]
        self.ghost.side_effect = ui.deathtrap.PatchError("Partita cambiata.")
        self.run_worker()
        p._watch_ghost(old)
        self.assertTrue(p.ghost_error)
        self.controls()
        self.assertTrue(any("Partita cambiata" in call.args[2] for call in p.txt.call_args_list))
        p.can_escape = True
        p.request_escape(True)
        cancel()
        old.put(("end","Stale"))
        p._watch_ghost(old)
        self.assertFalse(p.stop_ghost.is_set())
        self.assertTrue(p.ghost_pending)
        self.assertFalse(p.ghost_result or p.ghost_error)

    def test_close_waits_for_noclip_even_with_a_network_callback(self):
        p = self.p
        p.request_escape(True)
        p.escaping = p.exit_pending = p.exit_key_pending = True
        p.escape_events.put(("end",""))
        p.exit_app()
        self.assertTrue(p.stop_escape.is_set() and p.stop_ghost.is_set())
        p._watch_escape()
        p.root.destroy.assert_not_called()
        self.run_worker()
        p._watch_ghost(p.ghost_events)
        self.thread.return_value.join.assert_called_once()
        p.root.destroy.assert_called_once()
        p.poll.assert_not_called()

    def test_close_during_active_noclip_joins_worker_and_waits_for_other_actions(self):
        p = self.p
        def active(folder,stop,pid,*,on_active):
            on_active()
            p._watch_ghost(p.ghost_events)
            p.action_pending = True
            p.exit_app()
            self.assertTrue(stop.is_set())
            p.root.destroy.assert_not_called()
            return True
        self.ghost.side_effect = active
        p.request_escape(True)
        self.run_worker()
        p._watch_ghost(p.ghost_events)
        self.thread.return_value.join.assert_called_once()
        p.root.destroy.assert_not_called()
        p.action_pending = False
        p._close_after_workers()
        p._close_after_workers()
        p.root.destroy.assert_called_once()

    def test_original_narrow_mode_uses_its_own_timer_and_interrupt_button(self):
        p = self.p
        self.controls()[0][1]()
        self.assertIn("8 secondi",self.confirm.call_args.args[1])
        self.assertTrue(p.escaping)
        self.assertFalse(p.ghost_pending or p.ghost_active)
        self.controls()
        self.assertTrue(any(c.args[3]=="Interrompi" for c in p.button.call_args_list))
        self.run_worker()
        self.narrow.assert_called_once_with("fixture",p.stop_escape,42)
        self.ghost.assert_not_called()
        p._watch_escape()
        p._watch_escape()
        self.assertFalse(p.escaping)
