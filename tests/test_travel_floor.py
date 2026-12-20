"""Read-only static BL2 mesh fixtures. No process access, files or teleport."""
from math import hypot
from pathlib import Path
import struct
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
from deathtrap import PatchError
import travel_floor as floor


WORLD, LEVEL, MESH = 0x10000, 0x11000, 0x12000
VERTICES, FACES, SIZES = 0x15000, 0x16000, 0x17000
NONE = 65535
FIRST = (0, 1, 2, 1, NONE, NONE, NONE)
SECOND = (1, 3, 2, NONE, NONE, 0, NONE)
UPRIGHT = (1., 0., 0., 0., 0., 1., 0., 0., 0., 0., 1., 0., 0., 0., 0., 1.)
POINTS = ((0., 0., 50.), (300., 0., 50.), (0., 400., 50.), (300., 400., 50.))
START, END = (100., 100., 140.), (200., 300., 140.)
LEFT, RIGHT = (0., 100., 140.), (300., 300., 140.)


class Mesh:
    def __init__(self):
        self.memory = bytearray(0x19000)
        self.objects, self.classes, self.reads = {}, {}, []
        self.set(WORLD + 0x3C4, "I", MESH)
        self.mesh(MESH, 21)
        self.set(MESH+0x1AC, "III", VERTICES, 4, 4)
        self.set(MESH+0x1B8, "III", FACES, 2, 2)
        self.set(MESH+0x1D0, "III", SIZES, 1, 1)
        self.set(SIZES, "ff8xI", 40., 175., 0)
        for i, vertex in enumerate(POINTS):
            self.set(VERTICES+12*i, "fff", *vertex)
        self.set(FACES, "7H", *FIRST)
        self.set(FACES+14, "7H", *SECOND)

    def mesh(self, address, index):
        self.objects[index] = address
        self.classes[address] = "GBXNavMesh"
        self.set(address+0x20, "I", index)
        self.set(address+0x28, "I", LEVEL)
        self.set(address+0xE0, "I", WORLD)
        self.set(address+0x188, "I", 4)
        self.set(address+0x18C, "4I", 17, 99, 12, 16)
        self.set(address+0x230, "16f", *UPRIGHT)

    def set(self, address, fmt, *values):
        struct.pack_into("<"+fmt, self.memory, address, *values)

    def _object(self, index):
        return self.objects.get(index, 0)

    def _class(self, obj):
        return self.classes.get(obj)

    def _unpack(self, fmt, address):
        return struct.unpack_from("<"+fmt, self.memory, address)

    def _uint(self, address):
        return self._unpack("I", address)[0]

    def _read(self, address, size):
        self.reads.append((address,size))
        assert 0x10000 <= address < address+size <= len(self.memory)
        return bytes(self.memory[address:address+size])


def arrivals(mesh, targets=((LEFT, 150.), (RIGHT, 150.)), height=75., radius=30.):
    return floor.arrivals(mesh, WORLD, LEVEL, height, radius, targets)


class SnapshotTests(unittest.TestCase):
    def test_packed_faces_and_independent_results_for_two_markers(self):
        m = Mesh()
        before = bytes(m.memory)
        self.assertEqual(floor._FACE.size, 14)
        self.assertEqual(arrivals(m), [START, END])
        self.assertIn((FACES, 28), m.reads)
        self.assertIn((VERTICES, 48), m.reads)
        self.assertEqual(m.memory, before)

    def test_missing_dynamic_foreign_level_or_transformed_mesh(self):
        for address, fmt, value in ((WORLD+0x3C4,"I",0), (MESH+0x1F4,"I",1),
                                    (MESH+0x28,"I",LEVEL+4), (MESH+0x188,"I",3),
                                    (MESH+0x230,"f",0.9), (MESH+0x260,"f",100.)):
            with self.subTest(address=address):
                m = Mesh()
                m.set(address,fmt,value)
                self.assertEqual(arrivals(m), [(), ()])
                self.assertFalse(m.reads)

    def test_skip_dynamic_node_at_head(self):
        m, first = Mesh(), 0x13000
        m.mesh(first, 22)
        m.set(WORLD+0x3C4,"I",first)
        m.set(first+0x1F4,"I",1)
        m.set(first+0x2C8,"I",MESH)
        self.assertEqual(arrivals(m), [START, END])

    def test_cycle_stale_indices_deleted_or_wrong_actor(self):
        for case in ("cycle", "identity", "deleted", "world", "class", "guid"):
            m = Mesh()
            if case == "cycle":
                m.set(MESH+0x1F4,"I",1)
                m.set(MESH+0x2C8,"I",MESH)
            elif case == "identity":
                m.objects[21] = MESH+4
            elif case == "deleted":
                m.set(MESH+0xB8,"I",0x10)
            elif case == "world":
                m.set(MESH+0xE0,"I",WORLD+4)
            elif case == "class":
                m.classes[MESH] = "Unknown"
            else:
                m.set(MESH+0x18C,"4I",0,0,0,0)
            with self.subTest(case=case), self.assertRaises(PatchError):
                arrivals(m)

    def test_out_of_bounds_counts_and_alignment_rejected_before_data_reads(self):
        for field, pointer, count, cap in (
                (0x1AC, 0, 4, 4), (0x1AC,VERTICES+2,4,4), (0x1AC,VERTICES,2,4),
                (0x1AC,VERTICES,4,65536), (0x1B8,FACES,1,1), (0x1B8,FACES,3,2),
                (0x1B8,FACES,2,65536), (0x1D0,SIZES,0,1), (0x1D0,SIZES,1,17)):
            m = Mesh()
            m.set(MESH+field, "III", pointer, count, cap)
            with self.subTest(args=(field,pointer,count,cap)), self.assertRaises(PatchError):
                arrivals(m)
            self.assertFalse(m.reads)

    def test_invalid_clearance_descriptors_and_nonmonotonic_runs(self):
        for r, h, first in ((0.,170.,0), (513.,170.,0), (40.,float("nan"),0),
                            (40.,1025.,0), (40.,0.,0), (40.,175.,1), (40.,175.,2)):
            m = Mesh()
            m.set(SIZES,"ff8xI",r,h,first)
            with self.subTest(args=(r,h,first)), self.assertRaises(PatchError):
                arrivals(m)
        m = Mesh()
        m.set(MESH+0x1D0,"III",SIZES,3,3)
        m.set(SIZES+20,"ff8xI",50.,200.,1)
        m.set(SIZES+40,"ff8xI",60.,230.,0)
        with self.assertRaises(PatchError):
            arrivals(m)

    def test_mesh_replaced_or_resized_during_read_is_rejected(self):
        for address, value in ((MESH+0x18C, 77), (MESH+0x1AC, VERTICES+32),
                               (MESH+0x1B8, FACES+16), (WORLD+0x3C4, 0)):
            m = Mesh()
            read = m._read

            def mutate(addr, size):
                data = read(addr,size)
                if addr == FACES:
                    m.set(address, "I", value)
                return data

            with self.subTest(address=address), patch.object(m,"_read",side_effect=mutate), \
                    self.assertRaises(PatchError):
                arrivals(m)


class OfferPointTests(unittest.TestCase):
    def setUp(self):
        self.mesh = Mesh()
        self.mesh.set(SIZES,"ff8xI",22.,220.,0)
        self.goal = (-16.,100.,170.)

    def points(self, height=80., radius=42.):
        data = floor._snapshot(self.mesh,WORLD,LEVEL)
        return list(floor.offer_points(data,height,radius,self.goal))

    def test_move_out_from_116_to_at_least_126_on_same_sloped_face(self):
        for i,(x,y,z) in enumerate(POINTS):
            self.mesh.set(VERTICES+12*i,"fff",x,y,z+x/4)
        data = floor._snapshot(self.mesh,WORLD,LEVEL)
        centers = list(floor._candidates(data,80.,42.,inset=True))
        self.assertEqual(centers,[(100.,100.,170.),(200.,300.,195.)])
        points = self.points()
        self.assertTrue(points)
        for x,y,z in points:
            self.assertGreater(x,100.)
            self.assertGreaterEqual(hypot(x+16.,y-100.),126.)
            self.assertAlmostEqual(z,145.+x/4)
            # The smaller agent layer adds another 20 units to the inset.
            self.assertGreaterEqual(min(x,y,(1200.-4*x-3*y)/5),42.+4+20)
        self.assertEqual(list(floor._candidates(data,80.,42.,inset=True)),centers)

    def test_no_room_beyond_center_with_extra_clearance(self):
        for i,(x,y,z) in enumerate(POINTS):
            self.mesh.set(VERTICES+12*i,"fff",x*.67,y*.67,z)
        self.goal = (-49.,67.,145.)
        self.assertEqual(self.points(),[])
        self.mesh.set(SIZES,"ff8xI",42.,220.,0)
        self.assertTrue(self.points())

    def test_skip_distant_centers_and_handle_goal_on_center(self):
        self.goal = (-26.,100.,145.)
        self.assertEqual(self.points(),[])
        self.goal = (100.,100.,145.)
        self.assertTrue(self.points(radius=30.))

    def test_require_connected_face_headroom_and_supported_size(self):
        for address,fmt,value in ((FACES+24,"H",NONE),(FACES+12,"H",1),
                                  (SIZES,"f",20.),(SIZES+4,"f",199.)):
            self.mesh = Mesh()
            self.mesh.set(SIZES,"ff8xI",22.,220.,0)
            self.mesh.set(address,fmt,value)
            with self.subTest(address=address):
                self.assertEqual(self.points(),[])
        for height,radius in ((34.,42.),(80.,71.)):
            with self.subTest(height=height,radius=radius), self.assertRaises(PatchError):
                self.points(height,radius)


class GeometryTests(unittest.TestCase):
    def test_sanctuary_small_agent_layer_needs_extra_headroom_and_clearance(self):
        m = Mesh()
        m.set(SIZES,"ff8xI",22.,220.,0)
        def extra():
            return floor.arrivals(m,WORLD,LEVEL,80.,42.,[((-80.,100.,145.),800.)],inset=True)
        self.assertEqual(extra(),[(100.,100.,145.)])
        m.set(SIZES,"ff8xI",22.,199.,0)
        self.assertEqual(extra(),[()])
        m.set(SIZES,"ff8xI",22.,220.,0)
        for i,(x,y,z) in enumerate(POINTS):
            m.set(VERTICES+12*i,"fff",x*.64,y*.64,z)
        self.assertEqual(extra(),[()])

    def test_incenter_interpolates_real_height(self):
        # A 3-4-5 triangle has an inradius one unit per five of its hypotenuse.
        self.assertEqual(floor._ground(*POINTS[:3],100.),(100.,100.,50.))
        self.assertEqual(floor._ground(*POINTS[:3],100.01),())
        self.assertEqual(floor._ground((0.,0.,50.), (300.,0.,200.), (0.,400.,50.), 30.),
                         (100.,100.,100.))

    def test_reject_reversed_winding_degenerate_steep_and_oversized_faces(self):
        a,b,c = POINTS[:3]
        for triangle in ((a,c,b), (a,a,c), (a,b,(150.,0.,50.)),
                         (a,(300.,0.,201.),c), (a,b,(0.,400.,-151.)), (a,(1600.,0.,50.),c)):
            with self.subTest(triangle=triangle):
                self.assertEqual(floor._ground(*triangle,30.), ())

    def test_reject_unconnected_special_and_invalid_neighbor_indices(self):
        for second in ((1,3,2,NONE,NONE,NONE,NONE), (1,3,2,NONE,NONE,1,NONE),
                       (1,3,2,NONE,NONE,0,7), (0,1,2,NONE,NONE,0,NONE),
                       (1,NONE,2,NONE,NONE,0,NONE), (1,2,2,NONE,NONE,0,NONE)):
            m = Mesh()
            m.set(FACES+14, "7H", *second)
            with self.subTest(neighbor=second):
                self.assertEqual(arrivals(m), [(), ()])
        for bad in (0, 2, NONE):
            m = Mesh()
            m.set(FACES+6,"H",bad)
            with self.subTest(link=bad):
                self.assertEqual(arrivals(m), [(), ()])

    def test_nonfinite_or_out_of_world_vertex_excludes_both_faces(self):
        for value in (float("nan"), float("inf"), -float("inf"), 1_000_000., -1_000_000.):
            m = Mesh()
            m.set(VERTICES+12,"f",value)
            with self.subTest(value=value):
                self.assertEqual(arrivals(m), [(), ()])

    def test_clearance_per_run_and_pawn_limits(self):
        for h, r in ((34.,30.), (141.,30.), (75.,19.), (75.,71.), (float("nan"),30.)):
            with self.subTest(height=h,radius=r), self.assertRaises(PatchError):
                arrivals(Mesh(),height=h,radius=r)
        m = Mesh()
        m.set(MESH+0x1D0,"III",SIZES,2,2)
        m.set(SIZES+20, "ff8xI", 30.,165.,1)
        m.set(SIZES, "ff8xI",29.,165.,0)
        self.assertEqual(arrivals(m), [(), END])
        m.set(SIZES, "ff8xI",30.,164.,0)
        self.assertEqual(arrivals(m), [(), END])
        m.set(SIZES, "ff8xI",30.,165.,0)
        self.assertEqual(arrivals(m), [START, END])

    def test_four_unit_horizontal_safety_margin(self):
        m = Mesh()
        for i, (x, y, z) in enumerate(POINTS):
            m.set(VERTICES+12*i,"fff",x*.3,y*.3,z)
        # Both triangles have inradius 30. A radius-26 pawn just fits, and a
        # radius-27 pawn would still reach the marker but lacks clearance.
        goals = [((-60.,30.,140.), 95.)]
        self.assertEqual(arrivals(m,goals,radius=26.),[(30.,30.,140.)])
        self.assertEqual(arrivals(m,goals,radius=27.),[()])

    def test_marker_exclusion_distance_cap_and_vertical_bounds(self):
        goals = [((11.,100.,140.),100), ((10.,100.,140.),90), (LEFT,99),
                 ((0.,100.,441.),400), ((-1501.,100.,140.),9999), ((-1500.,100.,140.),1600)]
        self.assertEqual(arrivals(Mesh(),goals), [(),START,(),(),(),START])

    def test_penalize_vertical_separation_and_keep_targets_independent(self):
        # The second point is closer in 3D but on a different floor.
        choices = [(230.,0.,100.), (110.,0.,200.)]
        goals = [((0.,0.,100.),300), ((0.,0.,200.),300), ((0.,0.,100.),50)]
        with patch.object(floor, "_candidates", return_value=choices):
            self.assertEqual(arrivals(Mesh(),goals), [choices[0],choices[1],()])
