"""Synthetic two-player exit. No real process, keyboard or network."""
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock,patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"app"))
from test_host_teleport import TravelSession
import party_exit as ex
import party_size
from deathtrap import PatchError


class ExitTests(unittest.TestCase):
    def setUp(self):
        self.s = s = TravelSession()
        self.steam = dict(pid=s.pid,folder="fixture",status="running",build="9218157",role="host")
        self.sessions = self.enterContext(patch.object(ex.live,"_session",side_effect=s.session))
        self.focus = self.enterContext(patch.object(ex.live,"in_foreground",return_value=True))
        self.enterContext(patch.object(ex.tp,"_process",side_effect=lambda s:s.identity))
        self.real_bind = ex.mission_use._bindings
        self.real_prompt = ex.mission_use._prompt
        self.bind = self.enterContext(patch.object(ex.mission_use,"_bindings"))
        self.prompt = self.enterContext(patch.object(ex.mission_use,"_prompt"))
        self.keys = self.enterContext(patch.object(ex,"MissionKeys")).return_value
        self.down = self.enterContext(patch.object(ex,"_use_down",create=True,return_value=False))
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

    def test_e_in_native_console_never_requests_travel(self):
        self.steam["console_f6"] = True
        with patch.object(ex.willow_console,"closed",return_value=False):
            with self.assertRaisesRegex(PatchError,"F6"):
                ex._snapshot(self.s,self.steam)
            self.assertEqual(ex.attempt_key(self.steam,self.stop,ex.time.monotonic()),"")
            self.keys.press.assert_not_called()

    def test_key_only_retries_after_release_for_an_exit_blocked_by_guest_menu(self):
        before = self.s.memory.copy()
        def held():
            if self.down.call_count <= 2:
                self.assertFalse(self.s.writes)
                self.keys.press.assert_not_called()
            return self.down.call_count == 1
        self.down.side_effect = held
        def use(key):
            self.assertGreaterEqual(self.down.call_count,2)
            self.assertEqual(self.s.writes,[0])
        self.keys.press.side_effect = use
        ex.attempt_key(self.steam,self.stop,self.timer)
        self.keys.press.assert_called_once_with("use")
        first,final = self.sessions.call_args_list
        self.assertEqual(first.kwargs,{"serialize":False})
        self.assertEqual(final.kwargs,{"change":True})
        self.assertEqual(self.s.writes,[0,1])
        self.assertEqual(self.s.memory,before)

    def test_key_preserves_ordinary_use_outside_a_blocked_host_exit(self):
        s = self.s
        for field,value in ((s.guest+ex._MENU,0),(s.pc+0xCA4,0),(s.pc+0xCA4,s.other),
                            (s.pri+ex._MENU,1),(s.world+0x370,3),(self.game+0x48C,2),
                            (self.game+0x4A4,s.pc),(s.world+0x418,1)):
            with self.subTest(field=field,value=value), patch.dict(s.memory,{field:value}):
                self.assertEqual(ex.attempt_key(self.steam,self.stop,self.timer),"")
        with patch.dict(self.steam,role="guest"):
            self.assertEqual(ex.attempt_key(self.steam,self.stop,self.timer),"")
        self.focus.return_value = False
        self.assertEqual(ex.attempt_key(self.steam,self.stop,self.timer),"")
        self.focus.return_value = True
        self.assertEqual(ex.attempt_key(self.steam,self.stop,self.timer-60),"")
        self.assertFalse(s.writes)
        self.keys.press.assert_not_called()

    def test_key_never_retries_a_long_press(self):
        self.down.return_value = True
        try:
            ex.attempt_key(self.steam,self.stop,self.timer)
        except PatchError:
            pass
        self.down.assert_called()
        self.assertFalse(self.s.writes)
        self.keys.press.assert_not_called()

    def test_key_second_physical_press_cancels_the_previous_attempt(self):
        self.down.side_effect = lambda:self.down.call_count == 2
        self.assertEqual(ex.attempt_key(self.steam,self.stop,self.timer),"")
        self.assertGreaterEqual(self.down.call_count,2)
        self.assertFalse(self.s.writes)
        self.keys.press.assert_not_called()

    def test_key_rechecks_same_exit_focus_role_and_native_travel_after_release(self):
        s = self.s
        # Both stations are valid and have the same visible name.
        other = s.add("LevelTravelStation")
        s.memory.update({other+0xE0:s.world,other+0x28:s.level,other+0x424:s._uint(self.station+0x424)})
        s.fill(other+0x60,(95.,110.,195.))
        for event,updates in (
                ("aim",{s.pc+0xCA4:other}), ("menu closed",{s.guest+ex._MENU:0}),
                ("host menu",{s.pri+ex._MENU:1}), ("guest",{s.world+0x370:3}),
                ("countdown",{self.game+0x48C:2}), ("native exit",{self.game+0x4A4:s.pc}),
                ("focus",{}), ("cancel",{})):
            with self.subTest(event=event),patch.dict(s.memory):
                self.down.reset_mock()
                self.focus.return_value = True
                self.stop.is_set.return_value = self.stop.wait.return_value = False
                def release():
                    if self.down.call_count == 1:
                        return True
                    s.memory.update(updates)
                    if event == "focus":
                        self.focus.return_value = False
                    if event == "cancel":
                        self.stop.is_set.return_value = self.stop.wait.return_value = True
                    return False
                self.down.side_effect = release
                try:
                    ex.attempt_key(self.steam,self.stop,self.timer)
                except PatchError:
                    pass
                self.assertGreaterEqual(self.down.call_count,2)
                self.assertFalse(s.writes)
                self.keys.press.assert_not_called()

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

    def test_authorized_fifth_member_checked_for_saves_and_menu_restored(self):
        s = self.s
        for i in range(2,5):
            pri = s.add("WillowPlayerReplicationInfo")
            pc = s.add("WillowPlayerController")
            pawn = s.add("WillowPlayerPawn")
            s.add("Padding")  # The fixture stride is smaller than the pawn's 0x10A4 field.
            s.memory.update({0x12000+4*i:pri,pri+0xA4:pc,pri+0xE0:s.world,
                             pri+0x34:s._uint(s.pri+0x34),pri+0x3DC:0x10,
                             pc+0x194:pri,pc+0x190:pawn,pc+0xE0:s.world,
                             pawn+0x1B0:pc,pawn+0x3EC:pri,pawn+0xE0:s.world})
        s.memory.update({s.gri+0x1C8:5,s.gri+0x1CC:5})
        # Put the only open menu in slot five.
        s.memory[0x12004],s.memory[0x12010] = pri,s.guest
        self.assertIsNone(ex.inspect(self.steam)[1])
        with patch.object(party_size,"_host",((s.pc,s.world,s.gri),5)):
            ticket = self.preview()
            self.assertEqual(len(ticket.members),5)
            self.assertEqual(ticket.members[-1][0],s.guest)
            self.assertEqual(ticket.menus,((s.guest,1),))
            with patch.dict(s.memory,{s.guest+0x3DC:0x30}):
                self.assertIsNone(ex.inspect(self.steam)[1])
            before = s.memory.copy()
            ex.attempt(self.steam,ticket,self.stop)
            self.keys.press.assert_called_once_with("use")
            self.assertEqual(s.writes,[0,1])
            self.assertEqual(s.memory,before)
        with self.assertRaises(PatchError):
            ex.attempt(self.steam,ticket,self.stop)
        self.keys.press.assert_called_once_with("use")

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
        self.assertEqual(ticket.menus,((s.guest,1),))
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

    def test_sanctuary_idle_arrival_station_and_nested_guest_menu(self):
        s = self.s
        s.memory[self.game+0x4A0] = s._uint(self.station+0x424)
        s.memory[s.guest+ex._MENU] = 2
        before = s.memory.copy()
        ticket = ex.capture_key(self.steam,s.pc)
        self.assertEqual(ticket,self.preview())
        self.assertEqual(ticket.menus,((s.guest,2),))
        self.assertFalse(s.writes)
        self.down.side_effect = [True,False]
        self.keys.press.side_effect = lambda key:self.assertEqual(s.writes,[0])
        ex.intercepted(self.steam,ticket,self.stop,self.timer)
        self.assertEqual(s.writes,[0,2])
        self.keys.press.assert_called_once_with("use")
        self.assertEqual(s.memory,before)

    def fast_station(self):
        # Native UI on the host. A rejected trip has left a different station
        # and the host in GameInfo, but only the ordinary Timer is running.
        s = self.s
        s._refresh_tables = Mock()
        self.manager = s.add("WillowGFxUIManager")
        self.movie = s.add("FastTravelStationGFxMovie")
        self.terminal = s.add("FastTravelStation")
        self.source = s.add("FastTravelStationDefinition")
        self.arrival = s.add("FastTravelStationDefinition")
        self.old = s.add("FastTravelStationDefinition")
        s.memory.update({s.pc+0xCA4:0,s.pc+0x11C8:self.manager,s.pc+0x1598:self.movie,
                         self.movie+0x260:s.pc,self.movie+0x1FC:self.terminal,
                         self.terminal+0xE0:s.world,self.terminal+0x28:s.level,
                         self.terminal+0x424:self.source,s.pri+ex._MENU:1,
                         self.game+0x4A0:self.old,self.game+0x4A4:s.pc})
        s.fill(self.terminal+0x60,(361.,20.,90.))
        s.fill(self.manager+0x58,(0x14000,1,2))
        s.memory[0x14000] = self.movie
        s.fill(self.movie+0x46C,(0x15000,4,8))
        s.fill(0x15000,(0,self.source,self.arrival,self.old))
        s.fill(self.game+0xAC,(0x16000,1,4))
        self.timer_name = self.enterContext(patch.object(ex.mission_use,"_key",return_value="timer"))
        self.confirm = self.steam,s.pc,self.movie,2,self.arrival

    def test_station_uses_only_the_chosen_row_and_leaves_the_host_screen_intact(self):
        self.fast_station()
        s = self.s
        s.memory[s.guest+ex._MENU] = 2
        with self.assertRaises(PatchError):
            ex._team(s,ex.tp._world(s,shared=True)[0])
        before = s.memory.copy()
        ticket = ex.prepare_station(*self.confirm)
        self.assertEqual(ticket.station[4:],(self.arrival,))
        self.assertEqual(ticket.menus,((s.guest,2),))
        self.assertEqual(s.writes,[0])
        self.assertEqual(s._uint(s.pri+ex._MENU),1)
        arm = Mock()
        def wait(_):
            self.assertEqual(s.writes,[0])
            if self.stop.wait.call_count<=4:
                arm.assert_not_called()
            if self.stop.wait.call_count==2:
                s.memory.update({self.game+0x48C:4,self.game+0x4A0:self.arrival})
            if self.stop.wait.call_count==3:
                s.memory.update({s.pri+ex._MENU:0,s.pc+0x1598:0,self.manager+0x5C:0})
            if self.stop.wait.call_count==5:
                arm.assert_called_once_with(ticket)
                s.memory[s.world+0x418]=1
            return False
        self.stop.wait.side_effect = wait
        self.assertIn("Caricamento",ex.watch_station(self.steam,ticket,self.stop,arm))
        arm.assert_called_once_with(ticket)
        ex.restore_station(self.steam,ticket)
        self.assertEqual(s.writes,[0,2])
        self.assertEqual(s._uint(s.guest+ex._MENU),before[s.guest+ex._MENU])
        self.keys.press.assert_not_called()
        self.prompt.assert_not_called()

    def test_station_does_not_accelerate_while_host_animation_or_flag_remains(self):
        self.fast_station()
        s = self.s
        ticket = ex.prepare_station(*self.confirm)
        arm = Mock()
        s.memory.update({self.game+0x48C:4,self.game+0x4A0:self.arrival})
        echo = s.add("EchoVersionGFxMovie")
        def wait(_):
            i = self.stop.wait.call_count
            if i<=9:
                arm.assert_not_called()
            if i==3:
                s.memory[0x14000] = echo
            if i==4:
                s.memory[s.pc+0x1598] = 0
            if i==6:
                s.memory[s.pri+ex._MENU] = 0
            if i==7:
                s.memory[s.pri+ex._MENU] = 1
            if i==8:
                s.memory[s.pri+ex._MENU] = 0
            return i==10
        self.stop.wait.side_effect = wait
        ex.watch_station(self.steam,ticket,self.stop,arm)
        arm.assert_called_once_with(ticket)
        ex.restore_station(self.steam,ticket)
        self.assertEqual(s.writes,[0,1])

    def test_station_countdown_keeps_native_speed_when_host_never_closes(self):
        self.fast_station()
        ticket = ex.prepare_station(*self.confirm)
        arm = Mock()
        self.s.memory.update({self.game+0x48C:4,self.game+0x4A0:self.arrival})
        self.stop.wait.side_effect = lambda _:self.stop.wait.call_count>12
        ex.watch_station(self.steam,ticket,self.stop,arm)
        ex.restore_station(self.steam,ticket)
        arm.assert_not_called()
        self.assertEqual(self.s.writes,[0,1])

    def test_new_echo_object_beyond_initial_table_is_verified_after_station_closes(self):
        self.fast_station()
        s = self.s
        ticket = ex.prepare_station(*self.confirm)
        arm = Mock()
        limit = s.count
        original = s._object
        def bounded(i):
            if i>=limit:
                raise PatchError("Dati di gioco non riconosciuti.")
            return original(i)
        def refresh():
            nonlocal limit
            limit = s.count
        s._object = bounded
        s._refresh_tables.side_effect = refresh
        def wait(_):
            i = self.stop.wait.call_count
            if i==1:
                s.memory.update({self.game+0x48C:5,self.game+0x4A0:self.arrival})
            if i==3:
                s.memory.update({s.pri+ex._MENU:0,s.pc+0x1598:0,0x14000:s.add("EchoVersionGFxMovie")})
                with self.assertRaisesRegex(PatchError,"Dati di gioco"):
                    ex._station_closed(s,s.pc,self.movie)
            if i==4:
                arm.assert_not_called()
            return i==5
        self.stop.wait.side_effect = wait
        ex.watch_station(self.steam,ticket,self.stop,arm)
        arm.assert_called_once_with(ticket)
        ex.restore_station(self.steam,ticket)
        self.assertEqual(s.writes,[0,1])
        self.keys.press.assert_not_called()

    def test_ui_changed_mid_read_needs_two_good_reads_without_a_second_travel(self):
        self.fast_station()
        s = self.s
        ticket = ex.prepare_station(*self.confirm)
        arm = Mock()
        s.memory.update({self.game+0x48C:4,self.game+0x4A0:self.arrival,
                         s.pri+ex._MENU:0,s.pc+0x1598:0,self.manager+0x5C:0})
        def wait(_):
            step = self.stop.wait.call_count
            if step<=3:
                arm.assert_not_called()
            return step==4
        self.stop.wait.side_effect = wait
        with patch.object(ex,"_station_closed",side_effect=[True,PatchError("ECHO"),True,True]):
            ex.watch_station(self.steam,ticket,self.stop,arm)
        arm.assert_called_once_with(ticket)
        ex.restore_station(self.steam,ticket)
        self.assertEqual(s.writes,[0,1])
        self.keys.press.assert_not_called()

    def test_refresh_reads_both_array_headers_and_rejects_bad_limits(self):
        session = object.__new__(ex.live._Session)
        session.base = 0x400000
        session._name = lambda obj:{1:"Core",2:"Object"}[obj]
        session._uint = lambda p:{0x201000:1,0x201008:2}[p]
        session._unpack = Mock(side_effect=[(0x101000,2000,3000),(0x201000,7000,7500)])
        session._refresh_tables()
        self.assertEqual((session.name_count,session.count),(2000,7000))
        self.assertEqual(session._object(2),2)
        for names,objects in (((1,2000,1999),(2,7000,8000)),((1,2000,3000),(2,7000,6999))):
            session._unpack.side_effect = [names,objects]
            with self.assertRaises(PatchError):
                session._refresh_tables()
            self.assertEqual((session.names,session.objects),(0x101000,0x201000))

    def test_station_waits_for_third_person_view_to_finish_after_ui_disappears(self):
        self.fast_station()
        s = self.s
        ticket = ex.prepare_station(*self.confirm)
        arm = Mock()
        s.memory.update({self.game+0x48C:4,self.game+0x4A0:self.arrival,
                         s.pri+ex._MENU:0,s.pc+0x1598:0,self.manager+0x5C:0})
        self.stop.wait.side_effect = lambda _:self.stop.wait.call_count>=6
        for field,value in ((s.pc+0xAAC,0x10),(s.pawn+0x10A4,0x4000),(s.pawn+0x10A4,0x8000)):
            self.stop.wait.reset_mock()
            with patch.dict(s.memory,{field:value}):
                ex.watch_station(self.steam,ticket,self.stop,arm)
            arm.assert_not_called()
        ex.restore_station(self.steam,ticket)
        self.assertEqual(s.writes,[0,1])

    def test_headers_other_controllers_and_invalid_stations_never_mask_a_guest(self):
        self.fast_station()
        s = self.s
        for pc,movie,index,dest in (
                (s.ally,self.movie,2,self.arrival),(s.pc,self.movie,0,0),
                (s.pc,self.movie,1,self.source),(s.pc,self.movie,-1,self.old),
                (s.pc,self.movie,4,self.arrival),(s.pc,self.movie,2,self.old)):
            with self.assertRaises(PatchError):
                ex.prepare_station(self.steam,pc,movie,index,dest)
        for field,value in ((self.manager+0x5C,2),(0x14000,s.pc),(self.movie+0x260,s.ally),
                            (s.pc+0x1598,0),(self.movie+0x3CC,2),(s.pri+ex._MENU,2),
                            (self.terminal+0x60,920.),(self.terminal+0xB8,4),
                            (self.arrival+0x74,2),(self.game+0x4A4,s.ally),
                            (self.game+0x48C,1),(self.game+0x490,1),(self.game+0x494,1),
                            (s.world+0x370,3),(s.world+0x418,1),
                            (s.guest+0x3DC,0x30),(s.ally+0x15F0,1),(s.gri+0x310,1)):
            with self.subTest(field=field),patch.dict(s.memory,{field:value}),self.assertRaises(PatchError):
                ex.prepare_station(*self.confirm)
        for name in ("travelcountdown","travelpostcountdown"):
            self.timer_name.return_value = name
            with self.assertRaises(PatchError):
                ex.prepare_station(*self.confirm)
        self.assertFalse(s.writes)
        self.keys.press.assert_not_called()

    def test_station_revalidates_before_returning_to_native_activation(self):
        self.fast_station()
        def change(*args):
            ok = self.write(*args)
            self.s.memory[0x15008] = self.old
            return ok
        self.s._put = change
        with self.assertRaises(PatchError):
            ex.prepare_station(*self.confirm)
        self.assertEqual(self.s.writes,[0,1])
        self.keys.press.assert_not_called()

    def test_station_timeout_restores_without_retry_and_does_not_accelerate_another_trip(self):
        self.fast_station()
        s = self.s
        arm = Mock()
        ticket = ex.prepare_station(*self.confirm)
        self.assertIn("Nessun conto",ex.watch_station(self.steam,ticket,self.stop,arm))
        ex.restore_station(self.steam,ticket)
        self.assertEqual(s.writes,[0,1])
        for field,other in ((self.game+0x4A0,self.old),(self.game+0x4A4,s.ally),
                            (self.game+0x4A0,0),(0x14000,s.pc)):
            with patch.dict(s.memory):
                ticket = ex.prepare_station(*self.confirm)
                s.memory[self.game+0x48C] = 4
                s.memory[self.game+0x4A0] = self.arrival
                s.memory[field] = other
                with self.assertRaises(PatchError):
                    ex.watch_station(self.steam,ticket,self.stop,arm)
                ex.restore_station(self.steam,ticket)
                self.assertEqual(s.writes[-2:],[0,1])
        self.keys.press.assert_not_called()
        arm.assert_not_called()

    def test_station_never_writes_to_another_level_or_over_a_new_guest_menu(self):
        self.fast_station()
        s = self.s
        for field,value in ((s.guest+ex._MENU,2),(s.world+0x420,s.layer)):
            with patch.dict(s.memory):
                s.writes.clear()
                ticket = ex.prepare_station(*self.confirm)
                s.memory[field] = value
                ex.restore_station(self.steam,ticket)
                self.assertEqual(s.writes,[0])
                self.assertEqual(s.memory[field],value)

    def test_station_without_guest_menus_and_direct_exit_after_failed_station(self):
        self.fast_station()
        s = self.s
        s.memory[s.guest+ex._MENU] = 0
        ticket = ex.prepare_station(*self.confirm)
        self.assertFalse(ticket.menus)
        arm = Mock()
        with patch.dict(s.memory,{self.game+0x48C:4,self.game+0x4A0:self.arrival,
                                  s.pri+ex._MENU:0,s.pc+0x1598:0,self.manager+0x5C:0}):
            ex.watch_station(self.steam,ticket,self.stop,arm)
        arm.assert_called_once_with(ticket)
        ex.restore_station(self.steam,ticket)
        s.memory.update({s.pri+ex._MENU:0,s.pc+0xCA4:self.station})
        self.assertEqual(ex.capture_key(self.steam,s.pc).idle_station,self.old)
        self.assertFalse(s.writes)
        self.keys.press.assert_not_called()

    def test_new_travel_or_change_of_menu_after_preflight_never_replayed(self):
        s = self.s
        ticket = ex.capture_key(self.steam,s.pc)
        for field,value in ((s.guest+ex._MENU,2),(s.guest+ex._MENU,0),
                            (s.pc+0xCA4,0),(self.game+0x4A0,s._uint(self.station+0x424)),
                            (self.game+0x490,1),(self.game+0x494,1),(self.game+0x498,1),
                            (self.game+0x49C,1),(self.game+0x4A4,s.ally)):
            with self.subTest(field=field),patch.dict(s.memory,{field:value}):
                with self.assertRaises(PatchError):
                    ex.intercepted(self.steam,ticket,self.stop,self.timer)
        self.down.return_value = True
        with self.assertRaisesRegex(PatchError,"scaduto"):
            ex.intercepted(self.steam,ticket,self.stop,self.timer)
        self.assertFalse(s.writes)
        self.keys.press.assert_not_called()

    def test_no_interception_on_unrelated_uses_or_unsafe_state(self):
        s = self.s
        for field,value in ((s.pc+0xCA4,0),(s.pc+0xCA4,s.other)):
            with patch.dict(s.memory,{field:value}):
                self.assertIsNone(ex.capture_key(self.steam,s.pc))
        for field,value in ((s.guest+ex._MENU,3),(s.guest+0x3DC,0x30),
                            (self.game+0x4A0,s.pc),(s.ally+0x15F0,1)):
            with patch.dict(s.memory,{field:value}),self.assertRaises(PatchError):
                ex.capture_key(self.steam,s.pc)
        self.assertFalse(s.writes)
        self.keys.press.assert_not_called()

    def test_fast_timer_only_armed_once_during_verified_native_countdown(self):
        s = self.s
        s.memory[s.guest+ex._MENU] = 0
        ticket = ex.capture_key(self.steam,s.pc)
        arm = Mock()
        s.memory.update({self.game+0x48C:4,self.game+0x4A0:ticket.station[5]})
        ex.intercepted(self.steam,ticket,self.stop,self.timer,arm)
        arm.assert_called_once_with(ticket)
        self.keys.press.assert_not_called()
        self.assertFalse(s.writes)

    def test_no_acceleration_if_post_countdown_already_started(self):
        ticket = ex.capture_key(self.steam,self.s.pc)
        arm = Mock()
        self.keys.press.side_effect = lambda key:self.s.memory.update(
            {self.game+0x490:2,self.game+0x4A0:ticket.station[5]})
        ex.intercepted(self.steam,ticket,self.stop,self.timer,arm)
        self.keys.press.assert_called_once_with("use")
        arm.assert_not_called()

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

    def _timeline(self, advance):
        # Simulated time advances on waits only, independent of how often the clock is read.
        started = None
        def press(key):
            nonlocal started
            self.assertIsNone(started)
            started = self.timer
        def wait(seconds):
            self.assertGreater(seconds,0)
            self.timer += seconds
            self.assertLess(self.timer,30)
            if started is not None:
                advance(self.timer-started)
            return self.stop.is_set()
        ex.time.monotonic.side_effect = lambda:self.timer
        self.keys.press.side_effect = press
        self.stop.wait.side_effect = wait

    def test_delayed_countdown_and_short_timer_gap_do_not_restore_before_loading(self):
        s = self.s
        ticket = self.preview()
        phases = set()
        def advance(elapsed):
            if "loading" not in phases:
                self.assertEqual(s.writes,[0])
                self.assertEqual(s.memory[s.guest+ex._MENU],0)
            if elapsed < 1.3:
                return
            if elapsed < 1.55:
                phases.add("timer first")
                s.memory[self.game+0x48C] = 2
                s.memory[self.game+0x4A0] = ticket.station[5]
            elif elapsed < 1.9:
                phases.add("host")
                s.memory[self.game+0x4A4] = s.pc
            elif elapsed < 2.02:
                phases.add("gap")
                s.memory[self.game+0x48C] = 0
            elif elapsed < 2.5:
                phases.add("post")
                s.memory[self.game+0x490] = 1
            else:
                phases.add("loading")
                s.memory[s.world+0x418] = 1
        self._timeline(advance)
        result = ex.attempt(self.steam,ticket,self.stop)
        self.assertEqual(phases,{"timer first","host","gap","post","loading"})
        self.assertIn("caricamento",result.casefold())
        self.keys.press.assert_called_once_with("use")
        self.assertIn(s.writes,([0],[0,1]))

    def test_five_second_countdown_without_initiator_keeps_flag_until_loading(self):
        s = self.s
        ticket = self.preview()
        observed = []
        def advance(elapsed):
            self.assertEqual(s._uint(self.game+0x4A4),0)
            s.memory[self.game+0x4A0] = ticket.station[5]
            remaining = max(0,5-int(elapsed))
            s.memory[self.game+0x48C] = remaining
            if remaining:
                self.assertEqual(s.writes,[0])
                self.assertEqual(s.memory[s.guest+ex._MENU],0)
                if not observed or observed[-1] != remaining:
                    observed.append(remaining)
            else:
                s.memory[s.world+0x418] = 1
        self._timeline(advance)
        result = ex.attempt(self.steam,ticket,self.stop)
        self.assertEqual(observed,[5,4,3,2,1])
        self.assertIn("caricamento",result.casefold())
        self.keys.press.assert_called_once_with("use")
        self.assertIn(s.writes,([0],[0,1]))

    def test_level_committed_during_countdown_never_restores_on_the_next_map(self):
        s = self.s
        ticket = self.preview()
        level = s.add("Level","Shelf_P.TheWorld.PersistentLevel")
        def advance(elapsed):
            s.memory.update({self.game+0x48C:2,self.game+0x4A4:s.pc})
            if elapsed > .4:
                s.memory[s.world+0x420] = level
        self._timeline(advance)
        ex.attempt(self.steam,ticket,self.stop)
        self.assertEqual(s._uint(s.world+0x420),level)
        self.assertEqual(s.writes,[0])
        self.keys.press.assert_called_once_with("use")

    def test_unattributed_timer_is_not_a_confirmed_exit(self):
        s = self.s
        self._timeline(lambda elapsed:s.memory.update({self.game+0x48C:3}))
        result = ex.attempt(self.steam,self.preview(),self.stop)
        self.assertIn("nessun conto",result.casefold())
        self.keys.press.assert_called_once_with("use")
        self.assertEqual(s.writes,[0,1])

    def test_unrelated_station_is_rejected_even_when_the_initiator_is_host(self):
        s = self.s
        station = s.add("LevelTravelStationDefinition")
        def advance(elapsed):
            s.memory.update({self.game+0x48C:3,self.game+0x4A0:station,self.game+0x4A4:s.pc})
        self._timeline(advance)
        with self.assertRaises(PatchError):
            ex.attempt(self.steam,self.preview(),self.stop)
        self.keys.press.assert_called_once_with("use")
        self.assertEqual(s.writes,[0,1])

    def test_guest_initiating_the_same_exit_is_rejected(self):
        s = self.s
        ticket = self.preview()
        def advance(elapsed):
            s.memory.update({self.game+0x48C:3,self.game+0x4A0:ticket.station[4],self.game+0x4A4:s.ally})
        self._timeline(advance)
        with self.assertRaises(PatchError):
            ex.attempt(self.steam,ticket,self.stop)
        self.keys.press.assert_called_once_with("use")
        self.assertEqual(s.writes,[0,1])

    def test_menu_republished_by_game_is_never_overwritten_or_retried(self):
        s = self.s
        ticket = self.preview()
        def advance(elapsed):
            s.memory.update({self.game+0x48C:4,self.game+0x4A0:ticket.station[4]})
            if elapsed > .25:
                s.memory[s.guest+ex._MENU] = 1
        self._timeline(advance)
        result = ex.attempt(self.steam,ticket,self.stop)
        self.assertIn("menu",result.casefold())
        self.assertEqual(s._uint(s.guest+ex._MENU),1)
        self.keys.press.assert_called_once_with("use")
        self.assertEqual(s.writes,[0])

    def test_departed_guest_with_intact_replication_object_must_not_be_restored(self):
        s = self.s
        ticket = self.preview()
        slot = s._uint(s.guest+0x20)
        def depart(elapsed):
            s.memory[s.gri+0x1C8] = 1
        self._timeline(depart)
        with self.assertRaises(PatchError):
            ex.attempt(self.steam,ticket,self.stop)
        self.assertEqual(s._object(slot),s.guest)
        self.assertEqual(s._uint(s.guest+0xA4),s.ally)
        self.keys.press.assert_called_once_with("use")
        self.assertEqual(s.writes,[0])

    def test_stopping_after_input_only_cancels_monitoring(self):
        ticket = self.preview()
        def stop_after_use(key):
            self.stop.wait.return_value = self.stop.is_set.return_value = True
        self.keys.press.side_effect = stop_after_use
        result = ex.attempt(self.steam,ticket,self.stop)
        self.assertIn("monitoraggio",result.casefold())
        self.keys.press.assert_called_once_with("use")
        self.assertEqual(self.s.writes,[0,1])

    def test_no_countdown_restores_the_original_menu_without_repeating_use(self):
        result = ex.attempt(self.steam,self.preview(),self.stop)
        self.assertIn("nessun conto",result.casefold())
        self.keys.press.assert_called_once_with("use")
        self.assertEqual(self.s.writes,[0,1])

    def test_no_countdown_detected_even_when_no_menu_was_open(self):
        self.s.memory[self.s.guest+ex._MENU] = 0
        self._timeline(lambda elapsed:None)
        result = ex.attempt(self.steam,self.preview(),self.stop)
        self.assertIn("nessun conto",result.casefold())
        self.assertGreater(self.timer,1.3)
        self.keys.press.assert_called_once_with("use")
        self.assertFalse(self.s.writes or any(self.s.calls))

    def test_countdown_disappears_without_preparing_another_level(self):
        s = self.s
        def advance(elapsed):
            active = elapsed < .65
            s.memory.update({self.game+0x48C:2 if active else 0,self.game+0x4A4:s.pc if active else 0})
        self._timeline(advance)
        result = ex.attempt(self.steam,self.preview(),self.stop)
        self.assertIn("interrotto",result.casefold())
        self.keys.press.assert_called_once_with("use")
        self.assertEqual(s.writes,[0,1])

    def test_recycled_guest_slot_never_receives_the_previous_menu_flag(self):
        s = self.s
        ticket = self.preview()
        slot = s._uint(s.guest+0x20)
        replacement = s.add("WillowPlayerReplicationInfo")
        def recycle(key):
            s.entries[slot] = replacement
            s.memory[replacement+0x20] = slot
            raise PatchError("Giocatore sostituito.")
        self.keys.press.side_effect = recycle
        with self.assertRaises(PatchError):
            ex.attempt(self.steam,ticket,self.stop)
        self.keys.press.assert_called_once_with("use")
        self.assertEqual(s.writes,[0])
        self.assertEqual(s._uint(replacement+ex._MENU),0)
