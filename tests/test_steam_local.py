"""Fixture-only tests for the standalone read-only Steam detector."""
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
import steam_bl2 as bl


class Fixtures(unittest.TestCase):
    def setUp(self):
        testdir = tempfile.TemporaryDirectory(dir=Path(__file__).parent)
        self.addCleanup(testdir.cleanup)
        home = Path(testdir.name)
        self.root = home / "Steam"
        self.lib = home / "Disco à"
        self.mainapps = self.root / "steamapps"
        self.apps = self.lib / "steamapps"
        self.game = self.apps / "common" / "Borderlands 2"
        self.vdf = self.mainapps / "libraryfolders.vdf"
        self.mainapps.mkdir(parents=True)
        self.apps.mkdir(parents=True)
        self.escaped = str(self.lib).replace(chr(92), chr(92) * 2)
        self.vdf.write_text('"libraryfolders"\n{\n "1"\n {\n "path" "' + self.escaped +
                            '"\n }\n}', encoding="utf-8-sig")
        roots = patch.object(bl, "_roots", return_value=[self.root])
        roots.start()
        self.addCleanup(roots.stop)
        proc = patch.object(bl, "_process_id", return_value=None)
        self.pid = proc.start()
        self.addCleanup(proc.stop)

    def manifest(self, flags=1042, done=25, target=100, build=0):
        path = self.apps / bl._MANIFEST
        path.write_text(f'''"AppState"
{{
    "appid" "49520"
    "installdir" "Borderlands 2"
    "StateFlags" "{flags}"
    "buildid" "{build}"
    "TargetBuildID" "9218157"
    "BytesToDownload" "{target}"
    "BytesDownloaded" "{done}"
    "BytesToStage" "1000"
    "BytesStaged" "90"
    "Ignored" "do_not_export"
    "StagedDepots"
    {{
        "999"
        {{
            "BytesToDownload" "10000000"
            "BytesDownloaded" "0"
        }}
    }}
}}''', encoding="utf-8")

    def install(self):
        path = self.game / bl._BIN
        path.parent.mkdir(parents=True)
        path.touch()
        return path

    def test_absence(self):
        self.assertEqual(bl.probe()["status"], "missing")

    def test_downloading(self):
        self.manifest()
        s = bl.probe()
        self.assertEqual(s["status"], "downloading")
        self.assertEqual(s["folder"], str(self.game))
        self.assertEqual(s["exe"], "")
        self.assertEqual(s["progress"], 25)
        self.assertEqual(s["stage_progress"], 9)
        self.assertEqual(s["target_build"], "9218157")
        self.assertEqual(s["build"], "")
        self.assertNotIn("do_not_export", json.dumps(s))

    def test_paused(self):
        self.manifest(flags=514)
        self.assertTrue(bl.probe()["paused"])

    def test_still_installing(self):
        self.manifest(done=100)
        self.assertEqual(bl.probe()["phase"], "staging")
        self.assertEqual(bl.probe()["status"], "downloading")

    def test_old_vdf(self):
        self.vdf.write_text('"LibraryFolders"\n{\n "1" "' + self.escaped + '"\n}', encoding="utf-8")
        self.install()
        self.assertEqual(bl.probe()["status"], "installed")

    def test_no_manifest(self):
        (self.apps / "downloading" / "49520").mkdir(parents=True)
        self.assertEqual(bl.probe()["status"], "downloading")
        self.assertIsNone(bl.probe()["progress"])

    def test_install(self):
        exe = self.install()
        self.manifest(flags=4, done=100, build=9218157)
        for folder in (None, self.game, exe.parent, exe):
            s = bl.probe(folder)
            self.assertEqual(s["status"], "installed")
            self.assertEqual(s["progress"], 100)
            self.assertEqual(s["build"], "9218157")
            self.assertEqual(s["exe"], str(exe))

    def test_bad_meta(self):
        self.manifest(done="-1", target="bad data")
        self.assertIsNone(bl.probe()["progress"])

    def test_build_without_exe(self):
        self.manifest(flags=4, done=100, build=9218157)
        self.assertEqual(bl.probe()["status"], "missing")

    def test_running(self):
        self.pid.return_value = 456
        s = bl.probe()
        self.assertEqual((s["status"], s["pid"]), ("running",456))

    def test_updating(self):
        self.manifest(flags=6, build=9218000)
        self.install()
        s = bl.probe()
        self.assertEqual((s["status"],s["build"]), ("updating","9218000"))


@unittest.skipUnless(os.name=="nt", "Win32")
class WindowsSmoke(unittest.TestCase):
    def test_process_enumeration(self):
        exe = Path(__import__("sys").executable).name
        with patch.object(bl,"_EXE",exe):
            self.assertIsInstance(bl._process_id(),int)


if __name__ == "__main__":
    unittest.main()
