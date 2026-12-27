"""Process-local, anonymous counters and independent game-thread service retries."""
from collections import Counter, deque
from time import monotonic, monotonic_ns


def active_guests(host, world, members):
    """Pace only our extra slots. Never change matchmaking or native scaling."""
    if host is None or host.Team.TeamIndex!=2 or world.NetMode!=2:
        return None
    count = 0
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
            count += 1
    return count if 0<=count<=4 else None


class Counters:
    """Keep only weak per-player handles. Never serialize guest identities."""
    def __init__(self,weak):
        self.weak = weak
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
