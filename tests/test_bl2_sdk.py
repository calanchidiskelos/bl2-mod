"""Read-only SDK and coordinator regressions on simulated BL2 objects."""
from contextlib import nullcontext
from dataclasses import replace
from pathlib import Path
import sys
import unittest
from unittest.mock import patch, Mock

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"app"))
import bl2_sdk as sdk
from mission_map import Marker
from test_mission_offer import Fixture
from test_shared_host import Session
from deathtrap import PatchError


class SdkTests(unittest.TestCase):
    def setUp(self):
        s=self.s=Fixture()
        s.pid=77
        self.steam={"pid":77,"status":"running","folder":"fixture","build":"9218157"}
        self.ident=(((77,35),s.level,1,"Map_P.TheWorld.PersistentLevel"),*s.player(),s.gri)
        self.pos=(40.,50.,20.)
        s.put(s.source+0x60,"fff",140.,50.,20.)
        s.put(s.pc+0x7F8,"f",512.)
        self.marker=Marker(s.level,s.source,s.side,"Una città sul ghiaccio",(140.,50.,20.),True)
        s.show(((0,0,0),(s.side,0,0),(s.other,0,0)),selected=1,eligible=2)
        self.connect=self.enterContext(patch.object(sdk.live,"_session",return_value=nullcontext(s)))
        self.ctx=self.enterContext(patch.object(sdk.tp,"_world",return_value=(self.ident,self.pos)))
        self.icons=self.enterContext(patch.object(sdk.mission_map,"available",return_value=(self.marker,)))

    def test_expands_real_dialogue_without_inventing_more_missions(self):
        before=bytes(self.s.memory)
        menu=sdk.menu(self.steam)
        self.assertEqual(len(menu.quests),2)
        by_name={q.title:q for q in menu.quests}
        other=by_name["Seconda opportunità"]
        self.assertEqual(sdk.resolve(self.s,self.ident,self.pos,other).mission,self.s.other)
        self.assertTrue(sdk.nearby(self.s,self.ident,self.pos,self.marker))
        self.assertEqual(bytes(self.s.memory),before)
        self.s.put(self.s.manager+0x58,"III",0,0,0)
        self.assertEqual(sdk.menu(self.steam).quests,(by_name[self.marker.title],))
        with self.assertRaises(PatchError):
            sdk.resolve(self.s,self.ident,self.pos,other)

    def test_only_selected_source_level_title_and_mission_can_be_accepted(self):
        s=self.s
        target=replace(self.marker,mission=s.other,title="Seconda opportunità")
        offer=sdk.mission_offer.inspect(s,s.player(),only=target)
        self.assertEqual((offer.mission,offer.action),(s.other,"down"))
        for changes in (dict(level=0),dict(source=s.other),dict(title="Diversa"),dict(mission=s.plot)):
            self.assertIsNone(sdk.mission_offer.inspect(s,s.player(),only=replace(target,**changes)))

    def test_key_ignores_distance_and_rejects_another_session(self):
        q=sdk.menu(self.steam).quests[0]
        self.assertTrue(sdk.resolve(self.s,self.ident,(0.,0.,0.),q))
        with self.assertRaises(PatchError):
            sdk.resolve(self.s,(("changed",self.s.level,0,"Map"),*self.ident[1:]),self.pos,q)

    def test_no_read_for_guest_and_no_menu_on_stale_session(self):
        self.assertFalse(sdk.menu(dict(self.steam,role="guest")).quests)
        self.connect.assert_not_called()
        self.ctx.side_effect=[(self.ident,self.pos),(None,self.pos)]
        self.assertFalse(sdk.menu(self.steam).quests)

    def test_role_uses_real_ownership_not_an_app_setting(self):
        s=Session()
        self.connect.return_value=nullcontext(s)
        steam=dict(self.steam,pid=s.pid,role="host")
        self.assertEqual(sdk.role(steam),"host")
        s.memory[s.world+0x370]=3
        self.assertEqual(sdk.role(steam),"guest")
        s.memory[s.world+0x370]=2
        s.memory[s.gri+0x1C8]=1
        self.assertEqual(sdk.role(steam),"solo")
        s.memory[s.gri+0x1C8]=5
        self.assertEqual(sdk.role(steam),"waiting")
        self.assertFalse(s.writes)

    def test_arrival_requires_clearance_and_reachable_ground(self):
        with patch.object(sdk.tp,"_size",return_value=(80.,42.)), \
             patch.object(sdk.travel_stations,"_levels",return_value={self.s.level}), \
             patch.object(sdk.travel_floor,"_snapshot",return_value=True), \
             patch.object(sdk.travel_floor,"_candidates") as candidates:
            candidates.return_value=[(145.,50.,20.), (350.,50.,300.),(510.,50.,20.)]
            with self.assertRaises(PatchError):
                sdk._arrive(self.s,self.ident,self.marker)
            candidates.return_value.append((340.,50.,20.))
            self.assertEqual(sdk._arrive(self.s,self.ident,self.marker),(340.,50.,20.))

    def test_no_return_to_a_different_origin_or_after_moving_away(self):
        nav=sdk.tp.Navigator()
        nav._step=Mock()
        nav._return=(self.ident,(0.,1.,2.))
        for trip in ((self.pos,None),(self.pos,(self.ident,(0.,1.,3.))),((900.,50.,20.),nav._return)):
            with self.assertRaises(PatchError):
                sdk.return_from_offer(self.s,nav,self.ident,trip,lambda:True)
        nav._step.assert_not_called()
