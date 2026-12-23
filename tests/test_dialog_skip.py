"""Synthetic UE objects only. No game, audio, SDK or network required."""
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
from ingame import dialog_skip


class Obj:
    def __init__(self, kind, **fields):
        self.Class = SimpleNamespace(Name=kind)
        self.path = "GD_Dialogue." + kind
        vars(self).update(fields)

    def _get_address(self):
        return id(self)

    def _path_name(self):
        return self.path


class SkipTests(unittest.TestCase):
    def setUp(self):
        self.clock = self.enterContext(patch.object(dialog_skip, "monotonic", return_value=0.))
        self.skip = dialog_skip.DialogSkip()
        self.world = Obj("WillowWorldInfo", NetMode=2, PreparingLevelNames=[],
                         CommittedPersistentLevel=Obj("Level"), TimeDilation=1.,
                         Game=Obj("WillowCoopGameInfo", TravelCountdownTime=0, TravelPostCountdownTime=0))
        self.pawn = Obj("WillowPlayerPawn", WorldInfo=self.world, bDeleteMe=False,
                        bUnderMatineeControl=False, bUnderMatineeAnimControl=False)
        self.manager = Obj("WillowDialogManager", bEnabled=True, EchoActor=None, PureEchoActors=[],
                           Talkers=[], EventDataPool=[], GetEventTagForEventInfo=lambda info: info.tag)
        self.pc = Obj("WillowPlayerController", WorldInfo=self.world, Pawn=self.pawn,
                      IsLocalPlayerController=lambda: True, IsPaused=lambda: False,
                      bCinematicMode=False, bKismetEnabledCinematicMode=False,
                      bClientSimulatingViewTarget=False, bReturningToMenu=False, bDeleteMe=False,
                      IsAnyBinkMoviePlaying=lambda: False, IsLoadingMoviePlaying=lambda: False,
                      IsMissionMoviePlaying=lambda: False, GetViewTarget=lambda: self.pawn,
                      GetWillowGlobals=lambda: Obj("WillowGlobals", GetDialogManager=lambda: self.manager))
        self.npc = self.speaker()
        self.manager.Talkers.append(self.npc)
        self.component = self.npc.DialogComponent
        self.stop = self.component.StopTalking
        self.event = self.component.EventData
        self.tag = self.event.EventInfo.tag

    def speaker(self, kind="WillowAIPawn"):
        actor = Obj(kind, bDeleteMe=False, WorldInfo=self.world)
        tag = Obj("WillowDialogEventTag", bSoundEffect=False, bIsDeathScream=False)
        event = Obj("GearboxDialogEventData", LastTalker=actor, IsActive=lambda: True,
                    LiveTalkAction=Obj("WillowDialogAct_Talk", bPreviewing=False),
                    LiveTalkActionDataID=1, UseCount=1, EventInfo=SimpleNamespace(tag=tag))
        actor.DialogComponent = Obj("GearboxDialogComponent", Owner=actor, EventData=event,
                                    bIsReattaching=False, IsTalking=lambda: True, StopTalking=Mock())
        return actor

    def tick(self):
        self.clock.return_value += .1
        return self.skip.tick(self.pc)

    def test_native_tagged_request_once_for_each_line_and_event_reuse(self):
        self.assertEqual(self.tick(), 1)
        self.stop.assert_called_once_with(self.tag, False)
        self.assertEqual(self.tick(), 0)
        self.event.LiveTalkActionDataID += 1
        self.assertEqual(self.skip.tick(self.pc), 0)  # same frame
        self.assertEqual(self.tick(), 1)
        self.event.UseCount += 1
        self.assertEqual(self.tick(), 1)
        self.assertEqual(self.stop.call_count, 3)
        self.assertEqual(self.skip.requests, 3)
        self.skip.cancel()
        self.assertEqual(self.skip.requests, 0)
        self.assertEqual(self.world.TimeDilation, 1.)
        self.assertTrue(self.manager.bEnabled)
        self.assertIs(self.component.EventData, self.event)

    def test_registered_echo_pure_echo_and_pool_work_in_solo(self):
        self.world.NetMode = 0
        self.manager.Talkers.clear()
        self.manager.EchoActor = self.speaker("WillowDialogEchoActor")
        pure = self.speaker("WillowDialogEchoActor")
        self.manager.PureEchoActors = [None, pure]
        self.manager.EventDataPool = [None, Obj("stale"), self.event]
        for actor in (self.manager.EchoActor, pure, self.npc):
            self.assertEqual(self.tick(), 1)
            actor.DialogComponent.StopTalking.assert_called_once_with(
                actor.DialogComponent.EventData.EventInfo.tag, False)
        self.assertEqual(self.tick(), 0)

    def test_host_authority_and_travel_checked_before_any_dialog_lookup(self):
        lookup = self.pc.GetWillowGlobals = Mock(side_effect=AssertionError)
        for obj, attr, value in (
                (self.world, "NetMode", 3), (self.world, "NetMode", 1), (self.world, "NetMode", False),
                (self.pc, "IsLocalPlayerController", lambda: False), (self.pc, "bReturningToMenu", True),
                (self.pc, "bDeleteMe", True), (self.pc, "Pawn", None), (self.pawn, "bDeleteMe", True),
                (self.world, "CommittedPersistentLevel", None), (self.world, "PreparingLevelNames", ["City_P"]),
                (self.world.Game, "TravelCountdownTime", 1), (self.world.Game, "TravelPostCountdownTime", 1),
                (self.pc, "IsPaused", lambda: True)):
            with self.subTest(attr=attr), patch.object(obj, attr, value):
                self.assertEqual(self.tick(), 0)
        lookup.assert_not_called()
        self.stop.assert_not_called()

    def test_bink_kismet_matinee_and_scene_lines_are_untouched(self):
        for obj, attr, value in (
                (self.pc, "bCinematicMode", True), (self.pc, "bKismetEnabledCinematicMode", True),
                (self.pc, "bClientSimulatingViewTarget", True), (self.pc, "IsLoadingMoviePlaying", lambda: True),
                (self.pc, "IsAnyBinkMoviePlaying", lambda: True), (self.pc, "IsMissionMoviePlaying", lambda: True),
                (self.pc, "IsAnyBinkMoviePlaying", None), (self.pc, "GetViewTarget", lambda: Obj("CameraActor")),
                (self.pawn, "bUnderMatineeControl", True), (self.npc, "bUnderMatineeAnimControl", True),
                (self.tag, "path", "GD_Missions.DET_CutScene_Intro"),
                (self.event.LiveTalkAction, "path", "Cinematic.Talk")):
            with self.subTest(attr=attr), patch.object(obj, attr, value, create=True):
                self.assertEqual(self.tick(), 0)
        self.stop.assert_not_called()
        self.assertEqual(self.tick(), 1)

    def test_effects_inactive_events_and_unverified_owners_are_untouched(self):
        for obj, attr, value in (
                (self.manager, "bEnabled", False), (self.tag, "bSoundEffect", True),
                (self.tag, "bIsDeathScream", True), (self.tag.Class, "Name", "OtherTag"),
                (self.npc, "WorldInfo", Obj("OtherWorld")), (self.npc, "bDeleteMe", True),
                (self.event, "LastTalker", None), (self.component, "Owner", self.pawn),
                (self.event.LiveTalkAction, "bPreviewing", True), (self.event, "LiveTalkAction", None),
                (self.component, "EventData", None), (self.component, "bIsReattaching", True),
                (self.event, "IsActive", lambda: False), (self.component, "IsTalking", lambda: False),
                (self.manager, "GetEventTagForEventInfo", Mock(side_effect=ReferenceError))):
            with self.subTest(attr=attr), patch.object(obj, attr, value):
                self.assertEqual(self.tick(), 0)
        self.stop.assert_not_called()

    def test_cancellation_and_context_change_during_lookup(self):
        for change in (self.skip.cancel, lambda: setattr(self.event, "UseCount", self.event.UseCount + 1),
                       lambda: setattr(self.pc, "bCinematicMode", True)):
            def lookup(info):
                change()
                return info.tag
            with self.subTest(change=change), patch.object(self.manager, "GetEventTagForEventInfo", lookup):
                self.assertEqual(self.tick(), 0)
        self.stop.assert_not_called()

    def test_stop_can_start_a_cinematic_or_raise_without_retrying(self):
        other = self.speaker()
        self.manager.Talkers.append(other)
        def starts_movie(*args):
            self.pc.bCinematicMode = True
            raise RuntimeError("native callback failed after dispatch")
        self.stop.side_effect = starts_movie
        self.assertEqual(self.tick(), 0)
        self.assertEqual(self.tick(), 0)
        self.assertEqual(self.skip.requests, 0)
        other.DialogComponent.StopTalking.assert_not_called()
        self.pc.bCinematicMode = False
        self.assertEqual(self.tick(), 1)
        self.stop.assert_called_once()
        other.DialogComponent.StopTalking.assert_called_once()

    def test_long_speaker_lists_are_scanned_in_bounded_batches(self):
        self.manager.Talkers = [None] * dialog_skip._BATCH + [self.npc]
        self.assertEqual(self.tick(), 0)
        self.assertEqual(self.tick(), 1)
        self.assertEqual(self.tick(), 0)
        self.skip.cancel()
        self.assertEqual(self.skip.tick(self.pc), 0)
        self.assertEqual(self.tick(), 1)
