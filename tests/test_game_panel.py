"""The game tab uses only simulated Tk, subprocess and desktop objects here."""
from collections import deque
from io import BytesIO
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
import game_panel as gp
import game_preview


MONITOR, PID = 100, 200
ROOT, VIEW, BL2, OTHER = 1, 2, 3, 4
SIZE = (1280, 720)
ORIGINAL = (42, 60, 1296, 759)
TARGET = (112, 135, *SIZE)
STYLE, EXT = gp._FRAME | gp._VISIBLE | 0x02000000, gp._APP | 0x100


class DockTests(unittest.TestCase):
    def setUp(self):
        view = Mock(winfo_id=Mock(return_value=VIEW))
        view.__getitem__ = Mock(side_effect={"width": "1280", "height": "720"}.__getitem__)
        self.messages = []
        self.dock = gp.Dock(view, self.messages.append)
        self.enterContext(patch.object(gp.subprocess, "CREATE_NO_WINDOW", 0x8000000, create=True))
        self.spawn = self.enterContext(patch.object(gp.subprocess, "Popen"))

    def test_compact_surface_with_chrome_and_taskbar_allowance(self):
        for screen, size in (((1920, 1080), (1024, 576)), ((1330, 905), (1024, 576)),
                             ((1329, 905), (1024, 576)), ((1366, 768), (1024, 576)),
                             ((1074, 761), (1024, 576)), ((1024, 768), (960, 540)),
                             ((850, 785), (800, 600)), ((850, 784), None),
                             ((849, 1080), None), ((1920, 724), None)):
            with self.subTest(screen=screen):
                self.assertEqual(gp.resolution(*screen), size)

    def test_invalid_pid_never_starts_companion(self):
        for pid in (0, -1, 2**32, True, "200", None):
            self.dock.start(pid)
        self.spawn.assert_not_called()
        self.assertIsNone(self.dock.worker)

    def test_control_is_explicit_and_pipe_scoped(self):
        self.assertFalse(self.dock.control(True))
        self.dock.start(PID)
        child = self.spawn.return_value
        child.poll.return_value = None
        child.stdin.write.assert_not_called()
        self.assertTrue(self.dock.control(True))
        child.stdin.write.assert_called_with(b"1")
        self.assertTrue(self.dock.control(False))
        child.stdin.write.assert_called_with(b"0")
        child.stdin.write.side_effect = BrokenPipeError()
        self.assertFalse(self.dock.control(True))

    def test_stop_closes_pipe_without_killing_slow_restoration(self):
        self.dock.start(PID)
        args, options = self.spawn.call_args
        self.assertEqual(args[0][-4:], [str(VIEW), str(PID), "1280", "720"])
        self.assertEqual(options["stdin"], gp.subprocess.PIPE)
        worker = self.spawn.return_value
        worker.wait.side_effect = gp.subprocess.TimeoutExpired("helper", .4)
        self.dock.stop()
        self.dock.stop()
        worker.stdin.close.assert_called_once()
        worker.kill.assert_not_called()
        worker.terminate.assert_not_called()
        self.assertIsNone(self.dock.worker)
        self.assertFalse(self.messages)

    def test_restart_releases_previous_worker_and_reports_failure_once(self):
        first, second = Mock(), Mock(returncode=1)
        self.spawn.side_effect = [first, second]
        self.dock.start(PID)
        self.dock.start(PID + 1)
        first.stdin.close.assert_called_once()
        second.poll.return_value = None
        self.dock.poll()
        self.assertIs(self.dock.worker, second)
        second.poll.return_value = 1
        self.dock.poll()
        self.dock.poll()
        self.assertEqual(self.messages, [gp._FALLBACK])
        second.stdin.close.assert_called_once()

    def test_missing_companion_is_nonfatal(self):
        self.spawn.side_effect = OSError()
        self.dock.start(PID)
        self.dock.poll()
        self.assertEqual(self.messages, [gp._FALLBACK])
        self.assertIsNone(self.dock.worker)


class Desktop(gp._Desktop):
    """Exercise the real matches/find code, without loading any Windows library."""
    def __init__(self):
        self.u = Mock()
        self.u.GetAncestor.return_value = ROOT
        self.u.GetWindow.return_value = BL2
        self.u.GetForegroundWindow.return_value = ROOT
        self.u.IsIconic.return_value = False
        self.u.IsWindowVisible.side_effect = lambda h: bool(self.get(h, gp._STYLE) & gp._VISIBLE)
        self.u.FindWindowExW.side_effect = lambda parent, prev, name, title: None if prev else BL2
        self.u.GetClassNameW.side_effect = self.class_name
        self.name = gp._GAME
        self.owners = {ROOT: MONITOR, VIEW: MONITOR, BL2: PID}
        self.props = {(BL2, gp._STYLE): STYLE, (BL2, gp._EXT): EXT, (VIEW, gp._STYLE): gp._VISIBLE}
        self.rects = {BL2: ORIGINAL, VIEW: TARGET}
        self.client = SIZE
        self.calls = []
        self.clip = Mock()

    def origin(self, hwnd):
        left, top, width, height = self.rect(hwnd)
        return (left+3, top+26) if self.get(hwnd, gp._STYLE) & gp._FRAME else (left, top)

    def class_name(self, hwnd, buffer, count):
        buffer.value = self.name
        return len(self.name)

    def pid(self, hwnd):
        return self.owners.get(hwnd, 0)

    def rect(self, hwnd, client=False):
        return (0, 0, *self.client) if client else self.rects[hwnd]

    def get(self, hwnd, index):
        return self.props.get((hwnd, index), 0)

    def put(self, hwnd, index, value):
        self.calls.append(("put", hwnd, index, value))
        self.props[hwnd, index] = value

    def place(self, hwnd, flags, rect=(0, 0, 0, 0), after=None):
        self.calls.append(("place", hwnd, flags, rect, after))
        if hwnd == ROOT:
            return
        if flags & gp._HIDE:
            self.props[hwnd, gp._STYLE] &= ~gp._VISIBLE
        if flags & gp._SHOW:
            self.props[hwnd, gp._STYLE] |= gp._VISIBLE
        old = self.rects[hwnd]
        self.rects[hwnd] = ((old if flags & gp._NOMOVE else rect)[:2] +
                             (old if flags & gp._NOSIZE else rect)[2:])


class PreviewTargetTests(unittest.TestCase):
    def setUp(self):
        self.api = Desktop()
        self.api.client = (960, 540)
        self.api.rects[BL2] = self.api.rects[VIEW] = (112, 135, 960, 540)
        self.api.props[BL2, gp._STYLE] = gp._VISIBLE | gp._POPUP
        self.api.props[BL2, gp._EXT] = gp._TOOL | 0x100

    def target(self):
        return gp._preview_target(self.api, VIEW, ROOT, PID, (960, 540))

    def test_exact_docked_game_only_and_recheck_reused_handle(self):
        self.assertEqual(self.target(), BL2)
        self.api.owners[BL2] = PID + 1
        self.assertIsNone(self.target())
        self.api.owners[BL2] = PID
        self.api.name = "OtherGame"
        self.assertIsNone(self.target())
        self.assertFalse(self.api.calls)

    def test_reject_undocked_and_conflicting_styles(self):
        for index, value in ((gp._EXT, 0), (gp._EXT, gp._TOOL | gp._APP),
                             (gp._EXT, gp._TOOL | gp._TOPMOST),
                             (gp._STYLE, gp._VISIBLE | gp._POPUP | gp._FRAME)):
            with self.subTest(index=index, value=value), patch.dict(self.api.props, {(BL2, index): value}):
                self.assertIsNone(self.target())

    def test_stop_preview_while_hidden_or_minimized(self):
        for hwnd in (VIEW, BL2):
            with patch.dict(self.api.props, {(hwnd, gp._STYLE): self.api.get(hwnd, gp._STYLE) & ~gp._VISIBLE}):
                self.assertIsNone(self.target())
        for hwnd in (ROOT, BL2):
            self.api.u.IsIconic.side_effect = lambda h: h == hwnd
            self.assertIsNone(self.target())

    def test_reject_shifted_or_resized_game_and_temporary_view_geometry(self):
        for hwnd, rect in ((BL2, (113, 135, 960, 540)), (BL2, (112, 135, 959, 540)),
                           (VIEW, (112, 135, 1, 1))):
            with self.subTest(hwnd=hwnd, rect=rect), patch.dict(self.api.rects, {hwnd: rect}):
                self.assertIsNone(self.target())
        self.api.client = (960, 539)
        self.assertIsNone(self.target())


class PreviewFrameTests(unittest.TestCase):
    def test_keep_latest_complete_frame_and_close_stream(self):
        for raw in (b"abcd1234", b"abcd1234xyz"):
            with self.subTest(raw=raw):
                stream, frames = BytesIO(raw), deque(maxlen=1)
                gp._read_frames(stream, frames, 4)
                self.assertEqual(list(frames), [b"1234"])
                self.assertTrue(stream.closed)

    def test_eof_before_first_complete_frame_leaves_queue_empty(self):
        for raw in (b"", b"abc"):
            stream, frames = BytesIO(raw), deque(maxlen=1)
            gp._read_frames(stream, frames, 4)
            self.assertFalse(frames)
            self.assertTrue(stream.closed)

    def test_ppm_bgra_to_rgb_preserves_rows_and_discards_alpha_and_padding(self):
        pixels = bytes((3, 2, 1, 0, 6, 5, 4, 255, 99, 99, 99, 99,
                        9, 8, 7, 55, 12, 11, 10, 88, 77, 77, 77, 77))
        self.assertEqual(game_preview._ppm(pixels, 2, 2, 12),
                         b"P6\n2 2\n255\n" + bytes(range(1, 13)))

    def test_ppm_black_pixels_with_nonzero_alpha_or_padding_are_not_a_frame(self):
        for pitch, row in ((4, b"\0\0\0\xff"), (8, b"\0\0\0\xff\x01\x02\x03\x04")):
            with self.subTest(pitch=pitch):
                self.assertIsNone(game_preview._ppm(row * 2, 1, 2, pitch))

    def test_ppm_invalid_pitch_or_truncated_pixels(self):
        self.assertIsNone(game_preview._ppm(b"\xff" * 16, 2, 2, 7))
        self.assertIsNone(game_preview._ppm(b"\xff" * 15, 2, 2, 8))


class SurfaceTests(unittest.TestCase):
    def setUp(self):
        self.api = Desktop()
        self.clock = self.enterContext(patch.object(gp, "time"))
        self.clock.monotonic.return_value = 0

    def follow(self, connected):
        return gp._follow(self.api, connected, MONITOR, VIEW, PID, SIZE)

    def attached(self):
        surface = gp._Surface(self.api, BL2, PID, SIZE)
        surface.attach(TARGET)
        surface.update(VIEW, ROOT)
        return surface

    def assert_restored(self):
        self.assertEqual(self.api.get(BL2, gp._STYLE), STYLE)
        self.assertEqual(self.api.get(BL2, gp._EXT), EXT)
        self.assertEqual(self.api.rect(BL2), ORIGINAL)

    def test_wrong_monitor_or_missing_root_refused_before_touching_game(self):
        for hwnd in (ROOT, VIEW):
            with patch.dict(self.api.owners, {hwnd: 999}):
                self.assertEqual(self.follow(Mock(return_value=False)), 1)
        self.api.u.GetAncestor.return_value = None
        self.assertEqual(self.follow(Mock(return_value=False)), 1)
        self.assertFalse(self.api.calls)

    def test_only_visible_framed_game_of_correct_pid_class_and_size_can_attach(self):
        self.assertEqual(self.api.find(PID, SIZE), BL2)
        self.assertIsNone(self.api.find(PID + 1, SIZE))
        self.assertIsNone(self.api.find(PID, (800, 600)))
        with patch.object(self.api, "name", "OtherGame"):
            self.assertIsNone(self.api.find(PID, SIZE))
        with patch.object(self.api.u.IsIconic, "return_value", True):
            self.assertIsNone(self.api.find(PID, SIZE))
        for index, value in ((gp._EXT, EXT | gp._TOPMOST), (gp._STYLE, STYLE & ~gp._FRAME),
                             (gp._STYLE, STYLE & ~gp._VISIBLE)):
            with patch.dict(self.api.props, {(BL2, index): value}):
                self.assertIsNone(self.api.find(PID, SIZE))
        self.assertFalse(self.api.calls)

    def test_attached_surface_follows_tab_position_and_skips_repeated_calls(self):
        surface = self.attached()
        api = self.api
        self.assertEqual(api.get(BL2, gp._STYLE), (STYLE | gp._POPUP) & ~gp._FRAME)
        self.assertEqual(api.get(BL2, gp._EXT), (EXT | gp._TOOL) & ~gp._APP)
        self.assertEqual(api.rect(BL2), TARGET)
        api.calls.clear()
        surface.update(VIEW, ROOT)
        self.assertFalse(api.calls)
        for i, reason in enumerate(("other tab", "minimized", "resizing")):
            with self.subTest(reason=reason):
                if reason == "other tab":
                    api.props[VIEW, gp._STYLE] = 0
                elif reason == "minimized":
                    api.u.IsIconic.side_effect = lambda h: h == ROOT
                else:
                    api.rects[VIEW] = (10, 12, 1, 1)
                surface.update(VIEW, ROOT)
                self.assertFalse(api.u.IsWindowVisible(BL2))
                api.calls.clear()
                surface.update(VIEW, ROOT)
                self.assertFalse(api.calls)
                api.props[VIEW, gp._STYLE] = gp._VISIBLE
                api.u.IsIconic.side_effect = None
                api.rects[VIEW] = (230 + i, 180, *SIZE)
                surface.update(VIEW, ROOT)
                self.assertTrue(api.u.IsWindowVisible(BL2))
                self.assertEqual(api.rect(BL2), api.rect(VIEW))
        surface.restore()
        self.assert_restored()

    def test_game_restores_its_own_caption_after_show(self):
        surface = self.attached()
        api = self.api
        api.props[BL2, gp._STYLE] = STYLE
        api.rects[BL2] = (112, 135, SIZE[0]+6, SIZE[1]+29)
        surface.update(VIEW, ROOT)
        self.assertEqual(api.origin(BL2), TARGET[:2])
        self.assertEqual(gp._preview_target(api, VIEW, ROOT, PID, SIZE), BL2)
        surface.update(VIEW, ROOT)
        api.clip.assert_called_once_with(BL2, (3, 26, 1283, 746))
        api.rects[VIEW] = (200, 205, *SIZE)
        surface.update(VIEW, ROOT)
        self.assertEqual(api.origin(BL2), (200, 205))
        surface.restore()
        api.clip.assert_called_with(BL2, None)
        self.assert_restored()

    def test_preview_keeps_native_game_behind_monitor_and_releases_focus(self):
        surface = self.attached()
        api = self.api
        api.u.GetForegroundWindow.return_value = BL2
        api.calls.clear()
        surface.update(VIEW, ROOT, False)
        api.u.ShowWindowAsync.assert_called_once_with(BL2, 0)
        self.assertFalse(api.calls)
        api.props[BL2, gp._STYLE] &= ~gp._VISIBLE
        api.u.GetForegroundWindow.return_value = ROOT
        surface.update(VIEW, ROOT, False)
        self.assertTrue(api.calls[-1][2] & gp._SHOW)
        self.assertEqual(api.calls[-1][-1], ROOT)
        api.u.GetForegroundWindow.return_value = ROOT
        api.u.GetWindow.return_value = ROOT
        api.calls.clear()
        surface.update(VIEW, ROOT, False)
        self.assertEqual(api.calls, [])

    def test_game_stays_below_other_apps_and_out_of_topmost_band(self):
        self.api.u.GetWindow.return_value = OTHER
        surface = self.attached()
        self.assertEqual(self.api.calls[-1][-1], OTHER)
        self.api.props[OTHER, gp._EXT] = gp._TOPMOST
        surface.update(VIEW, ROOT)
        self.assertIsNone(self.api.calls[-1][-1])
        self.api.u.GetForegroundWindow.return_value = BL2
        surface.update(VIEW, ROOT)
        self.assertEqual(self.api.calls[-1][1], ROOT)
        self.assertEqual(self.api.calls[-1][-1], BL2)

    def test_monitor_pipe_exit_restores_even_from_hidden_tab(self):
        self.api.props[VIEW, gp._STYLE] = 0
        self.assertEqual(self.follow(Mock(side_effect=[True, False])), 0)
        self.assertTrue(self.api.calls)
        self.assert_restored()

    def test_monitor_handle_reassigned_stops_tracking(self):
        self.clock.sleep.side_effect = lambda _: self.api.owners.update({ROOT: 999})
        self.assertEqual(self.follow(Mock(side_effect=[True, True])), 0)
        self.assert_restored()

    def test_reused_game_handle_never_modified_on_exit_or_reacquisition(self):
        for still_connected in (True, False):
            self.api = Desktop()
            def reassign(_):
                self.api.owners[BL2] = 999
                self.api.calls.clear()
            self.clock.sleep.side_effect = reassign
            self.assertEqual(self.follow(Mock(side_effect=[True, still_connected, False])), 0)
            self.assertFalse(self.api.calls)

    def test_attach_failure_after_style_change_still_restores(self):
        place = self.api.place
        def fail_once(hwnd, flags, *args):
            if flags & gp._FRAMECHANGED and not flags & gp._SHOW:
                raise OSError()
            place(hwnd, flags, *args)
        self.api.place = fail_once
        with self.assertRaises(OSError):
            self.follow(Mock(side_effect=[True, False]))
        self.assert_restored()

    def test_intermediate_restore_error_still_shows_the_game(self):
        surface = self.attached()
        self.api.put = Mock(side_effect=[OSError(), None])
        surface.restore()
        self.assertEqual(self.api.put.call_count, 2)
        self.assertTrue(self.api.u.IsWindowVisible(BL2))
        self.assertEqual(self.api.rect(BL2), ORIGINAL)

    def test_last_restore_error_uses_no_activate_fallback_only_for_own_game(self):
        for owner in (PID, 999):
            self.api = Desktop()
            surface = self.attached()
            def fail_show(hwnd, flags, *args):
                if flags & gp._SHOW:
                    self.api.owners[BL2] = owner
                    raise OSError()
            self.api.place = fail_show
            surface.restore()
            if owner == PID:
                self.api.u.ShowWindowAsync.assert_called_once_with(BL2, 4)
            else:
                self.api.u.ShowWindowAsync.assert_not_called()

    def test_video_mode_change_stops_following_and_restores(self):
        self.clock.sleep.side_effect = lambda _: setattr(self.api, "client", (960, 540))
        with self.assertRaises(ValueError):
            self.follow(Mock(side_effect=[True, True, False]))
        self.assert_restored()

    def test_unmatched_game_times_out_without_changes(self):
        self.api.name = "SplashScreen"
        self.clock.monotonic.side_effect = [0, 121]
        self.assertEqual(self.follow(Mock(side_effect=[True, False])), 1)
        self.assertFalse(self.api.calls)


if __name__ == "__main__":
    unittest.main()
