"""Use only a temporary Steam layout and simulated component messages."""
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
import offline_component as component
from deathtrap import PatchError


class ComponentTests(unittest.TestCase):
    def setUp(self):
        temp = self.enterContext(tempfile.TemporaryDirectory())
        self.root = Path(temp).resolve() / "Borderlands 2"
        self.exe = self.root / "Binaries" / "Win32" / "Borderlands2.exe"
        self.exe.parent.mkdir(parents=True)
        self.exe.touch()
        self.mods = self.root / "sdk_mods"
        self.archive = self.mods / "bl2_mod_offline.sdkmod"
        self.info = {"folder": str(self.root), "build": "9218157", "status": "running", "pid": 42}
        self.probe = self.enterContext(patch.object(component.steam_bl2, "probe", return_value=self.info))
        self.ready = self.enterContext(patch.object(component.offline_link, "is_ready", return_value=False))
        self.ask = self.enterContext(patch.object(component.offline_link, "ask", return_value="sent"))
        self.stop = threading.Event()

    def test_create_reproducible_archive_only_when_requested(self):
        status = component.inspect(self.info)
        self.assertTrue(status.can_create)
        self.assertFalse(status.ready)
        self.assertFalse(self.mods.exists())
        self.assertIn("PythonSDK", component.prepare(self.root))
        self.assertEqual(list(self.mods.iterdir()), [self.archive])
        sources = {"bl2_mod_offline/__init__.py": "offline_sdk.py",
                   "bl2_mod_offline/offline_link.py": "offline_link.py"}
        with ZipFile(self.archive) as z:
            self.assertCountEqual(z.namelist(), sources)
            for entry, filename in sources.items():
                source = Path(component.__file__).with_name(filename)
                self.assertEqual(z.read(entry).decode("utf-8"), source.read_text(encoding="utf-8"))
        component.package.cache_clear()
        self.assertEqual(self.archive.read_bytes(), component.package())
        self.assertEqual(self.exe.read_bytes(), b"")
        self.ask.assert_not_called()

    def test_repeat_does_not_replace_or_rewrite(self):
        self.info.update(status="installed", pid=None)
        component.prepare(self.root)
        before = self.archive.stat()
        with patch.object(component.tempfile, "NamedTemporaryFile", side_effect=AssertionError):
            component.prepare(str(self.root))
        after = self.archive.stat()
        self.assertEqual((before.st_ino, before.st_mtime_ns), (after.st_ino, after.st_mtime_ns))
        self.assertEqual(self.archive.read_bytes(), component.package())
        self.assertFalse(component.inspect(self.info).ready)
        self.ready.assert_not_called()

    def test_foreign_archive_even_same_size_is_preserved(self):
        self.mods.mkdir()
        self.ready.return_value = True
        for content in (b"user file", bytes(len(component.package()))):
            with self.subTest(length=len(content)):
                self.archive.write_bytes(content)
                with self.assertRaises(PatchError):
                    component.prepare(self.root)
                status = component.inspect(self.info)
                self.assertFalse(status.can_create or status.ready)
                self.assertEqual(self.archive.read_bytes(), content)
        self.ready.assert_not_called()

    def test_unpacked_copy_is_preserved(self):
        unpacked = self.mods / "bl2_mod_offline" / "__init__.py"
        unpacked.parent.mkdir(parents=True)
        unpacked.write_bytes(b"custom")
        with self.assertRaises(PatchError):
            component.prepare(self.root)
        self.assertEqual(unpacked.read_bytes(), b"custom")
        self.assertFalse(self.archive.exists())

    def test_refuse_wrong_installation_or_unsupported_build(self):
        other = self.root.parent / "other"
        fake = other / self.exe.relative_to(self.root)
        fake.parent.mkdir(parents=True)
        fake.touch()
        for folder in (None, "", "relative", other):
            with self.subTest(folder=folder), self.assertRaises(PatchError):
                component.prepare(folder)
        for changes in ({"build": "other"}, {"status": "updating"}, {"folder": ""}):
            with self.subTest(changes=changes), patch.dict(self.info, changes), self.assertRaises(PatchError):
                component.prepare(self.root)
        self.exe.unlink()
        with self.assertRaises(PatchError):
            component.prepare(self.root)
        self.assertFalse(self.mods.exists())
        self.assertFalse((other / "sdk_mods").exists())

    def test_refuse_file_in_place_of_mod_folder(self):
        self.mods.write_bytes(b"user file")
        with self.assertRaises(PatchError):
            component.prepare(self.root)
        self.assertEqual(self.mods.read_bytes(), b"user file")

    def test_changed_installation_aborts_before_publication_and_cleans_temp(self):
        self.probe.side_effect = [self.info, dict(self.info, status="updating")]
        with self.assertRaises(PatchError):
            component.prepare(self.root)
        self.assertEqual(list(self.mods.iterdir()), [])

    def test_mod_file_or_loader_alone_does_not_mean_ready(self):
        component.prepare(self.root)
        status = component.inspect(self.info)
        self.assertFalse(status.can_create or status.ready)
        self.assertIn("PythonSDK", status.detail)
        dll = self.exe.parent / "Plugins" / "pyunrealsdk.dll"
        dll.parent.mkdir()
        dll.touch()
        self.assertFalse(component.inspect(self.info).ready)
        self.ready.return_value = True
        self.assertTrue(component.inspect(self.info).ready)
        self.ready.assert_called_with(42)
        self.ask.assert_not_called()

    def test_no_request_for_missing_component_stale_pid_or_inactive_listener(self):
        with self.assertRaises(PatchError):
            component.request(self.root, 42, self.stop)
        self.assertFalse(self.mods.exists())
        component.prepare(self.root)
        with self.assertRaises(PatchError):
            component.request(self.root, 42, self.stop)
        self.ready.return_value = True
        for pid in (None, 99):
            with self.subTest(pid=pid), self.assertRaises(PatchError):
                component.request(self.root, pid, self.stop)
        self.ask.assert_not_called()

    def test_request_rechecks_archive_and_cancellation(self):
        component.prepare(self.root)
        self.ready.return_value = True
        self.assertTrue(component.inspect(self.info).ready)
        self.stop.set()
        self.assertEqual(component.request(self.root, 42, self.stop), component._REPLIES["cancelled"])
        self.stop.clear()
        self.archive.write_bytes(b"changed")
        with self.assertRaises(PatchError):
            component.request(self.root, 42, self.stop)
        self.ask.assert_not_called()

    def test_one_request_per_confirmation_and_no_retry_or_false_success(self):
        component.prepare(self.root)
        self.ready.return_value = True
        for response in ("sent", "already", "alone_required", "busy", "unavailable", "timeout",
                         "cancelled", "error", "unknown"):
            with self.subTest(response=response):
                self.ask.reset_mock()
                self.ask.return_value = response
                result = component.request(self.root, 42, self.stop)
                self.ask.assert_called_once_with(42, self.stop)
                expected = "error" if response == "unknown" else response
                self.assertEqual(result, component._REPLIES[expected])
                if response == "sent":
                    self.assertIn("non è ancora confermato", result)
