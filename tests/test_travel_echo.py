"""Synthetic ECHO pickups and changing UE3 object slots. No live session."""
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
import travel_echo as echo
from travel_stations import Station


class Fixture:
    pid, base = 41, 0x400000
    address = 0x90000

    def __init__(self):
        self.memory, self.classes, self.objects, self.names = {}, {}, {}, {}
        self.owner = self.obj("World")
        loader = self.obj("Level",self.owner)
        self.world = self.obj("WorldInfo",loader)
        self.level = self.obj("Level")
        self.memory[self.world+0x420] = self.level
        self.globals = self.obj("WillowGlobals",self.owner)
        self.names[self.globals] = "Loader.TheWorld.WillowGlobals"
        self.lost = self.definition("GD_LevelEchoChallenges","ID_LevelEchoChallenge")
        self.news = self.definition("GD_Z3_ThisJustInData","ID_NewsECHO")
        self.pickup = self.add(self.lost,(200.,5.,8.))
        self.array(self.pickup)

    def obj(self, kind, outer=0):
        i = len(self.objects)+1
        obj = 0x10000+0x1000*i
        self.objects[i], self.classes[obj] = obj,kind
        self.memory.update({obj+0x20:i, obj+0x28:outer})
        return obj

    def definition(self, package, name):
        root = self.obj("Package")
        group = self.obj("Package",root)
        item = self.obj("UsableItemDefinition",group)
        self.names.update({root:package,group:"ItemDefs",item:name})
        return item

    def add(self, item, pos):
        usable, pickup = self.obj("WillowUsableItem"),self.obj("WillowPickup")
        self.memory.update({pickup+0xE0:self.world, pickup+0x60:pos, pickup+0x224:0x11F,
                            pickup+0x18C:usable, usable+0xE0:self.world, usable+0x8A8:item})
        return pickup

    def array(self, *pickups):
        self.memory[self.globals+0x184] = (self.address,len(pickups),len(pickups)+3)
        self.memory[self.address] = pickups

    def _uint(self, address):
        return self.memory.get(address,0)

    def _unpack(self, fmt, address):
        return self.memory[address]

    def _object(self, index):
        return self.objects[index]

    def _class(self, obj):
        return self.classes[obj]

    def _name(self, obj):
        return self.names[obj]

    def _path(self, obj):
        return self.names[obj]

    def scan(self):
        return echo.recordings(self,self.world,self.level)


class RecordingTests(unittest.TestCase):
    def setUp(self):
        s = self.s = Fixture()
        self.enterContext(patch.object(echo,"_cached",None))
        self.instances = self.enterContext(patch.object(echo.bl2_objects,"instances",return_value=[s.globals]))

    def test_four_lost_and_distinct_news_stable_after_reorder(self):
        s = self.s
        pickups = [s.pickup]+[s.add(s.lost,(x,5.,8.)) for x in (100.,400.,300.)]
        news = s.add(s.news,(30.,6.,8.))
        s.array(*pickups,news,0,s.pickup)
        first = s.scan()
        self.assertEqual([p.label for p in first],
                         [f"ECHO perduta · {i}" for i in range(1,5)]+["ECHO · Notiziario"])
        self.assertTrue(all(isinstance(p,Station) and p.category == "echo" and not p.landing for p in first))
        self.assertEqual(len({p.key for p in first}),5)
        self.assertEqual(first[0].position,(100.,5.,8.))
        s.array(news,*reversed(pickups))
        self.assertEqual(s.scan(),first)
        self.instances.assert_called_once_with(s,"WillowGlobals")
        s.array(news)
        self.assertEqual(s.scan(),first[-1:])

    def test_only_exact_item_paths_and_collectible_pickups(self):
        s = self.s
        other = s.definition("GD_Mission","ID_LevelEchoChallenge")
        hidden = s.add(s.news,(500.,50.,50.))
        s.memory[hidden+0xB8] = 4
        s.array(s.pickup,s.add(other,(600.,50.,50.)),hidden)
        self.assertEqual([p.label for p in s.scan()],["ECHO perduta · 1"])
        usable = s.memory[s.pickup+0x18C]
        for address, value in ((s.pickup+0xB8,4),(s.pickup+0xB8,16),(s.pickup+0x224,0x11E),
                               (s.pickup+0xE0,5),(usable+0xE0,5),(s.pickup+0x20,1),
                               (s.lost+0x30,1),(s.pickup+0x60,(0,0,0)),
                               (s.pickup+0x60,(1,1,float("nan")))):
            with self.subTest(address=address,value=value), patch.dict(s.memory,{address:value}):
                self.assertEqual(s.scan(),())
        for obj in (s.pickup,usable,s.lost):
            with self.subTest(obj=obj), patch.dict(s.classes,{obj:"Other"}):
                self.assertEqual(s.scan(),())

    def test_cached_globals_are_checked_and_scoped_to_process(self):
        s = self.s
        self.assertTrue(s.scan())
        s.pid += 1
        self.assertTrue(s.scan())
        self.assertEqual(self.instances.call_count,2)
        i = s.memory[s.globals+0x20]
        for container,key,bad in ((s.objects,i,s.level),(s.memory,s.globals+0x28,s.level),
                                  (s.names,s.globals,"Other.TheWorld.WillowGlobals"),
                                  (s.classes,s.globals,"Other")):
            with self.subTest(key=key):
                self.assertTrue(s.scan())
                with patch.dict(container,{key:bad}):
                    self.assertEqual(s.scan(),())

    def test_inconsistent_array_or_level_during_read_is_discarded(self):
        s = self.s
        header = s.globals+0x184
        for address, value in ((header,(s.address,1,7)),(s.address,(0,)),(s.world+0x420,0),
                               (s.world+0x418,17),(s.globals+0x28,42),
                               (s.pickup+0xB8,4),(s.pickup+0x224,0x11E)):
            with self.subTest(address=address), patch.dict(s.memory):
                read = s._unpack
                def mutate(fmt, ptr):
                    if ptr == s.pickup+0x60:
                        s.memory[address] = value
                    return read(fmt,ptr)
                with patch.object(s,"_unpack",side_effect=mutate):
                    self.assertEqual(s.scan(),())

    def test_bounded_arrays_and_read_errors_return_no_points(self):
        s = self.s
        for header in ((0,1,1),(s.address,0,1),(s.address,2,1),(s.address,1,0xFFFFFFFF)):
            with self.subTest(header=header), patch.dict(s.memory,{s.globals+0x184:header}):
                self.assertEqual(s.scan(),())
        with patch.object(s,"_unpack",side_effect=OSError):
            self.assertEqual(s.scan(),())
        with patch.dict(s.memory,{s.world+0x420:s.world}):
            self.assertEqual(s.scan(),())
