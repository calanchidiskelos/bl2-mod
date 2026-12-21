"""Data-only library selection and malformed input tests."""
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
import controls


class LibraryTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.sample = json.loads((Path(__file__).resolve().parents[1] /
                                  "mods/basta-uno/mod.json").read_text(encoding="utf-8"))

    def write(self, name, data):
        target = self.folder / name / "mod.json"
        target.parent.mkdir(exist_ok=True)
        target.write_text(json.dumps(data), encoding="utf-8")

    def test_select_independent_pack(self):
        self.write("basta-uno", self.sample)
        other = dict(self.sample, id="altra", name="Altra", profiles=[
            dict(self.sample["profiles"][0], key="seconda")])
        self.write("altra", other)
        packs, invalid = controls.discover(self.folder)
        self.assertEqual(invalid, 0)
        self.assertEqual([p.key for p in packs], ["basta-uno", "altra"])
        out = io.BytesIO()
        controls.export(out, {"seconda", "draghi"}, packs[1])
        with ZipFile(out) as z:
            self.assertEqual(len(z.namelist()), 3)
            self.assertNotIn("draghi_prova", str(z.namelist()))
            self.assertIn("seconda_prova", str(z.namelist()))

    def test_ignore_unrecognized_format(self):
        self.write("basta-uno", dict(self.sample, kind="other"))
        self.assertEqual(controls.discover(self.folder), ((), 1))

    def test_three_independent_packs_with_one_joint_farm(self):
        self.assertEqual(controls.INVALID, 0)
        versions = {pack.key: pack.version for pack in controls.PACKS}
        self.assertEqual(list(versions), ["nemici-bottino", "deathtrap", "basta-uno"])
        self.assertEqual(controls.PACKS[0].kind, "farm")
        self.assertEqual(controls.DEFAULT.kind, "party_gate")

    def test_reject_invalid_builtin_versions(self):
        for version in (None, 42, "not-a-version", "0.1.1\n", "a.3.2"):
            self.write("nemici-bottino", dict(kind="farm", id="nemici-bottino", name="Nemici e bottino",
                                       version=version, description="Prova"))
            self.assertEqual(controls.discover(self.folder), ((), 1))

    def test_invalid_key_or_duplicate(self):
        for key in ["../path", self.sample["profiles"][1]["key"]]:
            self.sample["profiles"][0]["key"] = key
            self.write("basta-uno", self.sample)
            self.assertEqual(controls.discover(self.folder), ((), 1))

    def test_reject_arbitrary_text_or_wrong_property(self):
        pair = self.sample["profiles"][0]["targets"][0]
        for field in ("unknown", "bCheckForAllPlayers", "bAllActorsInVolumes\nextra"):
            pair[1] = field
            self.write("basta-uno", self.sample)
            self.assertEqual(controls.discover(self.folder), ((), 1))

    def test_broken_file_does_not_hide_other_mods(self):
        self.write("basta-uno", self.sample)
        self.write("other", None)
        packs, invalid = controls.discover(self.folder)
        self.assertEqual(invalid, 1)
        self.assertEqual(packs[0].name, "Raduno con un giocatore")
