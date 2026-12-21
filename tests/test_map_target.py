"""Synthetic UE3 info cards and real teleport records, no game or SDK."""
from dataclasses import replace
from pathlib import Path
import sys
from types import SimpleNamespace as Record
import unittest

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
