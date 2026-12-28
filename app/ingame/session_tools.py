"""Process-local, anonymous counters and independent game-thread service retries."""
from collections import Counter, deque
from time import monotonic, monotonic_ns


def connections_ready(world,players):
    """Check the listen server's visible connection counts without retaining peers."""
    game = world.Game
    if (world.NetMode not in (0,2) or game.NumPlayers!=len(players)
            or game.TravelCountdownTime
            or getattr(game,"TravelPostCountdownTime",0) or len(world.PreparingLevelNames)
            or any(getattr(game,name,0) for name in (
                "NumTravellingPlayers","NumPendingPlayers","NumSpectators","NumBots"))):
        return False
    # Some builds do not expose the driver's connection list. When available,
    # the local controller is the sole player without a client connection.
    connections = getattr(getattr(world,"NetDriver",None),"ClientConnections",None)
    return connections is None or len(connections)==len(players)-1


def active_guests(host, world, members):
    """Pace only our extra slots. Never change matchmaking or native scaling."""
    if host is None or host.Team.TeamIndex!=2 or world.NetMode!=2:
        return None
    count = sum(1 for _ in _playing(host,world,members))
    return count if 0<=count<=4 else None


def _playing(host,world,members):
    for pri in members:
        if pri==host:
            continue
        if (pri is None or pri.bIsSpectator or pri.bOnlySpectator
                or pri.bBot or pri.bDeleteMe or pri.bFromPreviousLevel or pri.bIsInactive
                or not pri.bSaveGameLoaded or pri.bIsSaving or pri.bGFxMenuOpen
                or pri.InjuredState or pri.InjuredDeadState or pri.Team is None or pri.Team.TeamIndex!=0):
            continue
        pc = pri.Owner
        if (pc is None or pc.bDeleteMe or pc.WorldInfo!=world or pc.PlayerReplicationInfo!=pri
                or pc.bCinematicMode or pc.bReturningToMenu or pc.Pawn is None):
            continue
        if pc.Pawn.WorldInfo==world and not pc.Pawn.bDeleteMe:
            yield pc


class CombatSample:
    """Snapshot at most four guests once per second, only on the game thread.

    Only numbers cross to the worker. No actor lookup, targeting or world
    scan. A kill or recent loss of health or shields is useful for dens with
    identical calm and threatened limits. The worker also requires proximity.
    """
    def __init__(self):
        self._next = 0.
        self._row = None
        self._history = {}
        self._kills = {}

    @staticmethod
    def _key(pc):
        return tuple(obj._get_address() for obj in
                     (pc.WorldInfo,pc.PlayerReplicationInfo,pc.Pawn))

    @staticmethod
    def _shield(body):
        try:
            pool = body.ShieldResourcePool
            value,limit = pool.CurrentValue,pool.MaxValue
            if type(value) in (int,float) and type(limit) in (int,float) and 0<=value<=limit<1e20:
                return value,limit
        except Exception:
            pass

    def killed(self,pc):
        try:
            if len(self._kills)<8 and pc.PlayerReplicationInfo.Team.TeamIndex==0:
                self._kills[self._key(pc)] = monotonic()
        except Exception:
            pass

    def current(self):
        row = self._row
        return row if row and 0<=monotonic()-row[0]<=3. else None

    def sample(self,get_pc):
        now = monotonic()
        if now<self._next:
            return
        self._next = now+1.
        kills,self._kills = self._kills,{}
        try:
            pc = get_pc()
            host,world = pc.PlayerReplicationInfo,pc.WorldInfo
            members = world.GRI.PRIArray
            if (world.NetMode!=2 or not 1<=len(members)<=5
                    or world.Game.NumPlayers!=len(members) or world.Game.TravelCountdownTime
                    or len(world.PreparingLevelNames) or pc.bReturningToMenu or pc.bDeleteMe
                    or host.Owner!=pc or host.Team.TeamIndex!=2 or host.bDeleteMe
                    or host not in members or pc.Pawn is None or pc.Pawn.bDeleteMe
                    or pc.Pawn.WorldInfo!=world or pc.Pawn.Controller!=pc or pc.IsPaused()):
                self._row,self._history = None,{}
                return
            identity = tuple(obj._get_address() for obj in (pc,pc.Pawn,world))
            guests,history = [],{}
            for player in _playing(host,world,members):
                body = player.Pawn
                if (body.Class.Name!="WillowPlayerPawn" or body.Controller!=player
                        or body.PlayerReplicationInfo!=player.PlayerReplicationInfo
                        or body.InjuredState or player.bIsInHolding):
                    continue
                key = self._key(player)
                health = body.GetHealth()
                location = body.Location
                pos = float(location.X),float(location.Y),float(location.Z)
                if (key in history or not all(key) or not 0<health<1e20
                        or not any(pos) or not all(abs(v)<1_000_000 for v in pos)):
                    continue
                shield = self._shield(body)
                last,previous,old,until = self._history.get(key,(now,health,None,0.))
                if not 0<=now-last<=3.:
                    previous,old,until = health,None,0.
                # A missing sample or changed capacity (e.g. swapping gear)
                # cannot by itself count as incoming damage.
                hit = shield and old and shield[1]==old[1] and shield[0]<old[0]
                if health<previous or hit or key in kills and 0<=now-kills[key]<=3.:
                    until = now+4.
                history[key] = now,health,shield,until
                guests.append((*pos,now<until))
            self._history = history
            self._row = now,identity,len(members),tuple(guests)
        except Exception:
            # Never let transient roster data interrupt a game-thread service.
            self._row,self._history = None,{}


class Counters:
    """Keep only weak per-player handles. Never serialize guest identities."""
    def __init__(self,weak,on_kill=None):
        self.weak = weak
        self.on_kill = on_kill
        self._guests = {}
        self._victims = deque(maxlen=64)
        self.totals = Counter()

    def _personal(self,pc):
        if self.weak is None:
            return None
        try:
            pri = pc.PlayerReplicationInfo
            if (pri is None or pri.Owner!=pc or pri.bDeleteMe or pc.bDeleteMe
                    or pri.WorldInfo!=pc.WorldInfo):
                return None
            key = pc._get_address()
            rec = self._guests.get(key)
            if rec and rec[0]()==pc and rec[1]()==pri:
                return rec[2]
            if len(self._guests)>=6:
                self._guests = {k:v for k,v in self._guests.items()
                                if v[0]() is not None and v[1]() is not None and not v[1]().bDeleteMe}
                if len(self._guests)>=6:
                    return None
            result = Counter()
            self._guests[key] = self.weak(pc),self.weak(pri),result
            return result
        except Exception:
            return None

    def credit(self,key,pc):
        self.totals[key] += 1
        counters = self._personal(pc)
        if counters is not None:
            counters[key] += 1

    def killed(self,game,args):
        # XP, a loot event and an assist do not constitute a confirmed kill.
        try:
            pc,victim = args.Killer,args.KilledPawn
            if (pc is None or pc.Class.Name!="WillowPlayerController" or victim is None
                    or victim.Class.Name!="WillowAIPawn" or pc.WorldInfo.Game!=game
                    or victim.WorldInfo!=pc.WorldInfo or pc.Pawn is None
                    or pc.WorldInfo.NetMode not in (0,2) or victim.IsEnemy(pc.Pawn) is not True):
                return
            if self.weak is not None:
                key = victim._get_address()
                if any(address==key and ref()==victim for address,ref in self._victims):
                    return
                self._victims.append((key,self.weak(victim)))
            self.credit("kills",pc)
            if self.on_kill is not None:
                try:
                    self.on_kill(pc)
                except Exception:
                    pass
            try:
                from . import gear_rewards
                self.totals["kills_"+gear_rewards.enemy_kind(victim)] += 1
            except Exception:
                pass
        except Exception:
            return

    def teleport(self,pc,ok):
        self.credit("travel_ok" if ok else "travel_fail",pc)

    def pickup(self,pc):
        self.credit("collected",pc)

    def lines(self,pc):
        row = self._personal(pc)
        if row is None:
            return ("Personal stats unavailable.",)
        return (f"Kills {row['kills']} | Pickups {row['collected']}",
                f"TP {row['travel_ok']} OK / {row['travel_fail']} failed",
                f"Second winds {row['second_wind']} | Revived {row['revive']}")


class ServiceGuard:
    """Isolate optional periodic services. Never retry a guest command or a write."""
    def __init__(self,log):
        self.log = log
        self._paused = {}
        self._history = {}
        self._peaks = {}
        self.failed = self.restored = 0

    def _note(self,kind,name,detail):
        if self.log is not None:
            try:
                getattr(self.log,kind)(f"BL2 Mod | {name} | {detail}")
            except Exception:
                pass

    def paused(self,name):
        return name in self._paused

    def call(self,name,fn,*args,restore=None):
        paused = self._paused.get(name)
        if paused and (paused[0]>=3 or monotonic()<paused[1]):
            return None
        started = monotonic_ns()
        try:
            result = fn(*args)
        except Exception as exc:
            self.failed += 1
            now = monotonic()
            attempts,previous = self._history.get(name,(0,now))
            attempts = (attempts if now-previous<60 else 0)+1
            self._history[name] = attempts,now
            self._paused[name] = attempts,now+(2 if attempts==1 else 8)
            if restore is not None:
                try:
                    note = restore()
                    if note is False or (type(note) is str and
                            ("non confermat" in note.lower() or "ripristino" in note.lower())):
                        self._paused[name] = 4,now
                except Exception:
                    self._paused[name] = 4,now
            code = self._paused[name][0]
            label = ("ripristino da verificare" if code==4 else
                     "sospesa fino al riavvio" if code==3 else "nuova verifica programmata")
            self._note("warning",name,type(exc).__name__+" · "+label)
            return None
        finally:
            self._peaks[name] = max(self._peaks.get(name,0),monotonic_ns()-started)
        if paused:
            self._paused.pop(name,None)
            self.restored += 1
            self._note("info",name,"controllo ripreso")
        return result

    def snapshot(self):
        peaks,self._peaks = self._peaks,{}
        return dict(faults={name:code for name,(code,_) in self._paused.items()},
                    costs={name:round(v/1e6,2) for name,v in peaks.items()},
                    errors=self.failed,recoveries=self.restored)
