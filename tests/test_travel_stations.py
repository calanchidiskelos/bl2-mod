"""Synthetic, read-only station fixtures. No game or save files."""
from collections import Counter
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
from travel_stations import stations


class Fixture:
    def __init__(self):
        self.memory, self.classes, self.ids = {}, {}, {}
        self.next = 0x10000
        self.world = self.obj("WorldInfo")
        self.level = self.obj("Level")
        self.dynamic = self.obj("Level")
        self.stream = self.obj("LevelStreaming")
        self.memory[self.world+0x420] = self.level
        self.memory[self.stream+0x44] = self.dynamic
        self.array(self.world+0x314, (0,self.stream,self.stream))
        self.exit, self.dest, self.walk = self.terminal(False)
        self.fast, _, _ = self.terminal(True)
        self.ride = self.obj("VehicleSpawnStationTerminal", self.dynamic, (5,20,30))
        self.array(self.level+0x3C, (self.exit,0,self.fast,self.exit))
        self.array(self.dynamic+0x3C, (self.ride,self.exit))

    def obj(self, kind, level=None, pos=None, flags=0):
        self.next += 0x1000
        obj = self.next
        self.classes[obj] = kind
        index = len(self.ids)+1
        self.ids[index] = obj
        self.memory[obj+0x20] = index
        if level:
            self.memory.update({obj+0x28:level, obj+0xE0:self.world, obj+0xB8:flags, obj+0x60:pos})
        return obj

    def array(self, address, values):
        ptr = self.obj("Buffer")
        self.memory[address] = (ptr,len(values),len(values))
        self.memory[ptr] = tuple(values)
        return ptr

    def terminal(self, fast):
        kind = "FastTravelStation" if fast else "LevelTravelStation"
        terminal = self.obj(kind, self.level, (1000,2000,300))
        definition = self.obj(kind+"Definition")
        self.memory[terminal+0x424] = definition
        if fast:
            name, address = "Rifugio", definition+0x78
        else:
            target = self.obj(kind+"Definition")
            self.memory[definition+0x78] = target
            name, address = "Città di ghiaccio", target+0x7C
        data = (name+chr(0)).encode("utf-16le")
        buf = self.obj("Buffer")
        self.memory[buf] = data
        self.memory[address] = (buf,len(data)//2,64)
        dest = self.obj("StationTeleporterDestination", self.level, flags=4)
        self.memory[terminal+0x3BC] = dest
        self.memory[dest+0x198] = 1
        car = self.obj("StationTeleporterExitPointVehicle", self.level, (1110,2000,300), 4)
        walk = self.obj("StationTeleporterExitPoint", self.level, (1200,2000,325), 4)
        self.array(dest+0x188, (car,0,walk,0))
        return terminal,dest,walk

    def _uint(self, address):
        return self.memory[address]

    def _unpack(self, fmt, address):
        return self.memory[address]

    def _read(self, address, size):
        return self.memory[address][:size]

    def _object(self, index):
        return self.ids[index]

    def _class(self, obj):
        return self.classes[obj]

    def scan(self):
        return stations(self,self.world,self.level)


class StationsTests(unittest.TestCase):
    def test_only_local_nearby_pedestrian_exit_can_serve_as_vehicle_terminal_fallback(self):
        s = Fixture()
        s.classes[s.exit] = "ResurrectTravelStation"
        s.memory[s.ride+0x60] = (1740,2000,310)
        p = next(p for p in s.scan() if p.category == "ride")
        self.assertEqual(p.landing,(1200,2000,325))
        s.memory[s.ride+0x60] = (3300,2000,310)
        self.assertFalse(next(p for p in s.scan() if p.category == "ride").landing)
        s.memory[s.ride+0x60] = (1740,2000,310)
        s.memory[s.exit+0xB8] = 4
        self.assertFalse(next(p for p in s.scan() if p.category == "ride").landing)

    def test_persistent_and_streamed_with_pedestrian_landing(self):
        s = Fixture()
        points = s.scan()
        self.assertEqual([p.category for p in points], ["exit","fast","ride"])
        self.assertEqual([p.label for p in points], ["Città di ghiaccio","Rifugio","Catch-A-Ride"])
        self.assertEqual(points[0].landing, (1200,2000,325))
        self.assertEqual(points[1].landing, points[0].landing)
        self.assertEqual(points[2].landing, ())
        s.memory[s.stream+0x44] = 0
        self.assertEqual(s.scan(),points[:2])

    def test_counts_labels_and_order_stable_across_array_reordering(self):
        s = Fixture()
        exits = [s.terminal(False)[0] for _ in range(5)]
        rides = [s.obj("VehicleSpawnStationTerminal",s.dynamic,(i,5,10)) for i in range(7)]
        s.array(s.level+0x3C,exits+[s.fast])
        s.array(s.dynamic+0x3C,rides)
        points = s.scan()
        self.assertEqual(Counter(p.category for p in points),{"exit":5,"ride":7,"fast":1})
        self.assertEqual(len({p.label for p in points}),13)
        self.assertEqual(len({p.key for p in points}),13)
        s.array(s.level+0x3C,[s.fast]+exits[::-1])
        s.array(s.dynamic+0x3C,rides[::-1])
        self.assertEqual(points,s.scan())

    def test_invalid_terminal_never_discards_other_stations(self):
        for field,value in ((0x28,42),(0xE0,5),(0xB8,4),(0xB8,16),(0x20,1),(0x424,0),
                            (0x60,(0,0,0)),(0x60,(10,float("nan"),10))):
            with self.subTest(field=field,value=value):
                s = Fixture()
                s.memory[s.exit+field] = value
                self.assertEqual([p.category for p in s.scan()],["fast","ride"])

    def test_no_vehicle_fallback_or_height_adjustment(self):
        for field,value in ((0x28,9),(0xE0,0),(0xB8,0x14),(0x20,99),
                            (0x60,(1099,2000,300)),(0x60,(1701,2000,300)),(0x60,(1100,2000,601))):
            with self.subTest(field=field,value=value):
                s = Fixture()
                s.memory[s.walk+field] = value
                self.assertEqual(s.scan()[0].landing,())
        s = Fixture()
        s.memory[s.dest+0x198] = 0
        self.assertEqual(s.scan()[0].landing,())
        s.memory[s.dest+0x198] = 1
        s.memory[s.walk+0x60] = (1100,2000,300)
        self.assertEqual(s.scan()[0].landing,(1100,2000,300))

    def test_read_errors_preserve_unaffected_points_and_bound_arrays(self):
        s = Fixture()
        del s.memory[s.exit+0x3BC]
        self.assertEqual(s.scan()[0].landing,())
        del s.classes[s.fast]
        self.assertEqual([p.category for p in s.scan()],["exit","ride"])
        s.memory[s.dynamic+0x3C] = (0x10,0xFFFF_FFFF,0xFFFF_FFFF)
        self.assertEqual([p.category for p in s.scan()],["exit"])
        s.memory[s.world+0x420] = s.dynamic
        self.assertEqual(s.scan(),())

    def test_map_change_during_read_rejects_stale_stations(self):
        s = Fixture()
        read = s._uint
        def changing(address):
            if address == s.ride+0xE0:
                s.memory[s.world+0x420] = s.dynamic
            return read(address)
        s._uint = changing
        self.assertEqual(s.scan(),())
