"""Exercise anonymous snapshots against a local driver build, without BL2.

Set BL2_DRIVER_TEST_DIR to the build directory containing x64/bl2_driver.dll.
"""
from collections import Counter
import ctypes
from itertools import permutations
import os
from pathlib import Path
import random
import unittest


BUILD = os.environ.get("BL2_DRIVER_TEST_DIR")
WORD = ctypes.c_uint32
BUFFER = WORD * 16
UINT_MAX = 0xffffffff
INT_MAX = 0x7fffffff


def snapshot(teams=(2, 0), host=0, effective=2, limits=(6, 6), ops=(5, 5, 5, 5)):
    return BUFFER(len(teams), host, effective, *limits, *teams, *([0]*(6-len(teams))), *ops, 0)


def distribution(data):
    teams = data[5:5+data[0]]
    host_team = teams.pop(data[1])
    return host_team, Counter(teams)


@unittest.skipUnless(BUILD, "Set BL2_DRIVER_TEST_DIR to the native driver build")
class HostEventTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        path = (Path(BUILD) / "x64" / "bl2_driver.dll").resolve(strict=True)
        cls.library = ctypes.CDLL(str(path), winmode=0x800)
        cls.changes = cls.library.bl2_host_changes
        cls.changes.argtypes = [ctypes.POINTER(WORD), ctypes.POINTER(WORD), WORD]
        cls.changes.restype = ctypes.c_int32

    def test_initial_observation_no_change_and_input_ownership(self):
        for n in range(1, 7):
            for host in range(n):
                data = snapshot((0,)*n, host, 0, (0, INT_MAX), (0, 5, 0, 5))
                before = tuple(data)
                self.assertEqual(self.changes(None, data, 16), 1)
                self.assertEqual(self.changes(data, data, 16), 0)
                self.assertEqual(self.changes(data, BUFFER(*data), 16), 0)
                self.assertEqual(tuple(data), before)

    def test_null_current_and_inexact_word_counts(self):
        data = snapshot()
        for previous in (None, data):
            self.assertEqual(self.changes(previous, None, 16), -1)
            for size in (0, 1, 15, 17, 64, UINT_MAX):
                self.assertEqual(self.changes(previous, data, size), -1)

    def test_invalid_fields_rejected_in_initial_current_and_previous_observations(self):
        valid = snapshot()
        invalid = {0: (0, 7), 1: (2, 6), 2: (7,), 3: (INT_MAX+1,),
                   4: (INT_MAX+1,), 15: (1,)}
        for i in range(5, 11):
            invalid[i] = (3,) if i < 7 else (1, 2, 3)
        for i in range(11, 15):
            invalid[i] = (1, 4, 6)
        for index in range(16):
            for value in (*invalid[index], UINT_MAX):
                with self.subTest(index=index, value=value):
                    bad = BUFFER(*valid)
                    bad[index] = value
                    self.assertEqual(self.changes(None, bad, 16), -1)
                    self.assertEqual(self.changes(valid, bad, 16), -1)
                    self.assertEqual(self.changes(bad, valid, 16), -1)
        for slot in range(6):
            bad = snapshot((0,)*6)
            bad[5+slot] = 3
            self.assertEqual(self.changes(None, bad, 16), -1)

    def test_team_comparison_ignores_reordering_but_preserves_host_role(self):
        teams = (0, 2, 0, 0, 2, 0)
        data = snapshot(teams, 1, 6)
        for order in permutations(range(6)):
            after = snapshot(tuple(teams[i] for i in order), order.index(1), 6)
            self.assertEqual(self.changes(data, after, 16), 0, order)
        self.assertEqual(self.changes(data, snapshot(teams, 0, 6), 16), 4)
        self.assertEqual(self.changes(data, snapshot((0, 2, 0, 1, 2, 0), 1, 6), 16), 4)

    def test_flags_are_independent_and_can_accumulate(self):
        before = snapshot()
        self.assertEqual(self.changes(before, snapshot(effective=6), 16), 2)
        self.assertEqual(self.changes(before, snapshot((2, 0, 0)), 16), 2 | 4)
        self.assertEqual(self.changes(before, snapshot((0, 0)), 16), 4)
        for limits in ((INT_MAX, 6), (6, 0), (0, 0)):
            self.assertEqual(self.changes(before, snapshot(limits=limits), 16), 8)
        for i in range(4):
            ops = [5]*4
            ops[i] = 0
            self.assertEqual(self.changes(before, snapshot(ops=ops), 16), 16)
        first = snapshot(ops=(0, 5, 5, 5))
        second = snapshot(ops=(5, 5, 0, 5))
        self.assertEqual(self.changes(first, second, 16), 16)
        after = snapshot((0,), 0, 0, (4, 4), (0,)*4)
        self.assertEqual(self.changes(before, after, 16), 2 | 4 | 8 | 16)

    def test_generated_pairs_match_reference_counts_in_both_directions(self):
        rng = random.Random(420)

        def sample():
            n = rng.randint(1, 6)
            return snapshot(tuple(rng.randrange(3) for _ in range(n)), rng.randrange(n),
                            rng.randrange(7), (rng.randrange(7), rng.randrange(7)),
                            tuple(rng.choice((0, 5)) for _ in range(4)))

        for _ in range(512):
            a, b = sample(), sample()
            before = tuple(a), tuple(b)
            mask = (2 * (a[0] != b[0] or a[2] != b[2])
                    + 4 * (distribution(a) != distribution(b))
                    + 8 * (a[3:5] != b[3:5])
                    + 16 * (a[11:15] != b[11:15]))
            self.assertEqual(self.changes(a, b, 16), mask, before)
            self.assertEqual(self.changes(b, a, 16), mask, before)
            self.assertEqual((tuple(a), tuple(b)), before)


if __name__ == "__main__":
    unittest.main()
