"""Synthetic mission icons, journal and native controller. No game connection."""
from contextlib import nullcontext
from dataclasses import FrozenInstanceError, replace
from pathlib import Path
import sys
from types import SimpleNamespace as Record
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"app"))
from test_mission_map import MapFixture
import bl2_sdk
from deathtrap import PatchError
import mission_remote as remote


class RemoteTests(unittest.TestCase):
    def setUp(self):
        s = self.s = MapFixture()
        s.pid = 48
        s.put(s.manager+0x58,"III",0,0,0)
        s.put(s.actor[1]+0x60,"fff",-4700.,120.,55.)
        for ref in (s.actor[1],s.gri):
            s.put(ref+0xE0,"I",s.world)
        self.data = dict(folder="fixture",role="solo",status="running",pid=s.pid,build="9218157")
        self.connect = self.enterContext(patch.object(remote.live,"_session",
                                        side_effect=lambda folder:nullcontext(s)))
        self.enterContext(patch.object(bl2_sdk.tp,"_process",return_value=(s.pid,100,10,3,7)))
        self.tracker = self.native(s.tracker,CanStartMission=Mock(return_value=True))
        gri = self.native(s.gri,MissionTracker=self.tracker)
        self.world = self.native(s.world,GRI=gri,CommittedPersistentLevel=self.native(s.level))
        self.pc = self.native(s.pc,WorldInfo=self.world,Pawn=self.native(s.actor[1]),
                              IsEligibleForMission=Mock(return_value=True),AcceptMission=Mock())
        self.npc = self.native(s.source,WorldInfo=self.world,bDeleteMe=False)
        self.board = self.native(s.board,WorldInfo=self.world,bDeleteMe=False)
        self.side,self.other = self.native(s.side),self.native(s.other)
        self.objects = {"MissionDefinition":[self.other,self.side],"WillowAIPawn":[self.npc],
                        "WillowInteractiveObject":[self.board]}
        self.sdk = Record(find_all=Mock(side_effect=self.objects.__getitem__))
        self.quest, = bl2_sdk.menu(self.data).quests
        self.connect.reset_mock()

    def native(self,address,**attrs):
        return Record(_get_address=lambda:address,Class=Record(Name=self.s._class(address)),**attrs)

    def accept(self,ticket):
        return remote.accept(self.data,ticket,self.pc,self.sdk)

    def test_exact_single_map_offer_from_any_location_is_journal_confirmed(self):
        s = self.s
        self.assertFalse(self.quest.dialog)
        ticket = remote.prepare(self.data,self.quest)
        with self.assertRaises(FrozenInstanceError):
            ticket.source = s.board
        self.assertEqual(ticket.title,self.quest.title)
        self.sdk.find_all.assert_not_called()
        self.assertFalse(remote.confirmed(self.data,ticket))
        # A player and an NPC may move independently while the menu is open.
        s.put(s.actor[1]+0x60,"fff",48.,5100.,120.)
        s.icon(0,s.source,s.side,pos=(120.,340.,12.))
        original = bytes(s.memory)
        self.assertIsNone(self.accept(ticket))
        self.assertEqual(bytes(s.memory),original)
        self.tracker.CanStartMission.assert_called_once_with(self.side)
        self.pc.IsEligibleForMission.assert_called_once_with(self.side,self.tracker)
        self.pc.AcceptMission.assert_called_once_with(self.side,self.npc)
        s.icon(0,0,0)
        self.assertFalse(remote.confirmed(self.data,ticket))
        for state in (0,1,2,3,4,5,255):
            s.journal((s.side,state,1),(s.other,1,1))
            self.assertEqual(remote.confirmed(self.data,ticket),state in (1,2,3,4))
        self.pc.AcceptMission.assert_called_once()

    def test_host_board_only_explicit_mission_not_more_or_nearest(self):
        s = self.s
        self.data["role"] = "host"
        s.icon(13,s.board,s.other,3)
        quests = bl2_sdk.menu(self.data).quests
        board = next(q for q in quests if q.source=="Bacheca")
        self.assertTrue(board.more)
        ticket = remote.prepare(self.data,board)
        self.accept(ticket)
        self.pc.AcceptMission.assert_called_once_with(self.other,self.board)
        self.assertFalse(remote.confirmed(self.data,ticket))

    def test_unrecognized_or_dialog_offers_rejected(self):
        s = self.s
        for change in (dict(key="old"),dict(source="Bacheca"),dict(title="Altra missione"),
                       dict(more=True),dict(mission=s.other),dict(dialog=True)):
            with self.subTest(change=change),self.assertRaises(PatchError):
                remote.prepare(self.data,replace(self.quest,**change))
        for flags in (1,4,0x20):
            s.put(s.side+0xA4,"I",flags)
            with self.assertRaises(PatchError):
                remote.prepare(self.data,self.quest)
        self.pc.AcceptMission.assert_not_called()

    def test_guest_lost_authority_wrong_build_or_changed_level(self):
        s = self.s
        ticket = remote.prepare(self.data,self.quest)
        for change in (dict(role="guest"),dict(role="waiting"),dict(build="other"),
                       dict(pid=77),dict(status="closed")):
            data = dict(self.data,**change)
            with self.subTest(change=change),self.assertRaises(PatchError):
                remote.accept(data,ticket,self.pc,self.sdk)
        with patch.object(remote.live,"authority",side_effect=PatchError("Ospite")):
            with self.assertRaises(PatchError):
                self.accept(ticket)
        s.path = "SouthernShelf_P.TheWorld.PersistentLevel"
        with self.assertRaises(PatchError):
            self.accept(ticket)
        with self.assertRaises(PatchError):
            remote.confirmed(self.data,ticket)
        self.pc.AcceptMission.assert_not_called()

    def test_expired_marker_or_recycled_source_no_submission(self):
        s = self.s
        ticket = remote.prepare(self.data,self.quest)
        s.icon(0,0,0)
        with self.assertRaises(PatchError):
            self.accept(ticket)
        s.icon(0,s.source,s.side)
        for ptr in (s.source,s.side,s.tracker):
            with patch.dict(s.objects,{s._uint(ptr+0x20):s.board}),self.assertRaises(PatchError):
                self.accept(ticket)
        s.journal((s.side,1,1))
        with self.assertRaises(PatchError):
            self.accept(ticket)
        self.pc.AcceptMission.assert_not_called()

    def test_native_mismatch_or_missing_wrappers_block_acceptance(self):
        ticket = remote.prepare(self.data,self.quest)
        for obj in (self.pc,self.pc.Pawn,self.world,self.world.GRI,self.world.CommittedPersistentLevel,
                    self.tracker,self.npc,self.side):
            with patch.object(obj,"_get_address",return_value=0),self.assertRaises(PatchError):
                self.accept(ticket)
        with patch.dict(self.objects,{"WillowAIPawn":[self.npc,self.npc]}),self.assertRaises(PatchError):
            self.accept(ticket)
        with patch.object(self.npc,"bDeleteMe",True),self.assertRaises(PatchError):
            self.accept(ticket)
        self.pc.AcceptMission.assert_not_called()

    def test_engine_denial_or_late_marker_change_aborts(self):
        ticket = remote.prepare(self.data,self.quest)
        self.tracker.CanStartMission.return_value = False
        with self.assertRaises(PatchError):
            self.accept(ticket)
        self.pc.IsEligibleForMission.assert_not_called()
        self.tracker.CanStartMission.return_value = True
        self.pc.IsEligibleForMission.return_value = False
        with self.assertRaises(PatchError):
            self.accept(ticket)
        def expire(*args):
            self.s.icon(0,0,0)
            return True
        self.pc.IsEligibleForMission.side_effect = expire
        with self.assertRaises(PatchError):
            self.accept(ticket)
        self.pc.AcceptMission.assert_not_called()

    def test_native_failure_is_not_retried_or_reported_as_success(self):
        ticket = remote.prepare(self.data,self.quest)
        self.pc.AcceptMission.side_effect = TypeError("interface not supported")
        with self.assertRaisesRegex(PatchError,"diario"):
            self.accept(ticket)
        self.assertFalse(remote.confirmed(self.data,ticket))
        self.pc.AcceptMission.assert_called_once_with(self.side,self.npc)
