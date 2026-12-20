"""Fixture-only tests of the game components and no-overwrite automation."""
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
