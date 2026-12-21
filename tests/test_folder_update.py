"""Use synthetic releases and a temporary managed folder. No network or game access."""
from dataclasses import replace
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile, ZIP_DEFLATED

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
import folder_update as updater
import github_release as github
from deathtrap import PatchError


OLD, NEW = "1.9.0", "1.10.0"


def archive(files):
    buffer = BytesIO()
    with ZipFile(buffer, "w", compression=ZIP_DEFLATED) as out:
        for name, data in files.items():
            out.writestr(name, data)
    return buffer.getvalue()


def desktop(version):
    bundle = archive({"bl2_mod/__init__.py": b"# synthetic menu",
                      "bl2_mod/version.py": f"VERSION = '{version}'\n".encode()})
    files = {name: f"# {name} {version}\n".encode() for name in sorted(updater._REQUIRED)}
    files["app/controls.py"] = f'VERSION = "{version}"\n'.encode()
    files["app/bl2_mod.zip"] = bundle
    files["app/bootstrap.py"] = b"# " + sha256(bundle).hexdigest().encode()
    return files


def setup(files):
    return b"MZ" + archive({name: data for name, data in files.items() if name.startswith("app/")})


def managed(version, files, exe):
    result = {**files, f"BL2-Mod-Setup-{version}.exe": exe}
    result[updater.INVENTORY] = updater.inventory(version, result)
    return result


class FolderUpdateTests(unittest.TestCase):
    def setUp(self):
        temp = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.root = temp / "BL2 MOD"
        (self.root / "app").mkdir(parents=True)
        old = {**desktop(OLD), "app/retired.py": b"# retired"}
        self.personal = {"notes.txt": b"user notes", "app/custom.py": b"# personal",
                         "Updater.exe": b"running updater"}
        self.before = {**managed(OLD, old, setup(old)), **self.personal}
        for name, data in self.before.items():
            (self.root / name).write_bytes(data)

        self.files = {**desktop(NEW), "app/added.py": b"# added"}
        self.zip_files = {"BL2 Mod/" + key: data for key, data in self.files.items()}
        self.exe = setup(self.files)
        self.after = {**managed(NEW, self.files, self.exe), **self.personal}
        self.latest = self.enterContext(patch.object(github, "latest"))
        self.download = self.enterContext(patch.object(github, "download"))
        self.publish(archive(self.zip_files), self.exe)

        self.game = dict(state="outdated", busy=False, dependency="", installed_version=OLD,
                         path=str(temp / "fake game"), token="inspected")
        self.inspect = self.enterContext(patch.object(updater.game_install, "inspect_update",
                                         side_effect=lambda *args: self.game.copy()))
        self.update = self.enterContext(patch.object(updater.game_install, "update_only",
                                        side_effect=self.update_game))

    def publish(self, bundle, exe):
        installer = github.Setup(NEW, 456, len(exe), sha256(exe).hexdigest())
        release = github.Release(NEW, 123, len(bundle), sha256(bundle).hexdigest(), installer)
        self.latest.return_value = release
        self.download.side_effect = {release: bundle, installer: exe}.__getitem__

    def update_game(self, token, path, *, version, bundle, boot):
        self.game.update(state="current", installed_version=version, token="updated")

    def snapshot(self):
        return {p.relative_to(self.root).as_posix(): p.read_bytes()
                for p in self.root.rglob("*") if p.is_file()}

    def test_confirmed_update_replaces_only_managed_files_and_checks_the_game(self):
        plan = updater.check(self.root)
        self.assertTrue(plan.desktop and plan.steam)
        self.assertEqual(self.snapshot(), self.before)
        self.update.assert_not_called()
        updater.apply(self.root, plan, include_game=True)
        self.assertEqual(self.snapshot(), self.after)
        self.assertEqual(updater.local(self.root)[0], NEW)
        self.update.assert_called_once_with("inspected", self.game["path"], version=NEW,
                                            bundle=self.files["app/bl2_mod.zip"],
                                            boot=self.files["app/bootstrap.py"])
        self.inspect.assert_called_with(NEW, self.files["app/bl2_mod.zip"], self.files["app/bootstrap.py"])
        final = updater.check(self.root)
        self.assertFalse(final.desktop or final.steam)
        with self.assertRaises(PatchError):
            updater.apply(self.root, final, include_game=True)

    def test_busy_game_allows_desktop_then_game_only_after_close(self):
        self.game["busy"] = True
        plan = updater.check(self.root)
        self.assertTrue(plan.desktop)
        self.assertFalse(plan.steam)
        with self.assertRaises(PatchError):
            updater.apply(self.root, plan, include_game=True)
        self.assertEqual(self.snapshot(), self.before)
        updater.apply(self.root, plan, include_game=False)
        self.assertEqual(self.snapshot(), self.after)
        self.update.assert_not_called()
        self.game.update(busy=False, token="after close")
        retry = updater.check(self.root)
        self.assertFalse(retry.desktop)
        self.assertTrue(retry.steam)
        with patch.object(updater, "_write") as write:
            updater.apply(self.root, retry, include_game=True)
            write.assert_not_called()
        self.update.assert_called_once()
        self.assertEqual(self.update.call_args.args[0], "after close")
        self.assertEqual(self.snapshot(), self.after)

    def test_rechecks_game_token_path_and_busy_state_before_any_write(self):
        plan = updater.check(self.root)
        for change in (dict(token="changed"), dict(path="other"), dict(busy=True),
                       dict(state="damaged"), dict(dependency="missing"), dict(installed_version=NEW)):
            with self.subTest(change=change), patch.dict(self.game, change), self.assertRaises(PatchError):
                updater.apply(self.root, plan, include_game=True)
        self.assertEqual(self.snapshot(), self.before)
        self.update.assert_not_called()

    def test_release_change_invalidates_confirmation(self):
        plan = updater.check(self.root)
        self.latest.return_value = replace(plan.release, asset_id=987)
        self.download.side_effect = None
        self.download.return_value = archive(self.zip_files)
        with self.assertRaises(PatchError):
            updater.apply(self.root, plan, include_game=True)
        self.assertEqual(self.snapshot(), self.before)
        self.update.assert_not_called()

    def test_changed_inventory_invalidates_confirmation_even_at_same_version(self):
        plan = updater.check(self.root)
        version, files = updater.local(self.root)
        files.pop(updater.INVENTORY)
        files["README.md"] = b"changed"
        (self.root / "README.md").write_bytes(files["README.md"])
        (self.root / updater.INVENTORY).write_bytes(updater.inventory(version, files))
        before = self.snapshot()
        with self.assertRaises(PatchError):
            updater.apply(self.root, plan, include_game=True)
        self.assertEqual(self.snapshot(), before)
        self.update.assert_not_called()

    def test_game_only_retry_rechecks_local_menu_against_the_release(self):
        updater.apply(self.root, updater.check(self.root), include_game=False)
        files = {**self.files, "app/bootstrap.py": self.files["app/bootstrap.py"] + b"\n"}
        changed = managed(NEW, files, self.exe)
        for key in ("app/bootstrap.py", updater.INVENTORY):
            (self.root / key).write_bytes(changed[key])
        self.inspect.reset_mock()
        with self.assertRaises(PatchError):
            updater.check(self.root)
        self.inspect.assert_not_called()
        self.update.assert_not_called()

    def test_edited_managed_file_and_new_filename_collision_are_preserved(self):
        plan = updater.check(self.root)
        for key in ("app/installer_ui.py", "app/added.py"):
            path = self.root / key
            path.write_bytes(b"personal")
            with self.subTest(key=key), self.assertRaises(PatchError):
                updater.apply(self.root, plan, include_game=True)
            self.assertEqual(self.snapshot(), {**self.before, key: b"personal"})
            if key in self.before:
                path.write_bytes(self.before[key])
        self.update.assert_not_called()

    def test_failure_publishing_inventory_restores_previous_setup_and_files(self):
        plan = updater.check(self.root)
        original = updater._write

        def interrupted(path, before, after):
            if path == self.root / updater.INVENTORY:
                raise PermissionError("locked")
            original(path, before, after)

        with patch.object(updater, "_write", side_effect=interrupted), self.assertRaises(PatchError):
            updater.apply(self.root, plan, include_game=True)
        self.assertEqual(self.snapshot(), self.before)
        self.assertEqual(updater.local(self.root)[0], OLD)
        self.update.assert_not_called()

    def test_failed_game_update_leaves_desktop_ready_for_retry(self):
        plan = updater.check(self.root)
        self.update.side_effect = PatchError("busy")
        with self.assertRaisesRegex(PatchError, "Menu F8"):
            updater.apply(self.root, plan, include_game=True)
        self.assertEqual(self.snapshot(), self.after)
        retry = updater.check(self.root)
        self.assertFalse(retry.desktop)
        self.assertTrue(retry.steam)

    def test_verified_setup_must_match_the_release_files(self):
        self.publish(archive(self.zip_files), setup({**self.files, "app/controls.py": b"other"}))
        with self.assertRaises(PatchError):
            updater.apply(self.root, updater.check(self.root), include_game=True)
        self.assertEqual(self.snapshot(), self.before)
        self.update.assert_not_called()

    def test_refuses_untrusted_archive_names_before_game_inspection(self):
        for name in ("BL2 Mod/../escape.py", "BL2 Mod/app/../../escape.py", "BL2 Mod/app/con.py",
                     "BL2 Mod/app\\escape.py", "BL2 Mod/Updater.exe", "C:/app/escape.py",
                     "other/app/escape.py", "BL2 Mod/app/module.dll", "BL2 Mod/app/controls.py:extra"):
            # ZipFile normalizes backslashes on Windows. Set the raw entry name in both headers.
            field = name.replace("\\", "@")
            data = archive({**self.zip_files, field: b"unexpected"})
            self.publish(data.replace(field.encode(), name.encode()), self.exe)
            with self.subTest(name=name), self.assertRaises(PatchError):
                updater.check(self.root)
        self.assertEqual(self.snapshot(), self.before)
        self.assertFalse((self.root.parent / "escape.py").exists())
        self.inspect.assert_not_called()
        self.update.assert_not_called()
