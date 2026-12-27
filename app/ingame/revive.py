"""Fight For Your Life. Each temporary bonus belongs to the affected player."""
from math import isfinite
from time import monotonic


_CLASS = "WillowGame.InjuredDefinition"
_PATH = "GD_PlayerShared.injured.PlayerInjuredDefinition"
_FIELDS = (("ReviveDuration",5.,2.5),("bForceCrouch",True,False),("bAllowSprinting",False,True))
_FOOT = "D_Attributes.GameplayAttributes.FootSpeed"
_GRENADE = "CanThrowGrenadesWhileInDownState"
_CRAWL = 150.
_WALK = 440.
_INTERVAL = 2.
_KILL_WINDOW = .5
_KILL_DELAY = .12
_KILL_LIMIT = 8
_ON = "Lotta per la vita · bonus personale, sprint richiesto sull’host e rianimazione in 2,5 s."
_BONUS = "Lotta per la vita · bonus di movimento individuale confermato."
_PERMITTED = "Lotta per la vita · permesso granate verificato sull’host. Il comando dipende dal client."
_UNCONFIRMED = "Lotta per la vita · permesso granate non confermato sull’host."
_SKIP = "Lotta per la vita · bonus non confermato. Nessuna velocità forzata."
_RETRY = "Lotta per la vita · rimozione del bonus non confermata. Riprovo."
_WAIT = "Lotta per la vita · definizione non disponibile. Riprovo in partita."
_OTHER = "Lotta per la vita · valori diversi da quelli originali. Modifica sospesa."
_FAIL = "Lotta per la vita · modifica non confermata. Ripristinati i valori di proprietà della mod."
_RESTORE = "Lotta per la vita · ripristino non confermato. Riprovo appena possibile."


def _identity(obj):
    address = obj._get_address()
    if (type(address) is not int or address<=0 or obj.Class.Name!="InjuredDefinition"
            or obj._path_name()!=_PATH):
        raise ValueError
    return address


def _matches(obj,name,expected):
    value = getattr(obj,name)
    return type(value) is type(expected) and value==expected


def _injured_player(pawn):
    if (pawn is None or pawn.Class.Name!="WillowPlayerPawn" or pawn.bDeleteMe
            or pawn.InjuredState not in (1,2) or getattr(pawn,"InjuredDeadState",0)
            or getattr(pawn,"DrivenVehicle",None) is not None):
        return False
    world,pc,pri = pawn.WorldInfo,pawn.Controller,pawn.PlayerReplicationInfo
    return (world is not None and pc is not None and pri is not None
            and world.NetMode in (0,2) and not getattr(world,"PreparingLevelNames",())
            and pc.Class.Name=="WillowPlayerController" and not pc.bDeleteMe
            and pc.WorldInfo==world and pc.Pawn==pawn and pc.PlayerReplicationInfo==pri
            and pri.Owner==pc and pri.WorldInfo==world and not pri.bDeleteMe
            and not pri.bIsSpectator and not pri.bOnlySpectator and not pri.bBot
            and not pri.InjuredDeadState and not getattr(pri,"bIsInactive",False)
            and not getattr(pri,"bFromPreviousLevel",False))


def _can_stand(pawn):
    pc = pawn.Controller
    return (pawn.bIsCrouched is True and pc.bDuck==0 and pc.bCrouchToggle is False
            and not getattr(pawn,"bBeingRevived",False))


def _speed(pawn,sdk):
    # Some SDK builds expose FloatAttribute properties via the resolver only.
    try:
        base,current = pawn.GroundSpeedBaseValue,pawn.GroundSpeed
    except (AttributeError,TypeError,RuntimeError):
        base = current = None
    if type(base) not in (float,int) or type(current) not in (float,int):
        attr = sdk.find_object("AttributeDefinition",_FOOT)
        base,current = attr.GetBaseValueFromContext(pawn),attr.GetValueFromContext(pawn)
    if not (isfinite(base) and isfinite(current)):
        raise ValueError
    return base,current


class _Grenades:
    """Host-side permission only. Never send input, grant a skill or spawn a projectile."""
    def __init__(self,pawn,weak):
        # The controller can outlive its pawn, including across a respawn.
        self.owner = weak(pawn.Controller)
        self.pri = weak(pawn.PlayerReplicationInfo)
        self.mod = None
        self.attempted = self.busy = self.removing = False

    def _eligible(self,pawn,pc):
        pri = self.pri()
        return (pc is not None and pri is not None and pawn.Controller==pc
                and pawn.PlayerReplicationInfo==pri and pawn.WorldInfo.NetMode==2
                and pawn.InjuredState==2 and not pawn.bBeingRevived
                and getattr(pawn,"UseInjuredDefinitionOverride",None)==0 and pawn.InjuredPreDeathState==0
                and pri.Class.Name=="WillowPlayerReplicationInfo" and pri.bSaveGameLoaded
                and pri.InjuredState==2 and not pri.bIsSaving and not pc.bCinematicMode)

    def _confirmed(self,pc):
        mod = self.mod()
        stack = pc.CanThrowGrenadesWhileInDownStateModifierStack
        return (mod is not None and len(stack)==1 and stack[0]==mod
                and _matches(pc,_GRENADE+"BaseValue",0.) and _matches(pc,_GRENADE,1.))

    def remove(self):
        if self.busy:
            return False
        if self.mod is None:
            return True
        self.removing = self.busy = True
        try:
            pc,mod = self.owner(),self.mod()
            if (pc is not None and not pc.bDeleteMe and mod is not None
                    and mod in pc.CanThrowGrenadesWhileInDownStateModifierStack):
                pc.RemoveModifier(mod,_GRENADE,False)
                if mod in pc.CanThrowGrenadesWhileInDownStateModifierStack:
                    return False
            self.mod = None
            self.removing = False
            return True
        except Exception:
            return False
        finally:
            self.busy = False

    def update(self,pawn,sdk):
        if self.busy or (self.attempted and self.mod is None):
            return
        if self.removing:
            return None if self.remove() else _RETRY
        try:
            pc = self.owner()
            if not self._eligible(pawn,pc):
                if not self.remove():
                    return _RETRY
                if pawn.bBeingRevived:
                    self.attempted = False
                return
            if self.mod is not None:
                if self._confirmed(pc):
                    return _PERMITTED
                return _UNCONFIRMED if self.remove() else _RETRY
            self.attempted = True
            # Use the confirmed stack on this controller, independent of Axton's
            # class asset. Do not stack with an existing permission or penalty.
            if (not _matches(pc,_GRENADE,0.) or not _matches(pc,_GRENADE+"BaseValue",0.)
                    or len(pc.CanThrowGrenadesWhileInDownStateModifierStack)
                    or not callable(getattr(pc,"AddModifier",None))
                    or not callable(getattr(pc,"RemoveModifier",None))):
                return
            kind = sdk.find_enum("EModifierType").MT_PreAdd
            mod = sdk.construct_object("AttributeModifier",pc)
            mod.Type,mod.Value = kind,1.
            if mod.Type!=kind or mod.Value!=1.:
                return _UNCONFIRMED
            self.mod = sdk.weak(mod)
            self.busy = True
            try:
                if (self.mod()==mod and pc.AddModifier(mod,_GRENADE,False) is True
                        and self._confirmed(pc) and self._eligible(pawn,pc)):
                    return _PERMITTED
            finally:
                self.busy = False
        except Exception:
            if self.mod is None:
                return
        # A failed setter can still have inserted our object. Undo it by identity.
        return _UNCONFIRMED if self.remove() else _RETRY


class _Death:
    """Pair nested Died/Killed callbacks by victim, independently of damage type."""
    __slots__ = ("ref","when","confirmed","notified","minion")

    def __init__(self,ref,when,minion):
        self.ref,self.when,self.minion = ref,when,minion
        self.confirmed = self.notified = False


class _Injury:
    """Only weak references survive callbacks. Never save or write player stats."""
    def __init__(self,pawn,weak):
        self.ref = weak(pawn)
        self.deaths = []
        self.assisted = None
        self.outcome = None
        self.notified = None
        self.audit = None
        self.resolved = self.retried = False
        self.grenades = _Grenades(pawn,weak)
        self.mod = self.original_base = None
        self.attempted = self.retiring = self.applying = self.paused = False

    def recent(self,now):
        self.deaths[:] = [d for d in self.deaths if 0<=now-d.when<_KILL_WINDOW and d.ref() is not None]
        return self.deaths

    def remove(self,pawn,sdk):
        if self.applying:
            return False
        mod = self.mod() if self.mod is not None else None
        if mod is not None and mod in pawn.GroundSpeedModifierStack:
            attr = sdk.find_object("AttributeDefinition",_FOOT)
            self.applying = True
            try:
                attr.RemoveAttributeModifier(pawn,mod)
            finally:
                self.applying = False
            if mod in pawn.GroundSpeedModifierStack:
                return False
        self.mod = self.original_base = None
        return True

    def move(self,pawn,sdk):
        if self.applying or self.retiring or pawn.InjuredState!=2:
            return
        if pawn.bBeingRevived:
            # BL2 stops movement during assistance. Recomputing now could undo it.
            self.paused = True
            return
        if self.attempted and self.mod is None:
            return
        base,current = _speed(pawn,sdk)
        if current<=0:
            return  # Wait for the native weapon transition, never undo a freeze.
        if self.paused or (self.mod is not None and base!=self.original_base):
            if not self.remove(pawn,sdk):
                return _RETRY
            self.paused = self.attempted = False
            base,current = _speed(pawn,sdk)
        if self.attempted or self.retiring or current<=0:
            return
        # BL2 can assign the crawl speed directly, leaving the walking base intact.
        # A neutral modifier then asks BL2 to re-evaluate the real stack. Adding
        # 290 on top of an unchanged 440 base would give 730 before any skills.
        if base==_CRAWL:
            bonus = _WALK-_CRAWL
        elif base==_WALK and current==_CRAWL:
            bonus = 0.
        else:
            return
        self.attempted = self.applying = True
        try:
            attr = sdk.find_object("AttributeDefinition",_FOOT)
            kind = sdk.find_enum("EModifierType").MT_PreAdd
            mod = sdk.construct_object("AttributeModifier",pawn)
            if mod in pawn.GroundSpeedModifierStack:
                return _SKIP
            mod.Type,mod.Value = kind,bonus
            if mod.Type!=kind or mod.Value!=bonus:
                return _SKIP
            self.mod = sdk.weak(mod)
            self.original_base = base
            # Register ownership first, even if native code raises after insertion.
            attr.AddAttributeModifier(pawn,mod)
            return _BONUS if mod in pawn.GroundSpeedModifierStack else _SKIP
        finally:
            self.applying = False


class _Recovery:
    """Brief, weak audit of completed cleanup. Never restore a saved speed."""
    def __init__(self,entry,now):
        self.ref = entry.ref
        self.owner,self.pri = entry.grenades.owner,entry.grenades.pri
        self.foot,self.permission = entry.mod,entry.grenades.mod
        self.kind = entry.outcome
        self.started,self.next = now,now

    def clear(self,sdk):
        # The engine can rebuild a cached stack at the end of the frame.
        # Only retire modifiers whose original weak handle still resolves.
        removed = True
        try:
            mod = self.permission() if self.permission else None
            if mod is not None:
                pc = self.owner()
                if pc and not pc.bDeleteMe and mod in pc.CanThrowGrenadesWhileInDownStateModifierStack:
                    pc.RemoveModifier(mod,_GRENADE,False)
                    removed = mod not in pc.CanThrowGrenadesWhileInDownStateModifierStack
        except Exception:
            removed = False
        # An unavailable grenade stack cannot delay removal of a movement bonus.
        mod = self.foot() if self.foot else None
        if mod is not None:
            pawn = self.ref()
            if pawn and not pawn.bDeleteMe and mod in pawn.GroundSpeedModifierStack:
                attr = sdk.find_object("AttributeDefinition",_FOOT)
                attr.RemoveAttributeModifier(pawn,mod)
                if mod in pawn.GroundSpeedModifierStack:
                    return False
        return removed

    def record(self,callback):
        if not self.kind or callback is None:
            return
        pc,pawn,pri = self.owner(),self.ref(),self.pri()
        if (pc is None or pawn is None or pri is None or pc.bDeleteMe or pawn.bDeleteMe or pri.bDeleteMe
                or pc.Pawn!=pawn or pawn.Controller!=pc or pawn.PlayerReplicationInfo!=pri
                or pc.PlayerReplicationInfo!=pri or pri.Owner!=pc or pc.WorldInfo!=pawn.WorldInfo
                or pri.WorldInfo!=pc.WorldInfo or pc.WorldInfo.NetMode!=2 or pc.WorldInfo.PreparingLevelNames
                or pc.bReturningToMenu or getattr(pc,"bIsInHolding",False)
                or getattr(pawn,"bAwaitingRespawn",False) or getattr(pawn,"bAwaitingInjuredRespawn",False)
                or getattr(pawn,"bIsDead",False) or pri.InjuredDeadState or getattr(pawn,"InjuredDeadState",0)
                or not pri.bSaveGameLoaded or getattr(pri,"bIsInactive",False)):
            self.kind = None
            return
        if pawn.InjuredState!=0 or pri.InjuredState!=0 or pawn.bBeingRevived:
            return  # ClearPlayerInjuredState may precede the replicated flags.
        health = pawn.GetHealth()
        if type(health) in (float,int) and isfinite(health) and health>0:
            kind,self.kind = self.kind,None  # Deduplicate before a reentrant observer.
            callback(kind,pc)


class Revive:
    """No strong SDK references across ticks. A disable bypasses the polling delay."""
    def __init__(self,on_recovery=None):
        self.on_recovery = on_recovery
        self._recoveries = []
        self._enabled = self._suspended = False
        self._next = 0.
        self._address = self._weak = None
        self._pointer = self._sdk = None
        self._injuries = {}
        self._owned = []
        self._reported = set()

    def _once(self,message):
        if message not in self._reported:
            self._reported.add(message)
            return message

    def _same(self,obj):
        return (_identity(obj)==self._address and (self._weak is None or self._weak()==obj))

    def _ready(self,pawn):
        if (not self._enabled or self._suspended or len(self._owned)!=len(_FIELDS)
                or not self._pointer or not _injured_player(pawn)):
            return False
        obj = pawn.GetInjuredDefinition()
        return obj is not None and self._same(obj) and _matches(obj,"InjuredMovementSpeed",_CRAWL) and all(
            _matches(obj,k,v) for k,_,v in _FIELDS)

    def on_injured(self,pawn):
        """Post-SetupPlayerInjuredState only. Never simulate input from the tick."""
        try:
            if not self._ready(pawn):
                return
            key = pawn._get_address()
            if type(key) is not int or key<=0 or key in self._injuries:
                return
            self._injuries[key] = _Injury(pawn,self._pointer)
            if not _can_stand(pawn):
                return
            forced = pawn.bForceInjuredCrouch
            if type(forced) is not bool:
                return
            if forced:
                pawn.ShouldCrouch(False)
                if not self._ready(pawn) or not _can_stand(pawn):
                    return
            # Leave headroom checks and any other forced posture to BL2.
            # UndoForceCrouch might also cancel an unrelated restriction.
            pawn.UnCrouch()
        except Exception:
            # An uncertain native result is never a reason to repeat an input.
            return

    def on_targeted(self,pawn):
        """Fallback if the setup hook ran before the controller was attached."""
        try:
            if not self._enabled or pawn.InjuredState!=2:
                return
            key = pawn._get_address()
            if type(key) is int and key>0 and key not in self._injuries and self._ready(pawn):
                self._injuries[key] = _Injury(pawn,self._pointer)
        except Exception:
            return self._once(_SKIP)

    @staticmethod
    def _eligible_wind(pawn,pc,world,*,recording=False):
        # A kill may land during the transition to FFYL. Accept a pending PRI
        # at entry only, never request recovery until both copies agree.
        return (world.NetMode==2 and pc==pawn.Controller and pawn.WorldInfo==world
                and pawn.InjuredState==2 and pawn.PlayerReplicationInfo.InjuredState in ((1,2) if recording else (2,))
                and pawn.InjuredPreDeathState==0 and not pawn.bCausePlayerDeath
                and not pawn.bBeingRevived and not pc.bReturningToMenu
                and not pc.bCinematicMode and not pawn.PlayerReplicationInfo.bIsSaving
                and pawn.PlayerReplicationInfo.bSaveGameLoaded
                and not getattr(pawn,"bAwaitingRespawn",False)
                and not getattr(pawn,"bAwaitingInjuredRespawn",False)
                and not any(world.GRI.ActiveDuels) and not any(world.GRI.PotentialDuels)
                and not world.Game.TravelCountdownTime and not world.Game.TravelPostCountdownTime)

    def dying_enemy(self,target,pc):
        """Track hostile victims. XP, a last-hit guess or proximity never qualify."""
        if not self._injuries or pc is None:
            return
        try:
            minion = None
            if pc.Class.Name!="WillowPlayerController":
                # A summon may originate the damage. Its master must later be
                # explicitly credited by GameInfo.Killed as the player killer.
                source = pc.Pawn
                if (source is None or source.Class.Name!="WillowAIPawn" or source.bDeleteMe
                        or source.Controller!=pc or source.WorldInfo!=target.WorldInfo
                        or source==target or getattr(source,"ThoughtlockMaster",None) is not None):
                    return
                pc = source.PlayerMaster
                if pc is None or pc.Class.Name!="WillowPlayerController":
                    return
                minion = self._pointer(source)
            pawn = pc.Pawn
            entry = self._injuries.get(pawn._get_address())
            if (entry is None or entry.ref()!=pawn or entry.grenades.owner()!=pc
                    or entry.grenades.pri()!=pc.PlayerReplicationInfo
                    or entry.resolved or entry.retiring or entry.retried or not self._ready(pawn)
                    or not self._eligible_wind(pawn,pc,target.WorldInfo,recording=True)
                    or target.Class.Name!="WillowAIPawn" or target.bDeleteMe
                    or target.IsEnemy(pawn) is not True):
                return
            now = monotonic()
            deaths = entry.recent(now)
            if any(d.ref()==target for d in deaths):
                return
            if len(deaths)>=_KILL_LIMIT:
                # Never displace an accepted kill or a native notification.
                slot = next((d for d in deaths if not d.confirmed and not d.notified),None)
                if slot is None:
                    return
                deaths.remove(slot)
            deaths.append(_Death(self._pointer(target),now,minion))
        except Exception:
            return

    def wind_started(self,pawn,target=None,*,reason=None):
        if not self._injuries:
            return
        try:
            entry = self._injuries.get(pawn._get_address())
            if entry is None or entry.ref()!=pawn or entry.retiring:
                return
            if target is not None:
                # A normal notification can arrive between Died and Killed.
                # Suppress only that exact target, including repeated events.
                for death in entry.deaths:
                    if death.ref()==target:
                        death.notified = True
                        entry.notified = monotonic()
                        break
                return
            if reason==0:
                return  # Clearing a reason is not a completed recovery.
            entry.resolved = True
            entry.deaths.clear()
            # SetSecondWindReason signals intent. Count only once the same
            # character is actually alive. Avoid classifying unknown reasons.
            if reason==1 and not isinstance(reason,bool):
                entry.outcome = "second_wind"
        except Exception:
            return

    def confirmed_kill(self,game,args):
        """Pair the death with server credit to this player for this exact victim."""
        if not self._injuries:
            return
        try:
            pc = args.Killer
            if pc is None or pc.Class.Name!="WillowPlayerController":
                return
            pawn = pc.Pawn
            entry = self._injuries.get(pawn._get_address())
            if (not entry or entry.ref()!=pawn or entry.grenades.owner()!=pc
                    or entry.grenades.pri()!=pc.PlayerReplicationInfo or entry.resolved
                    or entry.retried or entry.retiring or not entry.deaths):
                return
            now = monotonic()
            target = args.KilledPawn
            for death in entry.recent(now):
                if death.notified or death.confirmed or death.ref()!=target:
                    continue
                if death.minion is not None:
                    source = death.minion()
                    if (source is None or source.bDeleteMe or source.PlayerMaster!=pc
                            or source.WorldInfo!=target.WorldInfo
                            or getattr(source,"ThoughtlockMaster",None) is not None):
                        return
                if (target.WorldInfo.Game==game and self._ready(pawn)
                        and self._eligible_wind(pawn,pc,target.WorldInfo,recording=True)):
                    death.confirmed,death.when = True,now
                    return "Second Wind · uccisione personale confermata, attendo la risposta di BL2."
        except Exception:
            return

    def _second_wind(self,pawn,entry):
        now = monotonic()
        try:
            if (entry.retried or entry.resolved or pawn.bBeingRevived
                    or entry.grenades.pri()!=pawn.PlayerReplicationInfo):
                entry.deaths.clear()
                return
            for death in entry.recent(now):
                if death.notified or not death.confirmed or now-death.when<_KILL_DELAY:
                    continue
                target = death.ref()
                if (target is None or target.bDeleteMe or target.Class.Name!="WillowAIPawn"
                        or target.WorldInfo!=pawn.WorldInfo):
                    continue
                if not self._eligible_wind(pawn,entry.grenades.owner(),target.WorldInfo):
                    # A changing PRI may catch up briefly after a DOT kill.
                    if not self._eligible_wind(pawn,entry.grenades.owner(),target.WorldInfo,recording=True):
                        entry.deaths.clear()
                    return
                health = target.GetHealth()
                if type(health) not in (float,int) or not isfinite(health) or health>0:
                    death.notified = True
                    continue
                if str(pawn.GetStateName()).lower()!="injured" or entry.resolved or entry.retiring:
                    entry.deaths.clear()
                    return
                # BL2 owns health, timers, skills and transitions. Invalidate
                # before dispatch because this may reenter the recovery hook.
                entry.retried = True
                entry.notified = now
                entry.deaths.clear()
                pawn.KilledEnemy(target)
                if pawn.InjuredState==0:
                    return "Second Wind · recupero confermato dopo uccisione personale."
                return "Second Wind · notifica ripetuta una volta, recupero non ancora confermato."
        except Exception:
            entry.deaths.clear()
            return "Second Wind · stato non verificabile, nessuna ulteriore richiesta."

    def _finish(self,key,entry,pawn):
        if not entry.retiring:
            self._remember(entry,pawn)
        entry.retiring = True
        removed = entry.grenades.remove()
        if pawn is not None and not pawn.bDeleteMe and not entry.remove(pawn,self._sdk):
            return _RETRY
        if not removed:
            return _RETRY
        if self._injuries.get(key) is entry:
            del self._injuries[key]
        if entry.audit is not None:
            audit,entry.audit = entry.audit,None
            self._recoveries.append(audit)
            self._record(audit)

    def _remember(self,entry,pawn):
        """Snapshot only the handles we created, before their removal."""
        now = monotonic()
        if self.on_recovery is not None and pawn is not None and self._enabled and not self._suspended:
            try:
                assisted = pawn.bBeingRevived or (entry.assisted is not None and 0<=now-entry.assisted<.2)
                if not entry.outcome and assisted:
                    entry.outcome = "revive"
                elif (not entry.outcome and entry.notified is not None
                      and 0<=now-entry.notified<_KILL_WINDOW):
                    entry.outcome = "second_wind"
            except Exception:
                entry.outcome = None
        if entry.mod is not None or entry.grenades.mod is not None or entry.outcome:
            entry.audit = _Recovery(entry,now)

    def _record(self,audit):
        try:
            pawn = audit.ref()
            if (not self._enabled or self._suspended or pawn is None
                    or pawn._get_address() in self._injuries):
                audit.kind = None
            audit.record(self.on_recovery)
        except Exception:
            # A report must never interfere with cleanup or gameplay.
            audit.kind = None

    def _verify(self):
        """Recheck on a later frame and again after the native stance change."""
        now = monotonic()
        pending,self._recoveries = self._recoveries,[]
        warning = None
        for audit in pending:
            if now<audit.next:
                self._recoveries.append(audit)
                continue
            age = now-audit.started
            if not 0<=age<=.65:
                audit.kind = None
            if audit.kind:
                self._record(audit)
            try:
                removed = audit.clear(self._sdk)
            except Exception:
                removed = False
            if not removed:
                warning = self._once(_RETRY) or warning
            if 0<=age<.45 or not removed:
                audit.next = now+(.1 if removed else .5)
                self._recoveries.append(audit)
        return warning

    def on_recovered(self,pawn):
        """Clear immediately, even if another injury occurs before the next tick."""
        if not self._injuries:
            return
        try:
            key = pawn._get_address()
            entry = self._injuries.get(key)
            if entry and entry.ref()==pawn and self._finish(key,entry,pawn):
                return self._once(_RETRY)
        except Exception:
            return self._once(_RETRY)

    def _service(self):
        notice = None
        for key,entry in tuple(self._injuries.items()):
            try:
                pawn = entry.ref()
                try:
                    ready = not entry.retiring and self._ready(pawn)
                except Exception:
                    ready = False  # Do not leave a bonus on an unverified player.
                if not ready:
                    problem = self._finish(key,entry,pawn)
                else:
                    entry.assisted = monotonic() if pawn.bBeingRevived else None
                    if entry.deaths:
                        wind = self._second_wind(pawn,entry)
                        if wind:
                            notice = wind
                            if entry.retiring or not self._ready(pawn):
                                if self._injuries.get(key) is entry:
                                    self._finish(key,entry,pawn)
                                continue
                    permission = entry.grenades.update(pawn,self._sdk)
                    if entry.retiring:
                        problem = self._finish(key,entry,pawn)
                    else:
                        movement = entry.move(pawn,self._sdk)
                        problem = permission if permission in (_RETRY,_UNCONFIRMED) else movement or permission
            except Exception:
                problem = _RETRY if entry.retiring else _SKIP
            if problem and (not notice or notice in (_BONUS,_PERMITTED)):
                notice = self._once(problem) or notice
        return notice

    def _release(self):
        self._owned.clear()
        self._address = self._weak = self._pointer = None

    def _restore(self,obj):
        # Leave externally changed fields alone. Keep failed restores for a later retry.
        for op in reversed(tuple(self._owned)):
            name,original,target = op
            try:
                if not self._same(obj):
                    break
                if _matches(obj,name,target):
                    setattr(obj,name,original)
                    if not _matches(obj,name,original):
                        continue
                self._owned.remove(op)
            except Exception:
                continue
        if not self._owned:
            self._release()
            return True
        return False

    def update(self,sdk,enabled):
        """Call on the game thread. Returns a log line at most once per event per activation."""
        self._sdk = sdk
        note = self._definition(sdk,enabled)
        audit = self._verify() if self._recoveries else None
        movement = self._service() if self._injuries else None
        return note or audit or movement

    def _definition(self,sdk,enabled):
        enabled = enabled is True
        if enabled!=self._enabled:
            self._enabled = enabled
            self._next = 0.
            if enabled:
                self._reported.clear()
                self._suspended = bool(self._owned)
        if not self._owned and (not enabled or self._suspended):
            return
        now = monotonic()
        if now<self._next:
            return
        self._next = now+_INTERVAL
        try:
            # A map can unload the old definition. Only a cleared SDK weak
            # pointer proves it is gone. Recheck all stock values on its successor.
            if self._owned and self._weak is not None and self._weak() is None:
                self._release()
                if not enabled or self._suspended:
                    return
            obj = sdk.find_object(_CLASS,_PATH)
            address = _identity(obj)
            if self._owned:
                if not self._same(obj):
                    return self._once(_RESTORE)
                if not enabled or self._suspended:
                    if not self._restore(obj):
                        return self._once(_RESTORE)
                    return
                if (_matches(obj,"InjuredMovementSpeed",_CRAWL)
                        and all(_matches(obj,name,target) for name,_,target in _FIELDS)):
                    return
                self._suspended = True
                return self._once(_OTHER if self._restore(obj) else _RESTORE)
            if (not _matches(obj,"InjuredMovementSpeed",_CRAWL)
                    or not all(_matches(obj,name,original) for name,original,_ in _FIELDS)):
                self._suspended = True
                return self._once(_OTHER)
            weak = getattr(sdk,"weak",None)
            self._weak = weak(obj) if weak is not None else None
            self._pointer = weak
            self._address = address
        except Exception:
            return self._once(_RESTORE if self._owned else _WAIT)
        try:
            for op in _FIELDS:
                name,original,target = op
                if not self._same(obj) or not _matches(obj,name,original):
                    raise ValueError
                # Some setters can raise after changing the native field.
                self._owned.append(op)
                setattr(obj,name,target)
                if not _matches(obj,name,target):
                    raise ValueError
            if not self._same(obj) or not all(_matches(obj,k,v) for k,_,v in _FIELDS):
                raise ValueError
            return self._once(_ON)
        except Exception:
            self._suspended = True
            return self._once(_FAIL if self._restore(obj) else _RESTORE)
