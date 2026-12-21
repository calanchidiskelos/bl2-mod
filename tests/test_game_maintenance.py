"""Exercise the installer and its worker against an isolated, synthetic game."""
from hashlib import sha256
import os
import unittest
from unittest.mock import patch
from zipfile import ZipFile

import test_game_install as fixtures
import game_install as service
import installer_ui as ui
from deathtrap import PatchError


_LOOT = "sdk_mods/bl2_mod_loot.sdkmod"
_GATE = "sdk_mods/bl2_mod_gate.sdkmod"
_OLD = {_LOOT: b"old loot", _GATE: b"old gate"}
_ALTERNATE = b"alternate loot"


class MaintenanceTests(unittest.TestCase):
    def setUp(self):
        self.fx = fixtures.GameInstallTests()
        self.addCleanup(self.fx.doCleanups)
        self.fx.setUp()
        local = self.fx.game.parent / "Local"
        local.mkdir()
        self.enterContext(patch.dict(os.environ, LOCALAPPDATA=str(local)))
        self.backups = local / "BL2 Mod" / "Backup" / "Installazione"
        self.enterContext(patch.dict(service.legacy_files._PACKAGES, {
            _LOOT: (sha256(_OLD[_LOOT]).hexdigest(), sha256(_ALTERNATE).hexdigest()),
            _GATE: (sha256(_OLD[_GATE]).hexdigest(),),
        }))
        service.install(self.fx.source)
        self.fx.migrate.reset_mock()
        self.fx.payload.reset_mock()
        self.installed = self.fx.snapshot()
        for key,data in _OLD.items():
            self.fx.write(key,data)

    def archive(self):
        files = list(self.backups.glob("*.zip"))
        self.assertEqual(len(files), 1)
        with ZipFile(files[0]) as z:
            self.assertIsNone(z.testzip())
            return {key:z.read(key) for key in z.namelist()}

    def test_cleanup_only_has_verified_backup_before_first_removal_and_no_loader_change(self):
        info = service.inspect()
        self.assertEqual(info["state"], "cleanup")
        self.assertEqual(info["add"], ())
        self.assertEqual(info["update"], ())
        self.assertEqual(info["obsolete"], tuple(sorted(_OLD)))
        self.assertTrue(ui._allowed(info, "install"))
        self.assertFalse(self.backups.exists())
        write = service._write
        changes = []

        def verify(path, before, after):
            changes.append(path.relative_to(self.fx.game).as_posix())
            self.assertEqual(self.archive(), _OLD)
            self.assertIsNone(after)
            write(path, before, after)

        with patch.object(service,"_write",side_effect=verify):
            final,_,_,error = ui._work(service, None, info, "install")
        self.assertFalse(error)
        self.assertCountEqual(changes, list(_OLD))
        self.assertEqual(final["state"], "current")
        self.assertEqual(self.fx.snapshot(), self.installed)
        service.install(expected=final["token"])
        self.assertEqual(self.archive(), _OLD)

    def upgrade(self):
        self.fx.package(b"updated bundle")
        self.enterContext(patch.object(service,"VERSION","1.1.0"))
        info = service.inspect()
        self.assertEqual(info["state"], "outdated")
        return info

    def test_update_and_cleanup_preserve_edits_and_unrelated_files(self):
        self.fx.write(_GATE, b"personalized")
        info = self.upgrade()
        self.assertEqual(set(info["update"]), {service._START, service._BUNDLE, service._MARKER})
        self.assertEqual(info["obsolete"], (_LOOT,))
        self.assertEqual(info["protected"], (_GATE,))
        self.assertIn(_GATE, ui._report(info))
        service.install(expected=info["token"])
        self.assertEqual(service.inspect()["state"], "current")
        self.assertEqual(self.archive(), {_LOOT:_OLD[_LOOT]})
        self.assertEqual(self.fx.snapshot(), {
            **self.installed, **service._own(), _GATE:b"personalized"})
        self.fx.payload.assert_not_called()

    def test_error_after_legacy_removal_restores_menu_loader_and_old_packages(self):
        info = self.upgrade()
        original = self.fx.snapshot()
        write = service._write
        failed = []

        def interrupt(path, before, after):
            if not failed and path == self.fx.game / service._LOADER and after is not None:
                failed.append(self.fx.snapshot())
                raise PermissionError("fixture")
            write(path,before,after)

        with patch.object(service,"_write",side_effect=interrupt), self.assertRaises(PatchError):
            service.install(expected=info["token"])
        self.assertEqual(len(failed), 1)
        self.assertFalse(failed[0].keys() & _OLD.keys())
        self.assertEqual(failed[0][service._BUNDLE], b"updated bundle")
        self.assertEqual(self.fx.snapshot(), original)
        self.assertEqual(self.archive(), _OLD)
        self.fx.migrate.assert_not_called()

    def test_failed_backup_prevents_all_changes(self):
        info = self.upgrade()
        original = self.fx.snapshot()
        with patch.object(service,"_backup_obsolete",side_effect=PermissionError("fixture")), \
                patch.object(service,"_write") as write:
            _,_,_,error = ui._work(service, None, info, "install")
        self.assertTrue(error)
        write.assert_not_called()
        self.assertEqual(self.fx.snapshot(), original)
        self.fx.migrate.assert_not_called()

    def test_same_state_and_names_different_bytes_invalidate_worker_and_direct_requests(self):
        previous = service.inspect()
        self.fx.write(_LOOT, _ALTERNATE)
        original = self.fx.snapshot()
        now = service.inspect()
        for key in ("state","add","update","obsolete","protected","path"):
            self.assertEqual(previous[key],now[key])
        self.assertNotEqual(now["token"],previous["token"])
        with patch.object(service,"install") as install:
            _,_,_,error = ui._work(service,None,previous,"install")
        self.assertTrue(error)
        install.assert_not_called()
        for operation in (service.install,service.remove):
            with self.assertRaises(PatchError):
                operation(expected=previous["token"])
        self.assertFalse(self.backups.exists())
        self.assertEqual(self.fx.snapshot(),original)

    def test_file_edited_during_backup_is_preserved_and_transaction_stops(self):
        info = self.upgrade()
        original = self.fx.snapshot()
        backup = service._backup_obsolete

        def change_during_backup(files):
            result = backup(files)
            self.fx.write(_GATE,b"personalized")
            return result

        with patch.object(service,"_backup_obsolete",side_effect=change_during_backup), \
                patch.object(service,"_write") as write, self.assertRaises(PatchError):
            service.install(expected=info["token"])
        write.assert_not_called()
        self.assertEqual(self.archive(), _OLD)
        self.assertEqual(self.fx.snapshot(), {**original, _GATE:b"personalized"})
