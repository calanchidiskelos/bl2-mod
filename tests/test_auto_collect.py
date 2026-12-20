"""Verify BL2 pickup-on-contact against synthetic definitions and flags only."""
from contextlib import contextmanager
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
import auto_collect as mod
from deathtrap import PatchError


_BASE, _KIND, _ACTOR = 0x10000, 0x11000, 0x12000
_STICK, _BAR, _MONEY, _MISSION, _GUN = 0x13000, 0x14000, 0x15000, 0x16000, 0x17000


class Fixture:
    pid = 123
    identity = (123, 1)

    def __init__(self):
        self.identity = Fixture.identity
        self.players = (11, 12, 13)
        self.handle = object()
        self.objects = 0x20000
        self.entries = [_BASE, _KIND, _ACTOR, _STICK, _BAR, _MONEY, _MISSION, _GUN]
        self.count = len(self.entries)
        self.addresses = {}
        self.classes = {_BASE:"Class", _KIND:"Class", _ACTOR:"Class"}
        self.names = {_BASE:mod._BASE, _KIND:mod._ITEM, _ACTOR:mod._ACTOR,
                      _STICK:"GD_Currency.A_Item.EridiumStick", _BAR:"GD_Currency.A_Item.EridiumBar",
                      _MONEY:"GD_Currency.A_Item.Currency", _MISSION:"GD_Currency.A_Item.EridiumStick_Mission",
                      _GUN:"GD_Weap_Pistol.A_Weapons.Pistol_Vladof"}
        self.flags = {_STICK+64:0xA8, _BAR+64:0x02, _MONEY+64:0x81, _MISSION+64:0, _GUN+64:0}
        self.writes = []
        self.reject = None
        self.change = False
        self.role = "solo"
        for i, obj in enumerate(self.entries):
            self.addresses[obj + 0x20] = i
            self.addresses[obj + 0x34] = _KIND if obj >= _STICK else 0
            self.addresses[obj + 0x3C] = _ACTOR
        self.addresses[_BASE + 0x4C] = 0x30000
        for i, (name, offset, mask) in enumerate((
                ("InventoryClass", 0x3C, 0), ("bAutomaticallyPickup", 0x40, 1),
                ("bPickupInBulk", 0x40, 2), ("bDisallowAIFromGrabbingPickup", 0x40, 4),
                ("PlayerDroppability", 0x44, 0))):
            field = 0x30000 + 0x100*i
            self.names[field] = name
            self.classes[field] = "BoolProperty" if mask else "Other"
            self.addresses[field + 0x3C] = field + 0x100 if i < 4 else 0
            self.addresses[field + 0x28] = _BASE
            self.addresses[field + 0x5C] = offset
            self.addresses[field + 0x80] = mask

    def _name(self, obj):
        return self.names[obj].split(".")[-1]

    def _class(self, obj):
        return self.classes.get(obj, "UsableItemDefinition")

    def _path(self, obj):
        return self.names[obj]

    def _unpack(self, fmt, address):
        assert address == self.objects and fmt == f"{self.count}I"
        return tuple(self.entries)

    def _object(self, index):
        return self.entries[index]

    def _uint(self, address):
        return self.addresses.get(address, 0)

    def _read(self, address, size):
        assert size == 1
        return bytes([self.flags[address]])

    def _put(self, handle, address, packed, size, written):
        assert self.change and handle is self.handle and len(packed) == size == 1
        assert address in (_STICK + 64, _BAR + 64, _MONEY + 64)
        if self.reject == address:
            return False
        self.writes.append((address, packed[0]))
        self.flags[address] = packed[0]
        written._obj.value = 1
        return True

    def authority(self):
        if self.role not in ("solo", "host"):
            raise PatchError("Partita da ospite.")
        return self.players

    @contextmanager
    def session(self, folder, change=False):
        assert folder == "fixture" and not self.change
        self.change = change
        try:
            yield self
        finally:
            self.change = False


class ContactTests(unittest.TestCase):
    def setUp(self):
        self.s = Fixture()
        self.steam = {"pid":123, "folder":"fixture", "status":"running", "build":"9218157"}
        self.enterContext(patch.object(mod.live, "_session", side_effect=self.s.session))
        self.enterContext(patch.object(mod.live, "authority", side_effect=Fixture.authority))
        self.enterContext(patch.object(mod, "_process", side_effect=lambda s:s.identity))
        self.pid = self.enterContext(patch.object(mod.steam_bl2, "_process_id", return_value=self.s.pid))
        self.mod = mod.AutoCollect()

    def test_roundtrip_and_preserve_unrelated_bits(self):
        original = dict(self.s.flags)
        self.assertIn("eridio incluso", self.mod.start(self.steam))
        self.assertTrue(self.mod.active)
        self.assertEqual(self.s.writes, [(_STICK+64,0xA9), (_BAR+64,3)])
        self.mod.start(self.steam)
        self.mod.tick(self.steam)
        self.assertEqual(len(self.s.writes), 2)
        self.s.flags[_STICK+64] |= 0x10
        original[_STICK+64] |= 0x10
        self.mod.stop()
        self.assertFalse(self.mod.active)
        self.assertEqual(self.s.flags, original)
        self.assertEqual(len(self.s.writes),4)
        self.mod.stop()
        self.mod.tick(self.steam)
        self.assertEqual(len(self.s.writes),4)

    def test_refuse_wrong_build_pid_or_guest(self):
        for kw in (dict(build="other"), dict(status="updating"), dict(pid=None), dict(pid=999)):
            self.mod.start(dict(self.steam, **kw))
            self.assertFalse(self.mod.active)
        self.s.role = "guest"
        self.mod.start(self.steam)
        self.assertFalse(self.mod.active)
        self.assertFalse(self.s.writes)

    def test_skip_numbered_duplicates_and_leave_native_defaults(self):
        self.s.names[_MISSION] = self.s.names[_STICK]
        self.s.addresses[_MISSION + 0x30] = 2
        self.s.flags[_STICK + 64] |= 1
        self.s.flags[_BAR + 64] |= 1
        self.assertIn("già attiva", self.mod.start(self.steam))
        self.mod.stop()
        self.assertFalse(self.s.writes)

    def test_refuse_field_mask_offset_and_wrong_inventory_class(self):
        for address, invalid in ((0x30180,2), (0x3015C,68), (_STICK+60,_KIND)):
            with self.subTest(address=address), patch.dict(self.s.addresses, {address:invalid}):
                self.mod.start(self.steam)
                self.assertFalse(self.mod.active)
                self.assertFalse(self.s.writes)

    def test_partial_failure_rolls_back(self):
        original = dict(self.s.flags)
        self.s.reject = _BAR + 64
        self.mod.start(self.steam)
        self.assertFalse(self.mod.active)
        self.assertEqual(self.s.flags, original)
        self.assertEqual(len(self.s.writes), 2)

    def test_host_loses_authority_during_activation(self):
        original = dict(self.s.flags)
        self.s.role = "host"
        put = self.s._put

        def lose_host(*args):
            result = put(*args)
            self.s.role = "guest"
            return result

        with patch.object(self.s, "_put", side_effect=lose_host):
            self.mod.start(self.steam)
        self.assertFalse(self.mod.active)
        self.assertEqual(self.s.writes, [(_STICK+64,0xA9), (_STICK+64,0xA8)])
        self.assertEqual(self.s.flags, original)

    def test_host_keeps_flags_until_authority_or_world_changes(self):
        original = dict(self.s.flags)
        self.mod.start(self.steam)
        self.s.role = "host"
        self.assertIn("ospiti non verificato", self.mod.tick(self.steam))
        self.assertTrue(self.mod.active)
        self.s.role = "guest"
        self.mod.tick(self.steam)
        self.assertFalse(self.mod.active)
        self.assertEqual(self.s.flags, original)
        self.s.role = "host"
        self.mod.start(self.steam)
        self.assertTrue(self.mod.active)
        self.s.players = (11, 12, 14)
        self.mod.tick(self.steam)
        self.assertFalse(self.mod.active)
        self.assertEqual(self.s.flags, original)

    def test_no_write_to_reused_process_or_finished_game(self):
        self.mod.start(self.steam)
        self.s.identity = (123, 2)
        self.mod.tick(self.steam)
        self.assertFalse(self.mod.active)
        self.assertEqual(len(self.s.writes), 2)
        self.s.flags[_STICK+64] &= ~1
        self.mod.start(self.steam)
        self.pid.return_value = None
        self.mod.tick(dict(self.steam, pid=None))
        self.assertFalse(self.mod.active)
        self.assertEqual(len(self.s.writes), 3)

    def test_wrong_object_on_stop_is_untouched(self):
        self.mod.start(self.steam)
        self.s.entries[3] = _GUN
        self.assertIn("non confermato", self.mod.stop())
        self.assertEqual(self.s.writes[-1], (_BAR + 64, 2))
        self.assertEqual(len(self.s.writes), 3)

    def test_never_reassert_after_external_change(self):
        self.mod.start(self.steam)
        self.s.flags[_BAR+64] &= ~1
        self.mod.tick(self.steam)
        self.assertFalse(self.mod.active)
        self.assertEqual(self.s.writes[-1], (_STICK+64, 0xA8))
        self.assertEqual(len(self.s.writes), 3)
