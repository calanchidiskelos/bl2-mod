"""Proximity pickup of loose resources and exposed contents of opened containers."""
from math import isfinite
from time import monotonic

import auto_collect
from .coop import guest_pawn, valid_size


_INTERVAL = .20
_BUDGET = .00125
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


def _reachable(pawn,pickup,base,eye):
    """Test the radial path, independently of the object under the crosshair."""
    pos = pickup.Location
    if pawn.FastTrace(pos,eye):
        return True
    if base is None:
        if pawn.FastTrace(pos,pawn.Location):
            return True
    elif base.FastTrace(pos,eye):
        return True
    # In Sanctuary FastTrace can report a blocked path into an open box even
    # when UE3's actor trace has no hit. Its first two args initialise the out
    # vectors. The returned tuple starts with (actor, hit point, hit normal).
    trace = getattr(pawn,"Trace",None)
    if not callable(trace):
        return False
    result = trace(eye,eye,pos,eye,True)
    if not isinstance(result,tuple) or len(result)<3:
        return False
    hit = result[0]
    return hit is None or hit==pickup or (base is not None and hit==base)


def _roster(host):
    """Only a live listen server may collect for a guest."""
    world = host.WorldInfo
    if world.NetMode!=2:
        return ()
    players = getattr(getattr(world,"GRI",None),"PRIArray",())
    local = getattr(host,"PlayerReplicationInfo",None)
    if (local is None or not valid_size(host,len(players)) or local not in players
            or any(p is None for p in players)
            or len({p._get_address() for p in players})!=len(players)
            or local.Owner!=host or local.WorldInfo!=world or local.bDeleteMe
            or host.Pawn.Controller!=host or host.Pawn.PlayerReplicationInfo!=local):
        return ()
    return players


def _guest(host,identity):
    pawn = guest_pawn(host,identity)
    if pawn is None:
        return None
    pri = pawn.PlayerReplicationInfo
    if (pri.bSaveGameLoaded and not pri.bGFxMenuOpen and not pri.bIsSaving
            and not pawn.Controller.bReturningToMenu):
        return pawn.Controller


def _collectors(host):
    """Short-lived game-thread references. Refresh after each native pickup."""
    collectors = [(host,None)]
    for pri in _roster(host):
        if pri==host.PlayerReplicationInfo:
            continue
        try:
            owner = pri.Owner
            if owner is None or owner.Pawn is None:
                continue
            identity = pri._get_address(),owner._get_address(),owner.Pawn._get_address()
            if _guest(host,identity)==owner:
                collectors.append((owner,identity))
        except Exception:
            # A teammate may be leaving or loading their character.
            continue
    return collectors


def _sample(host):
    """Copy the coordinates used for ranking only, until the next native pickup."""
    collectors = _collectors(host)
    positions = []
    for index,(player,guest) in enumerate(collectors):
        try:
            pos = player.Pawn.Location
            x,y,z = pos.X,pos.Y,pos.Z
            if isfinite(x) and isfinite(y) and isfinite(z):
                positions.append((index,x,y,z))
        except Exception:
            # A stale guest must not prevent the rest of the party collecting.
            if guest is None:
                raise
    return collectors,positions


def _nearby(sample,pickup):
    """Shortlist by distance. Eligibility and authority are still checked live."""
    collectors,positions = sample
    pos = pickup.Location
    x,y,z = pos.X,pos.Y,pos.Z
    ranked = []
    for index,px,py,pz in positions:
        distance = (px-x)**2+(py-y)**2+(pz-z)**2
        if distance<=_RADIUS**2:
            ranked.append((distance,index))
    return (collectors[i] for _,i in sorted(ranked))


def _shared_reach(pc,pickup,distance2,host):
    """Only for resources beyond this player's normal interaction distance."""
    if pc.WorldInfo.NetMode!=2:
        return False
    gri = getattr(pc.WorldInfo,"GRI",None)
    players = getattr(gri,"PRIArray",())
    if not valid_size(host,len(players)) or any(p is None for p in players):
        return False
    # CoopRange controls sharing and can span most of a map. Keep collection
    # local to the collector, even for an item BL2 distributes to distant players.
    shared = getattr(pc,"CoopRange",0.)
    return (isfinite(shared) and shared>0 and distance2<=min(shared,_RADIUS)**2
            and pc.ShouldUseCoopRange(pickup) is True)


def _eligible(pc,pickup,radius,*,host=None):
    if (pickup is None or pickup.bDeleteMe or pickup.Class.Name!="WillowPickup"
            or pickup.WorldInfo!=pc.WorldInfo
            or pickup.bHidden or not pickup.bPickupable or pickup.PickedUpByActor is not None
            or pickup.bIsMissionItem or pickup.bIsMissionDirector or pickup.bCostsToPickUp):
        return False
    pawn,pos = pc.Pawn,pickup.Location
    # The sphere stays centred on the pawn, regardless of camera rotation.
    # CalcViewActorLocation is often at the waist, below an open chest's rim.
    remote = host is not None and host!=pc
    distance2 = _distance2(pawn.Location,pos)
    if not (distance2<=_RADIUS**2 and isfinite(radius) and radius>0
            and (remote or _distance2(pawn.Location,pc.CalcViewActorLocation)<=200**2)):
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
    if distance2>radius**2 and not _shared_reach(pc,pickup,distance2,host if remote else pc):
        return False
    # A remote controller has no local viewport on the listen server.
    eye = pawn.GetPawnViewLocation() if remote else getattr(pc,"CalcViewLocation",pc.CalcViewActorLocation)
    if not _distance2(pawn.Location,eye)<=200**2:
        return False
    return (_reachable(pawn,pickup,base,eye)
            and item.MissionDenyPickup() is False and pickup.Pickupable_IsEnabled() is True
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
            sample = _sample(pc)
            attempts = 0
            unreadable = False
            for i,pickup in enumerate(batch):
                # A full box beside several players can require many collision
                # checks. Always make progress, then resume on the next pass.
                if i and monotonic()-now >= _BUDGET:
                    break
                self._offset = (start+i+1)%size
                if pickup is None:
                    continue
                try:
                    key = pickup._get_address()
                    if key in self._retry:
                        continue
                    # The closest eligible player gets one native request. BL2
                    # itself shares the resource with the team where appropriate.
                    for player,guest in _nearby(sample,pickup):
                        if _eligible(player,pickup,min(limit,_RADIUS),host=pc):
                            break
                    else:
                        continue
                except Exception:
                    # A single stale item should not starve the rest of the box.
                    # Abort the entire batch if the world itself changed.
                    unreadable = True
                    if not _current(get_pc(),identity):
                        break
                    continue
                if not _current(get_pc(),identity):
                    break
                if guest:
                    try:
                        valid = _roster(pc) and _guest(pc,guest)==player
                    except Exception:
                        valid = False
                        unreadable = True
                    if not valid:
                        sample = _sample(pc)
                        continue
                self._retry[key] = now+_COOLDOWN
                player.PickupPickupable(pickup,False)
                attempts += 1
                if (attempts>=_MAX_ATTEMPTS or i+1==len(batch) or monotonic()-now>=_BUDGET
                        or not _current(get_pc(),identity)):
                    break
                sample = _sample(pc)
            if attempts:
                return self._once(_ATTEMPT)
            if unreadable:
                return self._once(_ERROR)
        except Exception:
            # A stale UObject, a map load or a rejected call must not disrupt
            # the frame, expose internal details or trigger an alternate action.
            return self._once(_ERROR)
