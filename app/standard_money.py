"""Plan cash draws and reversible, list-local links for three stock enemy lists."""
import ctypes as ct
from dataclasses import dataclass
import struct

import bl2_objects as obj
from deathtrap import PatchError
import solo_bl2 as live


_BASE = "GD_Itempools."
_LIST = _BASE+"ListDefs.StandardEnemy"
_RES = _BASE+"AmmoAndResourcePools.Pool_"
_MONEY = _RES+"Money_1or2"
_BIG = _RES+"Money_1_BIG"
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


def _read(s,table,name,*,link=None):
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
    pools = [s._uint(rows[0]+20*i) for i in range(len(names))]
    index = names.index(_MONEY)
    entry = rows[0]+20*index
    money,constant,att,init,scale = s._unpack("IfIIf",entry)
    _check(constant==base and not init and money==pools[index])
    if link is not None:
        # Only the owned row may differ. Revalidate the original pool too,
        # since it must still be safe to return to when the mod is disabled.
        _check(money==link.target)
        money = pools[index] = link.original
    for ptr,path in zip(pools,names):
        verify(ptr,"ItemPoolDefinition",path)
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


def _big(s,target,original):
    """The existing single-stack pool must use the exact stock Big grade and weight."""
    cls = obj.classes(s)["ItemPoolDefinition"]
    _check(target and target%4==0 and s._uint(target+0x34)==s._uint(original+0x34)==cls
           and s._class(target)=="ItemPoolDefinition" and obj.path(s,target)==_BIG)
    index = s._uint(target+0x20)
    _check(s._object(index)==target and s._uint(target+0x4C)==4 and s._uint(target+0x6C)==0
           and s._unpack("fIIf",target+0x5C)==(1.,0,0,1.))
    items = _array(s,target+0x50,1)
    # _read verifies the original pool's second row and both referenced objects.
    _check(s._unpack("IIfIIfI",items[0])==s._unpack("IIfIIfI",s._uint(original+0x50)+28))
    return index,cls,items


@dataclass(frozen=True)
class Link:
    change: Change
    target: int
    signature: tuple

    @property
    def original(self):
        return self.change.money

    @property
    def address(self):
        return self.change.address-16

    def allowed(self,guard):
        return (self.change.allowed(guard) and self.target not in guard.blocked
                and all(row[0]!=self.target for row in guard.sources))

    def current(self,s,restoring=False):
        try:
            ptr = s._uint(self.address)
            _check(ptr in (self.original,self.target))
            found,scale = _read(s,self.change.table,self.change.name,
                                link=self if ptr==self.target else None)
            _check(found==self.change and s._uint(self.address)==ptr)
            if restoring and ptr==self.original:
                return ptr
            _check(_big(s,self.target,self.original)==self.signature)
            _check(scale==found.wanted or (ptr==self.original and scale==found.original))
            return ptr
        except _ERRORS:
            raise PatchError("La tabella del denaro è cambiata.") from None

    def verify(self,s):
        _check(self.current(s)==self.target)

    def switch(self,s,*,player=None,owned=None,undo=False):
        before,after = (self.target,self.original) if undo else (self.original,self.target)
        ptr = self.current(s,restoring=undo)
        if undo and ptr==after:
            return
        _check(ptr==before and s._put is not None)
        if not undo:
            _check(owned is not None and player is not None and live.authority(s)==player)
        _check(s._unpack("f",self.change.address)==(self.change.wanted,)
               and s._uint(self.address)==before)
        count = ct.c_size_t()
        if not undo:
            # A failed write or readback may still have changed the pointer.
            owned.append(self)
        _check(s._put(s.handle,self.address,struct.pack("<I",after),4,ct.byref(count))
               and count.value==4)
        _check(self.current(s,restoring=undo)==after)


def plan_big(s,guard,changes):
    """Skip the optional redirect unless both cash pools and each source are unique."""
    try:
        changes = tuple(changes)
        if not changes or len({c.table for c in changes})!=len(changes):
            return ()
        pools = {_MONEY:[],_BIG:[]}
        for ptr in obj.instances(s,"ItemPoolDefinition"):
            if s._name(ptr) not in ("Pool_Money_1or2","Pool_Money_1_BIG"):
                continue
            name = obj.path(s,ptr)
            if name in pools:
                pools[name].append(ptr)
        if any(len(rows)!=1 for rows in pools.values()):
            return ()
        original,target = pools[_MONEY][0],pools[_BIG][0]
        signature = _big(s,target,original)
        links = []
        for change in changes:
            link = Link(change,target,signature)
            if (link.original==original and link.allowed(guard)
                    and change.current(s)==change.original):
                links.append(link)
        return tuple(links)
    except _ERRORS:
        return ()
