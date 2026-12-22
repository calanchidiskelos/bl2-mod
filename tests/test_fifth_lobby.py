"""Replay lobby events on isolated actors. No game, SDK or online service."""
from itertools import count
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"app"))
from deathtrap import PatchError
from ingame import lobby
import party_size


class Actor:
    addresses = count(0x10000,0x100)

    def __init__(self,kind,**fields):
        self.addr = next(self.addresses)
        self.Class = SimpleNamespace(Name=kind)
        self.Name = kind+"_"+str(self.addr)
        self.bDeleteMe = False
        self.__dict__.update(fields)

    def _get_address(self):
        return self.addr


def settings():
    return Actor("WillowOnlineGameSettings",NumPrivateConnections=4,NumPublicConnections=0,
                 NumOpenPrivateConnections=0,NumOpenPublicConnections=0,bIsDedicated=False)


class LobbyTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(party_size,"_host",None))
        self.clock = self.enterContext(patch.object(lobby,"monotonic",return_value=42.))
        self.lobby = lobby.Lobby()
        self.lobby.available = True
        self.settings = settings()
        interface = Actor("Interface",GetGameSettings=Mock(return_value=self.settings))
        self.teams = [Actor("TeamInfo",TeamIndex=i,Size=0) for i in range(2)]
        self.game = Actor("WillowCoopGameInfo",MaxPlayers=4,MaxPlayersAllowed=4,
                          NumPlayers=0,Teams=self.teams,TravelCountdownTime=0,
                          GameInterface=interface,CreateTeam=Mock(side_effect=self.create_team),
                          ChangeTeam=Mock(side_effect=self.change_team))
        self.gri = Actor("WillowGameReplicationInfo",PRIArray=[])
        self.level = Actor("Level",_path_name=Mock(return_value="Sanctuary_P.TheWorld:PersistentLevel"))
        self.world = Actor("WorldInfo",Game=self.game,GRI=self.gri,NetMode=2,
                           CommittedPersistentLevel=self.level,PreparingLevelNames=[])
        self.pc = self.member()
        self.pc.GetOnlineGameSettingsViaDatastore = Mock(return_value=self.settings)
        self.pc.SetNeedsUpdateOnlineGameSettings = Mock()
        self.key = self.pc.addr,self.world.addr,self.gri.addr
        self.others = [self.member() for _ in range(3)]

    def member(self,*,pending=False):
        pc = Actor("WillowPlayerController",WorldInfo=self.world)
        pri = pc.PlayerReplicationInfo = Actor(
            "WillowPlayerReplicationInfo",Owner=pc,WorldInfo=self.world,SessionName="Game",
            bIsSaving=False,bIsSpectator=False,bOnlySpectator=False,bBot=False,
            bFromPreviousLevel=False,bIsInactive=False,Team=None)
        if not pending:
            self.gri.PRIArray.append(pri)
            self.game.NumPlayers += 1
            pri.Team = self.teams[0]
            pri.Team.Size += 1
        return pc

    def create_team(self,index,name):
        self.assertEqual(index,2)
        self.assertEqual(len(self.teams),2)
        self.teams.append(Actor("TeamInfo",TeamIndex=index,Size=0))

    def change_team(self,pc,index,notify):
        self.assertEqual((index,notify),(2,True))
        self.assertNotIn(pc,[self.pc,*self.others])
        pc.PlayerReplicationInfo.Team = self.teams[index]
        self.teams[index].Size += 1
        return True

    def tick(self):
        self.clock.return_value += 1.1
        return self.lobby.check(lambda:self.pc)

    def assert_limit(self,limit):
        self.assertEqual((self.game.MaxPlayers,self.game.MaxPlayersAllowed),(limit,limit))
        self.assertEqual(self.settings.NumPrivateConnections,limit)
        self.assertEqual((self.settings.NumPublicConnections,self.settings.NumOpenPrivateConnections,
                          self.settings.NumOpenPublicConnections),(0,0,0))
        self.assertEqual(self.lobby.active,limit==5)
        self.assertEqual(party_size.valid_host_size(*self.key,5),limit==5)
        self.assertFalse(party_size.valid_host_size(*self.key,6))

    def enable(self):
        self.lobby.toggle(self.pc,True)
        self.assert_limit(5)

    def join_fifth(self,*,pending=False):
        fifth = self.member(pending=True)
        if not pending:
            self.gri.PRIArray.append(fifth.PlayerReplicationInfo)
            self.game.NumPlayers = 5
        self.lobby.joined(self.pc,fifth)
        self.game.CreateTeam.assert_called_once_with(2,"BL2Mod5")
        self.game.ChangeTeam.assert_called_once_with(fifth,2,True)
        self.assertIs(fifth.PlayerReplicationInfo.Team,self.teams[2])
        if pending:
            self.gri.PRIArray.append(fifth.PlayerReplicationInfo)
            self.game.NumPlayers = 5
        return fifth

    def test_four_normal_players_never_need_an_extra_team(self):
        self.assert_limit(4)
        for size in (2,3,4):
            self.assertTrue(party_size.valid_host_size(*self.key,size))
        self.lobby.joined(self.pc,self.others[-1])
        self.enable()
        for pc in (self.pc,*self.others):
            self.lobby.joined(self.pc,pc)
            self.assertIs(pc.PlayerReplicationInfo.Team,self.teams[0])
        self.game.CreateTeam.assert_not_called()
        self.game.ChangeTeam.assert_not_called()
        for i in range(3):
            key = list(self.key)
            key[i] += 1
            self.assertFalse(party_size.valid_host_size(*key,5))
        self.lobby.toggle(self.pc,False)
        self.assert_limit(4)
        self.assertEqual(self.pc.SetNeedsUpdateOnlineGameSettings.call_count,2)

    def test_fifth_team_only_once_with_or_without_prior_replication(self):
        self.enable()
        fifth = self.join_fifth(pending=True)
        self.lobby.joined(self.pc,fifth)
        self.game.ChangeTeam.assert_called_once()
        self.assertTrue(all(pc.PlayerReplicationInfo.Team==self.teams[0] for pc in [self.pc,*self.others]))
        self.assertIn("Cinque giocatori",self.tick())
        self.assertIsNone(self.tick())
        self.lobby.joined(self.pc,self.member(pending=True))
        self.game.CreateTeam.assert_called_once()
        self.game.ChangeTeam.assert_called_once()
        self.assert_limit(5)

    def test_repeated_login_for_an_existing_member_never_moves_them(self):
        self.enable()
        fifth = self.member()
        self.lobby.joined(self.pc,self.others[1])
        self.game.ChangeTeam.assert_not_called()
        self.lobby.joined(self.pc,fifth)
        self.lobby.joined(self.pc,fifth)
        self.game.ChangeTeam.assert_called_once_with(fifth,2,True)

    def test_return_to_menu_closes_the_slot_before_the_controller_disappears(self):
        self.enable()
        self.pc.bReturningToMenu = True
        self.assertEqual(self.tick(),lobby._LOST)
        self.assert_limit(4)

    def test_menu_level_alone_is_sufficient_to_disarm(self):
        self.enable()
        self.level._path_name.return_value = "MenuMap.TheWorld:PersistentLevel"
        self.assertEqual(self.tick(),lobby._LOST)
        self.assert_limit(4)

    def test_request_from_previous_session_cannot_enable_slot(self):
        with self.assertRaises(PatchError):
            self.lobby.toggle(self.pc,True,expected=self.key+(self.pc.PlayerReplicationInfo.addr+8,))
        self.pc.SetNeedsUpdateOnlineGameSettings.assert_not_called()
        self.assert_limit(4)

    def test_capacity_change_waits_for_stable_roster(self):
        self.enable()
        self.game.NumPlayers = 5
        self.settings.NumPrivateConnections = 4
        self.tick()
        self.assertTrue(self.lobby.closing)
        self.assertEqual(self.game.MaxPlayers,5)
        self.game.NumPlayers = 4
        self.tick()
        self.assert_limit(4)

    def test_solo_preparation_preserves_public_private_policy_and_open_counts(self):
        self.world.NetMode = 0
        self.gri.PRIArray = [self.pc.PlayerReplicationInfo]
        self.teams[0].Size = self.game.NumPlayers = 1
        self.game.MaxPlayersAllowed = 8
        for public,private in ((0,4),(2,2),(4,0)):
            with self.subTest(public=public):
                settings = self.settings
                settings.NumPublicConnections = public
                settings.NumPrivateConnections = private
                settings.NumOpenPublicConnections = public
                settings.NumOpenPrivateConnections = private
                self.lobby.toggle(self.pc,True)
                self.assertEqual(self.game.MaxPlayers,5)
                self.assertEqual(self.game.MaxPlayersAllowed,8)
                self.assertEqual(settings.NumPublicConnections,public if private else 5)
                self.assertEqual(settings.NumPrivateConnections,private+1 if private else 0)
                self.assertEqual((settings.NumOpenPublicConnections,settings.NumOpenPrivateConnections),
                                 (public,private))
                self.lobby.toggle(self.pc,False)
                self.assertEqual((settings.NumPublicConnections,settings.NumPrivateConnections),
                                 (public,private))
                self.assertEqual((self.game.MaxPlayers,self.game.MaxPlayersAllowed),(4,8))

    def test_switch_off_waits_for_both_live_counts_before_restoring(self):
        self.enable()
        fifth = self.join_fifth()
        self.assertEqual(self.lobby.toggle(self.pc,False),lobby._FULL)
        self.assertTrue(self.lobby.closing)
        self.assert_limit(5)
        self.lobby.joined(self.pc,self.member(pending=True))
        self.game.ChangeTeam.assert_called_once()
        self.assertIsNone(self.tick())
        self.gri.PRIArray.remove(fifth.PlayerReplicationInfo)
        self.teams[2].Size = 0
        self.assertIsNone(self.tick())
        self.assert_limit(5)
        self.game.NumPlayers = 4
        self.assertIn("OFF",self.tick())
        self.assert_limit(4)
        self.assertFalse(self.lobby.closing)
        self.assertEqual(self.pc.SetNeedsUpdateOnlineGameSettings.call_count,2)
        self.assertIsNone(self.tick())

    def test_reject_guest_loading_saves_bad_roster_and_foreign_settings(self):
        pri = self.gri.PRIArray[-1]
        for obj,key,value in (
                (self.lobby,"available",False),(self.world,"NetMode",3),
                (self.world,"PreparingLevelNames",["Next"]),(self.world,"CommittedPersistentLevel",None),
                (self.game,"TravelCountdownTime",1),(self.game,"NumPlayers",3),
                (self.game,"Teams",self.teams+[Actor("TeamInfo",TeamIndex=2,Size=0)]),
                (self.gri,"PRIArray",self.gri.PRIArray[:3]+[self.pc.PlayerReplicationInfo]),
                (pri,"bIsSaving",True),(pri,"bIsSpectator",True),(pri,"bBot",True),
                (pri,"bDeleteMe",True),(self.settings,"bIsDedicated",True),
                (self.settings,"NumPublicConnections",1),(self.settings,"Name","Default__Settings")):
            with self.subTest(field=key),patch.object(obj,key,value),self.assertRaises(PatchError):
                self.lobby.toggle(self.pc,True)
            self.assert_limit(4)
        for total in (5,6):
            self.member()
            self.assertEqual(len(self.gri.PRIArray),total)
            with self.assertRaises(PatchError):
                self.lobby.toggle(self.pc,True)
            self.assert_limit(4)
        self.pc.SetNeedsUpdateOnlineGameSettings.assert_not_called()

    def test_wrong_owner_world_or_inactive_guest_cannot_join_extra_team(self):
        self.enable()
        pc = self.member(pending=True)
        pri = pc.PlayerReplicationInfo
        for obj,key,value in ((pc,"bDeleteMe",True),(pc,"WorldInfo",None),(pri,"Owner",self.pc),
                              (pri,"bOnlySpectator",True),(pri,"bFromPreviousLevel",True),
                              (pri,"bIsInactive",True),(self.others[0].PlayerReplicationInfo,"Team",self.teams[1])):
            with self.subTest(field=key),patch.object(obj,key,value):
                self.lobby.joined(self.pc,pc)
        self.game.CreateTeam.assert_not_called()
        self.game.ChangeTeam.assert_not_called()

    def test_refused_team_creation_never_falls_back_to_ai_team(self):
        self.enable()
        self.game.CreateTeam.side_effect = None
        fifth = self.member(pending=True)
        with self.assertRaises(PatchError):
            self.lobby.joined(self.pc,fifth)
        self.game.ChangeTeam.assert_not_called()
        self.assertIsNone(fifth.PlayerReplicationInfo.Team)
        self.assertEqual(self.teams[1].Size,0)
        self.lobby.toggle(self.pc,False)
        self.assert_limit(4)

    def test_failed_team_assignment_never_reports_a_confirmed_squad(self):
        self.enable()
        self.game.ChangeTeam.side_effect = None
        self.game.ChangeTeam.return_value = False
        fifth = self.member(pending=True)
        self.gri.PRIArray.append(fifth.PlayerReplicationInfo)
        self.game.NumPlayers = 5
        with self.assertRaises(PatchError):
            self.lobby.joined(self.pc,fifth)
        self.assertIn("non confermata",self.tick())
        self.game.ChangeTeam.assert_called_once_with(fifth,2,True)
        self.assertIsNone(fifth.PlayerReplicationInfo.Team)
        self.game.ChangeTeam.side_effect = self.change_team
        self.lobby.joined(self.pc,fifth)
        self.lobby.joined(self.pc,fifth)
        self.assertEqual(self.game.ChangeTeam.call_count,2)
        self.game.CreateTeam.assert_called_once()
        self.assertIn("Cinque giocatori",self.tick())

    def test_rollback_after_failed_publication_restores_both_settings_objects(self):
        cached = settings()
        self.pc.GetOnlineGameSettingsViaDatastore.return_value = cached
        observed = []
        def verify_write():
            observed.append((self.settings.NumPrivateConnections,cached.NumPrivateConnections,
                             party_size.valid_host_size(*self.key,5)))
            if len(observed)==1:
                raise RuntimeError("update failed")
        self.pc.SetNeedsUpdateOnlineGameSettings.side_effect = verify_write
        with self.assertRaises((RuntimeError,PatchError)):
            self.lobby.toggle(self.pc,True)
        self.assertEqual(observed,[(5,5,False),(4,4,False)])
        self.assertEqual(cached.NumPrivateConnections,4)
        self.assert_limit(4)

    def test_foreign_capacity_change_is_not_overwritten(self):
        self.enable()
        self.settings.NumPrivateConnections = 3
        self.assertEqual(self.tick(),lobby._UNSURE)
        self.assertEqual(self.settings.NumPrivateConnections,3)
        self.assertEqual((self.game.MaxPlayers,self.game.MaxPlayersAllowed),(4,4))
        self.assertFalse(self.lobby.active)
        self.assertFalse(party_size.valid_host_size(*self.key,5))

    def test_new_world_disarms_without_writing_to_the_new_session(self):
        self.enable()
        self.world.GRI = Actor("WillowGameReplicationInfo",PRIArray=[])
        self.assertEqual(self.tick(),lobby._UNSURE)
        self.assertFalse(self.lobby.active)
        self.assertFalse(party_size.valid_host_size(*self.key,5))
        self.pc.SetNeedsUpdateOnlineGameSettings.assert_called_once_with()

    def test_controller_disappears_before_check(self):
        self.enable()
        self.assertEqual(self.lobby.check(lambda:None),lobby._UNSURE)
        self.assertFalse(self.lobby.active or party_size.valid_host_size(*self.key,5))
        self.pc.SetNeedsUpdateOnlineGameSettings.assert_called_once_with()

    def test_session_change_during_publication_skips_writes_on_new_session(self):
        self.pc.SetNeedsUpdateOnlineGameSettings.side_effect = lambda:setattr(self.world,"NetMode",3)
        with self.assertRaisesRegex(PatchError,"Ripristino"):
            self.lobby.toggle(self.pc,True)
        self.assertFalse(self.lobby.active or party_size.valid_host_size(*self.key,5))
        self.pc.SetNeedsUpdateOnlineGameSettings.assert_called_once_with()

    def test_role_loss_revokes_authority_without_writing_as_a_client(self):
        self.enable()
        self.world.NetMode = 3
        self.assertEqual(self.tick(),lobby._UNSURE)
        self.assertFalse(self.lobby.active)
        self.assertFalse(party_size.valid_host_size(*self.key,5))
        self.pc.SetNeedsUpdateOnlineGameSettings.assert_called_once_with()

    def test_lost_host_ownership_disarms_without_touching_other_players(self):
        self.enable()
        self.pc.PlayerReplicationInfo.Owner = self.others[0]
        self.tick()
        self.assertFalse(self.lobby.active)
        self.assertFalse(party_size.valid_host_size(*self.key,5))
        self.pc.SetNeedsUpdateOnlineGameSettings.assert_called_once_with()

    def test_sixth_in_the_live_roster_revokes_authorization(self):
        self.enable()
        self.join_fifth()
        self.member()
        self.tick()
        self.assertFalse(party_size.valid_host_size(*self.key,5))
        self.assertFalse(party_size.valid_host_size(*self.key,6))
        self.game.ChangeTeam.assert_called_once()
