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
import solo_bl2 as live
from deathtrap import DEFAULT, PatchError, Tuning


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

    def test_verified_roster_of_two_to_four_and_personal_features_stay_solo(self):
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
            for fn in (s.player,s.vehicle_driver,s.collision):
                with self.assertRaises(PatchError):
                    fn()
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
