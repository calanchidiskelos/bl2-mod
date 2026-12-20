"""Synthetic quest offers only. No game sessions or input functions."""
from pathlib import Path
import struct
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
import mission_offer as offers
from deathtrap import PatchError


_HEADER = (0,0,0)


class Fixture:
    """Model the observed Hammerlock layout with invented addresses and titles."""
    stack, rows, book = 0x40000, 0x41000, 0x42000

    def __init__(self):
        self.memory = bytearray(0x50000)
        self.names, self.classes, self.objects = {}, {}, {}
        self.pc = self.obj("WillowPlayerController")
        self.world = self.obj("WorldInfo")
        self.level = self.obj("Level")
        self.actor = (self.pc,self.obj("WillowPlayerPawn"),self.world)
        self.manager = self.obj("WillowGFxUIManager")
        self.movie = self.obj("QuestAcceptGFxMovie")
        self.definition = self.obj("QuestAcceptGFxDefinition")
        self.lst = self.obj("GFxTextListContainer")
        self.source = self.obj("WillowAIPawn")
        self.gri = self.obj("WillowGameReplicationInfo")
        self.tracker = self.obj("MissionTracker")
        self.side = self.mission("Una città sul ghiaccio")
        self.other = self.mission("Seconda opportunità")
        self.plot = self.mission("Missione principale",flags=3)
        for field, value in (
                (self.pc+0x11C8,self.manager), (self.stack,self.movie), (self.movie+0x260,self.pc),
                (self.movie+0xC8,0x61), (self.movie+0x390,self.definition), (self.movie+0x394,self.lst),
                (self.movie+0x3A4,self.source), (self.source+0xE0,self.world),
                (self.world+0x36C,self.gri), (self.gri+0x354,self.tracker), (self.world+0x420,self.level)):
            self.put(field,"I",value)
        self.put(self.manager+0x58,"III",self.stack,1,1)
        self.show((_HEADER,(self.side,0,0)), single=True)
        self.journal((self.side,0,1),(self.other,0,1),(self.plot,0,1))

    def put(self, address, fmt, *values):
        struct.pack_into("<"+fmt,self.memory,address,*values)

    def obj(self, kind, name=""):
        index = len(self.objects)+1
        ref = 0x10000+index*0x2000
        self.classes[ref], self.names[ref], self.objects[index] = kind,name,ref
        self.put(ref+0x20,"I",index)
        return ref

    def mission(self, title, flags=2):
        ref = self.obj("MissionDefinition")
        self.put(ref+0xA4,"I",flags)
        data = (title+chr(0)).encode("utf-16le")
        size = len(data)//2
        self.put(ref+0x48,"III",ref+0x800,size,size)
        self.memory[ref+0x800:ref+0x800+len(data)] = data
        return ref

    def show(self, rows, selected=1, eligible=1, single=False):
        self.put(self.movie+0x3B8,"III",0,eligible,2)
        self.put(self.movie+0x3C4,"III",self.rows,len(rows),len(rows))
        self.put(self.movie+0x3E0,"I",4 if single else 0)
        self.put(self.lst+0x70,"I",selected)
        for i, row in enumerate(rows):
            self.put(self.rows+i*12,"IB3xI",*row)

    def journal(self, *rows):
        self.put(self.tracker+0x194,"III",self.book,len(rows),len(rows))
        for i, row in enumerate(rows):
            self.put(self.book+i*40,"IB31xI",*row)

    def player(self):
        return self.actor

    def _object(self, index):
        return self.objects.get(index,0)

    def _class(self, ref):
        return self.classes[ref]

    def _name(self, ref):
        return self.names[ref]

    def _uint(self, address):
        return self._unpack("I",address)[0]

    def _unpack(self, fmt, address):
        return struct.unpack_from("<"+fmt,self.memory,address)

    def _read(self, address, size):
        return bytes(self.memory[address:address+size])


class OfferTests(unittest.TestCase):
    def setUp(self):
        self.s = Fixture()
        self.player = self.s.player()

    def inspect(self, sent=()):
        return offers.inspect(self.s,self.player,sent)

    def test_single_hammerlock_offer_with_category_header(self):
        s = self.s
        before = bytes(s.memory)
        offer = self.inspect()
        self.assertEqual(offer.screen,(s.level,s.manager,s.movie,s.lst,s.source))
        self.assertEqual((offer.selected,offer.target,offer.mission),(1,1,s.side))
        self.assertEqual(offer.title,"Una città sul ghiaccio")
        self.assertEqual(offer.rows,(_HEADER,(s.side,0,0)))
        self.assertEqual(offer.action,"accept")
        self.assertEqual(self.inspect(),offer)
        self.assertIsNone(self.inspect({s.side}))
        self.assertEqual(s.memory,before)

    def test_multiple_sides_choose_nearest_skip_plot_and_never_repeat(self):
        s = self.s
        rows = (_HEADER,(s.side,0,0),(s.plot,0,0),(s.other,0,0))
        s.show(rows,selected=2,eligible=3)
        first = self.inspect()
        self.assertEqual((first.action,first.target,first.mission),("up",1,s.side))
        second = self.inspect({s.side})
        self.assertEqual((second.action,second.target,second.mission),("down",3,s.other))
        s.show(rows,selected=3,eligible=3)
        second = self.inspect({s.side})
        self.assertEqual((second.action,second.title),("accept","Seconda opportunità"))
        self.assertIsNone(self.inspect({s.side,s.other}))

    def test_null_categories_can_repeat_but_are_never_selected(self):
        s = self.s
        rows = (_HEADER,(s.side,0,0),_HEADER,(s.other,0,0))
        s.show(rows,selected=2,eligible=2)
        self.assertIsNone(self.inspect())
        s.show(rows,selected=3,eligible=2)
        self.assertEqual(self.inspect().mission,s.other)

    def test_duplicate_non_null_offer_is_ambiguous(self):
        s = self.s
        s.show((_HEADER,(s.side,0,0),(s.side,0,0)),eligible=2)
        with self.assertRaises(PatchError):
            self.inspect()

    def test_single_mode_never_moves_and_requires_exactly_one_offer(self):
        s = self.s
        rows = (_HEADER,(s.plot,0,0),(s.side,0,0))
        for selected, eligible in ((1,1),(2,2)):
            s.show(rows,selected=selected,eligible=eligible,single=True)
            self.assertIsNone(self.inspect())

    def test_plot_and_unavailable_or_non_new_rows_block_acceptance(self):
        s = self.s
        for mission, status, flags in ([(s.plot,0,0)] + [(s.side,n,0) for n in (1,2,3,4,5,255)]
                                       + [(s.side,0,n) for n in (1,2,3)]):
            with self.subTest(mission=mission,status=status,flags=flags):
                s.show((_HEADER,(mission,status,flags)),single=True)
                self.assertIsNone(self.inspect())

    def test_journal_requires_matching_initialized_not_started_entry(self):
        s = self.s
        for entry in ([(s.other,0,1),(0,0,1)] + [(s.side,n,1) for n in (1,2,3,4,5,255)]
                      + [(s.side,0,n) for n in (0,2,3,4,5,6,7)]):
            with self.subTest(entry=entry):
                s.journal(entry)
                self.assertIsNone(self.inspect())
        s.journal((0,0,0),(s.side,0,0x101),(s.other,1,1))
        self.assertEqual(offers.journal(s,s.world),{s.side:(0,1),s.other:(1,1)})
        self.assertEqual(self.inspect().mission,s.side)

    def test_duplicate_journal_entry_is_ambiguous(self):
        s = self.s
        s.journal((s.side,0,1),(s.side,1,1))
        with self.assertRaises(PatchError):
            self.inspect()

    def test_reward_screen_pending_confirmation_and_invalid_counts(self):
        for offset, value in ((0x3DC,1),(0x3E4,1),(0x3E8,1),(0x3E0,6),
                              (0x3B8,1),(0x3BC,0),(0x3BC,65),(0x3C0,257)):
            with self.subTest(offset=offset,value=value):
                s = Fixture()
                s.put(s.movie+offset,"I",value)
                self.assertIsNone(offers.inspect(s,s.player()))

    def test_only_one_visible_accept_movie(self):
        s = self.s
        for header in ((0,1,1),(s.stack,0,1),(s.stack,2,2),(s.stack,1,0),(s.stack,1,129)):
            s.put(s.manager+0x58,"III",*header)
            self.assertIsNone(self.inspect())
        s.put(s.manager+0x58,"III",s.stack,1,1)
        for kind in ("QuestRewardGFxMovie","PauseGFxMovie","StatusMenuExGFxMovie"):
            s.classes[s.movie] = kind
            self.assertIsNone(self.inspect())
        s.put(s.stack,"I",0)
        self.assertIsNone(self.inspect())

    def test_passive_echo_on_either_side_preserves_the_local_dialog_api(self):
        s = self.s
        echo = s.obj("EchoVersionGFxMovie")
        s.put(s.manager+0x58,"III",s.stack,2,4)
        for pair in ((echo,s.movie),(s.movie,echo)):
            with self.subTest(stack=pair):
                s.put(s.stack,"II",*pair)
                self.assertEqual(offers._screen(s,s.pc),(s.manager,s.movie))
                offer = self.inspect()
                self.assertEqual(offer.screen,(s.level,s.manager,s.movie,s.lst,s.source))
                self.assertEqual((offer.mission,offer.action),(s.side,"accept"))
                self.assertEqual(self.inspect(),offer)
                for field,value in ((s.movie+0x3E4,1),(s.side+0xA4,3)):
                    original = s._uint(field)
                    s.put(field,"I",value)
                    self.assertIsNone(self.inspect())
                    s.put(field,"I",original)

    def test_reject_blocking_echo_ambiguous_stacks_or_any_other_movie(self):
        s = self.s
        echo = s.obj("EchoVersionGFxMovie")
        s.put(s.manager+0x58,"III",s.stack,2,2)
        s.put(s.stack,"II",s.movie,echo)
        for offset,mask in ((0x1D8,0x20),(0xC8,0x100),(0xC8,0x2000)):
            with self.subTest(offset=offset,mask=mask):
                s.put(echo+offset,"I",mask)
                self.assertIsNone(self.inspect())
                self.assertIsNone(offers._screen(s,s.pc))
                s.put(echo+offset,"I",0)
        with patch.dict(s.objects,{s._uint(echo+0x20):s.pc}),self.assertRaises(PatchError):
            self.inspect()
        for kind in ("QuestAcceptGFxMovie","QuestRewardGFxMovie","PauseGFxMovie","StatusMenuExGFxMovie"):
            with self.subTest(kind=kind),patch.dict(s.classes,{echo:kind}):
                self.assertIsNone(self.inspect())
        s.put(s.stack,"II",s.movie,s.movie)
        self.assertIsNone(self.inspect())
        s.put(s.manager+0x58,"III",s.stack,3,3)
        s.put(s.stack,"III",s.movie,echo,s.obj("EchoVersionGFxMovie"))
        self.assertIsNone(self.inspect())

    def test_replaced_reordered_or_newly_blocking_echo_invalidates_snapshot(self):
        s = self.s
        echo = s.obj("EchoVersionGFxMovie")
        other = s.obj("EchoVersionGFxMovie")
        s.put(s.manager+0x58,"III",s.stack,2,2)
        s.put(s.stack,"II",s.movie,echo)
        before = self.inspect()
        read = s._read
        for field,fmt,values in ((s.stack+4,"I",(other,)),(s.stack,"II",(echo,s.movie)),
                                 (s.manager+0x5C,"I",(1,)),(echo+0xC8,"I",(0x2000,))):
            def replace(address,size):
                data = read(address,size)
                if address == s.side+0x800:
                    s.put(field,fmt,*values)
                return data
            previous = s._unpack(fmt,field)
            with self.subTest(field=field),patch.object(s,"_read",side_effect=replace):
                with self.assertRaises(PatchError):
                    self.inspect()
            self.assertNotEqual(before,self.inspect())
            s.put(field,fmt,*previous)

    def test_only_npc_or_recognized_board_in_current_world(self):
        s = self.s
        s.put(s.movie+0x3A4,"I",0)
        self.assertIsNone(self.inspect())
        s.put(s.movie+0x3A4,"I",s.source)
        for kind in ("WillowPickup","WillowPlayerPawn","MissionDefinition"):
            s.classes[s.source] = kind
            self.assertIsNone(self.inspect())
        s.classes[s.source] = "WillowInteractiveObject"
        definition = s.obj("InteractiveObjectDefinition","MissionItem")
        s.put(s.source+0x1EC,"I",definition)
        self.assertIsNone(self.inspect())
        s.names[definition] = "IO_BountyBoard_DLC"
        self.assertEqual(self.inspect().action,"accept")
        s.classes[definition] = "MissionDefinition"
        with self.assertRaises(PatchError):
            self.inspect()

    def test_invalid_window_owner_flags_level_and_actor(self):
        s = self.s
        for address, value in ((s.movie+0x260,s.world),(s.movie+0xC8,0x60),(s.movie+0xC8,0x41),
                               (s.movie+0xC8,0x21),(s.world+0x418,1),(s.world+0x420,0),
                               (s.source+0xE0,s.pc),(s.source+0xB8,4),(s.source+0xB8,16),
                               (s.lst+0x70,2),(s.lst+0x70,0xFFFFFFFF)):
            with self.subTest(address=address,value=value):
                previous = s._uint(address)
                s.put(address,"I",value)
                with self.assertRaises(PatchError):
                    self.inspect()
                s.put(address,"I",previous)

    def test_recycled_object_indices_are_rejected(self):
        s = self.s
        for obj in (s.manager,s.movie,s.definition,s.lst,s.source,s.gri,s.tracker,s.side,s.level):
            with self.subTest(obj=obj), patch.dict(s.objects,{s._uint(obj+0x20):s.pc}):
                with self.assertRaises(PatchError):
                    self.inspect()

    def test_wrong_classes_are_rejected(self):
        s = self.s
        for obj in (s.manager,s.definition,s.lst,s.gri,s.tracker,s.side,s.level):
            with self.subTest(obj=obj), patch.dict(s.classes,{obj:"OtherClass"}):
                with self.assertRaises(PatchError):
                    self.inspect()

    def test_invalid_array_or_title_bounds(self):
        s = self.s
        for field, maximum in ((s.tracker+0x194,8192),(s.movie+0x3C4,256),(s.side+0x48,512)):
            original = s._unpack("III",field)
            for header in ((0,2,2),(original[0],0,1),(original[0],2,1),(original[0],2,maximum+1)):
                with self.subTest(field=field,header=header), self.assertRaises(PatchError):
                    s.put(field,"III",*header)
                    self.inspect()
            s.put(field,"III",*original)

    def test_title_printability_and_display_limit(self):
        s = self.s
        for title in ("   ","No\nTitle","No\x00Title"):
            mission = s.mission(title)
            s.show((_HEADER,(mission,0,0)))
            s.journal((mission,0,1))
            with self.assertRaises(PatchError):
                self.inspect()
        mission = s.mission("ù"*103)
        s.show((_HEADER,(mission,0,0)))
        s.journal((mission,0,1))
        self.assertEqual(self.inspect().title,"ù"*90)

    def test_journal_pointer_and_tracker_changes_during_read(self):
        for target in ("tracker","table"):
            s = Fixture()
            read = s._read

            def change(address,size):
                data = read(address,size)
                if address == s.book:
                    s.put(s.tracker+0x194 if target == "table" else s.gri+0x354,"I",0)
                return data

            with self.subTest(target=target), patch.object(s,"_read",side_effect=change):
                with self.assertRaises(PatchError):
                    offers.journal(s,s.world)

    def test_snapshot_changes_while_reading_title_are_rejected(self):
        s = self.s
        replacement = s.obj("GFxTextListContainer")
        s.put(replacement+0x70,"I",1)
        read = s._read
        for field, value in ((s.movie+0x3C4,s.rows+12),(s.rows+12,s.plot),(s.lst+0x70,0),
                             (s.stack,0),(s.movie+0x394,replacement),(s.movie+0x3A4,0),
                             (s.movie+0x3E4,1),(s.movie+0x3B8,1),(s.movie+0x3BC,2),
                             (s.movie+0x3E8,1),(s.movie+0x3E0,0),(s.side+0xA4,3)):
            def change(address,size):
                data = read(address,size)
                if address == s.side+0x800:
                    s.put(field,"I",value)
                return data

            before = s._uint(field)
            with self.subTest(field=field), patch.object(s,"_read",side_effect=change):
                with self.assertRaises(PatchError):
                    self.inspect()
            s.put(field,"I",before)

    def test_different_player_before_return(self):
        self.s.actor = (self.s.pc,self.s.other,self.s.world)
        with self.assertRaises(PatchError):
            self.inspect()
