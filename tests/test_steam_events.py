"""Fixture-only tests for the local Steam event summary."""
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
import steam_events as events


_DOWN = (b"[2026-12-20 14:17:55] [Logged Off, 4, 0][U:1:12345678]] "
         b"ConnectionDisconnected('I/O Operation Failed') (192.0.2.1:1234)\r\n")
_UP = (b"[2026-12-20 14:17:57] [Logged On, 4, 11][U:1:12345678]] "
       b"RecvMsgClientLogOnResponse() : processing complete\r\n")


class EventTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.log = root / "logs" / "connection_log.txt"
        self.log.parent.mkdir()
        roots = patch.object(events.steam_bl2, "_roots", return_value=[root / "missing", root])
        roots.start()
        self.addCleanup(roots.stop)

    def test_no_log_or_invalid_date(self):
        self.assertEqual(events.recent(), events._UNKNOWN)
        self.log.write_bytes(b"\xff\n" + _DOWN.replace(b"12-20", b"13-99"))
        self.assertEqual(events.recent(), events._UNKNOWN)

    def test_history_contains_only_timestamps_and_labels(self):
        self.log.write_bytes(b"\xef\xbb\xbf" + _DOWN + _UP)
        item = events.recent()
        self.assertEqual(item.title, "Riconnessione Steam registrata")
        self.assertEqual(item.detail, "Disconnessione 20/12/2026 14:17:55 · Rientro 14:17:57")
        self.assertNotIn("192.0.2", repr(item))
        self.assertNotIn("12345678", repr(item))

    def test_later_disconnect_overrides_reconnection(self):
        self.log.write_bytes(_DOWN + _UP + _DOWN.replace(b"14:17", b"14:19"))
        item = events.recent()
        self.assertIn("Disconnessione", item.title)
        self.assertIn("14:19:55", item.detail)
        self.assertNotIn("14:17:57", item.detail)

    def test_no_success_from_attempt_or_network_probe(self):
        self.log.write_bytes(_DOWN + _UP.replace(b"Logged On", b"Logging On")
                             + b"[2026-12-20 14:18:11] IPv6 HTTP connectivity test - TIMEOUT\n")
        self.assertIn("Disconnessione", events.recent().title)

    def test_two_dates_when_crossing_midnight(self):
        self.log.write_bytes(_DOWN.replace(b"14:17:55", b"23:59:58")
                             + _UP.replace(b"20 14:17:57", b"21 00:00:02"))
        item = events.recent()
        self.assertIn("20/12/2026 23:59:58", item.detail)
        self.assertIn("21/12/2026 00:00:02", item.detail)

    def test_earlier_history_outside_tail_is_ignored(self):
        self.log.write_bytes(_DOWN + b"x" * events._LIMIT + b"\n" + _UP)
        self.assertEqual(events.recent(), events.Event("Accesso a Steam registrato", "20/12/2026 14:17:57"))
