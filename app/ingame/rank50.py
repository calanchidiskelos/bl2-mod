"""Temporary host-side BAR coefficients. Only touch live instances on the game thread."""
from copy import copy
from dataclasses import dataclass
from math import isfinite
from struct import pack, unpack
from time import monotonic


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
        layout[path] = data,sign*.5
    _require(len(layout)==len(_STATS))
    return layout


@dataclass
class _Instance:
    ref: object
    created: bool
    disabled: bool
    targets: dict | None = None
    recalculate: bool = False


def _target(personal, bonus):
    # Unreal stores both coefficients as float32. Compare against the value
    # the engine can actually store, including for non-integer BAR percentages.
    _require(isfinite(personal) and personal * bonus >= 0.)
    target = unpack("f",pack("f",personal+bonus))[0]
    _require(isfinite(target) and target!=personal)
    return target


def _weapon_link(pc,modifier):
    """A skill coefficient alone cannot confirm attachment to the active gun."""
    try:
        pawn = pc.Pawn
        gun = pawn.Weapon
        if not gun or gun.Class.Name!="WillowWeapon" or gun.bDeleteMe:
            return False
        stack = gun.InstantHitDamageModifierStack
        return (len(stack)<=128 and sum(item==modifier for item in stack)==1
                and pc.Pawn==pawn and pawn.Weapon==gun)
    except Exception:
        # Some weapons are being swapped or have no accessible hit stack.
        # A missing observation never justifies adding a second modifier.
        return False


def _apply(skill,layout,enable,state,disabled,linked):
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
    weapon = None
    for i,entry in enumerate(skill.SkillEffects):
        data = entry.EffectData
        path = data.AttributeToModify._path_name()
        original,bonus = layout[path]
        mod = entry.Modifier
        _require(path not in seen and data.ModifierType==mod.Type==0
                 and data.EffectTarget==1 and data.TargetCriteria==0
                 and mod.Class.Name=="AttributeModifier")
        if path=="D_Attributes.Weapon.WeaponDamage":
            weapon = mod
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
            elif weapon is not None and _weapon_link(skill.SkillInstigator,weapon):
                linked.add(skill.SkillInstigator._get_address())
            return confirmed
        # A partially rebuilt native skill can still contain stale Modifier
        # values. Return all owned entries before the next sample.
        changes = fixed
        targets = None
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
        self._status = None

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

    def _change(self,message):
        if self._status!=message:
            self._status = message
            return message

    def _player(self,key,pc,manager,definition,layout,weak,enabled,now,linked):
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
        elif not _apply(skill,layout,enabled,state,disabled,linked):
            self._next = min(self._next,now+.10)
            return False
        if not enabled:
            self._owned.pop(key,None)
        return True

    def update(self,get_pc,sdk,enabled):
        enabled = enabled is True
        now = monotonic()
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
            linked = set()
            failure = ""
            for key,pc in owners.items():
                try:
                    if self._player(key,pc,manager,definition,layout,sdk.weak,enabled,now,linked):
                        count += 1
                except Exception as exc:
                    # An incomplete join must not prevent other players updating.
                    failure = " Verifica effetto · "+type(exc).__name__
            if not enabled:
                return self._change(_RETRY if self._owned else _OFF)
            return self._change(f"Grado Duro · +50% verificato sull’host per {count}/{len(owners)} giocatori."
                                f" Effetto confermato sulle armi equipaggiate {len(linked)}/{len(owners)}."+failure)
        except Exception as exc:
            return self._change((_WAIT if enabled else _RETRY)+" "+phase+" · "+type(exc).__name__)
