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
_CEF = _STEAM.parent / "bin" / "cef" / "cef.win64" / "steamwebhelper.exe"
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

    def launch(self, steam, *, window=None, graphics=()):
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
        self.minimize = self.enterContext(patch.object(sw, "_minimize_steam", return_value=False))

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
        self.minimize.assert_not_called()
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
        self.minimize.assert_called_once_with(self.win, _STEAM, 100)
        self.assertFalse(any("Steam ridotto a icona" in line for line in self.messages))

    def test_minimize_once_between_verified_first_game_and_started_callback(self):
        def minimize(win, steam, pid):
            self.assertEqual(win.handles, {100: _STEAM, 101: _EXE})
            self.assertFalse(self.calls)
            return True

        self.minimize.side_effect = minimize
        self.win.exits = [None, _CRASH, None, 0]
        self.assertTrue(self.watch(window=(960, 540)))
        self.minimize.assert_called_once_with(self.win, _STEAM, 100)
        self.assertEqual(sum("Steam ridotto a icona" in line for line in self.messages), 1)
        self.assertEqual(self.calls, [("started", 101), ("ended",), ("started", 102), ("ended",)])

    def test_windowed_unverified_game_does_not_touch_steam(self):
        self.win.game_path = _EXE.parent / "other.exe"
        self.assertFalse(self.watch(window=(960, 540)))
        self.minimize.assert_not_called()
        self.assertFalse(self.calls)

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

    def test_light_mode_falls_back_on_early_crash_and_reports_code(self):
        args = ("-ENGINEINI=C:/Private/MonitorEngine.ini",)
        self.win.exits = [_CRASH,0]
        callback = Mock()
        with patch("server_graphics.launch_args",return_value=args) as prepare:
            self.assertTrue(self.watch(window=(1024,576),light=True,on_crash=callback))
        callback.assert_called_once_with(_CRASH)
        prepare.assert_called_once()
        self.assertEqual(self.launch.call_args_list[0].kwargs["graphics"],args)
        self.assertNotIn("graphics",self.launch.call_args_list[1].kwargs)

    def test_normal_stop_or_unknown_exit_never_report_as_crash(self):
        cb = Mock()
        self.win.exits = [0]
        self.assertTrue(self.watch(on_crash=cb))
        self.win.exits = [1]
        self.assertFalse(self.watch(on_crash=cb))
        cb.assert_not_called()

    def test_graphics_or_diagnostic_failure_does_not_prevent_recovery(self):
        self.win.exits = [_CRASH,0]
        with patch("server_graphics.launch_args",side_effect=OSError):
            self.assertTrue(self.watch(window=(1024,576),light=True,on_crash=Mock(side_effect=ValueError)))
        self.assertEqual(len(self.launch.call_args_list),2)
        for launch in self.launch.call_args_list:
            self.assertNotIn("graphics",launch.kwargs)

    def test_recovery_backoff_renews_after_an_hour(self):
        self.win.exits = [_CRASH,_CRASH,0]
        clock = [10.]
        def elapsed():
            if self.win.starts==2 and len(self.win.exits)==1:
                clock[0] = 4000.
        with patch.object(sw,"monotonic",side_effect=lambda:clock[0]):
            self.assertTrue(self.watch(on_crash=lambda code: elapsed()))
        self.assertEqual(self.win.waits,[15,15])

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


class SteamWindowTests(unittest.TestCase):
    def setUp(self):
        self.api = Mock(spec=["candidates", "matches", "minimize"])
        self.api.candidates.return_value = [(21, 110)]
        self.api.matches.return_value = self.api.minimize.return_value = True
        self.enterContext(patch.object(sw, "_SteamWindows", return_value=self.api))
        # Exercise the real image/session checks with synthetic Windows handles.
        self.win = object.__new__(sw._Windows)
        self.win._open = Mock(return_value=500)
        self.win._close = Mock()
        self.win.exit_code = Mock(return_value=None)
        self.win.session = Mock(return_value=1)
        self.image = _CEF

        def image(handle, flags, buf, size):
            buf.value = str(self.image)
            return True
        self.win._image = image

    def minimize(self):
        return sw._minimize_steam(self.win, _STEAM, 100)

    def test_client_window_is_rechecked_before_minimizing(self):
        self.api.candidates.return_value = [(21, 100)]
        self.image = _STEAM
        self.assertIs(self.minimize(), True)
        self.api.matches.assert_called_with(21, 100)
        self.api.minimize.assert_called_once_with(21)

    def test_library_window_in_same_installation_and_session(self):
        self.assertIs(self.minimize(), True)
        self.assertEqual(self.win._open.call_args.args[-1], 110)
        self.win._close.assert_called_once_with(500)
        self.api.matches.assert_called_with(21, 110)
        self.api.minimize.assert_called_once_with(21)

    def test_unrelated_executable_or_other_windows_session_ignored(self):
        for image in (_EXE, _STEAM, _STEAM.parent / "elsewhere" / _CEF.name):
            with self.subTest(image=image):
                self.image = image
                self.assertIs(self.minimize(), False)
        self.image = _CEF
        self.win.session.side_effect = [1, 2]
        self.assertIs(self.minimize(), False)
        self.api.minimize.assert_not_called()

    def test_missing_ambiguous_or_reused_window_ignored(self):
        for candidates in ([], [(21, 110), (22, 110)]):
            self.api.candidates.return_value = candidates
            self.assertIs(self.minimize(), False)
        self.api.candidates.return_value = [(21, 110)]
        self.api.matches.return_value = False
        self.assertIs(self.minimize(), False)
        self.api.minimize.assert_not_called()

    def test_win32_errors_and_unsuccessful_minimize_are_nonfatal(self):
        for method in (self.api.candidates, self.win._open, self.api.matches, self.api.minimize):
            with self.subTest(method=method):
                method.side_effect = OSError("private")
                self.assertIs(self.minimize(), False)
                method.side_effect = None
        self.api.minimize.return_value = False
        self.assertIs(self.minimize(), False)


class LibraryWindowTests(unittest.TestCase):
    def test_only_visible_unobstructed_main_library_qualifies(self):
        api = object.__new__(sw._SteamWindows)
        api._owner = Mock(return_value=110)
        api.u = u = Mock()
        u.IsWindowVisible.return_value = u.IsWindowEnabled.return_value = True
        u.IsIconic.return_value = u.GetWindow.return_value = 0
        u.GetLastActivePopup.return_value = 21

        def text(value):
            def read(hwnd, buf, size):
                buf.value = value
                return len(value)
            return read

        def rect(hwnd, out):
            out._obj.right, out._obj.bottom = 1100, 700
            return True

        u.GetClientRect = rect
        u.GetWindowTextW, u.GetClassNameW = text("Steam"), text("SDL_app")
        self.assertTrue(api.matches(21, 110))
        self.assertFalse(api.matches(21, 111))
        for method, result in (("IsIconic", 1), ("GetWindow", 19), ("GetLastActivePopup", 22),
                               ("IsWindowVisible", 0), ("IsWindowEnabled", 0)):
            with self.subTest(method=method), patch.object(u, method, return_value=result):
                self.assertFalse(api.matches(21, 110))
        u.GetWindowTextW = text("Steam Guard")
        self.assertFalse(api.matches(21, 110))
        u.ShowWindowAsync.assert_not_called()
        api.minimize(21)
        u.ShowWindowAsync.assert_called_once_with(21, 7)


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
