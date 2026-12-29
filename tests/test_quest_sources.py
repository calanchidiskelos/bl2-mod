"""Synthetic travel-only mission sources. No input, SDK or live process."""
import unittest
from unittest.mock import patch

from test_mission_map import MapFixture, mm
from travel_stations import Station


class Sources(MapFixture):
    pid, base = 41, 0x400000
    floor, drop = 0x47000, (118.,238.,16.)

    def __init__(self):
        super().__init__()
        self.globals = self.obj("WillowGlobals")
        self.loader = self.obj("Level")
        self.owner = self.obj("World")
        self.usable = self.obj("WillowMissionItem")
        self.pickup = self.obj("WillowPickup")
        self.item = self.obj("MissionItemDefinition","ID_MO_HandsomeJackHere_MissionGiver")
        self.put(self.world+0x28,"I",self.loader)
        self.put(self.loader+0x28,"I",self.owner)
        self.put(self.globals+0x28,"I",self.owner)
        self.put(self.globals+0x184,"III",self.floor,1,3)
        self.put(self.floor,"I",self.pickup)
        self.put(self.pickup+0x60,"fff",*self.drop)
        self.put(self.pickup+0xE0,"I",self.world)
        self.put(self.pickup+0x224,"I",0xC1)
        self.put(self.pickup+0x18C,"I",self.usable)
        self.put(self.usable+0xE0,"I",self.world)
        self.put(self.usable+0x8A8,"I",self.item)
        self.put(self.item+0x248,"I",0xC)
        self.put(self.item+0x250,"I",self.other)

    def _path(self, obj):
        return "Loader.TheWorld.WillowGlobals" if obj==self.globals else super()._path(obj)

    def destinations(self):
        return mm.travel_sources(self,self.actor)


class QuestSources(unittest.TestCase):
    def setUp(self):
        self.s = Sources()
        echo = mm.travel_echo
        self.enterContext(patch.object(echo,"_cached",None))
        self.instances = self.enterContext(patch.object(echo.bl2_objects,"instances",
                                                         return_value=(self.s.globals,)))

    def test_visible_and_dropped_sources_are_separate_from_acceptance(self):
        s = self.s
        before = bytes(s.memory)
        side,hidden = s.destinations()
        self.assertEqual(side,Station(side.key,s.position,"Una città sul ghiaccio","side",()))
        self.assertEqual(hidden,Station(hidden.key,s.drop,"Seconda opportunità","hidden",()))
        self.assertNotEqual(side.key,hidden.key)
        self.assertEqual([m.mission for m in s.scan()],[s.side])
        self.assertEqual(s.destinations(),(side,hidden))
        self.instances.assert_called_once_with(s,"WillowGlobals")
        self.assertEqual(before,s.memory)

    def test_non_board_requires_real_offer_but_cannot_be_auto_accepted(self):
        s = self.s
        s.names[s.io] = "IO_WantedPoster"
        s.icon(4,s.board,s.other,3,(85.,17.,9.))
        self.assertEqual([row.category for row in s.destinations()],["side","side"])
        self.assertEqual([m.source for m in s.scan()],[s.source])
        s.put(s.directives+0x104,"I",0)
        self.assertEqual([row.category for row in s.destinations()],["side","hidden"])
        s.put(s.directives+0x104,"I",1)
        s.put(s.registration+12,"I",0)
        self.assertEqual([row.category for row in s.destinations()],["side","hidden"])

    def test_pickup_needs_no_icon_and_repeated_array_entries_are_not_repeated_destinations(self):
        s = self.s
        s.icon(0,0,0)
        s.put(s.globals+0x184,"III",s.floor,3,3)
        s.put(s.floor,"III",s.pickup,0,s.pickup)
        hidden, = s.destinations()
        self.assertEqual(hidden.category,"hidden")
        self.assertFalse(s.scan())
        s.put(s.floor,"III",0,0,0)
        self.assertFalse(s.destinations())

    def test_exclude_non_directors_objective_updates_and_foreign_or_hidden_items(self):
        s = self.s
        side = s.destinations()[0]
        for field,values in ((s.pickup+0x224,(0,1,0x41,0x81,0xC0)),(s.pickup+0xB8,(4,16)),
                             (s.pickup+0xE0,(0,s.owner)),(s.pickup+0x18C,(0,s.source)),
                             (s.usable+0xE0,(0,s.owner)),(s.usable+0xB8,(16,)),
                             (s.usable+0x8A8,(0,s.pickup)),(s.item+0x248,(0,2,4,10,14)),
                             (s.item+0x250,(0,s.plot,s.pickup)),(s.other+0xA4,(1,4,0x20)),
                             (s.globals+0x28,(0,s.world)),(s.globals+0x18C,(0,4097))):
            old = s._uint(field)
            for value in values:
                with self.subTest(field=field,value=value):
                    s.put(field,"I",value)
                    self.assertEqual(s.destinations(),(side,))
            s.put(field,"I",old)
        for pos in ((0.,0.,0.),(500.,float("nan"),0.),(1e6,23.,0.)):
            s.put(s.pickup+0x60,"fff",*pos)
            self.assertEqual(s.destinations(),(side,))

    def test_orphaned_recycled_or_wrong_class_objects_are_skipped(self):
        s = self.s
        side = s.destinations()[0]
        for obj in (s.globals,s.pickup,s.usable,s.item,s.other):
            with self.subTest(obj=obj),patch.dict(s.objects,{s._uint(obj+0x20):s.side}):
                self.assertEqual(s.destinations(),(side,))
            with self.subTest(obj=obj),patch.dict(s.classes,{obj:"WillowUsableItem"}):
                self.assertEqual(s.destinations(),(side,))

    def test_journal_filters_and_mission_blocks_apply_to_both_sources(self):
        s = self.s
        for status,flags in ((0,0),(0,3),(1,1),(2,1),(3,1),(4,1)):
            s.journal((s.side,status,flags),(s.other,status,flags))
            self.assertFalse(s.destinations())
        s.journal((s.side,0,1),(s.other,0,1))
        s.put(s.tracker+0x320,"III",s.blocked,2,2)
        s.put(s.blocked,"I12xI12x",s.side,s.other)
        self.assertFalse(s.destinations())
        s.put(s.tracker+0x320,"III",0,0,0)
        s.put(s.tracker+0x32C,"I",s.plot)
        self.assertFalse(s.destinations())

    def test_recheck_before_returning_a_drop_or_a_stale_position(self):
        s = self.s
        s.icon(0,0,0)
        self.assertEqual(s.destinations()[0].category,"hidden")
        read = s._read
        for address,value in ((s.world+0x418,s.level),(s.pickup+0x60,0),(s.floor,0),
                              (s.pickup+0x224,1),(s.item+0x250,s.plot),(s.book+44,1)):
            before = s._uint(address)
            def change(ptr,size):
                data = read(ptr,size)
                if ptr==s.other+0x800:
                    s.put(address,"I",value)
                return data
            with self.subTest(address=address),patch.object(s,"_read",side_effect=change):
                self.assertFalse(s.destinations())
            s.put(address,"I",before)

    def test_echo_warmed_slot_needs_no_further_object_discovery(self):
        s = self.s
        self.assertFalse(mm.travel_echo.recordings(s,s.world,s.level))
        self.instances.reset_mock()
        self.assertEqual(len(s.destinations()),2)
        self.instances.assert_not_called()


class QuestEnemy(unittest.TestCase):
    def setUp(self):
        s = self.s = Sources()
        s.memory.extend(bytes(0x20000))
        s.objects.update({i:0 for i in range(len(s.objects)+1,33)})
        pawn = s.enemy = s.obj("WillowAIPawn")
        mind = s.mind = s.obj("WillowMind")
        pool = s.pool = s.obj("ItemPoolDefinition")
        balance = s.balance = s.obj("InventoryBalanceDefinition")
        s._bl2_types = {"WillowAIPawn":123}
        s.put(s.globals+0x184,"III",0,0,0)
        s.put(s.world+0x3B4,"I",s.pc)
        s.put(s.pc+0xE0,"I",s.world)
        s.put(s.pc+0x19C,"I",mind)
        s.put(mind+0x190,"I",pawn)
        s.put(pawn+0x28,"I",s.level)
        s.put(pawn+0x60,"fff",*s.drop)
        s.put(pawn+0x9C,"I",1)
        s.put(pawn+0xE0,"I",s.world)
        s.put(pawn+0x1B0,"I",mind)
        s.put(mind+0xE0,"I",s.world)
        s.put(pawn+0xA1C,"III",s.floor,1,1)
        s.put(s.floor,"IfIIf",pool,1.,0,0,1.)
        s.put(pool+0x50,"III",s.floor+0x100,1,1)
        s.put(pool+0x5C,"fIIf",1.,0,0,1.)
        s.put(s.floor+0x100,"IIfIIfI",0,balance,1.,0,0,1.,1)
        s.put(balance+0x44,"I",s.item)
        self.enterContext(patch.object(mm.travel_echo,"_globals",return_value=(0,0)))
        self.enterContext(patch.object(mm.den_scale,"_Fields")).return_value.at.return_value = 0x200
        self.hostile = self.enterContext(patch.object(mm.den_scale,"_hostile"))

    def scan(self):
        return mm.travel_sources(self.s,self.s.actor,enemies=True)

    def test_enemy_is_opt_in_and_requires_a_confirmed_hostile_mind(self):
        s = self.s
        side, = s.destinations()
        self.hostile.assert_not_called()
        enemy = self.scan()[1]
        self.assertEqual(enemy.key[2],"enemy")
        self.assertEqual(enemy,Station(enemy.key,s.drop,"Enemy - Seconda opportunità","hidden",()))
        s.put(s.world+0x3B4,"I",0)
        self.assertEqual(self.scan(),(side,))
        s.put(s.world+0x3B4,"I",s.pc)
        self.hostile.side_effect = mm.PatchError("neutral")
        self.assertEqual(self.scan(),(side,))

    def test_moving_dead_foreign_uncertain_or_weighted_carriers_are_ignored(self):
        s = self.s
        side, = s.destinations()
        p = s.enemy
        for field,value in ((p+0x9C,2),(p+0x104,1),(p+0x1C8,0x80000000),(p+0x1C8,0x1000000),
                            (p+0xB8,4),(p+0xB8,0x8000000),(p+0x1B0,0),(s.mind+0x19C,s.pc),(p+0x28,s.owner),
                            (s.mind+0xE0,0),(s.world+0x3B4,s.board),(s.pool+0x54,2),(s.pool+0x60,1),
                            (s.pool+0x6C,s.board),(s.pool+0x70,s.board),
                            (s.mind+0x190,0),(s.mind+0x190,s.pc),(s.mind+0x19C,s.usable),
                            (s.floor+4,0),(s.floor+12,1),(s.floor+0x100,s.pool),(s.floor+0x10C,1),
                            (s.floor+0x118,0),(s.balance+0x44,s.board),(s.item+0x248,14)):
            old = s._uint(field)
            with self.subTest(field=field,value=value):
                s.put(field,"I",value)
                self.assertEqual(self.scan(),(side,))
            s.put(field,"I",old)

    def test_movement_on_second_read_only_omits_the_carrier(self):
        s = self.s
        side, = s.destinations()
        def move(*args):
            s.put(s.enemy+0x60,"f",float(self.hostile.call_count))
        self.hostile.side_effect = move
        self.assertEqual(self.scan(),(side,))
