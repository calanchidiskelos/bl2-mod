"""Fixture-only tests. No game, desktop, network, or live input is used."""
from contextlib import nullcontext
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
import bl2_offline as offline
from deathtrap import PatchError


class MenuFixture:
    """A solo player with a pause menu and an optional network submenu."""
    pid = 77

    def __init__(self):
        self.opened = True
        self.current = self.cursor = 3
        self.actions = []
        self.player = Mock(return_value=(11, 22, 33))
        self.types = {44: "WillowGFxUIManager", 55: "PauseGFxMovie",
                      66: "NetworkOptionsGFxMovie", 77: "NetworkOptionsGFxObject"}

    def _uint(self, address):
        return {11+0x11C8: 44, 55+0x3B8: 66 if self.opened else 0,
                66+0x264: 77, 66+0x268: 55, 77+0x78: 1}[address]

    def _class(self, obj):
        return self.types[obj]

    def _unpack(self, layout, address):
        stack = (66, 55) if self.opened else (55,)
        return {("III", 44+0x58): (88, len(stack), 4),
                (f"{len(stack)}I", 88): stack}[layout, address]

    def rows(self):
        return self.current, self.cursor

    def press(self, action):
        self.actions.append(action)
        if action == "network":
            self.opened = True
        elif action == "next":
            self.cursor += 1
        elif action == "select":
            self.current = self.cursor
        else:
            raise AssertionError(action)


class OfflineTests(unittest.TestCase):
    def setUp(self):
        self.game = MenuFixture()
        self.stop = Mock()
        self.stop.is_set.return_value = self.stop.wait.return_value = False
        self.enterContext(patch.object(offline.live, "_session", return_value=nullcontext(self.game)))
        self.focus = self.enterContext(patch.object(offline.live, "in_foreground", return_value=True))
        self.window = self.enterContext(patch.object(offline, "_GameWindow", return_value=self.game))

    def run_action(self):
        return offline.go_offline("fixture", 77, self.stop)

    def test_passive_poll_never_opens_window(self):
        for self.game.opened in (False, True):
            self.assertTrue(offline.inspect({"folder": "fixture", "pid": 77})[1])
        self.assertFalse(offline.inspect({"folder": "fixture", "pid": 99})[1])
        self.assertFalse(offline.inspect({"pid": None})[1])
        self.window.assert_not_called()
        self.assertEqual(self.game.actions, [])

    def test_lan_to_offline(self):
        self.assertEqual(self.run_action(), offline._RESULT)
        self.assertEqual(self.game.actions, ["next", "select"])

    def test_from_pause_first_row_to_offline(self):
        self.game.opened = False
        self.game.current = self.game.cursor = 0
        self.assertEqual(self.run_action(), offline._RESULT)
        self.assertEqual(self.game.actions, ["network"] + ["next"] * 4 + ["select"])

    def test_offline_tick_overrides_cursor(self):
        self.game.current, self.game.cursor = 4, 0
        self.assertEqual(self.run_action(), offline._ALREADY)
        self.assertEqual(self.game.actions, [])

    def test_cursor_on_offline_does_not_mean_already_selected(self):
        self.game.cursor = 4
        self.assertEqual(self.run_action(), offline._RESULT)
        self.assertEqual(self.game.actions, ["select"])

    def test_no_selection_with_missing_or_moving_markers(self):
        for frames in ([(None, 4)] * 2, [(3, None)] * 2, [(3, 3), (3, 4)]):
            with self.subTest(frames=frames), patch.object(self.game, "rows", side_effect=frames):
                with self.assertRaises(PatchError):
                    self.run_action()
                self.assertEqual(self.game.actions, [])

    def test_refuses_changed_screen_or_player_before_confirmation(self):
        for change in ("menu", "pawn", "player_joined"):
            self.game = MenuFixture()
            self.window.return_value = self.game
            def screen_change(action):
                self.game.actions.append(action)
                self.game.cursor = 4
                if change == "menu":
                    self.game.types[66] = "OtherMovie"
                elif change == "pawn":
                    self.game.player.return_value = (11, 23, 33)
                else:
                    self.game.player.side_effect = PatchError("Secondo giocatore")
            self.game.press = screen_change
            with self.subTest(change=change), patch.object(
                    offline.live, "_session", return_value=nullcontext(self.game)):
                with self.assertRaises(PatchError):
                    self.run_action()
                self.assertEqual(self.game.actions, ["next"])

    def test_cancel_before_focus_and_while_navigating(self):
        self.focus.return_value = False
        self.stop.wait.return_value = True
        with self.assertRaises(PatchError):
            self.run_action()
        self.window.assert_not_called()
        self.focus.return_value = True
        self.stop.wait.side_effect = lambda _: bool(self.game.actions)
        with self.assertRaises(PatchError):
            self.run_action()
        self.assertEqual(self.game.actions, ["next"])

    def test_focus_timeout(self):
        self.focus.return_value = False
        with patch.object(offline, "time") as clock:
            clock.monotonic.side_effect = [0, 19, 20]
            self.assertIn("Tempo scaduto", self.run_action())
        self.window.assert_not_called()
        self.assertEqual(self.game.actions, [])

    def test_unverified_selection_is_not_reported_as_success(self):
        self.game.cursor = 4
        self.game.press = self.game.actions.append
        self.assertEqual(self.run_action(), offline._UNCONFIRMED)
        self.assertEqual(self.game.actions, ["select"])


class PixelTests(unittest.TestCase):
    def setUp(self):
        # Bypass the Windows constructor. All window/DC functions are fakes.
        self.win = win = object.__new__(offline._GameWindow)
        win.window, win.pid = 2, 77
        win.focus = Mock(return_value=2)
        win.dimensions = (1280, 720)

        def owner(hwnd, pid):
            pid._obj.value = 77
            return True

        def rect(hwnd, box):
            box._obj.right, box._obj.bottom = win.dimensions
            return True

        win.owner, win.rect = owner, rect
        for name in ("post", "getdc", "release", "memory", "bitmap", "select", "delete",
                     "deletedc", "copy", "pixel"):
            setattr(win, name, Mock(return_value=1))

    def test_lost_focus_and_wrong_aspect_never_post(self):
        self.win.focus.return_value = 3
        with self.assertRaises(PatchError):
            self.win.press("select")
        self.win.focus.return_value = 2
        for self.win.dimensions in [(1024, 768), (960, 540)]:
            with self.assertRaises(PatchError):
                self.win.press("select")
        self.win.post.assert_not_called()

    def test_minimum_16_9_and_larger_scaled_rows(self):
        for width, height in ((1280, 720), (1600, 900), (1920, 1080)):
            self.win.dimensions = width, height
            def scaled(x, y):
                return (round(x*width/1600)-round(582*width/1600),
                        round(y*height/900)-round(212*height/900))
            mark = {scaled(x, 332+dy) for x in (590, 592, 594, 596) for dy in (-1, 1)}
            bar = {scaled(x, 368+dy) for x in (859, 931, 983) for dy in (-4, 3)}
            self.win.pixel.side_effect = lambda dc, x, y: 0x00CDFF if (x, y) in mark | bar else 0
            with self.subTest(width=width):
                self.assertEqual(self.win.rows(), (3, 4))

    def test_ambiguous_or_large_solid_blocks_are_not_ticks(self):
        def repeated(x, y):
            return 0x00CDFF if 590 <= x <= 596 and min(abs(y-332), abs(y-368)) <= 2 else 0
        self.assertEqual(offline._rows(repeated), (None, None))
        self.assertEqual(offline._rows(lambda x, y: 0x00CDFF), (None, None))
        self.assertEqual(offline._rows(lambda x, y: 0xFFFFFFFF), (None, None))
