"""Synthetic BL2 damage table and host. No SDK, game or network calls."""
from enum import IntEnum
from pathlib import Path
import sys
from types import SimpleNamespace as Record
import unittest
from unittest.mock import Mock, patch
import weakref

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"app"))
from ingame import fifth_damage, lobby


PATH = "GD_Balance.WeightingPlayerCount.Enemy_Damage_PerPlayerPerPlaythroughByChampion"
ATTRS = ("D_Attributes.GameProperties.NumberOfPlayers",
         "D_Attributes.Targetable.Targetable_Is_Champion",
         "D_Attributes.Balance.PlayThroughCount")
VALUES = (.65,.9,1.03,1.22, .74,1.,1.13,1.32, 1.05,1.15,1.35,1.45, 1.3,1.55,1.8,2.05)


class Comparison(IntEnum):
    EQUAL = 0
    GREATER_OR_EQUAL = 5


class Actor:
    def __init__(self,kind,**fields):
        self.Class = Record(Name=kind)
        self.bDeleteMe = False
        self.__dict__.update(fields)

    def _get_address(self):
        return id(self)


def base(value):
    return Record(BaseValueConstant=value,BaseValueScaleConstant=1.,
                  BaseValueAttribute=None,InitializationDefinition=None)


def definition(op):
    attrs = [Actor("AttributeDefinition",_path_name=lambda path=path:path) for path in ATTRS]
    rows = []
    for i,value in enumerate(VALUES):
        conditions = [Record(AttributeOperand1=attr,ComparisonOperator=op,Operand2Usage=0,
                             AttributeOperand2=None,ConstantOperand2=float(constant))
                      for attr,constant in zip(attrs,(i%4+1,i//4%2,i//8+1))]
        rows.append(Record(BaseValueIfTrue=base(value),Expressions=conditions))
    return Actor("AttributeInitializationDefinition",_path_name=lambda:PATH,
                 ConditionalInitialization=Record(bEnabled=True,DefaultBaseValue=base(0.),
                                                    ConditionalExpressionList=rows))


def matches(expr,inputs):
    actual = inputs[expr.AttributeOperand1._path_name()]
    if expr.ComparisonOperator==Comparison.EQUAL:
        return actual==expr.ConstantOperand2
    if expr.ComparisonOperator==Comparison.GREATER_OR_EQUAL:
        return actual>=expr.ConstantOperand2
    raise AssertionError("Unexpected comparison")


class FifthDamageTests(unittest.TestCase):
    def setUp(self):
        self.clock = self.enterContext(patch.object(fifth_damage,"monotonic",return_value=42.))
        self.game = Actor("WillowCoopGameInfo",MaxPlayers=5,MaxPlayersAllowed=5,NumPlayers=5,EffectiveNumPlayers=5,
                          TravelCountdownTime=0,TravelPostCountdownTime=0)
        self.world = Actor("WorldInfo",NetMode=2,Game=self.game,PreparingLevelNames=[],
                           CommittedPersistentLevel=Actor("Level"),GRI=Actor("WillowGameReplicationInfo"))
        self.members = []
        for _ in range(5):
            pc = Actor("WillowPlayerController",WorldInfo=self.world,bReturningToMenu=False)
            pc.PlayerReplicationInfo = Actor("WillowPlayerReplicationInfo",Owner=pc,WorldInfo=self.world,
                    bIsSpectator=False,bOnlySpectator=False,bIsInactive=False,bFromPreviousLevel=False,
                    bBot=False,bIsSaving=False,bSaveGameLoaded=True)
            self.members.append(pc.PlayerReplicationInfo)
        self.world.GRI.PRIArray = self.members
        self.pc = self.members[0].Owner
        self.seat = Record(active=True,closing=False,identity=lobby._identity(self.pc))
        self.sdk = Record(find_object=Mock(side_effect=self.find),unreal=Record(WeakPointer=weakref.ref))
        self.damage = fifth_damage.FifthDamage()
        self.table = definition(0)

    def find(self,kind,path):
        if kind.split(".")[-1]!="AttributeInitializationDefinition" or path!=PATH:
            raise LookupError(path)
        return self.table

    @property
    def rows(self):
        return self.table.ConditionalInitialization.ConditionalExpressionList

    def tick(self):
        self.clock.return_value += 3.
        return self.damage.update(lambda:self.pc,self.sdk,self.seat)

    def check(self,enabled):
        config = self.table.ConditionalInitialization
        self.assertTrue(config.bEnabled)
        self.assertEqual(config.DefaultBaseValue,base(0.))
        self.assertEqual(len(self.rows),16)
        for i,row in enumerate(self.rows):
            self.assertEqual(row.BaseValueIfTrue,base(VALUES[i]))
            self.assertEqual(len(row.Expressions),3)
            for j,expr in enumerate(row.Expressions):
                self.assertEqual(expr.ComparisonOperator,5 if enabled and i%4==3 and j==0 else 0)
                self.assertEqual(expr.AttributeOperand1._path_name(),ATTRS[j])
                self.assertEqual(expr.ConstantOperand2,(i%4+1,i//4%2,i//8+1)[j])
                self.assertEqual(expr.Operand2Usage,0)
                self.assertIsNone(expr.AttributeOperand2)
        for run in (1,2):
            for champion in (0,1):
                for count in range(1,7):
                    inputs = dict(zip(ATTRS,(count,champion,run)))
                    selected = [row.BaseValueIfTrue.BaseValueConstant for row in self.rows
                                if all(matches(expr,inputs) for expr in row.Expressions)]
                    expected = VALUES[8*(run-1)+4*champion+min(count,4)-1]
                    self.assertEqual(selected,[expected] if enabled or count<5 else [])

    def test_fifth_uses_four_player_values_for_each_playthrough_and_enemy_type(self):
        self.check(False)
        self.tick()
        self.check(True)
        self.tick()
        self.check(True)
        self.seat.active = False
        self.tick()
        self.check(False)

    def test_monitor_sixth_uses_four_player_damage_and_reverts(self):
        self.game.NumPlayers = self.game.MaxPlayers = self.game.EffectiveNumPlayers = 6
        self.tick()
        self.check(True)
        self.game.MaxPlayers = 5
        self.tick()
        self.check(False)

    def test_prepare_when_seat_opens_and_restore_when_lobby_goes_away(self):
        self.table = definition(Comparison.EQUAL)
        for count in range(1,6):
            self.world.NetMode = 0 if count==1 else 2
            self.game.NumPlayers = self.game.EffectiveNumPlayers = count
            self.world.GRI.PRIArray = self.members[:count]
            self.tick()
            self.check(True)
        self.seat = None
        self.tick()
        self.check(False)

    def test_no_edits_for_client_inactive_seat_or_unverified_host(self):
        for obj,key,value in ((self.seat,"active",False),(self.seat,"identity",(1,2,3,4,5)),
                              (self.world,"NetMode",3),(self.game,"MaxPlayers",4),
                              (self.game,"NumPlayers",0),(self.game,"NumPlayers",6),
                              (self.pc,"bDeleteMe",True)):
            with self.subTest(key=key,value=value),patch.object(obj,key,value):
                self.tick()
                self.check(False)

    def test_reject_modified_table_before_editing_any_comparisons(self):
        config = self.table.ConditionalInitialization
        expr = self.rows[-1].Expressions[0]
        for obj,key,value in (
                (self.table.Class,"Name","OtherDefinition"),(self.table,"_path_name",lambda:"Other"),
                (config,"bEnabled",False),(config.DefaultBaseValue,"BaseValueConstant",1.),
                (config,"ConditionalExpressionList",self.rows[:-1]),
                (self.rows[-1],"Expressions",self.rows[-1].Expressions[:2]),
                (expr,"AttributeOperand1",self.rows[-1].Expressions[1].AttributeOperand1),
                (expr,"Operand2Usage",1),(expr,"AttributeOperand2",expr.AttributeOperand1),
                (expr,"ConstantOperand2",3.),(expr,"ComparisonOperator",1),
                (self.rows[-1].BaseValueIfTrue,"BaseValueConstant",0.)):
            with self.subTest(key=key),patch.object(obj,key,value):
                self.tick()
                self.assertTrue(all(row.Expressions[0].ComparisonOperator==0 for row in self.rows[:-1]))
            self.check(False)

    def test_compatible_preexisting_four_player_rule_is_never_owned(self):
        self.rows[15].Expressions[0].ComparisonOperator = 5
        self.tick()
        self.check(True)
        self.seat.active = False
        self.tick()
        self.assertEqual([row.Expressions[0].ComparisonOperator for row in self.rows],[0]*15+[5])

    def test_partial_failure_rolls_back_earlier_rows(self):
        class ReadOnly(Record):
            def __setattr__(self,key,value):
                if key=="ComparisonOperator" and value==5:
                    raise RuntimeError("Read-only SDK field")
                super().__setattr__(key,value)
        self.rows[11].Expressions[0] = ReadOnly(**vars(self.rows[11].Expressions[0]))
        self.tick()
        self.check(False)
