"""Verify the installer only against synthetic, temporary game and package trees."""
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import call, patch
from zipfile import ZipFile, ZIP_DEFLATED

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
import game_install as service
from deathtrap import PatchError


def release(version):
    out = BytesIO()
    with ZipFile(out, "w", compression=ZIP_DEFLATED) as archive:
        archive.writestr("bl2_mod/__init__.py", b"# synthetic menu")
        archive.writestr("bl2_mod/version.py", f"VERSION = {version!r}\n".encode())
    bundle = out.getvalue()
    boot = b'# ' + sha256(bundle).hexdigest().encode()
    return dict(version=version, bundle=bundle, boot=boot)


class GameInstallTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.game = root / "Borderlands 2"
        self.here = root / "installer" / "app"
        self.here.mkdir(parents=True)
        self.source = root / "runtime.zip"
        self.source.write_bytes(b"fixture")
        self.untouched = {
            "Binaries/Win32/Borderlands2.exe": b"test game",
            "Binaries/Win32/Plugins/notes.txt": b"user notes",
            "sdk_mods/settings/preferences.json": b"{}",
        }
        for key, data in self.untouched.items():
            self.write(key, data)
        self.package(b"first package")
        self.runtime = {key: ("test " + key).encode("ascii") for key in service.loader_files.FILES}
        hashes = {key: sha256(data).hexdigest() for key, data in self.runtime.items()}
        self.enterContext(patch.object(service, "_HERE", self.here))
        self.enterContext(patch.object(service, "VERSION", "1.0.0"))
        self.location = self.enterContext(patch.object(service, "_game", return_value=self.game))
        self.busy = self.enterContext(patch.object(service, "_busy", return_value=False))
        self.enterContext(patch.object(service.loader_files, "HASHES", hashes))
        self.payload = self.enterContext(patch.object(service.loader_files, "payload",
                                                        return_value=self.runtime))
        self.migrate = self.enterContext(patch.object(service.console_config, "migrate_native",
                                                       create=True, return_value=True))

    def package(self, data):
        (self.here / "bl2_mod.zip").write_bytes(data)
        (self.here / "bootstrap.py").write_bytes(b"# " + sha256(data).hexdigest().encode("ascii"))

    def write(self, key, data):
        path = self.game / key
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

    def snapshot(self):
        return {p.relative_to(self.game).as_posix(): p.read_bytes()
                for p in self.game.rglob("*") if p.is_file()}

    def assert_conflict(self):
        before = self.snapshot()
        info = service.inspect(self.source)
        self.assertEqual(info["state"], "conflict")
        self.assertEqual(info["installed_version"], "")
        with self.assertRaises(PatchError):
            service.install(self.source)
        with self.assertRaises(PatchError):
            service.remove()
        self.assertEqual(self.snapshot(), before)
        self.migrate.assert_not_called()

    def test_server_installs_reviewed_folder_without_touching_console(self):
        info = service.inspect(self.source)
        with self.assertRaises(PatchError):
            service.install_server(info["token"],"other")
        with self.assertRaises(PatchError):
            service.install_server("",info["path"])
        self.assertEqual(self.snapshot(),self.untouched)
        with patch.object(service,"_runtime",return_value=self.runtime):
            service.install_server(info["token"],info["path"])
        self.assertEqual(service.inspect()["state"],"current")
        self.migrate.assert_not_called()

    def test_server_preserves_obsolete_files(self):
        for result in (({"old.py":b"test"},()),({},("custom.py",))):
            with patch.object(service.legacy_files,"scan",return_value=result):
                info = service.inspect(self.source)
                with self.assertRaises(PatchError):
                    service.install_server(info["token"],info["path"])
        self.assertEqual(self.snapshot(),self.untouched)
        self.migrate.assert_not_called()

    def test_exact_install_idempotence_and_remove(self):
        self.assertEqual(service.inspect(self.source)["state"], "missing")
        self.assertEqual(self.snapshot(), self.untouched)
        with patch.object(service, "_write", wraps=service._write) as write:
            service.install(self.source)
            self.assertEqual(write.call_args.args[0], self.game / service._LOADER)
            write.reset_mock()
            service.install()
            write.assert_not_called()
        installed = self.snapshot()
        self.assertEqual(set(installed), {*self.untouched, *self.runtime, service._BUNDLE,
                                          service._START, service._MARKER})
        for name, data in {**self.untouched, **self.runtime}.items():
            self.assertEqual(installed[name], data)
        manifest = json.loads(installed[service._MARKER])
        self.assertEqual(manifest["version"], "1.0.0")
        self.assertEqual(manifest["files"], {
            key: sha256(installed[key]).hexdigest() for key in (service._BUNDLE, service._START)})
        self.payload.reset_mock()
        self.assertEqual(service.inspect()["state"], "current")
        with patch.object(service, "_write", wraps=service._write) as write:
            service.remove()
            self.assertEqual(write.call_args_list[0].args[0], self.game / service._LOADER)
        self.payload.assert_not_called()
        self.assertEqual(self.migrate.call_args_list, [call(remove=False), call(remove=True)])
        self.assertEqual(self.snapshot(), self.untouched)

    def test_missing_dependency_and_local_fallback(self):
        info = service.inspect()
        self.assertEqual(info["state"], "missing")
        self.assertIn("ZIP", info["dependency"])
        with self.assertRaises(PatchError):
            service.install()
        self.payload.assert_not_called()
        self.assertEqual(self.snapshot(), self.untouched)
        local = self.here.parent / "componenti" / "willow2-sdk.zip"
        local.parent.mkdir()
        local.write_bytes(b"fixture")
        service.install()
        self.payload.assert_called_once_with(local)
        self.assertEqual(service.inspect()["state"], "current")

    def test_self_contained_first_install_and_repair_need_no_external_archive(self):
        for key,data in self.runtime.items():
            path = self.here/"runtime"/key
            path.parent.mkdir(parents=True,exist_ok=True)
            path.write_bytes(data)
        self.source.unlink()
        info = service.inspect()
        self.assertEqual(info["dependency"],"")
        self.assertCountEqual(info["add"],[*self.runtime,service._START,service._BUNDLE,service._MARKER])
        service.install(expected=info["token"])
        self.assertEqual(service.inspect()["state"],"current")
        missing = "Binaries/Win32/Plugins/python314.dll"
        (self.game/missing).unlink()
        info = service.inspect()
        self.assertEqual(info["add"],(missing,))
        self.assertEqual(info["state"],"damaged")
        service.install(expected=info["token"])
        self.assertEqual((self.game/missing).read_bytes(),self.runtime[missing])
        self.payload.assert_not_called()

    def test_damaged_embedded_runtime_is_rejected_before_first_write(self):
        for key,data in self.runtime.items():
            path = self.here/"runtime"/key
            path.parent.mkdir(parents=True,exist_ok=True)
            path.write_bytes(data)
        (self.here/"runtime"/service._LOADER).write_bytes(b"modified")
        self.assertTrue(service.inspect()["dependency"])
        with self.assertRaises(PatchError):
            service.install()
        self.assertEqual(self.snapshot(),self.untouched)
        self.payload.assert_not_called()

    def test_unavailable_console_does_not_prevent_f8(self):
        self.migrate.return_value = False
        service.install(self.source)
        self.assertEqual(service.inspect()["state"], "current")
        service.remove()
        self.assertEqual(self.snapshot(), self.untouched)

    def test_update_uses_verified_installed_runtime_without_source(self):
        service.install(self.source)
        self.payload.reset_mock()
        self.package(b"second package")
        with patch.object(service, "VERSION", "1.1.0"):
            self.assertEqual(service.inspect()["state"], "outdated")
            with patch.object(service, "_write", wraps=service._write) as write:
                service.install()
            self.assertEqual(service.inspect()["state"], "current")
            self.assertEqual(self.snapshot()[service._BUNDLE], b"second package")
        self.payload.assert_not_called()
        keys = [args[0].relative_to(self.game).as_posix() for args, _ in write.call_args_list]
        self.assertEqual(keys[0], service._LOADER)
        self.assertEqual(keys[-1], service._LOADER)
        self.assertEqual(set(keys[1:-1]), {service._START, service._BUNDLE, service._MARKER})
        self.migrate.reset_mock()
        self.assert_conflict()  # The old installer cannot downgrade or remove a newer package.

    def test_update_only_uses_numeric_versions_and_preserves_legacy_files_and_settings(self):
        with patch.object(service, "VERSION", "1.9.0"):
            service.install(self.source)
        self.migrate.reset_mock()
        self.payload.reset_mock()
        legacy = "sdk_mods/bl2_mod_gate.sdkmod"
        self.write(legacy, b"old gate")
        self.enterContext(patch.dict(service.legacy_files._PACKAGES,
                                     {legacy: (sha256(b"old gate").hexdigest(),)}))
        before = self.snapshot()
        self.package(b"new package")
        with patch.object(service, "VERSION", "1.10.0"), patch.object(service, "_backup_obsolete") as backup:
            info = service.inspect()
            self.assertEqual(info["installed_version"], "1.9.0")
            self.assertEqual(info["obsolete"], (legacy,))
            service.update_only(expected=info["token"], expected_path=info["path"])
            self.assertEqual(self.snapshot(), {**before, **service._own()})
            final = service.inspect()
            self.assertEqual(final["state"], "cleanup")
            self.assertEqual(final["installed_version"], "1.10.0")
            backup.assert_not_called()
        self.migrate.assert_not_called()
        self.payload.assert_not_called()

    def test_update_only_rejects_missing_current_rebuilt_newer_and_damaged(self):
        def blocked(state, version):
            info = service.inspect(self.source)
            self.assertEqual((info["state"], info["installed_version"]), (state, version))
            with patch.object(service, "_write") as write, self.assertRaises(PatchError):
                service.update_only(info.get("token", "0"*64), info["path"])
            write.assert_not_called()

        blocked("missing", "")
        service.install(self.source)
        self.migrate.reset_mock()
        blocked("current", "1.0.0")
        self.package(b"different package")
        blocked("outdated", "1.0.0")
        with patch.object(service, "VERSION", "0.9.0"):
            blocked("conflict", "")
        with patch.object(service, "VERSION", "1.1.0"):
            (self.game / service._BUNDLE).unlink()
            blocked("damaged", "")
            self.write(service._BUNDLE, b"personal")
            blocked("conflict", "")
        self.migrate.assert_not_called()

    def test_update_only_requires_exact_inspection_and_closed_game(self):
        service.install(self.source)
        self.migrate.reset_mock()
        self.enterContext(patch.object(service, "VERSION", "1.1.0"))
        info = service.inspect()
        token, path = info["token"], info["path"]
        with patch.object(service, "_write") as write:
            for args in ((None, path), (token, None), ("", path), (token, path + "-other")):
                with self.subTest(args=args), self.assertRaises(PatchError):
                    service.update_only(*args)
            self.busy.return_value = True
            with self.assertRaises(PatchError):
                service.update_only(token, path)
            self.busy.return_value = False
            self.package(b"changed after inspection")
            self.assertNotEqual(service.inspect()["token"], token)
            with self.assertRaises(PatchError):
                service.update_only(token, path)
            write.assert_not_called()
        self.migrate.assert_not_called()

    def test_update_only_rolls_back_if_game_restarts_before_publishing(self):
        service.install(self.source)
        self.migrate.reset_mock()
        before = self.snapshot()
        self.package(b"new package")
        with patch.object(service, "VERSION", "1.1.0"):
            info = service.inspect()
            self.busy.side_effect = [False, False, True]
            with self.assertRaises(PatchError):
                service.update_only(info["token"], info["path"])
        self.assertEqual(self.snapshot(), before)
        self.migrate.assert_not_called()

    def test_release_can_upgrade_a_game_already_newer_than_the_updater(self):
        with patch.object(service, "VERSION", "1.9.0"):
            service.install(self.source)
        self.payload.reset_mock()
        self.migrate.reset_mock()
        self.assertEqual(service.inspect()["state"], "conflict")
        before = self.snapshot()
        menu = release("1.10.0")
        info = service.inspect_update(**menu)
        self.assertEqual((info["state"], info["installed_version"]), ("outdated", "1.9.0"))
        self.assertEqual(self.snapshot(), before)
        note = service.update_only(info["token"], info["path"], **menu)
        self.assertIn("1.10.0", note)
        final = service.inspect_update(**menu)
        self.assertEqual((final["state"], final["installed_version"]), ("current", "1.10.0"))
        after = self.snapshot()
        self.assertEqual(after[service._BUNDLE], menu["bundle"])
        self.assertEqual(after[service._START], menu["boot"])
        self.assertEqual({key for key in before if before[key] != after[key]},
                         {service._BUNDLE, service._START, service._MARKER})
        self.assertEqual(service.VERSION, "1.0.0")
        self.assertEqual(service.inspect()["state"], "conflict")
        self.assertEqual(service.inspect_update(**release("1.9.1"))["state"], "conflict")
        with self.assertRaises(PatchError):
            service.update_only(final["token"], final["path"], **release("1.9.1"))
        self.assertEqual(self.snapshot(), after)
        self.payload.assert_not_called()
        self.migrate.assert_not_called()

    def test_release_validation_and_token_bind_the_version_bundle_and_bootstrap(self):
        service.install(self.source)
        self.migrate.reset_mock()
        menu = release("1.1.0")
        info = service.inspect_update(**menu)
        malformed = b"not a zip"
        with patch.object(service, "_write") as write:
            for changes in (dict(version="1.1.0-pre"), dict(version="1.2.0"), dict(bundle=None),
                            dict(boot=None), dict(boot=b"# wrong"), dict(boot=menu["boot"]*2),
                            dict(bundle=malformed, boot=sha256(malformed).hexdigest().encode())):
                with self.subTest(changes=changes):
                    bad = {**menu, **changes}
                    report = service.inspect_update(**bad)
                    self.assertEqual(report["state"], "unavailable")
                    self.assertNotIn("token", report)
                    with self.assertRaises(PatchError):
                        service.update_only(info["token"], info["path"], **bad)
            for other in (release("1.2.0"), {**menu, "boot": menu["boot"] + b"\n"}):
                self.assertNotEqual(service.inspect_update(**other)["token"], info["token"])
                with self.assertRaises(PatchError):
                    service.update_only(info["token"], info["path"], **other)
            write.assert_not_called()
        self.migrate.assert_not_called()

    def test_repair_only_needs_archive_for_missing_runtime_files(self):
        service.install(self.source)
        self.payload.reset_mock()
        (self.game / service._BUNDLE).unlink()
        self.assertEqual(service.inspect()["state"], "damaged")
        service.install()
        self.payload.assert_not_called()
        (self.game / service._LOADER).unlink()
        info = service.inspect()
        self.assertEqual(info["state"], "damaged")
        self.assertTrue(info["dependency"])
        with self.assertRaises(PatchError):
            service.install()
        service.install(self.source)
        self.assertEqual(service.inspect()["state"], "current")
        self.payload.assert_called_once_with(self.source)

    def test_foreign_entrypoint_plugin_or_unmarked_loader_are_not_replaced(self):
        for key in (service._START, service._LOADER, "Binaries/Win32/Plugins/extra.ASI"):
            with self.subTest(key=key):
                self.write(key, b"personal")
                self.assert_conflict()
                (self.game / key).unlink()

    def test_changed_files_and_invalid_marker_are_never_overwritten(self):
        service.install(self.source)
        original = self.snapshot()
        self.migrate.reset_mock()
        for key in (service._MARKER, service._START, service._BUNDLE, service._LOADER):
            with self.subTest(key=key):
                self.write(key, b"changed")
                self.assert_conflict()
                self.write(key, original[key])

    def test_invalid_installer_and_bad_archive_do_not_touch_game_files(self):
        (self.here / "bootstrap.py").write_bytes(b"# invalid")
        self.assertEqual(service.inspect(self.source)["state"], "unavailable")
        with self.assertRaises(PatchError):
            service.install(self.source)
        self.payload.assert_not_called()
        self.package(b"correct")
        self.payload.side_effect = PatchError("Archivio non valido.")
        self.assertIn("Archivio", service.inspect(self.source)["dependency"])
        with self.assertRaises(PatchError):
            service.install(self.source)
        self.assertEqual(self.snapshot(), self.untouched)
        self.migrate.assert_not_called()

    def test_bad_runtime_bytes_are_rejected_before_first_write(self):
        self.payload.return_value = {**self.runtime, service._LOADER: b"incorrect"}
        with patch.object(service, "_write") as write:
            with self.assertRaises(PatchError):
                service.install(self.source)
            write.assert_not_called()
        self.assertEqual(self.snapshot(), self.untouched)
        self.migrate.assert_not_called()

    def test_competing_file_change_preserved_and_staging_file_cleaned_up(self):
        key = service._BUNDLE
        self.write(key, b"before")
        # A competing writer changes the destination while the temp file is staged.
        with patch.object(service.os, "fsync", side_effect=lambda _: self.write(key, b"personal")):
            with self.assertRaises(PatchError):
                service._write(self.game / key, b"before", b"after")
        self.assertEqual(self.snapshot(), {**self.untouched, key: b"personal"})

    def test_busy_game_rejects_install_and_remove(self):
        self.busy.return_value = True
        self.assertTrue(service.inspect(self.source)["busy"])
        with self.assertRaises(PatchError):
            service.install(self.source)
        self.assertEqual(self.snapshot(), self.untouched)
        self.busy.return_value = False
        service.install(self.source)
        before = self.snapshot()
        self.busy.return_value = True
        with self.assertRaises(PatchError):
            service.remove()
        self.assertEqual(self.snapshot(), before)
        self.migrate.assert_called_once_with(remove=False)

    def test_recheck_before_loading_rolls_back_if_game_starts(self):
        self.busy.side_effect = [False, False, True]
        with self.assertRaises(PatchError):
            service.install(self.source)
        self.assertEqual(self.snapshot(), self.untouched)
        self.migrate.assert_not_called()

    def test_destination_change_before_commit_rejects_operation(self):
        self.location.side_effect = [self.game, self.game.parent / "other"]
        with self.assertRaises(PatchError):
            service.install(self.source)
        self.assertEqual(self.snapshot(), self.untouched)
        self.migrate.assert_not_called()

    def test_failed_first_install_restores_original_files(self):
        write = service._write
        def interrupted(path, before, after):
            if path == self.game / service._MARKER:
                raise OSError("no space")
            write(path, before, after)
        with patch.object(service, "_write", side_effect=interrupted):
            with self.assertRaises(PatchError):
                service.install(self.source)
        self.assertEqual(self.snapshot(), self.untouched)
        self.migrate.assert_not_called()

    def test_failed_update_restores_last_complete_package_and_loader(self):
        service.install(self.source)
        old = self.snapshot()
        self.migrate.reset_mock()
        self.package(b"second package")
        write = service._write
        failed = False
        def interrupted(path, before, after):
            nonlocal failed
            if path == self.game / service._LOADER and after and not failed:
                failed = True
                raise PermissionError("locked")
            write(path, before, after)
        with patch.object(service, "_write", side_effect=interrupted):
            with self.assertRaises(PatchError):
                service.install()
        self.assertTrue(failed)
        self.assertEqual(self.snapshot(), old)
        self.migrate.assert_not_called()

    def test_failed_removal_puts_loader_back_last(self):
        service.install(self.source)
        old = self.snapshot()
        self.migrate.reset_mock()
        write = service._write
        def interrupted(path, before, after):
            if path == self.game / service._START and after is None:
                raise PermissionError("locked")
            write(path, before, after)
        with patch.object(service, "_write", side_effect=interrupted) as writes:
            with self.assertRaises(PatchError):
                service.remove()
        self.assertEqual(writes.call_args.args[0], self.game / service._LOADER)
        self.assertEqual(self.snapshot(), old)
        self.migrate.assert_not_called()
