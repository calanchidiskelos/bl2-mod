"""Verify the standalone item catalogue without a game or SDK."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
from loot_catalog import POOLS, SPECIALS


class CatalogueTests(unittest.TestCase):
    def test_only_named_gear_and_distinct_paths(self):
        entries = POOLS + SPECIALS
        self.assertEqual(len(entries), len({e.path.casefold() for e in entries}))
        self.assertEqual(len(entries), len({e.name for e in entries}))
        for entry in entries:
            with self.subTest(path=entry.path):
                self.assertRegex(entry.path, r"^GD_[A-Za-z0-9_]+(?:\.[A-Za-z0-9_-]+){2,}$")
                self.assertTrue(entry.name.strip())
                self.assertIn(entry.source, {"base", "boss", "dlc"})
                self.assertIn(entry.kind, {"weapon", "grenade", "shield", "relic", "classmod"})
                self.assertIn(entry.tier, {"blue", "purple", "legendary", "seraph",
                                           "pearlescent", "effervescent"})
                self.assertNotRegex(entry.path.lower(),
                                    r"mission|grognozzle|ammoandresource|currency|consumable|_skin_|_head_")

    def test_base_pools_cover_both_colours_and_relic_numbering(self):
        for kind in {"weapon", "grenade", "shield", "classmod", "relic"}:
            pools = [e for e in POOLS if e.kind == kind and e.source == "base"]
            suffixes = (("03_Rare", "04_VeryRare") if kind == "relic" else
                        ("04_Rare", "05_VeryRare", "06_Legendary"))
            for tier, suffix in zip(("blue", "purple", "legendary"), suffixes):
                self.assertTrue(any(e.tier == tier and e.path.endswith(suffix) for e in pools))
        for entry in POOLS:
            self.assertEqual(entry.cls, "ItemPoolDefinition")

    def test_balances_match_gear_class_and_expansions(self):
        classes = {"weapon": "WeaponBalanceDefinition", "classmod": "ClassModBalanceDefinition"}
        dlc = set()
        for e in SPECIALS:
            self.assertEqual(e.cls, classes.get(e.kind, "InventoryBalanceDefinition"))
            if e.source == "dlc":
                dlc.add(e.path.split("_")[1])
        self.assertTrue({"Orchid", "Iris", "Sage", "Aster", "Anemone", "Gladiolus", "Lobelia"} <= dlc)
        samples = {e.name: e for e in SPECIALS}
        self.assertEqual(samples["Unkempt Harold"].path, "GD_Weap_Pistol.A_Weapons_Legendary.Pistol_Torgue_5_Calla")
        self.assertEqual(samples["Norfleet"].source, "boss")
        self.assertEqual(samples["The Bee"].kind, "shield")
        self.assertEqual(samples["Sand Hawk"].source, "dlc")
        self.assertEqual(samples["Interfacer"].tier, "seraph")
        self.assertEqual(samples["Bekah"].tier, "pearlescent")
        self.assertEqual(samples["World Burn"].tier, "effervescent")
