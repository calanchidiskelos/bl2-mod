"""Canvas input in isolation. No SDK, UI or keyboard access."""
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
import unittest


path = Path(__file__).resolve().parents[1]/"app"/"ingame"/"panel_input.py"
spec = spec_from_file_location("_test_panel_input", path)
controls = module_from_spec(spec)
spec.loader.exec_module(controls)


class PanelInputTests(unittest.TestCase):
    def setUp(self):
        self.ui = controls.PanelInput()

    def press(self, name):
        handled, action = self.ui.key(name, 0)
        self.assertTrue(handled)
        self.assertEqual(self.ui.key(name, 1), (True, ""))
        return action

    def test_closed_ignores_f8_keyboard_mouse_and_gamepad(self):
        self.assertFalse(self.ui.opened)
        self.assertIsNone(self.ui.cursor)
        for key in ("F8", "LeftMouseButton", "E", "XboxTypeS_A", "MouseScrollUp"):
            for event in (0, 2, 1):
                self.assertEqual(self.ui.key(key, event), (False, ""))
        self.assertFalse(self.ui.axis("MouseX", 9.))
        self.assertFalse(self.ui.axis("XboxTypeS_RightX", 1.))

    def test_show_clamps_preference_and_clears_mouse_each_page(self):
        self.ui.show(5, 6)
        self.assertTrue(self.ui.opened)
        self.assertEqual(self.ui.index, 4)
        self.assertTrue(self.ui.axis("MouseX", 5))
        self.assertEqual(self.ui.cursor, (385., 417.))
        self.ui.show(3, -9)
        self.assertEqual(self.ui.index, 0)
        self.assertIsNone(self.ui.cursor)
        self.assertEqual(self.press("LeftMouseButton"), "")
        self.ui.show(0)
        self.assertEqual(self.press("Down"), "")
        self.assertEqual(self.press("Enter"), "")
        self.assertEqual(self.press("Escape"), "back")
        self.assertEqual(self.press("F8"), "close")

    def test_navigation_wraps_selects_once_and_back_is_distinct_from_close(self):
        self.ui.show(3)
        for key, index in (("Up", 2), ("Down", 0), ("Right", 1), ("Left", 0),
                           ("XboxTypeS_DPad_Down", 1), ("Gamepad_DPad_Up", 0)):
            self.assertEqual(self.press(key), "")
            self.assertEqual(self.ui.index, index)
        for key in ("Enter", "NumPadEnter", "SpaceBar", "XboxTypeS_A", "Gamepad_FaceButton_Bottom"):
            self.assertEqual(self.press(key), "select")
        for key in ("Escape", "XboxTypeS_B", "Gamepad_FaceButton_Right", "RightMouseButton"):
            self.assertEqual(self.press(key), "back")
        self.assertEqual(self.press("F8"), "close")

    def test_numeric_shortcuts_target_visible_rows_and_require_new_press(self):
        self.ui.show(5)
        for n, word in enumerate(("One", "Two", "Three", "Four", "Five"), 1):
            for key in (word, "NumPad"+word, str(n), "NumPad"+str(n)):
                self.ui.axis("MouseX", 3)
                self.assertEqual(self.ui.key(key, 0), (True, "number"))
                self.assertEqual(self.ui.index, n-1)
                self.assertIsNone(self.ui.cursor)
                self.assertEqual(self.ui.key(key, 2), (True, ""))
                self.assertEqual(self.ui.key(key, 0), (True, ""))
                self.assertEqual(self.ui.key(key, 1), (True, ""))
        self.ui.show(2)
        for key in ("Three", "NumPadFour", "5", "Zero", "NumPad0", "Six"):
            self.assertEqual(self.press(key), "")
            self.assertEqual(self.ui.index, 0)
        self.assertEqual(self.ui.key("Two", 0), (True, "number"))
        self.ui.close()
        self.assertEqual(self.ui.key("Two", 1), (True, ""))

    def test_repeats_never_confirm_new_page_or_duplicate_actions(self):
        self.ui.show(3)
        self.assertEqual(self.ui.key("Down", 0), (True, ""))
        self.assertEqual(self.ui.key("Down", 2), (True, ""))
        self.assertEqual(self.ui.index, 2)
        self.ui.key("Down", 1)
        self.assertEqual(self.ui.key("Enter", 0), (True, "select"))
        self.ui.show(2)
        for event in (0, 2, 2, 3, 1):
            self.assertEqual(self.ui.key("Enter", event), (True, ""))
        self.assertEqual(self.press("Enter"), "select")

    def test_mouse_relative_y_is_inverted_and_clamped_to_panel(self):
        self.ui.show(5)
        self.assertTrue(self.ui.axis("MouseY", -62))
        self.assertEqual(self.ui.cursor, (380., 231.))
        self.assertEqual(self.ui.index, 1)
        self.assertEqual(self.press("LeftMouseButton"), "select")
        self.ui.axis("MouseX", -10000)
        self.ui.axis("MouseY", -10000)
        self.assertEqual(self.ui.cursor, (0., 559.))
        self.assertEqual(self.press("LeftMouseButton"), "")
        self.ui.axis("MouseX", 10000)
        self.ui.axis("MouseY", 10000)
        self.assertEqual(self.ui.cursor, (759., 0.))
        self.assertEqual(self.press("LeftMouseButton"), "")

    def test_hit_boxes_exclude_gaps_margins_and_absent_rows(self):
        for x,y,valid in ((24,142,True), (736,196,True), (23,143,False), (737,195,False),
                          (380,141,False), (380,197,False), (380,203,False),
                          (380,204,True), (380,266,False)):
            with self.subTest(x=x,y=y):
                self.ui.show(2)
                self.ui.axis("MouseX", x-380)
                self.ui.axis("MouseY", 169-y)
                self.assertEqual(self.press("LeftMouseButton"), "select" if valid else "")

    def test_wheel_and_keyboard_clear_pointer_and_block_weapon_changes(self):
        self.ui.show(3)
        self.ui.axis("MouseX", 1)
        for index in (1, 2):
            self.assertEqual(self.ui.key("MouseScrollDown", 0), (True, ""))
            self.assertEqual(self.ui.index, index)
            self.assertIsNone(self.ui.cursor)
        self.assertEqual(self.press("LeftMouseButton"), "")
        self.assertEqual(self.press("MouseScrollUp"), "")
        self.assertEqual(self.ui.index, 1)
        self.assertTrue(self.ui.axis("MouseWheelAxis", 1))
        self.assertEqual(self.ui.index, 0)
        self.ui.axis("MouseX", 1)
        self.press("Down")
        self.assertIsNone(self.ui.cursor)
        self.assertEqual(self.press("LeftMouseButton"), "")

    def test_release_ownership_survives_close_without_sticky_fire(self):
        self.assertEqual(self.ui.key("LeftMouseButton", 0), (False, ""))
        self.ui.show(2)
        self.assertEqual(self.ui.key("LeftMouseButton", 2), (True, ""))
        self.assertEqual(self.ui.key("LeftMouseButton", 1), (False, ""))
        self.ui.axis("MouseX", 3)
        self.assertEqual(self.ui.key("LeftMouseButton", 0), (True, "select"))
        self.assertEqual(self.ui.key("E", 0), (True, ""))
        self.assertEqual(self.ui.key("F8", 0), (True, "close"))
        self.ui.close()
        self.assertFalse(self.ui.opened)
        self.assertIsNone(self.ui.cursor)
        for key in ("LeftMouseButton", "E", "F8"):
            self.assertEqual(self.ui.key(key, 1), (True, ""))
            self.assertEqual(self.ui.key(key, 0), (False, ""))

    def test_unrelated_axes_and_invalid_motion_never_arm_click(self):
        self.ui.show(3)
        for key, value in (("MouseX", 0), ("MouseY", float("nan")), ("MouseX", float("inf")),
                           ("XboxTypeS_RightX", 0.8), ("XboxTypeS_RightTriggerAxis", 1)):
            self.assertTrue(self.ui.axis(key, value))
            self.assertIsNone(self.ui.cursor)
        self.assertEqual(self.press("LeftMouseButton"), "")
        self.assertEqual(self.press("XboxTypeS_RightTrigger"), "")

    def test_alt_tab_passes_even_if_alt_predated_the_panel(self):
        for alt in ("LeftAlt", "RightAlt"):
            self.assertEqual(self.ui.key(alt, 0), (False, ""))
            self.ui.show(3)
            for event in (0,2,1):
                self.assertEqual(self.ui.key("Tab", event), (False, ""))
            self.assertEqual(self.ui.key(alt, 1), (False, ""))
            self.assertEqual(self.press("Tab"), "")


if __name__ == "__main__":
    unittest.main()
