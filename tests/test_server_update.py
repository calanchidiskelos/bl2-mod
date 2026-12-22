"""Use a private temporary directory and synthetic executables. Never start a monitor."""
from contextlib import nullcontext
from dataclasses import replace
from hashlib import sha256
import os
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
import server_update as update


class MonitorUpdateTests(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.new = self.folder / "BL2-Mod-Server-0.8.14.exe"
        self.data = b"MZ" + bytes(range(255))
        self.release = update.gh.Setup("0.8.14", 22, len(self.data), sha256(self.data).hexdigest())
        self.latest = self.enterContext(patch.object(update.gh, "latest_server", return_value=self.release))
        self.download = self.enterContext(patch.object(update.gh, "download_server", return_value=self.data))
        self.start = self.enterContext(patch.object(update.subprocess, "Popen"))

    def test_only_on_explicit_install_and_no_automatic_launch(self):
        old = self.folder / "BL2-Mod-Server-0.8.9.exe"
        old.write_bytes(b"old")
        other = self.folder / "BL2-Mod-Setup-0.9.9.exe"
        other.write_bytes(b"client")
        token = "dummy"
        offer = update.check(self.folder, token)
        self.assertEqual((offer.current, offer.version, offer.state), ("0.8.9", "0.8.14", "new"))
        self.assertFalse(self.new.exists())
        self.download.assert_not_called()
        current = update.install(self.folder, offer, token)
        self.download.assert_called_once_with(self.release, token)
        self.assertEqual(current, update.check(self.folder))
        self.assertEqual(current.state, "ready")
        self.assertEqual(self.new.read_bytes(), self.data)
        self.assertEqual(old.read_bytes(), b"old")
        self.assertEqual(other.read_bytes(), b"client")
        self.assertEqual(len(list(self.folder.iterdir())), 3)
        self.start.assert_not_called()

    def test_first_download_and_corruption(self):
        plan = update.check(self.folder)
        self.assertIsNone(plan.current)
        for data in (b"MZ", b"MZ" + bytes(255)):
            self.download.return_value = data
            with self.assertRaises(update.PatchError):
                update.install(self.folder, plan)
            self.assertEqual(list(self.folder.iterdir()), [])

    def test_reject_conflicts_and_downgrade(self):
        self.new.write_bytes(b"other")
        with self.assertRaises(update.PatchError):
            update.check(self.folder)
        self.assertEqual(self.new.read_bytes(), b"other")
        self.new.rename(self.folder / "BL2-Mod-Server-0.10.0.exe")
        plan = update.check(self.folder)
        self.assertEqual(plan.state, "older")
        with self.assertRaises(update.PatchError):
            update.install(self.folder, plan)
        self.download.assert_not_called()

    def test_reject_changed_version_and_injected_name(self):
        plan = update.check(self.folder)
        self.latest.return_value = replace(self.release, asset_id=23)
        with self.assertRaises(update.PatchError):
            update.install(self.folder, plan)
        self.latest.return_value = replace(self.release, version="../0.8.14")
        with self.assertRaises(update.PatchError):
            update.check(self.folder)
        self.download.assert_not_called()

    def test_file_appears_while_downloading(self):
        def concurrent(*args):
            self.new.write_bytes(b"existing")
            return self.data
        self.download.side_effect = concurrent
        with self.assertRaises(update.PatchError):
            update.install(self.folder, update.check(self.folder))
        self.assertEqual(self.new.read_bytes(), b"existing")
        self.assertEqual(list(self.folder.iterdir()), [self.new])

    def test_cleanup_if_write_fails(self):
        with patch.object(os, "fsync", side_effect=OSError):
            with self.assertRaises(update.PatchError):
                update.install(self.folder, update.check(self.folder))
        self.assertEqual(list(self.folder.iterdir()), [])

    def test_link_to_existing_file_never_accepted(self):
        other = self.folder / "other.exe"
        other.write_bytes(self.data)
        try:
            os.link(other, self.new)
        except PermissionError:
            # Some Windows sandboxes forbid hard links even within a temporary directory.
            self.new.write_bytes(self.data)
            original = Path.lstat
            def double_link(path):
                info = original(path)
                if path == self.new:
                    return SimpleNamespace(st_mode=info.st_mode, st_nlink=2, st_file_attributes=0)
                return info
            self.enterContext(patch.object(Path, "lstat", double_link))
        with self.assertRaises(update.PatchError):
            update.check(self.folder)

    def test_launch_requires_verified_file_and_no_session(self):
        windows = self.enterContext(patch.object(update.server_watch, "_Windows"))
        windows.return_value.lock.return_value = nullcontext()
        self.enterContext(patch.object(update, "_read_lock", return_value=nullcontext()))
        busy = self.enterContext(patch.object(update, "_busy", return_value=True))
        with self.assertRaises(update.PatchError):
            update.launch(self.folder, update.check(self.folder))
        self.new.write_bytes(self.data)
        ready = update.check(self.folder)
        with self.assertRaises(update.PatchError):
            update.launch(self.folder, ready)
        busy.return_value = False
        self.new.write_bytes(b"changed")
        with self.assertRaises(update.PatchError):
            update.launch(self.folder, ready)
        self.start.assert_not_called()
        self.new.write_bytes(self.data)
        update.launch(self.folder, ready)
        self.start.assert_called_once()
        self.assertEqual(self.start.call_args.args[0], [str(self.new)])
        self.assertFalse(self.start.call_args.kwargs["shell"])

    @unittest.skipUnless(os.name == "nt", "Windows sharing mode")
    def test_windows_lock_allows_verification_and_prevents_replacement(self):
        self.new.write_bytes(self.data)
        with update._read_lock(self.new):
            self.assertEqual(update.check(self.folder).state, "ready")
            with self.assertRaises(OSError):
                self.new.write_bytes(b"different")
