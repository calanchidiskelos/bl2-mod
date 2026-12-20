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
