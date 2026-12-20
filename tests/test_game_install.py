"""Fixture-only tests of the game components and no-overwrite automation."""
from hashlib import sha256
import importlib
from io import BytesIO
import os
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
import file_sync
import game_install as install
import offline_component as offline
from deathtrap import PatchError


_CONTENTS = {
    "loot": ("loot_sdk.py", "mod_config.py", "loot_rules.py", "loot_runtime.py",
             "loot_catalog.py", "loot_collect.py"),
    "mobs": ("mob_sdk.py", "mod_config.py", "mob_rules.py", "mob_runtime.py"),
    "gate": ("gate_sdk.py", "mod_config.py", "gate_rules.py"),
}


class GameInstallTests(unittest.TestCase):
    def setUp(self):
        tmp = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.root = tmp / "game"
        self.mods = self.root / "sdk_mods"
        exe = self.root / offline._EXE
        exe.parent.mkdir(parents=True)
        exe.touch()
        self.sources = tmp / "app"
        self.sources.mkdir()
        for filenames in _CONTENTS.values():
            for name in filenames:
                # If preparation or a status check attempts to import anything,
                # this deliberately non-executable fixture fails the test.
                (self.sources / name).write_bytes(f"raise AssertionError('{name}')\r\n".encode())
        (self.sources / "settings.local.json").write_text("private", encoding="utf-8")
        self.enterContext(patch.object(install, "_SOURCES", self.sources))
        install.package.cache_clear()
        self.addCleanup(install.package.cache_clear)
        self.info = {"folder": str(self.root), "build": "9218157", "status": "running", "pid": 42}
        self.probe = self.enterContext(patch.object(offline.steam_bl2, "probe", return_value=self.info))
        self.enterContext(patch.object(file_sync, "_FLAG", tmp / "automazione.local.json"))
        self.enterContext(patch.object(file_sync.local_sdk, "ensure_installed", return_value="SDK simulato"))
        self.config = Mock()
        self.config.ready.return_value = False
        self.enterContext(patch.dict(sys.modules, {"mod_config": self.config}))

    def target(self, name):
        return self.mods / f"bl2_mod_{name}.sdkmod"

    def previous_loot(self):
        data = b"unmodified previous release"
        self.enterContext(patch.dict(install._PREVIOUS, {"loot": (len(data), sha256(data).hexdigest())}))
        self.mods.mkdir()
        self.target("loot").write_bytes(data)
        self.info.update(status="installed", pid=None)
        self.pid = self.enterContext(patch.object(offline.steam_bl2, "_process_id", return_value=None))
        return data

    def test_only_exact_previous_loot_is_updated_and_only_on_exit(self):
        old = self.previous_loot()
        path = self.target("loot")
        self.info.update(status="running", pid=42)
        self.config.ready.return_value = True
        file_sync.set_enabled(True)
        status = install.inspect("loot", self.info)
        self.assertIn("Chiudi BL2", status.detail)
        self.assertFalse(status.can_create or status.ready)
        self.assertIn("Chiudi BL2", file_sync.sync(self.info))
        self.assertEqual(path.read_bytes(), old)
        self.info.update(status="installed", pid=None)
        self.assertIn("F5", install.inspect("loot", self.info).detail)
        self.assertEqual(path.read_bytes(), old)
        with patch.object(install.os, "replace", wraps=os.replace) as replace:
            self.assertIn("aggiornato", file_sync.sync(self.info))
            self.assertEqual(path.read_bytes(), install.package("loot"))
            self.assertIn("già presente", install.prepare("loot", self.root))
            replace.assert_called_once()
            self.assertEqual(replace.call_args.args[1], path)
        self.config.write.assert_not_called()

    def test_previous_fingerprint_is_bound_to_name_and_content(self):
        old = self.previous_loot()
        for name, data in [("loot", b"X" + old[1:]), ("gate", old), ("mobs", old)]:
            with self.subTest(name=name):
                self.target(name).write_bytes(data)
                with self.assertRaises(PatchError):
                    install.prepare(name, self.root)
                self.assertEqual(self.target(name).read_bytes(), data)
        self.pid.assert_not_called()

    def test_update_stops_if_game_starts_during_staging(self):
        old = self.previous_loot()
        self.pid.side_effect = [None, 42]
        with self.assertRaisesRegex(PatchError, "Chiudi BL2"):
            install.prepare("loot", self.root)
        self.pid.assert_called_with(strict=True)
        self.assertEqual(self.target("loot").read_bytes(), old)
        self.assertEqual(list(self.mods.iterdir()), [self.target("loot")])

    def test_update_rechecks_content_after_staging(self):
        self.previous_loot()
        def recheck(*, strict):
            if self.pid.call_count == 2:
                self.target("loot").write_bytes(b"customized during preparation")
            return None
        self.pid.side_effect = recheck
        with self.assertRaises(PatchError):
            install.prepare("loot", self.root)
        self.assertEqual(self.target("loot").read_bytes(), b"customized during preparation")
        self.assertEqual(list(self.mods.iterdir()), [self.target("loot")])

    def test_failed_upgrade_keeps_previous_copy_and_cleans_temporary_file(self):
        old = self.previous_loot()
        with patch.object(install.os, "replace", side_effect=PermissionError), self.assertRaises(PatchError):
            install.prepare("loot", self.root)
        self.assertEqual(self.target("loot").read_bytes(), old)
        self.assertEqual(list(self.mods.iterdir()), [self.target("loot")])

    def test_exact_package_members_and_reproducibility(self):
        for name, sources in _CONTENTS.items():
            data = install.package(name)
            with ZipFile(BytesIO(data)) as archive:
                entries = [f"bl2_mod_{name}/" + ("__init__.py" if i == 0 else source)
                           for i, source in enumerate(sources)]
                self.assertEqual(archive.namelist(), entries)
                for entry, source in zip(entries, sources):
                    self.assertEqual(archive.read(entry), f"raise AssertionError('{source}')\n".encode())
            install.package.cache_clear()
            self.assertEqual(data, install.package(name))
        self.assertFalse(self.mods.exists())

    def test_component_status_requires_live_game_signal(self):
        for name in _CONTENTS:
            status = install.inspect(name, self.info)
            self.assertTrue(status.can_create)
            self.assertFalse(status.ready)
            self.assertFalse(self.target(name).exists())
            self.assertIn("creato", install.prepare(name, self.root))
            self.assertEqual(self.target(name).read_bytes(), install.package(name))
            self.assertFalse(install.inspect(name, self.info).ready)
        dll = self.root / offline._DLL
        dll.parent.mkdir(exist_ok=True)
        dll.touch()
        self.assertFalse(install.inspect("mobs", self.info).ready)
        self.config.ready.side_effect = lambda name, pid: name == "loot" and pid == 42
        self.assertTrue(install.inspect("loot", self.info).ready)
        self.assertFalse(install.inspect("mobs", self.info).ready)
        self.assertFalse(install.inspect("loot", dict(self.info, pid=None)).ready)

    def test_no_overwrite_of_unpacked_or_altered_copies(self):
        self.mods.mkdir()
        self.target("loot").write_bytes(b"X" * len(install.package("loot")))
        (self.mods / "bl2_mod_mobs").mkdir()
        self.target("gate").write_bytes(b"custom")
        for name in _CONTENTS:
            with self.assertRaises(PatchError):
                install.prepare(name, self.root)
            status = install.inspect(name, self.info)
            self.assertFalse(status.ready or status.can_create)
        self.assertEqual(self.target("loot").read_bytes(), b"X" * len(install.package("loot")))
        self.assertFalse(self.target("mobs").exists())

    def test_automation_opt_in_missing_only_and_independent_conflicts(self):
        self.assertEqual(file_sync.sync(self.info), "")
        self.assertFalse(self.mods.exists())
        file_sync.set_enabled(True)
        file_sync.sync(self.info)
        self.assertEqual((self.mods / "bl2_mod_offline.sdkmod").read_bytes(), offline.package())
        for name in _CONTENTS:
            self.assertEqual(self.target(name).read_bytes(), install.package(name))
        with patch.object(install.tempfile, "NamedTemporaryFile", side_effect=AssertionError):
            file_sync.sync(self.info)
        self.target("loot").write_bytes(b"custom")
        self.target("mobs").unlink()
        self.assertIn("diverso", file_sync.sync(self.info))
        self.assertEqual(self.target("loot").read_bytes(), b"custom")
        self.assertEqual(self.target("mobs").read_bytes(), install.package("mobs"))
        self.config.write.assert_not_called()

    def test_reject_unsafe_name_path_build_and_broken_source(self):
        for name, folder in (("../loot", self.root), ("loot", self.root.parent), ("mobs", "relative")):
            with self.assertRaises(PatchError):
                install.prepare(name, folder)
        for changes in ({"build": "other"}, {"status": "updating"}):
            with patch.dict(self.info, changes), self.assertRaises(PatchError):
                install.prepare("loot", self.root)
        (self.sources / "mob_sdk.py").write_text("if", encoding="utf-8")
        with self.assertRaises(PatchError):
            install.prepare("mobs", self.root)
        self.assertFalse(self.mods.exists())

    def test_verification_before_publication(self):
        self.probe.side_effect = [self.info, dict(self.info, status="updating")]
        with self.assertRaises(PatchError):
            install.prepare("loot", self.root)
        self.assertEqual(list(self.mods.iterdir()), [])

    def test_concurrent_foreign_file_preserved(self):
        def took_slot(src, dest):
            Path(dest).write_bytes(b"custom")
            raise FileExistsError
        with patch.object(install.os, "rename" if os.name == "nt" else "link", side_effect=took_slot):
            with self.assertRaises(PatchError):
                install.prepare("loot", self.root)
        self.assertEqual(list(self.mods.iterdir()), [self.target("loot")])
        self.assertEqual(self.target("loot").read_bytes(), b"custom")

    def test_independent_desktop_settings_and_component_names(self):
        for name, prefix in (("loot", "loot"), ("mobs", "mob"), ("gate", "gate")):
            rules = SimpleNamespace(Settings=type("Settings", (), {}))
            self.enterContext(patch.dict(sys.modules, {prefix + "_rules": rules}))
            sys.modules.pop(prefix + "_install", None)
            panel = importlib.import_module(prefix + "_install")
            self.config.read.return_value = rules.Settings()
            value = panel.read_settings()
            self.config.read.assert_called_with(name, rules.Settings)
            panel.save_settings(value)
            self.config.write.assert_called_with(name, value)
            self.assertTrue(panel.inspect(self.info).can_create)
            panel.prepare(self.root)
            self.assertEqual(self.target(name).read_bytes(), panel.package())
