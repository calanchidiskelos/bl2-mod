"""Exercise the map filter with synthetic files and no running game."""
import os
from pathlib import Path
import tempfile
import time
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
import level_files as files
import map_bl2
from controls import DEFAULT


class PackageTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.base = self.root / "WillowGame" / "CookedPCConsole"
        self.dlc = self.root / "DLC" / "Orchid" / "Lic" / "Content"
        self.exe = self.root / "Binaries" / "Win32" / "Borderlands2.exe"
        for folder in (self.base, self.dlc, self.exe.parent):
            folder.mkdir(parents=True)
        self.exe.touch()
        for name in ("SouthernShelf_P.upk", "SouthernShelf_Px.upk", "SouthernShelf_Light.upk",
                     "LT_SouthernShelf_P_SF.upk", "Menumap.upk", "Sanctuary_P.upk"):
            (self.base / name).touch()
        (self.dlc / "Orchid_Refinery_P.upk").touch()
        self.addCleanup(files._packages.cache_clear)
        files._last = None

    def test_only_primary_packages(self):
        found = files._packages(self.root, 789)
        self.assertEqual({p.stem for p in found},
                         {"SouthernShelf_P", "Sanctuary_P", "Orchid_Refinery_P"})

    @unittest.skipUnless(os.name == "nt", "Windows only")
    def test_live_change_and_fast_refresh(self):
        held = {"SouthernShelf_P"}
        with patch.object(files, "_in_use", side_effect=lambda p, pid: p.stem in held) as seen:
            self.assertEqual(files.loaded_maps(self.root, 789), ("SouthernShelf_P",))
            seen.reset_mock()
            self.assertEqual(files.loaded_maps(self.root, 789), ("SouthernShelf_P",))
            self.assertEqual(seen.call_count, 1)
            held.clear()
            held.add("Sanctuary_P")
            self.assertEqual(files.loaded_maps(self.root, 789), ("Sanctuary_P",))
            held.add("Orchid_Refinery_P")
            self.assertEqual(len(files.loaded_maps(self.root, 790)), 2)

    @unittest.skipUnless(os.name == "nt", "Windows only")
    def test_periodic_ambiguity_check(self):
        with patch.object(files, "_in_use", side_effect=lambda p, pid: p.stem == "SouthernShelf_P"):
            files.loaded_maps(self.root, 789)
        with patch.object(files.time, "monotonic", return_value=files._last[2] + 61):
            with patch.object(files, "_in_use", return_value=True):
                self.assertEqual(len(files.loaded_maps(self.root, 789)), 3)

    def test_no_game_no_probe(self):
        with patch.object(files, "_in_use") as check:
            self.assertFalse(files.loaded_maps(self.root, None))
            self.assertFalse(files.loaded_maps(self.root / "absent", 789))
            check.assert_not_called()

    def test_infer_latest_from_nearby_packages(self):
        current = time.time() - 10
        names = ("SouthernShelf_P","Sanctuary_P")
        for path in files._packages(self.root, 123):
            os.utime(path, (current-30, current-30))
        main = self.base / "Sanctuary_P.upk"
        os.utime(main, (current, current))
        with patch.object(files, "_in_use", return_value=True):
            for suffix in ("Audio", "Light"):
                self.assertIsNone(files.estimate(self.root,123,names,current-100))
                child = self.base / f"Sanctuary_{suffix}.upk"
                child.touch()
                os.utime(child, (current+1, current+1))
            found = files.estimate(self.root,123,names,current-100)
            self.assertEqual(found[0], "Sanctuary_P")
            self.assertIsNone(files.estimate(self.root,123,names,current+5))
            os.utime(self.base/"SouthernShelf_P.upk", (current,current))
            self.assertIsNone(files.estimate(self.root,123,names,current-100))

    @unittest.skipUnless(os.name == "nt", "Windows only")
    def test_new_map_while_first_is_still_open(self):
        active = {"SouthernShelf_P"}
        with patch.object(files, "_in_use", side_effect=lambda p, pid: p.stem in active):
            self.assertEqual(files.loaded_maps(self.root,456), ("SouthernShelf_P",))
            active.add("Sanctuary_P")
            os.utime(self.base / "Sanctuary_P.upk", (time.time()-30,time.time()-30))
            self.assertEqual(set(files.loaded_maps(self.root,456)), active)

    @unittest.skipUnless(os.name == "nt", "Windows only")
    def test_unsupported_system(self):
        with patch.object(files, "_api", side_effect=AttributeError("not available")):
            self.assertEqual(files.loaded_maps(self.root, 789), ())


class SourceTests(unittest.TestCase):
    def setUp(self):
        self.log = {"source":"history", "map":"", "file":"Launch.log", "time":"", "reason":"Menu"}
        stub = patch.object(map_bl2, "_from_log", side_effect=lambda *_: dict(self.log))
        stub.start()
        self.addCleanup(stub.stop)

    def test_stale_menu(self):
        with patch.object(map_bl2, "loaded_maps", return_value=("SouthernShelf_P",)):
            result = map_bl2.detect(789, folder="fixture")
        self.assertEqual(result["source"], "package")
        self.assertEqual(DEFAULT.area_name(result), "Southern Shelf")
        self.assertEqual([p.key for p in DEFAULT.nearby(result)], ["flynt"])
        self.assertFalse(DEFAULT.nearby(result)[0].selectable)

    def test_missing_package_keeps_log(self):
        self.log.update(source="live", map="ThresherRaid_P")
        with patch.object(map_bl2, "loaded_maps", return_value=()):
            self.assertEqual(map_bl2.detect(789, folder="fixture"), self.log)

    def test_multiple_candidates(self):
        with (patch.object(map_bl2, "loaded_maps", return_value=("Sanctuary_P","SouthernShelf_P")),
              patch.object(map_bl2, "_started", return_value=None)):
            result = map_bl2.detect(789, folder="fixture")
        self.assertEqual(result["source"], "transition")
        self.assertFalse(result["map"])
        self.assertFalse(DEFAULT.nearby(result))

    def test_windshear_waste_after_southern_shelf(self):
        with (patch.object(map_bl2, "loaded_maps", return_value=("Glacial_P","SouthernShelf_P")),
              patch.object(map_bl2, "_started", return_value=time.time()-60),
              patch.object(map_bl2, "estimate", return_value=("Glacial_P",time.time()-20))):
            result = map_bl2.detect(789, folder="fixture")
        self.assertEqual(result["source"], "estimate")
        self.assertEqual(DEFAULT.area_name(result), "Windshear Waste")
        self.assertFalse(DEFAULT.nearby(result))

    def test_new_log_can_resolve_revisit(self):
        self.log.update(source="live", map="SouthernShelf_P",time=time.strftime("%d/%m/%Y %H:%M:%S"))
        with (patch.object(map_bl2, "loaded_maps", return_value=("Glacial_P","SouthernShelf_P")),
              patch.object(map_bl2, "_started", return_value=time.time()-90),
              patch.object(map_bl2, "estimate", return_value=("Glacial_P",time.time()-25))):
            self.assertEqual(map_bl2.detect(789, folder="fixture"), self.log)

    def test_manual_log_not_mixed(self):
        self.log.update(source="manual", map="ThresherRaid_P")
        with patch.object(map_bl2, "loaded_maps") as check:
            result = map_bl2.detect(789, log_path="synthetic.log", folder="fixture")
            check.assert_not_called()
        self.assertEqual(result, self.log)
        self.assertFalse(DEFAULT.nearby(result))

    def test_map_filter(self):
        area = {"source":"package", "map":"DungeonRaid_p"}
        self.assertEqual([p.key for p in DEFAULT.nearby(area)], ["draghi", "porta"])
        area["source"] = "history"
        self.assertFalse(DEFAULT.nearby(area))
