"""Synthetic Win32 calls only. No desktop or game is required."""
import ctypes as ct
from ctypes import wintypes as w
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, call, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
from ingame import system_pointer as pointer


class PointerTests(unittest.TestCase):
    def setUp(self):
        self.exe = r"C:\Steam\BL2\Binaries\Win32\Borderlands2.EXE"
        self.kernel = Mock(spec=["GetModuleFileNameW"])
        self.kernel.GetModuleFileNameW.side_effect = self.module_name
        self.user = Mock(spec=["GetForegroundWindow", "GetWindowThreadProcessId",
                               "GetCursorInfo", "ScreenToClient", "GetClientRect"])
        self.load = Mock(side_effect={"kernel32": self.kernel, "user32": self.user}.__getitem__)
        self.owner = 42
        self.flags, self.handle = 1, 123
        self.x, self.y = -800, 700
        self.width, self.height = 1200, 800
        self.user.GetForegroundWindow.return_value = 456
        self.user.GetWindowThreadProcessId.side_effect = self.process
        self.user.GetCursorInfo.side_effect = self.cursor
        self.user.ScreenToClient.side_effect = self.convert
        self.user.GetClientRect.side_effect = self.rect
        self.enterContext(patch.object(pointer, "os", SimpleNamespace(name="nt", getpid=lambda: 42)))
        self.enterContext(patch.object(ct, "WinDLL", self.load, create=True))
        pointer._api.cache_clear()
        self.addCleanup(pointer._api.cache_clear)

    def module_name(self, module, buffer, length):
        self.assertIsNone(module)
        buffer.value = self.exe
        return len(self.exe)

    def process(self, hwnd, output):
        self.assertEqual(hwnd, 456)
        ct.cast(output, w.LPDWORD).contents.value = self.owner
        return 17

    def cursor(self, output):
        info = ct.cast(output, ct.POINTER(pointer._CursorInfo)).contents
        self.assertEqual(info.cbSize, ct.sizeof(pointer._CursorInfo))
        info.flags, info.hCursor = self.flags, self.handle
        info.ptScreenPos.x, info.ptScreenPos.y = self.x, self.y
        return True

    def convert(self, hwnd, output):
        self.assertEqual(hwnd, 456)
        point = ct.cast(output, w.LPPOINT).contents
        point.x += 1100
        point.y -= 100
        return True

    def rect(self, hwnd, output):
        self.assertEqual(hwnd, 456)
        rect = ct.cast(output, w.LPRECT).contents
        rect.right, rect.bottom = self.width, self.height
        return True

    def connect(self):
        # Simulate the game's architecture for binding only, never for struct sizing.
        with patch.object(ct, "sizeof", return_value=4):
            pointer._api()

    def test_skip_non_windows_and_64_bit_processes(self):
        for system, size in (("posix", 4), ("nt", 8)):
            pointer._api.cache_clear()
            pointer.os.name = system
            with patch.object(ct, "sizeof", return_value=size):
                self.assertIsNone(pointer.sample())
        self.load.assert_not_called()

    def test_python_never_reads_foreground_or_cursor(self):
        self.exe = r"C:\Borderlands2.exe\python.exe"
        self.connect()
        self.assertIsNone(pointer.sample())
        self.load.assert_called_once_with("kernel32")
        self.assertFalse(self.user.mock_calls)

    def test_unavailable_or_truncated_image_does_not_load_user32(self):
        for result in (0, 32768, OSError("no image")):
            pointer._api.cache_clear()
            self.kernel.GetModuleFileNameW.side_effect = [result]
            self.connect()
            self.assertIsNone(pointer.sample())
        self.assertNotIn(call("user32"), self.load.mock_calls)

    def test_missing_api(self):
        del self.user.GetCursorInfo
        self.connect()
        self.assertIsNone(pointer.sample())
        self.assertFalse(self.user.mock_calls)

    def test_client_fractions_and_exclusive_bounds(self):
        self.connect()
        self.assertIs(self.user.GetForegroundWindow.restype, w.HWND)
        self.assertEqual(self.user.GetWindowThreadProcessId.argtypes, [w.HWND, w.LPDWORD])
        self.assertEqual(pointer.sample(), (0.25, 0.75))
        self.x, self.y = -1100, 100
        self.assertEqual(pointer.sample(), (0.0, 0.0))
        self.x, self.y = 99, 899
        self.assertEqual(pointer.sample(), (1199 / 1200, 799 / 800))
        for self.x, self.y in ((100, 800), (80, 900), (-1101, 500), (10, 99)):
            self.assertEqual(pointer.sample(), ())
        self.width = self.height = 0
        self.x, self.y = -1100, 100
        self.assertEqual(pointer.sample(), ())
        self.assertEqual(self.load.mock_calls, [call("kernel32"), call("user32")])

    def test_hidden_suppressed_or_unavailable_cursor(self):
        self.connect()
        for self.flags in (0, 2, 3):
            self.assertIsNone(pointer.sample())
        self.user.GetCursorInfo.side_effect = [False]
        self.assertIsNone(pointer.sample())
        self.user.ScreenToClient.assert_not_called()

    def test_no_cursor_query_with_foreign_or_missing_foreground(self):
        self.connect()
        self.owner = 77
        self.assertEqual(pointer.sample(), ())
        self.user.GetWindowThreadProcessId.side_effect = [0]
        self.assertEqual(pointer.sample(), ())
        self.user.GetForegroundWindow.return_value = None
        self.assertEqual(pointer.sample(), ())
        self.user.GetCursorInfo.assert_not_called()

    def test_visible_but_invalid_or_lost_focus_blocks_pointing(self):
        self.connect()
        self.handle = None
        self.assertEqual(pointer.sample(), ())
        self.handle = 123
        self.user.GetForegroundWindow.side_effect = [456, 457]
        self.assertEqual(pointer.sample(), ())

    def test_conversion_failure_never_falls_back_to_virtual_click(self):
        self.connect()
        self.user.ScreenToClient.side_effect = [False, OSError("window closed")]
        self.assertEqual(pointer.sample(), ())
        self.assertEqual(pointer.sample(), ())
        self.user.ScreenToClient.side_effect = self.convert
        self.user.GetClientRect.side_effect = [False]
        self.assertEqual(pointer.sample(), ())
