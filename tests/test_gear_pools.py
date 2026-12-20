"""BL2 selector fixtures. Tests use synthetic tables and never open a game."""
from contextlib import contextmanager
from pathlib import Path
import struct
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
import gear_pools as gp
from deathtrap import PatchError


_WEAPONS = "GD_Itempools.WeaponPools.Pool_Weapons_All"
_PISTOLS = "GD_Itempools.WeaponPools.Pool_Weapons_Pistols"
_SMG = "GD_Itempools.WeaponPools.Pool_Weapons_SMG"
_CHEST = "GD_Itempools.Treasure_ChestPools.Pool_WeaponChest_Weapons_Pistols"
_EPIC = "GD_Itempools.Treasure_ChestPools.Pool_EpicChest_Weapons_Pistols"
_LOCKER = "GD_Itempools.LootablePools.Pool_Locker_Items"
_MIXED = _LOCKER+"_SMGsAndPistols"
_SHIELDS = "GD_Itempools.ShieldPools.Pool_Shields_All"
_RELICS = "GD_Itempools.ArtifactPools.Pool_Artifacts"
_PEARL = "GD_Gladiolus_Itempools.WeaponPools.Pool_Weapons_All_07_LegendaryPlusPearl"
_NORMAL = (_WEAPONS+"_01_Common", _WEAPONS+"_02_Uncommon", _WEAPONS+"_04_Rare",
           _WEAPONS+"_05_VeryRare", _WEAPONS+"_05_VeryRare_Alien", _WEAPONS+"_06_Legendary", _PEARL)
_WEIGHTS = (0.25, 1.75, 0.125, 0.0625, 0.03125, 0.015625, 0.0078125)


class Fixture:
    """Only implement the reads used by the real bl2_objects and gear_pools."""
    pid = 54
    objects = 0x2000

    def __init__(self):
        self.memory = bytearray(0x50000)
        self.names, self.types, self.properties = {}, {}, {}
        self.count, self.arrays = 0, {}
        self.writes, self.writable, self.fail_at = [], False, None
        self.owner = (self.pid, 23, 100, 0, 908)
        self.actor = (1, 2, 3)
        self.role = "solo"
        self.cls = self.make("ItemPoolDefinition", "Class")
        rows = self.field(self.cls, "BalancedItems", "ArrayProperty", 0x50, 12)
        quantity = self.field(self.cls, "Quantity", "StructProperty", 0x5C, 16)
        self.inner = self.make("Member", "StructProperty")
        self.row_type = self.make("BalancedInventoryData", "ScriptStruct")
        self.weight_type = self.make("AttributeInitializationData", "ScriptStruct")
        self.put(rows+0x80, "I", self.inner)
        self.put(self.inner+0x44, "I", 28)
        self.put(self.inner+0x80, "I", self.row_type)
        self.put(quantity+0x80, "I", self.weight_type)
        for key, offset in (("ItmPoolDefinition",0), ("InvBalanceDefinition",4),
                            ("Probability",8), ("bDropOnDeath",24)):
            self.field(self.row_type, key, "StructProperty", offset, 4)
        for key, offset in (("BaseValueConstant",0), ("BaseValueAttribute",4),
                            ("InitializationDefinition",8), ("BaseValueScaleConstant",12)):
            self.field(self.weight_type, key, "FloatProperty", offset, 4)

    def put(self, address, fmt, *values):
        struct.pack_into("<"+fmt, self.memory, address, *values)

    def make(self, name, kind, outer=0):
        obj = 0x10000 + self.count*0x100
        self.names[obj], self.types[obj] = name, kind
        self.put(self.objects + self.count*4, "I", obj)
        self.put(obj+0x20, "I", self.count)
        self.put(obj+0x28, "I", outer)
        self.count += 1
        return obj

    def field(self, owner, name, kind, offset, size):
        member = self.make(name, kind, owner)
        self.properties[name] = member
        self.put(member+0x3C,"I",self._uint(owner+0x4C))
        self.put(owner+0x4C,"I",member)
        self.put(member+0x44,"I",size)
        self.put(member+0x60,"I",offset)
        return member

    def item_pool(self, name):
        package, group, leaf = name.split(".")
        outer = self.make(group, "Package", self.make(package, "Package"))
        pointer = self.make(leaf, "ItemPoolDefinition", outer)
        self.put(pointer+0x34, "I", self.cls)
        return pointer

    def selector(self, parent=_WEAPONS, children=_NORMAL, weights=_WEIGHTS, quantity=1.):
        pointer = self.item_pool(parent)
        start = 0x30000 + len(self.arrays)*0x1000
        self.arrays[pointer] = start
        self.put(pointer+0x50, "III", start, len(children), len(children))
        self.put(pointer+0x5C, "fIIf", quantity, 0, 0, 1.)
        for i, name in enumerate(children):
            child = self.item_pool(name) if isinstance(name,str) else name
            self.put(start+i*28, "IIfIIfI", child, 0, 1., 0, 0, weights[i], 1)
        return pointer

    def containers(self):
        # Observed pistol and SMG selectors. Epic chest weights are synthetic.
        group = self.make("Weighting", "Package", self.make("GD_Balance", "Package"))
        inits = {}
        for key, name, value in ((1,"Common_RareMod",None), (2,"Uncommon",None),
                                 (4,"Rare",1.), (5,"VeryRare",0.1), (6,"Legendary",0.01)):
            init = self.make(f"Weight_{key}_{name}", "AttributeInitializationDefinition", group)
            if value is not None:
                self.put(init+0x40, "IfIIf", 1, value, 0, 0, 1.)
            inits[key] = init
        tables = {}
        tiers = ("01_Common","02_Uncommon","04_Rare","05_VeryRare","05_VeryRare_Alien")
        for name in (_WEAPONS,_PISTOLS,_SMG,_CHEST,_EPIC):
            child = _PISTOLS if name in (_CHEST,_EPIC) else name
            names = tuple(child+"_"+suffix for suffix in tiers)
            if name == _EPIC:
                tables[name] = self.selector(name,names)
                continue
            if name == _CHEST:
                base, keys, scales = 0., (2,2,4,6,6), (0.5,0.66,0.35,5.,5.)
            else:
                names += (child.replace("GD_Itempools","GD_Gladiolus_Itempools")+"_07_LegendaryPlusPearl",)
                base, keys, scales = 1., (1,2,4,5,5,6), (1.,)*6
            pool = tables[name] = self.selector(name,names,scales)
            for i, key in enumerate(keys):
                self.put(self.arrays[pool]+28*i+8,"fII",base,0,inits[key])
        for name, targets in ((_LOCKER,(_PISTOLS,)), (_MIXED,(_PISTOLS,_SMG))):
            pool = tables[name] = self.selector(name,tuple(tables[t] for t in targets))
            self.put(self.arrays[pool]+24,"I",0)
        return tables

    def weighted(self, **kwargs):
        pool = self.selector(**kwargs)
        group = self.make("Weighting", "Package", self.make("GD_Balance", "Package"))
        inits = []
        for name, value in (("4_Rare",1.), ("5_VeryRare",0.1), ("6_Legendary",0.01)):
            init = self.make("Weight_"+name, "AttributeInitializationDefinition", group)
            self.put(init+0x40, "IfIIf", 1, value, 0, 0, 1.)
            inits.append(init)
        # A purple chest row with the legendary initializer must stay purple.
        for row, index in enumerate((0,2,1,2,2), 2):
            self.put(self.arrays[pool]+28*row+8, "fII", float(row%2), 0, inits[index])
        return pool

    def _uint(self, address):
        return self._unpack("I", address)[0]

    def _unpack(self, fmt, address):
        return struct.unpack_from("<"+fmt, self.memory, address)

    def _object(self, index):
        if not 0 <= index < self.count:
            raise PatchError("Oggetto scaduto.")
        return self._uint(self.objects + index*4)

    def _name(self, obj):
        return self.names[obj]

    def _path(self, obj):
        return "WillowGame.ItemPoolDefinition" if obj == self.cls else self.names[obj]

    def _class(self, obj):
        return self.types[obj]

    def _float_change(self, address, before, after):
        assert self.writable
        assert self._unpack("f",address) == (before,)
        if address == self.fail_at:
            raise PatchError("Scrittura rifiutata.")
        self.writes.append((address, before, after))
        self.put(address, "f", after)

    def authority(self):
        if self.role not in ("solo", "host"):
            raise PatchError("Partita da ospite.")
        return self.actor

    @contextmanager
    def session(self, folder, change=False):
        assert folder == "fixture" and not self.writable
        self.writable = change
        try:
            yield self
        finally:
            self.writable = False


class GearPoolTests(unittest.TestCase):
    def setUp(self):
        self.s = Fixture()
        self.mod = gp.GearPools()
        self.steam = {"pid":54, "build":"9218157", "status":"running", "folder":"fixture"}
        self.enterContext(patch.object(gp.live, "_session", side_effect=self.s.session))
        self.enterContext(patch.object(gp.live, "authority", side_effect=Fixture.authority))
        self.enterContext(patch.object(gp, "_process", side_effect=lambda session:session.owner))
        self.pid = self.enterContext(patch.object(gp.steam_bl2, "_process_id", return_value=self.s.pid))

    def test_native_selectors_and_per_pool_coverage(self):
        for parent, child in (
                (_WEAPONS, _WEAPONS),
                ("GD_Itempools.WeaponPools.Pool_Weapons_Pistols", "GD_Itempools.WeaponPools.Pool_Weapons_Pistols"),
                ("GD_Itempools.Treasure_ChestPools.Pool_WeaponChest_Weapons_LongGuns", _WEAPONS),
                ("GD_Itempools.Treasure_ChestPools.Pool_EpicChest_Shields", _SHIELDS),
                ("GD_Itempools.ShieldPools.Pool_Shields_Standard", _SHIELDS),
                ("GD_Itempools.GrenadeModPools.Pool_GrenadeMods_All", "GD_Itempools.GrenadeModPools.Pool_GrenadeMods"),
                ("GD_Itempools.ClassModPools.Pool_ClassMod_All", "GD_Itempools.ClassModPools.Pool_ClassMod"),
                (_RELICS+"_All", _RELICS)):
            rare = "_03_Rare" if child == _RELICS else "_04_Rare"
            self.s.selector(parent, (child+"_01_Common", child+"_02_Uncommon", child+rare))
        before = bytes(self.s.memory)
        changes = gp.plan(self.s, 3, True)
        self.assertEqual(gp.coverage(changes), (8,8))
        self.assertEqual(len(changes), 24)
        self.assertEqual(self.s.memory, before)
        self.assertFalse(self.s.writes)

    def test_only_quantity_and_low_scales_change_then_exact_restore(self):
        s = self.s
        pool = s.selector()
        rows = s.arrays[pool]
        # Include source-selected weights. Keep the references and constants.
        s.put(rows+12, "II", 0x27000, 0x27010)
        s.put(rows+28*2+8, "fII", 0., 0x27020, 0)
        original = bytes(s.memory)
        expected = bytearray(original)
        for offset, value in ((pool+0x5C,3.), (rows+20,0.), (rows+48,0.)):
            struct.pack_into("<f", expected, offset, value)
        self.mod.start(self.steam,3,True)
        self.assertTrue(self.mod.active)
        self.assertEqual(s.memory,expected)
        self.mod.start(self.steam,2,False)
        self.mod.tick(self.steam)
        self.assertEqual(s.memory, expected)
        self.assertEqual(len(s.writes), 3)
        self.mod.stop()
        self.assertFalse(self.mod.active)
        self.assertEqual(s.memory, original)
        self.mod.stop()
        self.assertEqual(len(s.writes), 6)

    def test_quantity_and_filter_are_independent(self):
        pool = self.s.selector()
        rows = self.s.arrays[pool]
        self.assertEqual(gp.plan(self.s,1,False), ())
        self.mod.start(self.steam,2,False)
        self.assertEqual(self.s.writes, [(pool+0x5C,1.,2.)])
        self.mod.stop()
        self.s.writes.clear()
        self.mod.start(self.steam,1,True)
        self.assertEqual(self.s.writes, [(rows+20,0.25,0.), (rows+48,1.75,0.)])
        self.mod.stop()

    def test_existing_quantities_and_disabled_low_rows(self):
        pool = self.s.selector(quantity=2., weights=(0.,0.,1.,1.,1.,1.,1.))
        self.assertEqual(gp.plan(self.s,3,True), ())
        self.s.put(pool+0x5C, "fIIf", 1., 0x26000, 0, 1.)
        self.assertEqual(gp.plan(self.s,3,False), ())
        self.assertFalse(self.s.writes)

    def test_chest_weights_split_within_tiers_and_restore_exactly(self):
        s = self.s
        pool = s.weighted(parent="GD_Itempools.Treasure_ChestPools.Pool_WeaponChest_Weapons_LongGuns")
        rows = s.arrays[pool]
        original = bytes(s.memory)
        self.assertEqual(gp.plan(s,1,False), ())
        status = self.mod.start(self.steam,1,True)
        self.assertIn("Mix 1",status)
        self.assertEqual(self.mod.tick(self.steam),status)
        expected = bytearray(original)
        for i, weight in enumerate((0.,0.,0.50,0.175,0.175,0.075,0.075)):
            offset = rows+28*i
            init = s._uint(offset+16)
            factor = s._unpack("f",init+0x44)[0] if init else 1.
            scale = s._unpack("f",offset+20)[0]
            self.assertAlmostEqual(scale*factor,weight)
            struct.pack_into("<f",expected,offset+20,weight/factor)
        self.assertEqual(s.memory,expected)
        self.mod.stop()
        self.assertEqual(s.memory,original)

    def test_real_pistol_and_smg_routes_filter_both_colors_and_restore(self):
        s = self.s
        tables = s.containers()
        original = bytes(s.memory)
        status = self.mod.start(self.steam,3,True)
        self.assertEqual(status,"×3 · 5 tabelle · Blu+ 5 · Mix 4 · Casse e armadietti ✓")
        for name in (_WEAPONS,_PISTOLS,_SMG,_CHEST,_EPIC):
            rows = s.arrays[tables[name]]
            for i in (0,1):
                offset = rows+28*i
                self.assertEqual(s.memory[offset:offset+20],original[offset:offset+20])
                self.assertEqual(s._unpack("f",offset+20),(0.,))
        for name in (_LOCKER,_MIXED):
            ptr = tables[name]
            rows = s.arrays[ptr]
            self.assertEqual(s.memory[ptr:ptr+0x100],original[ptr:ptr+0x100])
            self.assertEqual(s.memory[rows:rows+0x1000],original[rows:rows+0x1000])
        writes = s.writes.copy()
        with patch.object(gp.objects,"instances",side_effect=AssertionError("rescan")):
            self.assertEqual(self.mod.tick(self.steam),status)
        self.assertEqual(s.writes,writes)
        self.assertEqual(self.mod.stop(),gp._STOP)
        self.assertEqual(s.memory,original)

    def test_mix_or_quantity_without_filter_cannot_confirm_containers(self):
        tables = self.s.containers()
        self.assertIn("Blu+ spento",self.mod.start(self.steam,2,False))
        self.mod.stop()
        for name in (_WEAPONS,_PISTOLS,_SMG,_CHEST,_EPIC):
            with self.subTest(name=name):
                rows = self.s.arrays[tables[name]]
                old = self.s.memory[rows:rows+56]
                for i in (0,1):
                    self.s.put(rows+28*i+20,"f",0.)
                status = self.mod.start(self.steam,3,True)
                self.assertIn("Blu+ 4 · Mix 4",status)
                self.assertIn("parziali",status)
                self.mod.stop()
                self.s.memory[rows:rows+56] = old

    def test_locker_route_drift_only_updates_status(self):
        s = self.s
        tables = s.containers()
        self.assertIn("armadietti ✓",self.mod.start(self.steam,1,True))
        writes = s.writes.copy()
        for source, row in ((_LOCKER,0), (_MIXED,0), (_MIXED,1)):
            with self.subTest(source=source,row=row):
                entry = s.arrays[tables[source]]+28*row
                child = s._uint(entry)
                s.put(entry,"I",tables[_WEAPONS])
                self.assertIn("parziali",self.mod.tick(self.steam))
                self.assertTrue(self.mod.active)
                s.put(entry,"I",child)
                self.assertIn("armadietti ✓",self.mod.tick(self.steam))
        self.assertEqual(s.writes,writes)
        self.mod.stop()

    def test_new_positive_low_row_revokes_confirmation_even_if_not_owned(self):
        s = self.s
        tables = s.containers()
        scale = s.arrays[tables[_CHEST]]+20
        s.put(scale,"f",0.)
        self.assertIn("armadietti ✓",self.mod.start(self.steam,1,True))
        s.put(scale,"f",0.5)
        self.assertIn("parziali",self.mod.tick(self.steam))
        self.mod.stop()
        self.assertEqual(s._unpack("f",scale),(0.5,))

    def test_missing_tier_renormalizes_and_never_activates_disabled_rows(self):
        pool = self.s.weighted(weights=(1.,1.,1.,0.,1.,0.,0.))
        rows = self.s.arrays[pool]
        self.s.put(pool+0x5C, "fIIf", 1., 0x26000, 0, 1.)
        original = bytes(self.s.memory)
        self.mod.start(self.steam,3,True)
        self.assertEqual({a for a,_,_ in self.s.writes}, {rows+i*28+20 for i in (0,1,2,4)})
        self.assertAlmostEqual(self.s._unpack("f",rows+2*28+20)[0],50/85)
        self.assertAlmostEqual(self.s._unpack("f",rows+4*28+20)[0]*0.1,35/85)
        self.mod.stop()
        self.assertEqual(self.s.memory,original)

    def test_one_active_tier_or_unrecognized_initializers_only_filter_low_rows(self):
        s = self.s
        pool = s.weighted()
        row = s.arrays[pool]+2*28
        init = s._uint(row+16)
        expected = [(0,0.),(1,0.)]

        def verify():
            self.assertEqual([(c.row,c.wanted) for c in gp.plan(s,1,True)],expected)

        for field, value in ((s.names,"Weight_5_Other"),(s.types,"AttributeDefinition")):
            with self.subTest(value=value), patch.dict(field,{init:value}):
                verify()
        for addr,fmt,bad in ((row+8,"f",2.),(row+12,"I",0x27000),(row+16,"I",0),
                             (init+0x40,"I",2),(init+0x44,"f",0.5),(init+0x48,"I",0x28000),
                             (init+0x4C,"I",0x29000),(init+0x50,"f",0.99)):
            with self.subTest(addr=addr):
                old = s._uint(addr)
                s.put(addr,fmt,bad)
                verify()
                s.put(addr,"I",old)
        for i in (3,4,5,6):
            s.put(s.arrays[pool]+28*i+20,"f",0.)
        verify()
        self.assertFalse(s.writes)

    def test_partial_high_tier_failure_rolls_back_original_floats(self):
        pool = self.s.weighted()
        original = bytes(self.s.memory)
        self.s.fail_at = self.s.arrays[pool]+4*28+20
        self.mod.start(self.steam,3,True)
        self.assertFalse(self.mod.active)
        self.assertEqual(len(self.s.writes),10)
        self.assertEqual(self.s.memory,original)

    def test_drifted_initializer_stops_without_touching_its_row(self):
        pool = self.s.weighted()
        row = self.s.arrays[pool]+2*28
        init = self.s._uint(row+16)
        expected = bytearray(self.s.memory)
        self.mod.start(self.steam,3,True)
        self.s.put(init+0x44,"f",2.)
        self.assertEqual(self.mod.tick(self.steam),gp._RESTART)
        self.assertFalse(self.mod.active)
        struct.pack_into("<f",expected,init+0x44,2.)
        struct.pack_into("<f",expected,row+20,0.5)
        self.assertEqual(self.s.memory,expected)

    def test_reject_bad_inputs_and_unverified_session(self):
        self.s.selector()
        for amount, blue in ((True,True),(0,True),(4,True),(1.5,False),(1,1),(3,None)):
            with self.subTest(amount=amount, blue=blue), self.assertRaises(PatchError):
                gp.plan(self.s,amount,blue)
        for change in (dict(pid=44),dict(pid=None),dict(folder=""),dict(build="unknown"),dict(status="closed")):
            self.mod.start(dict(self.steam,**change),3,True)
        self.s.role = "guest"
        self.mod.start(self.steam,3,True)
        self.assertFalse(self.s.writes or self.mod.active)

    def test_unknown_parent_never_touched(self):
        for parent in ("GD_Missions.WeaponPools.Pool_Weapons_All", _WEAPONS+"_0",
                       _WEAPONS+"_Special", "GD_Itempools.Treasure_ChestPools.Pool_GoldenChest_Items",
                       "GD_Itempools.ItemPools.Pool_Money", "GD_Itempools.WeaponPools.Pool_Weapons_All_04_Rare"):
            self.s.selector(parent)
        self.mod.start(self.steam,3,True)
        self.assertFalse(self.s.writes or self.mod.active)

    def test_unrecognized_child_disqualifies_entire_selector(self):
        for child in ("GD_Currency.A_Item.EridiumStick", _WEAPONS, _WEAPONS+"_04_Rare_0",
                      _WEAPONS+"_03_Unusual", _WEAPONS+"_Mission_04_Rare", _WEAPONS+"_Vendor_01_Common",
                      "GD_Weapons.Mission.Weap", "GD_Itempools.ItemPools.Pool_Health",
                      "GD_Gladiolus_Itempools.WeaponPools.Pool_Weapons_All_01_Common"):
            self.s.selector(children=(_NORMAL[0], _NORMAL[2], child))
        self.assertEqual(gp.plan(self.s,2,True), ())

    def test_low_only_no_enabled_blue_or_purple_rejects_whole_pool(self):
        self.s.selector(children=_NORMAL[:2])
        self.s.selector(children=(_NORMAL[0],_NORMAL[2]), weights=(1.,0.))
        self.s.selector(children=(_NORMAL[0], _NORMAL[-1]))
        pool = self.s.selector(children=(_NORMAL[0],_NORMAL[2]))
        self.s.put(self.s.arrays[pool]+28+8, "f", 0.)
        self.assertEqual(gp.plan(self.s,3,True), ())

    def test_row_validation_rejects_unknown_balances_flags_and_corrupt_weights(self):
        for offset, fmt, bad in ((0,"I",0), (4,"I",0x29800), (24,"I",0), (8,"f",float("nan")),
                                 (20,"f",float("inf")), (20,"f",-1.), (20,"f",101.)):
            pool = self.s.selector()
            self.s.put(self.s.arrays[pool]+offset,fmt,bad)
        self.mod.start(self.steam,3,True)
        self.assertFalse(self.mod.active or self.s.writes)

    def test_array_size_and_layout_checks(self):
        pool = self.s.selector()
        rows = self.s.arrays[pool]
        for pointer, size, capacity in ((rows+1,7,7), (0,7,7), (rows,1,1), (rows,7,6), (rows,7,129)):
            self.s.put(pool+0x50,"III",pointer,size,capacity)
            self.assertEqual(gp.plan(self.s,2,True), ())
        self.s.put(pool+0x50,"III",rows,7,7)
        for prop, field in ((self.s.inner,0x44), (self.s.properties["BalancedItems"],0x60),
                            (self.s.properties["Quantity"],0x60), (self.s.properties["ItmPoolDefinition"],0x60),
                            (self.s.properties["BaseValueScaleConstant"],0x60)):
            initial = self.s._uint(prop+field)
            self.s.put(prop+field,"I",initial+4)
            self.mod.start(self.steam,2,True)
            self.assertFalse(self.mod.active or self.s.writes)
            self.s.put(prop+field,"I",initial)

    def test_rollback_on_partial_application_failure(self):
        pool = self.s.selector()
        original = bytes(self.s.memory)
        self.s.fail_at = self.s.arrays[pool]+48
        self.mod.start(self.steam,3,True)
        self.assertFalse(self.mod.active)
        self.assertEqual(len(self.s.writes),4)
        self.assertEqual(self.s.memory,original)

    def test_rollback_includes_last_completed_write_if_confirmation_failed(self):
        self.s.selector()
        original = bytes(self.s.memory)
        write = self.s._float_change

        def partial(*args):
            write(*args)
            if len(self.s.writes) == 2:
                raise gp.live._FloatUnconfirmed("Verifica fallita")

        with patch.object(self.s,"_float_change",side_effect=partial):
            self.mod.start(self.steam,3,True)
        self.assertFalse(self.mod.active)
        self.assertEqual(len(self.s.writes),4)
        self.assertEqual(self.s.memory,original)

    def test_host_loses_authority_during_activation(self):
        pool = self.s.selector()
        original = bytes(self.s.memory)
        self.s.role = "host"
        write = self.s._float_change

        def lose_host(*args):
            write(*args)
            self.s.role = "guest"

        with patch.object(self.s, "_float_change", side_effect=lose_host):
            self.mod.start(self.steam,3,True)
        self.assertFalse(self.mod.active)
        self.assertEqual(self.s.writes, [(pool+0x5C,1.,3.), (pool+0x5C,3.,1.)])
        self.assertEqual(self.s.memory, original)

    def test_restore_when_player_changes_or_host_becomes_guest(self):
        self.s.selector()
        initial = bytes(self.s.memory)
        self.mod.start(self.steam,3,True)
        self.s.actor = (1,2,4)
        self.mod.tick(self.steam)
        self.assertFalse(self.mod.active)
        self.assertEqual(self.s.memory, initial)
        self.s.role = "host"
        self.mod.start(self.steam,2,True)
        self.mod.tick(self.steam)
        self.assertTrue(self.mod.active)
        self.s.role = "guest"
        self.mod.tick(self.steam)
        self.assertFalse(self.mod.active)
        self.assertEqual(self.s.memory, initial)

    def test_no_restore_in_reused_process(self):
        self.s.selector()
        self.mod.start(self.steam,2,True)
        self.s.owner += (999,)
        self.mod.tick(self.steam)
        self.assertEqual(len(self.s.writes),3)
        self.assertFalse(self.mod.active)

    def test_expired_process_requires_no_write(self):
        self.s.selector()
        self.mod.start(self.steam,2,True)
        self.pid.return_value = None
        self.mod.tick(dict(self.steam,pid=None))
        self.assertEqual(len(self.s.writes),3)
        self.assertFalse(self.mod.active)

    def test_invalidated_high_row_between_planning_and_activation(self):
        pool = self.s.selector()
        third = self.s.arrays[pool] + 2*28
        original = gp.plan

        def intervene(*args):
            changes = original(*args)
            self.s.put(third+4,"I",0x28000)
            return changes

        with patch.object(gp,"plan",side_effect=intervene):
            self.mod.start(self.steam,2,True)
        self.assertFalse(self.s.writes or self.mod.active)
        self.assertEqual(self.s._uint(third+4),0x28000)

    def test_unchanged_identity_but_blue_child_became_currency(self):
        pool = self.s.selector()
        invalid = self.s.item_pool("GD_Currency.A_Item.EridiumStick")
        row = self.s.arrays[pool]
        self.mod.start(self.steam,3,True)
        self.assertTrue(self.mod.active)
        # A non-owned high-tier row has changed while the selector still has
        # the same object index, address, array length, and unchanged low rows.
        self.s.put(row+2*28, "I", invalid)
        self.mod.tick(self.steam)
        self.assertFalse(self.mod.active)
        self.assertEqual(self.s._uint(row+2*28), invalid)
        self.assertEqual(self.s._unpack("f",row+20)[0],0.25)
        self.assertEqual(self.s._unpack("f",row+48)[0],1.75)
        self.assertEqual(self.s._unpack("f",pool+0x5C)[0],1.)

    def test_already_changed_by_another_mod_between_plan_and_start(self):
        pool = self.s.selector()
        intervened = False

        @contextmanager
        def intervene(folder, change=False):
            nonlocal intervened
            with self.s.session(folder, change) as session:
                if change and not intervened:
                    session.put(pool+0x5C,"f",3.)
                    intervened = True
                yield session

        with patch.object(gp.live, "_session", side_effect=intervene):
            self.mod.start(self.steam,3,False)
            self.mod.stop()
        self.assertEqual(self.s._unpack("f",pool+0x5C)[0],3.)
        self.assertFalse(self.s.writes)

    def test_unrelated_change_is_not_overwritten_on_stop(self):
        pool = self.s.selector()
        row = self.s.arrays[pool]
        self.mod.start(self.steam,3,True)
        self.s.put(row+20,"f",0.5)
        self.mod.tick(self.steam)
        self.assertFalse(self.mod.active)
        self.assertEqual(self.s._unpack("f",row+20)[0],0.5)
        self.assertEqual(self.s._unpack("f",row+48)[0],1.75)
        self.assertEqual(self.s._unpack("f",pool+0x5C)[0],1.)

    def test_no_restore_into_recycled_table(self):
        pool = self.s.selector()
        self.mod.start(self.steam,3,True)
        self.s.put(self.s.objects+4*self.s._uint(pool+0x20),"I",0)
        self.mod.stop()
        self.assertFalse(self.mod.active)
        self.assertEqual(len(self.s.writes),3)
