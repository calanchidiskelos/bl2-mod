"""Synthetic archives in temporary directories only. No game or SDK required."""
from hashlib import sha256
from pathlib import Path
import stat
import sys
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile, ZipInfo

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
import local_sdk as sdk
from deathtrap import PatchError


_DLL = "Binaries/Win32/Plugins/pyunrealsdk.dll"
_MOD = "sdk_mods/example.sdkmod"


class LocalSDKTests(unittest.TestCase):
    def setUp(self):
        base = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.root = base / "game"
        self.root.mkdir()
        self.zip = base / "componenti" / "willow2-sdk.zip"
        self.zip.parent.mkdir()
        self.enterContext(patch.object(sdk, "_ARCHIVE", self.zip))
        self.pid = self.enterContext(patch.object(sdk.steam_bl2, "_process_id", return_value=None))
        self.steam = {"folder": str(self.root), "status": "installed", "build": "9218157", "pid": None}
        self.probe = self.enterContext(patch.object(sdk.steam_bl2, "probe", return_value=self.steam))

    def make(self, files=(_DLL, _MOD)):
        with ZipFile(self.zip, "w") as archive:
            for name in files:
                archive.writestr(name, b"fixture")
        self.enterContext(patch.object(sdk, "_SIZE", self.zip.stat().st_size))
        self.enterContext(patch.object(sdk, "_DIGEST", sha256(self.zip.read_bytes()).hexdigest()))

    def test_missing_no_process_check(self):
        self.assertEqual(sdk.install_if_available(self.root), "")
        self.pid.assert_not_called()
        self.probe.assert_not_called()

    def test_running_or_changed_installation_refuses_all_writes(self):
        self.make()
        self.pid.return_value = 22
        self.assertIn("Chiudi", sdk.install_if_available(self.root))
        self.pid.assert_called_once_with(strict=True)
        self.pid.return_value = None
        self.steam.update(status="running", pid=44)
        self.assertIn("Chiudi", sdk.install_if_available(self.root))
        self.steam.update(status="updating", pid=None)
        with self.assertRaises(PatchError):
            sdk.install_if_available(self.root)
        self.assertFalse(any(self.root.iterdir()))

    def test_invalid_fingerprint_and_changed_zip(self):
        self.zip.write_bytes(b"invalid")
        with self.assertRaises(PatchError):
            sdk.install_if_available(self.root)
        self.make()
        self.zip.write_bytes(b"x" * self.zip.stat().st_size)
        with self.assertRaises(PatchError):
            sdk.install_if_available(self.root)
        self.assertFalse(any(self.root.iterdir()))

    def test_missing_members_and_unsafe_names(self):
        link = ZipInfo("sdk_mods/symlink")
        link.external_attr = (stat.S_IFLNK | 0o777) << 16
        for entries in [(_MOD,), (_DLL,), *[(_DLL, _MOD, name) for name in
                ("../bad", "sdk_mods/../bad", "sdk_mods/CON", "sdk_mods/bad:ads",
                 "sdk_mods/evil\\..\\file", _DLL.upper(), "Binaries/Win32/bad.exe", link)]]:
            with self.subTest(entries=entries):
                self.make(entries)
                with self.assertRaises(PatchError):
                    sdk.install_if_available(self.root)
                self.assertFalse(any(self.root.iterdir()))

    def test_existing_conflict_prevents_first_write(self):
        self.make()
        mod = self.root / _MOD
        mod.parent.mkdir()
        mod.write_bytes(b"user")
        with self.assertRaises(PatchError):
            sdk.install_if_available(self.root)
        self.assertEqual(mod.read_bytes(), b"user")
        self.assertFalse((self.root / "Binaries").exists())

    def test_publish_only_missing_files_and_recheck(self):
        self.make()
        self.assertIn("installato", sdk.install_if_available(self.root))
        self.assertEqual((self.root / _DLL).read_bytes(), b"fixture")
        self.assertEqual((self.root / _MOD).read_bytes(), b"fixture")
        with patch.object(sdk.tempfile, "NamedTemporaryFile", side_effect=AssertionError):
            self.assertIn("già presente", sdk.install_if_available(self.root))

    def test_startup_during_preflight(self):
        self.make()
        self.pid.side_effect = [None, 42]
        self.assertIn("Chiudi", sdk.install_if_available(self.root))
        self.assertFalse(any(self.root.iterdir()))
