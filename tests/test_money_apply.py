"""Exercise the reversible scale update against the three synthetic lists."""
import unittest
from unittest.mock import patch

from test_standard_money import Tables
import gear_pools as pools


class MoneyApplyTests(unittest.TestCase):
    def setUp(self):
        self.s = s = Tables()
        self.mod = mod = pools.GearPools()
        self.plan = s.plan()
        s.bases = [c.address for c in self.plan]
        mod._guard = s.guard
        s.guard.level = s._uint(s.actor[2]+0x420)
        self.enterContext(patch.object(pools.live,"authority",side_effect=Tables.authority))
        self.enterContext(s.session("fixture",change=True))
        self.original = bytes(s.memory)

    def apply(self):
        self.mod._apply_money(self.s,self.plan,self.s.actor)

    def test_scoped_scale_only_then_full_restore(self):
        self.apply()
        self.mod._verify_links(self.s)
        self.assertEqual(self.s.writes,self.s.bases)
        self.assertEqual(self.mod._restore_money(self.s),pools._STOP)
        self.assertEqual(self.s.memory,self.original)

    def test_lost_host_or_mission_guard_prevents_writes(self):
        self.s.role = "guest"
        with self.assertRaises(pools.PatchError):
            self.apply()
        self.s.role = "host"
        self.s.guard.blocked.add(self.s.money)
        with self.assertRaises(pools.PatchError):
            self.apply()
        self.assertFalse(self.s.writes)

    def test_unconfirmed_second_write_is_restored_too(self):
        self.s.fail_at = self.s.bases[1]
        self.s.unconfirmed = True
        with self.assertRaises(pools.live._FloatUnconfirmed):
            self.apply()
        self.assertEqual(len(self.mod._money),2)
        self.assertEqual(self.mod._restore_money(self.s),pools._STOP)
        self.assertEqual(self.s.memory,self.original)

    def test_foreign_change_survives_and_others_are_restored(self):
        self.apply()
        address = self.s.bases[1]
        self.s.put(address,"f",3.)
        with self.assertRaises(pools.PatchError):
            self.mod._verify_links(self.s)
        self.assertEqual(self.mod._restore_money(self.s),pools._RESTART)
        self.assertEqual([c.current(self.s) for c in self.plan],[1.,3.,1.])

    def test_mission_guard_after_map_change_aborts(self):
        self.apply()
        self.s.guard.sources = ((self.plan[1].table,4,0x48,5,()),)
        with self.assertRaises(pools.PatchError):
            self.mod._verify_links(self.s)
        self.assertEqual(self.mod._restore_money(self.s),pools._STOP)
        self.assertEqual(self.s.memory,self.original)
