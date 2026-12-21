"""Exercise ordinary enemy resources and the F8 rollback without a running game."""
from unittest.mock import patch
import unittest

from test_standard_money import BigTables
import drop_chance
import gear_pools
import standard_ammo as ammo
import standard_money as cash


class Resources(BigTables):
    def __init__(self):
        super().__init__()
        self.guard.level = self._uint(self.actor[2]+0x420)
        self.need = self.pool("Ammo_All_NeedOnly")
        self.emergency = self.pool("Ammo_All_Emergency")
        self.players = self.named("GD_Balance.WeightingPlayerCount.AmmoDrops_PerPlayer",
                                  "AttributeInitializationDefinition")
        self.random_count = self.named("GD_Balance.RandomNumbers.ATT_Random_01-02_Weighted_Low",
                                       "AttributeDefinition")
        self.put(self.need+0x4C,"IIIIfIIf",4,0x37000,6,6,1.,0,0,1.)
        self.put(self.emergency+0x4C,"IIIIfIIf",4,0x38000,5,5,1.,self.random_count,0,1.)
        for i,table in enumerate(self.tables):
            rows,count,_ = self._unpack("III",table+0x48)
            self.put(rows+20*(count-2),"IfIIf",self.need,0. if i else 1.,0,self.players,.25 if i else .2)
            self.put(rows+20*(count-1),"IfIIf",self.emergency,.5 if i else .2,0,0,1.)


class StandardAmmoTests(unittest.TestCase):
    def setUp(self):
        self.s = s = Resources()
        self.original = bytes(s.memory)
        self.mod = gear_pools.GearPools()
        self.mod._guard = s.guard
        self.money = s.plan()
        self.ammo = ammo.plan(s,s.guard,self.money)
        self.big = cash.plan_big(s,s.guard,self.money)
        s.bases = [c.address for c in self.money+self.ammo]
        self.enterContext(patch.object(gear_pools.live,"authority",side_effect=Resources.authority))
        self.enterContext(s.session("fixture",change=True))

    def apply(self):
        self.mod._apply_money(self.s,self.money,self.s.actor,ammo=self.ammo,big=self.big)

    def test_resource_draws_outnumber_expected_standard_gear_draws_even_in_four(self):
        self.assertEqual(len(self.money),3)
        self.assertEqual(len(self.big),3)
        for players in (1,2,3,4):
            quantity = gear_pools.live.group_multiplier(3,players)
            self.assertEqual(quantity,players+2)
            for gear in drop_chance.plan(self.s):
                # Even if ammo is full, one standard cash roll beats the
                # average number of equipment rolls on the ordinary branch.
                self.assertLess(quantity*gear.wanted,.25*self.money[0].wanted)

    def test_only_stock_need_and_emergency_scales_change_and_rollback_exactly(self):
        s = self.s
        self.assertEqual(self.original,s.memory)
        self.assertEqual([x.table for x in self.ammo],[t for t in s.tables for _ in range(2)])
        self.assertEqual([x.wanted for x in self.ammo],[1.,5.,1.,2.,1.,2.])
        self.assertEqual([x.pool for x in self.ammo],[s.need,s.emergency]*3)
        expected = [0x35088,0x3509C,0x3514C,0x35160,0x35274,0x35288]
        self.assertEqual([c.address for c in self.ammo],expected)
        s.role = "host"
        self.apply()
        self.mod._verify_links(s)
        pointers = [link.address for link in self.big]
        self.assertEqual(s.writes,s.bases+pointers)
        changed = {i for i,(before,after) in enumerate(zip(self.original,s.memory)) if before!=after}
        self.assertTrue(changed.issubset({addr+i for addr in s.writes for i in range(4)}))
        self.assertEqual(self.mod._restore_money(s),gear_pools._STOP)
        self.assertEqual(s.writes,(s.bases+pointers)+(s.bases+pointers)[::-1])
        self.assertEqual(self.original,s.memory)

    def test_modified_probability_skips_pair_and_unrecognized_native_pools_are_untouched(self):
        s = self.s
        first = self.ammo[0]
        for offset,fmt,value in ((-12,"f",0.),(-8,"I",s.odds),(-4,"I",s.random),(0,"f",.37)):
            s.memory[:] = self.original
            s.put(first.address+offset,fmt,value)
            self.assertEqual(ammo.plan(s,s.guard,s.plan()),self.ammo[2:])
        for address,fmt,value in ((s.emergency+0x60,"I",s.odds),(s.need+0x4c,"I",6),
                                  (s.need+0x54,"I",4),(s.need+0x68,"f",2.)):
            s.memory[:] = self.original
            s.put(address,fmt,value)
            self.assertEqual(ammo.plan(s,s.guard,s.plan()),())
        self.assertFalse(s.writes)

    def test_guard_rechecks_mission_sources_and_lost_host(self):
        s = self.s
        s.guard.sources = ((s.tables[1],0,0x48,5,()),)
        self.assertEqual(ammo.plan(s,s.guard,self.money),self.ammo[:2]+self.ammo[4:])
        s.guard.sources = ()
        s.guard.blocked.add(s.emergency)
        self.assertEqual(ammo.plan(s,s.guard,self.money),())
        s.guard.blocked.clear()
        s.role = "guest"
        with self.assertRaises(gear_pools.PatchError):
            self.apply()
        self.assertFalse(s.writes)
        s.role = "host"
        self.apply()
        s.guard.blocked.add(s.need)
        with self.assertRaises(gear_pools.PatchError):
            self.mod._verify_links(s)
        self.assertEqual(self.mod._restore_money(s),gear_pools._STOP)
        self.assertEqual(self.original,s.memory)

    def test_uncertain_ammo_change_rolls_back_money_and_ammo_before_big_link(self):
        s = self.s
        s.unconfirmed = True
        s.fail_at = self.ammo[2].address
        with self.assertRaises(gear_pools.live._FloatUnconfirmed):
            self.apply()
        self.assertFalse(self.mod._big_cash)
        self.assertEqual(len(self.mod._ammo),3)
        self.assertEqual(self.mod._restore_money(s),gear_pools._STOP)
        self.assertEqual(self.original,s.memory)

    def test_foreign_scale_survives_without_affecting_rest_of_rollback(self):
        self.apply()
        address = self.ammo[2].address
        self.s.put(address,"f",.5)
        with self.assertRaises(gear_pools.PatchError):
            self.mod._verify_links(self.s)
        self.assertEqual(self.mod._restore_money(self.s),gear_pools._RESTART)
        self.assertEqual(self.s._unpack("f",address),(.5,))
        self.s.put(address,"f",self.ammo[2].original)
        self.assertEqual(self.original,self.s.memory)
