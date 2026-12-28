"""Sample the remote primary weapon's muzzle cache on the game thread."""
from dataclasses import dataclass
from math import dist, isfinite

from .session_tools import _playing, connections_ready


def _point(vector):
    xyz = float(vector.X),float(vector.Y),float(vector.Z)
    if any(xyz) and all(abs(v)<1_000_000 for v in xyz):
        return xyz


@dataclass(slots=True)
class _Cache:
    fire: float
    frame: int
    muzzle: tuple
    first_shot_at: tuple | None = None
    pending: bool = False
    reported: bool = False


class MuzzleGuard:
    """Read-only. Shots count observed changes, not rounds in a burst.

    An unchanged origin alone is normal while standing still. Require two
    sampled shots after the baseline, movement, and one further sample with
    the same cache to allow for a fire event preceding a render update.
    """
    def __init__(self):
        self.shots = self.stalls = 0
        self._last = None
        self._history = {}

    def observe(self,pc,now):
        if type(now) not in (int,float) or not isfinite(now):
            self._last = None
            self._history.clear()
            return False
        if self._last is not None and 0<=now-self._last<.25:
            return False
        previous = self._history if self._last is not None and 0<now-self._last<=2 else {}
        self._last,self._history = now,{}
        before = self.stalls
        try:
            world,host = pc.WorldInfo,pc.PlayerReplicationInfo
            members = world.GRI.PRIArray
            if (world.NetMode!=2 or not 2<=len(members)<=5 or host not in members
                    or host.Owner!=pc or host.bDeleteMe or host.Team.TeamIndex!=2
                    or pc.bDeleteMe or pc.bReturningToMenu or not connections_ready(world,members)):
                return False
            for guest in _playing(host,world,members):
                try:
                    self._sample(guest,previous)
                except Exception:
                    # A weapon may disappear or lack a cache during an equip.
                    continue
        except Exception:
            self._history.clear()
        return self.stalls!=before

    def _sample(self,guest,previous):
        body = guest.Pawn
        if (guest.Class.Name!="WillowPlayerController" or guest.bIsInHolding
                or body.Class.Name!="WillowPlayerPawn" or body.Controller!=guest
                or body.PlayerReplicationInfo!=guest.PlayerReplicationInfo or body.InjuredState):
            return
        gun = body.Weapon
        if gun is None or gun.Class.Name!="WillowWeapon" or gun.bDeleteMe:
            return
        key = tuple(obj._get_address() for obj in
                    (guest.WorldInfo,guest.PlayerReplicationInfo,guest,body,gun))
        if not all(key) or key in self._history:
            return
        fire,frame = gun.LastFireTime,gun.CachedMuzzleLocationFrameNumber
        if (type(fire) not in (int,float) or not 0<=fire<1e20
                or type(frame) is not int or frame<=0):
            return
        muzzle,pos = _point(gun.CachedMuzzleLocation),_point(body.Location)
        if muzzle is None or pos is None:
            return
        cache = previous.get(key)
        if cache is None or fire<cache.fire:
            self._history[key] = _Cache(fire,frame,muzzle)
            return
        fired = fire>cache.fire
        if (frame,muzzle)!=(cache.frame,cache.muzzle):
            cache = _Cache(fire,frame,muzzle)
        elif cache.pending:
            self.stalls += 1
            cache.reported,cache.pending = True,False
        if fired:
            self.shots += 1
            cache.fire = fire
            if cache.first_shot_at is None:
                cache.first_shot_at = pos
            elif not cache.reported and dist(cache.first_shot_at,pos)>=160:
                cache.pending = True
        self._history[key] = cache
