"""Drive the automation from the actual quest parser against a fake board."""
from contextlib import nullcontext
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock,call,patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"app"))
from test_mission_offer import Fixture
import mission_auto as auto


class BoardSequence(unittest.TestCase):
    def test_plot_then_two_new_sides_without_reopening_the_board(self):
        s = Fixture()
        s.pid = 60
        s.vehicle_driver = lambda: None
        s.classes[s.source] = "WillowInteractiveObject"
        s.put(s.source+0x1EC,"I",s.obj("InteractiveObjectDefinition","BountyBoard"))
        steam = {"pid":s.pid,"folder":"fixture","status":"running","build":"9218157"}
        header = (0,0,0)
        s.show((header,(s.plot,0,0),(s.side,0,0),(s.other,0,0)),eligible=3)
        engine = auto.SideQuests()
        keys,backup = Mock(),Mock()
        self.enterContext(patch.object(auto.live,"_session",return_value=nullcontext(s)))
        self.enterContext(patch.object(auto.live,"in_foreground",return_value=True))
        self.enterContext(patch.object(auto,"_process",return_value=(60,50)))
        self.enterContext(patch.object(auto,"monotonic",side_effect=range(100)))
        self.enterContext(patch.object(auto,"MissionKeys",return_value=keys))
        engine.start(steam,backup)
        def advance(n):
            for _ in range(n):
                engine.tick(steam)
        advance(2)
        keys.press.assert_called_once_with("down")
        s.put(s.lst+0x70,"I",2)
        advance(2)
        self.assertEqual(keys.press.call_args_list,[call("down"),call("accept")])
        s.journal((s.side,1,3),(s.other,0,1),(s.plot,0,1))
        s.show((header,(s.plot,0,0),(s.other,0,0)),eligible=2,selected=2)
        advance(3)
        self.assertEqual(keys.press.call_args_list,[call("down"),call("accept"),call("accept")])
        s.journal((s.side,1,3),(s.other,1,3),(s.plot,0,1))
        s.show((header,(s.plot,0,0)),single=True)
        advance(6)
        self.assertTrue(engine.active)
        self.assertIn("Seconda opportunità",engine.last)
        self.assertEqual(keys.press.call_count,3)
        backup.assert_called_once_with()
