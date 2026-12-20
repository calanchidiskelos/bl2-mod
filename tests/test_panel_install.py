"""Use only synthetic manager and game folders. Never probe Steam or launch BL2."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
from deathtrap import PatchError
import panel_install as panel


class PanelInstallTests(unittest.TestCase):
    def setUp(self):
        base = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.manager = base / "manager" / "BL2 MOD"
        self.game = base / "steamapps" / "common" / "Borderlands 2"
        self.dest = self.game / "BL2 Mod"
        self.enterContext(patch.object(panel, "_ROOT", self.manager))
        self.enterContext(patch.object(panel, "_MODULES", frozenset({"__main__","panel_install"})))
        exe = self.game / "Binaries" / "Win32" / "Borderlands2.exe"
        exe.parent.mkdir(parents=True)
        exe.write_bytes(b"fixture")
        self.steam = {"folder":str(self.game), "exe":str(exe), "build":"9218157",
                      "phase":"ready", "status":"installed", "pid":None}
        self.probe = self.enterContext(patch.object(panel.steam_bl2,"probe",return_value=self.steam.copy()))
        self.source = self.manager / "app" / "__main__.py"
        self.source.parent.mkdir(parents=True)
        self.source.write_bytes(b"# fixture")
        (self.manager / "app" / "panel_install.py").write_bytes(b"# installer")
        (self.manager / "Avvia BL2 Mod.cmd").write_bytes(b"@echo off")
        for pack in ("basta-uno","deathtrap","nemici-bottino"):
            directory = self.manager / "mods" / pack
            directory.mkdir(parents=True)
            (directory / "mod.json").write_text(json.dumps({"id":pack}),encoding="utf-8")
        for name in ("preferenze.local.json","app/cache.bin","app/__pycache__/file.pyc",
                     "app/PythonSDK/plugin.py","app/foreign.py","tests/test_other.py","mods/deathtrap/runtime.py",
                     "componenti/bridge.dll"):
            path = self.manager / name
            path.parent.mkdir(parents=True,exist_ok=True)
            path.write_bytes(b"excluded")

    def test_running_install_is_exact_verified_and_idempotent(self):
        self.steam.update(status="running",pid=99)
        self.probe.return_value = self.steam.copy()
        self.assertFalse(panel.is_installed_copy())
        self.assertEqual(panel.location(self.steam),self.dest)
        self.assertEqual(panel.inspect(self.steam),"missing")
        self.assertFalse(self.dest.exists())
        self.assertIn("installato",panel.install(self.steam))
        self.assertEqual(panel.inspect(self.steam),"current")
        actual = {p.relative_to(self.dest).as_posix() for p in self.dest.rglob("*") if p.is_file()}
        self.assertEqual(actual, {"app/__main__.py","app/panel_install.py","Avvia BL2 Mod.cmd",
                                  "mods/basta-uno/mod.json","mods/deathtrap/mod.json",
                                  "mods/nemici-bottino/mod.json",panel._MANIFEST})
        marker = self.dest / panel._MANIFEST
        stamp = marker.stat().st_mtime_ns
        self.assertIn("già",panel.install(self.steam))
        self.assertEqual(marker.stat().st_mtime_ns,stamp)
        self.assertEqual(Path(self.steam["exe"]).read_bytes(),b"fixture")
        self.assertEqual(set(self.game.iterdir()),{self.dest,self.game/"Binaries"})
        with patch.object(panel,"_ROOT",self.dest):
            self.assertTrue(panel.is_installed_copy())
            self.assertEqual(panel.inspect(self.steam),"current")
            with self.assertRaises(PatchError):
                panel.install(self.steam)

    def test_update_changes_only_the_managed_tree(self):
        unrelated = self.game / "personal.txt"
        unrelated.write_bytes(b"keep")
        panel.install(self.steam)
        self.source.write_bytes(b"# second")
        (self.source.parent/"mission_auto.py").write_bytes(b"# new module")
        self.enterContext(patch.object(panel,"_MODULES",panel._MODULES | {"mission_auto"}))
        self.assertEqual(panel.inspect(self.steam),"outdated")
        self.assertIn("aggiornato",panel.install(self.steam))
        self.assertEqual(panel.inspect(self.steam),"current")
        self.assertEqual((self.dest/"app/__main__.py").read_bytes(),b"# second")
        self.assertEqual(unrelated.read_bytes(),b"keep")
        self.assertEqual(set(self.game.iterdir()),{self.dest,unrelated,self.game/"Binaries"})

    def test_protect_user_files_edits_and_manifest_tampering(self):
        panel.install(self.steam)
        self.source.write_bytes(b"# second")
        for rel in ("app/__main__.py",panel._MANIFEST,"app/private.txt","extra.dat"):
            with self.subTest(rel=rel):
                path = self.dest / rel
                before = path.read_bytes() if path.exists() else None
                path.write_bytes(b"user data")
                self.assertEqual(panel.inspect(self.steam),"conflict")
                with self.assertRaises(PatchError):
                    panel.install(self.steam)
                self.assertEqual(path.read_bytes(),b"user data")
                if before is None:
                    path.unlink()
                else:
                    path.write_bytes(before)
        self.assertEqual(panel.inspect(self.steam),"outdated")

    def test_unmanaged_folder_is_never_claimed(self):
        self.dest.mkdir()
        unknown = self.dest / "notes"
        unknown.write_bytes(b"keep")
        self.assertEqual(panel.inspect(self.steam),"conflict")
        with self.assertRaises(PatchError):
            panel.install(self.steam)
        self.assertEqual(list(self.dest.iterdir()),[unknown])
        self.assertEqual(unknown.read_bytes(),b"keep")

    def test_reject_stale_steam_build_status_or_different_library(self):
        for change in (dict(build="123"),dict(status="updating"),dict(phase="staging",status="running"),
                       dict(folder=str(self.game.parent)),dict(exe=str(self.source))):
            with self.subTest(change=change):
                self.probe.return_value = dict(self.steam,**change)
                self.assertEqual(panel.inspect(self.steam),"unavailable")
                with self.assertRaises(PatchError):
                    panel.install(self.steam)
        self.assertFalse(self.dest.exists())
        for folder in ("", "relative", "//server/share/game", str(self.game/".."/"other")):
            with self.assertRaises(PatchError):
                panel.location({"folder":folder})

    def test_hardlinks_and_directory_junctions_are_rejected(self):
        lstat = Path.lstat
        def linked(path):
            info = lstat(path)
            if path != suspect:
                return info
            return Mock(st_mode=info.st_mode, st_nlink=2, st_file_attributes=0x400 if junction else 0)
        for suspect,junction in ((self.source,False),(self.game,True),(self.manager/"app",True)):
            with self.subTest(path=suspect), patch.object(Path,"lstat",linked):
                self.assertEqual(panel.inspect(self.steam),"unavailable")
                with self.assertRaises(PatchError):
                    panel.install(self.steam)
        panel.install(self.steam)
        for suspect,junction in ((self.dest/"app/__main__.py",False),(self.dest,True),(self.dest/"mods",True)):
            with self.subTest(path=suspect), patch.object(Path,"lstat",linked):
                self.assertEqual(panel.inspect(self.steam),"conflict")
                with self.assertRaises(PatchError):
                    panel.install(self.steam)
        self.assertEqual((self.dest/"app/__main__.py").read_bytes(),b"# fixture")

    def test_update_rollback_if_publication_fails(self):
        panel.install(self.steam)
        self.source.write_bytes(b"# second")
        rename = Path.rename
        def fail_new(path,dest):
            if path.name == "new" and dest == self.dest:
                raise PermissionError
            return rename(path,dest)
        with patch.object(Path,"rename",fail_new), self.assertRaises(PatchError):
            panel.install(self.steam)
        self.assertEqual(panel.inspect(self.steam),"outdated")
        self.assertEqual((self.dest/"app/__main__.py").read_bytes(),b"# fixture")
        self.assertEqual(set(self.game.iterdir()),{self.dest,self.game/"Binaries"})

    def test_context_change_after_staging_prevents_publication(self):
        self.probe.side_effect = [self.steam.copy(), dict(self.steam,status="updating")]
        with self.assertRaises(PatchError):
            panel.install(self.steam)
        self.assertEqual(set(self.game.iterdir()),{self.game/"Binaries"})

    def test_edit_during_staging_is_preserved(self):
        panel.install(self.steam)
        self.source.write_bytes(b"# second")
        installed = self.dest/"app/__main__.py"
        stage = panel._stage
        def edit(*args):
            stage(*args)
            installed.write_bytes(b"# local edit")
        with patch.object(panel,"_stage",side_effect=edit), self.assertRaises(PatchError):
            panel.install(self.steam)
        self.assertEqual(installed.read_bytes(),b"# local edit")
        self.assertEqual(panel.inspect(self.steam),"conflict")
        self.assertEqual(set(self.game.iterdir()),{self.dest,self.game/"Binaries"})

    def test_manifest_paths_are_not_trusted(self):
        panel.install(self.steam)
        marker = self.dest/panel._MANIFEST
        data = json.loads(marker.read_bytes())
        data["files"]["../Binaries/Win32/Borderlands2.exe"] = "0"*64
        marker.write_text(json.dumps(data),encoding="utf-8")
        self.assertEqual(panel.inspect(self.steam),"conflict")
        with self.assertRaises(PatchError):
            panel.install(self.steam)
        self.assertEqual(Path(self.steam["exe"]).read_bytes(),b"fixture")
