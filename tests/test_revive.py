"""Game-thread replay using a synthetic InjuredDefinition, no game or process."""
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
import weakref

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"app"))
from ingame import revive


class Definition:
    ReviveDuration = 5.
    bForceCrouch = True
    bAllowSprinting = False
    InjuredMovementSpeed = 150.

    def __init__(self,address=100):
        self.Class = SimpleNamespace(Name="InjuredDefinition")
        self.address = address
        self.path = "GD_PlayerShared.injured.PlayerInjuredDefinition"
        self.AttributeEffects = ("shield","health")
        self.writes = []
        self.fail = self.ignore = None

    def _get_address(self):
        return self.address

    def _path_name(self):
        return self.path

    def __setattr__(self,name,value):
        if name in ("ReviveDuration","bForceCrouch","bAllowSprinting","InjuredMovementSpeed"):
            self.writes.append((name,value))
            if name==self.ignore:
                return
            if name==self.fail:
                self.fail = None
                super().__setattr__(name,value)
                raise RuntimeError("private SDK details")
        super().__setattr__(name,value)

    def values(self):
        return self.ReviveDuration,self.bForceCrouch,self.bAllowSprinting,self.InjuredMovementSpeed


class Actor:
    def __init__(self,kind,world,**values):
        self.Class = SimpleNamespace(Name=kind)
        self.WorldInfo = world
        self.bDeleteMe = False
        self.__dict__.update(values)

    def _get_address(self):
        return id(self)


class ReviveTests(unittest.TestCase):
    def setUp(self):
        self.now = 0.
        self.enterContext(patch.object(revive,"monotonic",side_effect=lambda:self.now))
        self.obj = Definition()
        self.sdk = SimpleNamespace(find_object=Mock(return_value=self.obj),
                                   unreal=SimpleNamespace(WeakPointer=weakref.ref))
        self.mod = revive.Revive()

    def update(self,enabled=True,elapsed=0.):
        self.now += elapsed
        return self.mod.update(self.sdk,enabled)

    def player(self,forced=True):
        world = SimpleNamespace(NetMode=2,PreparingLevelNames=[])
        pc = Actor("WillowPlayerController",world,bDuck=0,bCrouchToggle=False)
        pri = Actor("WillowPlayerReplicationInfo",world,Owner=pc,bIsSpectator=False,
                    bOnlySpectator=False,bBot=False,InjuredDeadState=0)
        pc.PlayerReplicationInfo = pri
        pc.Pawn = Actor("WillowPlayerPawn",world,Controller=pc,PlayerReplicationInfo=pri,
                        InjuredState=1,bIsCrouched=True,bForceInjuredCrouch=forced,
                        bCanSprintWhileInjured=True,GroundSpeedBaseValue=440.,
                        GetInjuredDefinition=Mock(return_value=self.obj),
                        ShouldCrouch=Mock(),UnCrouch=Mock(),UndoForceCrouch=Mock())
        return pc.Pawn

    def test_one_native_request_per_injury_and_player_even_if_headroom_is_blocked(self):
        self.update()
        pawn,other = self.player(),self.player(False)
        for _ in range(3):
            self.mod.on_injured(pawn)
            self.mod.on_injured(other)
            self.update(elapsed=3.)
        pawn.ShouldCrouch.assert_called_once_with(False)
        other.ShouldCrouch.assert_not_called()
        for actor in (pawn,other):
            actor.UnCrouch.assert_called_once_with()
            actor.UndoForceCrouch.assert_not_called()
            self.assertIs(actor.bIsCrouched,True)
            self.assertIs(actor.bCanSprintWhileInjured,True)
            self.assertEqual(actor.GroundSpeedBaseValue,440.)
        self.assertIs(pawn.bForceInjuredCrouch,True)
        self.assertIs(other.bForceInjuredCrouch,False)
        pawn.InjuredState = 0
        self.update(elapsed=3.)
        pawn.InjuredState = 1
        self.mod.on_injured(pawn)
        self.assertEqual(pawn.UnCrouch.call_count,2)

    def test_only_current_down_player_without_crouch_input_on_authority_is_eligible(self):
        self.update()
        pawn = self.player()
        pc,pri = pawn.Controller,pawn.PlayerReplicationInfo
        for obj,key,value in ((pawn,"bDeleteMe",True),(pawn.Class,"Name","WillowAIPawn"),
                              (pawn,"InjuredState",0),(pawn,"bIsCrouched",False),
                              (pawn.WorldInfo,"NetMode",3),(pawn.WorldInfo,"PreparingLevelNames",["map"]),
                              (pri,"InjuredDeadState",1),(pri,"bIsSpectator",True),
                              (pc,"Pawn",None),(pri,"Owner",None),(pc,"bDeleteMe",True),
                              (pc,"bDuck",1),(pc,"bCrouchToggle",True)):
            with self.subTest(key=key),patch.object(obj,key,value):
                self.mod.on_injured(pawn)
                pawn.ShouldCrouch.assert_not_called()
                pawn.UnCrouch.assert_not_called()
        pawn.bForceInjuredCrouch = False
        pc.bCrouchToggle = True
        self.mod.on_injured(pawn)
        pawn.UnCrouch.assert_not_called()

    def test_two_injuries_between_definition_polls_rearm_only_after_recovery(self):
        self.update()
        pawn = self.player()
        self.mod.on_injured(pawn)
        self.update(elapsed=.2)
        self.mod.on_injured(pawn)
        pawn.UnCrouch.assert_called_once()
        pawn.InjuredState = 0
        self.update(elapsed=.5)
        pawn.InjuredState = 1
        self.mod.on_injured(pawn)
        self.mod.on_injured(pawn)
        self.assertEqual(pawn.UnCrouch.call_count,2)
        self.sdk.find_object.assert_called_once_with(revive._CLASS,revive._PATH)

    def test_unloaded_definition_rechecks_a_stock_replacement_at_the_same_address(self):
        self.update()
        replacement = Definition(self.obj.address)
        self.sdk.find_object.return_value = replacement
        self.update(elapsed=3.)
        self.assertFalse(replacement.writes)
        del self.obj
        self.assertIsNone(self.mod._weak())
        self.update(elapsed=3.)
        self.assertEqual(replacement.values(),(2.5,False,True,440.))
        self.update(False)
        self.assertEqual(replacement.values(),(5.,True,False,150.))

    def test_unloaded_definition_never_adopts_foreign_values(self):
        self.update()
        replacement = Definition(200)
        replacement.InjuredMovementSpeed = 300.
        replacement.writes.clear()
        self.sdk.find_object.return_value = replacement
        del self.obj
        self.assertIsNone(self.mod._weak())
        self.assertEqual(self.update(elapsed=3.),revive._OTHER)
        self.update(False)
        self.assertFalse(replacement.writes)

    def test_foreign_speed_or_definition_or_disabled_patch_never_changes_posture(self):
        pawn = self.player()
        self.mod.on_injured(pawn)
        self.update()
        replacement = Definition(self.obj.address)
        for name,_,value in revive._FIELDS:
            setattr(replacement,name,value)
        pawn.GetInjuredDefinition.return_value = replacement
        self.mod.on_injured(pawn)
        pawn.GetInjuredDefinition.return_value = self.obj
        self.obj.InjuredMovementSpeed = 390.
        self.mod.on_injured(pawn)
        self.update(elapsed=3.)
        self.assertEqual(self.obj.values(),(5.,True,False,390.))
        self.update(False)
        self.obj.InjuredMovementSpeed = 150.
        self.update()
        self.update(False)
        self.mod.on_injured(pawn)
        pawn.ShouldCrouch.assert_not_called()
        pawn.UnCrouch.assert_not_called()

    def test_native_callback_can_finish_posture_change_or_fail_without_second_input(self):
        self.update()
        # Actors use id(self) as the game address. Keep all four alive so
        # garbage collection cannot recycle an address between callbacks.
        players = {outcome:self.player() for outcome in ("standing","input","error","reentrant")}
        for outcome,pawn in players.items():
            with self.subTest(outcome=outcome):
                def native(_):
                    if outcome=="standing":
                        pawn.bIsCrouched = False
                    if outcome=="input":
                        pawn.Controller.bDuck = 1
                    if outcome=="error":
                        raise RuntimeError("private")
                    if outcome=="reentrant":
                        self.mod.on_injured(pawn)
                pawn.ShouldCrouch.side_effect = native
                self.mod.on_injured(pawn)
                self.mod.on_injured(pawn)
                pawn.ShouldCrouch.assert_called_once_with(False)
                if outcome=="reentrant":
                    pawn.UnCrouch.assert_called_once_with()
                else:
                    pawn.UnCrouch.assert_not_called()
                pawn.UndoForceCrouch.assert_not_called()

    def test_only_four_fields_changed_throttle_and_immediate_restore(self):
        before = vars(self.obj).copy()
        self.assertIsNone(self.update(False))
        self.sdk.find_object.assert_not_called()
        note = self.update()
        self.assertIn("2,5",note)
        self.assertIn("440",note)
        self.assertEqual(self.obj.values(),(2.5,False,True,440.))
        for _ in range(50):
            self.assertIsNone(self.update(elapsed=.01))
        self.sdk.find_object.assert_called_once_with("WillowGame.InjuredDefinition",
                                                     "GD_PlayerShared.injured.PlayerInjuredDefinition")
        self.assertIsNone(self.update(elapsed=3.))
        self.assertEqual(len(self.obj.writes),4)
        self.assertIsNone(self.update(False))
        self.assertEqual(self.obj.values(),(5.,True,False,150.))
        self.assertEqual(len(self.obj.writes),8)
        for field,value in before.items():
            self.assertEqual(getattr(self.obj,field),value)
        self.assertIn("2,5",self.update())

    def test_missing_definition_retries_without_spamming_or_exposing_details(self):
        self.sdk.find_object.side_effect = [None,ValueError("private info"),self.obj,self.obj]
        first = self.update()
        self.assertTrue(first)
        self.assertNotIn("private",first)
        self.assertIsNone(self.update(elapsed=3.))
        self.assertIn("2,5",self.update(elapsed=3.))
        self.assertIsNone(self.update(elapsed=3.))

    def test_wrong_identity_or_foreign_values_are_never_adopted(self):
        for field,value in (("address",0),("path","Other.PlayerInjuredDefinition"),
                            ("Class",SimpleNamespace(Name="Object")),("ReviveDuration",8.),
                            ("bForceCrouch",1),("bAllowSprinting",True),
                            ("InjuredMovementSpeed",160.),("InjuredMovementSpeed",150)):
            with self.subTest(field=field):
                obj = Definition()
                setattr(obj,field,value)
                obj.writes.clear()
                self.sdk.find_object.return_value = obj
                self.assertTrue(self.update())
                self.assertIsNone(self.update(elapsed=3.))
                self.update(False)
                self.assertEqual(obj.writes,[])

    def test_partial_write_failure_and_ignored_setter_roll_back_every_owned_field(self):
        for attr in ("ignore","fail"):
            for field in ("ReviveDuration","bForceCrouch","bAllowSprinting","InjuredMovementSpeed"):
                with self.subTest(attr=attr,field=field):
                    setattr(self.obj,attr,field)
                    message = self.update()
                    self.assertTrue(message)
                    self.assertNotIn("private",message)
                    self.assertEqual(self.obj.values(),(5.,True,False,150.))
                    self.assertIsNone(self.update(elapsed=3.))
                    self.update(False)
                    setattr(self.obj,attr,None)

    def test_foreign_write_while_enabled_stops_reapplication_and_survives_disable(self):
        self.update()
        self.obj.ReviveDuration = 3.25
        self.assertTrue(self.update(elapsed=3.))
        self.assertEqual(self.obj.values(),(3.25,True,False,150.))
        count = len(self.obj.writes)
        self.assertIsNone(self.update(elapsed=3.))
        self.update(False)
        self.assertEqual(len(self.obj.writes),count)

    def test_disable_never_reverts_another_mod_or_a_replacement_at_same_address(self):
        self.update()
        other = Definition(self.obj.address)
        other.ReviveDuration,other.bForceCrouch,other.bAllowSprinting,other.InjuredMovementSpeed = self.obj.values()
        other.writes.clear()
        self.sdk.find_object.return_value = other
        self.assertTrue(self.update(False))
        self.assertEqual(other.writes,[])
        self.obj.ReviveDuration = 4.
        self.sdk.find_object.return_value = self.obj
        self.update(False,3.)
        self.assertEqual(self.obj.values(),(4.,True,False,150.))

    def test_failed_restore_retries_only_unresolved_fields(self):
        self.update()
        self.obj.ignore = "bForceCrouch"
        self.assertTrue(self.update(False))
        self.assertEqual(self.obj.values(),(5.,False,False,150.))
        self.obj.ignore = None
        self.obj.writes.clear()
        self.update(False,3.)
        self.assertEqual(self.obj.writes,[("bForceCrouch",True)])
        self.assertEqual(self.obj.values(),(5.,True,False,150.))

    def test_address_only_sdk_never_restores_a_different_object(self):
        del self.sdk.unreal
        self.assertTrue(self.update())
        other = Definition(200)
        self.sdk.find_object.return_value = other
        self.update(False)
        self.assertFalse(other.writes)
        self.sdk.find_object.return_value = self.obj
        self.update(False,3.)
        self.assertEqual(self.obj.values(),(5.,True,False,150.))
