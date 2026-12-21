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
        self.api.IsIconic.side_effect = lambda hwnd:hwnd in self.minimized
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

    def test_return_to_game_once_after_confirmation_without_keys_or_retries(self):
        self.tick()
        self.dashboard.action_pending = True
        self.api.GetAsyncKeyState.reset_mock()
        self.root.after.reset_mock()
        self.assertIs(self.overlay.return_to_game(12),True)
        self.assertEqual(self.focus,self.game)
        self.assertIn(self.panel,self.minimized)
        self.assertIs(self.overlay.return_to_game(12),True)
        self.api.SetForegroundWindow.assert_called_once_with(self.game)
        self.api.ShowWindow.assert_called_once_with(self.panel,7)
        self.api.GetAsyncKeyState.assert_not_called()
        self.root.after.assert_not_called()

    def test_return_to_game_rejects_foreign_focus_dialog_and_visible_panel_over_game(self):
        self.tick()
        for self.focus in (self.foreign,self.modal,None,self.game):
            self.assertIs(self.overlay.return_to_game(12),False)
        self.focus = self.panel
        self.root.grab_current.return_value = Mock()
        self.assertIs(self.overlay.return_to_game(12),False)
        self.api.SetForegroundWindow.assert_not_called()
        self.api.ShowWindow.assert_not_called()

    def test_return_to_game_requires_same_running_process_and_verified_windows(self):
        self.assertIs(self.overlay.return_to_game(12),False)
        self.tick()
        for pid in (None,True,12.,24):
            self.assertIs(self.overlay.return_to_game(pid),False)
        for condition in (patch.dict(self.dashboard.steam,pid=24),
                          patch.dict(self.dashboard.steam,status="installed"),
                          patch.object(self.dashboard,"closing",True),
                          patch.dict(self.owners,{self.game:24}),
                          patch.object(self,"title","Launcher"),
                          patch.object(self,"disabled",{self.game}),
                          patch.object(self,"minimized",{self.game})):
            with condition:
                self.assertIs(self.overlay.return_to_game(12),False)
        self.api.GetAncestor.return_value = self.modal
        self.assertIs(self.overlay.return_to_game(12),False)
        self.overlay.stop()
        self.assertIs(self.overlay.return_to_game(12),False)
        self.api.SetForegroundWindow.assert_not_called()
        self.api.ShowWindow.assert_not_called()

    def test_return_to_game_aborts_when_focus_changes_while_unpinning(self):
        self.tick()
        def switch(*args):
            self.focus = self.foreign
            return True
        self.api.SetWindowPos.side_effect = switch
        self.assertIs(self.overlay.return_to_game(12),False)
        self.api.SetForegroundWindow.assert_not_called()
        self.api.ShowWindow.assert_not_called()

    def test_failed_focus_return_leaves_panel_available_for_manual_f8(self):
        self.tick()
        self.api.SetForegroundWindow.side_effect = lambda _:False
        self.assertIs(self.overlay.return_to_game(12),False)
        self.api.SetForegroundWindow.assert_called_once_with(self.game)
        self.api.ShowWindow.assert_not_called()
        self.assertEqual(self.focus,self.panel)
        self.api.SetForegroundWindow.side_effect = self.activate
        self.tick(True)
        self.api.ShowWindow.assert_called_once_with(self.panel,7)
        self.assertEqual(self.focus,self.game)

    def enable_exit(self):
        self.focus = self.game
        self.dashboard.steam["role"] = "host"
        self.dashboard.exit_key_pid = 12
        self.dashboard.engine = SimpleNamespace(missions_active=False)
        self.dashboard.request_exit_key = Mock()
        self.dashboard.busy = True  # A background refresh must not swallow a press.
        self.e = 0
        self.api.GetAsyncKeyState.side_effect = lambda vk:{0x77:self.pressed,0x45:self.e}[vk]

    def enable_admin(self):
        self.focus = self.game
        self.admin = self.overlay.admin = Mock(spec=["execute","exit_key","cancel"])
        self.f7 = self.e = 0
        self.api.GetAsyncKeyState.side_effect = lambda vk:{
            0x77:self.pressed,0x76:self.f7,0x45:self.e}[vk]

    def test_native_console_starts_minimized_only_with_game_focus_and_f8_still_works(self):
        self.enable_admin()
        self.tick()
        self.tick()
        self.api.ShowWindow.assert_called_once_with(self.panel,7)
        self.api.SetForegroundWindow.assert_not_called()
        self.tick(True)
        self.assertNotIn(self.panel,self.minimized)
        self.assertEqual(self.focus,self.panel)
        self.api.GetAsyncKeyState.reset_mock()
        self.f7 = -32768
        self.tick()
        self.api.GetAsyncKeyState.assert_called_once_with(0x77)
        self.admin.execute.assert_not_called()

    def test_native_console_preserves_visible_foreground_panel(self):
        self.enable_admin()
        self.focus = self.panel
        self.tick()
        self.api.ShowWindow.assert_not_called()
        self.api.SetForegroundWindow.assert_not_called()
        self.dashboard.tell.assert_called_once()

    def test_f7_single_edge_per_release_from_game_even_at_main_menu(self):
        self.enable_admin()
        self.f7 = -32768
        self.tick()
        self.admin.execute.assert_not_called()
        for count in (1,2):
            self.f7 = 0
            self.tick()
            self.f7 = -32767
            self.tick()
            self.tick()
            self.assertEqual(self.admin.execute.call_args_list,[call(12)]*count)
        self.admin.exit_key.assert_not_called()
        self.admin.cancel.assert_not_called()

    def test_short_f7_tap_needs_an_armed_foreground_window(self):
        self.enable_admin()
        self.f7 = 1
        self.tick()
        self.admin.execute.assert_not_called()
        self.f7 = 0
        self.tick()
        self.f7 = 1
        self.tick()
        self.tick()
        self.admin.execute.assert_called_once_with(12)
        with patch.object(self,"focus",self.foreign):
            self.tick()
        self.tick()
        self.admin.execute.assert_called_once_with(12)

    def test_f7_disarms_on_blocked_dialogs_or_focus_changes(self):
        self.enable_admin()
        for condition in (patch.object(self.dashboard,"confirming",True),
                          patch.object(self.dashboard,"escaping",True),
                          patch.object(self.dashboard,"action_pending",True),
                          patch.object(self.root,"grab_current",Mock(return_value=Mock())),
                          patch.object(self,"title","Launcher"),patch.object(self,"disabled",{self.game}),
                          patch.object(self,"minimized",{self.game}),patch.object(self,"focus",self.foreign),
                          patch.object(self,"focus",self.panel),patch.object(self,"focus",self.modal)):
            self.f7 = 0
            self.tick()
            self.api.GetAsyncKeyState.reset_mock()
            self.f7 = -32768
            with condition:
                self.tick()
                self.assertNotIn(call(0x76),self.api.GetAsyncKeyState.call_args_list)
            self.tick()
            self.admin.execute.assert_not_called()

    def test_f7_losing_pid_or_foreground_during_sampling_cannot_execute(self):
        self.enable_admin()
        for change in ("before","after","pid"):
            self.f7 = 0
            self.tick()
            def sample(vk):
                if (vk == 0x77 and change == "before") or (vk == 0x76 and change == "after"):
                    self.focus = self.foreign
                if vk == 0x76 and change == "pid":
                    self.dashboard.steam["pid"] = 99
                return -32768 if vk == 0x76 else 0
            with patch.object(self.overlay._api,"_key",sample):
                self.tick()
            self.focus = self.game
            self.dashboard.steam["pid"] = 12
            self.f7 = -32768
            self.tick()
            self.admin.execute.assert_not_called()

    def test_f7_cancel_once_per_loss_and_disarm_until_released(self):
        self.enable_admin()
        for condition in (patch.object(self,"focus",self.foreign),
                          patch.object(self.overlay._api,"panel",Mock(return_value=None)),
                          patch.dict(self.dashboard.steam,status="installed")):
            self.f7 = 0
            self.tick()
            self.f7 = -32768
            self.tick()
            with condition:
                self.tick()
                self.tick()
            self.tick()
            self.admin.execute.assert_called_once_with(12)
            self.admin.cancel.assert_called_once_with()
            self.admin.reset_mock()
        self.f7 = 0
        self.tick()
        self.f7 = -32768
        self.tick()
        self.overlay.stop()
        self.overlay.stop()
        self.admin.cancel.assert_called_once_with()

    def test_f8_precedes_f7_then_e_uses_console_guard_only_for_host(self):
        self.enable_exit()
        self.enable_admin()
        self.tick()
        self.e = self.f7 = -32768
        self.tick()
        self.admin.execute.assert_called_once_with(12)
        self.f7 = 0
        self.tick()
        self.admin.exit_key.assert_not_called()
        self.e = 0
        self.tick()
        self.e = -32768
        self.tick()
        self.tick()
        self.admin.exit_key.assert_called_once_with(12)
        self.dashboard.steam["role"] = "guest"
        self.e = 0
        self.tick()
        self.e = -32768
        self.tick()
        self.admin.exit_key.assert_called_once_with(12)
        self.dashboard.request_exit_key.assert_not_called()
        self.f7 = -32768
        self.tick(True)
        self.admin.cancel.assert_called_once_with()
        self.admin.execute.assert_called_once_with(12)
        self.assertEqual(self.focus,self.panel)

    def test_exit_key_needs_release_then_one_press_and_ignores_low_bit(self):
        self.enable_exit()
        self.e = -32768
        self.tick()
        self.assertIn(self.root.after.call_args.args[0],range(12,17))
        self.e = 1
        self.tick()
        self.tick()
        self.dashboard.request_exit_key.assert_not_called()
        self.e = -32767
        self.tick()
        self.tick()
        self.dashboard.request_exit_key.assert_called_once_with()
        self.e = 0
        self.tick()
        self.e = -32768
        self.tick()
        self.assertEqual(self.dashboard.request_exit_key.call_args_list,[call(),call()])
        self.api.SetForegroundWindow.assert_not_called()
        self.api.ShowWindow.assert_not_called()

    def test_exit_not_sampled_outside_game_and_held_key_ignored_on_return(self):
        self.enable_exit()
        for focus in (self.panel,self.foreign,self.modal,None):
            with self.subTest(focus=focus):
                self.e = 0
                self.tick()
                self.focus = focus
                self.api.GetAsyncKeyState.reset_mock()
                self.e = -32768
                self.tick()
                self.assertNotIn(call(0x45),self.api.GetAsyncKeyState.call_args_list)
                self.focus = self.game
                self.tick()
                self.dashboard.request_exit_key.assert_not_called()

    def test_exit_disarms_on_role_mismatch_missions_and_pending_dialogs(self):
        self.enable_exit()
        d = self.dashboard
        for condition in (patch.dict(d.steam,role="guest"),patch.dict(d.steam,role="solo"),
                          patch.object(d,"exit_key_pid",None),patch.object(d,"exit_key_pid",23),
                          patch.object(d.engine,"missions_active",True),patch.object(d,"confirming",True),
                          patch.object(d,"escaping",True),patch.object(d,"action_pending",True),
                          patch.object(self.root,"grab_current",Mock(return_value=Mock())),
                          patch.object(self,"title","Launcher"),patch.object(self,"disabled",{self.game}),
                          patch.object(self,"minimized",{self.game})):
            self.e = 0
            self.tick()
            self.api.GetAsyncKeyState.reset_mock()
            self.e = -32768
            with condition:
                self.tick()
                self.assertNotIn(call(0x45),self.api.GetAsyncKeyState.call_args_list)
            self.tick()
            d.request_exit_key.assert_not_called()

    def test_f8_takes_priority_and_disarms_exit_while_held(self):
        self.enable_exit()
        self.tick()
        self.api.GetAsyncKeyState.reset_mock()
        self.e = -32768
        self.tick(True)
        self.tick(True)
        self.assertEqual(self.api.GetAsyncKeyState.call_args_list,[call(0x77)]*2)
        self.assertIn(self.panel,self.minimized)
        self.tick()
        self.dashboard.request_exit_key.assert_not_called()
        self.e = 0
        self.tick()
        self.e = -32768
        self.tick()
        self.dashboard.request_exit_key.assert_called_once_with()

    def test_exit_rechecks_focus_before_and_after_sampling(self):
        self.enable_exit()
        for change_at in (0x77,0x45):
            def switch(vk):
                if vk == change_at:
                    self.focus = self.foreign
                return -32768 if vk == 0x45 else 0

            self.e = 0
            self.tick()
            self.api.GetAsyncKeyState.reset_mock()
            sample = self.api.GetAsyncKeyState.side_effect
            self.api.GetAsyncKeyState.side_effect = switch
            self.tick()
            self.api.GetAsyncKeyState.side_effect = sample
            if change_at == 0x77:
                self.assertNotIn(call(0x45),self.api.GetAsyncKeyState.call_args_list)
            self.focus = self.game
            self.e = -32768
            self.tick()
            self.dashboard.request_exit_key.assert_not_called()

    def test_exit_rechecks_role_at_dispatch(self):
        self.enable_exit()
        self.tick()
        def lose_role(vk):
            if vk == 0x45:
                self.dashboard.steam["role"] = "guest"
                return -32768
            return 0
        self.api.GetAsyncKeyState.side_effect = lose_role
        self.tick()
        self.dashboard.request_exit_key.assert_not_called()

    def test_exit_disarms_on_replaced_game_window_lost_panel_and_stop(self):
        self.enable_exit()
        self.tick()
        self.owners.pop(self.game)
        self.game = self.focus = 88
        self.owners[self.game] = 12
        self.bounds[self.game] = (-1600,0,-320,720)
        self.e = -32768
        self.tick()
        self.e = 0
        self.tick()
        self.api.GetAncestor.return_value = None
        self.tick()
        self.api.GetAncestor.return_value = self.panel
        self.e = -32768
        self.tick()
        self.e = 0
        self.tick()
        self.overlay.stop()
        self.overlay.start()
        self.e = -32768
        self.tick()
        self.dashboard.request_exit_key.assert_not_called()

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
