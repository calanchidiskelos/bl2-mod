"""Synthetic BL2 den fixtures. No game, SDK or process access."""
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
import mob_runtime as mobs
from mob_rules import Settings


def _object(cls, path="", **attrs):
    return NS(Class=NS(Name=cls), _path_name=lambda: path, **attrs)


def _weight(value):
    return NS(BaseValueConstant=value, BaseValueScaleConstant=1.,
              BaseValueAttribute=None, InitializationDefinition=None)


def row(balance="MarauderGrunt", family="Marauder"):
    path = f"GD_Population_{family}.Balance.PawnBalance_{balance}"
    enemy = NS(GetOpinion=lambda other: 0)
    bal = _object("AIPawnBalanceDefinition", path, Champion=False, CanSpawnIf=None,
                  bUnlockOnDeathAchievementForAllPlayers=False,
                  BalanceModifier=None, Grades=[], PlayThroughs=[])
    factory = _object("PopulationFactoryBalancedAIPawn", PawnBalanceDefinition=bal,
                      bIsCriticalActor=False, OnActorSpawn=[], FlagsToSet=[],
                      bUseInstigatorLevel=False, GetActorAllegiance=lambda *a: enemy,
                      CanSpawn=lambda d: True, GetSpawnProbabilityAtThisGameStage=lambda *a: 1.)
    return NS(SpawnFactory=factory, Probability=_weight(1.), MaxActiveAtOneTime=_weight(0.))


def make_den(*rows):
    pop = _object("WillowPopulationDefinition", "GD_Population_Marauder.PopDef_Test",
                  ActorArchetypeList=list(rows))
    return _object(
        "PopulationOpportunityDen", "Ice_Dynamic.TheWorld:PersistentLevel.PopulationOpportunityDen_2",
        WorldInfo=object(), PopulationDef=pop, bDeleteMe=False, IsEnabled=True,
        ParentEncounter=None, SequenceActionLink=None, Aspect=None, OverrideAllegiance=None,
        Allegiance=None, bIsCriticalActor=False, bNeutral=False, bNoRespawning=False,
        bKeepLeader=False, SpawnedDenMembers=[],
        SpawnPoints=[_object("WillowPopulationPoint", OnSpawnCustomizations=[],
                             AssociatedChallenge=None, bDisableAfterUse=False)],
        SpawnData=NS(NumTotalActors=0, NumTotalExternalActors=0, NumActiveExternalActors=0,
                     MaxActiveActors=2),
        MaxTotalActors=5, MaxActiveActorsIsNormal=2, MaxActiveActorsThreatened=3,
        GetGameStage=lambda: 42, GetRarity=lambda: 0, GetNumSpawned=lambda: 5.0,
    )


class RuntimeTests(unittest.TestCase):
    def setUp(self):
        self.den = make_den(row())
        self.pc = NS(WorldInfo=self.den.WorldInfo,
                     Pawn=NS(GetObjectAllegiance=lambda: NS(GetOpinion=lambda other: 0)))
        self.options = Settings(True, 2, False)
        self.runtime = mobs._Runtime(lambda: self.options, lambda: self.pc,
                                     lambda *a, **k: [self.den], lambda obj: lambda: obj)
        self.args = NS(SpawningOpportunity=self.den, GameStage=42, Rarity=0)
        self.rows = self.den.PopulationDef.ActorArchetypeList

    def test_scale_from_original_never_stack_and_restore(self):
        rt = self.runtime
        rt.tick()
        rt.started(self.den)
        self.assertEqual(mobs._limits(self.den), (10, 4, 6, 4))
        self.options = Settings(True, 3, False)
        rt.started(self.den)
        self.assertEqual(mobs._limits(self.den), (15, 6, 9, 6))
        self.den.SpawnData.MaxActiveActors = 9  # threat state changed
        self.options = None
        rt.next_check = 0
        rt.tick()
        self.assertEqual(mobs._limits(self.den), (5, 2, 3, 3))
        self.assertFalse(rt.changes)

    def test_off_and_no_oversized_or_single_actor_dens(self):
        for cfg in [None, Settings(), Settings(True, 1, True), NS(multiplier=4, randomize=False)]:
            self.options = cfg
            self.runtime.started(self.den)
            self.assertFalse(self.runtime.changes)
        self.options = Settings(True, 3, True)
        for limit in (-1, 0, 1, 129):
            self.den.MaxTotalActors = limit
            self.runtime.started(self.den)
            self.assertEqual(self.den.MaxTotalActors, limit)

    def test_never_change_foreign_values(self):
        self.runtime.started(self.den)
        self.den.MaxTotalActors = 27
        self.runtime.close()
        self.assertEqual(mobs._limits(self.den), (27, 2, 3, 2))

    def test_never_touch_mission_scripted_neutral_or_unknown(self):
        for attr, value in {
            "ParentEncounter": object(), "SequenceActionLink": object(), "Aspect": object(),
            "OverrideAllegiance": object(), "bNeutral": True, "bIsCriticalActor": True,
            "bNoRespawning": True, "WorldInfo": object(), "bDeleteMe": True,
            "_path_name": lambda: "Boss_Volcano_Combat.TheWorld:PersistentLevel.PopulationOpportunityDen_2",
        }.items():
            with self.subTest(attr=attr), patch.object(self.den, attr, value):
                self.runtime.started(self.den)
                self.assertEqual(mobs._limits(self.den), (5, 2, 3, 2))
        self.den.SpawnPoints[0].OnSpawnCustomizations = [object()]
        self.runtime.started(self.den)
        self.assertFalse(self.runtime.changes)

    def test_entire_mixed_or_special_group_rejected(self):
        self.options = Settings(True, 3, True)
        for other in (row("MarauderElite"), row("MarauderRegular_Quest"), row("MarauderIntro"),
                      row("SkagPup", "Skag"), row("Goliath", "Goliath"), row("BugMorph", "BugMorph"),
                      row("MarauderGrunt", "WrongPack"), NS(SpawnFactory=None),
                      NS(SpawnFactory=_object("PopulationFactoryPopulationDefinition"))):
            self.rows[1:] = [other]
            self.runtime.started(self.den)
            self.assertFalse(self.runtime.changes)
        self.rows[1:] = [row("MarauderRegular")]
        self.options = Settings(True, 2, False)
        self.runtime.started(self.den)
        self.assertFalse(self.runtime.changes)

    def test_friendly_champion_or_modified_grade_excluded(self):
        factory = self.rows[0].SpawnFactory
        balance = factory.PawnBalanceDefinition
        for obj, attr, val in (
            (factory, "GetActorAllegiance", lambda *a: NS(GetOpinion=lambda other: 2)),
            (factory, "OnActorSpawn", [object()]),
            (balance, "Champion", True), (balance, "BalanceModifier", object()),
            (balance, "Grades", [NS(GradeModifiers=NS(CustomAIPawnArchetype=object()))]),
        ):
            with self.subTest(attr=attr), patch.object(obj, attr, val):
                self.runtime.started(self.den)
                self.assertFalse(self.runtime.changes)

    def test_only_randomize_extra_slots_with_valid_factories(self):
        self.rows.append(row("MarauderRegular"))
        self.options = Settings(True, 3, True)
        rt = self.runtime
        rt.started(self.den)
        pick = lambda: rt.extra(self.den.PopulationDef, self.args)
        for n in (0, 1, 4, 15, 16):
            self.den.SpawnData.NumTotalActors = n
            self.assertIsNone(pick())
        self.den.SpawnData.NumTotalActors = 5
        with patch.object(mobs, "choice", side_effect=lambda values: values[-1]):
            self.assertIs(pick(), self.rows[-1].SpawnFactory)
        self.rows[-1].Probability = _weight(0)
        self.assertIsNone(pick())
        self.rows[-1].Probability = _weight(1)
        self.rows[-1].MaxActiveAtOneTime = _weight(1)
        self.assertIsNone(pick())
        self.rows[-1] = row("MarauderRegular_Mission")
        self.assertIsNone(pick())
        self.assertFalse(rt.changes)
        self.assertEqual(self.den.MaxTotalActors, 5)

    def test_register_hooks_and_disable(self):
        hooks = NS(Block=object, Type=NS(POST=1))
        sdk = NS(find_all=lambda *a, **kw: [self.den])
        mods = NS(hook=lambda name, *a: lambda fn: fn, get_pc=lambda: self.pc)
        with patch.dict(sys.modules, {"mods_base": mods, "unrealsdk": sdk,
                                      "unrealsdk.hooks": hooks,
                                      "unrealsdk.unreal": NS(WeakPointer=lambda obj: lambda: obj)}):
            with patch.object(mobs, "_runtime", None):
                begin, tick, pick = mobs.make_hooks(lambda: self.options)
                begin(self.den, None, None, None)
                tick(None, None, None, None)
                self.assertEqual(self.den.MaxTotalActors, 10)
                self.assertIsNone(pick(self.den.PopulationDef, self.args, None, None))
                mobs.close()
                self.assertEqual(self.den.MaxTotalActors, 5)
