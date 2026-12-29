"""Retire duplicate non-stacking kill skills, never edit movement or a skill definition."""
from math import isclose, isfinite
from time import monotonic

from .lobby import _identity
from .rank50 import _roster
from .session_tools import connections_ready


_PATH = "GD_Soldier_Skills.Guerrilla.Onslaught"
_SPEED = "D_Attributes.GameplayAttributes.FootSpeed"
_DAMAGE = "D_Attributes.Weapon.WeaponDamage"
_GAIGE = "GD_Tulip_Mechromancer_Skills.BestFriendsForever.UnstoppableForce"
_SHIELD = "D_Attributes.ShieldResourcePool.ShieldPassiveRegenerationRate"
# Exact non-stacking kill buffs only. In particular, never follow child skills,
# passive feedback effects or custom stack counters such as Bloodlust/Anarchy.
_KILL_SKILLS = frozenset((
    _PATH,
    "GD_Soldier_Skills.Gunpowder.MetalStorm",
    "GD_Soldier_Skills.Survival.QuickCharge",
    "GD_Siren_Skills.Motion.KineticReflection",
    "GD_Siren_Skills.Motion.Inertia",
    "GD_Siren_Skills.Harmony.LifeTap",
    "GD_Siren_Skills.Cataclysm.BlightPhoenix",
    "GD_Assassin_Skills.Sniping.Killer",
    "GD_Assassin_Skills.Bloodshed.FollowThrough",
    "GD_Assassin_Skills.Bloodshed.Grim",
    "GD_Mercenary_Skills.Gun_Lust.LayWaste",
    "GD_Mercenary_Skills.Rampage.5Shotsor6",
    "GD_Mercenary_Skills.Brawn.ImTheJuggernaut",
    _GAIGE,
    "GD_Tulip_Mechromancer_Skills.LittleBigTrouble.EvilEnchantress",
    "GD_Lilac_Skills_Bloodlust.Skills.BloodyTwitch",
    "GD_Lilac_Skills_Bloodlust.Skills.NervousBlood",
    "GD_Lilac_Skills_Hellborn.Skills.FuelTheFire",
))
_GRACE = 8.  # Beyond a normal seven-second activation.


def _address(obj):
    address = obj._get_address()
    if not address:
        raise ValueError
    return address


def _guest(pc,owner):
    from .coop import member_pawn, respawning
    pri = owner.PlayerReplicationInfo
    pawn = owner.Pawn
    if (pawn is None or pri.Team!=pc.WorldInfo.Game.Teams[0]
            or not pri.bSaveGameLoaded or pri.bIsSaving or pri.bGFxMenuOpen
            or owner.bReturningToMenu or owner.bCinematicMode or owner.TradeManager is not None):
        return None
    identity = tuple(map(_address,(pri,owner,pawn)))
    if member_pawn(pc,identity,pri)==pawn and not respawning(owner,pawn):
        return identity


def _eligible(definition):
    return (definition.Class.Name=="SkillDefinition" and definition.SkillType==3
            and definition.DurationType==0 and definition.TrackedSkillType in (0,1)
            and definition.CustomStackCount is None)


def _snapshot(manager,guests):
    # One bounded traversal across all guests. Never hold a native iterator
    # across Deactivate(), or a reference to any native object across ticks.
    active = manager.ActiveSkills
    if len(active)>1024:
        raise ValueError
    by_owner = {key[-2]:key for key in guests}
    definitions,groups,live = {},{},set()
    for skill in active:
        if skill is None:
            continue
        addr = _address(skill)
        if addr in live:
            raise ValueError
        live.add(addr)
        if skill.Class.Name!="Skill":
            continue
        owner = skill.SkillInstigator
        if owner is None:
            continue
        key = by_owner.get(_address(owner))
        if key is None:
            continue
        definition = skill.Definition
        if definition is None:
            continue
        ref = _address(definition)
        if ref not in definitions:
            path = definition._path_name() if _eligible(definition) else None
            definitions[ref] = path if path in _KILL_SKILLS else None
        path = definitions[ref]
        if path:
            groups.setdefault((key,path),[]).append(skill)
    return groups,live


def _speed_stack(owner):
    stack = owner.Pawn.GroundSpeedModifierStack
    if len(stack)>256:
        raise ValueError
    result = {_address(mod) for mod in stack}
    if len(result)!=len(stack):
        raise ValueError
    return result


def _effects(skill,path,grade):
    # Ignore dynamic amounts when comparing copies (Krieg's Bloodlust count
    # and Gaige's shield capacity can change). Require distinct live modifiers.
    effects = skill.SkillEffects
    if not 1<=len(effects)<=32:
        raise ValueError
    layout,refs = [],[]
    speed = None
    for row in effects:
        attr = row.EffectData.AttributeToModify
        name = attr._path_name() if attr is not None else None
        mod = row.Modifier
        if mod is None or mod.Class.Name!="AttributeModifier" or not isfinite(mod.Value):
            raise ValueError
        refs.append(_address(mod))
        layout.append((name,mod.Type))
        if name==_SPEED:
            if speed is not None:
                raise ValueError
            speed = refs[-1]
        if path==_PATH:
            if mod.Type!=0 or not isclose(mod.Value,grade*(.12 if name==_SPEED else .06),abs_tol=.00001):
                raise ValueError
        if path==_GAIGE and name==_SPEED and not isclose(mod.Value,grade*.07,abs_tol=.00001):
            raise ValueError
    if path==_PATH and (len(layout)!=2 or set(layout)!={(_SPEED,0),(_DAMAGE,0)}):
        raise ValueError
    if path==_GAIGE and (len(layout)!=3 or set(layout)!={(_SPEED,0),(_SHIELD,2),(None,0)}):
        raise ValueError
    if not any(name for name,_ in layout):
        raise ValueError
    return tuple(layout),tuple(refs),speed


def _pair(group,path,owner,now):
    # Reject partial, mixed, re-used or differently targeted activations.
    # Validate the full effects only on the two instances needed for this pass.
    if not isfinite(now):
        raise ValueError
    definition = group[0].Definition
    stamps = []
    for skill in group:
        stamp = skill.ActivatedTime
        if (skill.Definition!=definition or skill.SkillState!=1 or skill.bWantsToDeactivate
                or skill.bForceRefreshModifiersNextTick or skill.AdditionalSkillTarget is not None
                or not 0<=stamp<=now):
            raise ValueError
        stamps.append(stamp)
    first = group[stamps.index(min(stamps))]
    last = group[len(group)-1-stamps[::-1].index(max(stamps))]
    grade = first.GetGrade()
    if type(grade) is not int or not 1<=grade<=11 or last.GetGrade()!=grade:
        raise ValueError
    a,old_refs,old_speed = _effects(first,path,grade)
    b,new_refs,new_speed = _effects(last,path,grade)
    if a!=b or len(set(old_refs+new_refs))!=len(old_refs)+len(new_refs):
        raise ValueError
    if old_speed is not None and not {old_speed,new_speed}<=_speed_stack(owner):
        raise ValueError
    # Duration is zero for native kill skills. Never shorten a positive override.
    duration = first.Duration
    if not isfinite(duration) or duration<0:
        raise ValueError
    old = (_address(first),first.ActivatedTime,grade,old_speed,old_refs,_address(definition))
    keep = (_address(last),last.ActivatedTime,grade,new_speed)
    return first,old,keep,max(_GRACE,duration+1.)


class Onslaught:
    """Game thread only. Keep primitive identities between observations, never a UE object."""
    def __init__(self):
        self._next = 0.
        self._last = ()
        self._seen = {}
        self._pending = {}
        self._blocked = set()
        self._peak = self._removed = self._unresolved = 0

    def diagnostics(self):
        return self._peak,self._removed,self._unresolved

    def _stop(self,key):
        self._blocked.add(key)
        self._unresolved = min(65535,self._unresolved+1)
        return f"Abilità · {key[1].rsplit('.',1)[-1]} · rimozione non confermata. Controllo sospeso."

    def update(self,get_pc,lobby,enabled):
        tick = monotonic()
        if tick<self._next:
            return
        self._next = tick+1.
        previous,self._seen = self._seen,{}
        if not enabled or not lobby.active or lobby.closing or not lobby.separate_host:
            return
        try:
            from .coop import valid_size
            pc = get_pc()
            world = pc.WorldInfo
            if (world.NetMode!=2 or lobby.identity!=_identity(pc) or not lobby._owns_split(pc)
                    or not connections_ready(world,world.GRI.PRIArray)):
                return
            manager,owners = _roster(pc)
            if not valid_size(pc,len(owners)):
                return
            session = (*lobby.identity,_address(manager))
            current = {(*session,_address(owner.PlayerReplicationInfo),_address(owner),
                        _address(owner.Pawn)):owner for owner in owners.values()
                       if owner!=pc and owner.Pawn is not None}
            guests = {k:owner for k,owner in current.items() if _guest(pc,owner)==k[-3:]}
        except Exception:
            return
        self._blocked = {k for k in self._blocked if k[0] in current}
        self._pending = {k:v for k,v in self._pending.items() if k[0] in current}
        if not guests:
            return
        try:
            groups,live = _snapshot(manager,guests)
            now = world.TimeSeconds
        except Exception:
            return
        note = None
        for key in tuple(self._pending):
            guest,path = key
            if guest not in guests:
                continue
            old,keep = self._pending.pop(key)
            try:
                if old[0] in live:
                    return self._stop(key)
                present = keep[0] in live
                if old[3] is not None:
                    stack = _speed_stack(guests[guest])
                    if old[3] in stack:
                        return self._stop(key)
                    present = present and keep[3] in stack
                if not present:
                    if now-keep[1]>=7.:
                        previous.pop(key,None)
                        continue  # May have expired naturally between observations.
                    return self._stop(key)
            except Exception:
                return self._stop(key)
            self._removed = min(65535,self._removed+1)
            if self._removed==1:
                note = f"Abilità · {path.rsplit('.',1)[-1]} · prima copia in eccesso rimossa e verificata."

        eligible = []
        for key,group in groups.items():
            if key in self._blocked or len(group)<2:
                continue
            guest,path = key
            try:
                first,old,keep,grace = _pair(group,path,guests[guest],now)
                self._peak = max(self._peak,len(group))
                # Retain only candidate identities. Next tick may have a different
                # newest activation, including when kills occur in quick succession.
                stamps = {_address(skill):skill.ActivatedTime for skill in group}
                self._seen[key] = old,stamps
                if key not in previous:
                    continue
                prior,observed = previous[key]
                if (observed.get(old[0])==old[1] and now-old[1]>=grace
                        and prior[2]==old[2] and prior[5]==old[5]
                        and (prior[0]!=old[0] or prior==old)):
                    eligible.append((key,first,old,keep))
            except Exception:
                continue
        if not eligible:
            return note
        # Round robin across players AND abilities. Never remove the last copy,
        # even if its nominal duration elapsed (class mods may extend it).
        eligible.sort(key=lambda row:row[0])
        selected = next((row for row in eligible if row[0]>self._last),eligible[0])
        key,first,old,keep = selected
        self._last = key
        guest,path = key
        try:
            if (manager.bUpdatingSkills or manager!=world.Game.GlobalSkillManager
                    or lobby.identity!=_identity(pc) or not lobby._owns_split(pc)
                    or _guest(pc,guests[guest])!=guest[-3:]
                    or not connections_ready(world,world.GRI.PRIArray)
                    or not _eligible(first.Definition) or first.Definition._path_name()!=path
                    or first.SkillInstigator!=guests[guest] or first.bWantsToDeactivate
                    or first.ActivatedTime!=old[1]):
                return note
        except Exception:
            return note
        try:
            first.Deactivate()
        except Exception:
            return self._stop(key)
        self._pending[key] = old,keep
        self._next = tick+.35
        return note
