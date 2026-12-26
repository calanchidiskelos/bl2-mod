"""Exercise the host window lifecycle without opening windows or starting a process."""
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, call, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
import server_background as bg


PID, WINDOW = 101, 502
HIDE, SHOW = 0, 4


class Windows:
    def __init__(self):
        self.running = True
        self.handle = WINDOW
        self.owner = {WINDOW: PID}
        self.shown = {WINDOW: True}
        self.changes = []

    def alive(self):
        return self.running

    def find(self, pid):
        return self.handle

    def matches(self, hwnd, pid):
        return self.owner.get(hwnd) == pid

    def visible(self, hwnd):
        return self.shown[hwnd]

    def show(self, hwnd, code):
        self.changes.append((hwnd, code))
        self.shown[hwnd] = code != HIDE


class FollowTests(unittest.TestCase):
    def setUp(self):
        self.api = Windows()

    def follow(self, *steps):
        # Each step is either a pipe message or an event after one polling cycle.
        events = iter(steps)

        def command():
            step = next(events, None)
            if callable(step):
                step()
                step = next(events, None)
            return step

        bg._follow(self.api, PID, command, lambda seconds: None)

    def test_default_hidden_until_disconnect(self):
        self.follow(b"", b"", b"", None)
        self.assertEqual(self.api.changes, [(WINDOW, HIDE), (WINDOW, SHOW)])

    def test_late_window_hidden_then_restored(self):
        self.api.handle = None
        self.follow(b"", lambda: setattr(self.api, "handle", WINDOW), b"", None)
        self.assertEqual(self.api.changes, [(WINDOW, HIDE), (WINDOW, SHOW)])

    def test_externally_reshown_window_is_hidden_again(self):
        self.follow(b"", lambda: self.api.shown.update({WINDOW: True}), b"", None)
        self.assertEqual(self.api.changes, [(WINDOW, HIDE), (WINDOW, HIDE), (WINDOW, SHOW)])

    def test_explicit_show_once_then_back_to_background(self):
        self.follow(b"", b"1", b"", b"", b"0", b"", None)
        self.assertEqual(self.api.changes, [(WINDOW, HIDE), (WINDOW, SHOW), (WINDOW, HIDE), (WINDOW, SHOW)])

    def test_disconnect_while_shown_does_not_raise_game_again(self):
        self.follow(b"", b"1", None)
        self.assertEqual(self.api.changes, [(WINDOW, HIDE), (WINDOW, SHOW)])

    def test_foreign_window_is_untouched(self):
        self.api.owner[WINDOW] = PID + 1
        self.follow(b"", b"1", b"0", None)
        self.assertEqual(self.api.changes, [])

    def test_never_show_reassigned_handle_on_command_or_disconnect(self):
        self.follow(b"", lambda: self.api.owner.update({WINDOW: PID + 1}), b"1", None)
        self.assertEqual(self.api.changes, [(WINDOW, HIDE)])

    def test_game_exit_does_not_restore_stale_window(self):
        command = Mock(side_effect=[b"", None])
        bg._follow(self.api, PID, command, lambda seconds: setattr(self.api, "running", False))
        self.assertEqual(self.api.changes, [(WINDOW, HIDE)])

    def test_window_reused_at_pipe_disconnect_is_not_restored(self):
        self.follow(b"", lambda: self.api.owner.update({WINDOW: PID + 1}), None)
        self.assertEqual(self.api.changes, [(WINDOW, HIDE)])

    def test_polling_exception_restores_hidden_game(self):
        with self.assertRaises(RuntimeError):
            bg._follow(self.api, PID, lambda: b"", Mock(side_effect=RuntimeError("loop stopped")))
        self.assertEqual(self.api.changes, [(WINDOW, HIDE), (WINDOW, SHOW)])


class BackgroundTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(bg.subprocess, "CREATE_NO_WINDOW", 0x8000000, create=True))
        self.spawn = self.enterContext(patch.object(bg.subprocess, "Popen"))
        self.worker = self.spawn.return_value
        self.worker.poll.return_value = None
        self.messages = []
        self.panel = bg.Background(self.messages.append)

    def test_toggle_sends_flushed_commands(self):
        self.assertFalse(self.panel.visible)
        self.panel.start(PID)
        self.assertIs(self.panel.worker, self.worker)
        self.assertEqual(self.spawn.call_args.kwargs["stdin"], bg.subprocess.PIPE)
        self.panel.toggle()
        self.assertTrue(self.panel.visible)
        self.panel.toggle()
        self.assertFalse(self.panel.visible)
        self.assertEqual(self.worker.stdin.method_calls, [call.write(b"1"), call.flush(),
                                                        call.write(b"0"), call.flush()])

    def test_new_game_resets_visibility_and_releases_old_worker(self):
        second = Mock()
        self.spawn.side_effect = [self.worker, second]
        self.panel.start(PID)
        self.panel.toggle()
        self.panel.start(PID + 1)
        self.worker.stdin.close.assert_called_once()
        self.assertIs(self.panel.worker, second)
        self.assertFalse(self.panel.visible)

    def test_stop_closes_pipe_waits_once_and_never_kills_slow_worker(self):
        self.panel.start(PID)
        self.worker.wait.side_effect = bg.subprocess.TimeoutExpired("background", 1)
        self.panel.stop()
        self.panel.stop()
        self.worker.stdin.close.assert_called_once()
        self.worker.wait.assert_called_once()
        self.worker.kill.assert_not_called()
        self.worker.terminate.assert_not_called()
        self.assertIsNone(self.panel.worker)

    def test_failed_worker_reported_once(self):
        self.panel.start(PID)
        self.panel.poll()
        self.assertIs(self.panel.worker, self.worker)
        count = len(self.messages)
        self.worker.returncode = self.worker.poll.return_value = 1
        self.panel.poll()
        self.panel.poll()
        self.assertIsNone(self.panel.worker)
        self.assertEqual(len(self.messages), count + 1)

    def test_failed_spawn_is_nonfatal(self):
        self.spawn.side_effect = OSError()
        self.panel.start(PID)
        self.assertIsNone(self.panel.worker)
        self.assertTrue(self.messages)


if __name__ == "__main__":
    unittest.main()
