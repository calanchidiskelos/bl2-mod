"""Console requests over synthetic data only. No process access or user input."""
from contextlib import nullcontext
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch
from threading import RLock

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"app"))
import admin_console as ac
import willow_console as wc
from engine import FarmSettings
from deathtrap import PatchError


class NativeState(unittest.TestCase):
    def setUp(self):
        self.s = s = Mock(engine=0x10000)
        self.viewport,self.console,self.kind,self.frame,self.open = v,c,k,f,o = (
            0x20000,0x30000,0x40000,0x50000,0x60000)
        items = {v:"WillowGameViewportClient",c:"WillowConsole",k:"Class",o:"State"}
        self.data = {s.engine+0x498:v, v+0x60:c, c+0x28:v, c+0x14:f, c+0x34:k,
                     f+0x14:c, f+0x28:k}
        index = {i:x for i,x in enumerate(items)}
        self.data.update({x+0x20:i for i,x in index.items()})
        s._uint.side_effect = self.data.__getitem__
        s._object.side_effect = index.__getitem__
        s._class.side_effect = items.__getitem__
        s._path.return_value = "Engine.Console.Open"

    def test_exact_native_open_state(self):
        self.assertTrue(wc.closed(self.s))
        self.data[self.frame+0x28] = self.open
        self.assertFalse(wc.closed(self.s))
        self.assertEqual(wc._state(self.s,self.console),"Open")
        self.s._path.return_value = "Engine.Console.Typing"
        self.assertFalse(wc.closed(self.s))
        self.assertIsNone(wc.command(self.s,ac._VALID))
        self.s._unpack.assert_not_called()

    def test_wrong_owner_or_state_blocks_automation(self):
        self.data[self.frame+0x28] = self.open
        self.s._path.return_value = "Other.Console.Open"
        with self.assertRaises(PatchError):
            wc.closed(self.s)
        self.s._path.return_value = "Engine.Console.Open"
        self.data[self.frame+0x14] = 1234
        with self.assertRaises(PatchError):
            wc.command(self.s,ac._VALID)
        self.s._unpack.assert_not_called()


class EditLine(unittest.TestCase):
    def setUp(self):
        self.s = Mock()
        self.start = patch.object(wc,"_console",return_value=123)
        self.console = self.start.start()
        self.addCleanup(self.start.stop)
        self.state = patch.object(wc,"_state",return_value="Open")
        self.mode = self.state.start()
        self.addCleanup(self.state.stop)

    def read(self,line):
        buf = (line+"\0").encode("utf-16le")
        self.s._unpack.return_value = (800,len(buf)//2,128)
        self.s._read.side_effect = lambda addr,n: buf[:n]
        return wc.command(self.s,ac._VALID)

    def test_commands_and_hints_agree(self):
        self.assertEqual(len(ac._VALID),14)
        for line in ac._VALID:
            self.assertEqual(self.read(line.upper()+" "),line)

    def test_reject_other_prefixes_and_multicommands(self):
        for text in ("bl2", "hello bl2 stato","bl2 stato|exit","bl2 farm on\n",
                     "bl2 stato;exit","bl2 basta on\x00","bl2 "+("x"*128),"bl2 stаto"):
            self.assertIsNone(self.read(text))

    def test_only_read_prefix_for_unrelated_input(self):
        self.assertIsNone(self.read("ordinary text"))
        self.s._read.assert_called_once_with(800,8)

    def test_closed_and_typing_do_not_read_any_text(self):
        for value in ("None","Typing"):
            self.mode.return_value = value
            self.assertIsNone(self.read("bl2 farm on"))
            self.s._read.assert_not_called()
            self.s._unpack.assert_not_called()

    def test_changed_object_or_line_invalidates_request(self):
        self.console.side_effect = [123,124]
        with self.assertRaises(PatchError):
            self.read("bl2 basta on")
        self.console.side_effect = None
        self.s._unpack.side_effect = [(800,10,128),(804,10,128)]
        with self.assertRaises(PatchError):
            self.read("bl2 stato")


class Requests(unittest.TestCase):
    def setUp(self):
        self.d = d = Mock()
        self.engine = d.engine
        self.engine._lock = RLock()
        self.engine.farm_active = self.engine.gate_active = self.engine.missions_active = False
        d.steam = {"pid":42,"status":"running","build":"9218157","folder":"game"}
        d.farm_draft = FarmSettings()
        self.o = Mock(dashboard=d,_pid=42,_game=321)
        self.o._blocked.return_value = False
        self.o._ready.return_value = True
        self.admin = ac.Admin(self.o)
        self.admin.notice = Mock()
        self.token = ((42,123), (11,12,13), (45,46,"level"), 3)
        self.clock = patch.object(ac,"monotonic",return_value=20.)
        self.now = self.clock.start()
        self.addCleanup(self.clock.stop)

    def dispatch(self,line="farm on",token=None):
        self.admin._dispatch(line,token or self.token,42)
        self.now.return_value += .5

    def test_status_works_without_a_player_or_authority(self):
        s = Mock(pid=42)
        with patch.object(ac.live,"_session",return_value=nullcontext(s)) as session, \
                patch.object(ac.live,"in_foreground",return_value=True), \
                patch.object(wc,"command",return_value="bl2 stato"), \
                patch.object(ac.live,"authority") as authority:
            self.assertEqual(ac._read(self.d.steam),("stato",None))
            session.assert_called_once_with("game",serialize=False)
            authority.assert_not_called()
        self.dispatch("stato")
        self.assertIn("Menu",self.admin.notice.show.call_args.args[0])
        self.d._action.assert_not_called()

    def test_focus_and_authority_required(self):
        with patch.object(ac.live,"_session",return_value=nullcontext(Mock(pid=42))), \
                patch.object(ac.live,"in_foreground",return_value=False) as focus, \
                patch.object(wc,"command",return_value="bl2 farm on") as command, \
                patch.object(ac.live,"authority",side_effect=PatchError("ospite")):
            with self.assertRaises(PatchError):
                ac._read(self.d.steam)
            command.assert_not_called()
            focus.return_value = True
            with self.assertRaisesRegex(PatchError,"ospite"):
                ac._read(self.d.steam)

    def test_commands_for_navigation_only_open_selected_page(self):
        for command,page in ac._PAGES.items():
            self.dispatch(command)
            self.d.nav.assert_called_with(page)
        for command in ("farm","deathtrap"):
            self.dispatch(command)
            self.assertEqual(self.d.choose_pack.call_args.args[0].kind,command)
        self.d._action.assert_not_called()

    def test_double_press_matches_session_and_panel_choices(self):
        self.dispatch()
        self.d._action.assert_not_called()
        self.assertIn("×5",self.admin.notice.show.call_args.args[0])
        self.assertIn("armi casuali, altri oggetti Blu+",self.admin.notice.show.call_args.args[0])
        self.dispatch()
        _,prompt,change,choice = self.d._action.call_args.args
        self.assertFalse(prompt)
        self.assertEqual(choice,self.d.farm_draft)
        with patch.object(ac,"_read",return_value=("farm on",self.token)), \
                patch.object(ac.live,"in_foreground",return_value=True):
            change(self.d.steam,choice)
        self.engine.farm.assert_called_once_with(self.d.steam,choice)
        self.engine.gate.assert_not_called()
        self.assertIsNone(self.admin.pending)

    def test_interrupted_or_changed_request_needs_a_new_confirmation(self):
        self.dispatch()
        self.admin.cancel()
        self.dispatch()
        self.d.farm_draft = FarmSettings(loot=1)
        self.dispatch()
        self.now.return_value += 6
        self.dispatch()
        self.dispatch("stato")
        self.dispatch()
        self.dispatch("basta on")
        self.dispatch("basta on",(*self.token[:-1],4))
        self.d._action.assert_not_called()

    def test_unavailable_preview_cannot_confirm(self):
        self.admin.notice.show.return_value = False
        self.dispatch()
        self.dispatch()
        self.d._action.assert_not_called()

    def test_last_check_rejects_stale_command_and_focus_loss(self):
        self.dispatch("basta on")
        self.dispatch("basta on")
        _,_,change,enable = self.d._action.call_args.args
        self.assertTrue(enable)
        with patch.object(ac,"_read",return_value=("farm on",self.token)) as check, \
                patch.object(ac.live,"in_foreground",return_value=False):
            with self.assertRaises(PatchError):
                change(self.d.steam,enable)
            check.return_value = ("basta on",self.token)
            with self.assertRaises(PatchError):
                change(self.d.steam,enable)
        self.engine.gate.assert_not_called()

    def test_active_mod_off_uses_existing_engine_restore(self):
        self.engine.farm_active = True
        self.dispatch("farm off")
        self.dispatch("farm off")
        _,_,change,arg = self.d._action.call_args.args
        self.assertIsNone(arg)
        with patch.object(ac,"_read",return_value=("farm off",self.token)), \
                patch.object(ac.live,"in_foreground",return_value=True):
            change(self.d.steam,arg)
        self.engine.farm.assert_called_once_with(self.d.steam,None)

    def test_no_action_if_already_in_requested_state(self):
        for line in ("farm off","basta off"):
            self.dispatch(line)
            self.dispatch(line)
        self.d._action.assert_not_called()
