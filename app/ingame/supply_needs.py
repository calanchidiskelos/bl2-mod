"""Read a rotating, bounded view of the team. No live objects survive a frame."""
from math import isfinite
from typing import NamedTuple

from . import container_loot


# Effective resource pool to a stock grade already supported by the drop filter.
_AMMO = {"d_resourcepools.ammopools.ammo_"+name+"_pool": grade
         for name, grade in (("combat_rifle","CombatRifle"),("grenade_protean","Grenade"),
                             ("repeater_pistol","RepeaterPistol"),("rocket_launcher","RocketLauncher"),
                             ("combat_shotgun","Shotgun"),("patrol_smg","SMG"),
                             ("sniper_rifle","SniperRifle"))}


class Hint(NamedTuple):
    urgent: str
    full_hp: bool
    full_ammo: bool


def _sample(player):
    hp = None
    try:
        current, maximum = player.Pawn.GetHealth(),player.Pawn.GetMaxHealth()
        if (type(current) in (float,int) and type(maximum) in (float,int)
                and isfinite(current) and isfinite(maximum) and maximum>0 and current>0):
            hp = current/maximum
    except Exception:
        pass
    pools = container_loot._ammo_pools(player)
    missing = []
    full = True
    for path, grade in _AMMO.items():
        pair = container_loot._unique_counts(pools,path)
        if pair is None:
            full = False
            continue
        ratio = pair[0]/pair[1]
        full = full and ratio>=1.
        if ratio<.25:
            missing.append((1 if grade=="RocketLauncher" and not pair[0] else 2,ratio,grade))
    if hp is not None and hp<.30:
        missing.append((0,hp,"heal"))
    return min(missing,default=None),hp is not None and hp>=1.,full


class TeamNeeds:
    """Track one eligible character per sample. Reject stale and partial 'full' claims."""
    def __init__(self):
        self._next = 0.
        self._key = None
        self._samples = {}
        self._cursor = 0
        self._hint = None
        self._until = 0.

    def update(self,get_pc,rules,now,pressure,party):
        if not rules:
            if self._key is not None:
                self.__init__()
            return
        if now<self._next or pressure>=2:
            return
        self._next = now+(.45 if pressure else .35)
        self._hint = None
        try:
            pc = get_pc()
            roster = party(pc)
            if roster is None:
                return
            key = rules[0],roster
            members = container_loot._collectors(pc)
            if pc.WorldInfo.NetMode==2 and getattr(pc.PlayerReplicationInfo.Team,"TeamIndex",None)==2:
                members = [(player,k) for player,k in members if k is not None]
            if not members or len(members)>5:
                self._samples.clear()
                return
            if key!=self._key:
                self._samples.clear()
                self._key = key
            valid = {k for _,k in members}
            self._samples = {k:v for k,v in self._samples.items() if k in valid and 0<=now-v[0]<2.5}
            player,k = members[self._cursor%len(members)]
            self._cursor += 1
            self._samples[k] = (now,*_sample(player))
            readings = tuple(self._samples.values())
            complete = len(readings)==len(members)
            urgent = min((v[1] for v in readings if v[1]),default=None)
            self._hint = Hint(urgent[2] if urgent else "",
                              complete and all(v[2] for v in readings),
                              complete and all(v[3] for v in readings))
            self._until = min(v[0] for v in readings)+2.5
        except Exception:
            self._hint = None

    def current(self,identity,roster,now):
        if self._key==(identity,roster) and now<self._until:
            return self._hint
