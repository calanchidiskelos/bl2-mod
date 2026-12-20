"""Synthetic minimap records. The test session has no input or write API."""
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"app"))
from test_mission_offer import Fixture
import mission_map as mm
from deathtrap import PatchError


class MapFixture(Fixture):
    registration, blocked, directives, streams = 0x43000,0x44000,0x45000,0x46000
    position = (2250.,-1434.,68.)
    path = "Sanctuary_P.TheWorld.PersistentLevel"

    def __init__(self):
        super().__init__()
        self.board = self.obj("WillowInteractiveObject")
        self.io = self.obj("InteractiveObjectDefinition","IO_BountyBoard_DLC")
        self.npc_def = self.obj("MissionDirectivesDefinition")
        self.board_def = self.obj("MissionDirectivesDefinition")
        self.put(self.tracker+0x31C,"I",1)
        self.put(self.tracker+0x1EC,"III",self.registration,2,4)
        self.put(self.registration,"IIII",self.source,self.source+0x188,self.board,self.board+0x188)
        self.put(self.source+0x28,"I",self.level)
        self.put(self.source+0x11A4,"I",self.npc_def)
        self.put(self.board+0x28,"I",self.level)
        self.put(self.board+0xE0,"I",self.world)
        self.put(self.board+0x1EC,"I",self.io)
        self.put(self.board+0x2F4,"I",self.board_def)
        self.put(self.npc_def+0x3C,"III",self.directives,2,2)
        self.put(self.directives,"II4xII4x",self.other,1,self.side,1)
        self.put(self.board_def+0x3C,"III",self.directives+0x100,1,1)
        self.put(self.directives+0x100,"II4x",self.other,1)
        self.icon(0,self.source,self.side)

    def _path(self, level):
        return self.path

    def icon(self, index, actor, mission, flags=2, pos=position):
        self.put(self.tracker+0x340+28*index,"IIfffII",actor,actor+0x188,*pos,mission,flags)

    def scan(self):
        return mm.available(self,self.actor)


class MissionMapTests(unittest.TestCase):
    def setUp(self):
        self.s = MapFixture()

    def test_sanctuary_npc_and_board_last_slot_only_advertised_missions(self):
        s = self.s
        s.icon(13,s.board,s.other,3,(800.,900.,10.))
        original = bytes(s.memory)
        self.assertEqual(s.scan(),(
            mm.Marker(s.level,s.source,s.side,"Una città sul ghiaccio",s.position,False),
            mm.Marker(s.level,s.board,s.other,"Seconda opportunità",(800.,900.,10.),True)))
        self.assertEqual(s.memory,original)

    def test_more_is_not_permission_to_list_unadvertised_missions(self):
        s = self.s
        s.icon(0,s.source,s.side,0x103)
        marker, = s.scan()
        self.assertTrue(marker.more)
        self.assertEqual(marker.mission,s.side)

    def test_icon_must_begin_but_never_turn_in(self):
        s = self.s
        for flags in (0,1,4,5,6,7,0x100,0x106):
            with self.subTest(flags=flags):
                s.icon(0,s.source,s.side,flags)
                self.assertEqual(s.scan(),())

    def test_ambiguous_duplicate_icon_or_director_is_skipped(self):
        s = self.s
        s.icon(1,s.source,s.side,4)
        self.assertEqual(s.scan(),())
        s.icon(1,s.board,s.other)
        s.put(s.registration+8,"II",s.source,s.source+0x188)
        self.assertEqual(s.scan(),())

    def test_already_started_filtered_and_uninitialized_entries(self):
        s = self.s
        for row in ([(s.side,status,1) for status in (1,2,3,4,5,255)]
                    + [(s.side,0,flags) for flags in (0,2,3,4,5,6,7)]
                    + [(s.other,0,1)]):
            with self.subTest(row=row):
                s.journal(row)
                self.assertEqual(s.scan(),())
        s.journal((s.side,0,1),(s.side,0,1))
        self.assertEqual(s.scan(),())

    def test_individual_block_uses_sixteen_byte_rows_and_preserves_other_sources(self):
        s = self.s
        s.icon(8,s.board,s.other)
        s.put(s.tracker+0x320,"III",s.blocked,2,3)
        s.put(s.blocked,"I12xI12x",s.plot,s.side)
        marker, = s.scan()
        self.assertEqual(marker.source,s.board)
        s.put(s.tracker+0x32C,"I",s.plot)
        self.assertEqual(s.scan(),())

    def test_tracker_state_loading_world_or_plot_blocks_offer(self):
        s = self.s
        for field,values in ((s.tracker+0x31C,(0,2,3,4,5,6,7)), (s.world+0x418,(1,)),
                             (s.side+0xA4,(1,3,4,6,0x22)), (s.source+0xB8,(4,16)),
                             (s.source+0xE0,(s.level,0)), (s.source+0x28,(0,s.world))):
            before = s._uint(field)
            for value in values:
                with self.subTest(field=field,value=value):
                    s.put(field,"I",value)
                    self.assertEqual(s.scan(),())
            s.put(field,"I",before)
        for path in ("Loader.TheWorld.PersistentLevel","Sanctuary_P"):
            s.path = path
            self.assertEqual(s.scan(),())

    def test_actor_in_loaded_streamed_level_is_valid_until_unloaded(self):
        s = self.s
        sector = s.obj("Level")
        stream = s.obj("LevelStreaming")
        s.put(s.world+0x314,"III",s.streams,1,1)
        s.put(s.streams,"I",stream)
        s.put(stream+0x44,"I",sector)
        s.put(s.source+0x28,"I",sector)
        marker, = s.scan()
        self.assertEqual(marker.level,s.level)
        s.put(stream+0x44,"I",0)
        self.assertEqual(s.scan(),())

    def test_exact_interface_and_source_registration_required(self):
        s = self.s
        for ptr in (s.source,s.board,0):
            s.put(s.registration+4,"I",ptr)
            self.assertEqual(s.scan(),())
        s.put(s.tracker+0x344,"I",0)
        self.assertEqual(s.scan(),())
        s.put(s.tracker+0x344,"I",s.source+0x188)
        s.put(s.registration,"II",s.other,s.source+0x188)
        self.assertEqual(s.scan(),())

    def test_begin_directive_required_for_each_source(self):
        s = self.s
        s.icon(1,s.board,s.other)
        s.put(s.directives+16,"I",2)
        self.assertEqual([m.source for m in s.scan()],[s.board])
        s.put(s.directives+0x100,"I",s.side)
        self.assertEqual(s.scan(),())
        s.put(s.directives+16,"I",1)
        s.put(s.directives,"I",s.side)
        self.assertEqual(s.scan(),())

    def test_non_board_interactive_objects_and_non_npcs_ignored(self):
        s = self.s
        s.icon(1,s.board,s.other)
        s.names[s.io] = "QuestItem"
        self.assertEqual([m.source for m in s.scan()],[s.source])
        s.classes[s.source] = "WillowPickup"
        self.assertEqual(s.scan(),())
        s.names[s.io] = "BountyBoard"
        s.classes[s.io] = "OtherDefinition"
        self.assertEqual(s.scan(),())

    def test_invalid_or_recycled_object_and_directive_indices(self):
        s = self.s
        for obj in (s.level,s.gri,s.tracker,s.npc_def,s.source,s.side):
            with self.subTest(obj=obj), patch.dict(s.objects,{s._uint(obj+0x20):s.pc}):
                self.assertEqual(s.scan(),())
            with self.subTest(obj=obj), patch.dict(s.classes,{obj:"OtherClass"}):
                self.assertEqual(s.scan(),())

    def test_reject_invalid_position_title_or_array_bounds(self):
        s = self.s
        for pos in ((0.,0.,0.),(1.,2.,float("nan")),(1.,float("inf"),5.),(1e6,0.,0.)):
            s.icon(0,s.source,s.side,pos=pos)
            self.assertEqual(s.scan(),())
        s.icon(0,s.source,s.side)
        for field in (s.side+0x48,s.tracker+0x194,s.tracker+0x1EC,s.tracker+0x320,s.npc_def+0x3C):
            before = s._unpack("III",field)
            for header in ((0,1,1),(s.registration,3,2),(s.registration,1,0xFFFFFFFF)):
                with self.subTest(field=field,header=header):
                    s.put(field,"III",*header)
                    self.assertEqual(s.scan(),())
            s.put(field,"III",*before)

    def test_changed_player_and_read_failures_never_return_previous_markers(self):
        s = self.s
        self.assertTrue(s.scan())
        self.assertEqual(mm.available(s,(s.pc,s.board,s.world)),())
        with patch.object(s,"player",side_effect=[s.actor,s.actor,(s.pc,s.other,s.world)]):
            self.assertEqual(s.scan(),())
        with patch.object(mm.live,"authority",side_effect=PatchError("Client")):
            self.assertEqual(s.scan(),())
        with patch.object(s,"_read",side_effect=OSError("Lettura fallita")):
            self.assertEqual(s.scan(),())

    def test_verified_host_sees_the_same_local_offers(self):
        s = self.s
        local = s.scan()
        self.assertTrue(local)
        with patch.object(s,"player",side_effect=PatchError("Cooperativa")), \
                patch("party_gate._host",return_value=(s.actor,False,3)):
            self.assertEqual(s.scan(),local)

    def test_reject_changes_between_two_observations(self):
        s = self.s
        read = s._read
        for field,value in ((s.world+0x418,1),(s.tracker+0x31C,3),(s.tracker+0x32C,s.plot),
                            (s.tracker+0x340+24,3),(s.tracker+0x340+8,1),
                            (s.directives+16,0),(s.registration+4,0),(s.book+4,1),
                            (s.source+0xB8,4),(s.side+0xA4,3)):
            def mutate(address,size):
                data = read(address,size)
                if address == s.side+0x800:
                    s.put(field,"I",value)
                return data

            old = s._uint(field)
            with self.subTest(field=field), patch.object(s,"_read",side_effect=mutate):
                self.assertEqual(s.scan(),())
            s.put(field,"I",old)
