"""Offline side mission panel tests. No windows, key events or game access."""
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
from mission_ui import MissionPanel


class MissionPanelTests(unittest.TestCase):
    def setUp(self):
        p = self.panel = MissionPanel()
        p.page, p.w, p.h = 9, 968, 650
        p.busy = p.confirming = p.escaping = p.closing = p.action_pending = False
        p.steam = {"pid": 42}
        p.engine = Mock(missions_active=False)
        p.missions_note = p.missions_offer = p.missions_last = ""
        for name in ("request_missions", "switch", "title", "txt", "box", "line", "oval", "rect"):
            setattr(p, name, Mock())

    def render(self):
        p = self.panel
        p.switch.reset_mock()
        p.txt.reset_mock()
        p.mission_view()
        p.switch.assert_called_once()
        self.assertEqual(p.switch.call_args.args[2], p.engine.missions_active)
        return p.switch.call_args.args[3]

    def labels(self):
        return [call.args[2] for call in self.panel.txt.call_args_list]

    def test_only_switch_requests_activation(self):
        p = self.panel
        for _ in range(3):
            click = self.render()
        p.request_missions.assert_not_called()
        self.assertEqual(p.title.call_args.args[0], "Missioni secondarie")
        self.assertIn("non avvia dialoghi",p.title.call_args.args[1])
        self.assertIn("Accetta secondarie", self.labels())
        self.assertIn("Nessun comando inviato", self.labels())
        for word in ("salvataggio", "primo piano", "Invio", "principali", "ricompense",
                     "cooperativa", "in sequenza", "finestra delle proposte"):
            self.assertIn(word, " ".join(self.labels()))
        click()
        p.request_missions.assert_called_once_with()
        self.assertFalse(p.engine.missions_active)

    def test_current_page_session_and_idle_state_required_to_start(self):
        p = self.panel
        click = self.render()
        for field, value in (("page", 4), ("steam", {}), ("busy", True), ("confirming", True),
                             ("escaping", True), ("action_pending", True), ("closing", True)):
            with self.subTest(field=field), patch.object(p, field, value):
                click()
                self.assertIsNone(self.render())
        p.steam = {"pid": 84}
        click()
        p.request_missions.assert_not_called()

    def test_stop_available_even_when_busy_or_disconnected(self):
        p = self.panel
        start = self.render()
        p.engine.missions_active = True
        start()
        stop = self.render()
        p.busy = True
        p.steam = {}
        self.assertIsNotNone(self.render())
        stop()
        p.request_missions.assert_called_once_with()
        p.engine.missions_active = p.busy = False
        p.steam = {"pid": 42}
        stop()
        p.request_missions.assert_called_once_with()

    def test_no_stop_from_another_page_or_during_other_actions(self):
        p = self.panel
        p.engine.missions_active = p.busy = True
        stop = self.render()
        for field,value in (("page", 7), ("confirming", True), ("escaping", True),
                            ("action_pending", True), ("closing", True)):
            with self.subTest(field=field), patch.object(p, field, value):
                stop()
                self.assertIsNone(self.render())
        p.request_missions.assert_not_called()

    def test_readouts_update_and_remain_bounded_at_both_sizes(self):
        p = self.panel
        p.missions_note = "Lettura della proposta"
        p.missions_offer = "Una proposta\n  molto lunga " * 20
        p.missions_last = "Invio non confermato"
        for p.w,p.h in ((968,650),(1120,798)):
            p.box.reset_mock()
            self.render()
            self.assertIn(p.missions_note,self.labels())
            self.assertIn(p.missions_last,self.labels())
            offer = next(c for c in p.txt.call_args_list if c.args[2].startswith("Una proposta"))
            self.assertNotIn("\n",offer.args[2])
            self.assertLessEqual(offer.kwargs["limit"], 2*offer.kwargs["wrap"])
            for call in p.box.call_args_list:
                x,y,w,h = call.args[:4]
                self.assertTrue(232 <= x < x+w <= p.w-28)
                self.assertTrue(168 <= y < y+h < p.h)
            for call in p.txt.call_args_list:
                self.assertTrue(168 <= call.args[1] < p.h-15)
        p.missions_offer = ""
        self.render()
        self.assertIn("Nessuna proposta rilevata",self.labels())
        p.request_missions.assert_not_called()
