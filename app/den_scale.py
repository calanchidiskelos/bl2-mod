"""Reversible local spawn limits for recognized BL2 groups and stock bandits.

The game chooses every actor. No changes to global population limits, shared
definitions, encounter scripts, spawn counters or random selection weights.
Field names were checked against https://github.com/RobChiocchio/BL2-SDK/tree/master/bl2-sdk
and actual 9218157 metadata. Offsets in older headers differ from this build.
"""
from collections import OrderedDict
import ctypes as ct
from dataclasses import dataclass, field
from itertools import chain
import re
import threading
from time import monotonic

from auto_collect import _process
import bl2_objects as objects
from deathtrap import PatchError
from mob_observer import _COMMON, _kind
import solo_bl2 as live
import steam_bl2


_DEN = "PopulationOpportunityDen"
_AREA = re.compile(
    r"(?:ash|caverns|cove|dam|damtop|dust|fridge|frost|fyrestone|grass|grass_lynchwood|"
    r"ice|outwash|pandorapark|southernshelf|stockade|tundratrain)_(?:combat|dynamic)"
    r"\.theworld:persistentlevel\.populationopportunityden_\d+", re.I,
)
_SPECIAL = re.compile("boss|mission|quest|tutorial|script|named|unique|champion|badass|friendly|neutral", re.I)
_RAKK = re.compile(r"southernshelf_p\.theworld:persistentlevel\.populationopportunityden_\d+", re.I)
# On the server consider ordinary streaming levels from any map or DLC.
# A package name alone never qualifies a group. New areas must also match
# the exact population family and ordinary stock tables of every option.
_LEVEL = re.compile(r"([a-z][a-z0-9_]{0,78}_[a-z0-9]{1,40})"
                    r"\.theworld:persistentlevel\.populationopportunityden_\d+",re.I|re.ASCII)
_PROTECTED = re.compile(r"boss|mission|quest|tutorial|script|named|unique|friendly|neutral|"
                        r"raid|arena|cinematic|cutscene|challenge|plot|story|event|menu|testmap",re.I)
_POPULATION = re.compile(r"GD_(?:[a-z0-9]+_)?Population_([a-z0-9]+)\.Population\.PopDef_\1[a-z0-9_]*",
                         re.I|re.ASCII)
# Only stock mixes can combine these ordinary families and Badasses.
# An unknown variant, included population or named character rejects the den.
_BANDIT = re.compile(r"GD_Population_Bandit\.Population\.PopDef_BanditMix(?:_[a-z0-9]+)*",re.I)
_BANDITS = {
    f"GD_Population_{family}.Balance.PawnBalance_{name}".casefold(): family
    for family,names in {
        "Marauder": ("MarauderGrunt","MarauderRegular","MarauderPsycho"),
        "Psycho": ("Psycho","PsychoArmored","PsychoSuicide","PsychoSnow","PsychoBurning","PsychoBadass"),
        "Nomad": ("Nomad","NomadPyro","NomadBadass"),
        "Midget": ("FlamingMidget",),
    }.items() for name in names
}
# Never manufacture a variant or replace a population. Permit additional
# champions only as an existing option beside verified ordinary enemies.
_MIXES = {
    f"GD_Population_{family}.Population.PopDef_{family}{suffix}".casefold():family
    for family in ("Nomad","Psycho","Marauder","Loader","Skag")
    for suffix in ("","Mix")
}
_CHAMPIONS = {
    f"GD_Population_{family}.Balance.PawnBalance_{family}{kind}Badass".casefold():family
    for family in set(_MIXES.values()) for kind in ("","Super")
}
_HYPERION = re.compile(r"GD_Population_Hyperion\.Population\.PopDef_HyperionMix(?:_[a-z0-9]+)*",re.I)
_MIXES.update({
    "gd_population_thresher.population.popdef_threshermix_regular":"Thresher",
    **{"gd_population_stalker.population.popdef_stalkermix_"+kind:"Stalker"
       for kind in ("needle","ambush","spring")}
})
_EXTRA = {
    f"GD_Population_{family}.Balance.PawnBalance_{family}{kind}".casefold():family
    for family,variants in {
        "Loader":("EXP","HOT","SGT"),
        "Probe":("Repair","RepairBadass"),
        "Thresher":("Small","Feeler","WormHole","Slagged","Turf","BadassFire"),
        "Stalker":("Slagged","Spring","Badass"),
    }.items() for kind in variants
}
_SECOND_PLAYTHROUGH = {
    "gd_population_thresher.balance.pawnbalance_threshersmall":("Behavior_ChangeInstanceDataSwitch",),
    "gd_population_probe.balance.pawnbalance_proberepairbadass":("Behavior_ChangeScale",),
    "gd_population_stalker.balance.pawnbalance_stalkerbadass":("Behavior_ChangeInstanceDataSwitch",),
    **{"gd_population_stalker.balance.pawnbalance_stalker"+kind:
       ("Behavior_ChangeInstanceDataSwitch","Behavior_SetAIFlag")
       for kind in ("needle","ambush","spring")}
}
_STANDARD = frozenset("gd_itempools.listdefs.standardenemy"+suffix
                      for suffix in ("gunsandgear","healthcashammoonly","nogunsorgear"))
# Numeric categories only. Nothing identifying a player, actor or level
# crosses from the worker into the public diagnostic sample.
_DISABLED, _AREA_OUT, _SCRIPT, _PROTECTED_GROUP, _VARIANT, _UNKNOWN = range(1,7)
_CONTACT_RANGE = 4500.
_MAX_HEIGHT = 1400.
_LIMITS = (0x250, 0x1F4, 0x1F8, 0x270)
_RESCAN = 20.
_SLOT_DELAYS = (1., 1.5, 2.5)
_BLOCK = 2048
# Background worker wall time, not a frame budget. Yield between blocks.
_DISCOVERY_SECONDS = (.075, .050, .025)
_DISCOVERY_BLOCKS = (16, 12, 8)
# Disabled dens are cheap to revisit by slot. Limit both the light checks
# and the expensive revalidation (one new candidate per worker poll).
_WATCH_LIMIT = 512
_WATCH_CHECKS = (16, 10, 6)
_WATCH_SECONDS = (.006, .004, .002)
_MEMBER_LIMIT = 128
_OFF = "Moltiplicatore disattivato."
_STALE = "La partita o i gruppi sono cambiati. Riprova in singolo o come host."
_LAYOUT = "Struttura dei gruppi non riconosciuta. Moltiplicatore sospeso."
_INCOMPLETE = "Ripristino dei gruppi non confermato. Riavvia BL2 prima di continuare."


def _check(value, reason=_STALE):
    if not value:
        raise PatchError(reason)


class _Excluded(PatchError):
    def __init__(self,reason):
        super().__init__(_STALE)
        self.reason = reason


class _Exhausted(_Excluded):
    """A structurally eligible den already used its entire native budget."""


def _require(value,reason):
    if not value:
        raise _Excluded(reason)


class _Fields:
    """Resolve read-only offsets by name. Verify all four fixed editable fields."""
    def __init__(self, s):
        self.s = s
        self.types = objects.classes(s)
        self.fields = {}
        self._properties = self._offsets = None
        den = self.types.get(_DEN)
        _check(den and s._path(den) == "WillowGame.PopulationOpportunityDen", _LAYOUT)
        for key, offset in zip(("MaxTotalActors", "MaxActiveActorsIsNormal",
                                "MaxActiveActorsThreatened"), _LIMITS):
            _check(self.at(_DEN, key, "IntProperty") == offset, _LAYOUT)
        spawn = self._prop(_DEN, "SpawnData", "StructProperty")
        self.spawn = self.at(_DEN, "SpawnData", "StructProperty")
        data = s._uint(spawn + 0x80)
        _check(s._class(data) == "ScriptStruct" and s._name(data) == "PopulationOptionDenSpawnData",
               _LAYOUT)
        self.data = data
        _check(self.spawn == 0x264 and self.counter("MaxActiveActors") == _LIMITS[3], _LAYOUT)
        # _Fields lives for one scan. Reuse checked schema metadata only after
        # validating the layout, never live values or any write-session checks.
        if getattr(s, "_put", True) is None:
            self._properties, self._offsets = {}, {}

    def _prop(self, cls, key, kind):
        index = cls, key, kind
        if self._properties is not None and index in self._properties:
            return self._properties[index]
        owner = self.types.get(cls) if isinstance(cls, str) else cls
        _check(owner, _LAYOUT)
        if owner not in self.fields:
            self.fields[owner] = dict(objects.properties(self.s, owner))
        prop = self.fields[owner].get(key)
        _check(prop and self.s._class(prop) == kind, _LAYOUT)
        if self._properties is not None:
            self._properties[index] = prop
        return prop

    def at(self, cls, key, kind="ObjectProperty"):
        index = cls, key, kind
        if self._offsets is not None and index in self._offsets:
            return self._offsets[index]
        prop = self._prop(cls, key, kind)
        offset = self.s._uint(prop + 0x60)
        _check(offset < 0x2000 and offset % 4 == 0, _LAYOUT)
        if self._offsets is not None:
            self._offsets[index] = offset
        return offset

    def counter(self, name):
        off = self.at(self.data, name, "IntProperty")
        _check(off < 0x24, _LAYOUT)
        return self.spawn + off

    def flag(self, obj, cls, key):
        prop = self._prop(cls, key, "BoolProperty")
        mask = self.s._uint(prop + 0x80)
        _check(mask and not mask & (mask - 1), _LAYOUT)
        return bool(self.s._uint(obj + self.at(cls, key, "BoolProperty")) & mask)

    def rows(self, obj, cls, name, limit=64, struct=None):
        s = self.s
        field = self._prop(cls, name, "ArrayProperty")
        header = obj + self.at(cls, name, "ArrayProperty")
        ptr, count, cap = s._unpack("III", header)
        _check(count <= cap <= 4096 and
               (not count or ptr >= 0x10000 and ptr % 4 == 0))
        _require(count<=limit,_SCRIPT if limit==0 else _UNKNOWN)
        if not count:
            return ()
        inner = s._uint(field + 0x80)
        stride = s._uint(inner + 0x44)
        if struct is None:
            _check(s._class(inner) == "ObjectProperty" and stride == 4, _LAYOUT)
            return s._unpack(f"{count}I", ptr)
        target = s._uint(inner + 0x80)
        _check(s._class(inner) == "StructProperty" and s._class(target) == "ScriptStruct"
               and s._name(target) == struct and 4 <= stride <= 512 and stride % 4 == 0, _LAYOUT)
        return tuple((ptr + i * stride, target) for i in range(count))


def _hostile(f, team, player):
    """Require bilateral enemy opinions. Reject any conflicting override."""
    s = f.s
    cls = "PawnAllegiance"
    _require(team != player,_PROTECTED_GROUP)
    _check(_kind(s, team) == _kind(s, player) == cls)
    for own, other in ((team, player), (player, team)):
        _require(not f.flag(own, cls, "bForceAllOtherOpinions"),_PROTECTED_GROUP)
        matched = False
        for key, a, b in (("MyOpinions", own, other), ("OtherOpinions", other, own)):
            for row, kind in f.rows(a, cls, key, 256, "OpinionData"):
                if s._uint(row + f.at(kind, "Allegiance")) == b:
                    _require(s._read(row + f.at(kind, "Opinion", "ByteProperty"), 1) == b"\0",_PROTECTED_GROUP)
                    matched = True
        if not matched:
            _require(s._read(own + f.at(cls, "DefaultOpinion", "ByteProperty"), 1) == b"\0",_PROTECTED_GROUP)


def _stock_table(f,bal,name,champion):
    s = f.s
    lists = f.rows(bal,"AIPawnBalanceDefinition","DefaultItemPoolIncludedLists",64)
    _require(len(lists)==1 and _kind(s,lists[0])=="ItemPoolListDefinition",_PROTECTED_GROUP)
    path = objects.path(s,lists[0]).casefold()
    if champion:
        kinds = (("SuperBadassEnemyGunsAndGear",) if name.endswith("superbadass")
                 else ("BadassEnemyGunsAndGear","BadassEnemyWeightedShotgun"))
        _require(path in {("GD_Itempools.ListDefs."+kind).casefold() for kind in kinds},_PROTECTED_GROUP)
    else:
        _require(path in _STANDARD,_PROTECTED_GROUP)


def _ordinary(f, factory, player, den_team, bandit=False, champions=False, *, server=False,strict=False):
    s = f.s
    cls = "PopulationFactoryBalancedAIPawn"
    _require(_kind(s, factory) == cls,_VARIANT)
    _require(not f.flag(factory, "PopulationFactory", "bIsCriticalActor")
             and not f.flag(factory, cls, "bUseInstigatorLevel"),_SCRIPT)
    f.rows(factory, "PopulationFactory", "OnActorSpawn", 0)
    f.rows(factory, "PopulationFactoryWillowAIPawn", "FlagsToSet", 0)
    bal = s._uint(factory + f.at(cls, "PawnBalanceDefinition"))
    bc = "AIPawnBalanceDefinition"
    _check(_kind(s, bal) == bc)
    name = objects.path(s, bal).casefold()
    _require(not _PROTECTED.search(name) and "chubby" not in name,_PROTECTED_GROUP)
    valid = _BANDITS if bandit else _COMMON
    champion = name.endswith(("badass","badassfire"))
    if server and not bandit and name in _EXTRA:
        _require(not champion or champions,_PROTECTED_GROUP)
        valid = _EXTRA
        strict = True
    if name not in valid and champions and name in _CHAMPIONS:
        # The named balance alone is insufficient. Require a stock enemy
        # drop list (and matching tier), with no dedicated or mission list.
        if bandit:
            _require(_CHAMPIONS[name] in ("Nomad","Psycho","Marauder"),_VARIANT)
        valid = _CHAMPIONS
        strict = True
    _require(name in valid,_VARIANT)
    _require(f.flag(bal,bc,"Champion")==champion and
             not f.flag(bal,bc,"bUnlockOnDeathAchievementForAllPlayers"),_PROTECTED_GROUP)
    _require(not s._uint(bal+f.at(bc,"CanSpawnIf")) and
             not s._uint(bal+f.at(bc,"BalanceModifier")),_SCRIPT)
    expected = _SECOND_PLAYTHROUGH.get(name) if server else None
    if strict or expected:
        _stock_table(f,bal,name,champion)
    if name=="gd_population_rakk.balance.pawnbalance_rakk":
        expected = ("Behavior_ChangeScale",)
    elif bandit and name=="gd_population_psycho.balance.pawnbalance_psychoburning":
        expected = ("Behavior_ChangeInstanceDataSwitch",)
    for i, (row, cls) in enumerate(f.rows(bal, bc, "PlayThroughs", 8, "AIPawnPlaythroughData")):
        actions = f.rows(row,cls,"OnSpawnCustomizations",8)
        if actions:
            _require(i==1 and expected and len(actions)==len(expected)
                     and all(_kind(s,a)==kind and s._uint(a+0x28)==bal
                             for a,kind in zip(actions,expected)),_SCRIPT)
        if bandit and i == 0 and name.endswith(("_psycho","_psychosuicide","_psychoburning","_marauderpsycho","_psychobadass")):
            data,n,cap = s._unpack("III",row+f.at(cls,"TransformedNames","ArrayProperty"))
            _check(0 <= n <= 1 and n <= cap <= 16 and (not n or data >= 0x10000))
        else:
            f.rows(row, cls, "TransformedNames", 0)
    for row, cls in f.rows(bal, bc, "Grades", 128, "AIPawnGameStageGradeWeightData"):
        prop = f._prop(cls, "GradeModifiers", "StructProperty")
        mod = row + f.at(cls, "GradeModifiers", "StructProperty")
        spec = s._uint(prop + 0x80)
        _check(s._name(spec) == "AIPawnGradeModifierData" and not s._uint(mod + f.at(spec, "CustomAIPawnArchetype")))
        f.rows(mod, spec, "OnSpawnCustomizations", 0)
        f.rows(mod, spec, "TransformedNames", 0)
    pawn = s._uint(bal + f.at(bc, "AIPawnArchetype"))
    _check(_kind(s, pawn) == "WillowAIPawn")
    team = s._uint(pawn + f.at("Pawn", "Allegiance"))
    if team and den_team and team != den_team:
        _require(bandit,_PROTECTED_GROUP)
        _hostile(f, den_team, player)
    _hostile(f, team or den_team, player)
    return bal, valid[name]


@dataclass(frozen=True)
class _Group:
    den: int
    index: int
    world: int
    path: str
    population: int
    balances: tuple
    points: tuple

    def removed(self, s):
        # A streamed-out actor has no restorable address. Never dereference
        # a discarded slot, or classify a failed read as a removal.
        return (self.index >= s.count or s._object(self.index) != self.den
                or bool(s._uint(self.den + 0xB8) & 16))

    def same(self, f):
        s = f.s
        return (not self.removed(s) and _kind(s, self.den) == _DEN
                and s._uint(self.den + 0x34) == f.types[_DEN]
                and s._uint(self.den + 0xE0) == self.world
                and objects.path(s, self.den) == self.path
                and s._uint(self.den + f.at(_DEN, "PopulationDef")) == self.population)


def _group(f, den, player, randomize, *, enabled=True, champions=False, members=None):
    s = f.s
    _, pawn, world = player
    _check(_kind(s, den) == _DEN and s._uint(den + 0x34) == f.types[_DEN]
           and s._uint(den + 0xE0) == world and not s._uint(den + 0xB8) & 16)
    base = "PopulationOpportunity"
    _require(f.flag(den,base,"IsEnabled")==enabled,_DISABLED)
    path = objects.path(s, den)
    extended = not (_AREA.fullmatch(path) or _RAKK.fullmatch(path))
    if extended:
        area = _LEVEL.fullmatch(path)
        _require(champions and area and not _PROTECTED.search(area[1]) and not _SPECIAL.search(area[1]),_AREA_OUT)
    _require(not s._uint(den + f.at(base, "SequenceActionLink"))
             and not s._uint(den + f.at(base, "Aspect"))
             and not s._uint(den + f.at(_DEN, "ParentEncounter")),_SCRIPT)
    _require(not f.flag(den, base, "bNoRespawning")
             and not s._uint(den + f.at(_DEN, "OverrideAllegiance"))
             and not any(f.flag(den, _DEN, key) for key in ("bIsCriticalActor", "bNeutral", "bKeepLeader"))
             and not s._uint(den + f.counter("NumTotalExternalActors"))
             and not s._uint(den + f.counter("NumActiveExternalActors")),_PROTECTED_GROUP)
    f.rows(den, base, "Aspects", 0)
    points = f.rows(den, base, "SpawnPoints")
    _check(points)
    for point in points:
        cls = _kind(s, point)
        _check(cls in ("PopulationPoint", "WillowPopulationPoint") and s._uint(point + 0xE0) == world)
        _require(not f.flag(point, "PopulationPoint", "bDisableAfterUse") and not (
                 cls=="WillowPopulationPoint" and s._uint(point+f.at(cls,"AssociatedChallenge"))),_SCRIPT)
        f.rows(point, "PopulationPoint", "OnSpawnCustomizations", 0)
    pop = s._uint(den + f.at(_DEN, "PopulationDef"))
    _check(_kind(s, pop) in ("PopulationDefinition", "WillowPopulationDefinition"))
    pop_name = objects.path(s, pop)
    _require(not _SPECIAL.search(pop_name) and not _PROTECTED.search(pop_name),_PROTECTED_GROUP)
    family = _POPULATION.fullmatch(pop_name)
    _require(pop_name.casefold().startswith("gd_population_") or (champions and family),_VARIANT)
    if _RAKK.fullmatch(path):
        _require(pop_name.casefold()=="gd_population_rakk.population.popdef_rakk",_VARIANT)
    team = s._uint(pawn + f.at("Pawn", "Allegiance"))
    den_team = s._uint(den + f.at(_DEN, "Allegiance"))
    rows = f.rows(pop, "PopulationDefinition", "ActorArchetypeList", 32, "PopulationActor")
    bandit = randomize and bool(_BANDIT.fullmatch(pop_name))
    hyperion = champions and randomize and bool(_HYPERION.fullmatch(pop_name))
    mix = _MIXES.get(pop_name.casefold()) if champions and randomize else None
    allow = champions and (bandit or hyperion or bool(mix))
    strict = extended or hyperion or not pop_name.casefold().startswith("gd_population_")
    balances = tuple(_ordinary(f,s._uint(row+f.at(cls,"SpawnFactory")),team,den_team,bandit,allow,
                               server=champions,strict=strict)
                     for row, cls in rows)
    families = {kind for _,kind in balances}
    if hyperion:
        _require("Loader" in families and len(families)>=2 and
                 families<= {"Loader","Engineer","Probe"},_VARIANT)
    if bandit or mix or hyperion:
        _require((not bandit or len(balances)>=2) and (not mix or families=={mix}),_VARIANT)
        _require(any(not f.flag(bal,"AIPawnBalanceDefinition","Champion") for bal,_ in balances),
                 _PROTECTED_GROUP)
    else:
        _require(len(families)==1 and (randomize or len(set(balances))==1),_VARIANT)
        if strict or (champions and families.intersection(("Thresher","Probe","Stalker","Loader"))):
            _require(family and family[1].casefold()==balances[0][1].casefold(),_VARIANT)
    if _RAKK.fullmatch(path):
        _check(balances[0][1] == "Rakk")
    known = {bal for bal, _ in balances}
    for member in f.rows(den, _DEN, "SpawnedDenMembers", _MEMBER_LIMIT):
        if member:
            _check(_kind(s, member) == "WillowAIPawn" and s._uint(member + 0xE0) == world)
            _require(not s._uint(member + f.at("WillowAIPawn", "MissionDirectives"))
                     and not s._uint(member + f.at("WillowPawn", "MissionObjectiveToUpdateOnDeath")),_SCRIPT)
            _require(s._uint(member+0x680) in known,_VARIANT)
            _hostile(f, s._uint(member + f.at("Pawn", "Allegiance")), team)
            if members is not None and len(members)<4:
                members.append(member)
    return _Group(den, s._uint(den + 0x20), world, path, pop, balances, points)


def _limits(s, den):
    return tuple(s._uint(den + offset) for offset in _LIMITS)


def _baseline(f, group):
    s, den = f.s, group.den
    caps = _limits(s, den)
    total, normal, threatened, active = caps
    spawned = s._uint(den + f.counter("NumTotalActors"))
    live_count = s._uint(den + f.counter("NumActiveActors"))
    _check(max(normal, threatened) <= _MEMBER_LIMIT and active in (normal, threatened)
           and live_count <= spawned)
    _require(2<=total<=128 and max(normal,threatened)>0,_PROTECTED_GROUP)
    if spawned>=total:
        raise _Exhausted(_PROTECTED_GROUP)
    return caps


@dataclass
class _Record:
    group: _Group
    original: tuple
    quick: bool = False
    applied: list = field(init=False)
    active_base: int = field(init=False)
    active_since: float | None = field(default=None, init=False)
    waiting_since: float | None = field(default=None, init=False)
    living: int = field(default=0, init=False)
    contacts: frozenset | None = field(default=None, init=False)
    hold: bool = field(default=False, init=False)

    def __post_init__(self):
        # Track each field separately, including a half-completed resize. The
        # original tuple stays immutable across all joins and departures.
        self.applied = list(self.original)
        self.active_base = self.original[3]

    def _active(self, value):
        # The engine can switch between calm and threatened on its own.
        if value in self.applied[1:3]:
            self.applied[3] = value
            self.active_base = self.original[1 if value == self.applied[1] else 2]

    def verify(self, s):
        values = _limits(s, self.group.den)
        _check(values[:3] == tuple(self.applied[:3]) and values[3] in self.applied[1:3])
        self._active(values[3])

    def proximity(self,s,guests,members,pressure):
        """Check only actors already verified by _group in this scan.

        A distant den can share a combat map with a busy one. Require an
        alert quota or a nearby player's recent combat before granting a
        slot. Neither a calm player nor the idle host counts as a fighter.
        """
        nearby = set()
        alert = self.original[1]!=self.original[2] and self.active_base==self.original[2]
        candidates = [(i,x,y,z) for i,(x,y,z,recent) in enumerate(guests)
                      if recent or alert]
        if candidates:
            # Up to four live members plus eight fixed points, regardless
            # of population size. Never carry a member into another scan.
            for actor in (*members,*self.group.points[:8]):
                try:
                    if s._uint(actor+0xB8) & 0x10:
                        continue
                    point = s._unpack("fff",actor+0x60)
                    if not any(point) or not all(abs(v)<1_000_000 for v in point):
                        continue
                    a,b,c = point
                    for i,x,y,z in candidates:
                        if (abs(z-c)<=_MAX_HEIGHT
                                and (x-a)**2+(y-b)**2+(z-c)**2<=_CONTACT_RANGE**2):
                            nearby.add(i)
                    if len(nearby)==len(candidates):
                        break
                except Exception:
                    continue
        self.contacts = frozenset(nearby)
        self.hold = not nearby or pressure==2

    def target(self, f, multiplier, *, grant=False):
        _check(type(multiplier) is int and 2 <= multiplier <= 7)
        spawned = f.s._uint(self.group.den + f.counter("NumTotalActors"))
        living = f.s._uint(self.group.den + f.counter("NumActiveActors"))
        _check(living <= spawned <= self.applied[0])
        self.living = living
        total, normal, threatened, _ = self.original
        # Only the encounter budget scales immediately. A smaller party cannot
        # undo previous spawns. Never change the actors or either native counter.
        budget = max(spawned,total*multiplier)
        active = self.applied[3]
        extra = active - self.active_base
        now = monotonic()
        if not living or not active:
            self.active_since = None
            extra = 0
        elif self.hold:
            # Give back one *vacant* bonus slot at a time. Keep the original
            # caps and never lower the active limit under a living actor.
            self.active_since = None
            if extra>0 and living<active:
                extra -= 1
        elif self.active_since is None:
            self.active_since = now

        def maximum(base):
            # Preserve zero and keep distinct modes identifiable even at the
            # member validation ceiling. BL2 owns the actual state transitions.
            ceiling = _MEMBER_LIMIT - int(base < max(normal,threatened))
            return min(base*multiplier,ceiling)

        # Only the active mode can earn increments. A calm group cannot
        # pre-fill its entire alert quota before anyone triggers combat.
        if (self.active_since is not None and living >= active and spawned < budget
                and active < maximum(self.active_base)):
            if self.waiting_since is None:
                self.waiting_since = now
            if grant:
                extra += 1
        else:
            self.waiting_since = None
        extra = min(extra, maximum(self.active_base)-self.active_base)
        return [budget,min(maximum(normal),normal+extra),min(maximum(threatened),threatened+extra),
                self.active_base+extra]

    def _write(self, f, i, after):
        s = f.s
        target = self.group.den + _LIMITS[i]
        _check(self.group.same(f) and s._uint(target) == self.applied[i])
        count = ct.c_size_t()
        written = s._put(s.handle,target,after.to_bytes(4,"little"),4,ct.byref(count))
        if count.value == 4:
            self.applied[i] = after
        _check(written and count.value == 4 and s._uint(target) == after)

    def update(self, f, player, multiplier, *, grant):
        self.verify(f.s)
        previous = self.applied[3]
        target = self.target(f,multiplier,grant=grant)
        for i, after in enumerate(target):
            if self.applied[i] == after:
                continue
            _check(live.authority(f.s) == player)
            if i == 0:
                after = self.target(f,multiplier)[0]
            self._write(f,i,after)
        self.verify(f.s)
        if grant and target[3]>previous:
            # Only our confirmed writes start a cooldown, not BL2 threat changes.
            self.waiting_since = None
            self.active_since = monotonic()
            return True
        return False

    def restore(self, f):
        # During a partial transition an old active quota can still be valid
        # even though its corresponding limit has already changed factor.
        active = f.s._uint(self.group.den + _LIMITS[3])
        if active != self.applied[3]:
            self._active(active)
        complete = True
        for i, before in enumerate((*self.original[:3],self.active_base)):
            try:
                if (before != self.applied[i] and
                        f.s._uint(self.group.den + _LIMITS[i]) == self.applied[i]):
                    self._write(f,i,before)
            except live._ERRORS:
                complete = False
        _check(complete,_INCOMPLETE)


class DenScale:
    """Only an explicit start enables ordinary reinforcements in the current world."""
    def __init__(self, *, fixed=False):
        self._fixed = fixed
        self._lock = threading.RLock()
        self._pressure = 0
        self._reset()

    def _reset(self):
        self._owner = self._folder = self._player = None
        self._records = {}
        self._reasons = {}
        self._excluded = [0]*7
        self._watch = OrderedDict()
        self._examined = set()
        self._diagnostics = (0,0,0)
        self._scan_at = 0.
        self._scan_until = None
        self._discovery_load = 0
        self._queue_empty = None
        self._last_slot = None
        self._metrics = (0, 0.)
        self._playing = None
        self._adaptive = False
        self._combat = self._combat_counts = None
        self._scale = 1
        self._randomize = False

    def set_party(self,playing):
        # Slow only the release of extra slots for a smaller active party.
        # Never change the native player count, damage table or total budget.
        self._playing = playing if self._fixed and type(playing) is int and 0<=playing<=4 else None

    def set_combat(self,sample):
        """Opt in only on the monitored server. Invalid readings pause bonuses."""
        if self._fixed:
            self._adaptive = True
            self._combat = sample

    def _fighters(self,players):
        try:
            when,identity,count,rows = self._combat
            if (0<=monotonic()-when<=3. and identity==self._player and count==players
                    and type(rows) is tuple and len(rows)<players<=5
                    and all(type(flag) is bool and all(type(n) in (int,float) and abs(n)<1_000_000
                            for n in (x,y,z)) for x,y,z,flag in rows)):
                return rows
        except (TypeError,ValueError):
            pass
        return None

    def combat_metrics(self):
        # The game thread reads this immutable summary without waiting for
        # the worker or exposing coordinates, actor addresses or identities.
        sample = self._combat_counts
        if not sample or not 0<=monotonic()-sample[0]<=5.:
            return {}
        result = {"dens":list(sample[3])}
        if sample[1] is not None:
            result["active_enemies"] = sample[1]
        if sample[2] is not None:
            result["fighting"] = sample[2]
        return result

    def _classify(self,slot,reason):
        # Reclassify a single physical den (not its points or variants).
        # Only worker-local slot numbers survive between discovery pages.
        if not self._fixed:
            return
        if reason==_DISABLED:
            if len(self._watch)<_WATCH_LIMIT:
                self._watch[slot] = None
        else:
            self._watch.pop(slot,None)
        previous = self._reasons.pop(slot,None)
        if previous:
            self._excluded[previous] -= 1
        if reason:
            self._reasons[slot] = reason
            self._excluded[reason] += 1

    def set_pressure(self, level):
        """Pace extra slots only, without changing the encounter total."""
        if type(level) is not int or not 0 <= level < len(_SLOT_DELAYS):
            raise ValueError("Livello di carico non valido.")
        self._pressure = level

    def set_discovery(self,level,queue_empty):
        """Throttle only new den discovery on the serialized in-game worker."""
        if self._fixed:
            if type(level) is not int or not 0<=level<=2 or not callable(queue_empty):
                raise ValueError("Ritmo di ricerca non valido.")
            self._discovery_load = level
            self._queue_empty = queue_empty

    def metrics(self):
        """Immutable snapshot of waiting full groups and discovery time in ms."""
        return self._metrics

    def diagnostics(self):
        """Per-map retirements, confirmed fast adoptions and late first sightings."""
        return self._diagnostics

    def _count(self,index):
        values = list(self._diagnostics)
        values[index] = min(65535,values[index]+1)
        self._diagnostics = tuple(values)

    def _awakened(self,f,removed):
        # Carry only slot numbers across handles. A fresh actor at a reused
        # slot has to pass the exact same checks as a first discovery.
        s = f.s
        level = max(self._pressure,self._discovery_load)
        deadline = monotonic()+_WATCH_SECONDS[level]
        for _ in range(min(len(self._watch),_WATCH_CHECKS[level])):
            if monotonic()>=deadline or (self._queue_empty is not None and not self._queue_empty()):
                break
            slot = self._watch.popitem(last=False)[0]
            try:
                den = s._object(slot) if slot<s.count and slot not in removed else 0
                if (den and den not in self._records and s._uint(den+0x20)==slot
                        and s._uint(den+0x34)==f.types[_DEN] and s._uint(den+0xE0)==self._player[2]
                        and not s._uint(den+0xB8)&16):
                    if not f.flag(den,"PopulationOpportunity","IsEnabled"):
                        self._watch[slot] = None
                        continue
                    if not s._name(den).startswith("Default__"):
                        return den
            except PatchError:
                pass  # Let normal discovery revalidate an unavailable slot.
            self._classify(slot,None)

    def _new_record(self,f,group,quick):
        # 'First' refers to the first eligible budget check, not the first
        # time a disabled group happened to be loaded. Do not reopen a wave.
        try:
            original = _baseline(f,group)
        except _Exhausted:
            if self._fixed and group.index not in self._examined and len(self._examined)<65535:
                self._examined.add(group.index)
                self._count(2)
            raise
        if self._fixed and len(self._examined)<65535:
            self._examined.add(group.index)
        return _Record(group,original,quick=quick)

    def _choose(self):
        """One shared turn for the oldest full den. No catch-up after a stall."""
        now = monotonic()
        delay = _SLOT_DELAYS[self._pressure]
        count = self._playing
        if self._adaptive:
            count = len(set().union(*(r.contacts for r in self._records.values()
                                      if r.living and r.contacts)))
            if not count or self._pressure==2:
                return None
        if count is not None:
            delay *= (2.,1.6,1.35,1.15,1.)[count]
        if self._last_slot is not None and now-self._last_slot < delay:
            return None
        eligible = (r for r in self._records.values() if r.waiting_since is not None
                    and r.active_since is not None and now-r.active_since >= delay)
        return min(eligible, key=lambda r:(r.waiting_since, r.group.index), default=None)

    @property
    def active(self):
        return self._owner is not None

    def start(self, steam, multiplier, randomize):
        with self._lock:
            if type(multiplier) is not int or multiplier not in (1, 2, 3) or type(randomize) is not bool:
                return "Impostazioni dei nemici non valide."
            if self.active and (multiplier, randomize) == (self._scale, self._randomize):
                return self.tick(steam)
            if self.active and self.stop() == _INCOMPLETE:
                return _INCOMPLETE
            if multiplier == 1:
                return _OFF
            if (not steam.get("pid") or not steam.get("folder") or steam.get("status") != "running"
                    or steam.get("build") != "9218157"):
                return "Carica una partita Steam in singolo o come host."
            try:
                with live._session(steam["folder"]) as s:
                    _check(s.pid == steam["pid"])
                    owner, player = _process(s), live.authority(s)
                self._owner, self._folder, self._player = owner, steam["folder"], player
                self._scale, self._randomize = multiplier, randomize
                return self.tick(steam)
            except live._ERRORS as exc:
                return str(exc) if isinstance(exc, PatchError) else _STALE

    def _discover(self, s, started):
        # The standalone desktop tool uses its normal single-handle snapshot.
        # In BL2, work backwards from the newest slots. Carry only an index
        # across polls. Each new handle supplies a fresh, verified table.
        if not hasattr(s, "_class_hints"):
            yield from objects.instances(s, _DEN)
            self._scan_at = monotonic() + _RESCAN
            return
        if self._scan_until is None:
            self._scan_until = s.count
            self._scan_at = started + _RESCAN
        end = min(self._scan_until, s.count)
        level = max(self._pressure,self._discovery_load)
        deadline = started + _DISCOVERY_SECONDS[level]
        # Shorter pages at high cost bound single-page overshoot. Check for
        # requests between pages, never halfway through a group or an edit.
        width = max(1,_BLOCK >> self._discovery_load)
        # Retain the same hard object cap per level even on cheap pages.
        for _ in range(_DISCOVERY_BLOCKS[level]*_BLOCK//width):
            if self._queue_empty is not None and not self._queue_empty():
                break
            first = max(0,end-width)
            yield from objects.instances(s, _DEN, window=(first, end))
            self._scan_until = end = first or None
            if end is None or monotonic() >= deadline:
                break

    def _scan(self, s, multiplier, players):
        _check(_process(s) == self._owner and live.authority(s) == self._player)
        # A full discovery pass walks all loaded objects. Recheck the small
        # set of already scaled groups every poll, but space out discovery.
        discover = self._scan_until is not None or monotonic() >= self._scan_at
        if not discover and not self._records and not self._watch:
            return [], None, 0.
        f = _Fields(s)
        pending = []
        removed = {}
        scan_ms = 0.
        guests = self._fighters(players) if self._adaptive else None
        for record in self._records.values():
            group = record.group
            if group.removed(s):
                removed[group.index] = group.den
                continue
            # A disabled den still belongs to us until its original limits
            # are confirmed. Keep every other eligibility check in force.
            enabled = f.flag(group.den,"PopulationOpportunity","IsEnabled")
            members = [] if guests else None
            try:
                _check(group == _group(f, group.den, self._player, self._randomize, enabled=enabled,
                                       champions=self._fixed,members=members))
            except _Excluded:
                if not self._fixed:
                    raise
                # A native script or new protected member can invalidate a
                # single den. Recheck on the write handle before retiring it.
                record.waiting_since = record.active_since = record.contacts = None
                pending.append(record)
                continue
            record.verify(s)
            if self._adaptive and enabled:
                record.proximity(s,guests or (),members,self._pressure)
            if not enabled:
                record.waiting_since = None
            if not enabled or record.applied != record.target(f,multiplier):
                pending.append(record)
        if discover or self._watch:
            started = monotonic()
            if discover and self._scan_until is None:
                self._reasons.clear()
                self._excluded = [0]*7
            visited = set()
            quick = self._awakened(f,removed) if self._watch else None
            regular = self._discover(s,started) if discover else ()
            for den in chain((quick,) if quick else (),regular):
                if den in self._records or den in visited:
                    continue
                visited.add(den)
                try:
                    group = _group(f, den, self._player, self._randomize,champions=self._fixed)
                    if group.index in removed:
                        self._classify(group.index,_UNKNOWN)
                        continue  # Do not adopt a recycled slot in the same pass.
                    pending.append(self._new_record(f,group,den==quick))
                except PatchError as exc:
                    if self._fixed:
                        try:
                            slot = s._uint(den+0x20)
                            if slot<s.count and s._object(slot)==den:
                                self._classify(slot,getattr(exc,"reason",_UNKNOWN))
                        except live._ERRORS:
                            pass  # No stable physical slot to count.
                    continue  # Ignore the entire group if even one option is ambiguous.
            scan_ms = round(max(0., monotonic()-started)*1000, 2)
        _check(live.authority(s) == self._player)
        for den in removed.values():
            del self._records[den]
        selected = self._choose()
        if selected is not None and selected not in pending:
            pending.append(selected)
        return pending, selected, scan_ms

    def _retire(self,f,record,reason):
        # A local exclusion is recoverable only with unchanged ownership and
        # an exact rollback. Any doubt here takes the normal global stop path.
        s,group = f.s,record.group
        _check(self._records.get(group.den) is record and group.same(f))
        _check(live.authority(s)==self._player)
        record.verify(s)
        record.restore(f)
        _check(group.same(f) and _limits(s,group.den)==
               (*record.original[:3],record.active_base),_INCOMPLETE)
        del self._records[group.den]
        self._classify(group.index,reason)
        if self._fixed and reason!=_DISABLED:
            self._count(0)

    def tick(self, steam):
        with self._lock:
            if not self.active:
                return _OFF
            try:
                _check(steam.get("pid") == self._owner[0] and steam.get("folder") == self._folder
                       and steam.get("build") == "9218157" and steam.get("status") == "running")
                with live._session(self._folder) as s:
                    size = live.party_size(s,self._player)
                    multiplier = live.group_multiplier(self._scale,size,fixed=self._fixed)
                    pending, selected, scan_ms = self._scan(s,multiplier,size)
                if pending:
                    with live._session(self._folder, change=True) as s:
                        _check(_process(s) == self._owner and live.authority(s) == self._player)
                        # Discovery can outlast a join or departure. Replan
                        # from the newest verified roster before the first edit.
                        size = live.party_size(s,self._player)
                        current = live.group_multiplier(self._scale,size,fixed=self._fixed)
                        if current != multiplier:
                            pending = [*self._records.values(),
                                       *(r for r in pending if r.group.den not in self._records)]
                            multiplier = current
                        f = _Fields(s)
                        for record in pending:
                            den = record.group.den
                            if record.group.removed(s):
                                self._records.pop(den,None)
                                continue
                            enabled = f.flag(den,"PopulationOpportunity","IsEnabled")
                            if not enabled and den not in self._records:
                                self._classify(record.group.index,_DISABLED)
                                continue
                            members = [] if self._adaptive else None
                            new = den not in self._records
                            try:
                                _check(record.group == _group(f, den, self._player, self._randomize,
                                                             enabled=enabled,champions=self._fixed,members=members))
                                if new:
                                    _check(_baseline(f,record.group) == record.original)
                            except _Excluded as exc:
                                if not self._fixed:
                                    raise
                                if new:
                                    self._classify(record.group.index,exc.reason)
                                else:
                                    self._retire(f,record,exc.reason)
                                continue
                            if new:
                                self._records[den] = record
                                self._classify(record.group.index,None)
                            _check(self._records[den] is record)
                            if not enabled:
                                self._retire(f,record,_DISABLED)
                                continue
                            if self._adaptive:
                                record.verify(s)
                                record.proximity(s,self._fighters(size) or (),members,self._pressure)
                            if record.update(f,self._player,multiplier,grant=record is selected):
                                self._last_slot = record.active_since
                            if new and record.quick:
                                self._count(1)
                        _check(live.authority(s) == self._player)
                self._metrics = (sum(r.waiting_since is not None for r in self._records.values()), scan_ms)
                total = fighting = None
                if self._adaptive and self._records:
                    total = sum(r.living for r in self._records.values())
                    if self._fighters(size) is not None:
                        fighting = len(set().union(*(r.contacts for r in self._records.values()
                                                     if r.living and r.contacts)))
                if self._fixed:
                    counts = (len(self._records),*self._excluded[1:],int(self._scan_until is not None))
                    self._combat_counts = monotonic(),total,fighting,counts
                if not self._records:
                    return f"×{multiplier} · In attesa di gruppi comuni compatibili. Nessuna modifica."
                base = sum(r.original[0] for r in self._records.values())
                total = sum(r.applied[0] for r in self._records.values())
                return (f"×{multiplier} · Gruppi compatibili {len(self._records)}"
                        f" · Limite totale {base} → {total}")
            except live._ERRORS as exc:
                if self.stop() == _INCOMPLETE:
                    return _INCOMPLETE
                return str(exc) if isinstance(exc, PatchError) else _STALE

    def stop(self):
        with self._lock:
            if not self.active:
                return _OFF
            try:
                if not self._records or steam_bl2._process_id(strict=True) != self._owner[0]:
                    return _OFF
                with live._session(self._folder, change=True) as s:
                    if _process(s) != self._owner:
                        return _OFF
                    f = _Fields(s)
                    status = _OFF
                    for record in reversed(self._records.values()):
                        try:
                            # Leave any reused object slot or unloaded level alone.
                            if record.group.same(f):
                                record.restore(f)
                        except live._ERRORS:
                            status = _INCOMPLETE
                    return status
            except live._ERRORS:
                return _INCOMPLETE
            finally:
                self._reset()
