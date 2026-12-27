"""Temporary host-side BAR coefficients. Only touch live instances on the game thread."""
from copy import copy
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
    _require(owners.get(pc._get_address())==pc and 1<=len(owners)<=5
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


def _apply(skill,layout,enable,owned,claim):
    """Build a complete replacement before touching any live data.

    Keep BL2's Modifier objects and contexts. A refresh recalculates the
    existing stack, including when a player spends tokens during the override.
    """
    # IntAttributeProperty is not directly available in every SDK build.
    _require(skill.GetGrade()==1 and skill.SkillState==1 and not skill.bWantsToDeactivate)
    seen = set()
    changes = []
    confirmed = True
    for i,entry in enumerate(skill.SkillEffects):
        data = entry.EffectData
        path = data.AttributeToModify._path_name()
        original,target = layout[path]
        mod = entry.Modifier
        _require(path not in seen and data.ModifierType==mod.Type==0
                 and data.EffectTarget==1 and data.TargetCriteria==0
                 and mod.Class.Name=="AttributeModifier")
        seen.add(path)
        base = data.BaseModifierValue
        stock = original.BaseModifierValue
        _require(base.BaseValueAttribute is None)
        fixed = base.InitializationDefinition is None
        if fixed:
            _require(owned and base.BaseValueConstant==target and base.BaseValueScaleConstant==1.)
        else:
            _require(base.InitializationDefinition==stock.InitializationDefinition
                     and base.BaseValueConstant==stock.BaseValueConstant
                     and base.BaseValueScaleConstant==stock.BaseValueScaleConstant)
        if fixed!=enable:
            replacement = copy(stock)
            if enable:
                replacement.BaseValueConstant = target
                replacement.BaseValueScaleConstant = 1.
                replacement.InitializationDefinition = None
            changes.append((i,replacement))
        if enable and mod.Value!=target:
            confirmed = False
    _require(len(seen)==len(layout))
    if changes:
        effects = [copy(item) for item in skill.SkillEffects]
        for i,replacement in changes:
            data = copy(effects[i].EffectData)
            data.BaseModifierValue = replacement
            effects[i].EffectData = data
        if enable:
            claim()
        skill.SkillEffects = effects
    if changes or not confirmed:
        skill.bForceRefreshModifiersNextTick = True
    return confirmed and not changes


class Rank50:
    def __init__(self):
        self._enabled = False
        self._next = self._last = 0.
        self._owned = {}
        self._missing = {}
        self._status = None

    def dirty(self):
        # Post hooks merely schedule work. Never alter a skill inside a native
        # transaction or delay, block or replay an incoming reward.
        self._next = min(self._next,self._last+.10)

    def _change(self,message):
        if self._status!=message:
            self._status = message
            return message

    def _player(self,key,pc,manager,definition,layout,weak,enabled,now):
        pri = pc.PlayerReplicationInfo
        if (not pri.bSaveGameLoaded or pri.bIsSaving or not pc.Pawn
                or pc.Pawn.bDeleteMe or pc.Pawn.WorldInfo!=pc.WorldInfo):
            return False
        skill = manager.GetActiveSkillForInstigatorByDefinition(pc,definition)
        ref,created = self._owned.get(key,(None,False))
        previous = ref() if ref is not None else None
        owned = previous is not None and previous==skill
        if not owned:
            self._owned.pop(key,None)
            created = False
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
        def claim():
            self._owned[key] = weak(skill),created

        if created and not owned:
            # We also own a newly created temporary skill if its first
            # refresh fails. Never claim an existing skill before validation.
            claim()
        if not enabled and created and pc.bAwesomeSkillDisabled:
            manager.DeactivateSkill(pc,definition,False)
            _require(manager.GetActiveSkillForInstigatorByDefinition(pc,definition)!=skill)
        elif not _apply(skill,layout,enabled,owned,claim):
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
            self._owned = {k:v for k,v in self._owned.items() if k in owners and v[0]() is not None}
            self._missing = {k:v for k,v in self._missing.items() if k in owners}
            if not enabled and not self._owned:
                return self._change(_OFF)
            phase = "definizione"
            definition = sdk.find_object("WillowGame.SkillDefinition",_PATH)
            layout = _layout(definition)
            count = 0
            failure = ""
            for key,pc in owners.items():
                try:
                    if self._player(key,pc,manager,definition,layout,sdk.unreal.WeakPointer,enabled,now):
                        count += 1
                except Exception as exc:
                    # An incomplete join must not prevent other players updating.
                    failure = " Verifica effetto · "+type(exc).__name__
            if not enabled:
                return self._change(_RETRY if self._owned else _OFF)
            return self._change(f"Grado Duro · 50% verificato sull’host per {count}/{len(owners)} giocatori."+failure)
        except Exception as exc:
            return self._change((_WAIT if enabled else _RETRY)+" "+phase+" · "+type(exc).__name__)
