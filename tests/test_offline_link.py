"""Use a byte array and virtual clock, plus an own-process Windows smoke test."""
import os
from pathlib import Path
import sys
import threading
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
import offline_link as link


class Page(bytearray):
    def __enter__(self):
        return self

    def __exit__(self, *args):
        pass

    def close(self):
        pass


class LinkTests(unittest.TestCase):
    def setUp(self):
        self.page = Page(link._SIZE)
        self.enterContext(patch.object(link, "_open", return_value=self.page))
        clock = self.enterContext(patch.object(link, "time"))
        self.now = 1234567890
        clock.monotonic_ns.side_effect = lambda: self.now
        self.server = link.Listener()
        self.addCleanup(self.server.close)
        self.action = Mock(return_value="sent")
        self.stop = Mock()
        self.stop.is_set.return_value = False
        self.stop.wait.side_effect = self.pump

    def pump(self, seconds):
        self.now += int(seconds * 1e9)
        self.server.tick(self.action)
        self.server.tick(self.action)
        return False

    def test_requires_fresh_tick(self):
        self.assertFalse(link.is_ready(1))
        self.assertEqual(link.ask(1, self.stop), "unavailable")
        self.server.tick(self.action)
        self.assertTrue(link.is_ready(1))
        self.now += link._PULSE_NS
        self.assertFalse(link.is_ready(1))
        self.assertEqual(link.ask(1, self.stop), "unavailable")
        self.action.assert_not_called()

    def test_dispatch_once_and_fixed_codes(self):
        self.server.tick(self.action)
        for result in ("sent", "already", "alone_required", "busy", "unavailable", "unknown"):
            self.action.reset_mock()
            self.action.return_value = result
            self.assertEqual(link.ask(1, self.stop), "error" if result == "unknown" else result)
            self.action.assert_called_once_with()
        self.action.side_effect = RuntimeError()
        self.assertEqual(link.ask(1, self.stop), "error")

    def test_dead_panel_cannot_queue_action_after_freeze(self):
        self.server.tick(self.action)
        link._REQUEST.pack_into(self.page, 16, 55, self.server._generation, self.now)
        self.assertEqual(link.ask(1, self.stop), "busy")
        self.now += link._LIFETIME_NS
        self.server.tick(self.action)
        self.action.assert_not_called()

    def test_cancel_and_timeout_leave_no_deferred_action(self):
        self.server.tick(self.action)
        self.stop.wait.side_effect = lambda _: True
        self.assertEqual(link.ask(1, self.stop), "cancelled")
        self.server.tick(self.action)
        def freeze(_):
            self.now += link._LIFETIME_NS
            return False
        self.stop.wait.side_effect = freeze
        self.assertEqual(link.ask(1, self.stop), "timeout")
        self.server.tick(self.action)
        self.action.assert_not_called()

    def test_unload_during_request(self):
        self.server.tick(self.action)
        self.stop.wait.side_effect = lambda _: self.server.close()
        self.assertEqual(link.ask(1, self.stop), "unavailable")
        self.assertFalse(link.is_ready(1))
        self.action.assert_not_called()


@unittest.skipUnless(os.name == "nt", "Windows named mapping")
class OwnProcessTests(unittest.TestCase):
    def test_local_roundtrip(self):
        server = link.Listener()
        self.addCleanup(server.close)
        event = threading.Event()
        action = Mock(return_value="sent")
        server.tick(action)
        self.assertTrue(link.is_ready(os.getpid()))
        with patch.object(event, "wait", side_effect=lambda _: server.tick(action)):
            self.assertEqual(link.ask(os.getpid(), event), "sent")
        action.assert_called_once_with()
        server.close()
        self.assertFalse(link.is_ready(os.getpid()))
