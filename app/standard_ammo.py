"""Only increase need-based ammo rolls on previously verified StandardEnemy lists."""
from dataclasses import dataclass
from struct import pack, unpack

import bl2_objects as obj
from deathtrap import PatchError
import standard_money as stock


_FIFTH = unpack("<f",pack("<f",.2))[0]
_NEED,_EMERGENCY = stock._AMMO
_PLAYERS = "GD_Balance.WeightingPlayerCount.AmmoDrops_PerPlayer"
_RANDOM = "GD_Balance.RandomNumbers.ATT_Random_01-02_Weighted_Low"
_MISMATCH = "La tabella delle munizioni è cambiata."


def _check(condition):
    if not condition:
        raise PatchError(_MISMATCH)


@dataclass(frozen=True)
class Change:
    name: str
    table: int
    pool: int
    kind: str
    address: int
    original: float
    wanted: float
    signature: tuple

    def allowed(self,guard):
        owners = (self.table,self.pool)
        return (guard.blocked.isdisjoint(owners)
                and all(row[0] not in owners for row in guard.sources))

    def current(self,s):
        try:
            found,value = _read(s,self.name,self.table,self.kind)
            _check(found==self)
            return value
        except stock._ERRORS:
            raise PatchError(_MISMATCH) from None


def _read(s,name,table,kind):
    refs = []
    def verify(ptr,cls,path):
        _check(ptr and not ptr%4 and s._class(ptr)==cls and obj.path(s,ptr)==path)
        index = s._uint(ptr+0x20)
        _check(s._object(index)==ptr)
        refs.append((ptr,index,s._uint(ptr+0x34)))

    names = stock._LISTS[name][1]
    verify(table,"ItemPoolListDefinition",name)
    cls = obj.classes(s)["ItemPoolListDefinition"]
    _check(s._uint(table+0x34)==cls and s._uint(table+0x40)==0)
    layout = stock._layout(s,cls)
    rows = stock._array(s,table+0x48,len(names))
    _check(kind in stock._AMMO)
    row = rows[0]+20*names.index(kind)
    pool,base,att,init,scale = s._unpack("IfIIf",row)
    verify(pool,"ItemPoolDefinition",kind)
    _check(s._uint(pool+0x34)==obj.classes(s)["ItemPoolDefinition"] and not att
           and s._uint(pool+0x4C)==4 and s._uint(pool+0x6C)==0)
    quantity,attribute,random,weight = s._unpack("fIIf",pool+0x5C)
    _check((quantity,random,weight)==(1.,0,1.))
    armed = name==stock._LIST+"GunsAndGear"
    if kind==_NEED:
        _check(base==float(armed) and not attribute)
        verify(init,"AttributeInitializationDefinition",_PLAYERS)
        original,wanted = (_FIFTH if armed else .25),1.
        items = stock._array(s,pool+0x50,6)
    else:
        _check(base==(_FIFTH if armed else .5) and not init)
        verify(attribute,"AttributeDefinition",_RANDOM)
        # The scale multiplies the stock 0.2 or 0.5 chance. The engine
        # still decides which ammo is needed and how many packs to give.
        original,wanted = 1.,(5. if armed else 2.)
        items = stock._array(s,pool+0x50,5)
    change = Change(name,table,pool,kind,row+16,original,wanted,
                    (layout,rows,items,tuple(refs)))
    return change,scale


def plan(s,guard,cash):
    """Reuse the cash planner's unique source list. Never edit shared ammo pools."""
    changes = []
    for source in cash:
        try:
            if not source.allowed(guard) or source.current(s)!=source.original:
                continue
            pair = tuple(_read(s,source.name,source.table,kind) for kind in stock._AMMO)
            if all(change.allowed(guard) and value==change.original for change,value in pair):
                changes.extend(change for change,_ in pair)
        except stock._ERRORS:
            continue
    return tuple(changes)
