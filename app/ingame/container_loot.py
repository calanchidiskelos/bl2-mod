"""Proximity pickup of loose resources and exposed contents of opened containers."""
from collections import Counter, OrderedDict
from math import isfinite
from time import monotonic

import auto_collect
from .coop import guest_pawn, member_pawn, valid_size


_INTERVAL = .20
_BUDGET = .00125
_COOLDOWN = 2.
_SCAN = 48
_MAX_ATTEMPTS = 3
_HINT_LIMIT = 24
_LANDING_WINDOW = 2.5
_RADIUS = 512.
_SHARE_RANGE = 262144.
_AMMO = frozenset(path for path in auto_collect._ALLOWED if path.startswith("gd_ammodrops."))
# BL2's drop names differ from the pool names. Normal and boss packs credit
# the same resource, regardless of the weapon currently in the player's hand.
_AMMO_POOLS = {
    path: "d_resourcepools.ammopools.ammo_"+pool+"_pool"
    for drop,pool in (
        ("assault_rifle_bullets","combat_rifle"), ("grenade_protean","grenade_protean"),
        ("patrol_smg_clip","patrol_smg"), ("repeater_pistol_clip","repeater_pistol"),
        ("shotgun_shells","combat_shotgun"), ("rocket_launcher","rocket_launcher"),
        ("sniper_rifle_cartridges","sniper_rifle"))
    for path in _AMMO if path.endswith("_"+drop)
}
_POOL_PATHS = frozenset(_AMMO_POOLS.values())
_HUD_AMMO = ((("Rockets","rocket_launcher"),("Gren","grenade_protean"),("SR","sniper_rifle")),
             (("AR","combat_rifle"),("SMG","patrol_smg"),("SG","combat_shotgun"),("Pistol","repeater_pistol")))
_ROCKET_POOL = "d_resourcepools.ammopools.ammo_rocket_launcher_pool"
_RESERVE_LIMIT = 64
_LIFETIME = 120.
_RESERVED = "Riserva munizioni · primo pacco in attesa di un nuovo controllo."
_NO_RESERVE = "Riserva munizioni inattiva · WeakPointer non disponibile. Resta attiva la raccolta vicina."
_REDEEM = "Riserva temporanea · richiesta di raccolta inviata a BL2."
_HEALING = frozenset(path for path in auto_collect._ALLOWED
                     if path.startswith("gd_buffdrinks."))
_ATTEMPT = "Risorse vicine · richiesta di raccolta inviata a BL2."
_ERROR = "Risorse vicine · raccolta non verificabile in questo momento."
_RESTORE = "Condivisione sospesa · ripristino non confermato. Se persiste, riavvia BL2."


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
    count = len(players)
    if local is None or not valid_size(host,count):
        return ()
    # Cross the SDK boundary once, only after validating the maximum length.
    players = tuple(players)
    if (len(players)!=count or local not in players or any(p is None for p in players)
            or len({p._get_address() for p in players})!=len(players)
            or local.Owner!=host or local.WorldInfo!=world or local.bDeleteMe
            or host.Pawn.Controller!=host or host.Pawn.PlayerReplicationInfo!=local):
        return ()
    return players


def _guest(host,identity,*,member=None):
    pawn = guest_pawn(host,identity) if member is None else member_pawn(host,identity,member)
    if pawn is None:
        return None
    pri = pawn.PlayerReplicationInfo
    if (pri.bSaveGameLoaded and not pri.bGFxMenuOpen and not pri.bIsSaving
            and not pawn.Controller.bReturningToMenu):
        return pawn.Controller


def _collectors(host):
    """Short-lived game-thread references. Refresh after each native pickup."""
    collectors = [(host,None)]
    roster = _roster(host)
    if not roster:
        return collectors
    local = host.PlayerReplicationInfo
    for pri in roster:
        if pri==local:
            continue
        try:
            owner = pri.Owner
            pawn = owner.Pawn if owner is not None else None
            if pawn is None:
                continue
            identity = pri._get_address(),owner._get_address(),pawn._get_address()
            if _guest(host,identity,member=pri)==owner:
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


def _ammo_pools(pc):
    """Index once per player and scan. Keep duplicate pools and defer native calls."""
    by_name = {}
    try:
        pools = pc.ResourcePoolManager.ResourcePools
        if len(pools)>64:
            return by_name
        for pool in pools:
            try:
                if pool is None or pool.Class.Name not in ("AmmoResourcePool","ResourcePool"):
                    continue
                name = pool.Definition._path_name().casefold()
                if name in _POOL_PATHS:
                    by_name.setdefault(name,[]).append(pool)
            except Exception:
                continue
    except Exception:
        pass
    return by_name


def _counts(pool):
    """Read effective limits only for the ammo being considered."""
    try:
        # The SDK may expose MaxValue as an attribute wrapper.
        try:
            value,limit = pool.CurrentValue,pool.MaxValue
        except (AttributeError,TypeError,RuntimeError):
            value = limit = None
        if type(value) not in (float,int):
            value = pool.GetCurrentValue()
        if type(limit) not in (float,int):
            limit = pool.GetMaxValue(False)
        if (type(value) in (float,int) and type(limit) in (float,int)
                and isfinite(value) and isfinite(limit) and value>=0 and limit>0):
            return value,limit
    except Exception:
        # Unknown layouts and invalidated SDK objects retain native checks.
        return None


def _full(pool):
    pair = _counts(pool)
    return bool(pair and pair[0]>=pair[1])


def _unique_counts(pools,name):
    # A second pool for the same resource makes both the HUD and need unknown.
    matches = pools.get(name,())
    if len(matches)==1:
        return _counts(matches[0])


def _ammo_line(pools,group):
    parts = []
    for label,suffix in group:
        pair = _unique_counts(pools,"d_resourcepools.ammopools.ammo_"+suffix+"_pool")
        value = "?"
        if pair and max(pair)<10000 and pair[1]>=1:
            value = f"{int(pair[0])}/{int(pair[1])}"
        parts.append(f"{label} {value}")
    return " ".join(parts)


def _permission(pc,pickup,path,capacity):
    """Check capacity before asking BL2 to process a pickup denial."""
    pool = _AMMO_POOLS.get(path)
    if pool:
        # HasRoomInInventoryFor may allow a pack even when its ammo is full.
        # Retrying that request repeatedly sends "Ammo full" to the client.
        if capacity is None:
            capacity = {}
        key = pc._get_address()
        if key not in capacity:
            capacity[key] = _ammo_pools(pc),{}
        by_name,full = capacity[key]
        if pool not in full:
            full[pool] = any(_full(entry) for entry in by_name.get(pool,()))
        if full[pool]:
            return False
    room = pc.HasRoomInInventoryFor(pickup)
    if room is not True:
        return False if room is False else None
    denied = pickup.DenyPickupAttempt(pc)
    return not denied if type(denied) is bool else None


def _eligible(pc,pickup,radius,*,host=None,waiting=None,capacity=None):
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
        # Outside direct reach, just like a player beyond the 512-unit shortlist.
        # Only another verified contact or a live reserve can supply this ally.
        return None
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
    allowed = _permission(pc,pickup,path,capacity)
    if waiting is not None and allowed is not None:
        # A permitted ammo request can fail silently. For other resources only
        # try a teammate on rejection, and respect private currency definitions.
        if path in _AMMO or (not allowed and (
                path in _HEALING or getattr(item.DefinitionData.ItemDefinition,"bUseCoopRange",None) is True)):
            waiting.append((path,item))
    return allowed is True


def _rotate(players,previous):
    if previous:
        for index,(_,who) in enumerate(players):
            if who==previous[1]:
                return players[index+1:]+players[:index+1]
    return players


def _beneficiary(sample,checked,pickup,path,previous=None,owner=None,capacity=None,*,nearby=(),radius=0.):
    """A full player reached the pack. Try a teammate who can use it."""
    host = sample[0][0][0]
    gri = getattr(host.WorldInfo,"GRI",None)
    if any(getattr(gri,"PotentialDuels",())) or any(getattr(gri,"ActiveDuels",())):
        return
    candidates = [owner] if owner and owner not in checked else []
    if _roster(host):
        candidates.extend(pair for pair in sample[0] if pair not in checked and pair!=owner)
    for player,guest in _rotate(candidates,previous):
        try:
            pawn = player.Pawn
            pri = getattr(player,"PlayerReplicationInfo",None)
            if ((pri is None and (player,guest)!=owner)
                    or pri is not None and (pri.bGFxMenuOpen or pri.bIsSaving or not pri.bSaveGameLoaded)
                    or getattr(player,"bReturningToMenu",False)):
                continue
            if path in _HEALING and pawn.GetHealth()>=pawn.GetMaxHealth():
                continue
            if (player,guest) in nearby:
                # Retain the direct contact checks, including walls. Only
                # out-of-reach allies (None) rely on the verified reserve.
                allowed = _eligible(player,pickup,radius,host=host,capacity=capacity)
                if allowed:
                    return player,guest
                if allowed is False:
                    continue
            if _permission(player,pickup,path,capacity):
                return player,guest
        except Exception:
            continue


class PartyPickup:
    """Let one native pickup share with the party. Restore before leaving the call."""
    def __init__(self,weak=None):
        self.stack = []
        self._weak = weak
        self._pending = []
        self._suspended = False
        self.shared_attempts = 0

    @staticmethod
    def _set(changes,obj,attr,old,value):
        if getattr(obj,attr)!=old:
            raise ValueError
        changes.append((obj,attr,old,value))
        setattr(obj,attr,value)
        if getattr(obj,attr)!=value:
            raise ValueError

    @staticmethod
    def _restore(changes):
        # A setter can raise after writing. Retain failed entries for end()
        # when rolling back an incomplete setup, and never undo a foreign edit.
        for index in reversed(range(len(changes))):
            obj,attr,old,value = changes[index]
            try:
                if getattr(obj,attr)==value:
                    setattr(obj,attr,old)
                    if getattr(obj,attr)!=old:
                        continue
                del changes[index]
            except Exception:
                continue
        return not changes

    def begin(self,get_pc,identity,player,pickup):
        changes = []
        self.stack.append(changes)
        if self._pending or self._suspended or identity is None or pickup is None:
            return
        try:
            host = get_pc()
            if not _current(host,identity) or host.WorldInfo.NetMode!=2:
                return
            source = _resource(host,pickup)
            if not source:
                return
            path,item,_ = source
            if item.MissionDenyPickup() is not False or pickup.Pickupable_IsEnabled() is not True:
                return
            gri = host.WorldInfo.GRI
            if any(getattr(gri,"PotentialDuels",())) or any(getattr(gri,"ActiveDuels",())):
                return
            definition = item.DefinitionData.ItemDefinition
            flag = getattr(definition,"bUseCoopRange",None)
            if type(flag) is not bool or (not flag and path not in _HEALING and path not in _AMMO):
                return
            # BL2 may check either end of a shared pickup. Expand only the
            # active controllers for this call, never the interaction radius.
            ranges = []
            for owner,guest in _collectors(host):
                if guest is None:
                    pri = owner.PlayerReplicationInfo
                    if (pri.bGFxMenuOpen or pri.bIsSaving or not pri.bSaveGameLoaded
                            or pri.bIsSpectator or pri.bOnlySpectator or pri.bBot
                            or pri.bIsInactive or pri.bFromPreviousLevel
                            or getattr(owner,"bReturningToMenu",False)):
                        continue
                before = getattr(owner,"CoopRange",None)
                if type(before) in (float,int) and isfinite(before) and before>0:
                    ranges.append((owner,before))
            if len(ranges)<2 or not any(owner==player for owner,_ in ranges):
                return
            if not flag:
                self._set(changes,definition,"bUseCoopRange",False,True)
            for owner,before in ranges:
                if before<_SHARE_RANGE:
                    self._set(changes,owner,"CoopRange",before,_SHARE_RANGE)
        except Exception:
            self._restore(changes)

    def end(self):
        if not self.stack:
            return
        changes = self.stack.pop()
        # A setter can throw once, including just after successfully writing.
        for _ in range(2):
            if self._restore(changes):
                return
        # Never retain a borrowed SDK object after the hook. Pause further
        # extensions until the exact unresolved fields are released.
        for obj,attr,old,value in changes:
            try:
                ref = self._weak(obj)
                if not callable(ref) or ref()!=obj:
                    raise ValueError
                self._pending.append((ref,attr,old,value))
            except Exception:
                self._suspended = True
        raise ValueError(_RESTORE)

    def recover(self):
        if not self.stack:
            for index in reversed(range(len(self._pending))):
                ref,attr,old,value = self._pending[index]
                try:
                    obj = ref()
                    if obj is None or self._restore([(obj,attr,old,value)]):
                        del self._pending[index]
                except Exception:
                    continue
        return not self._pending and not self._suspended

    def take(self,get_pc,identity,player,pickup,expected=None,slot=None):
        # SDK-initiated calls may not fire hooks. Nested guards are idempotent.
        if self.stack:
            return False
        if expected is None:
            expected = pickup.Inventory
        self.begin(get_pc,identity,player,pickup)
        try:
            # Eligibility and sharing invoke native callbacks. A different item
            # or an already claimed pack must never reach the pickup request.
            if (expected is None or pickup.Inventory!=expected or expected.MissionDenyPickup() is not False
                    or pickup.Pickupable_IsEnabled() is not True or not _current(get_pc(),identity)):
                return False
            source = _resource(player,pickup)
            if not source or source[1]!=expected:
                return False
            if slot is not None:
                live = get_pc().GetWillowGlobals().PickupList
                # Earlier requests can compact the snapshot by at most two
                # ordinary removals. Defer any wider reordering to a new scan.
                if not any(live[i]==pickup for i in range(min(slot,len(live)-1),
                                                         max(-1,slot-_MAX_ATTEMPTS),-1)):
                    return False
            extended = bool(self.stack[-1])
            player.PickupPickupable(pickup,False)
            if extended:
                self.shared_attempts += 1
            return True
        finally:
            self.end()


class ContainerLoot:
    """Only weak SDK references survive a tick. Never create ammo or write to inventories."""
    def __init__(self,weak=None):
        self._weak = weak
        self.party = PartyPickup(weak)
        self.on_pickup = None
        self._stats = dict(pickup_attempts=0,pickups=0,reserve_used=0)
        self._reset(None)

    def stats(self):
        return dict(self._stats,shared_attempts=self.party.shared_attempts)

    def _claim_refs(self,player,pickup):
        if self._weak_ok:
            try:
                return self._weak(player),self._weak(player.Pawn),self._weak(pickup)
            except Exception:
                pass

    def _record(self,refs,key,pending):
        self._stats["pickup_attempts"] += 1
        if not refs:
            return
        try:
            # A silent failure, deleted object or a teammate claiming the pack
            # cannot be credited to this collector. Never retry for telemetry.
            player,body,pickup = (ref() for ref in refs)
            if (player is None or body is None or pickup is None or player.bDeleteMe
                    or body.bDeleteMe or player.Pawn!=body or pickup._get_address()!=key
                    or pickup.PickedUpByActor not in (body,player)):
                return
            self._stats["pickups"] += 1
            if pending:
                self._stats["reserve_used"] += 1
            self._reserve.pop(key,None)
            self._unseen.discard(key)
            if self.on_pickup is not None:
                self.on_pickup(player)
            return True
        except Exception:
            pass

    def ammo_lines(self,host,owner,identity):
        """Private chat response. Count pending checks, never promise inventory."""
        try:
            if identity and _current(host,identity):
                for player,guest in _collectors(host):
                    if owner!=player:
                        continue
                    pools = _ammo_pools(owner)
                    note = "Reserve inactive."
                    if self._identity==identity and self._weak_ok:
                        now = monotonic()
                        pending = [row[5] for row in self._reserve.values()
                                   if row[4]==guest and row[0]>now]
                        rockets = sum(_AMMO_POOLS.get(path)==_ROCKET_POOL for path in pending)
                        note = f"Pending packs {len(pending)} | Rockets {rockets} | Map only"
                    return (*(_ammo_line(pools,group) for group in _HUD_AMMO),note)
        except Exception:
            pass
        return ("Ammo unavailable. Try again on foot outside menus.",)

    def _reset(self,identity):
        self._identity = identity
        self._next = 0.
        self._offset = 0
        self._retry = {}
        self._hints = OrderedDict()
        self._sweep_due = False
        self._next_tail = 0.
        self._last = OrderedDict()
        self._reserve = OrderedDict()
        self._unseen = set()
        self._size = self._left = 0
        self._weak_ok = callable(self._weak)
        self._checks = self._requests = 0
        self._reported = set()

    def prune(self,now):
        """Expire only private bookkeeping, never call the game or consume a pickup."""
        # Rotations are ordered by insertion time. Retire a bounded prefix.
        for _ in range(min(16,len(self._last))):
            key = next(iter(self._last))
            if self._last[key][0]>now:
                break
            del self._last[key]
        # Checking a reserved pack moves it to the end without renewing its
        # lifetime. Inspect the timestamps, at most 64, without resolving refs.
        expired = [key for key,row in self._reserve.items() if row[0]<=now]
        for key in expired:
            del self._reserve[key]
            self._unseen.discard(key)

    def summary(self,identity):
        if not identity or self._identity!=identity:
            return ""
        if not self._weak_ok:
            return _NO_RESERVE
        now = monotonic()
        count = sum(entry[0]>now for entry in self._reserve.values())
        return (f"Riserva munizioni · {count}/{_RESERVE_LIMIT} pacchi in attesa di verifica. "
                f"Verifiche {self._checks} · Richieste a BL2 {self._requests}. "
                "Riprovo per 2 minuti se il pacco resta in mappa.")

    def _hold(self,key,pickup,player,guest,path,item,now):
        if not self._weak_ok or key in self._reserve:
            return
        try:
            refs = self._weak(pickup),self._weak(item),self._weak(player.Pawn)
            if any(not callable(ref) for ref in refs):
                raise TypeError
        except ReferenceError:
            return
        except Exception:
            self._weak_ok = False
            self._reserve.clear()
            return
        self._reserve[key] = (now+_LIFETIME,*refs,guest,path)
        if len(self._reserve)>_RESERVE_LIMIT:
            # Evict an expired record first. Otherwise rotate the largest
            # personal share so one player cannot crowd out another's packs.
            rows = self._reserve.items()
            victim = next((k for k,row in rows if row[0]<=now),None)
            if victim is None:
                counts = Counter(row[4] for row in self._reserve.values())
                victim = max(rows,key=lambda pair:counts[pair[1][4]])[0]
            del self._reserve[victim]
            self._unseen.discard(victim)
        return True

    def _pending(self,pc,sample,key,pickup,now):
        # Only ever retry a pack present in the current bounded PickupList scan.
        # A weak reference alone may still resolve after manual collection.
        entry = self._reserve.pop(key)
        expires,ref,inventory,body,guest,path = entry
        if expires<=now or ref()!=pickup:
            return
        source = _resource(pc,pickup)
        if (not source or path not in _AMMO or source[0]!=path or source[1]!=inventory()
                or source[1].MissionDenyPickup() is not False
                or pickup.Pickupable_IsEnabled() is not True or pickup.Inventory!=source[1]):
            return
        pawn = body()
        if pawn is None or pawn.bDeleteMe or pawn.WorldInfo!=pc.WorldInfo:
            return
        owner = next((pair for pair in sample[0] if pair[1]==guest and pair[0].Pawn==pawn),None)
        if owner is None:
            # Saving, a menu or Fight For Your Life temporarily removes a guest
            # from the active sample. Never transfer a slot to a new character.
            members = _roster(pc)
            if not guest or members and not any(
                    pri._get_address()==guest[0] and pri.Owner is not None
                    and pri.Owner._get_address()==guest[1] and pri.Owner.Pawn==pawn
                    for pri in members):
                return
        self._reserve[key] = entry
        self._checks += 1
        if owner:
            return owner,path

    def _once(self,message):
        if message not in self._reported:
            self._reported.add(message)
            return message

    def _watch(self,slot,due):
        # A slot is a scheduling hint only. Do not retain the pickup, its
        # previous owner, or any permission across game-thread callbacks.
        self._hints[slot] = due,due+_LANDING_WINDOW
        self._hints.move_to_end(slot)
        if len(self._hints)>_HINT_LIMIT:
            self._hints.popitem(last=False)

    def _priority(self,size,start,width,now):
        # BL2 often appends drops while they are still in flight. Revisit a
        # bounded tail until they settle even if nobody moves or aims at them.
        if size>width and 0<self._size<size:
            for slot in range(max(self._size,size-8),size):
                self._watch(slot,now)
        priority = []
        for slot,(due,end) in tuple(self._hints.items()):
            if slot>=size or end<=now:
                del self._hints[slot]
            elif (not self._sweep_due and due<=now and len(priority)<4
                  and (slot-start)%size>=width):
                priority.append(slot)
        # A removal and a new drop can cancel out in the observed count.
        # Borrow a single slot from the regular slice on otherwise quiet passes.
        if (not priority and not self._sweep_due and now>=self._next_tail and self._size
                and size-1 not in self._hints and (size-1-start)%size>=width):
            priority.append(size-1)
            self._next_tail = now+.6
        return priority

    pressure = 0

    def update(self,get_pc,identity):
        if identity!=self._identity:
            self._reset(identity)
        if identity is None and not self.party._pending:
            return
        now = monotonic()
        if now<self._next:
            return
        self._next = now+_INTERVAL
        if not self.party.recover():
            return self._once(_RESTORE)
        if identity is None:
            return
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
                self._size = self._offset = self._left = 0
                self._hints.clear()
                self._sweep_due = False
                self._next_tail = 0.
                self._reserve.clear()
                self._unseen.clear()
                self._retry.clear()
                self._last.clear()
                return
            self._retry = {key:end for key,end in self._retry.items() if now<end}
            level = self.pressure
            width = min(size,(_SCAN,32,16)[level])
            start = self._offset%size
            priority = self._priority(size,start,width,now)
            if self._left<=0 or self._size!=size:
                self._size = self._left = size
                self._unseen = set(self._reserve)
            # Snapshot a bounded slice. A reserve retry also rechecks its live
            # slot immediately before calling BL2, in case the array changed.
            # Defer scanning more slots under pressure. The cursor, the reserve
            # and every native pickup check survive between slices.
            budget = (_BUDGET,.00095,.00065)[level]
            attempts_limit = (_MAX_ATTEMPTS,2,1)[level]
            slots = priority+[(start+i)%size for i in range(width-len(priority))]
            batch = tuple(live[slot] for slot in slots)
            sample = _sample(pc)
            capacity = {}
            attempts = 0
            unreadable = checked = held = redeemed = ammo = False
            for i,pickup in enumerate(batch):
                # Even when the roster alone consumes the budget, skip up to
                # eight distant entries. Never insist on a second costly trace.
                if i and (checked or i>=8) and monotonic()-now >= budget:
                    self._next = now+.08
                    break
                slot = slots[i]
                # If a costly priority check consumes the budget, the next
                # tick must resume the full sweep, even under continuous fire.
                self._sweep_due = i<len(priority)
                if self._sweep_due:
                    if slot in self._hints:
                        self._hints.move_to_end(slot)
                else:
                    self._offset = (slot+1)%size
                    self._left -= 1
                if pickup is None:
                    continue
                try:
                    key = pickup._get_address()
                    pending = None
                    if key in self._reserve:
                        self._unseen.discard(key)
                        # A previous request can compact or reorder the list.
                        # Defer shifted packs until their correct slot is seen.
                        if attempts:
                            current = pc.GetWillowGlobals().PickupList
                            if slot>=len(current) or current[slot]!=pickup:
                                continue
                        checked = True
                        pending = self._pending(pc,sample,key,pickup,now)
                    if key in self._retry:
                        continue
                    nearby = list(_nearby(sample,pickup))
                    if not nearby and not pending:
                        continue
                    checked = True
                    expected = getattr(pickup,"Inventory",None)
                    if expected is None:
                        continue
                    # Rotate a persistent pickup after a silent rejection.
                    # A new pickup still goes to the nearest eligible player.
                    previous = self._last.get(key)
                    if previous and previous[0]<=now:
                        previous = None
                    # Reserved packs use one rotation across the whole party.
                    # Keep the shortlist to recheck direct paths even when
                    # only the player who reserved the pack is nearby.
                    contacts = () if pending else _rotate(nearby,previous)
                    deferred = None
                    checked_players = []
                    for player,guest in contacts:
                        waiting = []
                        try:
                            allowed = _eligible(player,pickup,min(limit,_RADIUS),host=pc,
                                                waiting=waiting,capacity=capacity)
                            if allowed is None:
                                continue
                            if waiting and deferred is None:
                                deferred = player,guest,*waiting[0]
                            if allowed:
                                break
                        except Exception:
                            unreadable = True
                            if not _current(get_pc(),identity):
                                return self._once(_ERROR)
                        checked_players.append((player,guest))
                    else:
                        if not deferred and not pending:
                            continue
                        owner,path = pending or (None,deferred[2])
                        alternate = _beneficiary(sample,checked_players,pickup,path,previous,owner,capacity,
                                                 nearby=nearby if pending else (),radius=min(limit,_RADIUS))
                        if alternate is None:
                            if deferred and path in _AMMO:
                                ammo = True
                                if self._hold(key,pickup,*deferred,now):
                                    held = True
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
                        capacity.clear()
                        continue
                # Save weak identities before BL2 can invalidate them. A normal
                # SDK return is not proof that a pack really was consumed.
                if deferred and deferred[2] in _AMMO:
                    self._hold(key,pickup,*deferred,now)
                refs = self._claim_refs(player,pickup)
                self._retry[key] = now+_COOLDOWN
                if not self.party.take(get_pc,identity,player,pickup,expected,slot):
                    self._retry.pop(key,None)
                    self._reserve.pop(key,None)
                    continue
                if self._record(refs,key,pending):
                    self._hints.pop(slot,None)
                elif size>width:
                    # Native success can be silent. Recheck live eligibility
                    # after the normal cooldown, never issue a second claim now.
                    self._watch(slot,now+_COOLDOWN)
                if pending:
                    self._requests += 1
                    redeemed = True
                if deferred and deferred[2] in _AMMO:
                    ammo = True
                self._last[key] = (now+30.,guest)
                self._last.move_to_end(key)
                if len(self._last)>256:
                    self._last.popitem(last=False)
                attempts += 1
                if i+1==len(batch) or not _current(get_pc(),identity):
                    break
                if attempts>=attempts_limit or monotonic()-now>=budget:
                    self._next = now+.08
                    break
                sample = _sample(pc)
                capacity.clear()
            if self._left<=0:
                for key in self._unseen:
                    self._reserve.pop(key,None)
            if ammo and not self._weak_ok:
                note = self._once(_NO_RESERVE)
                if note:
                    return note
            if redeemed:
                return self._once(_REDEEM)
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
