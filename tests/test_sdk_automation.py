"""Exercise the panel's SDK automation using a temporary game and an in-memory release."""
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
import file_sync
import local_sdk as sdk
import offline_component as offline
from deathtrap import PatchError


class SDKAutomationTests(unittest.TestCase):
    def setUp(self):
        base = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.root = base / "game"
        exe = self.root / offline._EXE
        exe.parent.mkdir(parents=True)
        exe.touch()
        self.loader = self.root / offline._DLL
        self.module = self.root / "sdk_mods" / "fixture.sdkmod"
        self.archive = base / "componenti" / "willow2-sdk.zip"
        self.archive.parent.mkdir()
        self.enterContext(patch.object(file_sync, "_FLAG", base / "automazione.local.json"))
        self.enterContext(patch.object(sdk, "_ARCHIVE", self.archive))
        data = BytesIO()
        with ZipFile(data, "w") as release:
            release.writestr(offline._DLL.as_posix(), b"fake loader")
            release.writestr("sdk_mods/fixture.sdkmod", b"fake module")
        self.release = data.getvalue()
        self.enterContext(patch.object(sdk, "_SIZE", len(self.release)))
        self.enterContext(patch.object(sdk, "_DIGEST", sha256(self.release).hexdigest()))
        self.fetch = self.enterContext(patch.object(sdk, "_fetch", return_value=self.release))
        self.info = {"folder": str(self.root), "status": "installed", "build": "9218157", "pid": None}
        self.enterContext(patch.object(sdk.steam_bl2, "probe", return_value=self.info))
        self.pid = self.enterContext(patch.object(sdk.steam_bl2, "_process_id", return_value=None))

    def running(self, active):
        self.pid.return_value = 41 if active else None
        self.info.update(status="running" if active else "installed", pid=self.pid.return_value)

    def assert_installed(self):
        self.assertEqual(self.loader.read_bytes(), b"fake loader")
        self.assertEqual(self.module.read_bytes(), b"fake module")
        self.assertEqual(self.archive.read_bytes(), self.release)

    def test_opt_in_and_verified_steam_installation_required(self):
        self.assertEqual(file_sync.sync(self.info), "")
        file_sync.set_enabled(True)
        self.assertEqual(file_sync.sync(dict(self.info, status="updating")), "")
        self.info["build"] = "unknown"
        file_sync.sync(self.info)
        self.fetch.assert_not_called()
        self.assertFalse(self.archive.exists())
        self.assertFalse(self.loader.exists())

    def test_first_setup_waits_for_exit_and_refresh_does_not_download_twice(self):
        file_sync.set_enabled(True)
        self.running(True)
        file_sync.sync(self.info)
        self.fetch.assert_not_called()
        self.assertFalse(self.loader.exists())
        self.running(False)
        file_sync.sync(self.info)
        self.assert_installed()
        file_sync.sync(self.info)
        self.fetch.assert_called_once()
        self.assert_installed()

    def test_cached_release_repairs_missing_loader_offline(self):
        self.archive.write_bytes(self.release)
        file_sync.set_enabled(True)
        file_sync.sync(self.info)
        self.assert_installed()
        self.loader.unlink()
        file_sync.sync(self.info)
        self.fetch.assert_not_called()
        self.assert_installed()

    def test_existing_loader_needs_no_download_or_replacement(self):
        self.loader.parent.mkdir()
        self.loader.write_bytes(b"existing installation")
        file_sync.set_enabled(True)
        file_sync.sync(self.info)
        self.fetch.assert_not_called()
        self.assertFalse(self.archive.exists())
        self.assertEqual(self.loader.read_bytes(), b"existing installation")

    def test_invalid_cached_zip_is_preserved(self):
        invalid = b"x" * len(self.release)
        self.archive.write_bytes(invalid)
        file_sync.set_enabled(True)
        file_sync.sync(self.info)
        self.fetch.assert_not_called()
        self.assertEqual(self.archive.read_bytes(), invalid)
        self.assertFalse(self.loader.exists())
        self.assertFalse(self.module.exists())

    def test_conflict_blocks_installation_and_keeps_user_file(self):
        self.module.parent.mkdir()
        self.module.write_bytes(b"custom module")
        file_sync.set_enabled(True)
        file_sync.sync(self.info)
        self.assertEqual(self.module.read_bytes(), b"custom module")
        self.assertFalse(self.loader.exists())
        self.assertEqual(self.archive.read_bytes(), self.release)

    def test_failed_download_leaves_no_partial_file_and_can_retry(self):
        self.fetch.side_effect = [PatchError("Download interrotto"), self.release]
        file_sync.set_enabled(True)
        self.assertIn("Download interrotto", file_sync.sync(self.info))
        self.assertEqual(list(self.archive.parent.iterdir()), [])
        self.assertFalse(self.loader.exists())
        file_sync.sync(self.info)
        self.assert_installed()

    def test_bad_release_cannot_reach_cache_or_game(self):
        file_sync.set_enabled(True)
        for invalid in (self.release[:-1], b"x" * len(self.release)):
            self.fetch.return_value = invalid
            file_sync.sync(self.info)
            self.assertEqual(list(self.archive.parent.iterdir()), [])
            self.assertFalse(self.loader.exists())
            self.assertFalse(self.module.exists())

    def test_local_zip_arriving_during_download_is_preserved(self):
        def place_user_zip():
            self.archive.write_bytes(b"custom file")
            return self.release

        self.fetch.side_effect = place_user_zip
        file_sync.set_enabled(True)
        file_sync.sync(self.info)
        self.assertEqual(self.archive.read_bytes(), b"custom file")
        self.assertEqual(list(self.archive.parent.iterdir()), [self.archive])
        self.assertFalse(self.loader.exists())
        self.assertFalse(self.module.exists())

    def test_game_reopened_during_download_defers_installation_until_exit(self):
        def reopen():
            self.running(True)
            return self.release

        self.fetch.side_effect = reopen
        file_sync.set_enabled(True)
        file_sync.sync(self.info)
        self.assertEqual(self.archive.read_bytes(), self.release)
        self.assertFalse(self.loader.exists())
        self.assertFalse(self.module.exists())
        self.running(False)
        file_sync.sync(self.info)
        self.fetch.assert_called_once()
        self.assert_installed()
