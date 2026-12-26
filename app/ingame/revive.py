"""Game-thread changes to the stock player's Fight For Your Life definition."""
from time import monotonic


_CLASS = "WillowGame.InjuredDefinition"
_PATH = "GD_PlayerShared.injured.PlayerInjuredDefinition"
_FIELDS = (("ReviveDuration",5.,2.5),("bForceCrouch",True,False),("bAllowSprinting",False,True),
           ("InjuredMovementSpeed",150.,440.))
_INTERVAL = 2.
_ON = "Lotta per la vita · velocità di movimento 440, sprint consentito e rianimazione in 2,5 s."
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


def _crouched_player(pawn):
    if (pawn is None or pawn.Class.Name!="WillowPlayerPawn" or pawn.bDeleteMe
            or not pawn.InjuredState or pawn.bIsCrouched is not True
            or getattr(pawn,"DrivenVehicle",None) is not None):
        return False
    world,pc,pri = pawn.WorldInfo,pawn.Controller,pawn.PlayerReplicationInfo
    return (world.NetMode in (0,2) and not getattr(world,"PreparingLevelNames",())
            and pc.Class.Name=="WillowPlayerController" and not pc.bDeleteMe
            and pc.WorldInfo==world and pc.Pawn==pawn and pc.PlayerReplicationInfo==pri
            and pri.Owner==pc and pri.WorldInfo==world and not pri.bDeleteMe
            and not pri.bIsSpectator and not pri.bOnlySpectator and not pri.bBot
            and not pri.InjuredDeadState and pc.bDuck==0 and pc.bCrouchToggle is False)


class Revive:
    """No strong SDK references across ticks. A disable bypasses the polling delay."""
    def __init__(self):
        self._enabled = self._suspended = False
        self._next = 0.
        self._address = self._weak = None
        self._pointer = None
        self._attempted = {}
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
                or not self._pointer or not _crouched_player(pawn)):
            return False
        obj = pawn.GetInjuredDefinition()
        return self._same(obj) and all(_matches(obj,k,v) for k,_,v in _FIELDS)

    def on_injured(self,pawn):
        """Post-SetupPlayerInjuredState only. Never simulate input from the tick."""
        try:
            if not self._ready(pawn):
                return
            key = pawn._get_address()
            if type(key) is not int or key<=0 or key in self._attempted:
                return
            forced = pawn.bForceInjuredCrouch
            if type(forced) is not bool:
                return
            # Mark before either native callback, including re-entry or rejection.
            self._attempted[key] = self._pointer(pawn)
            if forced:
                pawn.ShouldCrouch(False)
                if not self._ready(pawn):
                    return
            # Leave headroom checks and any other forced posture to BL2.
            # UndoForceCrouch might also cancel an unrelated restriction.
            pawn.UnCrouch()
        except Exception:
            # An uncertain native result is never a reason to repeat an input.
            return

    def _forget_recovered(self):
        for key,ref in tuple(self._attempted.items()):
            try:
                pawn = ref()
                if pawn is not None and not pawn.bDeleteMe and pawn.InjuredState:
                    continue
            except Exception:
                continue  # An unreadable pawn is not evidence of a recovery.
            del self._attempted[key]

    def _release(self):
        self._owned.clear()
        self._address = self._weak = self._pointer = None
        self._attempted.clear()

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
        enabled = enabled is True
        if enabled!=self._enabled:
            self._enabled = enabled
            self._next = 0.
            if enabled:
                self._reported.clear()
                self._suspended = bool(self._owned)
        if not self._owned and (not enabled or self._suspended):
            return
        # Recovery and a second injury can both occur between definition polls.
        if self._attempted:
            self._forget_recovered()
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
                if all(_matches(obj,name,target) for name,_,target in _FIELDS):
                    return
                self._suspended = True
                return self._once(_OTHER if self._restore(obj) else _RESTORE)
            if not all(_matches(obj,name,original) for name,original,_ in _FIELDS):
                self._suspended = True
                return self._once(_OTHER)
            weak = getattr(getattr(sdk,"unreal",None),"WeakPointer",None)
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
