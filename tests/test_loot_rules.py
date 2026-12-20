"""Independent catalogue tests."""
from pathlib import Path
import random
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
import loot_rules as rules
from loot_catalog import POOLS, SPECIALS


class SettingsTests(unittest.TestCase):
    def test_validation(self):
        for kw in [{"level":81},{"level":-1},{"op":11},{"level":4,"op":1},
                   {"level":True},{"enabled":1},{"collect":"yes"},{"randomize":0},
                   {"level":0,"enabled":True},{"enemies":False,"chests":False,"enabled":True}]:
            with self.subTest(**kw), self.assertRaises(ValueError):
                rules.Settings(**kw)
        self.assertEqual(rules.Settings(op=10).stage(23),90)
        self.assertEqual(rules.Settings(level=0).stage(45),45)
        for cfg in [rules.Settings(), rules.Settings(collect=True, enabled=True, level=0),
                    rules.Settings(collect=True, enabled=True, enemies=False,chests=False)]:
            self.assertFalse(cfg.applies("enemy"))
        cfg=rules.Settings(enabled=True,level=31,chests=False)
        self.assertTrue(cfg.applies("enemy"))
        self.assertFalse(cfg.applies("chest"))
        self.assertFalse(cfg.applies("vendor"))
        self.assertEqual(cfg.stage(82),31)

    def test_tier_distribution_and_dlc(self):
        rng=random.Random(3107)
        entries=[e for e in POOLS + SPECIALS if e.kind=="weapon"]
        count=dict.fromkeys(rules.TIERS,0)
        origin=set()
        for _ in range(10000):
            entry=rules.draw(entries,rng)
            count[entry.tier]+=1
            origin.add(entry.source)
        self.assertEqual(origin,{"base","boss","dlc"})
        for tier,percent in rules.TIERS.items():
            self.assertLess(abs(count[tier]/100-percent),1.6)
            self.assertGreater(count[tier],0)
        self.assertIsNone(rules.draw([],rng))
        self.assertEqual(rules.draw([entries[-1]],rng),entries[-1])
