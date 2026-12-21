"""Exercise the read-only planner with synthetic UE3 tables."""
from dataclasses import FrozenInstanceError, replace
from types import SimpleNamespace
import unittest

from test_drop_chance import Fixture
from deathtrap import PatchError
import standard_money as money


_BASE = "GD_Itempools.AmmoAndResourcePools.Pool_"
_SKINS = "GD_Itempools.VehicleSkins.Pool_VehicleSkins_All"
_TAIL = ["Health_All","Ammo_All_NeedOnly","Ammo_All_Emergency"]
_NO_GUNS = [_SKINS,"Money_1or2","Eridium_Bar","Eridium_Stick",*_TAIL]
_PLAIN = "GD_Itempools.ListDefs.StandardEnemy"


class Tables(Fixture):
    def __init__(self):
        super().__init__()
        self.list_class = self.make("ItemPoolListDefinition","Class")
        self.pool_class = self.make("ItemPoolDefinition","Class")
        self.info = self.make("ItemPoolInfo","ScriptStruct")
        inner = self.make("Inner","StructProperty")
        self.put(inner+0x44,"I",20)
        self.put(inner+0x80,"I",self.info)
        self.field(self.list_class,"ItemPools","ArrayProperty",0x48,12,inner)
        self.field(self.info,"ItemPool","ObjectProperty",0,4,self.pool_class)
        init = self.make("AttributeInitializationData","ScriptStruct")
        self.field(self.info,"PoolProbability","StructProperty",4,16,init)
        self.scale = self.field(init,"BaseValueScaleConstant","FloatProperty",12,4)
        self.odds = self.make("DropODDS_Money","AttributeDefinition",self.package)
        self.resolver = self.make("ConstantAttributeValueResolver","ConstantAttributeValueResolver",self.odds)
        self.put(self.resolver+0x30,"I",2)
        self.put(self.resolver+0x3C,"f",.25)
        self.put(self.odds+0x50,"III",0x33000,1,1)
        self.put(0x33000,"I",self.resolver)
        self.pools = {}
        self.money = self.pool("Money_1or2")
        self.random = self.named("GD_Balance.RandomNumbers.Random_01-02_Weighted_Low",
                                 "AttributeInitializationDefinition")
        self.put(self.money+0x4C,"IIIIfIIf",4,0x34000,2,2,1.,0,self.random,1.)
        for i,(suffix,tier) in enumerate((("Little","1_Common"),("Big","2_Uncommon"))):
            grade = self.named("GD_ItemGrades.Currency.ItemGrade_Currency_Money_"+suffix,
                               "InventoryBalanceDefinition")
            weight = self.named("GD_Balance.Weighting.Weight_"+tier,"AttributeInitializationDefinition")
            self.put(0x34000+i*28,"IIfIIfI",0,grade,0.,0,weight,1.,1)
        self.tables = []
        self.add(_PLAIN+"GunsAndGear",["GD_Itempools.GeneralItemPools.Pool_GunsAndGear",*_NO_GUNS])
        self.add(_PLAIN+"HealthCashAmmoOnly",["Money_1or2","Health_All","Ammo_All_DropAlways",*_TAIL[1:]],1.)
        self.add(_PLAIN+"NoGunsOrGear",_NO_GUNS)
        self.guard = SimpleNamespace(blocked=set(),sources=())

    def named(self,path,kind):
        package,group,leaf = path.split(".")
        return self.make(leaf,kind,self.make(group,"Package",self.make(package,"Package")))

    def pool(self,name):
        if name not in self.pools:
            p = self.named(name if "." in name else _BASE+name,"ItemPoolDefinition")
            self.put(p+0x34,"I",self.pool_class)
            self.pools[name] = p
        return self.pools[name]

    def add(self,path,items,base=0.):
        ptr = self.named(path,"ItemPoolListDefinition")
        rows = 0x35000+len(self.tables)*0x100
        self.tables.append(ptr)
        self.put(ptr+0x34,"I",self.list_class)
        self.put(ptr+0x48,"III",rows,len(items),len(items))
        for i,name in enumerate(items):
            self.put(rows+20*i,"IfIIf",self.pool(name),base,self.odds,0,1.)

    def plan(self):
        return money.plan(self,self.guard)


class MoneyTests(unittest.TestCase):
    def test_only_three_original_scale_fields_and_no_writes(self):
        s = Tables()
        original = bytes(s.memory)
        plan = s.plan()
        self.assertEqual([c.address for c in plan],[0x35038,0x35110,0x35224])
        self.assertEqual([c.table for c in plan],s.tables)
        for c in plan:
            self.assertEqual((c.original,c.wanted,c.current(s)),(1.,4.,1.))
            self.assertTrue(c.allowed(s.guard))
            with self.assertRaises(FrozenInstanceError):
                c.address = 0
        self.assertEqual(bytes(s.memory),original)
        for c in plan:
            s.put(c.address,"f",c.wanted)
            self.assertEqual(c.current(s),4.)
        self.assertEqual(s.plan(),())
        for c in reversed(plan):
            s.put(c.address,"f",c.original)
        self.assertEqual(bytes(s.memory),original)

    def test_mission_guard_covers_source_lists_and_reward_pools_even_after_planning(self):
        s = Tables()
        a,b,c = s.plan()
        s.guard.blocked.add(a.table)
        s.guard.sources = ((b.table,3,0x48,5,()),)
        self.assertFalse(a.allowed(s.guard))
        self.assertFalse(b.allowed(s.guard))
        self.assertEqual(s.plan(),(c,))
        s.guard.sources = ((s.money,4,0x50,7,()),)
        self.assertFalse(c.allowed(s.guard))
        self.assertEqual(s.plan(),())
        s.guard.sources = ()
        s.guard.blocked.add(s.money)
        self.assertEqual(s.plan(),())

    def test_ambiguous_names_dlc_and_nonstandard_lists_are_skipped(self):
        s = Tables()
        s.add(_PLAIN+"NoGunsOrGear",_NO_GUNS)
        s.add("GD_Anemone_ItemPools.ListDefs.StandardEnemyNoGunsOrGear",_NO_GUNS)
        s.add("GD_Itempools.ListDefs.BadassEnemyGunsAndGear",_NO_GUNS)
        self.assertEqual([c.table for c in s.plan()],s.tables[:2])
        s.put(0x35000,"I",s.money)
        s.put(s.tables[1]+0x40,"I",1)
        self.assertEqual(s.plan(),())

    def test_reflection_object_identity_and_money_only_graph_revalidated(self):
        s = Tables()
        c = s.plan()[0]
        original = bytes(s.memory)
        for address,fmt,value in (
                (s.scale+0x60,"I",8),(s.resolver+0x3C,"f",.2),
                (s.resolver+0x30,"I",1),(s.odds+0x54,"I",2),
                (s.money+0x4C,"I",6),(s.money+0x6C,"I",s.random),
                (s.money+0x5C,"f",3.),(s.money+0x64,"I",s.odds),
                (s.money+0x54,"I",1),(0x34000,"I",s.money),
                (0x34004,"I",s._uint(0x34000+28+4)),(0x34000+28+24,"I",0),
                (0x34000+28+16,"I",s.random),(s.objects+4*s._uint(s.odds+0x20),"I",0)):
            with self.subTest(address=address):
                s.memory[:] = original
                s.put(address,fmt,value)
                self.assertEqual(s.plan(),())
                with self.assertRaises(PatchError):
                    c.current(s)

    def test_changed_rows_never_authorize_another_destination(self):
        s = Tables()
        a,b,c = s.plan()
        old = bytes(s.memory)
        for address,fmt,value in ((a.address-12,"f",1.),(a.address-8,"I",0),
                                  (a.address-4,"I",s.random),(a.table+0x4C,"I",7)):
            s.memory[:] = old
            s.put(address,fmt,value)
            self.assertEqual(s.plan(),(b,c))
            with self.assertRaises(PatchError):
                a.current(s)
        s.memory[:] = old
        s.put(a.address,"f",2.)
        self.assertEqual(a.current(s),2.)
        self.assertEqual(s.plan(),(b,c))
        with self.assertRaises(PatchError):
            replace(a,address=b.address).current(s)

    def test_missing_layout_or_unavailable_guard_is_optional(self):
        self.assertEqual(money.plan(Fixture(),None),())
        self.assertEqual(money.plan(Tables(),None),())
