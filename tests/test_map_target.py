"""Synthetic UE3 info cards and real teleport records, no game or SDK."""
from dataclasses import replace
from pathlib import Path
import sys
from types import SimpleNamespace as Record
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
from ingame import map_target as mt
from teleport import Point, View


def obj(address, **kw):
    return Record(_get_address=lambda: address, **kw)


def vector(x=0., y=0., z=0.):
    return Record(X=x, Y=y, Z=z)


class MapTargetTests(unittest.TestCase):
    def setUp(self):
        self.pos = (100., -50., 20.)
        self.point = Point("id", self.pos, "Obiettivo", "", 100, True, "", (98., -50., 30.))
        self.slot = Record(WaypointLocation=vector(*self.pos), WaypointActor=None,
                           WaypointObjective=obj(1, Class=Record(Name="MissionObjectiveDefinition")))
        self.gri = Record(ActiveWaypoints=[None]*5+[self.slot], ActiveAreaWaypoints=[None]*4)
        self.world = Record(GRI=self.gri, CommittedPersistentLevel=obj(2), PreparingLevelNames=[])
        self.icon = Record(bWaypoint=True, bAreaWaypoint=False, WaypointIndex=5,
                           CustomObjectLoc=vector(), bShowInfoBox=True, bIsDirty=False,
                           Player=None, Vehicle=None, WPRI=None, ClientInteractiveObject=None,
                           Landmark=None, TransformedLocation=Record(X=987, Y=123))
        self.panel = Record(PlayerOwner=obj(3, WorldInfo=self.world), InfoBoxIconIndex=1,
                            MapObjects=[None,self.icon], bSizesInitialized=True,
                            bMapFrameDirty=False, InfoBoxClip=Record())
        self.movie = Record(CurrentScreen=2, StatusMenuMap=self.panel, bFullyOpened=True,
                            bContextMenuUp=False, bDraggingMouse=False)

    def station(self, name):
        self.icon.bWaypoint = False
        self.icon.ClientInteractiveObject = obj(4, Class=Record(Name=name), Location=vector(*self.pos),
                                                WorldInfo=self.world, bDeleteMe=False)
        return self.icon.ClientInteractiveObject

    def transition(self, name="FastTravelStation", objective=None):
        terminal = obj(7, Class=Record(Name=name), Location=vector(100.,-50.,166.),
                       WorldInfo=self.world, bDeleteMe=False, bHidden=False)
        self.slot.bCanTransition = True
        self.slot.WaypointActor = terminal
        self.slot.WaypointObjective = objective
        return terminal

    def turnin(self, name="WillowAIPawn"):
        actor = obj(9, Class=Record(Name=name), Location=vector(100.,-50.,-37.),
                    WorldInfo=self.world, bDeleteMe=False, bHidden=False)
        self.slot.bCanTransition = False
        self.slot.WaypointActor = actor
        self.slot.WaypointObjective = None
        return actor

    def select(self, *points):
        return mt.match(mt.capture(self.movie), View("OK", (4.,5.,6.), points))

    def test_exact_hover_returns_original_point_not_cursor_or_landing(self):
        self.assertIs(self.select(self.point), self.point)
        for pos in [(100., -50., 20.001), self.point.landing, (987., 123., 20.)]:
            self.assertIsNone(self.select(replace(self.point, position=pos)))

    def test_single_diamond_may_follow_a_live_actor(self):
        self.slot.WaypointLocation = vector()
        self.assertIsNone(self.select(self.point))
        self.slot.WaypointActor = obj(5, WorldInfo=self.world, bDeleteMe=False,
                                     Location=vector(*self.pos))
        self.assertIs(self.select(self.point), self.point)
        self.slot.WaypointActor.bDeleteMe = True
        self.assertIsNone(self.select(self.point))

    def test_pandora_park_cross_map_diamond_uses_slot_location_and_exact_station(self):
        actor = self.transition()
        alias = replace(self.point, key="transition", station_actor=7)
        terminal = replace(self.point, key="fast", category="fast", position=(100.,-50.,166.))
        for loc in (vector(), actor.Location, self.slot.WaypointLocation):
            with self.subTest(loc=loc):
                self.icon.CustomObjectLoc = loc
                self.assertIs(self.select(terminal, self.point, alias), alias)
                self.assertIsNone(self.select(self.point, terminal))
                self.assertIsNone(self.select(replace(alias, position=terminal.position)))
                self.assertIsNone(self.select(replace(alias, station_actor=8)))
                self.assertIsNone(self.select(replace(alias, allowed=False)))
                self.assertIsNone(self.select(alias, replace(alias, key="ambiguous")))
        self.icon.ClientInteractiveObject = actor
        self.assertIs(self.select(alias), alias)
        self.icon.bWaypoint = False
        self.assertIs(self.select(alias, terminal), terminal)

    def test_transition_exit_with_objective_and_empty_slot_location(self):
        actor = self.transition("LevelTravelStation", self.slot.WaypointObjective)
        self.slot.WaypointLocation = vector()
        self.icon.ClientInteractiveObject = actor
        alias = replace(self.point, position=(100.,-50.,166.), station_actor=7, objective=1)
        station = replace(alias, category="exit", station_actor=0, objective=0)
        self.assertIs(self.select(station, alias), alias)
        self.assertIsNone(self.select(replace(alias, objective=42)))
        previous = mt.capture(self.movie)
        self.slot.WaypointObjective = obj(8, Class=Record(Name="MissionObjectiveDefinition"))
        self.assertNotEqual(previous, mt.capture(self.movie))
        self.assertIsNone(self.select(alias))
        self.icon.bWaypoint = False
        self.assertIs(self.select(station, alias), station)

    def test_transition_requires_live_visible_station_and_unambiguous_card(self):
        actor = self.transition()
        for source, field, invalid in (
                (self.icon,"Landmark",obj(5, LandmarkType=1)),
                (self.icon,"ClientInteractiveObject",obj(6)),
                (self.icon,"CustomObjectLoc",vector(100.,-50.,165.)),
                (self.icon,"WaypointIndex",6), (self.icon,"bAreaWaypoint",True),
                (self.slot,"WaypointLocation",vector(float("nan"))),
                (self.slot,"WaypointLocation",vector(100.,-50.,817.)),
                (self.slot,"WaypointActor",None), (self.slot,"bCanTransition",False),
                (self.slot,"bCanTransition",1),
                (self.slot,"WaypointObjective",obj(1, Class=Record(Name="Other"))),
                (self.slot,"WaypointObjective",obj(0, Class=Record(Name="MissionObjectiveDefinition"))),
                (actor,"WorldInfo",obj(42)), (actor,"bDeleteMe",True), (actor,"bHidden",True),
                (actor,"Location",vector()), (actor,"_get_address",lambda:0),
                (actor.Class,"Name","VehicleSpawnStationTerminal"), (actor.Class,"Name","WillowAIPawn")):
            with self.subTest(field=field,invalid=invalid), patch.object(source, field, invalid):
                self.assertIsNone(mt.capture(self.movie))
        self.assertIsNotNone(mt.capture(self.movie))

    def test_unflagged_travel_cannot_be_a_regular_marker_or_claim_an_alias(self):
        self.transition("LevelTravelStation",self.slot.WaypointObjective)
        self.slot.bCanTransition = False
        self.assertIsNone(mt.capture(self.movie))
        self.slot.WaypointActor = None
        alias = replace(self.point, station_actor=7, objective=1)
        self.assertIsNone(self.select(alias))
        self.assertIs(self.select(alias,self.point),self.point)

    def test_turnin_diamond_above_character_requires_matching_verified_turnin_only(self):
        actor = self.turnin()
        turnin = replace(self.point, key="turnin", turnin_actor=9)
        selected = mt.capture(self.movie)
        self.assertEqual((selected.position, selected.turnin_actor),(self.pos,9))
        self.assertIs(self.select(turnin, self.point), turnin)
        self.assertIsNone(self.select(self.point))
        self.assertIsNone(self.select(replace(turnin, turnin_actor=10)))
        self.assertIsNone(self.select(replace(turnin, objective=1)))
        self.assertIsNone(self.select(replace(turnin, position=(100.,-50.,-37.))))
        self.assertIsNone(self.select(replace(turnin, allowed=False)))
        self.assertIsNone(self.select(turnin, replace(turnin,key="duplicate")))
        self.icon.ClientInteractiveObject = actor
        self.icon.CustomObjectLoc = actor.Location
        self.assertIs(self.select(turnin), turnin)
        self.gri.ActiveWaypoints[4] = self.slot
        self.icon.WaypointIndex = 4
        self.assertNotEqual(mt.capture(self.movie), selected)

    def test_turnin_board_empty_location_and_650_unit_boundary(self):
        actor = self.turnin("WillowInteractiveObject")
        turnin = replace(self.point, turnin_actor=9)
        self.slot.WaypointLocation = vector()
        at_board = replace(turnin, position=(100.,-50.,-37.))
        self.assertIs(self.select(turnin, at_board), at_board)
        self.slot.WaypointLocation = vector(*self.pos)
        actor.Location = vector(100.,-50.,670.)
        self.assertIs(self.select(turnin), turnin)
        actor.Location = vector(100.,-50.,671.)
        self.assertIsNone(mt.capture(self.movie))

    def test_turnin_requires_a_true_diamond_and_an_explicit_non_transition_slot(self):
        actor = self.turnin()
        for source, field, invalid in (
                (self.icon,"bWaypoint",False), (self.icon,"bAreaWaypoint",True),
                (self.icon,"ClientInteractiveObject",obj(12)), (self.icon,"Landmark",obj(1)),
                (self.slot,"bCanTransition",True), (self.slot,"bCanTransition",None),
                (actor,"bHidden",True), (actor,"bDeleteMe",True), (actor,"WorldInfo",obj(5)),
                (actor.Class,"Name","WillowPlayerPawn"), (actor.Class,"Name","FastTravelStation")):
            with self.subTest(field=field,invalid=invalid), patch.object(source, field, invalid):
                self.assertIsNone(mt.capture(self.movie))
        self.slot.WaypointObjective = obj(4, Class=Record(Name="MissionObjectiveDefinition"))
        self.assertIsNone(self.select(replace(self.point, turnin_actor=9)))
        self.assertIs(self.select(self.point), self.point)

    def test_area_uses_its_own_slots_and_exact_radius(self):
        self.icon.bWaypoint = False
        self.icon.bAreaWaypoint = True
        self.icon.WaypointIndex = 3
        area = Record(WaypointLocation=vector(*self.pos), WaypointRadius=500,
                      WaypointObjective=self.slot.WaypointObjective)
        self.gri.ActiveAreaWaypoints[3] = area
        point = replace(self.point, radius=500)
        self.assertIs(self.select(self.point, point), point)
        self.assertIsNone(self.select(self.point, replace(point, radius=499)))
        area.WaypointRadius = 0
        self.assertIsNone(self.select(self.point))

    def test_station_category_must_match_even_at_same_coordinates(self):
        for name, category in [("FastTravelStation","fast"), ("LevelTravelStation","exit"),
                               ("VehicleSpawnStationTerminal","ride")]:
            with self.subTest(name=name):
                self.station(name)
                point = replace(self.point, category=category)
                self.assertIs(self.select(self.point,point), point)
                self.assertIsNone(self.select(self.point))
        self.station("ResurrectTravelStation")
        self.assertIsNone(mt.capture(self.movie))

    def test_transition_landmarks_need_an_exact_exit(self):
        self.icon.bWaypoint = False
        landmark = obj(8, LandmarkType=1, WorldInfo=self.world, bDeleteMe=False,
                       Location=vector(*self.pos))
        self.icon.Landmark = landmark
        point = replace(self.point, category="exit")
        self.assertIs(self.select(point), point)
        self.assertIsNone(self.select(self.point))
        landmark.LandmarkType = 0
        self.assertIsNone(self.select(point))

    def test_loading_missing_hidden_or_conflicting_cards_are_skipped(self):
        for obj_, changes in [
                (self.movie, dict(CurrentScreen=1, bContextMenuUp=True, bDraggingMouse=True,
                                  bFullyOpened=False)),
                (self.panel, dict(InfoBoxIconIndex=-1, bSizesInitialized=False,
                                  bMapFrameDirty=True, InfoBoxClip=None, MapObjects=[])),
                (self.icon, dict(Player=Record(), Vehicle=Record(), WPRI=Record(), bIsDirty=True,
                                 CustomObjectLoc=vector(1,2,3), bShowInfoBox=False, WaypointIndex=-1,
                                 ClientInteractiveObject=Record(), Landmark=Record())),
                (self.slot, dict(WaypointObjective=None, WaypointLocation=vector(float("nan")))),
                (self.world, dict(CommittedPersistentLevel=None, PreparingLevelNames=["next"]))]:
            for name, value in changes.items():
                with self.subTest(field=name):
                    old = getattr(obj_, name)
                    setattr(obj_, name, value)
                    self.assertIsNone(mt.capture(self.movie))
                    setattr(obj_, name, old)
        self.assertIsNone(mt.capture(None))

    def test_duplicate_unusable_and_empty_views_are_rejected(self):
        self.assertIsNone(self.select())
        self.assertIsNone(mt.match(None, View("OK")))
        self.assertIsNone(mt.match(mt.capture(self.movie), View("stale", points=(self.point,))))
        unavailable = replace(self.point, allowed=False)
        self.assertIsNone(self.select(self.point, unavailable))
        self.assertIsNone(self.select(self.point, replace(self.point, key="other")))
        for point in (unavailable, replace(self.point, landing=()), replace(self.point, key="")):
            self.assertIsNone(self.select(point))

    def test_snapshot_identity_detects_replaced_sources_even_at_same_position(self):
        old = mt.capture(self.movie)
        self.assertEqual(old, mt.capture(self.movie))
        self.world.CommittedPersistentLevel = obj(9)
        current = mt.capture(self.movie)
        self.assertNotEqual(old, current)
        self.slot.WaypointObjective = obj(10, Class=Record(Name="MissionObjectiveDefinition"))
        self.assertNotEqual(current, mt.capture(self.movie))
        self.assertEqual(old.position, self.pos)
        self.assertTrue(all(isinstance(value,int) for value in old.identity))


if __name__ == "__main__":
    unittest.main()
