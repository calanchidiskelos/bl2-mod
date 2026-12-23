"""Stock equipment, bonus rolls and host changes, using only local test bytes."""
import struct
import unittest
from unittest.mock import patch

from test_gear_pools import Fixture, gp
import enemy_loot as enemy


class Drops(Fixture):
    handle = None

    def __init__(self):
        super().__init__()
        self.refs = []
        link = self.properties["ItmPoolDefinition"]
        self.types[link] = "ObjectProperty"
        self.put(link+0x80,"I",self.cls)
        for field,mask in (("bAutoReadyItems",2),("bShopsHaveInfiniteQuantity",8)):
            f = self.field(self.cls,field,"BoolProperty",0x4C,4)
            self.put(f+0x80,"I",mask)

    def _put(self,handle,address,data,size,n):
        assert self.writable and size==4 and not address%4 and handle is self.handle
        self.refs.append(address)
        self.memory[address:address+size] = data
        n._obj.value = size
        return True

    def extra(self,suffix):
        tier = enemy._TIERS.get(suffix,suffix)
        names = [enemy._BASE+k+"_"+("03_rare" if i==4 and tier=="04_rare" else tier)
                 for i,k in enumerate(enemy._KINDS)]
        p = self.selector(enemy._EXTRA+suffix,names,(1.,.45,3.5,2.5,2.))
        self.put(self.arrays[p]+28+24,"I",0)
        if suffix=="02_uncommonsraid":
            self.put(p+0x60,"I",0x2F000)
        return p

    def children(self,pool):
        return [self._uint(self.arrays[pool]+28*i) for i in range(self._uint(pool+0x54))]


class EnemyLootTests(unittest.TestCase):
    def setUp(self):
        s = self.s = Drops()
        self.regular = s.weighted()
        self.rare = s.extra("04_rare")
        self.extra = [s.extra(tier) for tier in enemy._TIERS]
        self.steam = {"pid":s.pid,"build":"9218157","status":"running","folder":"fixture"}
        self.mod = gp.GearPools()
        self.enterContext(patch.object(gp.live,"_session",side_effect=s.session))
        self.enterContext(patch.object(gp.live,"authority",side_effect=Fixture.authority))
        self.enterContext(patch.object(gp.live,"party_size",side_effect=Fixture.party_size))
        self.enterContext(patch.object(gp,"_process",side_effect=lambda s:s.owner))
        self.enterContext(patch.object(gp.steam_bl2,"_process_id",return_value=s.pid))

    def test_badass_and_normal_draws_with_exact_restore(self):
        s = self.s
        original = bytes(s.memory)
        expected = s.children(self.rare)
        weapons = s.children(self.regular)
        status = self.mod.start(self.steam,3,True)
        self.assertIn("Armi 1/7",status)
        self.assertIn("Extra 3/3",status)
        self.assertEqual(len(s.refs),12)
        self.assertEqual(s.children(self.regular),weapons)
        a = s.arrays[self.regular]
        self.assertAlmostEqual(s._unpack("f",a+20)[0],2/9)
        self.assertAlmostEqual(s._unpack("f",a+48)[0],3/9)
        for p in self.extra:
            a = s.arrays[p]
            self.assertEqual(s.memory[a:a+28],original[a:a+28])
            self.assertEqual(s.children(p)[1:],expected[1:])
            for i in range(5):
                a = s.arrays[p]+28*i
                self.assertEqual(s.memory[a+4:a+28],original[a+4:a+28])
            self.assertEqual(s.memory[p:p+0x70],original[p:p+0x70])
        s.role,s.players = "host",4
        self.assertIn("×6",self.mod.tick(self.steam))
        self.assertEqual(len(s.refs),12)
        self.assertEqual(s._unpack("f",self.regular+0x5C),(6.,))
        self.assertEqual(self.mod.stop(),gp._STOP)
        self.assertEqual(bytes(s.memory),original)

    def test_all_standard_weapon_families_keep_low_tiers_and_randomize_at_x1(self):
        s = self.s
        tables = [self.regular]
        for family in enemy._TYPES-{"all"}:
            name = enemy._WEAPON+family
            tiers = ("01_common","02_uncommon","04_rare","05_veryrare",
                     "05_veryrare_alien","06_legendary","07_legendarypluspearl")
            rows = tuple(name+"_"+tier for tier in tiers)
            tables.append(s.weighted(parent=name,children=rows))
        original = bytes(s.memory)
        self.assertIn("Armi 7/7",self.mod.start(self.steam,1,True))
        for p in tables:
            self.assertEqual(s._unpack("f",p+0x5C),(1.,))
            a = s.arrays[p]
            for i,share in enumerate((2/9,3/9,2/9)):
                self.assertAlmostEqual(s._unpack("f",a+i*28+20)[0],share)
        self.mod.stop()
        self.assertEqual(s.memory,original)

    def test_disabled_or_guest_no_branch_changes(self):
        s = self.s
        self.mod.start(self.steam,3,False)
        self.mod.stop()
        s.role = "guest"
        self.mod.start(self.steam,3,True)
        self.assertFalse(self.mod.active)
        self.assertFalse(s.refs)

    def test_mission_guard_covers_standard_bonus_and_alternative_rewards(self):
        s = self.s
        s.rewards((self.regular,self.extra[0]),(self.extra[1],))
        other = s.selector("GD_Itempools.WeaponPools.Pool_Weapons_SMG")
        before = bytes(s.memory)
        self.assertIn("Extra 1/3",self.mod.start(self.steam,3,True))
        self.assertEqual(len(s.refs),4)
        self.assertNotIn(s.arrays[other],s.refs)
        for p in [self.regular,*self.extra[:2]]:
            a = s.arrays[p]
            self.assertEqual(s.memory[a:a+140],before[a:a+140])
        self.mod.stop()
        self.assertEqual(s.memory,before)

    def test_ignore_enemy_loadouts_custom_rows_and_incomplete_bonus(self):
        s = self.s
        s.put(self.regular+0x4C,"I",2)
        s.put(s.arrays[self.extra[0]]+4,"I",self.rare)
        s.put(self.extra[1]+0x54,"I",3)
        s.put(s.arrays[self.extra[2]]+28,"I",s.children(self.extra[2])[0])
        old = bytes(s.memory)
        self.assertIn("Nessuna tabella",self.mod.start(self.steam,3,True))
        self.assertFalse(s.writes)
        self.assertFalse(s.refs)
        self.mod.stop()
        self.assertEqual(s.memory,old)

    def test_reflection_mismatch_blocks_references_without_breaking_float_filter(self):
        s = self.s
        s.shields()
        s.put(s.properties["ItmPoolDefinition"]+0x80,"I",s.mission_cls)
        self.assertIn("Blu+ 1",self.mod.start(self.steam,3,True))
        self.assertFalse(s.refs)
        self.mod.stop()

    def test_ownership_loss_and_uncertain_writes_do_not_leave_partial_changes(self):
        s = self.s
        write = s._put
        original = bytes(s.memory)
        for fault in ("guest","readback","refused"):
            s.role = "solo"
            s.refs.clear()
            def faulty(*args):
                if fault=="refused" and len(s.refs)==4 and args[1]==s.arrays[self.extra[1]]+28:
                    return False
                ok = write(*args)
                if len(s.refs)==4:
                    if fault=="guest":
                        s.role = "guest"
                    if fault=="readback":
                        raise gp.PatchError("Readback")
                return ok
            with self.subTest(fault=fault), patch.object(s,"_put",side_effect=faulty):
                self.mod.start(self.steam,3,True)
                self.assertFalse(self.mod.active)
                self.assertEqual(s.memory,original)

    def test_changed_branch_owned_by_another_mod_is_not_overwritten(self):
        s = self.s
        original = bytearray(s.memory)
        self.mod.start(self.steam,3,True)
        a = s.arrays[self.extra[0]]+28
        s.put(a,"I",self.extra[1])
        struct.pack_into("<I",original,a,self.extra[1])
        self.assertEqual(self.mod.tick(self.steam),gp._RESTART)
        self.assertFalse(self.mod.active)
        self.assertEqual(s.memory,original)

    def test_new_mission_link_stops_and_restores_bonus(self):
        s = self.s
        original = bytes(s.memory)
        self.mod.start(self.steam,1,True)
        s.rewards((self.extra[1],))
        self.mod.tick(self.steam)
        self.assertFalse(self.mod.active)
        for p in [self.regular,*self.extra]:
            a = s.arrays[p]
            self.assertEqual(s.memory[a:a+140],original[a:a+140])

    def test_foreign_edit_with_same_blue_child_prevents_rollback_of_that_row(self):
        s = self.s
        self.mod.start(self.steam,3,True)
        address = s.arrays[self.extra[0]]+28
        s.put(address+8,"f",.5)
        foreign = bytes(s.memory[address:address+28])
        self.assertEqual(self.mod.tick(self.steam),gp._RESTART)
        self.assertEqual(s.memory[address:address+28],foreign)
        self.assertFalse(self.mod.active)
