"""Exercise a pinned x64 driver with synthetic data only. No BL2 or SDK."""
from concurrent.futures import ThreadPoolExecutor
from importlib import import_module
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import ModuleType
import unittest
from unittest.mock import Mock, patch


package = ModuleType("_native_driver_test")
package.__path__ = [str(Path(__file__).resolve().parents[1] / "app" / "ingame")]
with patch.dict(sys.modules, {package.__name__: package}):
    driver = import_module(package.__name__ + ".driver")
    events = import_module(package.__name__ + ".events")

BUILD = os.environ.get("BL2_DRIVER_TEST_DIR")
PRE, POST, ALWAYS = events.Phase.PRE, events.Phase.POST, events.Phase.POST_UNCONDITIONAL
ROSTER = (2, 0, 2, 6, 6, 2, 0, 0, 0, 0, 0, 5, 5, 5, 5, 0)


def provider():
    fake = Mock(spec=["objects", "watch", "forget", "claim", "release", "log"])
    fake.objects = driver.GameObjects(find_object=Mock(), find_class=Mock(), find_enum=Mock(),
                                      construct_object=Mock(), make_struct=Mock(), weak=Mock())
    fake.watch.return_value = fake.claim.return_value = True
    return fake


class IntegrityTests(unittest.TestCase):
    def test_unverified_binary_never_loads_and_hybrid_keeps_original_provider(self):
        source = provider()
        with TemporaryDirectory() as tmp, patch.object(driver.ct, "PyDLL") as load:
            root = Path(tmp).resolve()
            self.assertIs(driver.hybrid(source, root), source)
            source.log.warning.assert_not_called()
            folder = root / "Programs" / "BL2 Mod" / "Indipendente" / driver._VERSION / "native"
            for arch in ("x64", "x86"):
                (folder / arch).mkdir(parents=True)
                (folder / arch / "bl2_driver.dll").write_bytes(b"wrong hash")
            with self.assertRaises(ValueError):
                driver.Driver(folder, offline=True)
            self.assertIs(driver.hybrid(source, root), source)
            source.log.warning.assert_called_once()
            load.assert_not_called()


@unittest.skipUnless(BUILD, "Set BL2_DRIVER_TEST_DIR to the native build containing x64")
class NativeDriverTests(unittest.TestCase):
    def setUp(self):
        self.folder = Path(BUILD).resolve(strict=True)
        self.provider = provider()

    def test_standalone_accepts_only_post_roster_and_no_commands(self):
        d = driver.Driver(self.folder)
        callback = Mock(return_value="delivered")
        for name, phase in (("host.roster", PRE), ("host.roster", ALWAYS), ("pickup", POST)):
            self.assertFalse(d.watch(name, phase, "listener", callback))
        self.assertFalse(d.claim("mod", callback))
        with self.assertRaises(RuntimeError):
            d.invoke("mod", "help", 4)
        self.assertTrue(d.watch("host.roster", POST, "listener", callback))
        self.assertIsNone(d.emit("pickup", POST, None, None))
        self.assertEqual(d.emit("host.roster", POST, None, ROSTER), "delivered")
        callback.assert_called_once_with(None, ROSTER)
        with self.assertRaises(RuntimeError):
            d.close()
        d.forget("host.roster", POST, "listener")
        d.close()
        d.close()
        with self.assertRaises(RuntimeError):
            d.emit("host.roster", POST, None, ROSTER)

    def test_changes_preserve_native_mask_and_reject_wrapping_before_ctypes(self):
        d = driver.Driver(self.folder)
        self.assertEqual(d.changes(None, ROSTER), 1)
        self.assertEqual(d.changes(ROSTER, ROSTER), 0)
        other = (3, 1, 3, 4, 4, 0, 2, 0, 0, 0, 0, 5, 0, 5, 5, 0)
        self.assertEqual(d.changes(ROSTER, other), 2 | 4 | 8 | 16)
        for bad in (list(ROSTER), ROSTER[:-1], ROSTER+(0,), (0,)*16,
                    *(ROSTER[:-1]+(n,) for n in (False, -1, 2**32, 0.0, "0", 1))):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                d.changes(None, bad)
            with self.assertRaises(ValueError):
                d.changes(bad, ROSTER)
        d.close()

    def test_offline_commands_are_exclusive_and_separate_from_event_phases(self):
        d = driver.Driver(self.folder, offline=True)
        command = Mock(return_value=events.BLOCK)
        self.assertFalse(d.claim("", command))
        self.assertFalse(d.claim("mod", None))
        self.assertTrue(d.claim("mod", command))
        self.assertFalse(d.claim("mod", Mock()))
        for phase in (PRE, POST, ALWAYS):
            handler = Mock(return_value=phase)
            self.assertTrue(d.watch("mod", phase, "same", handler))
            self.assertFalse(d.watch("mod", phase, "same", handler))
            self.assertIs(d.emit("mod", phase, 1, 2), phase)
            handler.assert_called_once_with(1, 2)
        self.assertEqual(d.count, 4)
        self.assertIs(d.invoke("mod", "help", 4), events.BLOCK)
        command.assert_called_once_with("help", 4)
        d.release("mod")
        self.assertIsNone(d.invoke("mod", "help", 4))
        for phase in (PRE, POST, ALWAYS):
            d.forget("mod", phase, "same")
        d.close()

    def test_nested_delivery_and_ticket_reuse_do_not_reorder_in_flight_calls(self):
        d = driver.Driver(self.folder, offline=True)
        seen = []

        def start(*_):
            seen.append("first")
            if len(seen) == 1:
                d.forget("outer", PRE, "removed")
                self.assertTrue(d.watch("outer", PRE, "removed", lambda *_: seen.append("new")))
                d.emit("inner", POST, None, None)

        d.watch("outer", PRE, "first", start)
        d.watch("outer", PRE, "removed", lambda *_: seen.append("old"))
        d.watch("outer", PRE, "last", lambda *_: seen.append("last"))
        d.watch("inner", POST, "inner", lambda *_: seen.append("inner"))
        d.emit("outer", PRE, None, None)
        self.assertEqual(seen, ["first", "inner", "last"])
        d.emit("outer", PRE, None, None)
        self.assertEqual(seen[3:], ["first", "last", "new"])
        for key in ("first", "last", "removed"):
            d.forget("outer", PRE, key)
        d.forget("inner", POST, "inner")
        d.close()

    def test_close_from_first_handler_stops_current_delivery_and_rejects_future_work(self):
        d = driver.Driver(self.folder, offline=True)
        bus = events.Events(d)
        late = Mock()

        def stop(*_):
            bus.close()
            d.close()

        bus.listen("event", PRE, "first", stop)
        bus.listen("event", PRE, "second", late)
        self.assertIsNone(d.emit("event", PRE, None, None))
        late.assert_not_called()
        self.assertTrue(d.closed)
        self.assertEqual(d.count, 0)
        with self.assertRaises(RuntimeError):
            d.claim("mod", late)
        with self.assertRaises(RuntimeError):
            d.changes(None, ROSTER)

    def test_limit_releases_slot_and_is_scoped_to_each_session(self):
        full = driver.Driver(self.folder, offline=True)
        other = driver.Driver(self.folder, offline=True)
        for i in range(96):
            self.assertTrue(full.watch("tick", PRE, str(i), Mock()))
        with self.assertRaises(RuntimeError):
            full.claim("overflow", Mock())
        self.assertEqual(full.count, 96)
        self.assertTrue(other.claim("overflow", Mock()))
        full.forget("tick", PRE, "0")
        self.assertTrue(full.claim("overflow", Mock()))
        for i in range(1, 96):
            full.forget("tick", PRE, str(i))
        for d in (full, other):
            d.release("overflow")
            d.close()

    def test_provider_requires_game_objects_and_disallows_simulation(self):
        with self.assertRaises(ValueError):
            driver.Driver(self.folder, provider=self.provider, offline=True)
        with self.assertRaises(ValueError):
            driver.Driver(self.folder, provider=Mock(objects=object()))
        d = driver.Driver(self.folder, provider=self.provider)
        self.assertIs(d.objects, self.provider.objects)
        self.assertIs(d.log, self.provider.log)
        with self.assertRaises(RuntimeError):
            d.emit("event", POST, 1, 2)
        with self.assertRaises(RuntimeError):
            d.invoke("mod", "help", 4)
        d.close()

    def test_provider_one_registration_per_phase_and_original_identity_on_detach(self):
        d = driver.Driver(self.folder, provider=self.provider)
        seen = []
        d.watch("event", PRE, "one", lambda *_: seen.append(1))
        d.watch("event", PRE, "two", lambda *_: False)
        last = Mock()
        d.watch("event", PRE, "three", last)
        self.provider.watch.assert_called_once()
        before = self.provider.watch.call_args.args[-1]
        d.watch("event", ALWAYS, "one", lambda *_: seen.append(4))
        self.assertEqual(self.provider.watch.call_count, 2)
        after = self.provider.watch.call_args.args[-1]
        self.assertIs(before(None, None), False)
        last.assert_not_called()
        after(None, None)
        self.assertEqual(seen, [1, 4])
        d.forget("event", PRE, "one")
        d.forget("event", PRE, "two")
        self.provider.forget.assert_not_called()
        before("obj", "args")
        last.assert_called_once_with("obj", "args")
        d.forget("event", PRE, "three")
        self.provider.forget.assert_called_once_with("event", PRE, "one")
        d.forget("event", ALWAYS, "one")
        self.assertEqual(d.count, 0)
        d.close()

    def test_rejected_or_failed_provider_callbacks_remain_inert_after_retry(self):
        d = driver.Driver(self.folder, provider=self.provider)
        listener = Mock(return_value=events.BLOCK)
        self.provider.watch.side_effect = [False, RuntimeError("failure"), True]
        self.provider.claim.side_effect = [False, True]
        self.assertFalse(d.watch("event", POST, "one", listener))
        with self.assertRaises(RuntimeError):
            d.watch("event", POST, "one", listener)
        self.assertFalse(d.claim("mod", listener))
        self.assertEqual(d.count, 0)
        self.assertTrue(d.watch("event", POST, "one", listener))
        self.assertTrue(d.claim("mod", listener))
        for call in self.provider.watch.call_args_list[:2] + self.provider.claim.call_args_list[:1]:
            self.assertIsNone(call.args[-1](1, 2))
        listener.assert_not_called()
        self.assertIs(self.provider.watch.call_args.args[-1](1, 2), events.BLOCK)
        self.assertIs(self.provider.claim.call_args.args[-1]("help", 4), events.BLOCK)
        d.release("mod")
        d.forget("event", POST, "one")
        d.close()

    def test_generation_after_failed_detach_and_events_cleanup(self):
        d = driver.Driver(self.folder, provider=self.provider)
        listener = Mock(return_value=events.BLOCK)
        old = events.Events(d)
        old.listen("event", PRE, "one", listener)
        old.command("mod", listener)
        stale = self.provider.watch.call_args.args[-1], self.provider.claim.call_args.args[-1]
        self.provider.forget.side_effect = self.provider.release.side_effect = RuntimeError
        old.close()
        self.assertEqual(self.provider.log.warning.call_count, 2)
        self.assertEqual(d.count, 0)
        self.provider.forget.side_effect = self.provider.release.side_effect = None
        new = events.Events(d)
        new.listen("event", PRE, "one", listener)
        new.command("mod", listener)
        for callback in stale:
            self.assertIsNone(callback(None, None))
        listener.assert_not_called()
        self.assertIs(self.provider.watch.call_args.args[-1](1, 2), events.BLOCK)
        self.assertIs(self.provider.claim.call_args.args[-1]("line", 4), events.BLOCK)
        new.close()
        d.close()
        self.assertIsNone(self.provider.watch.call_args.args[-1](1, 2))
        self.assertEqual(listener.call_count, 2)

    def test_reentrant_subscription_cannot_orphan_a_listener_when_provider_refuses(self):
        d = driver.Driver(self.folder, provider=self.provider)
        listener = Mock()

        def subscribe(name, phase, ident, receive):
            self.assertIsNone(receive(None, None))
            self.assertFalse(d.watch(name, phase, "second", listener))
            with self.assertRaises(RuntimeError):
                d.forget(name, phase, ident)
            return False

        self.provider.watch.side_effect = subscribe
        self.assertFalse(d.watch("event", POST, "first", listener))
        self.assertEqual(d.count, 0)
        listener.assert_not_called()
        self.provider.watch.side_effect = None
        self.assertTrue(d.watch("event", POST, "first", listener))
        d.forget("event", POST, "first")
        d.close()

    def test_foreign_thread_cannot_register_remove_deliver_or_close(self):
        d = driver.Driver(self.folder, provider=self.provider)
        listener = Mock()
        d.watch("event", PRE, "one", listener)
        d.claim("mod", listener)
        event = self.provider.watch.call_args.args[-1]
        command = self.provider.claim.call_args.args[-1]
        with ThreadPoolExecutor(max_workers=1) as pool:
            self.assertIsNone(pool.submit(event, 1, 2).result())
            self.assertIsNone(pool.submit(command, "text", 4).result())
            for fn, args in ((d.watch, ("event", PRE, "two", listener)),
                             (d.forget, ("event", PRE, "one")), (d.release, ("mod",)),
                             (d.claim, ("other", listener)), (d.changes, (None, ROSTER)), (d.close, ())):
                with self.assertRaises(RuntimeError):
                    pool.submit(fn, *args).result()
        listener.assert_not_called()
        self.assertEqual(d.count, 2)
        d.forget("event", PRE, "one")
        d.release("mod")
        d.close()


if __name__ == "__main__":
    unittest.main()
