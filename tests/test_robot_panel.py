"""Exercise Deathtrap proposals without a window or game connection."""
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
from deathtrap import Tuning, State, DEFAULT
from robot_ui import RobotPanel


class ProposalTests(unittest.TestCase):
    def setUp(self):
        panel = self.panel = RobotPanel()
        panel.bind = Mock()
        panel.draw = Mock()
        panel.request_tuning = Mock()
        panel.init_robot()

    def test_initial_proposal_only(self):
        panel = self.panel
        for _ in range(3):
            panel.update_live(State(DEFAULT, ""))
            panel.update_robot(State(DEFAULT, ""))
        for mode in ("live", "file"):
            panel.robot_mode = mode
            self.assertEqual(panel.tuning, Tuning(100, 100, 10))
            self.assertEqual(panel._current(), DEFAULT)
        panel.request_tuning.assert_not_called()

    def test_existing_tuning_and_separate_modes(self):
        panel = self.panel
        existing = Tuning(23, 12, 14)
        panel.update_live(State(existing, ""))
        self.assertEqual(panel.tuning, existing)
        panel.tuning = Tuning(50, 20, 13)
        panel.update_live(State(existing, ""))
        self.assertEqual(panel.tuning, Tuning(50, 20, 13))
        panel._choose_mode("file")
        panel.update_robot(State(DEFAULT, ""))
        self.assertEqual(panel.tuning, Tuning(100, 100, 10))
        panel.request_tuning.assert_not_called()

    def test_discard_stays_at_stock(self):
        panel = self.panel
        panel.update_live(State(DEFAULT, ""))
        panel._discard_robot()
        panel.update_live(None)
        panel.update_live(State(DEFAULT, ""))
        self.assertEqual(panel.tuning, DEFAULT)
        panel.request_tuning.assert_not_called()
