"""Bounded landing alternatives on synthetic floors. No teleport calls."""
from dataclasses import replace
from types import SimpleNamespace as Obj
import unittest
from unittest.mock import Mock, patch

from test_guest_teleport import Actor, equip_probe, impact, point, tp


class RecoveryOffsets(unittest.TestCase):
    anchor = (1200.,1.,80.)
    size = (80.,40.)

    def setUp(self):
        self.now = 1.
        self.enterContext(patch.object(tp,"monotonic",side_effect=lambda:self.now))
        self.world = Actor("WorldInfo")
        self.pawn = Actor("WillowPlayerPawn",WorldInfo=self.world,Location=Obj(X=200.,Y=1.,Z=80.))
        equip_probe(self.pawn,lambda start:impact(self.world,start,0.))
        self.pawn.FindSpot = Mock(side_effect=lambda extent,p:(self.gap(p)>140.,p))
        self.bodies = self.enterContext(patch.object(tp,"_bodies",return_value=((101,self.anchor),)))

    def gap(self,p):
        return tp.dist((p.X,p.Y),self.anchor[:2])

    def search(self,action,route):
        self.pawn.FindSpot.reset_mock()
        result = tp._recovery_spot(None,self.pawn,route,self.anchor,self.size,action)
        self.assertLessEqual(self.pawn.FindSpot.call_count,9)
        self.assertEqual(tp._xyz(self.pawn.Location),(200.,1.,80.))
        return result

    def route(self,kind,**kwargs):
        return replace(point(1200,kind),position=(1650.,1.,80.),landing=self.anchor,
                       alternate=True,**kwargs)

    def test_occupied_anchor_and_blocked_first_ring_use_only_spare_probes(self):
        for kind in ("side","hidden","exit","fast","ride","echo","objective","back"):
            with self.subTest(kind=kind):
                action = "source" if kind in ("side","hidden") else "alternate"
                route = self.route(kind)
                if kind=="back":
                    action,route = "back",tp.teleport.LocalRoute(())
                spot = self.search(action,route)
                self.assertAlmostEqual(self.gap(spot),162.)
                if kind=="back":
                    self.assertLess(spot.X,self.anchor[0])
                else:
                    self.assertGreater(spot.X,self.anchor[0])
                self.assertEqual(self.pawn.FindSpot.call_count,9)

    def test_respect_real_exit_and_leave_space_for_enemy_carrier(self):
        target = self.route("objective",station_actor=102,station_position=(550.,1.,80.))
        spot = self.search("alternate",target)
        self.assertLess(spot.X,self.anchor[0])
        self.assertLessEqual(tp.dist(tp._xyz(spot),target.station_position),700)
        carrier = self.route("hidden")
        spot = self.search("source",replace(carrier,kind=tp.teleport._CARRIER))
        self.assertLess(spot.X,self.anchor[0])
        self.assertGreaterEqual(tp.dist((spot.X,spot.Y),carrier.position[:2]),350)

    def test_tight_search_radius_can_fit_a_nearer_berth_without_overlap(self):
        self.pawn.FindSpot.side_effect = lambda extent,p:(True,p)
        area = replace(self.route("objective"),position=self.anchor,radius=120)
        spot = self.search("alternate",area)
        self.assertLessEqual(tp.dist(tp._xyz(spot),self.anchor),120.)
        self.assertGreaterEqual(self.gap(spot),116.)
        self.assertIsNone(self.search("alternate",replace(area,radius=110)))

    def test_never_expand_for_steps_stuck_or_unapproved_sources(self):
        self.assertIsNone(self.search("step",self.route("objective",step=True)))
        self.assertIsNone(self.search("stuck",tp.teleport.LocalRoute(())))
        self.assertIsNone(self.search("source",replace(self.route("side"),alternate=False)))
        self.pawn.FindSpot.assert_not_called()

    def test_further_probe_still_requires_clearance_full_support_and_route(self):
        route = self.route("side")
        self.pawn.Weapon.obstacle.return_value = self.world
        self.assertIsNone(self.search("source",route))
        self.pawn.Weapon.obstacle.return_value = None
        barrier = ((1280.,1.,80.),(5.,1000.,100.))
        self.assertIsNone(self.search("source",replace(route,barriers=(barrier,))))
        self.pawn.Weapon.ground.side_effect = lambda start:impact(
            self.world if start.X<1400. else None,start,0.)
        self.assertIsNone(self.search("source",route))

    def test_slow_initial_trace_stops_before_another_native_call(self):
        def delayed(start):
            self.now += .006
            return impact(self.world,start,0.)
        self.pawn.Weapon.ground.side_effect = delayed
        self.assertIsNone(self.search("source",self.route("side")))
        self.pawn.FindSpot.assert_not_called()
        self.pawn.Weapon.ground.assert_called_once()
