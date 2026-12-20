"""Synthetic two-player exit. No real process, keyboard or network."""
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock,patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"app"))
from test_host_teleport import TravelSession
import party_exit as ex
from deathtrap import PatchError


class ExitTests(unittest.TestCase):
    def setUp(self):
        self.s = s = TravelSession()
        self.steam = dict(pid=s.pid,folder="fixture",status="running",build="9218157",role="host")
        self.enterContext(patch.object(ex.live,"_session",side_effect=s.session))
        self.focus = self.enterContext(patch.object(ex.live,"in_foreground",return_value=True))
        self.enterContext(patch.object(ex.tp,"_process",side_effect=lambda s:s.identity))
        self.real_bind = ex.mission_use._bindings
        self.real_prompt = ex.mission_use._prompt
        self.bind = self.enterContext(patch.object(ex.mission_use,"_bindings"))
        self.prompt = self.enterContext(patch.object(ex.mission_use,"_prompt"))
        self.keys = self.enterContext(patch.object(ex,"MissionKeys")).return_value
        self.stop = Mock()
        self.stop.wait.return_value = self.stop.is_set.return_value = False
        self.game = game = s.add("WillowCoopGameInfo")
        self.station = station = s.add("LevelTravelStation")
        source = s.add("LevelTravelStationDefinition")
        dest = s.add("LevelTravelStationDefinition")
        pri_cls = s.add("Class","WillowGame.WillowPlayerReplicationInfo")
        for name,offset,mask in (("bGFxMenuOpen",0x3D2,0),("bIsSaving",0x3DC,0x20),
                                 ("bSaveGameLoaded",0x3DC,0x10)):
            previous = s._uint(pri_cls+0x4C)
            prop=s.field(pri_cls,name,"BoolProperty" if mask else "ByteProperty",offset)
            s.memory[prop+0x3C]=previous
            s.memory[prop+0x44]=1 if not mask else 4
            s.memory[prop+0x80]=mask
        s.memory.update({s.world+0x398:game,s.pri+0x34:pri_cls,s.guest+0x34:pri_cls,
                         s.pri+0x3DC:0x50,s.guest+0x3DC:0x10,s.guest+ex._MENU:1,
                         s.pc+0xCA4:station,s.pc+0x7F8:512.,station+0xE0:s.world,
                         station+0x28:s.level,station+0x424:source,source+0x78:dest})
        s.fill(station+0x60,(80.,150.,200.))
        self.enterContext(patch.object(ex.stations,"_label",return_value="Southern Shelf"))
        self.s._put = self.write
        self.timer = 0.
        def clock():
            self.timer += .05
            return self.timer
        self.enterContext(patch.object(ex.time,"monotonic",side_effect=clock))

    def write(self,handle,addr,data,size,written):
        s=self.s
        self.assertTrue(s.change)
        self.assertIs(handle,s.handle)
        self.assertEqual((addr,len(data),size),(s.guest+ex._MENU,1,1))
        s.memory[addr]=data[0]
        s.writes.append(data[0])
        written._obj.value=1
        return True

    def preview(self):
        text,ticket = ex.inspect(self.steam)
        self.assertIsNotNone(ticket,text)
        self.assertFalse(self.s.writes)
        self.keys.press.assert_not_called()
        return ticket

    def test_exact_exit_one_local_use_then_restore_if_still_in_level(self):
        ticket = self.preview()
        self.assertEqual((ticket.label,ticket.source,ticket.level),("Southern Shelf",self.station,self.s.level))
        before = self.s.memory.copy()
        self.keys.press.side_effect=lambda key:self.assertEqual(self.s.writes,[0])
        ex.attempt(self.steam,ticket,self.stop)
        self.keys.press.assert_called_once_with("use")
        self.assertEqual(self.s.writes,[0,1])
        self.assertEqual(self.s.memory,before)

    def test_clear_group_needs_no_write_handle(self):
        self.s.memory[self.s.guest+ex._MENU]=0
        ex.attempt(self.steam,self.preview(),self.stop)
        self.keys.press.assert_called_once_with("use")
        self.assertFalse(self.s.writes or any(self.s.calls))

    def test_real_exit_prompt_with_passive_echo_while_teammate_is_in_menu(self):
        # Exercise the real bindings, prompt and context through both public entry points.
        self.bind.side_effect = self.real_bind
        self.prompt.side_effect = self.real_prompt
        s = self.s
        manager = s.add("WillowGFxUIManager")
        movie = s.add("EchoVersionGFxMovie")
        menu = s.add("StatusMenuExGFxMovie")
        stack = 0x14000
        s.memory.update({s.pc+0x678:0x80000,s.pc+0x76C:s.add("WillowPlayerInput"),
                         s.pc+0x11C8:manager,manager+0x40:s.pc,stack:movie,stack+4:menu,
                         movie+0x260:s.pc,s.pc+0xA4B:1,s.pc+0xA4D:1,
                         s.pc+0xCAC:s.add("InteractionIconDefinition")})
        s.fill(manager+0x58,(stack,1,2))
        for offset in (0xCA4,0x11B4):
            s.fill(s.pc+offset,(self.station,self.station+0x190))
        # The word-based fixture treats padding as a field. Here "B3x" occupies one word.
        unpack = s._unpack
        def read(fmt,addr):
            return unpack("IIIII" if fmt=="IIIB3xI" else fmt,addr)
        self.enterContext(patch.object(s,"_unpack",side_effect=read))
        ticket = self.preview()
        self.assertEqual(ticket.menus,(s.guest,))
        self.assertTrue(self.prompt.call_args.kwargs["level_exit"])
        with self.assertRaises(PatchError):
            self.real_prompt(s,ticket.identity[1:4],ticket)
        for addr,value in ((s.pc+0x678,0xA0000),(s.world+0x348,s.pc),(s.pc+0xAAC,2),
                           (s.pc+0x678,0x880000),(s.pc+0x67C,0x100),(s.pc+0x690,1),
                           (s.pawn+0x10A4,0x8000),(s.pri+ex._MENU,1),
                           (movie+0x1D8,0x20),(movie+0xC8,0x100),(movie+0xC8,0x2000),
                           (movie+0x20,s._uint(menu+0x20)),(manager+0x5C,2),(stack,menu),(stack,0),
                           (s.pc+0x11B4,s.other),(s.pc+0xA4D,0),(s.pc+0xCB8,1)):
            with self.subTest(field=addr,value=value),patch.dict(s.memory,{addr:value}):
                self.assertIsNone(ex.inspect(self.steam)[1])
                with self.assertRaises(PatchError):
                    ex.attempt(self.steam,ticket,self.stop)
        self.assertFalse(s.writes)
        self.keys.press.assert_not_called()
        original = s.memory.copy()
        ex.attempt(self.steam,ticket,self.stop)
        self.keys.press.assert_called_once_with("use")
        self.assertEqual(s.writes,[0,1])
        self.assertEqual(s.memory,original)

    def test_refuse_guest_invalid_exit_and_busy_groups_even_after_confirmation(self):
        s=self.s
        ticket=self.preview()
        for addr,v in ((s.world+0x370,3),(s.pc+0x190,s.other),(s.gri+0x1C8,1),
                       (s.guest+0x3DC,0x30),(s.guest+0x3D0,1),(s.ally+0x15F0,1),
                       (s.ally+0x1720,1),(s.ally+0xAB8,0x100),(s.gri+0x310,1),
                       (s.world+0x418,1),(s.pc+0xCA4,s.other),(s.pri+ex._MENU,1),
                       (self.station+0x60,9999.),(self.game+0x48C,2),(self.game+0x4A4,s.ally)):
            with self.subTest(addr=addr),patch.dict(s.memory,{addr:v}):
                self.assertIsNone(ex.inspect(self.steam)[1])
                with self.assertRaises(PatchError):
                    ex.attempt(self.steam,ticket,self.stop)
        with patch.dict(self.steam,role="guest"):
            self.assertIsNone(ex.inspect(self.steam)[1])
            with self.assertRaises(PatchError):
                ex.attempt(self.steam,ticket,self.stop)
        self.assertFalse(s.writes)
        self.keys.press.assert_not_called()

    def test_cancel_or_changed_menu_before_attempt(self):
        ticket=self.preview()
        self.stop.wait.return_value=True
        ex.attempt(self.steam,ticket,self.stop)
        self.stop.wait.return_value=False
        self.s.memory[self.s.guest+ex._MENU]=0
        with self.assertRaises(PatchError):
            ex.attempt(self.steam,ticket,self.stop)
        self.assertFalse(self.s.writes)
        self.keys.press.assert_not_called()

    def test_rebound_input_and_missing_focus(self):
        ticket=self.preview()
        self.bind.side_effect=PatchError("Uso assegnato a un altro tasto.")
        with self.assertRaises(PatchError):
            ex.attempt(self.steam,ticket,self.stop)
        self.focus.return_value=False
        ex.attempt(self.steam,ticket,self.stop)
        self.assertFalse(self.s.writes)
        self.keys.press.assert_not_called()

    def test_prompt_changed_after_last_check_restores_only_the_original_flag(self):
        ticket=self.preview()
        self.prompt.side_effect=[None,None,PatchError("Uscita cambiata")]
        with self.assertRaises(PatchError):
            ex.attempt(self.steam,ticket,self.stop)
        self.assertEqual(self.s.writes,[0,1])
        self.keys.press.assert_not_called()

    def test_uncertain_input_never_retried_and_no_writes_on_new_map(self):
        ticket=self.preview()
        def travel(key):
            self.s.memory[self.s.world+0x420]=0
        self.keys.press.side_effect=travel
        ex.attempt(self.steam,ticket,self.stop)
        self.keys.press.assert_called_once_with("use")
        self.assertEqual(self.s.writes,[0])

    def test_failed_input_restores_on_same_map(self):
        ticket=self.preview()
        self.keys.press.side_effect=PatchError("Invio non riuscito")
        with self.assertRaises(PatchError):
            ex.attempt(self.steam,ticket,self.stop)
        self.keys.press.assert_called_once_with("use")
        self.assertEqual(self.s.writes,[0,1])
