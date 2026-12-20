"""Headless launcher checks. Never open a window, process, game or real installation."""
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, call, patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1] / "app"))
from deathtrap import PatchError
import manager


class WindowTests(unittest.TestCase):
    def test_find_current_and_older_panels_with_no_real_user32_calls(self):
        with patch.object(manager,"os",SimpleNamespace(name="nt")), \
                patch.object(manager.ctypes,"WinDLL",create=True) as dll:
            find = dll.return_value.FindWindowW
            titles = [manager.PANEL_TITLE,"BL2 Mod 0.5.6   •   F8   •   Borderlands 2",
                      "BL2 Mod 0.5.5   •   F8   •   Borderlands 2",
                      "BL2 Mod 0.5.4   •   F8   •   Borderlands 2",
                      "BL2 Mod 0.5.3   •   F8   •   Borderlands 2",
                      "BL2 Mod 0.5.2   •   F8   •   Borderlands 2",
                      "BL2 Mod 0.5.1   •   F8   •   Borderlands 2",
                      "BL2 Mod 0.5.0   •   F8   •   Borderlands 2","BL2 Mod 0.4.2   •   Borderlands 2"]
            expected = ["current"] + ["old"]*(len(titles)-1) + [""]
            for i,kind in enumerate(expected):
                with self.subTest(kind=kind,position=i):
                    find.reset_mock()
                    find.side_effect = [0]*i + [111]
                    self.assertEqual(manager.running(),kind)
                    self.assertEqual(find.call_args_list,[call(None,t) for t in titles[:i+1]])


class ManagerTests(unittest.TestCase):
    def setUp(self):
        self.steam = {"folder":"fixture", "pid":42, "status":"running", "build":"9218157"}
        self.probe = self.enterContext(patch.object(manager.steam_bl2,"probe",return_value=self.steam))
        self.running = self.enterContext(patch.object(manager,"running",return_value=""))
        self.installer = self.enterContext(patch.object(manager,"panel_install",autospec=True))
        self.installer.location.return_value = Path("fixture","BL2 Mod")
        self.installer.inspect.return_value = "current"
        self.confirm = self.enterContext(patch.object(manager.messagebox,"askokcancel",return_value=False))
        self.thread = self.enterContext(patch.object(manager,"Thread"))
        self.popen = self.enterContext(patch.object(manager.subprocess,"Popen"))
        self.popen.return_value.poll.return_value = None
        self.enterContext(patch.object(manager,"sys",SimpleNamespace(executable=str(Path("python","python.exe")))))
        self.enterContext(patch.object(Path,"is_file",return_value=True))
        self.root = Mock()
        with patch.object(manager.Surface,"__init__",return_value=None):
            self.p = p = manager.Manager(self.root,1,autostart=False)
        p.root, p.draw, p.after, p.after_cancel = self.root, Mock(), Mock(return_value=4), Mock()

    def finish(self):
        self.assertTrue(self.p.pending)
        self.thread.call_args.kwargs["target"]()
        self.p.receive()
        self.assertFalse(self.p.pending)

    def refresh(self):
        self.p.refresh_now()
        self.finish()

    def test_unchanged_status_does_not_redraw_the_launcher(self):
        self.running.return_value = "current"
        self.refresh()
        self.p.draw.assert_called_once()
        self.p.draw.reset_mock()
        self.refresh()
        self.p.draw.assert_not_called()
        self.running.return_value = ""
        self.refresh()
        self.p.draw.assert_called_once()

    def test_old_or_running_window_blocks_update_and_both_launch_routes(self):
        for kind in ("old","current"):
            with self.subTest(kind=kind):
                self.running.return_value = kind
                self.refresh()
                self.assertEqual(self.p.panel,kind)
                self.assertIn("vecchio" if kind=="old" else "F8",self.p.note)
                self.p.open_panel()
                self.p.state = "outdated"
                self.p.update_panel()
                with self.assertRaises(PatchError):
                    manager.prepare(self.steam,install=True)
        self.installer.install.assert_not_called()
        self.popen.assert_not_called()
        self.confirm.assert_not_called()

    def test_unavailable_or_conflicting_copies_cannot_update_or_launch(self):
        for state in ("conflict","unavailable"):
            self.installer.inspect.return_value = state
            self.refresh()
            self.assertEqual(self.p.state,state)
            self.p.open_panel()
            self.p.update_panel()
            with self.assertRaises(PatchError):
                manager.launch(self.steam)
        self.confirm.assert_not_called()
        self.installer.install.assert_not_called()
        self.popen.assert_not_called()

    def test_manual_launch_rechecks_files_and_uses_isolated_interpreter(self):
        self.p.automatic = False
        self.steam.update(pid=None,status="installed")
        self.refresh()
        self.popen.assert_not_called()
        self.installer.inspect.return_value = "conflict"
        self.p.open_panel()
        self.popen.assert_not_called()
        self.installer.inspect.return_value = "current"
        self.p.open_panel()
        self.p.open_panel()
        target = self.installer.location.return_value
        self.popen.assert_called_once_with(
            [str(Path("python","pythonw.exe")),"-I","-B","-X","utf8",str(target/"app")],
            cwd=target,close_fds=True)
        self.assertEqual(self.p.panel,"current")

    def test_auto_launch_once_per_game_even_after_user_closes_panel(self):
        self.steam.update(pid=None,status="installed")
        self.refresh()
        self.popen.assert_not_called()
        self.steam.update(pid=42,status="running")
        self.refresh()
        self.refresh()  # Child alive but its window is not yet visible.
        self.popen.assert_called_once()
        self.popen.return_value.poll.return_value = 0
        for _ in range(3):
            self.refresh()
        self.assertFalse(self.p.panel)
        self.popen.assert_called_once()
        self.steam.update(pid=43)
        self.refresh()
        self.assertEqual(self.popen.call_count,2)
        self.steam.update(pid=None,status="installed")
        self.refresh()
        self.steam.update(pid=43,status="running")
        self.refresh()
        self.assertEqual(self.popen.call_count,3)

    def test_external_window_already_seen_is_not_reopened_after_close(self):
        self.running.return_value = "current"
        self.refresh()
        self.running.return_value = ""
        self.refresh()
        self.refresh()
        self.popen.assert_not_called()
        self.p.open_panel()
        self.popen.assert_called_once()

    def test_transient_probe_failure_cannot_reopen_a_closed_panel_for_same_game(self):
        self.refresh()
        self.popen.return_value.poll.return_value = 0
        self.refresh()
        self.assertFalse(self.p.panel)
        self.probe.side_effect = OSError("Temporary failure")
        self.refresh()
        self.assertEqual(self.p.state,"unavailable")
        self.probe.side_effect = None
        self.refresh()
        self.assertEqual(self.p.state,"current")
        self.popen.assert_called_once()
        self.steam.update(pid=43)
        self.refresh()
        self.assertEqual(self.popen.call_count,2)

    def test_failed_automatic_start_does_not_create_retry_loop(self):
        self.popen.side_effect = OSError("private path")
        self.refresh()
        self.assertNotIn("private path",self.p.note)
        self.refresh()
        self.refresh()
        self.popen.assert_called_once()

    def test_install_or_update_requires_confirmation_and_verified_result(self):
        self.p.automatic = False
        for state in ("missing","outdated"):
            self.installer.inspect.return_value = state
            self.refresh()
            self.p.update_panel()
            self.assertEqual(self.confirm.call_args.kwargs["default"],"cancel")
            self.assertFalse(self.p.pending)
        self.installer.install.assert_not_called()
        self.popen.assert_not_called()
        self.confirm.return_value = True
        self.p.update_panel()
        self.p.update_panel()  # Pending work must not start another installer.
        self.installer.inspect.return_value = "current"
        self.finish()
        self.installer.install.assert_called_once_with(self.steam)
        self.popen.assert_called_once()
        self.assertFalse(self.p.manual)

    def test_failed_post_install_verification_prevents_launch(self):
        self.installer.inspect.return_value = "missing"
        self.refresh()
        self.confirm.return_value = True
        self.p.update_panel()
        self.installer.inspect.return_value = "conflict"
        self.finish()
        self.assertIn("non verificata",self.p.note)
        self.assertFalse(self.p.manual)
        self.popen.assert_not_called()

    def test_old_panel_appearing_during_confirmation_blocks_update(self):
        self.installer.inspect.return_value = "outdated"
        self.refresh()
        self.confirm.return_value = True
        self.p.update_panel()
        self.running.return_value = "old"
        self.finish()
        self.assertFalse(self.p.manual)
        self.installer.install.assert_not_called()
        self.popen.assert_not_called()

    def test_closing_while_check_pending_waits_without_launching(self):
        self.p.refresh_now()
        self.p.refresh_now()
        self.thread.assert_called_once()
        self.p.back()
        self.root.destroy.assert_not_called()
        self.finish()
        self.root.destroy.assert_called_once()
        self.popen.assert_not_called()

    def test_auto_switch_is_opt_in_again_after_disabling_it(self):
        self.p.toggle()
        self.finish()
        self.assertFalse(self.p.automatic)
        self.popen.assert_not_called()
        self.p.toggle()
        self.finish()
        self.assertTrue(self.p.automatic)
        self.popen.assert_called_once()
