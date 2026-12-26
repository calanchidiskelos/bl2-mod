"""Proximity pickup of loose resources and exposed contents of opened containers."""
from collections import OrderedDict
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
_AMMO = frozenset(path for path in auto_collect._ALLOWED if path.startswith("gd_ammodrops."))
_RESERVE_LIMIT = 64
_LIFETIME = 120.
_RESERVED = "Munizioni · pacco in attesa di spazio nella riserva temporanea."
_REDEEM = "Riserva temporanea · richiesta di raccolta inviata a BL2."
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


def _resource(pc,pickup):
    if (pickup is None or pickup.bDeleteMe or pickup.Class.Name!="WillowPickup"
            or pickup.WorldInfo!=pc.WorldInfo
            or pickup.bHidden or not pickup.bPickupable or pickup.PickedUpByActor is not None
            or pickup.bIsMissionItem or pickup.bIsMissionDirector or pickup.bCostsToPickUp):
        return None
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
    if path in auto_collect._ALLOWED:
        return path,item,base


def _eligible(pc,pickup,radius,*,host=None,waiting=None):
    source = _resource(pc,pickup)
    if not source:
        return False
    path,item,base = source
    pawn,pos = pc.Pawn,pickup.Location
    # The sphere stays centred on the pawn, regardless of camera rotation.
    remote = host is not None and host!=pc
    distance2 = _distance2(pawn.Location,pos)
    if not (distance2<=_RADIUS**2 and isfinite(radius) and radius>0
            and (remote or _distance2(pawn.Location,pc.CalcViewActorLocation)<=200**2)):
        return False
    if distance2>radius**2 and not _shared_reach(pc,pickup,distance2,host if remote else pc):
        return False
    # A remote controller has no local viewport on the listen server.
    eye = pawn.GetPawnViewLocation() if remote else getattr(pc,"CalcViewLocation",pc.CalcViewActorLocation)
    if not _distance2(pawn.Location,eye)<=200**2:
        return False
    if (not _reachable(pawn,pickup,base,eye) or item.MissionDenyPickup() is not False
            or pickup.Pickupable_IsEnabled() is not True):
        return False
    if path in _HEALING and pawn.GetHealth()>=pawn.GetMaxHealth():
        if waiting is not None:
            waiting.append((path,item))
        return False
    denied = pickup.DenyPickupAttempt(pc)
    room = pc.HasRoomInInventoryFor(pickup)
    if waiting is not None and path in _AMMO and (room is False or denied is True):
        waiting.append((path,item))
    return denied is False and room is True


def _beneficiary(sample,nearby,pickup,path):
    """A full player reached the pack. Try a teammate who can use it."""
    host = sample[0][0][0]
    gri = getattr(host.WorldInfo,"GRI",None)
    if (not _roster(host) or any(getattr(gri,"PotentialDuels",()))
            or any(getattr(gri,"ActiveDuels",()))):
        return
    for player,guest in sample[0]:
        if (player,guest) in nearby:
            continue
        try:
            pawn = player.Pawn
            pri = player.PlayerReplicationInfo
            if (pri.bGFxMenuOpen or pri.bIsSaving or not pri.bSaveGameLoaded
                    or getattr(player,"bReturningToMenu",False)):
                continue
            if path in _HEALING and pawn.GetHealth()>=pawn.GetMaxHealth():
                continue
            if (pickup.DenyPickupAttempt(player) is False
                    and player.HasRoomInInventoryFor(pickup) is True):
                return player,guest
        except Exception:
            continue


class PartyPickup:
    """Let one native pickup share with the party. Restore before leaving the call."""
    def __init__(self):
        self.stack = []

    def begin(self,get_pc,identity,player,pickup):
        changes = []
        self.stack.append(changes)
        if identity is None or pickup is None:
            return
        try:
            host = get_pc()
            if not _current(host,identity) or host.WorldInfo.NetMode!=2:
                return
            source = _resource(host,pickup)
            if not source:
                return
            path,item,_ = source
            if (path not in _AMMO and path not in _HEALING
                    or item.MissionDenyPickup() is not False or pickup.Pickupable_IsEnabled() is not True):
                return
            members = _roster(host)
            if not members or not any(pri.Owner==player for pri in members):
                return
            if player!=host and not any(owner==player for owner,_ in _collectors(host)):
                return
            gri = host.WorldInfo.GRI
            if any(getattr(gri,"PotentialDuels",())) or any(getattr(gri,"ActiveDuels",())):
                return
            definition = item.DefinitionData.ItemDefinition
            flag = getattr(definition,"bUseCoopRange",None)
            if type(flag) is not bool:
                return
            # Keep distance changes local to this controller and this call.
            # Do not change PlayerInteractionDistance or pull in distant loot.
            before = player.CoopRange
            if not isfinite(before) or before<=0:
                return
            if not flag:
                changes.append((definition,"bUseCoopRange",False,True))
                definition.bUseCoopRange = True
            if before<262144.:
                changes.append((player,"CoopRange",before,262144.))
                player.CoopRange = 262144.
        except Exception:
            # Optional SDK properties can be absent or read-only. Preserve BL2's
            # ordinary pickup and let the paired cleanup restore any first change.
            return

    def end(self):
        if not self.stack:
            return
        failed = False
        for obj,attr,old,value in reversed(self.stack.pop()):
            try:
                if getattr(obj,attr)==value:
                    setattr(obj,attr,old)
                    failed |= getattr(obj,attr)!=old
            except Exception:
                failed = True
        if failed:
            raise ValueError("Ripristino della condivisione non confermato.")

    def take(self,get_pc,identity,player,pickup,expected=None):
        # SDK-initiated calls may not fire hooks. Nested guards are idempotent.
        if expected is None:
            expected = pickup.Inventory
        self.begin(get_pc,identity,player,pickup)
        try:
            # Eligibility and sharing invoke native callbacks. A different item
            # or an already claimed pack must never reach the pickup request.
            source = _resource(player,pickup)
            if not source or source[1]!=expected:
                return False
            player.PickupPickupable(pickup,False)
            return True
        finally:
            self.end()


class ContainerLoot:
    """Only weak SDK references survive a tick. Never create ammo or write to inventories."""
    def __init__(self,weak=None):
        self._weak = weak
        self.party = PartyPickup()
        self._reset(None)

    def _reset(self,identity):
        self._identity = identity
        self._next = 0.
        self._offset = 0
        self._retry = {}
        self._last = OrderedDict()
        self._reserve = OrderedDict()
        self._due = 0.
        self._reported = set()

    def summary(self,identity):
        if not identity or self._identity!=identity or not self._weak:
            return ""
        now = monotonic()
        count = sum(entry[0]>now for entry in self._reserve.values())
        return (f"Riserva munizioni · {count}/{_RESERVE_LIMIT} pacchi in attesa di verifica. "
                "Riprovo per 2 minuti nella stessa mappa se il pacco esiste e BL2 consente la raccolta.")

    def _hold(self,key,pickup,player,guest,path,item,now):
        if not self._weak:
            return
        prev = self._reserve.get(key)
        if prev and prev[0]>now and prev[1]()==pickup and prev[2]()==item:
            return
        self._reserve[key] = (now+_LIFETIME,self._weak(pickup),self._weak(item),
                              self._weak(player.Pawn),guest,path)
        self._reserve.move_to_end(key)
        if len(self._reserve)>_RESERVE_LIMIT:
            self._reserve.popitem(last=False)
        return True

    def _redeem(self,pc,get_pc,identity,now):
        # One real pack per pass. Another player can still take it normally.
        # Only the character who reached it while full may redeem it from afar.
        key,entry = self._reserve.popitem(last=False)
        expires,ref,inventory,body,guest,path = entry
        if expires<=now:
            return
        pickup = ref()
        source = _resource(pc,pickup)
        if (not source or path not in _AMMO or source[0]!=path or source[1]!=inventory()
                or pickup._get_address()!=key or source[1].MissionDenyPickup() is not False
                or pickup.Pickupable_IsEnabled() is not True):
            return
        player = pc
        if guest:
            player = _guest(pc,guest) if _roster(pc) else None
        if player is None or player.Pawn!=body():
            return
        if key in self._retry:
            self._reserve[key] = entry
            return
        if (player.HasRoomInInventoryFor(pickup) is not True
                or pickup.DenyPickupAttempt(player) is not False):
            other = _beneficiary((_collectors(pc),()),[(player,guest)],pickup,path)
            if not other:
                self._reserve[key] = entry
                return
            player,guest = other
        if (not _current(get_pc(),identity)
                or guest and (not _roster(pc) or _guest(pc,guest)!=player)
                or ref()!=pickup or pickup.bDeleteMe or pickup.PickedUpByActor is not None
                or pickup.Inventory!=inventory()):
            return
        self._retry[key] = now+_COOLDOWN
        if not self.party.take(get_pc,identity,player,pickup,source[1]):
            self._retry.pop(key,None)
            return
        # A native request can fail silently. Check the same weak reference later.
        self._reserve[key] = entry
        return True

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
                self._reserve.clear()
                self._last.clear()
                return
            self._retry = {key:end for key,end in self._retry.items() if now<end}
            if self._reserve and now>=self._due:
                self._due = now+.35
                try:
                    if self._redeem(pc,get_pc,identity,now):
                        return self._once(_REDEEM)
                except Exception:
                    # A vanished weak reference must not suspend nearby pickups.
                    if not _current(get_pc(),identity):
                        return
            # BL2 removes collected entries immediately. Never index its
            # mutable array again after the first request in this pass.
            start = self._offset%size
            batch = tuple(live[(start+i)%size] for i in range(min(size,_SCAN)))
            sample = _sample(pc)
            attempts = 0
            unreadable = checked = held = False
            for i,pickup in enumerate(batch):
                # Even when the roster alone consumes the budget, skip up to
                # eight distant entries. Never insist on a second costly trace.
                if i and (checked or i>=8) and monotonic()-now >= _BUDGET:
                    self._next = now+.08
                    break
                self._offset = (start+i+1)%size
                if pickup is None:
                    continue
                try:
                    key = pickup._get_address()
                    if key in self._retry:
                        continue
                    nearby = list(_nearby(sample,pickup))
                    if not nearby:
                        continue
                    checked = True
                    expected = getattr(pickup,"Inventory",None)
                    if expected is None:
                        continue
                    # Rotate a persistent pickup after a silent rejection.
                    # A new pickup still goes to the nearest eligible player.
                    previous = self._last.get(key)
                    if previous and previous[0]>now:
                        for index,(_,who) in enumerate(nearby):
                            if who==previous[1]:
                                nearby = nearby[index+1:]+nearby[:index+1]
                                break
                    deferred = None
                    for player,guest in nearby:
                        waiting = []
                        try:
                            if _eligible(player,pickup,min(limit,_RADIUS),host=pc,waiting=waiting):
                                break
                            if waiting and deferred is None:
                                deferred = player,guest,*waiting[0]
                        except Exception:
                            unreadable = True
                            if not _current(get_pc(),identity):
                                return self._once(_ERROR)
                    else:
                        if not deferred:
                            continue
                        path = deferred[2]
                        if path in _AMMO and self._hold(key,pickup,*deferred,now):
                            held = True
                        alternate = _beneficiary(sample,nearby,pickup,path)
                        if alternate is None:
                            continue
                        player,guest = alternate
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
                if not self.party.take(get_pc,identity,player,pickup,expected):
                    self._retry.pop(key,None)
                    continue
                self._last[key] = (now+30.,guest)
                self._last.move_to_end(key)
                if len(self._last)>256:
                    self._last.popitem(last=False)
                attempts += 1
                if i+1==len(batch) or not _current(get_pc(),identity):
                    break
                if attempts>=_MAX_ATTEMPTS or monotonic()-now>=_BUDGET:
                    self._next = now+.08
                    break
                sample = _sample(pc)
            if attempts:
                return self._once(_ATTEMPT)
            if held:
                return self._once(_RESERVED)
            if unreadable:
                return self._once(_ERROR)
        except Exception:
            # A stale UObject, a map load or a rejected call must not disrupt
            # the frame, expose internal details or trigger an alternate action.
            return self._once(_ERROR)
