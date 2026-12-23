"""Use existing blue BL2 branches for non-weapon gear in fixed enemy draws.

Only the ItmPoolDefinition link in a verified stock row can change. Never edit
an enemy's equipment, a reward, an item instance, a drop count or a target pool.
"""
import ctypes as ct
from dataclasses import dataclass
import math
import struct

import bl2_objects as obj
from deathtrap import PatchError
import solo_bl2 as live


_BASE = "gd_itempools."
_WEAPON = _BASE+"weaponpools.pool_weapons_"
_TYPES = {"all","assaultrifles","launchers","pistols","shotguns","smg","sniperrifles"}
WEAPON_TABLES = frozenset(_WEAPON+t for t in _TYPES)
_EXTRA = _BASE+"enemydroppools.pool_gunsandgear_"
_TIERS = {"01_common":"01_common","02_uncommon":"02_uncommon","02_uncommonsraid":"02_uncommon"}
_KINDS = ("weaponpools.pool_weapons_all","shieldpools.pool_shields_all",
          "grenademodpools.pool_grenademods","classmodpools.pool_classmod","artifactpools.pool_artifacts")
_SIZE = 28
_MISMATCH = "Tabella di rilascio dei nemici cambiata. Verifica il filtro Blu+."


def _check(ok):
    if not ok:
        raise PatchError(_MISMATCH)


def _layout(s,cls):
    # gear_pools already checked the array, stride and property offsets.
    props = dict(obj.properties(s,cls))
    inner = s._uint(props["BalancedItems"]+0x80)
    fields = dict(obj.properties(s,s._uint(inner+0x80)))
    link = fields["ItmPoolDefinition"]
    _check(s._class(link)=="ObjectProperty" and s._uint(link+0x60)==0
           and s._uint(link+0x44)==4 and s._uint(link+0x80)==cls)
    for key,mask in (("bAutoReadyItems",2),("bShopsHaveInfiniteQuantity",8)):
        flag = props[key]
        _check(s._class(flag)=="BoolProperty" and s._uint(flag+0x60)==0x4C
               and s._uint(flag+0x80)==mask)


@dataclass(frozen=True)
class _Ref:
    ptr: int
    index: int
    name: str

    @classmethod
    def read(cls,s,ptr):
        return cls(ptr,s._uint(ptr+0x20),obj.path(s,ptr).casefold())

    def verify(self,s,cls):
        _check(s._object(self.index)==self.ptr and s._uint(self.ptr+0x34)==cls
               and self.read(s,self.ptr)==self)


@dataclass(frozen=True)
class _Table:
    ref: _Ref
    cls: int
    header: tuple

    @classmethod
    def read(cls,s,ptr,kind):
        t = cls(_Ref.read(s,ptr),kind,s._unpack("III",ptr+0x50))
        a,n,cap = t.header
        _check(0x10000<=a<2**32-cap*_SIZE and a%4==0 and 1<=n<=cap<=128)
        t.verify(s)
        return t

    def verify(self,s):
        self.ref.verify(s,self.cls)
        _check(not s._uint(self.ref.ptr+0x4C) & (2|8)
               and s._unpack("III",self.ref.ptr+0x50)==self.header)

    def row(self,s,i):
        _check(0<=i<self.header[1])
        return s._unpack("IIfIIfI",self.header[0]+_SIZE*i)


@dataclass(frozen=True)
class Link:
    table: _Table
    row: int
    original: _Ref
    target: _Ref
    witness: _Table
    witness_row: int
    fields: tuple

    @property
    def regular(self):
        return self.table == self.witness

    def current(self,s,*,restoring=False):
        self.table.verify(s)
        self.original.verify(s,self.table.cls)
        self.target.verify(s,self.table.cls)
        current,*fields = self.table.row(s,self.row)
        if not restoring or current==self.target.ptr:
            _check(tuple(fields)==self.fields)
        if not restoring:
            self.witness.verify(s)
            high,bal,base,att,init,scale,flags = self.witness.row(s,self.witness_row)
            _check(high==self.target.ptr and not bal and 0<scale<=100 and (base>0 or att or init)
                   and flags==self.fields[-1])
        return current

    def switch(self,s,*,player=None,owned=None,undo=False):
        before,after = self.original.ptr,self.target.ptr
        if undo:
            before,after = after,before
        current = self.current(s,restoring=undo)
        if undo and current==after:
            return
        _check(current==before and s._put is not None)
        if not undo:
            _check(owned is not None and player is not None and live.authority(s)==player)
        address = self.table.header[0]+self.row*_SIZE
        _check(s._uint(address)==before)
        # A failed readback after a successful write must also be rolled back.
        n = ct.c_size_t()
        if not undo:
            owned.append(self)
        _check(s._put(s.handle,address,struct.pack("<I",after),4,ct.byref(n)) and n.value==4)
        _check(self.current(s,restoring=undo)==after)


def _child(s,table,i,name):
    p,bal,base,att,init,scale,flags = table.row(s,i)
    _check(p and not bal and math.isfinite(base) and 0<=scale<=100)
    child = _Ref.read(s,p)
    child.verify(s,table.cls)
    _check(child.name==name and not s._uint(p+0x4C) & 8)
    return child


def _extra(s,table,witness,tier):
    # Validate all five categories, including the native weapon row at
    # index zero. Only shields, grenades, class mods and relics use blue links.
    _check(table.header[1]==witness.header[1]==len(_KINDS))
    links = []
    for i,kind in enumerate(_KINDS):
        prefix = _BASE+kind+"_"
        low = _child(s,table,i,prefix+tier)
        rare = _child(s,witness,i,prefix+("03_rare" if i==4 else "04_rare"))
        fields = table.row(s,i)[1:]
        _check(fields==witness.row(s,i)[1:] and fields[-1]==int(i!=1) and fields[-2]>0)
        if i != 0:
            links.append(Link(table,i,low,rare,witness,i,fields))
    return links


def plan(s,cls,guard):
    """Only the three stock enemy-only bonus pools."""
    try:
        _layout(s,cls)
    except (KeyError,*live._ERRORS):
        return ()
    links = []
    tables = {}
    for ptr in obj.instances(s,"ItemPoolDefinition"):
        if ptr in guard.blocked or not s._name(ptr).casefold().startswith("pool_gunsandgear_0"):
            continue
        name = obj.path(s,ptr).casefold()
        if name.startswith(_EXTRA):
            tier = name[len(_EXTRA):]
            tables[tier] = ptr if tier not in tables else None
    for suffix,tier in _TIERS.items():
        if tables.get(suffix) and tables.get("04_rare"):
            try:
                table = _Table.read(s,tables[suffix],cls)
                witness = _Table.read(s,tables["04_rare"],cls)
                _check(table.ref.name==_EXTRA+suffix and witness.ref.name==_EXTRA+"04_rare")
                links.extend(_extra(s,table,witness,tier))
            except (KeyError,*live._ERRORS):
                continue
    return tuple(links)
