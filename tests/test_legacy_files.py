"""Use synthetic retired releases without touching a Steam installation."""
from hashlib import sha256
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
import legacy_files as legacy
import panel_install as panel


class LegacyFilesTests(unittest.TestCase):
    def setUp(self):
        self.game = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.root = self.game / panel._BUNDLE
        self.marker = self.root / panel._MANIFEST
        self.key = "sdk_mods/bl2_mod_loot.sdkmod"
        self.archive = b"fixture package"
        self.enterContext(patch.dict(legacy._PACKAGES, {
            self.key: (sha256(self.archive).hexdigest(),)
        }))

    def write(self, name, data):
        path = self.game / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return path

    def old_panel(self):
        self.write(self.root / panel._LAUNCHER, b"fixture")
        for module in ("__main__", "panel_install"):
            self.write(self.root / "app" / f"{module}.py", b"# old code")
        for pack in panel._PACKS:
            self.write(self.root / "mods" / pack / "mod.json", b'{"id":"'+pack.encode()+b'"}')
        data = panel._bundle(self.root, installed=True)[panel._MANIFEST]
        self.write(self.marker, data)
        self.enterContext(patch.object(legacy, "_PANELS", {sha256(data).hexdigest()}))

    def snapshot(self):
        return {p.relative_to(self.game).as_posix(): p.read_bytes()
                for p in self.game.rglob("*") if p.is_file()}

    def test_exact_legacy_tree_and_package_are_only_reported(self):
        self.old_panel()
        self.write(self.key, self.archive)
        before = self.snapshot()
        self.assertEqual(legacy.scan(self.game), (before, ()))
        self.assertEqual(legacy.scan(self.game), (before, ()))
        self.assertEqual(self.snapshot(), before)

    def test_current_install_third_party_mod_and_settings_are_ignored(self):
        for key in ("sdk_mods/bl2_mod.zip","sdk_mods/bl2_mod.install.json","sdk_mods/__main__.py",
                    "sdk_mods/settings/bl2_mod_loot.json","sdk_mods/bl2_mod_custom.sdkmod",
                    "Binaries/Win32/ddraw.dll","Binaries/Win32/Plugins/unrealsdk.toml"):
            self.write(key, self.archive)
        (self.root / "app").mkdir(parents=True)
        before = self.snapshot()
        self.assertEqual(legacy.scan(self.game), ({}, ()))
        self.assertEqual(self.snapshot(), before)

    def test_custom_panels_never_partially_retired(self):
        self.old_panel()
        self.write(self.key, self.archive)
        for path in (self.root / "app" / "__main__.py", self.root / "user.txt", self.marker):
            with self.subTest(path=path):
                old = path.read_bytes() if path.exists() else None
                path.write_bytes(b"customized")
                self.assertEqual(legacy.scan(self.game), ({self.key:self.archive}, (panel._BUNDLE,)))
                if old is not None:
                    path.write_bytes(old)
                else:
                    path.unlink()
        self.marker.unlink()
        self.assertEqual(legacy.scan(self.game), ({self.key:self.archive}, (panel._BUNDLE,)))

    def test_forged_manifest_does_not_supply_input_paths_or_claim_rebuilt_panel(self):
        self.old_panel()
        self.marker.write_bytes(b'{"files":{"../save.sav":"foo"}}')
        with patch.object(panel, "_installed") as read:
            self.assertEqual(legacy.scan(self.game), ({}, (panel._BUNDLE,)))
            read.assert_not_called()
        self.write(self.root / "app" / "__main__.py", b"# personal")
        self.marker.write_bytes(panel._bundle(self.root, installed=True)[panel._MANIFEST])
        self.assertEqual(legacy.scan(self.game), ({}, (panel._BUNDLE,)))

    def test_modified_packages_are_protected_independently(self):
        self.write(self.key, self.archive)
        other = "sdk_mods/basta_uno.sdkmod"
        for invalid in (b"", b"custom", b"!" * 131073):
            with self.subTest(size=len(invalid)):
                self.write(other, invalid)
                self.assertEqual(legacy.scan(self.game), ({self.key:self.archive}, (other,)))

    def test_linked_files_or_ancestors_are_not_read(self):
        self.old_panel()
        archive = self.write(self.key,self.archive)
        lstat = Path.lstat

        def linked(path):
            info = lstat(path)
            if path == suspect:
                return Mock(st_mode=info.st_mode, st_nlink=2, st_file_attributes=0x400 if junction else 0)
            return info

        for suspect, junction in ((self.root / "app",True), (self.marker,False), (archive,False)):
            with self.subTest(path=suspect), patch.object(Path,"lstat",linked):
                removable,protected = legacy.scan(self.game)
                if suspect == archive:
                    self.assertNotIn(self.key,removable)
                    self.assertEqual(protected,(self.key,))
                else:
                    self.assertEqual(removable,{self.key:self.archive})
                    self.assertEqual(protected,(panel._BUNDLE,))

    def test_untrusted_game_root_aborts_before_inspecting_children(self):
        with patch.object(panel,"_installed") as check:
            with self.assertRaises(ValueError):
                legacy.scan(Path("relative"))
            check.assert_not_called()
