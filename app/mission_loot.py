"""Keep normal and alternative mission rewards out of shared equipment edits."""
from dataclasses import dataclass
import re

import bl2_objects as obj
from deathtrap import PatchError


_DEDICATED = re.compile(r"mission|reward|quest|objective|episode|_ep[0-9]|_plot|_side",re.I)
_POOLS = {"ItemPoolDefinition","KeyedItemPoolDefinition","CrossDLCItemPoolDefinition"}


def _check(ok):
    if not ok:
        raise PatchError("Bottino di missione non verificabile. Moltiplicazione sospesa.")


def _layout(s):
    cls = obj.classes(s)["MissionDefinition"]
    fields = dict(obj.properties(s,cls))
    for key,offset in (("Reward",0xFC),("AlternativeReward",0x148)):
        prop = fields[key]
        _check(s._class(prop)=="StructProperty" and s._uint(prop+0x60)==offset and s._uint(prop+0x44)==0x4C)
        struct = s._uint(prop+0x80)
        _check(s._class(struct)=="ScriptStruct" and s._name(struct)=="RewardData")
        pools = dict(obj.properties(s,struct))["RewardItemPools"]
        _check(s._class(pools)=="ArrayProperty" and s._uint(pools+0x60)==0x40)
        inner = s._uint(pools+0x80)
        _check(s._class(inner)=="ObjectProperty" and s._uint(inner+0x44)==4
               and s._uint(inner+0x80)==obj.classes(s)["ItemPoolDefinition"])


def _links(s,field,stride):
    ptr,count,cap = header = s._unpack("III",field)
    _check(count<=cap<=4096 and (not count or (ptr>=0x10000 and ptr%4==0)))
    rows = s._unpack(f"{stride*count}I",ptr)[::stride] if count else ()
    _check(s._unpack("III",field)==header)
    return tuple(p for p in rows if p)


@dataclass(frozen=True)
class Guard:
    level: int
    sources: tuple
    blocked: frozenset

    @classmethod
    def scan(cls,s,world=0):
        _layout(s)
        level = s._uint(world+0x420) if world else 0
        sources = []
        stack = []
        def watch(owner,offset,stride):
            refs = _links(s,owner+offset,stride)
            sources.append((owner,s._uint(owner+0x20),offset,stride,refs))
            stack.extend(refs)
        missions = tuple(obj.instances(s,"MissionDefinition"))
        _check(0<len(missions)<=8192)
        for m in missions:
            watch(m,0xFC+0x40,1)
            watch(m,0x148+0x40,1)
        # Also protect named mission drops even when their quest isn't active.
        stack.extend(p for p in obj.instances(s,"ItemPoolDefinition") if _DEDICATED.search(obj.path(s,p)))
        if "ItemPoolListDefinition" in obj.classes(s):
            lists = [p for p in obj.instances(s,"ItemPoolListDefinition") if _DEDICATED.search(obj.path(s,p))]
            visited = set()
            while lists:
                root = lists.pop()
                if root in visited:
                    continue
                _check(s._class(root)=="ItemPoolListDefinition" and len(visited)<4096)
                visited.add(root)
                watch(root,0x48,5)
                lists.extend(_links(s,root+0x3C,1))
        blocked = set()
        while stack:
            pool = stack.pop()
            if pool in blocked:
                continue
            _check(len(blocked)<8192 and s._class(pool) in _POOLS and s._object(s._uint(pool+0x20))==pool)
            blocked.add(pool)
            watch(pool,0x50,7)
        return cls(level,tuple(sources),frozenset(blocked))

    def verify(self,s,world):
        # Follow stored links on ordinary polls, including formerly empty lists.
        # Never use the previous level's exclusions after a map change.
        if s._uint(world+0x420)!=self.level:
            return self.scan(s,world)
        for owner,index,offset,stride,refs in self.sources:
            _check(s._object(index)==owner and _links(s,owner+offset,stride)==refs)
        _check(s._uint(world+0x420)==self.level)
        return self
