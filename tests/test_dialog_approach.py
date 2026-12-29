"""Static guest walking approaches, without the game or any actor writes."""
from math import dist
import unittest
from unittest.mock import patch

from test_travel_floor import Mesh, WORLD, LEVEL, MESH, VERTICES, FACES, SIZES, POINTS, PatchError, floor


def route(center=(1000.,0.,300.),extent=(200.,400.,250.),origin=(-2000.,0.,300.),
          goal=(950.,0.,300.),others=()):
    return center,extent,origin,goal,((center,extent),*others)


class GuestApproachTests(unittest.TestCase):
    spot = (500.,0.,300.)

    def scan(self,mesh,*targets):
        return floor.guest_approaches(mesh,WORLD,LEVEL,80.,42.,targets)

    def check(self,target,candidate):
        with patch.object(floor,"_candidates",return_value=[candidate]):
            return self.scan(Mesh(),target)[0]

    def test_claptrap_two_origins_one_pass_using_the_actual_short_walk(self):
        center,extent = (79981.,-34116.,2344.),(1943.,1943.,422.)
        second = ((81399.,-40712.,1666.),(915.,915.,675.))
        goal = (79040.,-34520.,2358.)
        landing = (77777.,-35119.,2640.)
        origins = ((31499.,-13117.,3187.),(51916.,-35452.,932.))
        targets = [route(center,extent,o,goal,(second,)) for o in origins]
        # Rotate the packed synthetic navmesh so its first incenter is this landing.
        mesh = Mesh()
        mesh.set(SIZES,"ff8xI",45.,210.,0)
        for i,(x,y,_) in enumerate(POINTS):
            mesh.set(VERTICES+12*i,"fff",landing[0]+100-x,landing[1]+100-y,landing[2]-95)
        before = bytes(mesh.memory)
        self.assertGreater(dist(landing,floor._entry(center,extent,origins[0],goal)),1000.)
        self.assertAlmostEqual(dist(landing,floor._entry(center,extent,landing,goal)),295.,delta=1.)
        self.assertAlmostEqual(dist(landing,goal),1427.,delta=1.)
        self.assertEqual(self.scan(mesh,*targets),[landing,landing])
        self.assertEqual(mesh.reads.count((FACES,28)),1)
        self.assertEqual(bytes(mesh.memory),before)

    def test_swept_cylinder_rejects_side_contact_vertical_crossing_and_blocked_walk(self):
        for origin,other in (
            ((-2000.,0.,300.),((0.,62.,300.),(10.,20.,10.))),
            ((-2000.,0.,300.),((0.,0.,390.),(10.,20.,10.))),
            # At the first XY intersection the player is still above the box.
            ((-2000.,0.,900.),((-300.,0.,500.),(500.,40.,10.))),
            ((-2000.,0.,300.),((650.,0.,300.),(18.,20.,10.))),
        ):
            with self.subTest(origin=origin,other=other):
                self.assertFalse(self.check(route(origin=origin,others=(other,)),self.spot))
        self.assertEqual(self.check(route(others=(((0.,0.,391.),(10.,20.,10.)),)),self.spot),self.spot)
        self.assertTrue(floor._touches((0.,0.,0.),(0.,0.,1000.),(0.,0.,400.),(80.,80.,80.)))

    def test_stay_before_event_on_player_side_with_clearance_and_walk_limit(self):
        target = route()
        for candidate in ((728.,0.,300.),(150.,0.,300.),(500.,0.,470.)):
            self.assertEqual(self.check(target,candidate),candidate)
        for candidate in ((729.,0.,300.),(149.,0.,300.),(500.,0.,471.),(500.,0.,float("nan")),
                          (950.,600.,300.),(1350.,0.,300.),(900.,0.,300.)):
            with self.subTest(candidate=candidate):
                self.assertFalse(self.check(target,candidate))
        self.assertFalse(self.check(route(origin=(150.,0.,300.)),self.spot))
        self.assertEqual(self.check(route(origin=(149.,0.,300.)),self.spot),self.spot)

    def test_blocked_nearer_face_does_not_hide_a_safe_candidate_in_the_same_sector(self):
        target = route(others=(((700.,0.,300.),(10.,10.,10.)),))
        blocked,clear = (650.,0.,300.),(500.,250.,300.)
        self.assertFalse(self.check(target,blocked))
        with patch.object(floor,"_candidates",return_value=[blocked,clear]):
            self.assertEqual(self.scan(Mesh(),target),[clear])

    def test_marker_must_be_close_in_height_and_range_even_in_a_huge_volume(self):
        wide = route(center=(2800.,0.,300.),extent=(2000.,400.,800.),goal=(3000.,0.,300.))
        self.assertFalse(self.check(wide,self.spot))
        high = route(extent=(200.,400.,800.),goal=(950.,0.,100.))
        self.assertFalse(self.check(high,(500.,0.,401.)))
        self.assertTrue(self.check(high,(500.,0.,400.)))

    def test_distant_event_only_allows_the_aligned_walking_step_before_the_volume(self):
        distant = route(goal=(4800.,0.,300.))
        self.assertEqual(self.check(distant,self.spot),self.spot)
        for candidate in ((500.,301.,300.),(149.,0.,300.),(1500.,0.,300.)):
            self.assertFalse(self.check(distant,candidate))
        # The second volume is crossed before the intended trigger and cannot be skipped.
        blocked = route(goal=(4800.,0.,300.),others=(((0.,0.,300.),(200.,200.,200.)),))
        self.assertFalse(self.check(blocked,self.spot))

    def test_invalid_or_unbounded_input_does_not_start_a_mesh_scan(self):
        mesh = Mesh()
        target = route()
        bad = [(*target[:4],()),(*target[:4],target[4]*65),
               route(origin=(950.,0.,300.)),route(goal=(600.,0.,300.)),
               route(goal=(float("nan"),0.,300.)),route(extent=(200.,400.,4097.)),
               route(others=(((0.,1.,1.),(0.,1.,1.)),))]
        self.assertEqual(self.scan(mesh,*bad),[()]*len(bad))
        with self.assertRaises(PatchError):
            self.scan(mesh,*([target]*33))
        self.assertFalse(mesh.reads)

    def test_recheck_mesh_after_accepting_first_candidate(self):
        mesh = Mesh()
        def candidates(*args):
            yield self.spot
            mesh.set(MESH+0x18C,"I",77)
        with patch.object(floor,"_candidates",side_effect=candidates),self.assertRaises(PatchError):
            self.scan(mesh,route())
