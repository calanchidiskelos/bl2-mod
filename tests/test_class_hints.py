"""Verify the read-only, in-process class lookup optimization without running BL2."""
import unittest
from unittest.mock import patch

from test_gear_pools import Fixture, gp


class ClassHintTests(unittest.TestCase):
    def setUp(self):
        s = self.s = Fixture()
        self.memory = s.memory
        s._read = lambda addr,n:bytes(self.memory[addr:addr+n])
        for _ in range(150):
            s.make("Unrelated","Object")
        s._class_hints = {}

    def again(self):
        del self.s._bl2_types
        return gp.objects.classes(self.s)

    def test_subsequent_handle_rechecks_only_verified_classes(self):
        s = self.s
        expected = gp.objects.classes(s)
        self.assertIn("ItemPoolDefinition",expected)
        self.assertIn("MissionDefinition",expected)
        with patch.object(s,"_object",wraps=s._object) as lookup:
            self.assertEqual(self.again(),expected)
            self.assertEqual(lookup.call_count,len(expected))
        # A caller cannot poison the hints by modifying its own dictionary.
        expected.clear()
        self.assertEqual(self.again()["ItemPoolDefinition"],s.cls)

    def test_slot_replaced_or_new_class_changes_prefix_and_forces_discovery(self):
        s = self.s
        gp.objects.classes(s)
        new = s.make("WillowGlobals","Class")
        self.assertEqual(self.again()["WillowGlobals"],new)
        s.put(s.objects+4*s._uint(new+0x20),"I",0)
        self.assertNotIn("WillowGlobals",self.again())

    def test_recycled_index_name_or_type_never_authorizes_a_stale_class(self):
        s = self.s
        gp.objects.classes(s)
        for field in (s.names,s.types):
            with patch.dict(field,{s.cls:"Other"}):
                self.assertNotIn("ItemPoolDefinition",self.again())
            s._class_hints.clear()
            self.assertIn("ItemPoolDefinition",self.again())
        s.put(s.cls+0x20,"I",s.count)
        self.assertNotIn("ItemPoolDefinition",self.again())

    def test_no_opt_in_still_scans_every_slot_and_never_uses_hints(self):
        s = self.s
        gp.objects.classes(s)
        del s._class_hints
        with patch.object(s,"_object",wraps=s._object) as lookup:
            self.again()
            self.assertEqual(lookup.call_count,s.count)
