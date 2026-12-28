"""Read-only, game-thread AI damage diagnostics. Never keep SDK objects or names."""
from dataclasses import dataclass
from math import isfinite

_MAX = (1 << 31) - 1
_DEPTH = 16
_LIMIT = 100000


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

    def finish(self,target,before,after,protected):
        hp = _loss(before[0],after[0])
        shield = _loss(before[1],after[1])
        if hp or shield:
            self.applied += 1
            self.hp = min(_MAX,self.hp+hp)
            self.shield = min(_MAX,self.shield+shield)
        elif protected:
            self.protected += 1
        else:
            self.flat += 1
            self.run = self.run+1 if target==self.last else 1
            self.last = target
            self.streak = max(self.streak,self.run)
            return
        self.run = 0

    def wire(self,ping):
        unknown = self.events-self.applied-self.protected-self.flat
        return [self.events,self.applied,self.protected,self.flat,unknown,
                round(self.raw),round(self.hp),round(self.shield),ping,self.streak]


@dataclass
class _Hit:
    target: int
    row: _Row
    before: tuple
    protected: bool


class DamageWindow:
    """One host performance window. Pair even ignored or nested native calls."""
    def __init__(self):
        self.rows = [None]*4
        self.stack = []
        self.overflow = 0

    def begin(self,pawn,args,presence):
        if len(self.stack)>=_DEPTH:
            self.overflow += 1
            for hit in self.stack:
                if hit:
                    hit.before = None
            return
        self.stack.append(None)
        row = None
        try:
            if not presence or not presence.tags:
                return
            target = pawn._get_address()
            if not target:
                return
            # An inner event on the same AI also changes the outer snapshot.
            # Attribute only the inner delta, even for unattributed or healing events.
            for hit in self.stack:
                if hit and hit.target==target:
                    hit.before = None
            damage = _amount(args.Damage)
            if not damage or pawn.Class.Name!="WillowAIPawn" or pawn.bDeleteMe:
                return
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
            index = presence.slots.index(address)
            row = self.rows[index]
            if not row or row.tag!=tag:
                row = self.rows[index] = _Row(tag)
            if row.events>=_LIMIT:
                return
            row.events += 1
            row.raw = min(_MAX,row.raw+damage)
            before = _snapshot(pawn)
            if before is None or before[0][1]<=0:
                row.run = 0
                return
            protected = bool(pawn.bIsInvulnerable or not pawn.bCanBeDamaged)
            self.stack[-1] = _Hit(target,row,before,protected)
        except Exception:
            # A transient SDK read must not affect BL2 or the other guests.
            if row:
                row.run = 0

    def end(self,pawn):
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
                    hit.row.finish(hit.target,hit.before,after,hit.protected)
                    return
        except Exception:
            pass
        # A despawned actor or replaced pool is not proof of zero damage.
        hit.row.run = 0

    def packet(self,presence,report):
        """Use the same anonymous seats and ping sample as the host heartbeat."""
        try:
            if (not presence or not presence.packet or presence.zone[0]!=report["zone"]
                    or len(presence.tags)+1!=report["players"] or len(presence.slots)!=4):
                return
            out = [1]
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
