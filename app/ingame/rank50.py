"""Temporary host-side BAR coefficients. Only touch live instances on the game thread."""
from copy import copy
from dataclasses import dataclass, field
from math import isfinite
from struct import pack, unpack
from time import monotonic

from mod_features import RANK_BONUS_POINTS


_PATH = "GD_Challenges.BadassSkill.BadassSkill"
_CALC = "GD_Challenges.BadassSkill.Init_BadassBonusCalc_"
# The game uses shorter intervals and smaller spread for positive bonuses.
# Five weapon stats have independent main hand and off-hand effects.
_STATS = {
    "HealthResourcePool.HealthMaxValue_Player": ("Health_Max",1),
    "ShieldResourcePool.ShieldMaxValue": ("Shield_Max",1),
    "ShieldResourcePool.ShieldOnIdleRegenerationRate": ("Shield_Rate",1),
    "ShieldResourcePool.ShieldOnIdleRegenerationDelay": ("Shield_Delay",-1),
    "AccuracyResourcePool.AccuracyMinValue": ("Gun_Accuracy",-1),
    "OffHandAccuracyResourcePool.OffHandAccuracyMinValue": ("Gun_Accuracy",-1),
    "Weapon.WeaponDamage": ("Gun_Damage",1),
    "OffHandWeapon.WeaponDamage_Offhand": ("Gun_Damage",1),
    "Weapon.WeaponStatusEffectChanceModifier": ("StatusEffect_ProcChance",1),
    "DamageSourceModifiers.InstigatedStatusEffectDamageModifier": ("StatusEffect_Damage",1),
    "Weapon.WeaponFireInterval": ("Gun_FireRate",-1),
    "OffHandWeapon.WeaponFireInterval_Offhand": ("Gun_FireRate",-1),
    "Weapon.WeaponPerShotAccuracyImpulse": ("Gun_RecoilReduction",-1),
    "OffHandWeapon.PerShotAccuracyImpulse_Offhand": ("Gun_RecoilReduction",-1),
    "Weapon.WeaponReloadSpeed": ("Gun_ReloadSpeed",-1),
    "OffHandWeapon.WeaponReloadSpeed_Offhand": ("Gun_ReloadSpeed",-1),
    "GameplayAttributes.PlayerCriticalHitBonus": ("CriticalHitDamage",1),
    "DamageSourceModifiers.InstigatedGrenadeDamageModifier": ("Grenade_Damage",1),
    "DamageSourceModifiers.InstigatedMeleeDamageModifier": ("Melee_Damage",1),
}
_WAIT = "Grado Duro · attendo una sessione host valida."
_OFF = "Grado Duro · ripristinato il calcolo di BL2."
_RETRY = "Grado Duro · ripristino in attesa."
_RELOAD = "D_Attributes.Weapon.WeaponReloadSpeed"


def _require(condition):
    if not condition:
        raise ValueError


def _roster(pc):
    world = pc.WorldInfo
    game = world.Game
    _require(world.NetMode in (0,2) and not world.PreparingLevelNames
             and game.Class.Name=="WillowCoopGameInfo" and not game.TravelCountdownTime
             and not pc.bReturningToMenu)
    manager = game.GlobalSkillManager
    _require(not manager.bUpdatingSkills)
    owners = {}
    for pri in world.GRI.PRIArray:
        owner = pri.Owner
        _require(pri.Class.Name=="WillowPlayerReplicationInfo" and pri.WorldInfo==world
                 and not (pri.bDeleteMe or pri.bIsInactive or pri.bFromPreviousLevel
                          or pri.bBot or pri.bOnlySpectator or pri.bIsSpectator)
                 and owner.Class.Name=="WillowPlayerController" and owner.PlayerReplicationInfo==pri
                 and not owner.bDeleteMe and owner.WorldInfo==world)
        key = owner._get_address()
        _require(key and key not in owners)
        owners[key] = owner
    _require(owners.get(pc._get_address())==pc and 1<=len(owners)<=6
             and game.NumPlayers==len(owners) and (world.NetMode==2 or len(owners)==1))
    return manager,owners


def _layout(definition):
    _require(definition.Class.Name=="SkillDefinition" and definition._path_name()==_PATH)
    layout = {}
    for data in definition.SkillEffectDefinitions:
        path = data.AttributeToModify._path_name()
        _require(path.startswith("D_Attributes.") and path not in layout)
        calc,sign = _STATS[path[len("D_Attributes."):]]
        base = data.BaseModifierValue
        _require(base.InitializationDefinition._path_name()==_CALC+calc
                 and base.BaseValueAttribute is None and base.BaseValueConstant==1.
                 and abs(base.BaseValueScaleConstant-sign*.01)<1e-7
                 and data.EffectTarget==1 and data.TargetCriteria==0 and data.ModifierType==0
                 and data.GradeToStartApplyingEffect==data.PerGradeUpgradeInterval==1
                 and data.PerGradeUpgrade.BaseValueConstant==0. and not data.BonusUpgradeList)
        # Use the signed native BAR scale for all 19 effects, including both
        # hands. The engine converts the modifier into the final interval.
        layout[path] = data,sign*(RANK_BONUS_POINTS/100.)
    _require(len(layout)==len(_STATS))
    return layout


@dataclass
class _Instance:
    ref: object
    created: bool
    disabled: bool
    targets: dict | None = None
    recalculate: bool = False
    reload_slot: tuple = ()


@dataclass
class _WeaponCheck:
    pawn: int
    gun: int
    started: float
    due: float
    verify_at: float = 0.
    observe_until: float = 0.
    sampled: dict = field(default_factory=dict)
    requested: bool = False
    reported: set = field(default_factory=set)

    def linked(self,now):
        # A correct link during equip may disappear as BL2 finishes the swap.
        # Recheck once after the transition, even after a successful PRE sample.
        self.due = self.verify_at if now<self.verify_at else float("inf")


def _equal_counts(pawn,watch):
    """Read native counters only. Equality does not establish the actual clip contents."""
    gun = pawn.Weapon
    if not watch.gun or gun._get_address()!=watch.gun or gun.bDeleteMe:
        return
    count,last,reserve = gun.ReloadCnt,gun.LastClipSize,gun.AmmoNotInClip
    if (type(count) is not int or type(last) is not int or type(reserve) is not int
            or not 0<count==last<2**31 or not 0<=reserve<2**31):
        return
    try:
        size = getattr(gun,"ClipSize",None)
        size = getattr(size,"CurrentValue",size)
    except Exception:
        size = None  # The IntAttribute is optional. Do not infer a capacity.
    if type(size) is int and size!=last:
        return
    if pawn.Weapon==gun and not gun.bDeleteMe:
        return count,reserve


def _target(personal, bonus):
    # Unreal stores both coefficients as float32. Compare against the value
    # the engine can actually store, including for non-integer BAR percentages.
    _require(isfinite(personal) and personal * bonus >= 0.)
    target = unpack("f",pack("f",personal+bonus))[0]
    _require(isfinite(target) and target!=personal)
    return target


def _link_count(gun,field,modifier):
    """Read one stack. An unavailable stack cannot establish a missing link."""
    try:
        stack = getattr(gun,field)
        if len(stack)<=128:
            return sum(item==modifier for item in stack)
    except Exception:
        pass
    return None


def _weapon_link(gun,field,modifier):
    count = _link_count(gun,field,modifier)
    return None if count is None else count==1


def _reload_link(pc,state,watch):
    # Revalidate the exact, previously confirmed instance and its fixed BAR
    # entry. A transient native effect must never become our personal baseline.
    pawn,skill = pc.Pawn,state.ref()
    _require(skill is not None and skill.SkillInstigator==pc and skill.Definition._path_name()==_PATH
             and skill.SkillState==1 and not skill.bWantsToDeactivate
             and not state.recalculate and state.targets and state.disabled==bool(pc.bAwesomeSkillDisabled)
             and pawn.Class.Name=="WillowPlayerPawn" and pawn._get_address()==watch.pawn
             and pawn.Controller==pc and pawn.PlayerReplicationInfo==pc.PlayerReplicationInfo and not pawn.bDeleteMe
             and pawn.WorldInfo==pc.WorldInfo and pc.PlayerReplicationInfo.bSaveGameLoaded
             and not pc.PlayerReplicationInfo.bIsSaving and not pc.bReturningToMenu
             and not getattr(pc.WorldInfo.Game,"TravelPostCountdownTime",0))
    gun = pawn.Weapon
    _require(gun.Class.Name=="WillowWeapon" and not gun.bDeleteMe and gun.WorldInfo==pc.WorldInfo
             and gun.Instigator==pawn and (not watch.gun or gun._get_address()==watch.gun))
    index,address = state.reload_slot
    entry = skill.SkillEffects[index]
    data,mod = entry.EffectData,entry.Modifier
    base = data.BaseModifierValue
    target = state.targets[_RELOAD]
    _require(data.AttributeToModify._path_name()==_RELOAD and mod._get_address()==address
             and mod.Class.Name=="AttributeModifier" and data.ModifierType==mod.Type==0
             and data.EffectTarget==1 and data.TargetCriteria==0
             and base.InitializationDefinition is None and base.BaseValueAttribute is None
             and base.BaseValueScaleConstant==1. and base.BaseValueConstant==target)
    count = _link_count(gun,"ReloadTimeModifierStack",mod)
    _require(pc.Pawn==pawn and pawn.Weapon==gun and not gun.bDeleteMe and not state.recalculate)
    watch.gun = gun._get_address()
    return skill,count,mod.Value==target


def _weapon_checks(pc,damage,reload):
    """None means no primary weapon in hand. Each link can also be unreadable."""
    try:
        pawn = pc.Pawn
        gun = pawn.Weapon
        if gun is None:
            return None
        if gun.Class.Name=="WillowWeapon" and not gun.bDeleteMe:
            hit = _weapon_link(gun,"InstantHitDamageModifierStack",damage)
            speed = _weapon_link(gun,"ReloadTimeModifierStack",reload)
            if pc.Pawn==pawn and pawn.Weapon==gun and not gun.bDeleteMe:
                return hit,speed
    except Exception:
        pass
    return None,None


def _weapon_report(checks):
    if not checks:
        return ""
    equipped = [row for row in checks if row is not None]
    parts = []
    for label,links in zip(("danno","ricarica"),zip(*equipped)):
        unknown = links.count(None)
        if len(links)>unknown:
            parts.append(f"{label} {links.count(True)}/{len(links)-unknown}")
        if unknown:
            parts.append(f"dati {label} non disponibili per {unknown}")
    if len(equipped)<len(checks):
        parts.append(f"senza arma in mano {len(checks)-len(equipped)}")
    return " Armi principali · "+" · ".join(parts)+"."


def _apply(skill,layout,enable,state,disabled,checks):
    """Add to the native BAR modifier, never to the final weapon or pawn stat.

    A token event invalidates just that player's snapshot. Give the engine a
    native refresh before taking a new one. Never sample our own running bonus.
    """
    _require(skill.GetGrade()==1 and skill.SkillState==1 and not skill.bWantsToDeactivate)
    if enable and skill.bForceRefreshModifiersNextTick:
        return False
    seen = set()
    native = []
    fixed = []
    confirmed = True
    damage = reload = None
    for i,entry in enumerate(skill.SkillEffects):
        data = entry.EffectData
        path = data.AttributeToModify._path_name()
        original,bonus = layout[path]
        mod = entry.Modifier
        _require(path not in seen and data.ModifierType==mod.Type==0
                 and data.EffectTarget==1 and data.TargetCriteria==0
                 and mod.Class.Name=="AttributeModifier")
        if path=="D_Attributes.Weapon.WeaponDamage":
            damage = mod
        elif path==_RELOAD:
            reload = mod
            reload_slot = i,mod._get_address()
        seen.add(path)
        base = data.BaseModifierValue
        stock = original.BaseModifierValue
        _require(base.BaseValueAttribute is None)
        if base.InitializationDefinition is None:
            _require(state.targets is not None and base.BaseValueScaleConstant==1.
                     and base.BaseValueConstant==state.targets[path])
            fixed.append((i,stock))
            if mod.Value!=state.targets[path]:
                confirmed = False
        else:
            _require(base.InitializationDefinition==stock.InitializationDefinition
                     and base.BaseValueConstant==stock.BaseValueConstant
                     and base.BaseValueScaleConstant==stock.BaseValueScaleConstant)
            native.append((i,path,stock,mod.Value,bonus))
    _require(len(seen)==len(layout))
    if state.targets is not None:
        if enable and not native and not state.recalculate and disabled==state.disabled:
            if not confirmed:
                skill.bForceRefreshModifiersNextTick = True
            else:
                state.reload_slot = reload_slot
                checks.append(_weapon_checks(skill.SkillInstigator,damage,reload))
            return confirmed
        # A partially rebuilt native skill can still contain stale Modifier
        # values. Return all owned entries before the next sample.
        changes = fixed
        targets = None
        state.reload_slot = ()
    elif enable and state.recalculate:
        # Another token was spent after our previous native refresh. Sample
        # only after this last transaction has been applied by the manager.
        skill.bForceRefreshModifiersNextTick = True
        state.recalculate = False
        return False
    elif enable:
        targets = {}
        changes = []
        for i,path,stock,personal,bonus in native:
            target = _target(0. if disabled else personal,bonus)
            targets[path] = target
            replacement = copy(stock)
            replacement.BaseValueConstant = target
            replacement.BaseValueScaleConstant = 1.
            replacement.InitializationDefinition = None
            changes.append((i,replacement))
    else:
        return True
    effects = [copy(item) for item in skill.SkillEffects]
    for i,replacement in changes:
        data = copy(effects[i].EffectData)
        data.BaseModifierValue = copy(replacement)
        effects[i].EffectData = data
    if targets is not None:
        state.targets = targets
    if changes:
        skill.SkillEffects = effects
    skill.bForceRefreshModifiersNextTick = True
    state.targets = targets
    state.disabled = disabled
    state.recalculate = False
    return False


class Rank50:
    def __init__(self):
        self._enabled = False
        self._next = self._last = 0.
        self._owned = {}
        self._missing = {}
        self._status = self._summary = self._pending = None
        self._announce = 0.
        self._weapons = {}
        self._delays = {}
        self._report_after = 0.
        self._equal = {}
        self._count_after = {}

    def _late(self,watch,stage):
        if stage not in watch.reported:
            watch.reported.add(stage)
            self._delays[stage] = self._delays.get(stage,0)+1

    def weapon_event(self,get_pc,obj):
        """Observe a swap or a reload. No writes or skill manager calls in a weapon hook."""
        if not self._enabled or not self._owned:
            return
        try:
            kind = obj.Class.Name
            if kind=="WillowWeapon":
                pawn = obj.Instigator
                if pawn is None or pawn.Weapon!=obj:
                    return  # AI, secondary hand, holstered weapon or inventory preview.
            elif kind=="WillowPlayerPawn":
                pawn = obj
            elif kind=="WillowPlayerController":
                pawn = obj.Pawn
            else:
                return
            pc = pawn.Controller
            key = pc._get_address()
            state = self._owned.get(key)
            if (not state or not state.reload_slot or state.recalculate or pc.Pawn!=pawn
                    or kind=="WillowPlayerController" and pc!=obj):
                return
            now = monotonic()
            body = pawn._get_address()
            gun = pawn.Weapon._get_address() if pawn.Weapon is not None else 0
            watch = self._weapons.get(key)
            if not watch or (watch.pawn,watch.gun)!=(body,gun) or now-watch.started>=1.:
                if not body or pc.WorldInfo!=get_pc().WorldInfo:
                    return
                watch = self._weapons[key] = _WeaponCheck(body,gun,now,now)
            if kind=="WillowPlayerPawn":
                # Re-arm a completed check even when the same weapon returns.
                # Coalesce duplicate notifications without delaying verification.
                if now>=watch.verify_at:
                    if watch.due==float("inf"):
                        # The previous one-second window may be about to expire.
                        watch.started = now
                    watch.verify_at = now+.10
                    watch.observe_until = now+.50
                    watch.due = now
                    watch.sampled.clear()
                return
            # ServerPerformReload and TimeWeaponReload can occur in the same
            # frame. Neither PRE hook proves a round actually entered the clip.
            stage = "richiesta al server" if kind=="WillowPlayerController" else "chiamata sull’arma"
            if now-watch.sampled.get(stage,-1.)>=.04:
                watch.sampled[stage] = now
                watch.due = now
                _,links,correct = _reload_link(pc,state,watch)
                if links==1 and correct:
                    watch.linked(now)
                elif links is not None:
                    self._late(watch,stage)
                # Keep the two PRE stages independent, even within the same frame.
                # Optional fields must never change the modifier check above.
                if now<watch.observe_until and now>=self._count_after.get(stage,0.):
                    reading = _equal_counts(pawn,watch)
                    if reading is not None:
                        self._equal[stage] = reading
                        self._count_after[stage] = now+10.
        except Exception:
            return  # Not all callers have a live player or an equipped weapon.

    def _service_weapons(self,get_pc,now):
        roster = None
        for key,watch in tuple(self._weapons.items()):
            age = now-watch.started
            if age>=1. or key not in self._owned:
                self._weapons.pop(key,None)
                continue
            if now<watch.due:
                continue
            watch.due = now+.05 if age<.3 else now+.2
            try:
                if roster is None:
                    roster = _roster(get_pc())
                manager,owners = roster
                pc = owners[key]
                skill,links,correct = _reload_link(pc,self._owned[key],watch)
                if links is None:
                    continue
                if links==1 and correct:
                    watch.linked(now)
                    continue
                if age>=.15:
                    self._late(watch,"controllo differito")
                # One native refresh, never append, remove or copy a stack entry.
                if (not watch.requested and links<=1 and not skill.bForceRefreshModifiersNextTick
                        and skill.GetGrade()==1
                        and manager.GetActiveSkillForInstigatorByDefinition(pc,skill.Definition)==skill
                        and not manager.bUpdatingSkills):
                    watch.requested = True
                    skill.bForceRefreshModifiersNextTick = True
            except Exception:
                continue  # A swap can cross a holster, save, or native skill update.

    def dirty(self,owner=None):
        # Post hooks merely schedule work. Never alter a skill inside a native
        # transaction or delay, block or replay an incoming reward.
        if owner is None:
            for instance in self._owned.values():
                instance.recalculate = True
        else:
            if not self._owned:
                return
            instance = self._owned.get(owner._get_address())
            if instance is not None:
                instance.recalculate = True
        self._next = min(self._next,self._last+.10)

    def _change(self,summary,checks=()):
        message = summary+_weapon_report(checks)
        if message==self._status:
            self._pending = None
            return
        # Debounce weapon-only log changes during swaps. Never delay a skill
        # update, a roster change, or a failure to verify the bonus itself.
        if checks and summary==self._summary:
            if self._pending!=message:
                self._pending = message
                self._announce = self._last+2.
            if self._last<self._announce:
                return
        self._pending = None
        self._summary,self._status = summary,message
        return message

    def _player(self,key,pc,manager,definition,layout,weak,enabled,now,checks):
        pri = pc.PlayerReplicationInfo
        if (not pri.bSaveGameLoaded or pri.bIsSaving or not pc.Pawn
                or pc.Pawn.bDeleteMe or pc.Pawn.WorldInfo!=pc.WorldInfo):
            return False
        skill = manager.GetActiveSkillForInstigatorByDefinition(pc,definition)
        state = self._owned.get(key)
        created = False
        if state is None or skill is None or state.ref()!=skill:
            self._owned.pop(key,None)
            state = None
            if not enabled:
                return True
        if skill is None:
            # Let the engine complete its own activation first. If the player
            # has toggled BAR off, provide a session instance without touching
            # the saved preference or calling any player reward setter.
            if (not pc.bAwesomeSkillDisabled or not manager.bAllowSkillActivation
                    or now-self._missing.setdefault(key,now)<1.
                    or any(x.Definition==definition and x.SkillInstigator==pc for x in manager.ActiveSkills)):
                return False
            self._missing[key] = now
            if manager.ActivateSkill(pc,definition,None,1) is False:
                return False
            skill = manager.GetActiveSkillForInstigatorByDefinition(pc,definition)
            if skill is None:
                return False
            created = True
        self._missing.pop(key,None)
        _require(skill.Definition==definition and skill.SkillInstigator==pc)
        disabled = bool(pc.bAwesomeSkillDisabled)
        if state is None:
            # Claim only the instance. Unknown fixed values are never adopted.
            state = self._owned[key] = _Instance(weak(skill),created,disabled)
        if not enabled and not state.created and state.targets is None:
            # An invalid or foreign skill may have failed our first check.
            # There is no owned entry in it to undo.
            self._owned.pop(key,None)
            return True
        if not enabled and state.created and disabled:
            manager.DeactivateSkill(pc,definition,False)
            _require(manager.GetActiveSkillForInstigatorByDefinition(pc,definition)!=skill)
        elif not _apply(skill,layout,enabled,state,disabled,checks):
            self._next = min(self._next,now+.10)
            return False
        if not enabled:
            self._owned.pop(key,None)
        return True

    def update(self,get_pc,sdk,enabled):
        enabled = enabled is True
        now = monotonic()
        if not enabled:
            self._weapons.clear()
            self._delays.clear()
            self._equal.clear()
            self._count_after.clear()
        note = self._update(get_pc,sdk,enabled,now)
        if self._weapons:
            self._service_weapons(get_pc,now)
        if self._delays and now>=self._report_after:
            stages = " · ".join(f"{stage} {count}" for stage,count in self._delays.items())
            delay = f"Grado Duro · Ricarica · collegamento non confermato · {stages}."
            self._report_after = now+10.
            self._delays.clear()
            note = f"{note} {delay}" if note else delay
        if self._equal:
            stages = " · ".join(f"{stage} (ReloadCnt = LastClipSize = {count}, riserva {reserve})"
                                for stage,(count,reserve) in self._equal.items())
            reading = f"Grado Duro · Dopo cambio arma · {stages}."
            self._equal.clear()
            note = f"{note} {reading}" if note else reading
        return note

    def _update(self,get_pc,sdk,enabled,now):
        if self._enabled==enabled and (now<self._next or (not enabled and not self._owned)):
            return
        self._enabled,self._last,self._next = enabled,now,now+1.
        if not enabled:
            self._missing.clear()
        phase = "sessione"
        try:
            manager,owners = _roster(get_pc())
            self._owned = {k:v for k,v in self._owned.items() if k in owners and v.ref() is not None}
            self._missing = {k:v for k,v in self._missing.items() if k in owners}
            if not enabled and not self._owned:
                return self._change(_OFF)
            phase = "definizione"
            definition = sdk.find_object("WillowGame.SkillDefinition",_PATH)
            layout = _layout(definition)
            count = 0
            checks = []
            failure = ""
            for key,pc in owners.items():
                try:
                    if self._player(key,pc,manager,definition,layout,sdk.weak,enabled,now,checks):
                        count += 1
                except Exception as exc:
                    # An incomplete join must not prevent other players updating.
                    failure = " Verifica effetto · "+type(exc).__name__
            if not enabled:
                return self._change(_RETRY if self._owned else _OFF)
            return self._change(f"Grado Duro · +{RANK_BONUS_POINTS}% verificato sull’host per {count}/{len(owners)} giocatori."
                                +failure,checks)
        except Exception as exc:
            return self._change((_WAIT if enabled else _RETRY)+" "+phase+" · "+type(exc).__name__)
