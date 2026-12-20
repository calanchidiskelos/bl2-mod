"""Offline tests for encounter profiles, the simulator and diagnostic exports."""

import io
import json
import sys
import unittest
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
import controls


EXPECTED = {
    "draghi": ("DungeonRaid_P", "DungeonRaid_Dynamic", ("SeqAct_IsInVolume_1",)),
    "porta": ("DungeonRaid_P", "DungeonRaid_Dynamic", ("SeqAct_IsInVolume_0",)),
    "haderax1": ("SandwormLair_P", "SandwormLair_Terrain",
                 ("SeqAct_AllPlayersInVolume_1", "SeqAct_IsInVolume_1")),
    "haderax2": ("SandwormLair_P", "SandwormLair_Terrain",
                 ("SeqAct_AllPlayersInVolume_2", "SeqAct_IsInVolume_4")),
    "snow": ("Xmas_P", "Xmas_Boss", ("SeqAct_IsInVolume_1",)),
    "wattle": ("Hunger_P", "Hunger_Boss", ("SeqAct_IsInVolume_1",)),
    "rotgut": ("Distillery_P", "Distillery_Boss", ("SeqAct_IsInVolume_1",)),
    "island": ("Easter_P", "Easter_Boss", ("SeqAct_IsInVolume_1",)),
    "pumpkin": ("Pumpkin_Patch_P", "Pumpkin_Patch_Dynamic", ("BloodField.SeqAct_IsInVolume_1",)),
}
UNCONFIRMED = {"terra", "hyperius", "flynt"}


class EncounterTests(unittest.TestCase):
    def test_catalogue(self):
        self.assertEqual(len(controls.PROFILES), len(controls.BY_ID))
        self.assertEqual({p.key for p in controls.ACTIVE}, set(EXPECTED))
        self.assertEqual({p.key for p in controls.REVIEW}, UNCONFIRMED)
        self.assertEqual(set(controls.BY_ID), set(EXPECTED) | UNCONFIRMED)

    def test_only_expected_nodes_and_fields(self):
        for key, (zone, package, names) in EXPECTED.items():
            with self.subTest(key=key):
                profile = controls.BY_ID[key]
                self.assertTrue(profile.selectable)
                self.assertEqual(profile.zone, zone)
                commands = []
                for name in names:
                    field = ("bCheckForAllPlayers" if "AllPlayersInVolume" in name
                             else "bAllActorsInVolumes")
                    node = f"{package}.TheWorld:PersistentLevel.Main_Sequence.{name}"
                    commands.append(f"set {node} {field}")
                self.assertEqual(profile.commands(), [s + " False" for s in commands])
                self.assertEqual(profile.commands(restore=True), [s + " True" for s in commands])

    def test_no_commands_for_unconfirmed_encounters(self):
        for key in UNCONFIRMED:
            with self.subTest(key=key):
                profile = controls.BY_ID[key]
                self.assertFalse(profile.selectable)
                self.assertEqual(profile.commands(), [])
                self.assertEqual(profile.commands(restore=True), [])


class SimulationTests(unittest.TestCase):
    def test_every_valid_party_and_position(self):
        for size in range(1, 5):
            for inside in range(size + 1):
                with self.subTest(size=size, inside=inside):
                    self.assertIs(controls.simulated(size, inside, False), inside == size)
                    self.assertIs(controls.simulated(size, inside, True), inside > 0)

    def test_impossible_counts(self):
        for size, inside in ((0, 0), (5, 1), (-1, 0), (3, -1), (2, 3)):
            for enabled in (True, False):
                with self.subTest(size=size, inside=inside, enabled=enabled):
                    with self.assertRaises(ValueError):
                        controls.simulated(size, inside, enabled)


class ExportTests(unittest.TestCase):
    def test_all_profiles_and_both_directions(self):
        data = io.BytesIO()
        controls.export(data, set(controls.BY_ID))
        with zipfile.ZipFile(data) as archive:
            self.assertIsNone(archive.testzip())
            expected_files = ["LEGGIMI.txt"]
            instructions = archive.read("LEGGIMI.txt").decode("utf-8-sig")
            for key, (zone, _, _) in EXPECTED.items():
                with self.subTest(key=key):
                    base = f"{zone}/{key}"
                    self.assertIn(base, instructions)
                    for restore, suffix in ((False, "prova"), (True, "ripristino")):
                        member = f"{base}_{suffix}.txt"
                        expected_files.append(member)
                        content = archive.read(member).decode("ascii")
                        self.assertEqual(content.splitlines(), controls.BY_ID[key].commands(restore))
                        self.assertTrue(content.endswith("\r\n"))
            self.assertCountEqual(archive.namelist(), expected_files)

    def test_unselected_and_unknown_keys_cannot_add_members(self):
        data = io.BytesIO()
        controls.export(data, ["porta", "porta", "../sample", "flynt", "hyperius", "terra"])
        with zipfile.ZipFile(data) as archive:
            self.assertCountEqual(archive.namelist(), [
                "LEGGIMI.txt", "DungeonRaid_P/porta_prova.txt", "DungeonRaid_P/porta_ripristino.txt"
            ])

    def test_no_usable_selection_leaves_destination_untouched(self):
        for keys in (set(), UNCONFIRMED, {"unknown"}):
            with self.subTest(keys=keys):
                data = io.BytesIO(b"existing file")
                with self.assertRaises(ValueError):
                    controls.export(data, keys)
                self.assertEqual(data.getvalue(), b"existing file")

    def test_diagnostics_omit_paths_identifiers_and_raw_log(self):
        steam = {"status": "running", "build": "123", "pid": 87654321,
                 "folder": "PRIVATE_FOLDER", "exe": "PRIVATE_EXE", "steamid": "PRIVATE_ID"}
        area = {"source": "manual", "map": "DungeonRaid_P", "file": "PRIVATE_LOG",
                "path": "PRIVATE_PATH", "raw": "PRIVATE_TEXT"}
        events = ["Prova locale"]
        report = controls.summary(steam, area, {"porta", "flynt", "PRIVATE_KEY"}, events)
        events.append("PRIVATE_LATER")
        encoded = json.dumps(report)
        self.assertNotIn("PRIVATE_", encoded)
        self.assertNotIn("pid", report["steam"])
        self.assertEqual(report["modalita"], "simulazione")
        self.assertEqual(report["steam"]["status"], "running")
        self.assertEqual(report["mappa"]["map"], "DungeonRaid_P")
        self.assertEqual(report["prove_selezionate"], ["porta"])
        self.assertEqual(report["registro_sessione"], ["Prova locale"])


if __name__ == "__main__":
    unittest.main()
