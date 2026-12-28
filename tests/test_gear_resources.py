"""Use real stock list planners with a synthetic map that needs no gear edits."""
import unittest
from unittest.mock import patch

from test_standard_ammo import Resources
import gear_pools as gp


class ResourceOnlyTests(unittest.TestCase):
    def setUp(self):
        s = self.s = Resources()
        # A custom quantity and only one upper tier. The common and uncommon
        # weapon weights are native, so the gear plan is intentionally empty.
        name = "GD_Itempools.WeaponPools.Pool_Weapons_All"
        self.weapon = s.pool(name)
        s.put(self.weapon+0x50,"IIIfIIf",0x39000,3,3,2.,0,0,1.)
        for i,tier in enumerate(("01_Common","02_Uncommon","04_Rare")):
            s.put(0x39000+28*i,"IIfIIfI",s.pool(name+"_"+tier),0,1.,0,0,1.,1)

        cls = s.make("MissionDefinition","Class")
        mission = s.make("M_Side","MissionDefinition")
        s.count += 1  # Reserve space for both reward fields.
        s.put(mission+0x34,"I",cls)
        self.reward = mission+0xFC+0x40
        self.steam = dict(pid=s.pid,folder="fixture",status="running",build="9218157")
        self.mod = gp.GearPools()
        # Resources supplies reflection for cash and ammo. Only the unrelated
        # gear/mission class layouts and live process access are substituted.
        self.enterContext(patch.object(gp,"_layout",return_value=s.pool_class))
        self.enterContext(patch.object(gp.mission_loot,"_layout"))
        self.enterContext(patch.object(gp.live,"_session",side_effect=s.session))
        self.enterContext(patch.object(gp.live,"authority",side_effect=Resources.authority))
        self.size = self.enterContext(patch.object(gp.live,"party_size",return_value=1))
        self.enterContext(patch.object(gp,"_process",return_value=s.owner))
        self.enterContext(patch.object(gp.steam_bl2,"_process_id",return_value=s.pid))
        self.cash = s.plan()
        self.ammo = gp.standard_ammo.plan(s,s.guard,self.cash)
        self.big = gp.standard_money.plan_big(s,s.guard,self.cash)
        s.bases = [c.address for c in self.cash+self.ammo]
        self.original = bytes(s.memory)

    def protect_money(self):
        self.s.put(0x3A000,"I",self.s.money)
        self.s.put(self.reward,"III",0x3A000,1,1)

    def test_native_weapon_pool_keeps_resources_and_resizes_without_gear_writes(self):
        s = self.s
        self.assertEqual(gp.plan(s,3,True),())
        self.assertEqual((len(self.cash),len(self.ammo),len(self.big)),(3,6,3))
        self.mod.start(self.steam,3,True)
        self.assertTrue(self.mod.active)
        self.assertEqual(self.mod._changed,[])
        self.assertEqual(tuple(self.mod._money),self.cash)
        self.assertEqual(tuple(self.mod._ammo),self.ammo)
        self.assertEqual(tuple(self.mod._big_cash),self.big)
        expected = s.bases+[link.address for link in self.big]
        for count in (1,2,4,3,1):
            s.role = "host" if count>1 else "solo"
            self.size.return_value = count
            self.mod.tick(self.steam)
            self.assertTrue(self.mod.active)
            self.assertEqual(self.mod._quantity,count+2)
            self.assertEqual(s.writes,expected)
        self.assertEqual(self.mod.stop(),gp._STOP)
        self.assertEqual(s.memory,self.original)

    def test_no_resource_activation_for_unrequested_guest_or_protected_lists(self):
        for quantity,blue in ((1,True),(3,False)):
            self.mod.start(self.steam,quantity,blue)
            self.assertFalse(self.mod.active)
        self.s.role = "guest"
        self.mod.start(self.steam,3,True)
        self.assertFalse(self.mod.active)
        self.s.role = "host"
        self.protect_money()
        self.mod.start(self.steam,3,True)
        self.assertFalse(self.mod.active)
        self.assertFalse(self.s.writes)

    def test_new_mission_reference_stops_only_our_edits(self):
        self.mod.start(self.steam,3,True)
        self.assertTrue(self.mod.active)
        self.protect_money()
        self.assertEqual(self.mod.tick(self.steam),gp._STOP)
        self.assertFalse(self.mod.active)
        self.assertEqual(self.s._uint(0x3A000),self.s.money)
        for change in self.cash+self.ammo:
            self.assertEqual(change.current(self.s),change.original)

    def test_unconfirmed_ammo_write_still_restores_resources(self):
        self.s.fail_at = self.ammo[2].address
        self.s.unconfirmed = True
        self.mod.start(self.steam,3,True)
        self.assertEqual(self.s.writes.count(self.ammo[2].address),2)
        self.assertFalse(self.mod.active)
        self.assertEqual(self.s.memory,self.original)

    def test_retired_source_list_never_reads_cached_cash_or_ammo_rows(self):
        s = self.s
        self.mod.start(self.steam,2,True)
        self.assertTrue(self.mod.active)
        table = self.cash[0].table
        rows = s._uint(table+0x48)
        s.put(s.objects+4*s._uint(table+0x20),"I",0)
        s.writes.clear()
        unpack = s._unpack
        def guarded(fmt,address):
            self.assertFalse(table<=address<table+0x58)
            self.assertFalse(rows<=address<rows+0x100)
            return unpack(fmt,address)
        with patch.object(s,"_unpack",side_effect=guarded):
            self.assertEqual(self.mod.stop(),gp._STOP)
        self.assertIn("scaricate da BL2 1",self.mod.restore_detail)
        self.assertEqual(len(s.writes),8)
        for change in self.cash[1:]+self.ammo[2:]:
            self.assertEqual(change.current(s),change.original)

    def test_reset_resource_list_in_new_storage_is_read_only(self):
        s = self.s
        self.mod.start(self.steam,2,True)
        self.assertTrue(self.mod.active)
        table = self.cash[0].table
        old,new = s._uint(table+0x48),0x3C000
        s.memory[new:new+256] = self.original[old:old+256]
        s.put(table+0x48,"I",new)
        s.writes.clear()
        previous = bytes(s.memory[old:old+256])
        self.assertEqual(self.mod.stop(),gp._STOP)
        self.assertEqual(s.memory[old:old+256],previous)
        self.assertEqual(s.memory[new:new+256],self.original[old:old+256])
        self.assertEqual(len(s.writes),8)

    def test_moved_source_with_edited_scales_never_receives_a_rollback(self):
        s = self.s
        self.mod.start(self.steam,2,True)
        self.assertTrue(self.mod.active)
        table = self.cash[0].table
        old,new = s._uint(table+0x48),0x3C000
        previous = bytes(s.memory[old:old+256])
        s.memory[new:new+256] = previous
        s.put(table+0x48,"I",new)
        s.writes.clear()
        self.assertEqual(self.mod.stop(),gp._RESTART)
        self.assertIn("munizioni",self.mod.restore_detail)
        self.assertEqual(s.memory[old:old+256],previous)
        self.assertEqual(s.memory[new:new+256],previous)
        self.assertEqual(len(s.writes),8)
