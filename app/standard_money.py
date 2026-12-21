"""Read-only plan for the existing cash draw on three stock BL2 enemy lists."""
from dataclasses import dataclass

import bl2_objects as obj
from deathtrap import PatchError
import solo_bl2 as live


_BASE = "GD_Itempools."
_LIST = _BASE+"ListDefs.StandardEnemy"
_RES = _BASE+"AmmoAndResourcePools.Pool_"
_MONEY = _RES+"Money_1or2"
_ODDS = _BASE+"DropWeights.DropODDS_Money"
_HEALTH = _RES+"Health_All"
_AMMO = (_RES+"Ammo_All_NeedOnly",_RES+"Ammo_All_Emergency")
_COMMON = (_BASE+"VehicleSkins.Pool_VehicleSkins_All",_MONEY,
           _RES+"Eridium_Bar",_RES+"Eridium_Stick",_HEALTH,*_AMMO)
_LISTS = {
    _LIST+"GunsAndGear": (0.,(_BASE+"GeneralItemPools.Pool_GunsAndGear",*_COMMON)),
    _LIST+"HealthCashAmmoOnly": (1.,(_MONEY,_HEALTH,_RES+"Ammo_All_DropAlways",*_AMMO)),
    _LIST+"NoGunsOrGear": (0.,_COMMON),
}
_ERRORS = live._ERRORS+(LookupError,TypeError,RuntimeError)


def _check(ok):
    if not ok:
        raise PatchError("La tabella del denaro è cambiata.")


def _array(s,address,count):
    ptr,n,cap = s._unpack("III",address)
    _check(n==count and count<=cap<=128 and ptr%4==0 and 0x10000<=ptr<2**32-28*cap)
    return ptr,n,cap


def _layout(s,cls):
    # Confirm the scale field itself, not just the observed 20-byte stride.
    def field(owner,name,kind,offset,size):
        p = dict(obj.properties(s,owner))[name]
        _check(s._class(p)==kind and s._uint(p+0x60)==offset and s._uint(p+0x44)==size)
        return p
    pools = field(cls,"ItemPools","ArrayProperty",0x48,12)
    inner = s._uint(pools+0x80)
    _check(s._class(inner)=="StructProperty" and s._uint(inner+0x44)==20)
    info = s._uint(inner+0x80)
    _check(s._class(info)=="ScriptStruct" and s._name(info)=="ItemPoolInfo")
    item = field(info,"ItemPool","ObjectProperty",0,4)
    _check(s._uint(item+0x80)==obj.classes(s)["ItemPoolDefinition"])
    prob = field(info,"PoolProbability","StructProperty",4,16)
    init = s._uint(prob+0x80)
    _check(s._class(init)=="ScriptStruct" and s._name(init)=="AttributeInitializationData")
    scale = field(init,"BaseValueScaleConstant","FloatProperty",12,4)
    return pools,inner,info,item,prob,init,scale


@dataclass(frozen=True)
class Change:
    name: str
    table: int
    money: int
    address: int
    signature: tuple
    original = 1.
    wanted = 4.

    def allowed(self,guard):
        owners = (self.table,self.money)
        return (all(ptr not in guard.blocked for ptr in owners)
                and all(row[0] not in owners for row in guard.sources))

    def current(self,s):
        try:
            found,value = _read(s,self.table,self.name)
            _check(found==self)
            return value
        except _ERRORS:
            raise PatchError("La tabella del denaro è cambiata.") from None


def _read(s,table,name):
    refs = []
    def verify(ptr,kind,path):
        _check(ptr and not ptr%4 and s._class(ptr)==kind and obj.path(s,ptr)==path)
        index = s._uint(ptr+0x20)
        _check(s._object(index)==ptr)
        refs.append((ptr,index,s._uint(ptr+0x34)))

    base,names = _LISTS[name]
    verify(table,"ItemPoolListDefinition",name)
    cls = obj.classes(s)["ItemPoolListDefinition"]
    _check(s._uint(table+0x34)==cls and s._uint(table+0x40)==0)
    layout = _layout(s,cls)
    rows = _array(s,table+0x48,len(names))
    pools = tuple(s._uint(rows[0]+20*i) for i in range(len(names)))
    for ptr,path in zip(pools,names):
        verify(ptr,"ItemPoolDefinition",path)
    index = names.index(_MONEY)
    entry = rows[0]+20*index
    money,constant,att,init,scale = s._unpack("IfIIf",entry)
    _check(constant==base and not init and money==pools[index])
    verify(att,"AttributeDefinition",_ODDS)
    chain = _array(s,att+0x50,1)
    resolver = s._uint(chain[0])
    verify(resolver,"ConstantAttributeValueResolver",_ODDS+".ConstantAttributeValueResolver_1")
    _check(s._uint(resolver+0x28)==att and s._unpack("f",resolver+0x3C)==(.25,))
    _check(s._uint(money+0x4C)==4 and s._uint(money+0x6C)==0)
    quantity,attribute,random,weight = s._unpack("fIIf",money+0x5C)
    _check((quantity,attribute,weight)==(1.,0,1.))
    verify(random,"AttributeInitializationDefinition","GD_Balance.RandomNumbers.Random_01-02_Weighted_Low")
    items = _array(s,money+0x50,2)
    for i,(suffix,tier) in enumerate((("Little","1_Common"),("Big","2_Uncommon"))):
        child,grade,value,attribute,init,ratio,flags = s._unpack("IIfIIfI",items[0]+28*i)
        _check((child,value,attribute,ratio,flags)==(0,0.,0,1.,1))
        verify(grade,"InventoryBalanceDefinition","GD_ItemGrades.Currency.ItemGrade_Currency_Money_"+suffix)
        verify(init,"AttributeInitializationDefinition","GD_Balance.Weighting.Weight_"+tier)
    return Change(name,table,money,entry+16,(layout,rows,chain,items,tuple(refs))),scale


def plan(s,guard):
    """Skip unavailable, ambiguous, customized or mission-linked sources."""
    try:
        candidates = {name:[] for name in _LISTS}
        for ptr in obj.instances(s,"ItemPoolListDefinition"):
            name = obj.path(s,ptr)
            if name in candidates:
                candidates[name].append(ptr)
        changes = []
        for name,rows in candidates.items():
            if len(rows)!=1:
                continue
            try:
                change,value = _read(s,rows[0],name)
                if value==change.original and change.allowed(guard):
                    changes.append(change)
            except _ERRORS:
                continue
        return tuple(changes) if len({c.money for c in changes})<=1 else ()
    except _ERRORS:
        return ()
