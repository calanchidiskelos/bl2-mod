"""Synthetic listen server and local client. Never open a game process."""
from pathlib import Path
from types import SimpleNamespace
import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"app"))
from test_party_gate import Fixture
import bl2_sdk
import party_gate
import party_size
import solo_bl2 as live
from deathtrap import DEFAULT, SERVER_TUNING, PatchError, Tuning


HUNTERS = {
    "Axton": "GD_Soldier.Character.CharClass_Soldier",
    "Maya": "GD_Siren.Character.CharClass_Siren",
    "Salvador": "GD_Mercenary.Character.CharClass_Mercenary",
    "Zer0": "GD_Assassin.Character.CharClass_Assassin",
    "Krieg": "GD_Lilac_PlayerClass.Character.CharClass_LilacPlayerClass",
    "Gaige": "GD_Tulip_Mechromancer.Character.CharClass_Mechromancer",
}


class Session(Fixture):
    """Run the actual strict solo methods against the synthetic host graph."""
    base = 0x400000
    _controlled = live._Session._controlled
    player = live._Session.player
    vehicle_driver = live._Session.vehicle_driver
    collision = live._Session.collision
    robot = live._Session.robot
    set_robot = live._Session.set_robot

    def drive(self, kind="WillowVehicle_WheeledVehicle"):
        vehicle = self.add(kind)
        self.memory.update({self.pc+0x190:vehicle,vehicle+0x694:self.pawn,vehicle+0xE0:self.world})
        return vehicle

    def gaige(self):
        dt = self.add("AIClassDefinition",live._CLASS)
        values = 0x13000
        self.memory.update({self.pc+0x35C:self.add("PlayerClassDefinition",live._GAIGE),
                            dt+0x294:self.add("AIDefinition",live._DT_AI),dt+0x2B8:360.,
                            dt+0x2E0:4000.,dt+0x160:values,dt+0x164:2,dt+0x168:2})
        for offset,tail in ((0,"HealthMultiplier"),(20,"EnemyNonWeaponDamageMultiplier")):
            self.memory[values+offset] = self.add("AttributeDefinition",live._PREFIX+tail)
            self.memory[values+offset+16] = 1.
        self.memory.update(zip((values+4,values+24,dt+0x40),DEFAULT.values()))
        self._definition = Mock(return_value=dt)
        self._float_change = Mock(side_effect=lambda addr,old,new:self.memory.update({addr:new}))


class SharedHostTests(unittest.TestCase):
    def setUp(self):
        self.s = s = Session()
        self.player = (s.pc,s.pawn,s.world)

    def denied(self):
        for fn,args in ((live.authority,()),(live.authority_driver,()),(live.party_size,(self.player,))):
            with self.subTest(api=fn.__name__), self.assertRaises(PatchError):
                fn(self.s,*args)

    def test_character_label_tracks_all_six_classes_without_deciding_authority(self):
        s = self.s
        for hunter,path in HUNTERS.items():
            with self.subTest(hunter=hunter):
                s.memory[s.pc+0x35C] = s.add("PlayerClassDefinition",path)
                self.assertEqual(live.character(s,s.pc),hunter)
        unknown = s.add("PlayerClassDefinition","GD_Another.Character.Another")
        for ref in (0,unknown,s.guest):
            with self.subTest(ref=ref):
                s.memory[s.pc+0x35C] = ref
                self.assertEqual(live.character(s,s.pc),"")
                self.assertEqual(live.authority(s),self.player)
        self.assertFalse(s.writes)

    def test_six_hunters_have_the_same_role_and_shared_permissions(self):
        s = self.s
        s.gaige()
        steam = dict(pid=s.pid,folder="fixture",status="running",build="9218157",role="host")
        self.enterContext(patch.object(live,"_session",side_effect=s.session))
        for hunter,path in HUNTERS.items():
            s.memory[s.pc+0x35C] = s.add("PlayerClassDefinition",path)
            for role,mode,count in (("solo",0,1),("host",2,2),("guest",3,2)):
                with self.subTest(hunter=hunter,role=role), patch.dict(
                        s.memory,{s.world+0x370:mode,s.gri+0x1C8:count}):
                    self.assertEqual(bl2_sdk.session_info(steam),(role,hunter))
                    if role == "host":
                        self.assertEqual(party_gate._host(s),(s.world,s.gri,s.pc,s.pri))
                    else:
                        with self.assertRaises(PatchError):
                            party_gate._host(s)
                    if role == "guest":
                        self.denied()
                    else:
                        self.assertEqual(live.authority(s),self.player)
                        self.assertEqual(live.party_size(s,self.player),count)
                    if hunter == "Gaige" and role != "guest":
                        self.assertEqual(s.robot()[0].tuning,DEFAULT)
                    else:
                        with self.assertRaises(PatchError):
                            s.robot()
        self.assertFalse(any(s.calls))
        self.assertFalse(s.writes)
        s._float_change.assert_not_called()

    def test_each_non_gaige_host_needs_a_current_gaige_teammate_for_deathtrap(self):
        for hunter,path in HUNTERS.items():
            if hunter == "Gaige":
                continue
            with self.subTest(hunter=hunter):
                s = Session()
                s.gaige()
                host_class = s.add("PlayerClassDefinition",path)
                ally = s.add("WillowPlayerController")
                s.memory.update({s.guest+0xA4:ally,ally+0x194:s.guest,ally+0xE0:s.world,
                                 ally+0x35C:s.memory[s.pc+0x35C],s.pc+0x35C:host_class})
                state,fields = s.robot()
                desired = Tuning(100,100,15)
                with patch.dict(s.memory,{ally+0x35C:host_class}), self.assertRaises(PatchError):
                    s.set_robot(desired,state.digest)
                s._float_change.assert_not_called()
                self.assertEqual(s.set_robot(desired,state.digest).tuning,desired)
                self.assertEqual([call.args[0] for call in s._float_change.call_args_list],list(fields))
                self.assertEqual(s._uint(s.pc+0x35C),host_class)

    def test_strict_solo_or_private_server_with_only_local_player(self):
        s = self.s
        s.memory[s.gri+0x1C8] = 1
        for mode in (0,2):
            s.memory[s.world+0x370] = mode
            self.assertEqual(live.authority(s),self.player)
            self.assertIsNone(live.authority_driver(s))
            self.assertEqual(live.party_size(s,self.player),1)
            with self.assertRaises(PatchError):
                party_gate._host(s)
        s.drive()
        self.assertEqual(live.authority_driver(s),self.player)
        self.assertEqual(live.party_size(s,self.player),1)
        with self.assertRaises(PatchError):
            live.authority(s)

    def test_verified_roster_of_two_to_four_and_strict_solo_methods(self):
        s = self.s
        for count in (2,3,4):
            if count > 2:
                guest = s.add("WillowPlayerReplicationInfo")
                s.memory[guest+0xE0] = s.world
                s.memory[0x12000+4*(count-1)] = guest
                s.memory[s.gri+0x1C8] = count
            self.assertEqual(live.authority(s),self.player)
            self.assertIsNone(live.authority_driver(s))
            self.assertEqual(live.party_size(s,self.player),count)
            self.assertEqual(party_gate._host(s),(s.world,s.gri,s.pc,s.pri))
            for fn in (s.player,s.vehicle_driver):
                with self.assertRaises(PatchError):
                    fn()
        self.assertFalse(s.writes)

    def test_fixed_server_still_requires_a_recognized_count(self):
        for n in range(1,7):
            self.assertEqual(live.group_multiplier(2,n,fixed=True),2)
        for n in (0,7,True,None):
            with self.assertRaises(PatchError):
                live.group_multiplier(2,n,fixed=True)

    def test_fifth_requires_matching_host_and_scales_only_while_connected(self):
        s = self.s
        for i in range(2,6):
            pri = s.add("WillowPlayerReplicationInfo")
            s.memory.update({0x12000+4*i:pri,pri+0xE0:s.world})
        s.memory.update({s.gri+0x1C8:5,s.gri+0x1CC:6})
        self.denied()
        with patch.object(party_size,"_host",None):
            for identity in ((s.guest,s.world,s.gri),(s.pc,s.level,s.gri),(s.pc,s.world,s.pri)):
                party_size.authorize(identity)
                self.denied()
            party_size.authorize((s.pc,s.world,s.gri))
            self.assertEqual(party_gate._host(s),(s.world,s.gri,s.pc,s.pri))
            for connected,expected in ((4,[1,5,6]),(5,[1,6,7]),(4,[1,5,6])):
                with patch.dict(s.memory,{s.gri+0x1C8:connected}):
                    count = live.party_size(s,self.player)
                    self.assertEqual(count,connected)
                    self.assertEqual([live.group_multiplier(base,count) for base in (1,2,3)],expected)
            with self.assertRaises(PatchError):
                live.group_multiplier(3,7)
            with patch.dict(s.memory,{s.gri+0x1C8:6}):
                self.denied()
                party_size.authorize((s.pc,s.world,s.gri),6)
                count = live.party_size(s,self.player)
                self.assertEqual(count,6)
                self.assertEqual([live.group_multiplier(base,count) for base in (1,2,3)],[1,7,7])
                party_size.authorize((s.pc,s.world,s.gri))
            for offset,value in ((s.gri+0x1C8,6),(s.gri+0x1CC,4),(s.world+0x370,3),
                                 (0x12010,s.pri),(s._uint(0x12010)+0x1C4,0x100)):
                with self.subTest(field=offset),patch.dict(s.memory,{offset:value}):
                    self.denied()
            party_size.authorize(None)
            self.denied()
        self.assertFalse(s.writes)

    def test_only_shared_observer_can_recognize_host_driver(self):
        s = self.s
        for kind in ("WillowVehicle_WheeledVehicle","WillowVehicle_Tank",
                     "WillowVehicle_ChopperVehicle","WillowVehicle"):
            s.drive(kind)
            self.assertEqual(live.authority_driver(s),self.player)
            self.assertEqual(live.party_size(s,self.player),2)
            with self.assertRaises(PatchError):
                live.authority(s)
            with self.assertRaises(PatchError):
                party_gate._host(s)
            with self.assertRaises(PatchError):
                s.vehicle_driver()

    def test_guest_client_rejected_even_when_only_player_or_in_vehicle(self):
        s = self.s
        for players in (1,2,4):
            for mode in (1,3,4):
                with self.subTest(players=players,mode=mode), patch.dict(
                        s.memory,{s.gri+0x1C8:players,s.world+0x370:mode}):
                    self.denied()
                    s.drive()
                    self.denied()

    def test_invalid_vehicle_or_pawn_never_identifies_a_driver(self):
        s = self.s
        vehicle = s.drive()
        for ptr,bad in ((vehicle+0xE0,0),(vehicle+0x694,0),(vehicle+0x694,s.guest),
                        (vehicle+0x20,1),(vehicle+0xB8,16),(s.pawn+0xB8,16),
                        (s.pawn+0x20,1),(s.pawn+0xE0,s.pc)):
            with self.subTest(field=ptr), patch.dict(s.memory,{ptr:bad}):
                self.denied()
        s.drive("UnrecognizedVehicle")
        self.denied()

    def test_invalid_roster_or_missing_local_ownership_never_grants_host_access(self):
        s = self.s
        for ptr,bad in ((s.gri+0x1C8,0),(s.gri+0x1C8,5),(s.gri+0x1CC,1),
                        (s.pc+0x194,s.guest),(s.pc+0x66C,0),(s.pri+0xA4,0),
                        (s.world+0x284,0x80000),(s.engine+0x490,2),(0x12004,s.pri),
                        (s.guest+0x1C4,2),(s.guest+0xE0,0),(s.guest+0xB8,16)):
            with self.subTest(field=ptr), patch.dict(s.memory,{ptr:bad}):
                self.denied()
        with self.assertRaises(PatchError):
            live.party_size(s,(s.pc,s.guest,s.world))

    def test_roster_change_during_verification_is_rejected(self):
        s = self.s
        unpack = s._unpack
        def mutate(fmt,addr):
            result = unpack(fmt,addr)
            if addr == 0x12000:
                s.memory[0x12004] = s.pri
            return result
        with patch.object(s,"_unpack",side_effect=mutate), self.assertRaises(PatchError):
            live.authority(s)

    def test_solo_contract_needs_no_additional_memory_readers(self):
        s = SimpleNamespace(player=lambda:self.player)
        self.assertEqual(live.authority(s),self.player)
        self.assertIsNone(live.authority_driver(s))
        self.assertEqual(live.party_size(s,self.player),1)
        s.vehicle_driver = lambda:self.player
        self.assertEqual(live.authority_driver(s),self.player)
        self.assertEqual(live.party_size(s,self.player),1)
        for actor in (None,(),(1,2,0),(True,2,3)):
            with self.subTest(actor=actor), self.assertRaises(PatchError):
                live.authority(SimpleNamespace(player=lambda:actor))
        with self.assertRaises(PatchError):
            live.authority(SimpleNamespace(player=Mock(side_effect=PatchError("Non verificato"))))

    def test_local_gaige_on_host_can_apply_deathtrap_guest_can_never_apply(self):
        s = self.s
        s.gaige()
        state,_ = s.robot()
        self.assertEqual(state.tuning,DEFAULT)
        desired = Tuning(100,100,15)
        tuned = s.set_robot(desired,state.digest)
        self.assertEqual(tuned.tuning,desired)
        self.assertGreater(s._float_change.call_count,0)
        s._float_change.reset_mock()
        s._definition.reset_mock()
        s.memory[s.world+0x370] = 3
        for count in (1,2):
            s.memory[s.gri+0x1C8] = count
            with self.assertRaises(PatchError):
                s.robot()
            with self.assertRaises(PatchError):
                s.set_robot(DEFAULT,tuned.digest)
        s._definition.assert_not_called()
        s._float_change.assert_not_called()

    def test_host_can_adjust_loaded_definition_for_teammate_gaige(self):
        s = self.s
        s.gaige()
        ally = s.add("WillowPlayerController")
        s.memory.update({s.guest+0xA4:ally,ally+0x194:s.guest,ally+0xE0:s.world,
                         ally+0x35C:s.memory[s.pc+0x35C],
                         s.pc+0x35C:s.add("PlayerClassDefinition","GD_Another.Character.Another")})
        state,fields = s.robot()
        self.assertIn("gruppo",state.detail)
        s.set_robot(Tuning(100,100,15),state.digest)
        self.assertEqual([call.args[0] for call in s._float_change.call_args_list],list(fields))
        for changes in ({s.guest+0xA4:0},{ally+0x194:s.pri},{ally+0xE0:s.pc},
                        {s.world+0x370:3},{s.gri+0x1C8:1}):
            with patch.dict(s.memory,changes),self.assertRaises(PatchError):
                s.robot()

    def test_four_gaige_guests_share_one_definition_without_compounding(self):
        s = self.s
        s.gaige()
        gaige = s.memory[s.pc+0x35C]
        s.memory.update({s.pc+0x35C:s.add("PlayerClassDefinition",HUNTERS["Maya"]),
                         s.gri+0x1C8:5,s.gri+0x1CC:5})
        peers = [s.guest]+[s.add("WillowPlayerReplicationInfo") for _ in range(3)]
        for index,pri in enumerate(peers,1):
            controller = s.add("WillowPlayerController")
            s.memory.update({0x12000+4*index:pri,pri+0xE0:s.world,pri+0xA4:controller,
                             controller+0x194:pri,controller+0xE0:s.world,controller+0x35C:gaige})
        with patch.object(party_size,"_host",None):
            party_size.authorize((s.pc,s.world,s.gri))
            state,fields = s.robot()
            self.assertEqual(state.tuning,DEFAULT)
            current = s.set_robot(SERVER_TUNING,state.digest)
            for _ in range(len(peers)):
                peers.append(peers.pop(0))
                s.memory.update({0x12004+4*i:p for i,p in enumerate(peers)})
                state,shared = s.robot()
                self.assertEqual((state.definition,shared),(current.definition,fields))
                self.assertEqual(state.tuning.values(),(20.,13.5,1560.))
                s.set_robot(SERVER_TUNING,state.digest)
            self.assertEqual([c.args[0] for c in s._float_change.call_args_list],list(fields))

    def test_host_must_be_on_foot_with_gaige_in_team(self):
        s = self.s
        s.gaige()
        with patch.dict(s.memory,{s.pc+0x35C:s.guest}), self.assertRaises(PatchError):
            s.robot()
        s.drive()
        with self.assertRaises(PatchError):
            s.robot()
        s._definition.assert_not_called()
        s._float_change.assert_not_called()


class HostEscapeTests(unittest.TestCase):
    def setUp(self):
        self.s = s = Session()
        self.stop = Mock()
        self.stop.is_set.return_value = False
        self.stop.wait.return_value = True
        self.enterContext(patch.object(live,"_session",side_effect=s.session))
        self.enterContext(patch.object(live,"in_foreground",return_value=True))
        self.cylinder = cylinder = s.add("CylinderComponent")
        self.other = other = s.add("WillowPlayerPawn")
        guest_pc = s.add("WillowPlayerController")
        s.memory.update({s.world+0x420:s.add("Level"),s.pawn+0x434:cylinder,
                         s.pawn+0x158:cylinder,cylinder+0x28:s.pawn,
                         cylinder+0x210:89.,cylinder+0x214:42.,
                         s.pawn+0x9C:1,s.pawn+0xBF:0x58,
                         s.guest+0xA4:guest_pc,guest_pc+0x190:other,
                         other+0x1B0:guest_pc,other+0x3EC:s.guest,other+0xE0:s.world})
        s.flags = [s.pawn+0x9C,s.pawn+0xBF]
        def resize(addr,old,new):
            self.assertTrue(s.change)
            self.assertEqual((addr,s.memory[addr]),(cylinder+0x214,old))
            s.memory[addr] = new
            s.writes.append((addr,new))
        s._float_change = resize

    def test_manual_noclip_requires_game_focus_before_activation(self):
        s = self.s
        notify = Mock()
        with patch.object(live,"in_foreground",return_value=False),self.assertRaises(PatchError):
            live.ghost_for_escape("fixture",self.stop,s.pid,on_active=notify)
        notify.assert_not_called()
        self.stop.wait.assert_not_called()
        self.assertFalse(s.writes)

    def test_manual_noclip_has_no_timeout_and_survives_focus_change_until_stopped(self):
        s = self.s
        now = [0.]
        flight,blocking = s.pawn+0x9C,s.pawn+0xBF
        def activated():
            self.assertEqual(s.writes,[(flight,4),(blocking,8)])
        notify = Mock(side_effect=activated)
        def advance(_):
            notify.assert_called_once_with()
            self.assertEqual((s.memory[flight],s.memory[blocking]),(4,8))
            now[0] += 3600.
            if self.stop.wait.call_count == 2:
                live.in_foreground.return_value = False
            if self.stop.wait.call_count >= 5:
                self.stop.is_set.return_value = True
                return True
            return False
        self.stop.wait.side_effect = advance
        with patch.object(live.time,"monotonic",side_effect=lambda:now[0]):
            self.assertTrue(live.ghost_for_escape("fixture",self.stop,s.pid,on_active=notify))
        notify.assert_called_once_with()
        self.assertEqual(self.stop.wait.call_count,5)
        self.assertEqual(s.writes,[(flight,4),(blocking,8),(blocking,0x58),(flight,2)])

    def _interrupt_noclip(self,field,value):
        s = self.s
        s.writes.clear()
        self.stop.wait.reset_mock()
        def interrupt(_):
            self.assertEqual(self.stop.wait.call_count,1,"The interrupted flight must stop immediately")
            self.assertEqual(s.writes,[(s.pawn+0x9C,4),(s.pawn+0xBF,8)])
            s.memory[field] = value
            return False
        self.stop.wait.side_effect = interrupt
        try:
            live.ghost_for_escape("fixture",self.stop,s.pid)
        except PatchError:
            # A stale session can report an error after the cleanup attempt.
            pass
        self.stop.wait.assert_called_once()

    def test_manual_noclip_restores_on_host_loss_or_loading_same_level(self):
        s = self.s
        for field,value in ((s.world+0x370,3),(s.world+0x418,1)):
            with self.subTest(field=field),patch.dict(s.memory):
                self._interrupt_noclip(field,value)
                self.assertEqual(s.writes,[(s.pawn+0x9C,4),(s.pawn+0xBF,8),
                                           (s.pawn+0xBF,0x58),(s.pawn+0x9C,2)])

    def test_manual_noclip_keeps_engine_movement_when_flight_ends(self):
        s = self.s
        self._interrupt_noclip(s.pawn+0x9C,3)
        self.assertEqual(s.memory[s.pawn+0x9C],3)
        self.assertEqual(s.writes,[(s.pawn+0x9C,4),(s.pawn+0xBF,8),(s.pawn+0xBF,0x58)])

    def test_manual_noclip_never_reapplies_when_game_restores_collision(self):
        s = self.s
        self._interrupt_noclip(s.pawn+0xBF,0x58)
        self.assertEqual(s.memory[s.pawn+0xBF],0x58)
        self.assertEqual(s.writes,[(s.pawn+0x9C,4),(s.pawn+0xBF,8),(s.pawn+0x9C,2)])

    def test_partial_collision_restore_preserves_unrelated_flags_before_landing(self):
        s = self.s
        for bit in (0x10,0x40):
            with self.subTest(bit=bit),patch.dict(s.memory):
                self._interrupt_noclip(s.pawn+0xBF,0x88|bit)
                self.assertEqual(s.writes[-2:],[(s.pawn+0xBF,0xD8),(s.pawn+0x9C,2)])

    def test_manual_noclip_never_restores_on_another_level_or_another_player(self):
        s = self.s
        for field,value in ((s.pc+0x190,self.other),(s.world+0x420,s.add("Level")),
                            (s.pawn+0x3EC,s.guest),(self.cylinder+0x28,self.other)):
            with self.subTest(field=field),patch.dict(s.memory):
                self._interrupt_noclip(field,value)
                self.assertEqual(s.writes,[(s.pawn+0x9C,4),(s.pawn+0xBF,8)])

    def test_local_escape_restores_host_or_solo_hunter_without_guest_writes(self):
        s = self.s
        for mode,count in ((0,1),(2,2)):
            with self.subTest(mode=mode),patch.dict(s.memory,{s.world+0x370:mode,s.gri+0x1C8:count}):
                s.writes.clear()
                self.assertTrue(live.inspect(dict(folder="fixture",pid=s.pid),None,False)[2])
                self.assertTrue(live.narrow_for_escape("fixture",self.stop,s.pid))
                self.assertTrue(live.ghost_for_escape("fixture",self.stop,s.pid))
                self.assertEqual(s.writes,[(self.cylinder+0x214,2.),(self.cylinder+0x214,42.),
                                           (s.pawn+0x9C,4),(s.pawn+0xBF,8),
                                           (s.pawn+0xBF,0x58),(s.pawn+0x9C,2)])

    def test_reject_guest_vehicle_other_pawn_and_map_change(self):
        s = self.s
        for request in (live.ghost_for_escape,live.narrow_for_escape):
            for field,value in ((s.world+0x370,3),(s.pc+0x190,self.other),
                                (s.world+0x418,1),(self.cylinder+0x28,self.other),
                                (s.pawn+0x7AA,1),(s.pawn+0x3EC,s.guest)):
                with self.subTest(field=field),patch.dict(s.memory,{field:value}),self.assertRaises(PatchError):
                    request("fixture",self.stop,s.pid)
            with patch.dict(s.memory),self.assertRaises(PatchError):
                s.drive()
                request("fixture",self.stop,s.pid)
        self.assertFalse(s.writes)

    def test_lost_authority_before_first_change_blocks_both_modes(self):
        s = self.s
        def change_session():
            state = original()
            s.memory[s.world+0x370] = 3
            return state
        original = s.collision
        for request in (live.ghost_for_escape,live.narrow_for_escape):
            with patch.dict(s.memory),patch.object(s,"collision",side_effect=change_session),self.assertRaises(PatchError):
                request("fixture",self.stop,s.pid)
        self.assertFalse(s.writes)

    def test_lost_authority_after_flight_allows_only_restoring_our_own_change(self):
        s = self.s
        def change_session(*args):
            result = original(*args)
            s.memory[s.world+0x370] = 3
            return result
        original = s._put
        with patch.object(s,"_put",side_effect=change_session),self.assertRaises(PatchError):
            live.ghost_for_escape("fixture",self.stop,s.pid)
        self.assertEqual(s.writes,[(s.pawn+0x9C,4),(s.pawn+0x9C,2)])

    def test_restore_never_redirects_to_another_pawn_or_replaced_component(self):
        s = self.s
        for field,value in ((s.pc+0x190,self.other),(self.cylinder+0x28,self.other),
                            (s.world+0x420,s.add("Level"))):
            with patch.dict(s.memory):
                self.stop.wait.side_effect = lambda _: s.memory.update({field:value}) or True
                s.writes.clear()
                with self.assertRaises(PatchError):
                    live.narrow_for_escape("fixture",self.stop,s.pid)
                self.assertEqual(s.writes,[(self.cylinder+0x214,2.)])
