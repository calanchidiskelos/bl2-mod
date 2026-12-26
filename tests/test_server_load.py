"""Synthetic Windows counters only. No process discovery, clocks or live handles."""
import ctypes as ct
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
import server_load as load


class LoadTests(unittest.TestCase):
    def setUp(self):
        self.win = Mock()
        self.win.memory.return_value = 2048
        self.win.system.return_value = (100, 200, 300)
        self.win.process.return_value = (1000, 100, 200)
        self.clock = self.enterContext(patch.object(load, "monotonic_ns", return_value=0))
        self.enterContext(patch.object(load, "_Windows", return_value=self.win))
        self.meter = load.LoadMeter()
        self.initial = dict(cpu=None, game_cpu=None, free_mb=2048)

    def test_system_percent_and_process_core_equivalents(self):
        self.assertEqual(self.meter.sample(42), self.initial)
        self.clock.return_value = 2_000_000_000
        self.win.system.return_value = (130, 240, 340)
        self.win.process.return_value = (1000, 10_000_100, 20_000_200)
        self.assertEqual(self.meter.sample(42), dict(cpu=62.5, game_cpu=150., free_mb=2048))
        self.clock.return_value += 500_000_000
        self.win.system.return_value = (170, 280, 340)
        self.assertEqual(self.meter.sample(42), dict(cpu=0., game_cpu=0., free_mb=2048))
        self.clock.return_value += 500_000_000
        self.win.system.return_value = (170, 280, 350)
        self.assertEqual(self.meter.sample(42)["cpu"], 100.)

    def test_new_pid_or_creation_time_needs_a_fresh_baseline(self):
        self.meter.sample(42)
        for pid, stamp in ((43,1000), (43,1001)):
            self.clock.return_value += 1_000_000_000
            self.win.process.return_value = (stamp, 10_000, 20_000)
            self.assertEqual(self.meter.sample(pid), self.initial)
            self.clock.return_value += 1_000_000_000
            self.assertEqual(self.meter.sample(pid)["game_cpu"], 0.)

    def test_time_reversal_bad_counters_and_no_system_progress(self):
        self.meter.sample(42)
        self.clock.return_value = 1_000_000_000
        self.win.system.return_value = (130, 220, 310)
        self.win.process.return_value = (1000, 50, 300)
        self.assertEqual(self.meter.sample(42), self.initial)
        self.clock.return_value = 2_000_000_000
        self.win.process.return_value = (1000, 10_000_000, 300)
        self.assertEqual(self.meter.sample(42), self.initial)
        self.clock.return_value = 3_000_000_000
        self.assertIsNone(self.meter.sample(42)["cpu"])
        self.assertEqual(self.meter.sample(42), self.initial)
        self.meter.sample(42)
        self.clock.return_value = 1
        self.assertEqual(self.meter.sample(42), self.initial)
        self.clock.side_effect = OSError()
        self.assertEqual(self.meter.sample(42), self.initial)

    def test_missing_values_stay_unknown_without_masking_other_sensors(self):
        self.meter.sample(42)
        self.clock.return_value = 1_000_000_000
        self.win.process.side_effect = PermissionError()
        self.win.system.return_value = (200, 400, 350)
        self.assertEqual(self.meter.sample(42), dict(cpu=60., game_cpu=None, free_mb=2048))
        self.clock.return_value += 1_000_000_000
        self.win.process.side_effect = None
        self.win.system.side_effect = OSError()
        self.assertEqual(self.meter.sample(42), self.initial)
        self.clock.return_value += 1_000_000_000
        self.win.memory.side_effect = OSError()
        self.assertEqual(self.meter.sample(42), dict(cpu=None, game_cpu=0., free_mb=None))

    def test_invalid_pid_never_queries_a_process(self):
        for pid in (None, 0, -1, True, 2**32, "123"):
            self.assertEqual(self.meter.sample(pid), self.initial)
        self.win.process.assert_not_called()

    def test_unavailable_api(self):
        with patch.object(load, "_Windows", side_effect=AttributeError()):
            self.assertEqual(load.LoadMeter().sample(42), dict(cpu=None, game_cpu=None, free_mb=None))


class WindowsTests(unittest.TestCase):
    def setUp(self):
        self.dll = Mock()
        self.enterContext(patch.object(ct, "WinDLL", create=True, return_value=self.dll))
        self.win = load._Windows()

    def test_64_bit_readings_only_query_the_specified_pid(self):
        def times(handle, created, ended, kernel, user):
            created.dwHighDateTime, created.dwLowDateTime = 1, 5
            user.dwHighDateTime, kernel.dwLowDateTime = 2, 8
            return True

        def exit_code(handle, code):
            code.value = 259
            return True

        self.dll.OpenProcess.return_value = 123
        self.dll.GetProcessTimes.side_effect = times
        self.dll.GetExitCodeProcess.side_effect = exit_code
        self.assertEqual(self.win.process(42), (2**32+5, 8, 2**33))
        self.dll.OpenProcess.assert_called_once_with(0x1000, False, 42)
        self.dll.CloseHandle.assert_called_once_with(123)

    def test_no_handle_leaks_when_process_exits_or_query_fails(self):
        self.dll.OpenProcess.return_value = 0
        self.assertIsNone(self.win.process(42))
        self.dll.CloseHandle.assert_not_called()
        self.dll.OpenProcess.return_value = 123
        self.dll.GetProcessTimes.return_value = False
        self.assertIsNone(self.win.process(42))
        self.dll.GetProcessTimes.return_value = True
        self.assertIsNone(self.win.process(42))
        self.dll.GetProcessTimes.side_effect = OSError()
        self.assertIsNone(load._optional(self.win.process, 42))
        self.assertEqual(self.dll.CloseHandle.call_count, 3)

    def test_memory_structure_size_and_units(self):
        def memory(info):
            self.assertEqual(info.dwLength, 64)
            info.ullTotalPhys = 16 << 30
            info.ullAvailPhys = (5 << 30) + 123
            return True

        self.dll.GlobalMemoryStatusEx.side_effect = memory
        self.assertEqual(self.win.memory(), 5120)
