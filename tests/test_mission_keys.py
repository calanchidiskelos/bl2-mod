"""Mocked message queue only. No desktop, process or input access."""
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, call, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
import mission_keys as keys
from deathtrap import PatchError


class MissionKeysTests(unittest.TestCase):
    def setUp(self):
        self.window, self.pid, self.thread = 0x90001, 543, 927
        self.api = Mock(spec=["GetForegroundWindow", "GetWindowThreadProcessId",
                              "GetAsyncKeyState", "PostMessageW"])
        self.api.GetForegroundWindow.return_value = self.window
        self.api.GetWindowThreadProcessId.side_effect = self.owner
        self.api.GetAsyncKeyState.return_value = 0
        self.post = self.api.PostMessageW
        self.post.return_value = 1
        self.dll = self.enterContext(patch.object(keys.ct, "WinDLL", create=True, return_value=self.api))

    def owner(self, window, result):
        result._obj.value = self.pid
        return self.thread

    def test_check_only_observes(self):
        window = keys.MissionKeys(self.pid)
        self.assertTrue(window.check())
        self.dll.assert_called_once_with("user32", use_last_error=True)
        self.post.assert_not_called()

    def test_exact_key_pairs_on_one_window_only(self):
        window = keys.MissionKeys(self.pid)
        self.api.GetAsyncKeyState.return_value = 1  # Pressed earlier, now released
        for action, vk, bits in (("accept",13,0x001C0001), ("up",38,0x01480001), ("down",40,0x01500001)):
            with self.subTest(action=action):
                self.post.reset_mock()
                self.assertIsNone(window.press(action))
                self.assertEqual(self.post.call_args_list, [
                    call(self.window,0x100,vk,bits), call(self.window,0x101,vk,bits | 0xC0000000)])

    def test_invalid_pid_never_binds(self):
        for pid in (0,-1,None,True,"543",543.0,2**32):
            with self.subTest(pid=pid), self.assertRaises(PatchError):
                keys.MissionKeys(pid)
        self.dll.assert_not_called()
        self.post.assert_not_called()

    def test_missing_broadcast_or_wrong_owner_at_capture(self):
        for hwnd in (None,0,0xFFFF):
            self.api.GetForegroundWindow.return_value = hwnd
            with self.subTest(hwnd=hwnd), self.assertRaises(PatchError):
                keys.MissionKeys(self.pid)
        self.api.GetForegroundWindow.return_value = self.window
        with self.assertRaises(PatchError):
            keys.MissionKeys(self.pid+1)
        self.thread = 0
        with self.assertRaises(PatchError):
            keys.MissionKeys(self.pid)
        self.post.assert_not_called()

    def test_never_retargets_or_follows_changed_window_owner(self):
        window = keys.MissionKeys(self.pid)
        for hwnd in (0,self.window+1):
            self.api.GetForegroundWindow.return_value = hwnd
            with self.subTest(hwnd=hwnd), self.assertRaises(PatchError):
                window.press("accept")
        self.api.GetForegroundWindow.return_value = self.window
        self.pid += 1
        with self.assertRaises(PatchError):
            window.press("up")
        self.pid -= 1
        self.thread += 1
        with self.assertRaises(PatchError):
            window.press("down")
        self.post.assert_not_called()

    def test_focus_lost_during_guard_check(self):
        window = keys.MissionKeys(self.pid)

        def interrupt(_):
            self.api.GetForegroundWindow.return_value = self.window+1
            return 0

        self.api.GetAsyncKeyState.side_effect = interrupt
        with self.assertRaises(PatchError):
            window.press("accept")
        self.post.assert_not_called()

    def test_reject_held_keys_and_buttons_on_each_press(self):
        window = keys.MissionKeys(self.pid)
        for held in (1,2,4,5,6,8,9,13,16,17,18,27,*range(32,41),*range(160,166)):
            self.api.GetAsyncKeyState.side_effect = lambda vk: -32768 if vk == held else 0
            with self.subTest(held=held), self.assertRaises(PatchError):
                window.press("accept")
        with self.assertRaises(PatchError):
            keys.MissionKeys(self.pid)
        self.post.assert_not_called()

    def test_reject_other_actions(self):
        window = keys.MissionKeys(self.pid)
        for action in (None, [], 13, "select", "network", "left", "right", "Accept", "accept "):
            with self.subTest(action=action), self.assertRaises(PatchError):
                window.press(action)
        self.post.assert_not_called()

    def test_windows_errors_are_patch_errors(self):
        window = keys.MissionKeys(self.pid)
        self.dll.side_effect = OSError("DLL unavailable")
        with self.assertRaises(PatchError):
            keys.MissionKeys(self.pid)
        self.api.GetAsyncKeyState.side_effect = OSError("Check failed")
        with self.assertRaises(PatchError):
            window.check()
        with self.assertRaises(PatchError):
            window.press("up")
        self.post.assert_not_called()

    def test_failed_posts_are_never_retried(self):
        window = keys.MissionKeys(self.pid)
        for outcomes in ((0,), (1,0), (OSError(),), (1,OSError())):
            self.post.reset_mock()
            self.post.side_effect = outcomes
            with self.subTest(outcomes=outcomes), self.assertRaises(PatchError):
                window.press("accept")
            self.assertEqual(self.post.call_count,len(outcomes))
