"""Proximity pickup of loose resources and exposed contents of opened containers."""
from math import isfinite
from time import monotonic

import auto_collect


_INTERVAL = .20
_COOLDOWN = 2.
_SCAN = 48
_MAX_ATTEMPTS = 3
_RADIUS = 512.
_HEALING = frozenset(path for path in auto_collect._ALLOWED
                     if path.startswith("gd_buffdrinks."))
_ATTEMPT = "Risorse vicine · richiesta di raccolta inviata a BL2."
_ERROR = "Risorse vicine · raccolta non verificabile in questo momento."


def _distance2(a,b):
    return (a.X-b.X)**2+(a.Y-b.Y)**2+(a.Z-b.Z)**2


def _current(pc,identity):
    if pc is None or getattr(pc,"bDeleteMe",False):
        return False
    pawn,world = pc.Pawn,pc.WorldInfo
    if (pawn is None or world is None or world.NetMode not in (0,2)
            or world.CommittedPersistentLevel is None or len(getattr(world,"PreparingLevelNames",()))
            or pawn.Class.Name!="WillowPlayerPawn" or pawn.bDeleteMe or pawn.WorldInfo!=world):
        return False
    return ((pc._get_address(),pawn._get_address(),world._get_address(),
             world.CommittedPersistentLevel._get_address())==identity
            and not pc.IsPaused() and not pawn.InjuredState and pawn.GetHealth()>0)


def _eligible(pc,pickup,radius):
    if (pickup is None or pickup.bDeleteMe or pickup.Class.Name!="WillowPickup"
            or pickup.WorldInfo!=pc.WorldInfo
            or pickup.bHidden or not pickup.bPickupable or pickup.PickedUpByActor is not None
            or pickup.bIsMissionItem or pickup.bIsMissionDirector or pickup.bCostsToPickUp):
        return False
    pawn,eye,pos = pc.Pawn,pc.CalcViewActorLocation,pickup.Location
    if not (_distance2(pawn.Location,eye)<=200**2
            and _distance2(pawn.Location,pos)<=radius**2):
        return False
    # A missing attachment alone does not prove that a box has been opened.
    # Accept only free drops at rest, or the original verified open container.
    base = pickup.Base
    if pickup.bIsPickupAttachedToSomething:
        if (base is None or base.Class.Name!="WillowInteractiveObject" or base.bDeleteMe
                or base.WorldInfo!=pc.WorldInfo or base.LastUsedComponent is None
                or not len(base.bCanBeUsed) or base.bCanBeUsed[0]!=0):
            return False
    elif base is not None or not pickup.bPickupAtRest:
        return False
    item = pickup.Inventory
    if (item is None or item.Class.Name!="WillowUsableItem"
            or item.bDeleteMe or item.WorldInfo!=pc.WorldInfo):
        return False
    definition = item.DefinitionData.ItemDefinition
    if definition is None or definition.Class.Name!="UsableItemDefinition":
        return False
    path = definition._path_name().casefold()
    if path not in auto_collect._ALLOWED or (path in _HEALING and pawn.GetHealth()>=pawn.GetMaxHealth()):
        return False
    # Trace to the item in any direction. The owner of a verified open
    # container can trace past its own lip without ignoring other obstacles.
    if not pawn.FastTrace(pos,eye):
        if base is None:
            if not pawn.FastTrace(pos,pawn.Location):
                return False
        elif not base.FastTrace(pos,eye):
            return False
    return (item.MissionDenyPickup() is False and pickup.Pickupable_IsEnabled() is True
            and pickup.DenyPickupAttempt(pc) is False and pc.HasRoomInInventoryFor(pickup) is True)


class ContainerLoot:
    """Keep only integer identities and retry times, never live objects."""
    def __init__(self):
        self._reset(None)

    def _reset(self,identity):
        self._identity = identity
        self._next = 0.
        self._offset = 0
        self._retry = {}
        self._reported = set()

    def _once(self,message):
        if message not in self._reported:
            self._reported.add(message)
            return message

    def update(self,get_pc,identity):
        if identity!=self._identity:
            self._reset(identity)
        if identity is None:
            return
        now = monotonic()
        if now<self._next:
            return
        self._next = now+_INTERVAL
        try:
            pc = get_pc()
            if not _current(pc,identity):
                return
            globals_ = pc.GetWillowGlobals()
            limit = globals_.GetGlobalsDefinition().PlayerInteractionDistance
            if not isfinite(limit) or limit<=0:
                return
            live = globals_.PickupList
            size = len(live)
            if not size:
                self._offset = 0
                return
            # BL2 removes collected entries immediately. Never index its
            # mutable array again after the first request in this pass.
            start = self._offset%size
            batch = tuple(live[(start+i)%size] for i in range(min(size,_SCAN)))
            self._retry = {key:end for key,end in self._retry.items() if now<end}
            attempts = 0
            for i,pickup in enumerate(batch):
                self._offset = (start+i+1)%size
                if pickup is None:
                    continue
                key = pickup._get_address()
                if key in self._retry or not _eligible(pc,pickup,min(limit,_RADIUS)):
                    continue
                if not _current(get_pc(),identity):
                    break
                self._retry[key] = now+_COOLDOWN
                pc.PickupPickupable(pickup,False)
                attempts += 1
                if attempts>=_MAX_ATTEMPTS:
                    break
            if attempts:
                return self._once(_ATTEMPT)
        except Exception:
            # A stale UObject, a map load or a rejected call must not disrupt
            # the frame, expose internal details or trigger an alternate action.
            return self._once(_ERROR)
