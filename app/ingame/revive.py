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


class _Injury:
    """Only weak references survive callbacks. Never save or write player stats."""
    def __init__(self,pawn,weak):
        self.ref = weak(pawn)
        self.credit = None
        self.resolved = self.retried = False
        self.grenades = _Grenades(pawn,weak)
        self.mod = self.original_base = None
        self.attempted = self.retiring = self.applying = self.paused = False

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


class Revive:
    """No strong SDK references across ticks. A disable bypasses the polling delay."""
    def __init__(self):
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
    def _eligible_wind(pawn,pc,world):
        # Never turn shared experience, teammate kills, duels or a
        # partially replicated transition into a personal recovery.
        return (world.NetMode==2 and pc==pawn.Controller and pawn.WorldInfo==world
                and pawn.InjuredState==2 and pawn.PlayerReplicationInfo.InjuredState==2
                and pawn.InjuredPreDeathState==0 and not pawn.bCausePlayerDeath
                and not pawn.bBeingRevived and not pc.bReturningToMenu
                and not pc.bCinematicMode and not pawn.PlayerReplicationInfo.bIsSaving
                and pawn.PlayerReplicationInfo.bSaveGameLoaded
                and not any(world.GRI.ActiveDuels) and not any(world.GRI.PotentialDuels)
                and not world.Game.TravelCountdownTime and not world.Game.TravelPostCountdownTime)

    def dying_enemy(self,target,pc):
        """Record the original, hostile kill on this injury, before BL2 processes it."""
        if not self._injuries or pc is None:
            return
        try:
            pawn = pc.Pawn
            entry = self._injuries.get(pawn._get_address())
            if (entry is None or entry.ref()!=pawn or entry.resolved or entry.retiring
                    or entry.retried or not self._ready(pawn)
                    or not self._eligible_wind(pawn,pc,target.WorldInfo)
                    or target.Class.Name!="WillowAIPawn" or target.bDeleteMe
                    or target.IsEnemy(pawn) is not True):
                return
            # A burst must not replace the confirmed credit awaiting its next tick.
            now = monotonic()
            if entry.credit is not None and entry.credit[2] and now-entry.credit[0]<.5:
                return
            entry.credit = (now,self._pointer(target),False)
        except Exception:
            return

    def wind_started(self,pawn,target=None):
        if not self._injuries:
            return
        try:
            entry = self._injuries.get(pawn._get_address())
            if entry is None or entry.ref()!=pawn:
                return
            if target is None:
                # A native Second Wind has begun. Never replay its effects.
                entry.resolved = True
            elif entry.credit is None or entry.credit[1]()!=target:
                return
            entry.credit = None
        except Exception:
            return

    def confirmed_kill(self,game,args):
        """Only the host's kill event for the exact AI and same killer counts."""
        if not self._injuries:
            return
        try:
            pc = args.Killer
            if pc is None or pc.Class.Name!="WillowPlayerController":
                return
            pawn = pc.Pawn
            entry = self._injuries.get(pawn._get_address())
            if (not entry or entry.ref()!=pawn or entry.resolved or entry.retried
                    or entry.retiring or not entry.credit or entry.credit[2]):
                return
            when,ref,_ = entry.credit
            target = ref()
            if (target is not None and target==args.KilledPawn and target.WorldInfo.Game==game
                    and self._eligible_wind(pawn,pc,target.WorldInfo)
                    and 0<=monotonic()-when<.5):
                entry.credit = (monotonic(),ref,True)
                return "Second Wind · uccisione personale confermata, attendo la risposta di BL2."
        except Exception:
            return

    def _second_wind(self,pawn,entry):
        if not entry.credit:
            return
        when,ref,confirmed = entry.credit
        age = monotonic()-when
        if 0<=age<(.12 if confirmed else .5):
            return
        entry.credit = None
        if not confirmed or not 0<=age<.5 or entry.retried or entry.resolved:
            return
        try:
            target = ref()
            if (target is None or target.bDeleteMe or target.Class.Name!="WillowAIPawn"
                    or not self._eligible_wind(pawn,entry.grenades.owner(),target.WorldInfo)
                    or str(pawn.GetStateName()).lower()!="injured"
                    or not target.GetHealth()<=0):
                return
            # The native handler owns health, timers, skills and transitions.
            # Invalidate first: KilledEnemy can synchronously re-enter recovery.
            entry.retried = True
            pawn.KilledEnemy(target)
            if entry.retiring or pawn.InjuredState==0:
                return "Second Wind · recupero confermato dopo uccisione personale."
            return "Second Wind · notifica ripetuta una volta, recupero non ancora confermato."
        except Exception:
            return "Second Wind · stato non verificabile, nessuna ulteriore richiesta."

    def _finish(self,key,entry,pawn):
        entry.retiring = True
        removed = entry.grenades.remove()
        if pawn is not None and not pawn.bDeleteMe and not entry.remove(pawn,self._sdk):
            return _RETRY
        if not removed:
            return _RETRY
        if self._injuries.get(key) is entry:
            del self._injuries[key]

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
                    if entry.credit:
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
        movement = self._service() if self._injuries else None
        return note or movement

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
