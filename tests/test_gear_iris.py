"""Synthetic Iris enemy selectors. No live BL2 session or dump is required."""
import unittest
from unittest.mock import patch

from test_gear_pools import Fixture, PatchError, gp


ROOT = "GD_Iris_ItemPools.WeaponPools.Pool_Weapons_"
NAMES = ("AngelGang_Pistols","AngelGang_Shotguns","AngelGang_SMG",
         "DragonGang_Pistols","DragonGang_SMG",
         "TorgueGang_AR","TorgueGang_Pistols","TorgueGang_Shotguns")
TIERS = ("01_Common","02_Uncommon","04_Rare","05_VeryRare","05_VeryRare_Alien","06_Legendary")


def selector(s, name=ROOT+NAMES[0], tiers=TIERS, scales=(1.,)*6):
    pool = s.selector(name,tuple(name+"_"+tier for tier in tiers),scales)
    s.put(pool+0x4C,"I",4)
    group = s.make("Weighting","Package",s.make("GD_Balance","Package"))
    weights = (("1_Common_RareMod",100.),("2_Uncommon",10.),("4_Rare",1.),
               ("5_VeryRare",.1),("5_VeryRare",.1),("6_Legendary",.01))
    for i,(label,factor) in enumerate(weights[:len(tiers)]):
        init = s.make("Weight_"+label,"AttributeInitializationDefinition",group)
        s.put(init+0x40,"IfIIf",1,factor,0,0,1.)
        base = 0. if name.endswith("_Shotguns") else 1.
        s.put(s.arrays[pool]+28*i+8,"fII",base,0,init)
    return pool


class IrisTests(unittest.TestCase):
    def test_mix_the_eight_enemy_tables_without_removing_common_and_uncommon(self):
        s = Fixture()
        pools = {selector(s,ROOT+suffix) for suffix in NAMES}
        before = bytes(s.memory)
        self.assertEqual(gp.plan(s,3,False),())
        changes = gp.plan(s,3,True)
        self.assertEqual(gp.coverage(changes),(0,0))
        self.assertEqual({c.pool.ptr for c in changes},pools)
        for pool in pools:
            scales = {c.row:c.wanted for c in changes if c.pool.ptr == pool}
            factors = (100.,10.,1.,.1,.1,.01)
            for i,share in enumerate((2/9,3/9,2/9,7/90,7/90,6/90)):
                self.assertAlmostEqual(scales[i]*factors[i],share)
        self.assertEqual(bytes(s.memory),before)

    def test_party_resize_does_not_change_iris_quantity_and_restores_exactly(self):
        s = Fixture()
        pool = selector(s,ROOT+"TorgueGang_Shotguns")
        mod = gp.GearPools()
        steam = {"pid":s.pid,"build":"9218157","status":"running","folder":"fixture"}
        self.enterContext(patch.object(gp.live,"_session",side_effect=s.session))
        self.enterContext(patch.object(gp.live,"authority",side_effect=Fixture.authority))
        self.enterContext(patch.object(gp.live,"party_size",side_effect=Fixture.party_size))
        self.enterContext(patch.object(gp,"_process",side_effect=lambda session:session.owner))
        self.enterContext(patch.object(gp.steam_bl2,"_process_id",return_value=s.pid))
        before = bytes(s.memory)
        mod.start(steam,3,True)
        self.assertTrue(mod.active)
        s.role,s.players = "host",4
        mod.tick(steam)
        self.assertTrue(mod.active)
        self.assertEqual([a for a,_,_ in s.writes],[s.arrays[pool]+28*i+20 for i in range(6)])
        mod.stop()
        self.assertEqual(bytes(s.memory),before)

    def test_skip_snipers_unobserved_combinations_shops_and_chests(self):
        s = Fixture()
        for suffix in ("AngelGang_SniperRifles","DragonGang_SniperRifles","DragonGang_Shotguns",
                       "TorgueGang_SMG","AngelGang_Pistols_0","Boss_Pistols","WeaponAssignment"):
            selector(s,ROOT+suffix)
        for group in ("Treasure_ChestPools","Shop","MissionRewards"):
            selector(s,ROOT.replace("WeaponPools",group)+"AngelGang_Pistols")
        self.assertEqual(gp.plan(s,3,True),())

    def test_reject_auto_ready_shop_balance_or_mismatched_child(self):
        for change in ("auto","shop","child_auto","balance","wrong_gang","wrong_weapon",
                       "duplicate","base_child","no_drop"):
            with self.subTest(change=change):
                s = Fixture()
                pool = selector(s)
                entry = s.arrays[pool]
                if change in ("auto","shop"):
                    s.put(pool+0x4C,"I",6 if change=="auto" else 12)
                elif change=="child_auto":
                    s.put(s._uint(entry)+0x4C,"I",6)
                elif change=="balance":
                    s.put(entry,"II",0,s.make("Cobra","WeaponBalanceDefinition"))
                elif change=="no_drop":
                    s.put(entry+24,"I",0)
                else:
                    replacement = {"wrong_gang":ROOT+"DragonGang_Pistols_01_Common",
                                   "wrong_weapon":ROOT+"AngelGang_SMG_01_Common",
                                   "duplicate":ROOT+"AngelGang_Pistols_02_Uncommon",
                                   "base_child":"GD_Itempools.WeaponPools.Pool_Weapons_All_01_Common"}
                    s.put(entry,"I",s.item_pool(replacement[change]))
                self.assertEqual(gp.plan(s,3,True),())

    def test_exclude_mission_links_and_tables_without_active_low_and_high_tiers(self):
        s = Fixture()
        direct = selector(s)
        alternate = selector(s,ROOT+"DragonGang_SMG")
        reward = s.selector("GD_Iris_ItemPools.EnemyDropPools.Pool_DragonGang_Drop",(alternate,))
        s.rewards((direct,),(reward,))
        selector(s,ROOT+"TorgueGang_AR",scales=(1.,1.,0.,0.,0.,0.))
        selector(s,ROOT+"TorgueGang_Pistols",scales=(0.,0.,1.,1.,1.,1.))
        selector(s,ROOT+"AngelGang_Shotguns",tiers=TIERS[:2])
        self.assertEqual(gp.plan(s,3,True),())

    def test_recheck_assignment_and_child_family_before_writing(self):
        s = Fixture()
        ptr = selector(s)
        pool = gp.plan(s,3,True)[0].pool
        with self.assertRaises(PatchError):
            pool.slot(s,-1)
        s.put(ptr+0x4C,"I",6)
        with self.assertRaises(PatchError):
            pool.slot(s,0)
        s.put(ptr+0x4C,"I",4)
        s.names[s._uint(s.arrays[ptr])] = "Pool_Weapons_DragonGang_Pistols_01_Common"
        with self.assertRaises(PatchError):
            pool.slot(s,0)
