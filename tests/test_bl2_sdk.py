"""Read-only SDK and coordinator regressions on simulated BL2 objects."""
import ast
from contextlib import nullcontext
from dataclasses import replace
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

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
        self.assertEqual(other.distance,100)
        self.assertEqual(bytes(self.s.memory),before)
        self.s.put(self.s.manager+0x58,"III",0,0,0)
        self.assertEqual(sdk.menu(self.steam).quests,(replace(by_name[self.marker.title],dialog=False),))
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

    def test_closed_dialog_invalidates_selection_even_if_icon_remains(self):
        quest = next(q for q in sdk.menu(self.steam).quests if q.title==self.marker.title)
        self.assertTrue(quest.dialog)
        self.assertEqual(quest.mission,self.s.side)
        self.s.put(self.s.manager+0x58,"III",0,0,0)
        with self.assertRaises(PatchError):
            sdk.resolve(self.s,self.ident,self.pos,quest)
        self.assertFalse(sdk.menu(self.steam).quests[0].dialog)

    def test_from_the_map_to_one_open_proposal_and_journal_on_host(self):
        import engine
        import single_quest
        from unittest.mock import call
        s = self.s
        s.show(((0,0,0),(s.side,0,0)),single=True)
        other = replace(self.marker,mission=s.other,title="Seconda opportunità")
        self.icons.return_value = (other,self.marker)
        steam = dict(self.steam,role="host")
        game = engine.Engine()
        menu = game.poll(steam,quests=True).quests
        self.assertEqual([(q.mission,q.dialog) for q in menu.quests],[(s.side,True),(s.other,False)])
        before = bytes(s.memory)
        with patch.object(engine,"_backup") as backup, patch.object(single_quest,"MissionKeys") as keys, \
                patch.object(single_quest,"monotonic",return_value=10.) as clock, \
                patch.object(sdk.live,"in_foreground",return_value=False) as focus:
            with self.assertRaises(PatchError):
                game.choose_one(steam,menu.quests[1])
            backup.assert_not_called()
            game.choose_one(steam,menu.quests[0])
            backup.assert_called_once_with()
            game.poll(steam,quests=True)
            keys.assert_not_called()
            focus.return_value = True
            for now in (11.,11.7,12.4):
                clock.return_value = now
                game.poll(steam,quests=True)
            self.assertEqual(s.memory,before)
            self.assertTrue(game.single_active)
            self.assertFalse(game.mission_status.last)
            s.journal((s.side,1,1),(s.other,0,1))
            s.put(s.manager+0x58,"III",0,0,0)
            self.icons.return_value = (other,)
            remaining = game.poll(steam,quests=True).quests
            self.assertEqual([q.mission for q in remaining.quests],[s.other])
            self.assertFalse(game.missions_active)
            self.assertEqual(game.mission_status.last,"Accettata · "+self.marker.title)
            keys.return_value.press.assert_called_once_with("accept")
            self.assertTrue(all(c==call("fixture") for c in self.connect.call_args_list))

    def test_same_mission_on_other_source_does_not_make_remote_marker_actionable(self):
        s = self.s
        s.show(((0,0,0),(s.side,0,0)),single=True)
        remote=replace(self.marker,source=s.obj("WillowAIPawn"))
        self.icons.return_value = (remote,)
        here,there = sdk.menu(self.steam).quests
        self.assertTrue(here.dialog)
        self.assertFalse(there.dialog)
        self.assertNotEqual(here.key,there.key)
        self.assertEqual(sdk.resolve(s,self.ident,self.pos,here).source,s.source)
        with self.assertRaises(PatchError):
            sdk.resolve(s,self.ident,self.pos,replace(there,dialog=True))

    def test_sdk_has_no_movement_or_write_commands(self):
        source = Path(sdk.__file__).read_text(encoding="utf-8")
        allowed = {
            "tp": {"_world","_vector"},
            "live": {"_session","character","authority","authority_driver","party_size"},
            "s": {"_read","_unpack","_uint","_class"},
        }
        forbidden = {"_step","_relocate","move","face_offer","travel_to_offer",
                     "return_from_offer","_put","_write","WriteProcessMemory","SendInput","press"}
        for node in ast.walk(ast.parse(source)):
            if not isinstance(node,ast.Call):
                continue
            owner,_,method = ast.unparse(node.func).rpartition(".")
            with self.subTest(line=node.lineno,method=method):
                self.assertNotIn(method,forbidden)
                if owner in allowed:
                    self.assertIn(method,allowed[owner])
                if method == "_session":
                    # The single-argument form opens a read-only session.
                    self.assertEqual(len(node.args),1)
                    self.assertFalse(node.keywords)
