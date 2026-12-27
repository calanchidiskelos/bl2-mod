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
        with patch.object(s,"_object",wraps=s._object) as lookup, patch.object(
                s,"_read",side_effect=AssertionError("unexpected batched read")):
            self.again()
            self.assertEqual(lookup.call_count,s.count)
            list(gp.objects.instances(s,"ItemPoolDefinition"))

    def test_clustered_discovery_reads_only_short_spans_and_keeps_original_order(self):
        s = self.s
        targets = [s.item_pool("A.B.Pool"+str(i)) for i in range(12)]
        gp.objects.classes(s)
        fields = {s._object(i)+0x34 for i in range(s.count)}
        with patch.object(s,"_read",wraps=s._read) as read, patch.object(s,"_uint",wraps=s._uint) as scalar:
            self.assertEqual(list(gp.objects.instances(s,"ItemPoolDefinition")),targets)
        self.assertGreater(read.call_count,0)
        self.assertLess(read.call_count+scalar.call_count,s.count)
        for call in read.call_args_list:
            addr,size = call.args
            self.assertIn(addr,fields)
            self.assertIn(addr+size-4,fields)
            self.assertEqual(addr//1024,(addr+size-1)//1024)
            self.assertLessEqual(size,1024)

    def test_sparse_scan_stays_scalar_including_holes_and_partial_last_block(self):
        s = self.s
        objects = tuple((0x10000+0x1000*i if i%5 else 0) for i in range(2063))
        rows = {s.cls:[]}
        with patch.object(s,"_read",side_effect=AssertionError("sparse")), patch.object(
                s,"_uint",return_value=s.cls) as scalar:
            gp.objects._scan_local(s,objects,rows)
        self.assertEqual(rows[s.cls],[(i,obj) for i,obj in enumerate(objects) if obj])
        self.assertEqual(scalar.call_count,len(rows[s.cls]))

    def test_at_least_eight_close_pairs_select_the_local_batch_path(self):
        sample = [0x10000+i*0x1000 for i in range(33)]
        for i in range(1,15,2):
            sample[i] = sample[i-1]+0x80
        self.assertFalse(gp.objects._clustered(sample))
        sample[15] = sample[14]+0x80
        self.assertTrue(gp.objects._clustered(sample))

    def test_failed_span_retries_individual_fields_without_losing_valid_neighbors(self):
        s = self.s
        targets = [s.item_pool("A.B.Pool"+str(i)) for i in range(6)]
        gp.objects.classes(s)
        uint = s._uint
        def fail_one(addr):
            if addr==targets[2]+0x34:
                raise gp.objects.PatchError("gone")
            return uint(addr)
        with patch.object(s,"_read",side_effect=gp.objects.PatchError("changed")) as read, patch.object(
                s,"_uint",side_effect=fail_one):
            self.assertEqual(list(gp.objects.instances(s,"ItemPoolDefinition")),targets[:2]+targets[3:])
        self.assertGreater(read.call_count,0)

    def test_revalidate_each_live_result_after_discovery(self):
        s = self.s
        targets = [s.item_pool("A.B.Pool"+str(i)) for i in range(6)]
        scan = gp.objects.instances(s,"ItemPoolDefinition")
        self.assertEqual(next(scan),targets[0])
        s.put(s.objects+4*s._uint(targets[1]+0x20),"I",0)
        s.put(targets[2]+0x20,"I",s.count)
        s.put(targets[3]+0x34,"I",0)
        s.names[targets[4]] = "Default__Pool"
        self.assertEqual(list(scan),[targets[5]])

    def test_den_blocks_are_local_read_only_and_never_pollute_the_complete_snapshot(self):
        s = self.s
        kind = "PopulationOpportunityDen"
        cls = s.make(kind,"Class")
        first = s.count
        dens = [s.make("Den"+str(i),kind) for i in range(8)]
        for den in dens:
            s.put(den+0x34,"I",cls)
        s._put = None
        page = gp.objects.instances(s,kind,window=(first+2,first+7))
        self.assertEqual(next(page),dens[2])
        s.put(s.objects+4*(first+3),"I",0)
        s.put(dens[4]+0x20,"I",0)
        s.names[dens[5]] = "Default__Den"
        self.assertEqual(list(page),[dens[6]])
        self.assertFalse(hasattr(s,"_bl2_rows"))
        self.assertEqual(list(gp.objects.instances(s,kind)),[*dens[:3],*dens[6:]])
        self.assertEqual(list(gp.objects.instances(s,kind,window=(first,first+2))),dens[:2])
        for window in ((-1,10),(first,first),(first,s.count+1),(True,5)):
            with self.assertRaises(gp.PatchError):
                list(gp.objects.instances(s,kind,window=window))
        with self.assertRaises(gp.PatchError):
            list(gp.objects.instances(s,"ItemPoolDefinition",window=(0,2)))
        s._put = object()
        with self.assertRaises(gp.PatchError):
            list(gp.objects.instances(s,kind,window=(0,2)))
        del s._class_hints
        s._put = None
        with self.assertRaises(gp.PatchError):
            list(gp.objects.instances(s,kind,window=(0,2)))

    def test_unsorted_dense_tables_and_multiple_kinds_match_individual_reads(self):
        s = self.s
        entries = tuple(s._object(i) for i in reversed(range(s.count)))
        for i,obj in enumerate(entries):
            s.put(obj+0x34,"I",i%4)
        expected = {1:[],2:[]}
        actual = {1:[],2:[]}
        gp.objects._individual(s,entries,0,expected)
        gp.objects._scan_local(s,entries,actual)
        self.assertEqual(actual,expected)
