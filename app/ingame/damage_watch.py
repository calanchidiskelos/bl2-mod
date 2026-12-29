"""Game-thread AI damage diagnostics. Retain only counters and short-lived weak handles."""
from dataclasses import dataclass, field
from enum import IntEnum
from math import isfinite

from .gear_rewards import _family, _path

_MAX = (1 << 31) - 1
_DEPTH = 16
_LIMIT = 100000
_TARGETS = 16
_BATCHES = 16  # Per guest and tick, not per shot.
_FAMILIES = {"pistol":1,"rifle":2,"smg":3,"shotgun":4,"sniper":5,"launcher":6}
# WillowDamageTypeDefinition.EDamageType -> fixed Monitor vocabulary.
# Impact is not necessarily a bullet. Healing does not represent an attack.
_TYPES = (0,4,5,2,6,9,None,10)
_TYPE_NAMES = {"DAMAGE_TYPE_"+name:i for i,name in enumerate((
    "Unknown","Incindiary","Shock","Explosive","Corrosive","Impact","Healing","Amp"))}


def _native_type(value):
    if type(value) is int or isinstance(value,IntEnum):
        return int(value)
    if value is None:
        return 0
    name = getattr(value,"name",None)
    if type(name) is str:
        return _TYPE_NAMES.get(name)


def _damage_type(args):
    try:
        value = _native_type(getattr(args,"DType",None))
        if value==0:
            pipeline = args.Pipeline
            definition = getattr(pipeline,"WillowDamageTypeDef",None)
            if definition is None:
                definition = pipeline.DamageTypeDef
            value = _native_type(definition.DamageType)
        if value is not None and 0<=value<len(_TYPES):
            return _TYPES[value]
    except Exception:
        pass
    return 0


def _weapon(actor,args):
    # A held weapon is context only. A DoT or projectile can outlive a swap.
    try:
        causer = args.DamageCauser
        if causer.Class.Name!="WillowWeapon":
            causer = None
    except Exception:
        causer = None
    try:
        gun = causer if causer is not None else actor.Pawn.Weapon
        if gun.Class.Name=="WillowWeapon" and not gun.bDeleteMe:
            return _FAMILIES.get(_family(_path(gun.DefinitionData.BalanceDefinition)),0)
    except Exception:
        pass
    return 0


def _flag(value):
    if type(value) is bool or type(value) is int and value in (0,1):
        return bool(value)


def _protected(pawn):
    try:
        immune = _flag(getattr(pawn,"bIsInvulnerable",None))
        vulnerable = _flag(getattr(pawn,"bCanBeDamaged",None))
        if immune is True or vulnerable is False:
            return True
        if immune is False and vulnerable is True:
            return False
    except Exception:
        pass


def _hostile(pawn,actor):
    try:
        guest = actor.Pawn
        if (guest.Class.Name=="WillowPlayerPawn" and not guest.bDeleteMe
                and guest.Controller==actor and guest.WorldInfo==pawn.WorldInfo):
            return _flag(pawn.IsEnemy(guest))
    except Exception:
        pass


def _amount(value):
    if type(value) not in (float,int) or not isfinite(value) or value<0:
        raise ValueError
    return value


def _pool(resource):
    data = resource.Data
    if data is None:
        return None
    key = data._get_address()
    if not key:
        raise ValueError
    return key,_amount(data.CurrentValue)


def _snapshot(pawn):
    if pawn.bDeleteMe:
        return
    health = _pool(pawn.HealthPool)
    if not health:
        return
    return health,_pool(pawn.ShieldArmor)


def _loss(before,after):
    if before is None and after is None:
        return 0.
    if not before or not after or before[0]!=after[0]:
        raise ValueError
    return max(0.,before[1]-after[1])


@dataclass
class _Row:
    tag: int
    events: int = 0
    applied: int = 0
    protected: int = 0
    flat: int = 0
    raw: float = 0.
    hp: float = 0.
    shield: float = 0.
    streak: int = 0
    last: int = 0
    run: int = 0
    through: int = 0
    run_family: int = 0
    run_damage: int = 0
    friendly: int = 0
    zero: int = 0
    late: int = 0
    family: int = 0
    damage: int = 0
    pending: list = field(default_factory=list)

    def applied_now(self,before,after):
        hp = _loss(before[0],after[0])
        shield = _loss(before[1],after[1])
        if hp or shield:
            self.applied += 1
            self.hp = min(_MAX,self.hp+hp)
            self.shield = min(_MAX,self.shield+shield)
            return True
        return False

    def settle(self,batch):
        result = batch.probe.result
        if result=="flat":
            self.flat += batch.count
            # Ordinals keep gains, unconfirmed hits and intervening targets
            # from joining two runs, even across consecutive tick boundaries.
            if batch.target!=self.last or batch.first!=self.through+1:
                self.run = 0
                self.run_family,self.run_damage = batch.family,batch.damage
            else:
                if batch.family!=self.run_family:
                    self.run_family = 0
                if batch.damage!=self.run_damage:
                    self.run_damage = 0
            self.run += batch.count
            self.last = batch.target
            self.through = batch.first+batch.count-1
            if self.run>self.streak:
                self.streak = self.run
                self.family,self.damage = self.run_family,self.run_damage
        elif result=="protected":
            self.protected += batch.count
        elif result=="late":
            self.late += 1

    def wire(self,ping):
        unknown = self.events-self.applied-self.protected-self.flat-self.friendly-self.late
        return [self.events,self.applied,self.protected,self.flat,unknown,
                round(self.raw),round(self.hp),round(self.shield),ping,self.streak,
                self.friendly,self.zero,self.late,self.family,self.damage]


@dataclass
class _Hit:
    target: int
    row: _Row
    before: tuple
    protected: bool | None
    controller: int
    pri: int
    level: int
    ordinal: int
    damage: int


@dataclass
class _Probe:
    ref: object
    level: int
    before: tuple
    intervened: bool = False
    changed: bool = False
    result: str = ""

    def check(self,target,presence):
        if self.changed or presence.zone[1]!=self.level:
            return
        pawn = self.ref()
        if (pawn is None or pawn._get_address()!=target or pawn.bDeleteMe
                or pawn.Class.Name!="WillowAIPawn" or pawn.WorldInfo.NetMode!=2
                or pawn.WorldInfo.CommittedPersistentLevel._get_address()!=self.level):
            return
        after = _snapshot(pawn)
        if after is None:
            return
        hp = _loss(self.before[0],after[0])
        shield = _loss(self.before[1],after[1])
        if hp or shield:
            # A later drop is only a correlation. Never add its amount or
            # assign it to any guest when another event touched this target.
            if not self.intervened:
                self.result = "late"
        elif self.before==after:
            protected = _protected(pawn)
            if protected is not None:
                self.result = "protected" if protected else "flat"


@dataclass
class _Batch:
    probe: _Probe
    target: int
    first: int
    family: int
    damage: int
    count: int = 1


class DamageWindow:
    """One host performance window. Pair even ignored or nested native calls."""
    def __init__(self):
        self.rows = [None]*4
        self.stack = []
        self.overflow = 0
        self.probes = {}

    def begin(self,pawn,args,presence):
        if len(self.stack)>=_DEPTH:
            self.overflow += 1
            for probe in self.probes.values():
                probe.changed = True
            for hit in self.stack:
                if hit:
                    hit.before = None
            return
        self.stack.append(None)
        try:
            target = pawn._get_address()
            if not target:
                return
            probe = self.probes.get(target)
            if probe is not None:
                probe.intervened = True
            # An inner event on the same AI also changes the outer snapshot.
            # Attribute only the inner delta, even for unattributed or healing events.
            for hit in self.stack:
                if hit and hit.target==target:
                    hit.before = None
            if not presence or not presence.tags or pawn.Class.Name!="WillowAIPawn" or pawn.bDeleteMe:
                return
            damage = _amount(args.Damage)
            actor = args.InstigatedBy
            if not actor or actor.Class.Name!="WillowPlayerController" or actor.bDeleteMe:
                return
            pri = actor.PlayerReplicationInfo
            address = pri._get_address()
            tag = presence.tags.get(address)
            if not tag or pri.Owner!=actor:
                return
            world = pawn.WorldInfo
            if (actor.WorldInfo!=world or world.NetMode!=2
                    or world.CommittedPersistentLevel._get_address()!=presence.zone[1]):
                return
            dtype = _damage_type(args)
            if dtype is None:
                return
            index = presence.slots.index(address)
            row = self.rows[index]
            if not row or row.tag!=tag:
                row = self.rows[index] = _Row(tag)
            if not damage:
                row.zero = min(_LIMIT,row.zero+1)
                return
            if row.events>=_LIMIT:
                return
            row.events += 1
            row.raw = min(_MAX,row.raw+damage)
            before = _snapshot(pawn)
            if before is None or before[0][1]<=0:
                return
            if probe is not None and probe.before!=before:
                probe.changed = True
            self.stack[-1] = _Hit(target,row,before,_protected(pawn),actor._get_address(),
                                  address,presence.zone[1],row.events,dtype)
        except Exception:
            # A transient SDK read must not affect BL2 or the other guests.
            pass

    def end(self,pawn,sdk=None,args=None):
        if self.overflow:
            self.overflow -= 1
            return
        hit = self.stack.pop() if self.stack else None
        if hit is None:
            return
        try:
            if hit.before is not None and pawn._get_address()==hit.target:
                after = _snapshot(pawn)
                if after is not None:
                    if hit.row.applied_now(hit.before,after):
                        probe = self.probes.get(hit.target)
                        if probe is not None:
                            probe.changed = True
                        return
                    protected = _protected(pawn)
                    if hit.protected is True or protected is True:
                        hit.row.protected += 1
                        return
                    # Only zero-loss events require an allegiance query. Read
                    # the causer (an optional interface) only for a candidate.
                    actor = args.InstigatedBy
                    if (not hit.controller or actor._get_address()!=hit.controller or actor.bDeleteMe
                            or actor.Class.Name!="WillowPlayerController" or actor.WorldInfo!=pawn.WorldInfo
                            or actor.PlayerReplicationInfo._get_address()!=hit.pri
                            or actor.PlayerReplicationInfo.Owner!=actor):
                        return
                    hostile = _hostile(pawn,actor)
                    if hostile is False:
                        hit.row.friendly += 1
                    elif (hostile is True and hit.protected is False and protected is False
                          and after==hit.before):
                        self._defer(pawn,hit,sdk,_weapon(actor,args))
        except Exception:
            # A despawned actor or replaced pool is not proof of zero damage.
            pass

    def _defer(self,pawn,hit,sdk,family):
        queue = hit.row.pending
        probe = self.probes.get(hit.target)
        if probe is not None:
            if probe.changed or probe.level!=hit.level or probe.before!=hit.before:
                return
            if queue and queue[-1].probe is probe:
                last = queue[-1]
                if last.first+last.count==hit.ordinal:
                    last.count += 1
                    if last.family!=family:
                        last.family = 0
                    if last.damage!=hit.damage:
                        last.damage = 0
                    return
        if len(queue)>=_BATCHES:
            return
        if probe is None:
            if sdk is None or len(self.probes)>=_TARGETS:
                return
            probe = self.probes[hit.target] = _Probe(sdk.weak(pawn),hit.level,hit.before)
            probe.intervened = any(outer and outer.target==hit.target for outer in self.stack)
        queue.append(_Batch(probe,hit.target,hit.ordinal,family,hit.damage))

    def advance(self,presence):
        """Resolve a bounded set once, before rotating the ten-second window."""
        if not self.probes:
            return
        for target,probe in self.probes.items():
            try:
                probe.check(target,presence)
            except Exception:
                pass
        self.probes.clear()
        for i,row in enumerate(self.rows):
            if not row or not row.pending:
                continue
            try:
                if presence.tags.get(presence.slots[i])==row.tag:
                    for batch in sorted(row.pending,key=lambda b:b.first):
                        row.settle(batch)
            except Exception:
                pass
            row.pending.clear()

    def packet(self,presence,report):
        """Use the same anonymous seats and ping sample as the host heartbeat."""
        try:
            if (not presence or not presence.packet or presence.zone[0]!=report["zone"]
                    or len(presence.tags)+1!=report["players"] or len(presence.slots)!=4):
                return
            out = [2]
            for i,address in enumerate(presence.slots):
                if address is None:
                    out.append(None)
                    continue
                tag = presence.tags[address]
                row = self.rows[i]
                if row is None or row.tag!=tag:
                    row = _Row(tag)
                out.append(row.wire(report["pings"][i][0]))
            return out
        except Exception:
            return
