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
        if name in ("ReviveDuration","bForceCrouch","bAllowSprinting"):
            self.writes.append((name,value))
            if name==self.ignore:
                return
            if name==self.fail:
                self.fail = None
                super().__setattr__(name,value)
                raise RuntimeError("private SDK details")
        super().__setattr__(name,value)

    def values(self):
        return self.ReviveDuration,self.bForceCrouch,self.bAllowSprinting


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

    def test_only_three_fields_changed_throttle_and_immediate_restore(self):
        before = vars(self.obj).copy()
        self.assertIsNone(self.update(False))
        self.sdk.find_object.assert_not_called()
        self.assertIn("2,5",self.update())
        self.assertEqual(self.obj.values(),(2.5,False,True))
        for _ in range(50):
            self.assertIsNone(self.update(elapsed=.01))
        self.sdk.find_object.assert_called_once_with("WillowGame.InjuredDefinition",
                                                     "GD_PlayerShared.injured.PlayerInjuredDefinition")
        self.assertIsNone(self.update(elapsed=3.))
        self.assertEqual(len(self.obj.writes),3)
        self.assertIsNone(self.update(False))
        self.assertEqual(self.obj.values(),(5.,True,False))
        self.assertEqual(len(self.obj.writes),6)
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
                            ("bForceCrouch",1),("bAllowSprinting",True)):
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
            for field in ("ReviveDuration","bForceCrouch","bAllowSprinting"):
                with self.subTest(attr=attr,field=field):
                    setattr(self.obj,attr,field)
                    message = self.update()
                    self.assertTrue(message)
                    self.assertNotIn("private",message)
                    self.assertEqual(self.obj.values(),(5.,True,False))
                    self.assertIsNone(self.update(elapsed=3.))
                    self.update(False)
                    setattr(self.obj,attr,None)

    def test_foreign_write_while_enabled_stops_reapplication_and_survives_disable(self):
        self.update()
        self.obj.ReviveDuration = 3.25
        self.assertTrue(self.update(elapsed=3.))
        self.assertEqual(self.obj.values(),(3.25,True,False))
        count = len(self.obj.writes)
        self.assertIsNone(self.update(elapsed=3.))
        self.update(False)
        self.assertEqual(len(self.obj.writes),count)

    def test_disable_never_reverts_another_mod_or_a_replacement_at_same_address(self):
        self.update()
        other = Definition(self.obj.address)
        other.ReviveDuration,other.bForceCrouch,other.bAllowSprinting = self.obj.values()
        other.writes.clear()
        self.sdk.find_object.return_value = other
        self.assertTrue(self.update(False))
        self.assertEqual(other.writes,[])
        self.obj.ReviveDuration = 4.
        self.sdk.find_object.return_value = self.obj
        self.update(False,3.)
        self.assertEqual(self.obj.values(),(4.,True,False))

    def test_failed_restore_retries_only_unresolved_fields(self):
        self.update()
        self.obj.ignore = "bForceCrouch"
        self.assertTrue(self.update(False))
        self.assertEqual(self.obj.values(),(5.,False,False))
        self.obj.ignore = None
        self.obj.writes.clear()
        self.update(False,3.)
        self.assertEqual(self.obj.writes,[("bForceCrouch",True)])
        self.assertEqual(self.obj.values(),(5.,True,False))

    def test_address_only_sdk_never_restores_a_different_object(self):
        del self.sdk.unreal
        self.assertTrue(self.update())
        other = Definition(200)
        self.sdk.find_object.return_value = other
        self.update(False)
        self.assertFalse(other.writes)
        self.sdk.find_object.return_value = self.obj
        self.update(False,3.)
        self.assertEqual(self.obj.values(),(5.,True,False))
