"""Synthetic UE3 objects, no Steam or BL2 access."""
from contextlib import contextmanager
from pathlib import Path
import struct
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
import drop_chance as dc
from deathtrap import PatchError


class Fixture:
    pid, objects, chain, rows = 54, 0x2000, 0x30000, 0x31000
    bases = [0x31000 + 28*i for i in range(4)]

    def __init__(self):
        self.memory = bytearray(0x40000)
        self.count, self.names, self.types = 0, {}, {}
        self.writes, self.writable, self.fail_at, self.unconfirmed = [], False, None, False
        self.owner, self.actor, self.role = (self.pid, 23, 100, 0, 908), (1, 2, 3), "solo"
        self.cls = self.make("AttributeDefinition", "Class")
        self.package = self.make("DropWeights", "Package", self.make("GD_Itempools", "Package"))
        self.att = self.attribute()
        cls = self.make("ConditionalAttributeValueResolver", "Class", self.make("GearboxFramework", "Package"))
        self.r = self.make("Resolver", "ConditionalAttributeValueResolver", self.att)
        self.put(self.r+0x34, "I", cls)
        self.put(self.att+0x3C, "I", 1)
        self.put(self.att+0x50, "III", self.chain, 1, 4)
        self.put(self.chain, "I", self.r)
        self.put(self.r+0x3C, "IIII", 1, self.rows, 4, 4)
        self.put(self.r+0x4C, "fIIf", 0., 0, 0, 1.)
        for i, value in enumerate((.085, .07, .06, .05)):
            self.put(self.bases[i], "fIIfIII", value, 0, 0, 1., 0x32000+16*i, 1, 1)
        group = self.make("ConditionalInitializationExpressions", "ScriptStruct")
        row = self.make("ConditionalValueExpression", "ScriptStruct")
        init = self.make("AttributeInitializationData", "ScriptStruct")
        self.inner = self.make("Member", "StructProperty")
        self.put(self.inner+0x44, "I", 28)
        self.put(self.inner+0x80, "I", row)
        self.field(cls, "ValueExpressions", "StructProperty", 0x3C, 32, group)
        self.field(group, "Values", "ArrayProperty", 4, 12, self.inner)
        self.field(row, "Value", "StructProperty", 0, 16, init)
        self.field(row, "Expressions", "ArrayProperty", 16, 12)
        self.base_prop = self.field(init, "BaseValueConstant", "FloatProperty", 0, 4)

    def put(self, address, fmt, *values):
        struct.pack_into("<"+fmt, self.memory, address, *values)

    def attribute(self):
        obj = self.make("DropODDS_GunsAndGear", "AttributeDefinition", self.package)
        self.put(obj+0x34, "I", self.cls)
        return obj

    def make(self, name, kind, outer=0):
        obj = 0x10000 + self.count*0x100
        self.names[obj], self.types[obj] = name, kind
        self.put(self.objects + self.count*4, "I", obj)
        self.put(obj+0x20, "I", self.count)
        self.put(obj+0x28, "I", outer)
        self.count += 1
        return obj

    def field(self, owner, name, kind, offset, size, target=0):
        member = self.make(name, kind, owner)
        self.put(member+0x3C, "I", self._uint(owner+0x4C))
        self.put(owner+0x4C, "I", member)
        self.put(member+0x44, "I", size)
        self.put(member+0x60, "I", offset)
        self.put(member+0x80, "I", target)
        return member

    def _uint(self, address):
        return self._unpack("I", address)[0]

    def _unpack(self, fmt, address):
        return struct.unpack_from("<"+fmt, self.memory, address)

    def _object(self, index):
        return self._uint(self.objects + 4*index)

    def _name(self, obj):
        return self.names[obj]

    def _class(self, obj):
        return self.types[obj]

    def authority(self):
        if self.role not in ("solo", "host"):
            raise PatchError("Partita da ospite.")
        return self.actor

    def _float_change(self, address, before, after):
        assert self.writable and address in self.bases and self._unpack("f", address) == (before,)
        if address == self.fail_at and not self.unconfirmed:
            raise PatchError("Scrittura rifiutata.")
        self.writes.append(address)
        self.put(address, "f", after)
        if address == self.fail_at:
            self.fail_at = None
            raise dc.live._FloatUnconfirmed("Verifica fallita.")

    @contextmanager
    def session(self, folder, change=False):
        assert folder == "fixture" and not self.writable
        self.writable = change
        try:
            yield self
        finally:
            self.writable = False


class DropChanceTests(unittest.TestCase):
    def setUp(self):
        self.s = Fixture()
        self.mod = dc.DropChance()
        self.steam = {"pid":54, "build":"9218157", "status":"running", "folder":"fixture"}
        self.enterContext(patch.object(dc.live, "_session", side_effect=self.s.session))
        self.enterContext(patch.object(dc.live, "authority", side_effect=Fixture.authority))
        self.enterContext(patch.object(dc, "_process", side_effect=lambda s: s.owner))
        self.pid = self.enterContext(patch.object(dc.steam_bl2, "_process_id", return_value=self.s.pid))
        self.original = bytes(self.s.memory)

    def test_plan_and_idle_do_not_write(self):
        self.mod.tick(self.steam)
        self.mod.stop()
        self.assertEqual([c.address for c in dc.plan(self.s)], self.s.bases)
        self.assertEqual(self.original, self.s.memory)
        self.assertFalse(self.mod.active or self.s.writes)

    def test_only_bases_change_and_restore_in_reverse(self):
        expected = bytearray(self.original)
        for address in self.s.bases:
            struct.pack_into("<f", expected, address, .15)
        for action in (self.mod.start, self.mod.start, self.mod.tick):
            self.assertEqual(action(self.steam), "Equipaggiamento standard al 15%")
            self.assertTrue(self.mod.active)
            self.assertEqual(self.s.memory, expected)
        self.mod.stop()
        self.mod.stop()
        self.assertEqual(self.s.writes, self.s.bases + self.s.bases[::-1])
        self.assertFalse(self.mod.active)
        self.assertEqual(self.s.memory, self.original)

    def test_requires_verified_local_authority(self):
        for invalid in ({"build":"9"}, {"pid":55}, {"status":"closed"}, {"folder":None}):
            self.mod.start(self.steam | invalid)
        self.s.role = "guest"
        self.mod.start(self.steam)
        self.assertFalse(self.mod.active or self.s.writes)

    def test_refuse_duplicate_definition(self):
        self.s.attribute()
        self.mod.start(self.steam)
        self.assertFalse(self.mod.active or self.s.writes)

    def test_refuse_modified_layout_or_foreign_values(self):
        s = self.s
        for address, fmt, value in (
                (s.att+0x30, "I", 1), (s.att+0x3C, "I", 0), (s.att+0x54, "I", 2),
                (s.r+0x28, "I", s.cls), (s.r+0x3C, "I", 0), (s.r+0x44, "I", 3),
                (s.r+0x48, "I", 2), (s.r+0x4C, "f", 1.), (s.inner+0x44, "I", 32),
                (s.base_prop+0x60, "I", 4), (s.rows+4, "I", s.att), (s.rows+8, "I", s.r),
                (s.rows+12, "f", 2.), (s.rows+20, "I", 0), (s.bases[2], "f", .060001),
                (s.bases[-1], "f", float("nan"))):
            with self.subTest(address=hex(address)):
                s.memory[:] = self.original
                s.put(address, fmt, value)
                self.mod.start(self.steam)
                self.assertFalse(self.mod.active or s.writes)

    def test_partial_and_unconfirmed_writes_rolled_back(self):
        for unconfirmed, count in ((False,2), (True,3)):
            self.s.fail_at = self.s.bases[2]
            self.s.unconfirmed = unconfirmed
            self.mod.start(self.steam)
            changed = self.s.bases[:count]
            self.assertEqual(self.s.writes, changed+changed[::-1])
            self.assertFalse(self.mod.active)
            self.assertEqual(self.s.memory, self.original)
            self.s.writes.clear()

    def test_host_loses_authority_during_activation(self):
        self.s.role = "host"
        write = self.s._float_change

        def lose_host(*args):
            write(*args)
            self.s.role = "guest"

        with patch.object(self.s, "_float_change", side_effect=lose_host):
            self.mod.start(self.steam)
        self.assertFalse(self.mod.active)
        self.assertEqual(self.s.writes, self.s.bases[:1]*2)
        self.assertEqual(self.s.memory, self.original)

    def test_host_becomes_guest_restores(self):
        self.s.role = "host"
        self.mod.start(self.steam)
        self.mod.tick(self.steam)
        self.assertTrue(self.mod.active)
        self.s.role = "guest"
        self.mod.tick(self.steam)
        self.assertFalse(self.mod.active)
        self.assertEqual(self.s.memory, self.original)

    def test_preserve_foreign_row_but_restore_the_rest(self):
        self.mod.start(self.steam)
        self.s.put(self.s.bases[1], "f", .3)
        self.assertIn("incompleto", self.mod.tick(self.steam))
        expected = bytearray(self.original)
        struct.pack_into("<f", expected, self.s.bases[1], .3)
        self.assertFalse(self.mod.active)
        self.assertEqual(self.s.memory, expected)

    def test_stale_relocation_is_not_overwritten(self):
        self.mod.start(self.steam)
        self.s.put(self.s.r+0x40, "I", self.s.rows+0x400)
        self.assertIn("incompleto", self.mod.stop())
        self.assertEqual(self.s.writes, self.s.bases)

    def test_no_rollback_into_reused_pid(self):
        self.mod.start(self.steam)
        self.s.owner = self.s.owner[:-1]+(909,)
        self.mod.tick(self.steam)
        self.assertFalse(self.mod.active)
        self.assertEqual(self.s.writes, self.s.bases)

    def test_new_process_stays_inactive_until_manual_start(self):
        self.mod.start(self.steam)
        self.pid.return_value = 55
        self.mod.tick(self.steam | {"pid":55})
        self.assertFalse(self.mod.active)
        self.assertEqual(self.s.writes, self.s.bases)
