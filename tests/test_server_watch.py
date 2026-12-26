"""Foreground server lifecycle on synthetic Windows handles. Never launch Steam."""
from contextlib import contextmanager
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
import server_watch as sw


_EXE = Path(__file__).resolve().parent / "Binaries" / "Win32" / "Borderlands2.exe"
_STEAM = _EXE.parents[2] / "Steam.exe"
_CRASH = 0xC0000005


class Fixture:
    def __init__(self):
        self.locked = False
        self.now = 0.
        self.stop = False
        self.waits = []
        self.games = []
        self.clients = [100]
        self.handles = {}
        self.exits = [0]
        self.starts = 0
        self.steam_status = None
        self.game_path = _EXE
        self.after_wait = lambda: None
        self.request = Mock()
        self.request.poll.return_value = None

    def is_set(self):
        return self.stop

    def wait(self, seconds):
        self.waits.append(seconds)
        self.now += seconds
        self.after_wait()
        if self.now > 600:
            raise AssertionError("Infinite wait")
        return self.stop

    @contextmanager
    def lock(self):
        if self.locked:
            raise sw._Refused("Monitor duplicato.")
        self.locked = True
        try:
            yield
        finally:
            self.locked = False

    def processes(self):
        return self.games[:], self.clients[:]

    @contextmanager
    def process(self, pid, path):
        if path != (_STEAM if pid == 100 else self.game_path):
            raise sw._Refused("Percorso diverso.")
        self.handles[pid] = path
        try:
            yield pid
        finally:
            del self.handles[pid]

    def launch(self, steam, *, window=None):
        assert self.locked and self.handles == {100: _STEAM}
        assert steam == _STEAM and not self.games
        self.starts += 1
        self.games = [100 + self.starts]
        return self.request

    def exit_code(self, pid):
        assert pid in self.handles
        if pid == 100:
            return self.steam_status
        code = self.exits.pop(0)
        if code is not None:
            self.games = []
        return code


class MonitorTests(unittest.TestCase):
    def setUp(self):
        self.win = Fixture()
        self.messages = []
        self.calls = []
        self.enterContext(patch.object(sw, "_Windows", return_value=self.win))
        self.enterContext(patch.object(sw, "monotonic", side_effect=lambda: self.win.now))
        self.steam = self.enterContext(patch.object(sw, "_steam_exe", return_value=_STEAM))
        self.check = self.enterContext(patch.object(sw, "_check_game"))
        self.launch = self.enterContext(patch.object(sw, "_launch", side_effect=self.win.launch))

    def started(self, pid):
        self.assertEqual(self.win.handles[pid], _EXE)
        self.calls.append(("started", pid))

    def ended(self):
        self.assertIn(_EXE, self.win.handles.values())
        self.calls.append(("ended",))

    def watch(self, **options):
        result = sw.watch(_EXE, self.win, self.messages.append,
                          on_started=self.started, on_ended=self.ended, **options)
        self.assertFalse(self.win.locked)
        self.assertFalse(self.win.handles)
        return result

    def test_normal_exit_does_not_restart(self):
        self.win.exits = [None, None, 0]
        self.assertTrue(self.watch())
        self.launch.assert_called_once_with(_STEAM)
        self.check.assert_called_once_with(_EXE)
        self.assertIn("normalmente", self.messages[-1])
        self.assertEqual(self.calls, [("started", 101), ("ended",)])
        self.assertEqual(self.win.waits, [1, 1])

    def test_window_size_survives_crash_restart(self):
        self.win.exits = [_CRASH, 0]
        self.assertTrue(self.watch(window=(1280, 720)))
        self.assertEqual(self.launch.call_count, 2)
        for step in self.launch.call_args_list:
            self.assertEqual(step.args, (_STEAM,))
            self.assertEqual(step.kwargs, {"window": (1280, 720)})
        self.assertEqual(self.calls, [("started", 101), ("ended",), ("started", 102), ("ended",)])

    def test_refuse_invalid_window_before_steam_lookup(self):
        for window in ((1920, 1080), (1280, 540), (960, 540.0), [800, 600], False, (),
                       (1280,), (1280, 720, 0), ("1280 -NoSound", 720)):
            with self.subTest(window=window):
                self.assertFalse(self.watch(window=window))
                self.assertIn("Risoluzione", self.messages[-1])
        self.steam.assert_not_called()
        self.launch.assert_not_called()
        self.assertFalse(self.calls)

    def test_only_confirmed_crashes_get_a_fresh_pid_and_callbacks(self):
        self.win.exits = [_CRASH, 0xE06D7363, 0]
        self.assertTrue(self.watch())
        self.assertEqual(self.calls, [
            ("started", 101), ("ended",), ("started", 102), ("ended",),
            ("started", 103), ("ended",)])
        self.assertEqual(self.check.call_count, 3)
        self.assertEqual([step.args for step in self.launch.call_args_list], [(_STEAM,)] * 3)
        self.assertEqual(self.win.waits, [15, 45])

    def test_restart_budget(self):
        self.win.exits = [_CRASH] * 4
        self.assertFalse(self.watch())
        self.assertEqual(self.launch.call_count, 4)
        self.assertEqual(self.win.waits, [15, 45, 120])
        self.assertIn("limite", self.messages[-1])

    def test_unknown_exit_task_manager_and_shutdown_never_restart(self):
        for code in (1, 259, 0x40010004, 0xC000013A, 0xFFFFFFFF):
            with self.subTest(code=code):
                self.win.exits = [code]
                self.launch.reset_mock()
                self.assertFalse(self.watch())
                self.launch.assert_called_once()
                self.assertIn(f"0x{code:08X}", self.messages[-1])

    def test_no_attempt_with_uncertain_process_state(self):
        self.win.processes = Mock(side_effect=OSError("private"))
        self.assertFalse(self.watch())
        self.assertNotIn("private", self.messages[-1])
        self.launch.assert_not_called()

    def test_refuse_initial_game_unknown_client_or_wrong_build(self):
        for games, clients in (([42], [100]), ([], []), ([], [100, 101])):
            with self.subTest(games=games, clients=clients):
                self.win.games, self.win.clients = games, clients
                self.assertFalse(self.watch())
        self.win.clients = [100]
        self.check.side_effect = sw._Refused("Build diversa.")
        self.assertFalse(self.watch())
        self.launch.assert_not_called()
        self.assertFalse(self.calls)

    def test_duplicate_monitor_refused(self):
        with self.win.lock():
            self.assertFalse(sw.watch(_EXE, self.win, self.messages.append))
            self.assertTrue(self.win.locked)
        self.launch.assert_not_called()

    def test_stop_before_launch_or_during_preflight(self):
        self.win.stop = True
        self.assertTrue(self.watch())
        self.win.stop = False
        self.check.side_effect = lambda _: setattr(self.win, "stop", True)
        self.assertTrue(self.watch())
        self.launch.assert_not_called()

    def test_reject_wrong_game_path_or_multiple_processes(self):
        self.win.game_path = _EXE.parent / "other.exe"
        self.assertFalse(self.watch())
        self.assertEqual(self.win.games, [101])
        self.win.games = []
        self.launch.side_effect = lambda _: setattr(self.win, "games", [101, 102])
        self.assertFalse(self.watch())
        self.assertEqual(self.win.games, [101, 102])
        self.assertFalse(self.calls)

    def test_stop_detaches_running_game_without_exit_or_new_launch(self):
        self.win.exits = [None, _CRASH]
        self.win.after_wait = lambda: setattr(self.win, "stop", True)
        self.assertTrue(self.watch())
        self.assertEqual(self.win.games, [101])
        self.assertEqual(self.calls, [("started", 101), ("ended",)])
        self.launch.assert_called_once()

    def test_stop_during_startup_does_not_signal_started(self):
        self.launch.side_effect = lambda _: self.win.request
        self.win.after_wait = lambda: setattr(self.win, "stop", True)
        self.assertTrue(self.watch())
        self.assertFalse(self.calls)
        self.launch.assert_called_once()

    def test_no_second_attempt_when_steam_rejects_or_times_out(self):
        self.launch.side_effect = lambda _: self.win.request
        self.win.request.poll.return_value = 1
        self.assertFalse(self.watch())
        self.assertFalse(self.win.waits)
        self.win.request.poll.return_value = 0
        self.assertFalse(self.watch())
        self.assertEqual(self.win.now, 120)
        self.assertEqual(self.launch.call_count, 2)
        self.assertFalse(self.calls)

    def test_aborted_restart_when_another_game_or_client_appears(self):
        for name, value in (("games", [300]), ("clients", [333]), ("steam_status", 0)):
            with self.subTest(name=name), patch.object(self.win, name):
                setattr(self.win, name, {"games": [], "clients": [100], "steam_status": None}[name])
                self.win.exits = [_CRASH]
                self.win.after_wait = lambda: setattr(self.win, name, value)
                self.launch.reset_mock()
                self.assertFalse(self.watch())
                self.launch.assert_called_once()

    def test_stop_during_backoff(self):
        self.win.exits = [_CRASH]
        self.win.after_wait = lambda: setattr(self.win, "stop", True)
        self.assertTrue(self.watch())
        self.launch.assert_called_once()
        self.assertEqual(self.calls, [("started", 101), ("ended",)])

    def test_callback_failure_detaches_and_clears_session(self):
        self.started = Mock(side_effect=RuntimeError("private"))
        self.assertFalse(self.watch())
        self.assertNotIn("private", self.messages[-1])
        self.assertEqual(self.calls, [("ended",)])
        self.assertEqual(self.win.games, [101])

    def test_callback_can_veto_restart(self):
        self.win.exits = [_CRASH]
        self.ended = Mock(return_value=False)
        self.assertFalse(self.watch())
        self.launch.assert_called_once()
        self.ended.assert_called_once_with()


class LocalChecks(unittest.TestCase):
    def test_relative_path_missing_file_wrong_binary_and_wrong_folder(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            game = root / "Binaries" / "Win32" / "Borderlands2.exe"
            game.parent.mkdir(parents=True)
            game.write_bytes(b"fixture")
            for path in (game.relative_to(root), game, root / game.name, root / "Steam.exe"):
                with self.subTest(path=path), self.assertRaises((sw._Refused, FileNotFoundError)):
                    sw._check_game(path)

    def test_launch_skips_only_startup_movies_with_fixed_steam_arguments(self):
        with patch.object(sw.subprocess, "Popen") as start, \
                patch.object(sw.subprocess, "CREATE_NO_WINDOW", 0x08000000, create=True):
            sw._launch(_STEAM)
        self.assertEqual(start.call_args.args,
                         ([str(_STEAM), "-applaunch", "49520", "-NoLauncher", "-NoStartupMovies"],))
        self.assertFalse(start.call_args.kwargs.get("shell"))
        self.assertEqual(start.call_args.kwargs["cwd"], _STEAM.parent)

    def test_windowed_steam_arguments_are_limited_to_supported_sizes(self):
        with patch.object(sw.subprocess, "Popen") as start, \
                patch.object(sw.subprocess, "CREATE_NO_WINDOW", 0x08000000, create=True):
            for width, height in ((1280, 720), (1024, 576), (960, 540), (800, 600)):
                with self.subTest(width=width, height=height):
                    sw._launch(_STEAM, window=(width, height))
                    self.assertEqual(start.call_args.args, ([
                        str(_STEAM), "-applaunch", "49520", "-NoLauncher", "-NoStartupMovies",
                        "-Windowed", f"-ResX={width}", f"-ResY={height}", "-NoSplash"],))
                    self.assertFalse(start.call_args.kwargs.get("shell"))
                    self.assertEqual(start.call_args.kwargs["cwd"], _STEAM.parent)
            with self.assertRaises(sw._Refused):
                sw._launch(_STEAM, window=("1280 -NoSound", 720))
            self.assertEqual(start.call_count, 4)

    def test_handle_image_and_same_windows_session_required(self):
        win = object.__new__(sw._Windows)
        win._open = Mock(return_value=123)
        win._close = Mock()
        win.exit_code = Mock(return_value=None)
        for wrong in ("image", "session", "none"):
            with self.subTest(wrong=wrong):
                def image(handle, flags, buf, size):
                    buf.value = str(_STEAM if wrong == "image" else _EXE)
                    return True
                win._image = image
                win.session = Mock(side_effect=[1, 2] if wrong == "session" else [1, 1])
                win._close.reset_mock()
                if wrong == "none":
                    with win.process(9, _EXE) as handle:
                        self.assertEqual(handle, 123)
                else:
                    with self.assertRaises(sw._Refused), win.process(9, _EXE):
                        self.fail("unexpected process accepted")
                win._close.assert_called_once_with(123)
