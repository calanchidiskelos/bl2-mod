"""Synchronous event routing with a fake driver, no game or SDK imports."""
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
import unittest
from unittest.mock import Mock, patch
from weakref import ref


def load_events():
    path = Path(__file__).resolve().parents[1] / "app" / "ingame" / "events.py"
    spec = spec_from_file_location("_events_test", path)
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


events = load_events()
PRE = events.Phase.PRE
POST = events.Phase.POST
FINALLY = events.Phase.POST_UNCONDITIONAL
KEY = ("damage", PRE, "first")


class DriverTests(unittest.TestCase):
    def setUp(self):
        self.driver = Mock(spec=["watch", "forget", "claim", "release", "log"])
        self.driver.watch.return_value = self.driver.claim.return_value = True
        self.bus = events.Events(self.driver)

    def test_live_delivery_preserves_arguments_and_results_but_disallows_replay(self):
        obj, args = object(), object()
        handler = Mock(return_value=(events.BLOCK, True))
        self.assertTrue(self.bus.listen(*KEY, handler))
        self.assertEqual(self.bus.handlers, (KEY,))
        self.assertEqual(self.driver.watch.call_args.args[:-1], KEY)
        deliver = self.driver.watch.call_args.args[-1]
        self.assertEqual(deliver(obj, args), (events.BLOCK, True))
        handler.assert_called_once_with(obj, args)
        self.assertTrue(self.bus.command("mod", lambda text: text.upper()))
        self.assertEqual(self.driver.claim.call_args.args[-1]("status"), "STATUS")
        with self.assertRaises(RuntimeError):
            self.bus.replay("damage", PRE, obj, args)
        self.assertEqual(handler.call_count, 1)

    def test_duplicate_or_invalid_registration_never_reaches_driver(self):
        callback = Mock()
        self.bus.listen(*KEY, callback)
        self.bus.command("mod", callback)
        for register, args in ((self.bus.listen, (*KEY, Mock())),
                               (self.bus.listen, ("x", PRE.value, "id", Mock())),
                               (self.bus.listen, ("x", PRE, "id", None)),
                               (self.bus.command, ("mod", Mock())),
                               (self.bus.command, ("invalid", None))):
            with self.assertRaises(ValueError):
                register(*args)
        self.assertEqual(self.driver.watch.call_count, 1)
        self.assertEqual(self.driver.claim.call_count, 1)
        self.assertTrue(self.bus.listen(KEY[0], POST, KEY[2], callback))

    def test_failed_claim_and_failed_watch_do_not_transfer_ownership_on_retry(self):
        self.driver.claim.side_effect = [False, True]
        self.driver.watch.side_effect = [False, True]
        callback = Mock(return_value=events.BLOCK)
        self.assertFalse(self.bus.command("mod", callback))
        self.assertFalse(self.bus.listen(*KEY, callback))
        self.assertEqual(self.bus.handlers, ())
        stale_command = self.driver.claim.call_args.args[-1]
        stale_event = self.driver.watch.call_args.args[-1]
        self.assertTrue(self.bus.command("mod", callback))
        self.assertTrue(self.bus.listen(*KEY, callback))
        self.assertIsNone(stale_command("mod"))
        self.assertIsNone(stale_event(None, None))
        callback.assert_not_called()
        self.assertIs(self.driver.claim.call_args.args[-1]("mod"), events.BLOCK)
        self.assertIs(self.driver.watch.call_args.args[-1](None, None), events.BLOCK)
        self.bus.close()
        self.driver.release.assert_called_once_with("mod")
        self.driver.forget.assert_called_once_with(*KEY)

    def test_failed_or_exceptional_subscriptions_are_never_detached(self):
        self.driver.claim.return_value = False
        self.driver.watch.side_effect = RuntimeError("backend failure")
        self.assertFalse(self.bus.command("mod", Mock()))
        with self.assertRaises(RuntimeError):
            self.bus.listen(*KEY, Mock())
        self.bus.close()
        self.driver.release.assert_not_called()
        self.driver.forget.assert_not_called()

    def test_reentrant_claim_rejected_and_exception_allows_fresh_retry(self):
        handler = Mock(return_value=events.BLOCK)

        def claim(name, callback):
            # Do not recurse forever if the re-entry guard regresses.
            self.driver.claim.side_effect = None
            with self.assertRaises(ValueError):
                self.bus.command(name, handler)
            raise RuntimeError("not accepted")

        self.driver.claim.side_effect = claim
        with self.assertRaisesRegex(RuntimeError, "not accepted"):
            self.bus.command("mod", handler)
        stale = self.driver.claim.call_args.args[-1]
        self.assertTrue(self.bus.command("mod", handler))
        self.assertIsNone(stale("stale"))
        self.assertIs(self.driver.claim.call_args.args[-1]("live"), events.BLOCK)
        handler.assert_called_once_with("live")
        self.assertEqual(self.driver.claim.call_count, 2)

    def test_wrong_thread_cannot_register_deliver_replay_or_close(self):
        handler = Mock()
        self.bus.listen(*KEY, handler)
        self.bus.command("mod", handler)
        offline = events.Events()
        offline.listen(*KEY, handler)
        with patch.object(events, "get_ident", return_value=-1):
            self.assertIsNone(self.driver.watch.call_args.args[-1](None, None))
            self.assertIsNone(self.driver.claim.call_args.args[-1]("mod"))
            handler.assert_not_called()
            with self.assertRaises(RuntimeError):
                self.bus.command("another", handler)
            with self.assertRaises(RuntimeError):
                self.bus.listen("another", PRE, "id", handler)
            with self.assertRaises(RuntimeError):
                offline.replay("damage", PRE, None, None)
            with self.assertRaises(RuntimeError):
                self.bus.close()
        self.assertFalse(self.bus.closed)
        self.driver.release.assert_not_called()
        self.driver.forget.assert_not_called()
        self.bus.close()
        with patch.object(events, "get_ident", return_value=-1):
            self.bus.close()
        self.driver.release.assert_called_once_with("mod")
        self.driver.forget.assert_called_once_with(*KEY)

    def test_close_disarms_callbacks_before_detaching_and_continues_after_failures(self):
        order = []
        other = ("pickup", FINALLY, "second")
        handler = Mock(return_value=events.BLOCK)
        self.bus.listen(*KEY, handler)
        event = self.driver.watch.call_args.args[-1]
        self.bus.command("mod", handler)
        command = self.driver.claim.call_args.args[-1]
        self.bus.listen(*other, handler)
        self.bus.command("status", handler)

        def detach(*key):
            order.append(key)
            self.bus.close()  # Re-enter before the remaining detaches complete.
            command("test")
            event(None, None)
            if key in (("status",), other):
                raise RuntimeError("private input")

        self.driver.release.side_effect = self.driver.forget.side_effect = detach
        self.bus.close()
        self.bus.close()
        self.assertEqual(order, [("status",), ("mod",), other, KEY])
        self.assertEqual(self.driver.log.warning.call_count, 2)
        self.assertNotIn("private input", str(self.driver.log.warning.call_args_list))
        self.assertTrue(self.bus.closed)
        self.assertEqual(self.bus.handlers, ())
        self.assertIsNone(event(None, None))
        self.assertIsNone(command("test"))
        handler.assert_not_called()
        with self.assertRaises(RuntimeError):
            self.bus.listen(*KEY, handler)
        with self.assertRaises(RuntimeError):
            self.bus.command("mod", handler)

    def test_failed_detach_does_not_retain_handler(self):
        def handler(*args):
            return events.BLOCK

        weak = ref(handler)
        self.bus.listen(*KEY, handler)
        self.bus.command("mod", handler)
        self.driver.forget.side_effect = self.driver.release.side_effect = OSError
        del handler
        self.bus.close()
        self.assertIsNone(weak())
        self.assertIsNone(self.driver.watch.call_args.args[-1](None, None))
        self.assertIsNone(self.driver.claim.call_args.args[-1]("test"))

    def test_driver_closing_during_subscription_cannot_resurrect_session(self):
        handler = Mock()

        def subscribe(*args):
            args[-1](None, None)  # A route is not live until accepted.
            self.bus.close()
            return True

        self.driver.watch.side_effect = subscribe
        try:
            accepted = self.bus.listen(*KEY, handler)
        except RuntimeError:
            accepted = False
        self.assertFalse(accepted)
        self.assertTrue(self.bus.closed)
        self.assertEqual(self.bus.handlers, ())
        self.driver.forget.assert_called_once_with(*KEY)
        handler.assert_not_called()

    def test_command_accepted_during_close_is_released_exactly_once(self):
        handler = Mock()

        def claim(name, callback):
            self.bus.close()
            return True

        self.driver.claim.side_effect = claim
        self.assertFalse(self.bus.command("mod", handler))
        self.bus.close()
        self.driver.release.assert_called_once_with("mod")
        self.assertIsNone(self.driver.claim.call_args.args[-1]("test"))
        handler.assert_not_called()


class ReplayTests(unittest.TestCase):
    def test_replay_filters_by_phase_and_stops_on_first_non_none_including_false(self):
        bus = events.Events()
        calls = []
        bus.listen("other", PRE, "first", lambda *_: calls.append("other"))
        bus.listen("damage", POST, "first", lambda *_: events.BLOCK)
        bus.listen(*KEY, lambda obj, args: calls.append((obj, args)))
        bus.listen("damage", PRE, "second", lambda *_: False)
        bus.listen("damage", PRE, "third", lambda *_: calls.append("late"))
        self.assertIs(bus.replay("damage", PRE, 1, 2), False)
        self.assertIs(bus.replay("damage", POST, 1, 2), events.BLOCK)
        with self.assertRaises(KeyError):
            bus.replay("damage", FINALLY, 1, 2)
        self.assertEqual(calls, [(1, 2)])

    def test_replay_snapshots_listeners_and_stops_after_reentrant_close(self):
        bus = events.Events()
        calls = []

        def first(obj, args):
            if not calls:
                bus.listen("damage", PRE, "new", lambda *_: calls.append("new"))
            calls.append("first")
            bus.replay("nested", POST, obj, args)

        bus.listen(*KEY, first)
        bus.listen("nested", POST, "inner", lambda obj, args: bus.close() if obj else None)
        bus.listen("damage", PRE, "last", lambda *_: calls.append("last"))
        bus.replay("damage", PRE, False, None)
        self.assertEqual(calls, ["first", "last"])
        bus.replay("damage", PRE, True, None)
        self.assertEqual(calls, ["first", "last", "first"])
        with self.assertRaises(RuntimeError):
            bus.replay("damage", PRE, False, None)


if __name__ == "__main__":
    unittest.main()
