"""Class mods and relics in synthetic general loot tables. No game or save access."""
import struct
import unittest
from unittest.mock import patch

from test_enemy_loot import Drops, Fixture, gp


_GENERAL = "GD_Itempools.GeneralItemPools.Pool_GunsAndGear"
_CLASS = "GD_Itempools.ClassModPools.Pool_ClassMod"
_ROWS = ("GD_Itempools.WeaponPools.Pool_Weapons_All",
         "GD_Itempools.ShieldPools.Pool_Shields_All",
         "GD_Itempools.GrenadeModPools.Pool_GrenadeMods_All",
         _CLASS+"_All", "GD_Itempools.ArtifactPools.Pool_ArtifactsAll")


class GearMixTests(unittest.TestCase):
    def setUp(self):
        s = self.s = Drops()
        self.rare = s.extra("04_rare")
        self.blue = s.children(self.rare)[4]
        tiers = [_CLASS+"_"+tier for tier in
                 ("01_Common","02_Uncommon","04_Rare","05_VeryRare","06_Legendary")]
        tiers[2] = s.children(self.rare)[3]
        self.mods = s.selector(_ROWS[3], tiers, (1.,)*5)
        children = [s.item_pool(name) if i!=3 else self.mods for i,name in enumerate(_ROWS)]
        tail = [f"GD_Itempools.GeneralItemPools.Other_{i}" for i in range(7)]
        self.normal = s.selector(_GENERAL, children+tail, (1.,)*12)
        self.plus = s.selector(_GENERAL+"DropNumPlayersPlusOne", children, (1.,)*5)
        self.tables = ((self.normal,12),(self.plus,5))
        group = s.make("Weighting","Package",s.make("GD_Balance","Package"))
        for pool,name,weight,scale in ((self.normal,"Weight_2_Uncommon",10.,2.2),
                                       (self.plus,"Weight_3_Uncommoner",5.,1.)):
            init = s.make(name,"AttributeInitializationDefinition",group)
            s.put(init+0x40,"IfIIf",1,weight,0,0,1.)
            for i in (3,4):
                s.put(s.arrays[pool]+28*i,"IIfIIfI",children[i],0,1.,0,init,scale if i==3 else 1.,1)

        self.mod = gp.GearPools()
        self.steam = {"pid":s.pid,"build":"9218157","status":"running","folder":"fixture"}
        self.enterContext(patch.object(gp.live,"_session",side_effect=s.session))
        self.enterContext(patch.object(gp.live,"authority",side_effect=Fixture.authority))
        self.enterContext(patch.object(gp.live,"party_size",side_effect=Fixture.party_size))
        self.enterContext(patch.object(gp,"_process",side_effect=lambda s:s.owner))
        self.enterContext(patch.object(gp.steam_bl2,"_process_id",return_value=s.pid))

    def assert_tables(self, before, *, boosted):
        s = self.s
        for pool,count in self.tables:
            with self.subTest(pool=s.names[pool]):
                start = s.arrays[pool]
                expected = bytearray(before[start:start+28*count])
                if boosted:
                    struct.pack_into("<f",expected,28*3+20,4.)
                    struct.pack_into("<f",expected,28*4+20,4.)
                    struct.pack_into("<I",expected,28*4,self.blue)
                self.assertEqual(s.memory[start:start+28*count],expected)
                self.assertEqual(s.memory[pool:pool+0x70],before[pool:pool+0x70])

    def unchanged_mix(self, *, blue=True):
        before = bytes(self.s.memory)
        self.mod.start(self.steam,3,blue)
        self.assert_tables(before,boosted=False)
        self.mod.stop()
        self.assertEqual(self.s.memory,before)

    def test_only_two_scales_and_blue_relic_change_in_each_table_then_exact_restore(self):
        s = self.s
        before = bytes(s.memory)
        self.mod.start(self.steam,3,True)
        self.assertTrue(self.mod.active)
        for i in (0,1):
            self.assertEqual(s._unpack("f",s.arrays[self.mods]+28*i+20),(0.,))
        self.assert_tables(before,boosted=True)
        s.role,s.players = "host",4
        self.mod.tick(self.steam)
        self.assert_tables(before,boosted=True)
        self.assertEqual(s._unpack("f",self.mods+0x5C),(6.,))
        self.assertEqual(self.mod.stop(),gp._STOP)
        self.assertEqual(s.memory,before)

    def test_no_mix_when_random_loot_is_off(self):
        self.unchanged_mix(blue=False)

    def test_both_normal_and_alternative_mission_rewards_are_protected(self):
        self.s.rewards((self.normal,),(self.plus,))
        self.unchanged_mix()

    def test_no_boost_when_class_mod_selector_is_a_mission_reward(self):
        self.s.rewards((self.mods,))
        self.unchanged_mix()

    def test_missing_rare_witness_preserves_stock_rows(self):
        self.s.names[self.rare] = "Pool_Unrelated_Rare"
        self.unchanged_mix()

    def test_changed_table_sizes_are_rejected(self):
        for pool,count in self.tables:
            self.s.put(pool+0x54,"I",count-1)
        self.unchanged_mix()

    def test_changed_family_order_is_rejected(self):
        for pool,_ in self.tables:
            first,second = self.s.children(pool)[:2]
            self.s.put(self.s.arrays[pool],"I",second)
            self.s.put(self.s.arrays[pool]+28,"I",first)
        self.unchanged_mix()

    def test_foreign_probability_scales_are_not_replaced(self):
        for pool,_ in self.tables:
            for i in (3,4):
                self.s.put(self.s.arrays[pool]+28*i+20,"f",1.5)
        self.unchanged_mix()

    def test_changed_weight_definition_is_not_treated_as_stock(self):
        for pool,_ in self.tables:
            init = self.s._uint(self.s.arrays[pool]+28*3+16)
            self.s.put(init+0x44,"f",9.)
        self.unchanged_mix()

    def test_failed_last_scale_restores_partial_changes(self):
        before = bytes(self.s.memory)
        self.s.fail_at = self.s.arrays[self.plus]+28*4+20
        self.mod.start(self.steam,3,True)
        self.assertFalse(self.mod.active)
        self.assertTrue(self.s.writes)
        self.assertEqual(self.s.memory,before)

    def test_late_mission_reward_stops_mix_and_restores_both_tables(self):
        before = bytes(self.s.memory)
        self.mod.start(self.steam,3,True)
        self.assert_tables(before,boosted=True)
        self.s.rewards(alternative=(self.plus,))
        self.mod.tick(self.steam)
        self.assertFalse(self.mod.active)
        self.assert_tables(before,boosted=False)


if __name__ == "__main__":
    unittest.main()
