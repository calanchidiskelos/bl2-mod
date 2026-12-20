"""Synthetic Win32 windows only. No desktop, keys or active processes."""
import ctypes as ct
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, call, patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1] / "app"))
import overlay


class PlacementTests(unittest.TestCase):
    def test_center_and_scale_in_window(self):
        bounds = overlay._placement((100,50,1700,950),(0,0,1920,1040),(16,39),1.)
        self.assertEqual(bounds,(332,81,1136,837,1.))
        x,y,w,h,scale = overlay._placement((0,0,1280,720),(0,0,1920,1040),(16,39),1.5)
        self.assertEqual(scale,.96)
        self.assertGreaterEqual(w-16,round(968*scale))
        self.assertGreaterEqual(h-39,round(650*scale))
        self.assertTrue(0 <= x < x+w <= 1280 and 0 <= y < y+h <= 720)

    def test_negative_monitor_and_small_window_keep_minimum_and_title_visible(self):
        x,y,w,h,scale = overlay._placement((-2050,-1250,-1410,-770),(-1920,-1080,0,-40),(16,40),1.)
        self.assertEqual(scale,.7)
        self.assertEqual((x,y),(-1920,-1080))
        self.assertTrue(w >= round(968*scale)+16 and h >= round(650*scale)+40)
        self.assertLessEqual(x+w,0)
        self.assertLessEqual(y+h,-40)

    def test_larger_monitor_uses_scale_and_clamps_bottom_right(self):
        x,y,w,h,scale = overlay._placement((4000,1000,6200,2500),(1920,0,5760,2120),(24,60),1.5)
        self.assertEqual(scale,1.5)
        self.assertEqual((w,h),(1704,1257))
        self.assertEqual((x+w,y+h),(5760,2120))


class OverlayTests(unittest.TestCase):
    panel, game, foreign, modal = 44, 55, 66, 77

    def setUp(self):
        self.root = Mock()
        self.root.after.return_value = "callback"
        self.root.winfo_id.return_value = 40
        self.root.winfo_fpixels.return_value = 96.
        self.root.grab_current.return_value = None
        self.dashboard = SimpleNamespace(steam={"pid":12,"status":"running"},pin=False,
                                         confirming=False,escaping=False,action_pending=False,
                                         closing=False,tell=Mock(),s=1.,fonts={1:"old"})
        self.api = Mock(spec=["GetForegroundWindow","SetForegroundWindow","IsWindowEnabled",
            "IsWindowVisible","IsIconic","ShowWindow","GetAsyncKeyState","GetAncestor",
            "GetWindowThreadProcessId","GetWindow","GetWindowTextW","EnumWindows",
            "GetWindowRect","GetClientRect","MonitorFromWindow","GetMonitorInfoW","SetWindowPos"])
        self.enterContext(patch.object(overlay,"os",SimpleNamespace(name="nt",getpid=lambda:9)))
        self.enterContext(patch.object(overlay.ct,"WinDLL",create=True,return_value=self.api))
        self.enterContext(patch.object(overlay.ct,"WINFUNCTYPE",create=True,new=ct.CFUNCTYPE))
        self.focus = self.panel
        self.owners = {self.panel:9,self.game:12,self.foreign:100,self.modal:9}
        self.title = "Borderlands 2 (32-bit, DX9)"
        self.pressed = 0
        self.minimized = set()
        self.disabled = set()
        self.bounds = {self.panel:(100,100,1236,937),self.game:(-1600,0,-320,720)}
        self.api.GetAncestor.return_value = self.panel
        self.api.GetForegroundWindow.side_effect = lambda:self.focus
        self.api.GetWindow.return_value = 0
        self.api.GetWindowThreadProcessId.side_effect = self.owner
        self.api.GetWindowTextW.side_effect = self.caption
        self.api.EnumWindows.side_effect = lambda fn,param:all(fn(hwnd,param) for hwnd in self.owners)
        self.api.IsWindowEnabled.side_effect = lambda hwnd:hwnd not in self.disabled
        self.api.IsWindowVisible.return_value = True
        self.api.IsIconic.side_effect = self.minimized.__contains__
        self.api.GetAsyncKeyState.side_effect = lambda vk:self.pressed
        self.api.SetForegroundWindow.side_effect = self.activate
        self.api.MonitorFromWindow.return_value = 1
        self.api.GetMonitorInfoW.side_effect = self.monitor
        self.api.GetWindowRect.side_effect = self.rect
        self.api.GetClientRect.side_effect = self.client
        self.api.ShowWindow.side_effect = self.show
        self.api.SetWindowPos.return_value = True
        self.overlay = overlay.Overlay(self.root,self.dashboard)
        self.overlay.start()

    def owner(self, hwnd, ptr):
        ptr._obj.value = self.owners.get(hwnd,0)
        return int(hwnd in self.owners)

    def caption(self, hwnd, buffer, _):
        buffer.value = self.title
        return len(buffer.value)

    def activate(self, hwnd):
        self.focus = hwnd
        return True

    def monitor(self, _, ptr):
        ptr._obj.work.left,ptr._obj.work.top,ptr._obj.work.right,ptr._obj.work.bottom = -1920,0,0,1040
        return True

    def rect(self, hwnd, ptr):
        r = ptr._obj
        r.left,r.top,r.right,r.bottom = self.bounds[hwnd]
        return True

    def client(self, hwnd, ptr):
        x,y,right,bottom = self.bounds[hwnd]
        ptr._obj.right,ptr._obj.bottom = right-x-16,bottom-y-39
        return True

    def show(self, hwnd, mode):
        self.assertEqual(hwnd,self.panel)
        if mode == 7:
            self.minimized.add(hwnd)
        elif mode == 4:
            self.minimized.discard(hwnd)
        else:
            self.fail("Only nonactivating show modes are allowed")

    def tick(self, down=False):
        self.pressed = -32768 if down else 0
        self.overlay._tick()

    def test_no_game_normal_window_and_no_keyboard_query(self):
        for state in ({},{"pid":None,"status":"installed"},{"status":"updating","pid":12},
                      {"status":"running","pid":True},{"status":"running","pid":9}):
            self.dashboard.steam = state
            self.tick(True)
        self.api.EnumWindows.assert_not_called()
        self.api.GetAsyncKeyState.assert_not_called()
        self.api.SetWindowPos.assert_not_called()
        self.api.ShowWindow.assert_not_called()
        self.dashboard.tell.assert_not_called()

    def test_start_centers_and_explains_f8_without_taking_focus(self):
        self.focus = self.game
        self.tick()
        self.tick()
        self.api.SetForegroundWindow.assert_not_called()
        self.api.ShowWindow.assert_not_called()
        self.dashboard.tell.assert_called_once()
        self.assertIn("F8",self.dashboard.tell.call_args.args[0])
        self.assertTrue(self.api.SetWindowPos.call_args_list[0].args[2] < 0)
        self.assertEqual(self.dashboard.s,.96)
        self.assertFalse(self.dashboard.fonts)
        self.root.minsize.assert_called_once_with(round(968*.96),round(650*.96))
        self.api.EnumWindows.assert_called_once()

    def test_f8_held_only_toggles_once_then_release_and_press(self):
        self.tick()
        self.tick(True)
        self.tick(True)
        self.assertEqual(self.focus,self.game)
        self.assertIn(self.panel,self.minimized)
        self.tick()
        self.tick(True)
        self.tick(True)
        self.assertNotIn(self.panel,self.minimized)
        self.assertEqual(self.focus,self.panel)
        self.assertEqual(self.api.ShowWindow.call_args_list,[call(self.panel,7),call(self.panel,4)])
        self.assertEqual(self.api.SetForegroundWindow.call_args_list,[call(self.game),call(self.panel)])
        self.assertEqual(self.api.GetAsyncKeyState.call_args_list,[call(0x77)]*6)
        self.assertTrue(all(c.args[0] == self.panel for c in self.api.SetWindowPos.call_args_list))

    def test_other_app_and_dialog_are_not_hotkey_targets(self):
        self.focus = self.foreign
        self.tick()
        self.tick(True)
        self.focus = self.modal
        self.tick(True)
        self.api.GetAsyncKeyState.assert_not_called()
        self.api.SetWindowPos.assert_not_called()
        self.focus = self.game
        self.tick(True)
        self.api.ShowWindow.assert_not_called()
        self.api.SetForegroundWindow.assert_not_called()

    def test_own_modal_grabs_and_pending_actions_block_toggle(self):
        self.tick()
        self.api.GetAsyncKeyState.reset_mock()
        for flag in ("confirming","escaping","action_pending"):
            with patch.object(self.dashboard,flag,True):
                self.tick(True)
        self.root.grab_current.return_value = Mock()
        self.tick(True)
        self.root.grab_current.return_value = None
        self.disabled.add(self.panel)
        self.tick(True)
        self.api.GetAsyncKeyState.assert_not_called()
        self.disabled.clear()
        self.tick(True)
        self.api.ShowWindow.assert_not_called()
        self.api.SetForegroundWindow.assert_not_called()

    def test_mismatched_title_or_owner_and_minimized_game_are_ignored(self):
        self.title = "Launcher"
        self.tick()
        self.title = "Borderlands 2"
        self.owners[self.game] = 200
        self.tick()
        self.owners[self.game] = 12
        self.minimized.add(self.game)
        self.tick(True)
        self.api.GetAsyncKeyState.assert_not_called()
        self.api.ShowWindow.assert_not_called()

    def test_focus_change_between_key_read_and_hide_is_safe(self):
        self.tick()
        def switch(_):
            self.focus = self.foreign
            return -32768
        self.api.GetAsyncKeyState.side_effect = switch
        self.tick()
        self.api.SetForegroundWindow.assert_not_called()
        self.api.ShowWindow.assert_not_called()

    def test_escape_releases_temporary_pin_while_returning_to_the_game(self):
        self.tick()
        self.dashboard.escaping = True
        self.tick()
        self.assertEqual(self.api.SetWindowPos.call_args.args[1],-2)

    def test_focus_change_releases_only_the_temporary_topmost_setting(self):
        self.tick()
        self.focus = self.foreign
        self.tick()
        self.assertEqual(self.api.SetWindowPos.call_args.args[1],-2)
        self.dashboard.pin = True
        self.api.SetWindowPos.reset_mock()
        self.focus = self.panel
        self.tick()
        self.focus = self.foreign
        self.tick()
        self.api.SetWindowPos.assert_not_called()

    def test_game_exit_restores_minimized_panel_without_stealing_focus(self):
        self.tick()
        self.tick(True)
        self.focus = self.foreign
        self.api.SetForegroundWindow.reset_mock()
        self.dashboard.steam = {"status":"installed","pid":None}
        self.tick()
        self.tick()
        self.assertNotIn(self.panel,self.minimized)
        self.assertEqual(self.dashboard.s,1.)
        self.assertEqual(self.api.SetWindowPos.call_args.args[2:6],(100,100,1136,837))
        self.api.SetForegroundWindow.assert_not_called()
        self.assertEqual(self.focus,self.foreign)

    def test_lost_game_window_restores_panel_even_before_steam_check(self):
        self.focus = self.game
        self.tick()
        self.tick(True)
        self.owners.pop(self.game)
        self.tick()
        self.assertNotIn(self.panel,self.minimized)
        self.api.SetForegroundWindow.assert_not_called()

    def test_start_stop_are_idempotent_and_stop_cancels_callback(self):
        self.overlay.start()
        self.root.after.assert_called_once()
        self.tick()
        self.tick(True)
        self.overlay.stop()
        self.overlay.stop()
        self.root.after_cancel.assert_called_once_with("callback")
        self.assertNotIn(self.panel,self.minimized)
        self.api.GetAsyncKeyState.reset_mock()
        self.tick(True)
        self.api.GetAsyncKeyState.assert_not_called()
