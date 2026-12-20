"""Conservative BL2 reinforcement quotas. The game places every actor.

Balance paths checked against BL2 Cold Dead Hands and BecomeEnemies:
https://github.com/BLCM/BLCMods/blob/master/Borderlands%202%20mods/Apocalyptech/BL2%20Cold%20Dead%20Hands/generate-mod.py
https://github.com/Light-milk-tea/bl2-QM-sdk-mods/tree/6f69aa94dbbab9609bd19b6a2f7d628cf1c0cd1d/BecomeEnemies
BL2 population classes and structs:
https://github.com/RobChiocchio/BL2-SDK/tree/master/bl2-sdk
The community Spawn Multiplier documents the scripted encounter hazard:
https://bl-sdk.github.io/willow2-mod-db/mods/spawn-multiplier/
"""
from random import choice
import re
from time import monotonic


# Exact package and balance names. No prefix matching, inheritance or inferred
# "ordinary" fallback. Excludes Goliaths, Varkids, Constructors and their chains.
_FAMILIES = {
    "Marauder": ("MarauderGrunt", "MarauderRegular"),
    "Psycho": ("Psycho", "PsychoSnow", "PsychoBurning"),
    "Nomad": ("Nomad", "NomadPyro", "NomadShock"),
    "Loader": ("LoaderGUN", "LoaderBUL", "LoaderPWR"),
    "Engineer": ("Engineer", "EngineerArms"),
    "Skag": ("SkagPup", "SkagAdult", "SkagSpitter"),
    "PrimalBeast": ("PrimalBeast", "PrimalBeastAdult", "PrimalBeast_Slinger"),
    "SpiderAnt": ("SpiderantWorker", "SpiderantSoldier"),
    "Stalker": ("StalkerNeedle", "StalkerAmbush"),
    "Rakk": ("Rakk",),
}
_COMMON = {
    f"GD_Population_{family}.Balance.PawnBalance_{name}".casefold(): family
    for family, members in _FAMILIES.items() for name in members
}
# Only ordinary streaming layers. Omit named set pieces, arenas, DLC, the
# tutorial and script-controlled layers. Also exclude known combat exceptions.
_AREA = re.compile(
    r"(?:ash|caverns|cove|dam|damtop|dust|fridge|frost|fyrestone|grass|grass_lynchwood|"
    r"ice|outwash|pandorapark|southernshelf|stockade|tundratrain)_(?:combat|dynamic)"
    r"\.theworld:persistentlevel\.populationopportunityden_\d+", re.I,
)
_DEN = "PopulationOpportunityDen"
_LOCAL = ("MaxTotalActors", "MaxActiveActorsIsNormal", "MaxActiveActorsThreatened")
_runtime = None


def _enemy(faction, player):
    # Engine.EOpinion.OPINION_Enemy == 0. Check in both directions.
    return (faction is not None and player is not None and faction != player
            and int(faction.GetOpinion(player)) == int(player.GetOpinion(faction)) == 0)


def _class(obj):
    return str(obj.Class.Name) if obj is not None else ""


def _eligible(den, pc, randomize):
    """No mutation. A single untrusted option disqualifies the entire den."""
    if (_class(den) != _DEN or den.bDeleteMe or not den.IsEnabled
            or den.WorldInfo != pc.WorldInfo or not _AREA.fullmatch(den._path_name())
            or den.ParentEncounter is not None or den.SequenceActionLink is not None
            or den.Aspect is not None or den.bIsCriticalActor or den.bNeutral
            or den.bNoRespawning or den.bKeepLeader or den.OverrideAllegiance is not None
            or den.SpawnData.NumTotalExternalActors or den.SpawnData.NumActiveExternalActors):
        return None
    if not den.SpawnPoints or any(
        _class(point) not in ("PopulationPoint", "WillowPopulationPoint")
        or point.OnSpawnCustomizations or point.bDisableAfterUse
        or (_class(point) == "WillowPopulationPoint" and point.AssociatedChallenge is not None)
        for point in den.SpawnPoints
    ):
        return None
    population = den.PopulationDef
    if _class(population) not in ("PopulationDefinition", "WillowPopulationDefinition"):
        return None
    if not population._path_name().casefold().startswith("gd_population_"):
        return None
    rows = tuple(population.ActorArchetypeList)
    if not rows:
        return None
    stage, rarity = den.GetGameStage(), den.GetRarity()
    if stage < 1:
        return None
    allegiance = pc.Pawn.GetObjectAllegiance()
    if den.Allegiance is not None and not _enemy(den.Allegiance, allegiance):
        return None
    names, families = set(), set()
    for row in rows:
        factory = row.SpawnFactory
        if (_class(factory) != "PopulationFactoryBalancedAIPawn" or factory.bIsCriticalActor
                or factory.OnActorSpawn or factory.FlagsToSet or factory.bUseInstigatorLevel):
            return None
        balance = factory.PawnBalanceDefinition
        if _class(balance) != "AIPawnBalanceDefinition":
            return None
        path = balance._path_name().casefold()
        family = _COMMON.get(path)
        if (not family or balance.Champion or balance.CanSpawnIf is not None
                or balance.BalanceModifier is not None or balance.bUnlockOnDeathAchievementForAllPlayers
                or not _enemy(factory.GetActorAllegiance(stage, rarity), allegiance)):
            return None
        if any(g.GradeModifiers.CustomAIPawnArchetype is not None or
               g.GradeModifiers.OnSpawnCustomizations or g.GradeModifiers.TransformedNames
               for g in balance.Grades):
            return None
        if any(p.OnSpawnCustomizations or p.TransformedNames for p in balance.PlayThroughs):
            return None
        names.add(path)
        families.add(family)
    if len(families) != 1 or (not randomize and len(names) != 1):
        return None
    for pawn in den.SpawnedDenMembers:
        if pawn is not None and (
            _class(pawn) != "WillowAIPawn" or pawn.IsChampion() or not pawn.IsEnemy(pc.Pawn)
            or pawn.MissionDirectives is not None or pawn.MissionObjectiveToUpdateOnDeath is not None
            or pawn.BalanceDefinitionState.BalanceDefinition._path_name().casefold() not in names
        ):
            return None
    return rows


def _limits(den):
    return (*(getattr(den, key) for key in _LOCAL), den.SpawnData.MaxActiveActors)


def _set(den, index, value):
    if index == len(_LOCAL):
        den.SpawnData.MaxActiveActors = value
    else:
        setattr(den, _LOCAL[index], value)


class _Applied:
    """A weak actor reference plus the exact original and last written limits."""
    def __init__(self, den, ref, original, scale):
        self.ref = ref(den)
        self.original = original
        self.scale = scale
        self.scaled = tuple(value * scale for value in original)

    def restore(self):
        den = self.ref()
        if den is None or den.bDeleteMe:
            return
        current = _limits(den)
        for i, wanted in enumerate(self.scaled):
            if current[i] == wanted and current[i] != self.original[i]:
                _set(den, i, self.original[i])
        # AI can switch to the other active quota when the den is provoked.
        if current[-1] != self.scaled[-1] and current[-1] in self.scaled[1:3]:
            _set(den, 3, current[-1] // self.scale)


def _positive_weight(row):
    # Keep authored conditions and per-variant caps in the native path.
    weight, cap = row.Probability, row.MaxActiveAtOneTime
    return (weight.InitializationDefinition is None and weight.BaseValueAttribute is None
            and weight.BaseValueConstant * weight.BaseValueScaleConstant > 0
            and cap.InitializationDefinition is None and cap.BaseValueAttribute is None
            and cap.BaseValueConstant <= 0)


class _Runtime:
    def __init__(self, get_config, get_pc, scan, ref):
        self.config, self.player, self.scan, self.ref = get_config, get_pc, scan, ref
        self.changes = {}
        self.next_check = 0.0
        self.next_scan = 0.0

    def forget(self, key):
        previous = self.changes.pop(key, None)
        if previous is not None:
            try:
                previous.restore()
            except Exception:
                # The level may have unloaded since obtaining the weak pointer.
                pass

    def close(self):
        for key in tuple(self.changes):
            self.forget(key)
        self.next_scan = 0.0

    def settings(self):
        cfg = self.config()
        if (not cfg or not getattr(cfg, "enabled", True) or cfg.multiplier not in (2, 3)
                or type(cfg.multiplier) is not int or type(cfg.randomize) is not bool):
            self.close()
            return None
        return cfg

    def update(self, den, pc, cfg):
        key = den._path_name()
        try:
            old = self.changes.get(key)
            if old and (old.ref() != den or old.scale != cfg.multiplier):
                self.forget(key)
                old = None
            if not _eligible(den, pc, cfg.randomize):
                self.forget(key)
                return
            values = _limits(den)
            if old:
                if values[:3] != old.scaled[:3]:
                    self.forget(key)
                return
            # Leave unlimited/sentinel, single-spawn and already exhausted dens alone.
            if (not 2 <= values[0] <= 128 or not all(0 <= n <= 128 for n in values)
                    or not 0 <= den.SpawnData.NumTotalActors < values[0]):
                return
            change = _Applied(den, self.ref, values, cfg.multiplier)
            self.changes[key] = change
            for index, value in enumerate(change.scaled):
                if value != values[index]:
                    _set(den, index, value)
        except Exception:
            self.forget(key)

    def started(self, den, *_):
        try:
            cfg = self.settings()
            if cfg:
                self.update(den, self.player(), cfg)
        except Exception:
            self.close()

    def tick(self, *_):
        now = monotonic()
        if now < self.next_check:
            return
        self.next_check = now + .5
        try:
            cfg = self.settings()
            if not cfg:
                return
            pc = self.player()
            if not pc or not pc.Pawn:
                self.close()
                return
            for key, record in tuple(self.changes.items()):
                den = record.ref()
                if den is None or den.bDeleteMe or den.WorldInfo != pc.WorldInfo:
                    self.forget(key)
                else:
                    self.update(den, pc, cfg)
            if now >= self.next_scan:
                self.next_scan = now + 5.0
                for den in self.scan(_DEN, exact=True):
                    if den and den.WorldInfo == pc.WorldInfo and den._path_name() not in self.changes:
                        self.update(den, pc, cfg)
        except Exception:
            self.close()

    def extra(self, population, args):
        """Return a compatible factory only AFTER all original slots are used."""
        den = args.SpawningOpportunity
        if not self.changes or den is None:
            return None
        key = den._path_name()
        record = self.changes.get(key)
        if not record or record.ref() != den or den.PopulationDef != population:
            return None
        cfg = self.settings()
        if not cfg or not cfg.randomize or cfg.multiplier != record.scale:
            return None
        rows = _eligible(den, self.player(), True)
        if not rows:
            self.forget(key)
            return None
        n = den.SpawnData.NumTotalActors
        if (not record.original[0] <= n < record.scaled[0] or den.GetNumSpawned() < record.original[0]
                or _limits(den)[:3] != record.scaled[:3]):
            return None
        factories = []
        for row in rows:
            factory = row.SpawnFactory
            if (not _positive_weight(row) or not factory.CanSpawn(den)
                    or not factory.GetSpawnProbabilityAtThisGameStage(args.GameStage, args.Rarity) > 0):
                return None
            factories.append(factory)
        return choice(factories) if len(factories) > 1 else None


def close():
    """Restore the mod's local quotas on disable. Spawned actors are left alone."""
    if _runtime is not None:
        _runtime.close()


def make_hooks(get_config):
    import unrealsdk
    from mods_base import get_pc, hook
    from unrealsdk.hooks import Block, Type
    from unrealsdk.unreal import WeakPointer

    global _runtime
    close()
    runtime = _runtime = _Runtime(get_config, get_pc, unrealsdk.find_all, WeakPointer)

    @hook("WillowGame.PopulationOpportunityDen:PostBeginPlay", Type.POST)
    def started(den, args, ret, func):
        runtime.started(den)

    @hook("WillowGame.WillowGameViewportClient:Tick")
    def tick(viewport, args, ret, func):
        runtime.tick()

    @hook("GearboxFramework.PopulationDefinition:GetRandomFactory")
    def pick(population, args, ret, func):
        try:
            factory = runtime.extra(population, args)
            if factory is not None:
                return Block, factory
        except Exception:
            runtime.close()
        return None

    return [started, tick, pick]
