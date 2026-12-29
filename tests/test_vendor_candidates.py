"""Synthetic BL2 index and loot lifetime. No process or game access."""
import unittest
from unittest.mock import patch

from test_gear_pools import Fixture, PatchError, gp
import engine


class VendorCandidates(unittest.TestCase):
    def setUp(self):
        s = self.s = Fixture()
        self.cls = s.make("WillowVendingMachine","Class")
        self.package = s.make("Cove_P","Package")
        self.level = s.make("PersistentLevel","Level",s.make("TheWorld","World",self.package))
        self.world = s.make("WorldInfo","WorldInfo",self.level)
        s.count += 4
        s.actor = (1,2,self.world)
        s.put(self.world+0x420,"I",self.level)
        self.first = self.machine(6)
        self.expected = ((self.first,"Cove_P.TheWorld:PersistentLevel.WillowVendingMachine_6"),)

    def machine(self,number):
        s = self.s
        obj = s.make("WillowVendingMachine","WillowVendingMachine",self.level)
        s.put(obj+0x30,"II",number+1,self.cls)
        s.put(obj+0xE0,"I",self.world)
        return obj

    def hints(self):
        return gp._vendor_candidates(self.s,self.world,self.level)

    def test_requires_guard_index_and_never_rescans(self):
        s = self.s
        with patch.object(gp.objects,"_individual",wraps=gp.objects._individual) as scan:
            self.assertEqual(self.hints(),())
            scan.assert_not_called()
            gp.mission_loot.Guard.scan(s,self.world)
            self.assertEqual(self.hints(),self.expected)
            self.assertEqual(scan.call_count,1)
            del s._bl2_rows
            self.assertEqual(self.hints(),())
            self.assertEqual(scan.call_count,1)
        self.assertFalse(s.writes)

    def test_stale_deleted_foreign_and_duplicate_rows_are_not_hints(self):
        s = self.s
        self.machine(6)
        s.put(self.machine(7)+0xE0,"I",self.world+4)
        s.put(self.machine(8)+0x28,"I",self.package)
        s.put(self.machine(9)+0xB8,"I",0x10)
        s.names[self.machine(10)] = "Default__WillowVendingMachine"
        s.names[self.machine(11)] = "AnotherObject"
        stale = self.machine(12)
        gp.mission_loot.Guard.scan(s,self.world)
        s.put(stale+0x34,"I",s.cls)
        self.assertEqual(self.hints(),self.expected)
        s.names[self.package] = "Loader"
        self.assertEqual(self.hints(),())
        s.names[self.package] = "Cove_P"
        s.put(self.world+0x418,"I",self.level)
        self.assertEqual(self.hints(),())

    def test_maximum_64_unique_candidates(self):
        for number in range(7,80):
            self.machine(number)
        gp.mission_loot.Guard.scan(self.s,self.world)
        rows = self.hints()
        self.assertEqual(len(rows),64)
        self.assertEqual(rows[:1],self.expected)
        self.assertTrue(rows[-1][1].endswith("_69"))

    def prepare(self):
        s = self.s
        s.selector()
        self.steam = {"pid":s.pid,"build":"9218157","status":"running","folder":"fixture"}
        self.enterContext(patch.object(gp.live,"_session",side_effect=s.session))
        self.enterContext(patch.object(gp.live,"authority",side_effect=Fixture.authority))
        self.enterContext(patch.object(gp.live,"party_size",side_effect=Fixture.party_size))
        self.enterContext(patch.object(gp,"_process",side_effect=lambda session:session.owner))
        self.enterContext(patch.object(gp.steam_bl2,"_process_id",return_value=s.pid))
        c = self.core = engine.Engine(remember_farm=False)
        c._farm_session,c._zone,c._choice = (s.pid,"fixture",s.actor),(self.level,),engine.FarmSettings()
        return c._mods["loot"]

    def test_hints_survive_polls_only_for_this_verified_run(self):
        mod = self.prepare()
        c = self.core
        self.assertEqual(c.vendor_candidates,())
        with patch.object(gp,"_vendor_candidates",wraps=gp._vendor_candidates) as index:
            mod.start(self.steam,2,True)
            self.assertEqual(c.vendor_candidates,self.expected)
            mod.tick(self.steam)
            self.assertEqual(c.vendor_candidates,self.expected)
            self.assertEqual(index.call_count,1)
        self.assertEqual(len(c.vendor_rules),4)
        for key,value in (("_zone",(self.level+4,)),("_load_until",2.),("_farm_session",None),
                          ("_choice",engine.FarmSettings(randomize=False))):
            with self.subTest(key=key),patch.object(c,key,value):
                self.assertEqual(c.vendor_candidates,())
        mod.stop()
        self.assertEqual(mod._vendor_candidates,())
        self.assertEqual(c.vendor_candidates,())

    def test_level_change_discards_hints_even_if_loot_can_continue(self):
        mod = self.prepare()
        mod.start(self.steam,2,True)
        self.assertEqual(self.core.vendor_candidates,self.expected)
        next_level = self.s.make("PersistentLevel","Level")
        self.s.put(self.world+0x420,"I",next_level)
        self.core._zone = (next_level,)
        with patch.object(gp,"_vendor_candidates",side_effect=AssertionError("unexpected search")):
            mod.tick(self.steam)
        self.assertTrue(mod.active)
        self.assertIsNotNone(self.core.vendor_rules)
        self.assertEqual(self.core.vendor_candidates,())
        mod.stop()

    def test_unreadable_path_is_optional_and_failed_start_does_not_publish(self):
        mod = self.prepare()
        read = gp.objects.path
        def path(session,ptr):
            if ptr==self.first:
                raise PatchError("unreadable")
            return read(session,ptr)
        with patch.object(gp.objects,"path",side_effect=path):
            mod.start(self.steam,2,True)
            self.assertTrue(mod.active)
            self.assertEqual(self.core.vendor_candidates,())
            mod.stop()
        with patch.object(mod,"_report",side_effect=PatchError("failed verification")):
            mod.start(self.steam,2,True)
        self.assertFalse(mod.active)
        self.assertEqual(mod._vendor_candidates,())
