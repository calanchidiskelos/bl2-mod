"""Verify a compiled ABI 1 library without starting BL2.

Run with a Python interpreter of the same bitness as the library.
Example: python native/test_core.py path/to/core.dll
"""
import argparse
import ctypes
from itertools import product
from pathlib import Path
import random
import unittest


MAX = (1 << 32) - 1
COOP, LOOT, DAMAGE = 1, 2, 4


def load(path):
    dll = ctypes.CDLL(str(path.resolve(strict=True)))
    dll.bl2_core_abi.argtypes = []
    dll.bl2_core_abi.restype = ctypes.c_uint32
    if dll.bl2_core_abi() != 1:
        raise ValueError("Expected BL2 Mod core ABI 1")
    for symbol, count in (("bl2_module_set", 1), ("bl2_enemy_damage_slot", 4),
                          ("bl2_loot_factor", 2), ("bl2_team_slot", 3),
                          ("bl2_health_tier", 3)):
        func = getattr(dll, symbol)
        func.argtypes = [ctypes.c_uint32] * count
        func.restype = ctypes.c_int32
    return dll


class Rules(unittest.TestCase):
    core = None

    def setUp(self):
        if self.core is None:
            self.skipTest("Pass the compiled library to native/test_core.py")

    def test_module_sets_and_unknown_bits(self):
        for mask in range(8):
            self.assertEqual(self.core.bl2_module_set(mask), mask)
        for mask in (*range(8, 16), 256, 1 << 31, MAX):
            with self.subTest(mask=mask):
                self.assertEqual(self.core.bl2_module_set(mask), -1)
                self.assertEqual(self.core.bl2_enemy_damage_slot(mask, 4, 2, 1), -1)
                self.assertEqual(self.core.bl2_team_slot(mask, 1, 0), -1)
                self.assertEqual(self.core.bl2_loot_factor(mask, 1), -1)
                self.assertEqual(self.core.bl2_health_tier(mask, 300, 100), -1)

    def test_full_table_and_disabled_damage_fallback(self):
        rows = {(1, 0): (0, 1, 2, 3), (1, 1): (4, 5, 6, 7),
                (2, 0): (8, 9, 10, 11), (2, 1): (12, 13, 14, 15)}
        for mask, key in product(range(8), rows):
            with self.subTest(mask=mask, row=key):
                slots = tuple(self.core.bl2_enemy_damage_slot(mask, n, *key) for n in range(1, 7))
                extra = rows[key][-1] if mask & COOP and mask & DAMAGE else -1
                self.assertEqual(slots, (*rows[key], extra, extra))

    def test_party_rules_and_fixed_loot(self):
        for mask, n in product(range(8), range(1, 7)):
            with self.subTest(mask=mask, players=n):
                valid = n <= 4 or mask & COOP
                expected = 2 if mask & LOOT else 1
                self.assertEqual(self.core.bl2_loot_factor(mask, n), expected if valid else -1)
                host = 2 if mask & COOP else 0
                self.assertEqual(self.core.bl2_team_slot(mask, n, 1), host if valid else -1)
                self.assertEqual(self.core.bl2_team_slot(mask, n, 0), 0 if valid else -1)
                self.assertEqual(self.core.bl2_team_slot(mask, n, 2), 2 if valid and n == 6 else -1)
                self.assertEqual(self.core.bl2_team_slot(mask, n, 3), -1)

    def test_invalid_inputs_are_rejected_before_fallbacks(self):
        for mask in range(8):
            for n in (0, 7, 256, MAX):
                self.assertEqual(self.core.bl2_enemy_damage_slot(mask, n, 1, 0), -1)
                self.assertEqual(self.core.bl2_loot_factor(mask, n), -1)
                self.assertEqual(self.core.bl2_team_slot(mask, n, 1), -1)
            for run in (0, 3, MAX):
                self.assertEqual(self.core.bl2_enemy_damage_slot(mask, 1, run, 0), -1)
            for flag in (2, MAX):
                self.assertEqual(self.core.bl2_enemy_damage_slot(mask, 1, 1, flag), -1)
                self.assertEqual(self.core.bl2_team_slot(mask, 1, flag), -1)
            for hp, base in ((0, 0), (1, 0), (0, 1)):
                self.assertEqual(self.core.bl2_health_tier(mask, hp, base), -1)

    def test_health_thresholds_match_unbounded_integer_arithmetic(self):
        rng = random.Random(42)
        pairs = [(rng.randint(1, MAX), rng.randint(1, MAX)) for _ in range(512)]
        for base in (1, 100, 4515, MAX // 3, MAX // 3 + 1, MAX // 2, MAX // 2 + 1, MAX):
            for hp in (1, base, 2*base-1, 2*base, 2*base+1, 3*base-1, 3*base, 3*base+1, MAX):
                if hp <= MAX:
                    pairs.append((hp, base))
        for mask, (hp, base) in product(range(8), pairs):
            tier = int(hp >= 2*base) + int(hp >= 3*base)
            self.assertEqual(self.core.bl2_health_tier(mask, hp, base),
                             tier if mask & LOOT else 0, (mask, hp, base))

    def test_calls_are_stateless(self):
        self.assertEqual(self.core.bl2_module_set(0), 0)
        self.assertEqual(self.core.bl2_enemy_damage_slot(7, 5, 2, 1), 15)
        self.assertEqual(self.core.bl2_loot_factor(7, 5), 2)
        self.assertEqual(self.core.bl2_module_set(MAX), -1)
        self.assertEqual(self.core.bl2_loot_factor(0, 5), -1)
        self.assertEqual(self.core.bl2_loot_factor(7, 5), 2)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("libraries", nargs="+", type=Path)
    args = parser.parse_args()
    passed = True
    for path in args.libraries:
        print(f"Testing {path} ({ctypes.sizeof(ctypes.c_void_p)*8} bit)", flush=True)
        Rules.core = load(path)
        suite = unittest.defaultTestLoader.loadTestsFromTestCase(Rules)
        passed &= unittest.TextTestRunner().run(suite).wasSuccessful()
    return int(not passed)


if __name__ == "__main__":
    raise SystemExit(main())
