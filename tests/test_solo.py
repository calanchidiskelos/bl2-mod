"""All changes are to test doubles only. No process access in this suite."""
import sys
import unittest
from contextlib import nullcontext
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"app"))
import solo_bl2 as live
from deathtrap import Tuning, State, DEFAULT, PatchError


class RobotTests(unittest.TestCase):
    def setUp(self):
        self.values = list(DEFAULT.values())
        self.session = Mock()
        self.session.robot.side_effect = self.snapshot
        self.session._unpack.side_effect = lambda form, index: (self.values[index],)
        self.session._float_change.side_effect = self.assign

    def snapshot(self):
        h,d,s=self.values
        return State(Tuning(round(h/10),round(d/4.5),round(s/120)), "test", "token"),(0,1,2)

    def assign(self,index,old,new):
        self.assertEqual(self.values[index],old)
        self.values[index]=new

    def test_roundtrip(self):
        for tuning in (Tuning(100,100,30),Tuning(15,35,5),Tuning(2,2,13),DEFAULT):
            result=live._Session.set_robot(self.session,tuning,"token")
            self.assertEqual(result.tuning,tuning)

    def test_stale_selection(self):
        with self.assertRaises(PatchError):
            live._Session.set_robot(self.session,Tuning(2,2,13),"stale")
        self.session._float_change.assert_not_called()

    def test_partial_failure(self):
        def fail(index,old,new):
            if index==1:
                raise PatchError("Test failure")
            self.assign(index,old,new)
        self.session._float_change.side_effect=fail
        with self.assertRaises(PatchError):
            live._Session.set_robot(self.session,Tuning(7,10,20),"token")
        self.assertEqual(tuple(self.values),DEFAULT.values())

    def test_no_game(self):
        state,_,ready=live.inspect({"pid":None},None)
        self.assertFalse(ready)
        self.assertFalse(state.compatible)


class EscapeTests(unittest.TestCase):
    def setUp(self):
        self.session=Mock(pid=77)
        self.session.collision.return_value=((11,22,33,44),42.0,2)
        self.session._class.side_effect=lambda obj:{22:"WillowPlayerPawn",44:"CylinderComponent"}[obj]
        self.session._uint.side_effect=lambda n:{44+40:22,22+0x434:44,22+0xe0:33}[n]
        self.stop=Mock()
        self.stop.is_set.return_value=False
        self.stop.wait.return_value=True
        for stub in (patch.object(live,"_session",return_value=nullcontext(self.session)),
                     patch.object(live,"_escape_identity",return_value=(11,22,33,44)),
                     patch.object(live,"in_foreground",return_value=True)):
            stub.start()
            self.addCleanup(stub.stop)

    def test_radius_automatic_restore(self):
        self.session._unpack.return_value=(2.0,)
        live.narrow_for_escape("test",self.stop,77)
        self.assertEqual([x.args[1:] for x in self.session._float_change.call_args_list],
                         [(42.0,2.0),(2.0,42.0)])

    def test_refuse_vehicle(self):
        self.session.collision.return_value=((11,22,33,44),42.0,10)
        with self.assertRaises(PatchError):
            live.narrow_for_escape("test",self.stop,77)
        self.session._float_change.assert_not_called()

    def test_stop_during_check(self):
        self.stop.is_set.return_value=True
        self.session._read.return_value=bytes([0x58])
        self.assertFalse(live.narrow_for_escape("test",self.stop,77))
        self.assertFalse(live.ghost_for_escape("test",self.stop,77))
        self.session._float_change.assert_not_called()
        self.session._put.assert_not_called()

    def test_no_focused_game(self):
        with patch.object(live,"in_foreground",return_value=False):
            with self.assertRaises(PatchError):
                live.narrow_for_escape("test",self.stop,77)
        self.session._float_change.assert_not_called()

    def test_restore_order(self):
        self.session.collision.side_effect=[((11,22,33,44),42.0,1)]*2+[((11,22,33,44),42.0,4)]
        self.session._read.side_effect=[b"\x58",b"\x08",b"\x58",b"\x04"]
        with patch.object(live,"_physics_flag") as flag:
            live.ghost_for_escape("test",self.stop,77)
            self.assertEqual([(c.kwargs["movement"],c.kwargs["after"]) for c in flag.call_args_list],
                             [(True,4),(False,0),(False,0x50),(True,2)])

    def test_reject_other_game_session(self):
        with self.assertRaises(PatchError):
            live.ghost_for_escape("test",self.stop,99)
        self.session.collision.assert_not_called()

    def test_immediate_landing(self):
        def fake_landing(handle,addr,data,length,written):
            written._obj.value=length
            return True
        self.session._put.side_effect=fake_landing
        self.session._read.side_effect=[bytes([4]),bytes([1])]
        live._physics_flag(self.session,22,movement=True,before=4,after=2)
        self.session._read.side_effect=[bytes([4]),bytes([3])]
        with self.assertRaises(PatchError):
            live._physics_flag(self.session,22,movement=True,before=4,after=2)
