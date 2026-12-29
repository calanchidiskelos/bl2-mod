"""Synthetic heartbeats and Windows handles. Never launch or signal a process."""
from contextlib import contextmanager
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
import server_background
import server_watch as sw


EXE = Path(__file__).resolve().parent / "Binaries" / "Win32" / "Borderlands2.exe"
STEAM = EXE.parents[2] / "Steam.exe"
TOKEN = "a" * 32


class FreezeTests(unittest.TestCase):
    def setUp(self):
        self.now = 10.
        self.enterContext(patch.object(sw, "monotonic", side_effect=lambda: self.now))
        self.hung = self.enterContext(patch.object(sw, "_hung_window", return_value=51))
        self.stop = Mock()
        self.stop.is_set.return_value = False
        self.windows = Mock()
        self.windows.recover_frozen.side_effect = lambda game, pid, exe, confirm: confirm()
        self.sample = Mock(return_value=(TOKEN, 1.))
        self.ready = Mock(return_value=True)
        self.log = Mock()
        self.guard = sw._FreezeGuard(self.sample, 0.)

    def poll(self, t):
        self.now = t
        self.guard.poll(self.windows, 99, 42, EXE, self.stop, self.ready, self.log)

    def before_timeout(self):
        for t in range(10,310):
            self.poll(t)
        self.windows.recover_frozen.assert_not_called()

    def test_continuous_hang_five_minutes_then_one_recovery(self):
        self.before_timeout()
        self.assertEqual(self.sample.call_count, 30)
        self.assertEqual(self.hung.call_count, 30)
        self.poll(310)
        self.assertTrue(self.guard.requested)
        self.assertEqual(self.sample.call_count, 33)
        self.assertEqual(self.hung.call_count, 32)
        self.poll(320)
        self.windows.recover_frozen.assert_called_once()
        self.assertEqual(self.windows.recover_frozen.call_args.args[:3], (99, 42, EXE))

    def test_current_malformed_or_unbound_sample_never_probes(self):
        for i, value in enumerate((None, (TOKEN, 19.), (TOKEN, -2.), ("bad", 1.),
                                   (TOKEN, True), (TOKEN, float("nan")), [TOKEN, 1.])):
            self.sample.return_value = value
            self.poll(10+i*10)
        self.hung.assert_not_called()
        self.windows.recover_frozen.assert_not_called()

    def test_new_beat_token_hwnd_or_missing_data_resets_timer(self):
        for beat, hwnd in (((TOKEN, 120.), 51), (("b"*32, 1.), 51),
                           (None, 51), ((TOKEN, 1.), None), ((TOKEN, 1.), 52)):
            with self.subTest(beat=beat, hwnd=hwnd):
                self.guard = sw._FreezeGuard(self.sample, 0.)
                self.sample.return_value, self.hung.return_value = (TOKEN,1.), 51
                self.before_timeout()
                self.sample.return_value, self.hung.return_value = beat, hwnd
                self.poll(310)
                self.poll(320)
                self.windows.recover_frozen.assert_not_called()

    def test_suspend_or_monitor_pause_does_not_count(self):
        self.before_timeout()
        self.poll(600)
        self.poll(610)
        self.windows.recover_frozen.assert_not_called()

    def test_no_restart_budget_or_lost_steam(self):
        self.before_timeout()
        self.ready.return_value = False
        self.poll(310)
        self.windows.recover_frozen.assert_not_called()

    def test_graceful_stop_does_not_initiate_recovery(self):
        self.before_timeout()
        self.stop.is_set.return_value = True
        self.poll(310)
        self.windows.recover_frozen.assert_not_called()

    def test_final_probe_response_or_intervening_update_prevents_termination(self):
        for signals, samples in (([51,None], [(TOKEN,1.)]*2),
                                 ([51,51], [(TOKEN,1.), (TOKEN,1.), None]),
                                 ([51,51], [(TOKEN,1.), (TOKEN,1.), (TOKEN,309.)])):
            with self.subTest(signals=signals, samples=samples):
                self.windows.recover_frozen.reset_mock()
                self.guard = sw._FreezeGuard(self.sample, 0.)
                self.hung.side_effect = self.sample.side_effect = None
                self.before_timeout()
                self.hung.side_effect = signals
                self.sample.side_effect = samples
                self.poll(310)
                self.assertFalse(self.guard.requested)
                self.windows.recover_frozen.assert_called_once()

    def test_diagnostic_error_resets_guard_and_does_not_spam(self):
        self.before_timeout()
        self.sample.side_effect = OSError("private")
        self.poll(310)
        self.poll(320)
        self.log.assert_called_once()
        self.assertNotIn("private", self.log.call_args.args[0])
        self.sample.side_effect = None
        self.poll(330)
        self.windows.recover_frozen.assert_not_called()

    def test_worker_uses_bound_monitor_only_and_restarts_without_crash_report(self):
        self.now = 0
        stop = self.stop
        stop.wait.side_effect = lambda seconds: setattr(self, "now", self.now+seconds)
        class Update:
            def freeze_sample(update, pid):
                return TOKEN, 1.

            def poll(update, pid, code):
                pass

        games = []
        launch = Mock()
        launch.side_effect = lambda steam: games.append(42+launch.call_count)
        ended = Mock()
        crash = Mock()
        win = self.windows
        win.processes.side_effect = lambda: (games[:], [7])
        codes = {}
        def exit_code(handle):
            self.assertLess(self.now, 400)
            if handle==44:
                return 0
            return codes.get(handle)

        @contextmanager
        def process(pid, path):
            yield pid

        def recover(game,pid,exe,confirm):
            self.assertTrue(confirm())
            self.assertEqual(games,[pid])
            games.clear()
            codes[pid] = sw._FREEZE_EXIT
            return True

        win.process.side_effect = process
        win.exit_code.side_effect = exit_code
        win.recover_frozen.side_effect = recover
        with patch.object(sw,"_steam_exe",return_value=STEAM), patch.object(sw,"_check_game"), \
                patch.object(sw,"_launch",launch), patch.object(sw,"_save_crash") as save:
            sw._run(win, EXE, stop, self.log, None, ended, on_crash=crash, on_poll=Update().poll)
        self.assertEqual(launch.call_count,2)
        self.assertEqual(ended.call_count,2)
        stop.wait.assert_any_call(15)
        self.log.assert_any_call("Blocco confermato di BL2 (5 minuti). Riavvio 1/3 tra 15 s.")
        crash.assert_not_called()
        save.assert_not_called()

    def test_no_watchdog_for_standalone_and_no_restart_for_foreign_code(self):
        self.windows.exit_code.side_effect = (None, sw._FREEZE_EXIT)
        result = sw._observe(self.windows,99,42,self.stop,self.log,None,None,EXE,0.,
                             on_poll=lambda pid,code: None,can_restart=self.ready)
        self.assertEqual(result, sw._FREEZE_EXIT)
        self.assertNotIn(result,sw._CRASHES)
        self.assertIsNot(result,sw._FROZEN)
        self.hung.assert_not_called()


class Win32ProbeTests(unittest.TestCase):
    def test_hidden_window_needs_timeout_and_stable_identity(self):
        api = Mock()
        api.find.return_value = 41
        api.matches.return_value = api.alive.return_value = api.u.IsHungAppWindow.return_value = True
        api.u.GetSystemMetrics.return_value = 0
        api.u.SendMessageTimeoutW.return_value = 0
        with patch.object(server_background, "_Windows",return_value=api), \
                patch.object(sw.ct,"set_last_error",create=True), \
                patch.object(sw.ct,"get_last_error",return_value=1460,create=True) as err:
            self.assertEqual(sw._hung_window(42),41)
            api.visible.assert_not_called()
            api.show.assert_not_called()
            self.assertEqual(api.u.SendMessageTimeoutW.call_args.args[:6],(41,0,0,0,0x20,1000))
            api.u.SendMessageTimeoutW.return_value = 1
            self.assertIsNone(sw._hung_window(42))
            api.u.SendMessageTimeoutW.return_value = 0
            err.return_value = 5
            self.assertIsNone(sw._hung_window(42))
            err.return_value = 1460
            api.u.GetSystemMetrics.return_value = 1
            self.assertIsNone(sw._hung_window(42))
            api.u.GetSystemMetrics.return_value = 0
            api.matches.side_effect = [True,False]
            self.assertIsNone(sw._hung_window(42))
            self.assertEqual(api.k.CloseHandle.call_count,5)

    def test_only_terminated_on_second_verified_handle_with_live_original(self):
        win = object.__new__(sw._Windows)
        win._open = Mock(return_value=72)
        win._close = Mock()
        win._terminate = Mock(return_value=True)
        win.session = Mock(return_value=1)
        win.exit_code = Mock(return_value=None)
        def image(handle,flags,buf,out):
            buf.value=str(EXE)
            return True
        win._image = image
        with patch.object(sw,"_check_game"):
            self.assertFalse(win.recover_frozen(71,42,EXE,lambda:False))
            win.exit_code.side_effect = [None,None,0]
            self.assertFalse(win.recover_frozen(71,42,EXE,lambda:True))
            win.exit_code.side_effect = None
            win._terminate.assert_not_called()
            self.assertTrue(win.recover_frozen(71,42,EXE,lambda:True))
            win._terminate.assert_called_once_with(72,sw._FREEZE_EXIT)
            self.assertEqual(win._close.call_count,3)
            with self.assertRaises(sw._Refused):
                win.recover_frozen(71,42,STEAM,lambda:True)
            win._terminate.assert_called_once()
