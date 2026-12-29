"""Retire stale duplicate Axton kill skills, never edit movement or a skill definition."""
from math import isclose, isfinite
from time import monotonic

from .lobby import _identity
from .rank50 import _roster
from .session_tools import connections_ready


_PATH = "GD_Soldier_Skills.Guerrilla.Onslaught"
_SPEED = "D_Attributes.GameplayAttributes.FootSpeed"
_DAMAGE = "D_Attributes.Weapon.WeaponDamage"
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


def _effects(skill,grade):
    if (skill.SkillState!=1 or skill.bWantsToDeactivate or skill.bForceRefreshModifiersNextTick
            or skill.AdditionalSkillTarget is not None or skill.Definition.Class.Name!="SkillDefinition"
            or not 1<=grade<=11 or len(skill.SkillEffects)!=2):
        raise ValueError
    effects = {}
    for row in skill.SkillEffects:
        path = row.EffectData.AttributeToModify._path_name()
        mod = row.Modifier
        if (mod.Class.Name!="AttributeModifier" or mod.Type!=0
                or not isclose(mod.Value,grade*(.12 if path==_SPEED else .06),abs_tol=.00001)):
            raise ValueError
        effects[path] = _address(mod)
    return effects[_SPEED],effects[_DAMAGE]


def _copies(manager,owner,stack,now):
    if not isfinite(now) or len(manager.ActiveSkills)>1024:
        raise ValueError
    copies = {}
    modifiers = set()
    for skill in manager.ActiveSkills:
        if (skill is None or skill.Class.Name!="Skill" or skill.SkillInstigator!=owner
                or skill.Definition is None or skill.Definition._path_name()!=_PATH):
            continue
        stamp = skill.ActivatedTime
        grade = skill.GetGrade()
        speed,damage = _effects(skill,grade)
        if (not 0<=stamp<=now or speed not in stack or speed==damage
                or speed in modifiers or damage in modifiers):
            raise ValueError
        modifiers.update((speed,damage))
        copies[(_address(skill),stamp,grade,speed,damage)] = skill
    if len({key[2] for key in copies})>1:
        raise ValueError
    return copies


class Onslaught:
    """Game thread only. Keep primitive identities between observations, never a UE object."""
    def __init__(self):
        self._next = 0.
        self._seen = {}
        self._pending = {}
        self._blocked = set()
        self._peak = self._removed = self._unresolved = 0

    def diagnostics(self):
        return self._peak,self._removed,self._unresolved

    def _stop(self,key):
        self._blocked.add(key)
        self._unresolved = min(65535,self._unresolved+1)
        return "Onslaught · rimozione non confermata. Controllo sospeso per il personaggio."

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
        self._blocked.intersection_update(current)
        # Suspend only the affected player's confirmation during menus and saves.
        self._pending = {k:v for k,v in self._pending.items() if k in current}
        note = None
        for key in tuple(self._pending):
            if key not in guests:
                continue
            old,keep = self._pending.pop(key)
            try:
                stack = {_address(mod) for mod in guests[key].Pawn.GroundSpeedModifierStack}
                if (old[3] in stack or len(manager.ActiveSkills)>1024
                        or any(s is not None and _address(s)==old[0] for s in manager.ActiveSkills)):
                    return self._stop(key)
                if keep[3] not in stack:
                    # Natural expiry can coincide with confirmation. Don't
                    # claim a repair or lock this guest out of future checks.
                    if world.TimeSeconds-keep[1]>=7.:
                        previous.pop(key,None)
                        continue
                    return self._stop(key)
            except Exception:
                return self._stop(key)
            self._removed = min(65535,self._removed+1)
            if self._removed==1:
                note = "Onslaught · prima copia in eccesso rimossa e verificata."
        for key,owner in guests.items():
            if key in self._blocked:
                continue
            try:
                stack = owner.Pawn.GroundSpeedModifierStack
                if not 2<=len(stack)<=256:
                    continue
                # Most frames need no walk of the global skill list.
                speeds = [_address(m) for m in stack if m is not None and m.Type==0 and m.Value>0
                          and isclose(m.Value,round(m.Value/.12)*.12,abs_tol=.00001)]
                if len(speeds)<2 or len(set(speeds))!=len(speeds):
                    continue
                now = world.TimeSeconds
                copies = _copies(manager,owner,set(speeds),now)
                if len(copies)<2:
                    continue
                self._peak = max(self._peak,len(copies))
                self._seen[key] = set(copies)
                ordered = sorted(copies,key=lambda k:k[1])
                old,keep = ordered[0],ordered[-1]
                if (old not in previous.get(key,()) or now-old[1]<_GRACE or manager.bUpdatingSkills
                        or _guest(pc,owner)!=key[-3:] or not connections_ready(world,world.GRI.PRIArray)):
                    continue
            except Exception:
                continue
            # Exactly one instance per pass. A manager-wide removal would also
            # cancel the newest activation and could interfere with other skills.
            try:
                copies[old].Deactivate()
            except Exception:
                return self._stop(key)
            self._pending[key] = old,keep
            self._next = tick+.35
            return note
        return note
