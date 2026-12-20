"""Synthetic primary interaction and a fake window queue. No live input."""
from dataclasses import replace
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, call, patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"app"))
from test_mission_map import MapFixture
from deathtrap import PatchError
import mission_keys
import mission_use as use


class Fixture(MapFixture):
    bindings = 0x47000

    def __init__(self):
        super().__init__()
        self.input = self.obj("WillowPlayerInput")
        self.symbol = self.obj("InteractionIconDefinition")
        self.secondary = self.obj("InteractionIconDefinition")
        self.lookup, self.names, self.name_count = self.names,0x48000,6
        for i,key in enumerate(("None","F","MouseButton","G","E","e")):
            addr = 0x49000+0x100*i
            self.put(self.names+4*i,"I",addr)
            raw = (key+chr(0)).encode("utf-16le" if i%2 else "ascii")
            self.memory[addr+16:addr+16+len(raw)] = raw
        self.put(self.pc+0x190,"I",self.actor[1])
        self.put(self.pc+0x76C,"I",self.input)
        self.put(self.input+0x2AC,"III",self.bindings,2,4)
        self.put(self.bindings,"IIIIIIII",1,0,2,0,2,0,3,0)
        self.put(self.manager+0x58,"III",self.stack,0,1)
        self.put(self.pc+0xA4B,"BBBB",1,0,1,0)
        self.put(self.pc+0xCAC,"IIIB3xI",self.symbol,0,0,0,0)
        self.aim(self.source)
        self.marker, = self.scan()

    def aim(self, source):
        for field in (0xCA4,0x11B4):
            self.put(self.pc+field,"II",source,source+0x190)

    def _name(self, ref):
        return self.lookup[ref]

    def ready(self):
        return use.ready(self,self.actor,self.marker)


class InteractionTests(unittest.TestCase):
    def setUp(self):
        self.s = Fixture()

    def test_primary_prompt_for_npc_and_board_uses_only_reads(self):
        s = self.s
        original = bytes(s.memory)
        self.assertIs(use.clear(s,s.actor),True)
        self.assertIs(s.ready(),True)
        self.assertEqual(s.memory,original)
        s.icon(1,s.board,s.other)
        s.aim(s.board)
        self.assertFalse(s.ready())
        self.assertTrue(use.ready(s,s.actor,s.scan()[1]))

    def test_clear_requires_no_target_or_bindings(self):
        s = self.s
        s.put(s.pc+0xCA4,"II",0,0)
        s.put(s.pc+0x76C,"I",0)
        s.put(s.manager+0x58,"III",0,0,0)
        self.assertTrue(use.clear(s,s.actor))
        self.assertFalse(s.ready())

    def test_mismatch_unusable_or_only_secondary_prompt(self):
        s = self.s
        for field,new in ((0xCA4,s.board),(0xCA8,0),(0xCA8,s.source+0x188),
                          (0x11B4,0),(0x11B8,s.board)):
            previous = s._uint(s.pc+field)
            with self.subTest(field=field,new=new):
                s.put(s.pc+field,"I",new)
                self.assertFalse(s.ready())
            s.put(s.pc+field,"I",previous)
        for flags in ((0,1,1,1),(1,1,0,1),(0,1,0,1),(2,0,1,0)):
            s.put(s.pc+0xA4B,"BBBB",*flags)
            self.assertFalse(s.ready())

    def test_payments_unknown_or_missing_icons_are_rejected(self):
        s = self.s
        for icon,override,cost,amount in (
                (s.symbol,0,1,0),(s.symbol,0,0,25),(s.symbol,0,0,0xFFFFFFFF),
                (0,0,0,0),(s.board,0,0,0),(s.symbol,s.side,0,0)):
            with self.subTest(icon=icon,override=override,cost=cost,amount=amount):
                s.put(s.pc+0xCAC,"IIIB3xI",icon,override,0,cost,amount)
                self.assertFalse(s.ready())
        s.put(s.pc+0xCAC,"IIIB3xI",s.symbol,s.secondary,0,0,0)
        self.assertTrue(s.ready())

    def test_paused_typing_shopping_cinematic_respawn_or_injured(self):
        s = self.s
        for address,values in ((s.pc+0x190,(0,s.board)),(s.world+0x418,(1,)),
                              (s.world+0x348,(s.pc,)),(s.pc+0x678,(0x20000,0xA0000,0x800000,0x10000000)),
                              (s.pc+0x67C,(0x100,)),(s.pc+0x690,(1,)),
                              (s.pc+0xAAC,(2,0x80000,0x10000000)),
                              (s.pc+0xAB0,(0x200000,)),(s.pc+0xAB4,(8,)),
                              (s.actor[1]+0x10A4,(8,16,0x10000,0x20000,0x40000)),
                              (s.actor[1]+0x7AA,(1,)),(s.actor[1]+0xB8,(16,))):
            old = s._uint(address)
            for value in values:
                with self.subTest(address=address,value=value):
                    s.put(address,"I",value)
                    self.assertFalse(use.clear(s,s.actor))
                    self.assertFalse(s.ready())
            s.put(address,"I",old)

    def test_active_or_unverified_menu_blocks_every_command(self):
        s = self.s
        for header in ((s.stack,1,1),(s.stack,2,4),(0,0,1),(s.stack,0,129)):
            s.put(s.manager+0x58,"III",*header)
            self.assertFalse(use.clear(s,s.actor))
            self.assertFalse(s.ready())
        s.put(s.manager+0x58,"III",0,0,0)
        s.classes[s.manager] = "OtherManager"
        self.assertFalse(use.clear(s,s.actor))
        self.assertFalse(s.ready())

    def test_passive_echo_allows_selected_missions_but_real_menus_still_block(self):
        s = self.s
        s.classes[s.movie] = "EchoVersionGFxMovie"
        s.put(s.manager+0x58,"III",s.stack,1,1)
        self.assertEqual(use._context(s,s.actor,level_exit=True)[0],s.level)
        s.put(s.pc+0x678,"I",0x80000)
        self.assertEqual(use._context(s,s.actor,level_exit=True)[0],s.level)
        self.assertTrue(use.clear(s,s.actor))
        self.assertTrue(s.ready())
        for field,flag in ((s.movie+0x1D8,0x20),(s.movie+0xC8,0x100),(s.movie+0xC8,0x2000),
                           (s.actor[1]+0x10A4,0x4000),(s.actor[1]+0x10A4,0x8000)):
            before = s._uint(field)
            s.put(field,"I",flag)
            self.assertFalse(use.clear(s,s.actor))
            self.assertFalse(s.ready())
            s.put(field,"I",before)

    def test_exit_rejects_replaced_echo_or_changed_screen_count_during_read(self):
        s = self.s
        s.classes[s.movie] = "EchoVersionGFxMovie"
        read = s._uint
        for field,value in ((s.stack,s.board),(s.manager+0x5C,2)):
            s.put(s.manager+0x58,"III",s.stack,1,2)
            s.put(s.stack,"I",s.movie)

            def change(addr):
                if addr == s.movie+0x1D8:
                    s.put(field,"I",value)
                return read(addr)

            with self.subTest(field=field), patch.object(s,"_uint",side_effect=change):
                with self.assertRaises(PatchError):
                    use._context(s,s.actor,level_exit=True)

    def test_key_rebound_from_or_to_e_in_first_or_last_record(self):
        s = self.s
        for index in (4,5):  # ANSI E, UTF-16 lowercase e
            for offset in (0,8,16,24):
                old = s._uint(s.bindings+offset)
                with self.subTest(index=index,offset=offset):
                    s.put(s.bindings+offset,"I",index)
                    self.assertFalse(s.ready())
                s.put(s.bindings+offset,"I",old)
        s.put(s.input+0x2AC,"III",0,0,0)
        self.assertTrue(s.ready())

    def test_unrecognized_or_incomplete_key_bindings_fail_closed(self):
        s = self.s
        for field,value in ((s.pc+0x76C,0),(s.input+0x78+4,1),(s.input+0x2AC,0),
                            (s.input+0x2B0,5),(s.input+0x2B4,0xFFFFFFFF),
                            (s.bindings,s.name_count),(s.names+4,0),
                            (s.bindings+4,1),(s.bindings+28,1)):
            old = s._uint(field)
            with self.subTest(field=field):
                s.put(field,"I",value)
                self.assertFalse(s.ready())
            s.put(field,"I",old)

    def test_wrong_player_offer_wrong_source_or_already_started_mission(self):
        s = self.s
        for marker in (None,object(),replace(s.marker,level=s.world),replace(s.marker,mission=s.plot),
                       replace(s.marker,source=s.board),replace(s.marker,title="Altra missione")):
            self.assertFalse(use.ready(s,s.actor,marker))
        self.assertFalse(use.ready(s,(s.pc,s.board,s.world),s.marker))
        s.journal((s.side,1,1))
        self.assertFalse(s.ready())

    def test_changes_during_offer_check_revoke_readiness(self):
        s = self.s
        for field,value in ((s.pc+0xCA4,s.board),(s.pc+0xCB0,s.secondary),(s.pc+0xCB8,1),
                            (s.world+0x348,s.pc),(s.manager+0x5C,1),(s.bindings+24,4),
                            (s.bindings+24,1)):
            old = s._uint(field)

            def change(*_):
                s.put(field,"I",value)
                return (s.marker,)

            with self.subTest(field=field,value=value), patch.object(use.mission_map,"available",side_effect=change):
                self.assertFalse(s.ready())
            s.put(field,"I",old)

    def test_read_failure_or_session_change_never_reports_ready(self):
        s = self.s
        with patch.object(s,"player",side_effect=PatchError("Sessione cambiata")):
            self.assertFalse(use.clear(s,s.actor))
            self.assertFalse(s.ready())
        with patch.object(s,"_read",side_effect=OSError("Lettura fallita")):
            self.assertFalse(use.clear(s,s.actor))
            self.assertFalse(s.ready())

    def test_only_fake_queue_receives_e_and_held_e_prevents_input(self):
        user = Mock(spec=["GetForegroundWindow","GetWindowThreadProcessId","GetAsyncKeyState","PostMessageW"])
        user.GetForegroundWindow.return_value = 0x1234
        user.GetAsyncKeyState.return_value = 0
        user.PostMessageW.return_value = 1

        def owner(_,result):
            result._obj.value = 42
            return 82

        user.GetWindowThreadProcessId.side_effect = owner
        with patch.object(mission_keys.ct,"WinDLL",return_value=user,create=True):
            keys = mission_keys.MissionKeys(42)
            keys.press("use")
            self.assertEqual(user.PostMessageW.call_args_list,[
                call(0x1234,0x100,0x45,0x00120001),call(0x1234,0x101,0x45,0xC0120001)])
            user.PostMessageW.reset_mock()
            user.GetAsyncKeyState.side_effect = lambda key: -32768 if key==0x45 else 0
            for action in ("use","accept"):
                with self.assertRaises(PatchError):
                    keys.press(action)
            user.PostMessageW.assert_not_called()
