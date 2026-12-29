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
        self.assertEqual(self.lobby.active,limit>=5)
        self.assertEqual(party_size.valid_host_size(*self.key,5),limit>=5)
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


class SeparateHostTests(unittest.TestCase):
    """The automatic host occupies its own team. Team 0 has four guest seats."""
    create_team = LobbyTests.create_team
    tick = LobbyTests.tick
    assert_limit = LobbyTests.assert_limit

    def setUp(self):
        LobbyTests.setUp(self)
        self.gri.ActiveDuels = []
        self.gri.PotentialDuels = []
        self.game.TravelPostCountdownTime = 0

    def member(self,*,pending=False):
        pc = LobbyTests.member(self,pending=pending)
        pri = pc.PlayerReplicationInfo
        pri.bSaveGameLoaded = True
        pri.InjuredState = pri.InjuredDeadState = pri.bGFxMenuOpen = 0
        pc.TradeManager = None
        pc.bReturningToMenu = pc.bIsInHolding = False
        pc.Pawn = Actor("WillowPlayerPawn",Controller=pc,PlayerReplicationInfo=pri,WorldInfo=self.world,
                        GetHealth=lambda:100.,InjuredState=0,InjuredDeadState=0,DrivenVehicle=None)
        return pc

    def change_team(self,pc,index,notify):
        self.assertIn(index,(0,2))
        self.assertIs(notify,True)
        pri = pc.PlayerReplicationInfo
        team = self.teams[index]
        if pri.Team is team or team.Size>=4:
            return False
        if pri.Team is not None:
            pri.Team.Size -= 1
        pri.Team = team
        team.Size += 1
        return True

    def enable(self,count=4):
        self.others = self.others[:count-1]
        self.gri.PRIArray = self.gri.PRIArray[:count]
        self.game.NumPlayers = self.teams[0].Size = count
        self.world.NetMode = 0 if count==1 else 2
        self.lobby.toggle(self.pc,True,separate_host=True)
        self.assert_limit(5)
        self.game.CreateTeam.assert_called_once_with(2,"BL2Mod5")
        self.game.ChangeTeam.assert_called_once_with(self.pc,2,True)
        self.check_teams()

    def check_teams(self):
        self.assertIs(self.pc.PlayerReplicationInfo.Team,self.teams[2])
        self.assertTrue(all(pc.PlayerReplicationInfo.Team is self.teams[0] for pc in self.others))
        self.assertEqual([t.Size for t in self.teams],[len(self.others),0,1])

    def public_four(self):
        self.settings.NumPrivateConnections = 0
        self.settings.NumPublicConnections = 4
        self.settings.NumOpenPublicConnections = 1
        self.settings.bShouldAdvertise = self.settings.bAllowJoinInProgress = True
        self.settings.bIsLanMatch = False
        self.pc.IsLoadingMoviePlaying = self.pc.IsPaused = lambda:False
        self.mode = self.enterContext(patch.object(lobby.server_frontend,"live_mode",
                                                   return_value="Pubblica online"))
        self.lobby.toggle(self.pc,True,separate_host=True)
        self.update = self.pc.SetNeedsUpdateOnlineGameSettings
        self.update.reset_mock()
        self.tick()

    def test_public_last_slot_refresh_once_even_without_monitor(self):
        self.public_four()
        old = vars(self.settings).copy()
        for _ in range(4):
            self.tick()
        self.update.assert_not_called()
        self.assertIn("Richiesto",self.tick())
        self.assertFalse(self.lobby.refresh_vacancies(self.pc,self.gri.PRIArray))
        for _ in range(60):
            self.tick()
        self.update.assert_called_once_with()
        self.assertEqual(old,vars(self.settings))
        self.check_teams()

    def test_existing_departure_refresh_consumes_last_seat_request(self):
        self.public_four()
        self.assertTrue(self.lobby.refresh_vacancies(self.pc,self.gri.PRIArray))
        for _ in range(40):
            self.tick()
        self.update.assert_called_once_with()

    def test_public_join_in_progress_and_fifth_player_cancel_refresh(self):
        self.public_four()
        self.game.NumPendingPlayers = 1
        for _ in range(8):
            self.tick()
        self.game.NumPendingPlayers = 0
        self.member()
        for _ in range(8):
            self.tick()
        self.update.assert_not_called()

    def test_public_refresh_requires_consistent_mode_and_map_and_expires(self):
        self.public_four()
        self.mode.return_value = "Solo amici online"
        self.clock.return_value += 7
        self.tick()
        self.mode.return_value = "Pubblica online"
        self.level.addr += 1
        self.tick()
        self.settings.bAllowJoinInProgress = False
        self.clock.return_value += 7
        self.tick()
        self.settings.bAllowJoinInProgress = True
        self.clock.return_value += 45
        self.tick()
        self.update.assert_not_called()

    def test_native_refresh_failure_is_not_repeated(self):
        self.public_four()
        self.update.side_effect = RuntimeError("private")
        self.clock.return_value += 6
        self.assertIn("non confermato",self.tick())
        for _ in range(50):
            self.tick()
        self.update.assert_called_once_with()
        self.check_teams()

    def test_isolate_only_the_host_and_restore_on_disable_with_one_to_four_players(self):
        for count in (4,3,2,1):
            with self.subTest(count=count):
                self.enable(count)
                self.tick()
                self.check_teams()
                self.lobby.toggle(self.pc,False)
                self.assert_limit(4)
                self.game.ChangeTeam.assert_called_with(self.pc,0,True)
                self.assertEqual(self.game.ChangeTeam.call_count,2)
                self.assertEqual([t.Size for t in self.teams],[count,0,0])
                self.assertTrue(all(p.Team is self.teams[0] for p in self.gri.PRIArray))
                self.game.ChangeTeam.reset_mock()

    def test_solo_host_stays_separate_as_four_guests_join_with_repeated_login_events(self):
        self.enable(1)
        self.world.NetMode = 2
        self.game.ChangeTeam.reset_mock()
        for pending in (True,False,True,False):
            guest = self.member(pending=pending)
            self.lobby.joined(self.pc,guest)
            if pending:
                self.game.ChangeTeam.assert_called_once_with(guest,0,True)
                self.gri.PRIArray.append(guest.PlayerReplicationInfo)
                self.game.NumPlayers += 1
            else:
                self.game.ChangeTeam.assert_not_called()
            self.others.append(guest)
            self.game.ChangeTeam.reset_mock()
            for player in [self.pc,*self.others]:
                self.lobby.joined(self.pc,player)
            self.tick()
            self.game.ChangeTeam.assert_not_called()
            self.check_teams()
        self.game.CreateTeam.assert_called_once()
        self.assertEqual(self.game.NumPlayers,5)

    def test_host_restoration_waits_for_both_counts_and_a_free_team_slot(self):
        self.enable()
        guest = self.member()
        self.others.append(guest)
        self.lobby.joined(self.pc,guest)
        self.tick()
        self.check_teams()
        self.game.ChangeTeam.reset_mock()
        self.lobby.toggle(self.pc,False)
        self.assertTrue(self.lobby.closing)
        self.gri.PRIArray.remove(guest.PlayerReplicationInfo)
        self.tick()
        self.game.NumPlayers = 4
        self.tick()
        self.assert_limit(5)
        self.game.ChangeTeam.assert_not_called()
        self.teams[0].Size -= 1
        self.tick()
        self.assert_limit(4)
        self.game.ChangeTeam.assert_called_once_with(self.pc,0,True)
        self.assertIs(self.pc.PlayerReplicationInfo.Team,self.teams[0])

    def test_refused_host_move_defers_fifth_seat_instead_of_assigning_a_guest_to_team_two(self):
        self.game.ChangeTeam.side_effect = lambda pc,i,notify: pc!=self.pc and self.change_team(pc,i,notify)
        self.lobby.toggle(self.pc,True,separate_host=True)
        self.assertEqual(self.game.MaxPlayers,4)
        self.assertEqual(self.settings.NumPrivateConnections,4)
        self.assertFalse(party_size.valid_host_size(*self.key,5))
        self.game.ChangeTeam.assert_called_once_with(self.pc,2,True)
        self.assertTrue(all(pri.Team is self.teams[0] for pri in self.gri.PRIArray))
        guest = self.member(pending=True)
        self.lobby.joined(self.pc,guest)
        self.assertIsNone(guest.PlayerReplicationInfo.Team)
        self.pc.SetNeedsUpdateOnlineGameSettings.assert_not_called()
        self.game.ChangeTeam.side_effect = self.change_team
        for _ in range(4):
            self.tick()
        self.game.ChangeTeam.assert_called_once()
        self.tick()
        self.game.ChangeTeam.assert_called_with(self.pc,2,True)
        self.assert_limit(5)
        self.lobby.joined(self.pc,guest)
        self.game.ChangeTeam.assert_called_with(guest,0,True)
        self.assertIs(guest.PlayerReplicationInfo.Team,self.teams[0])
        self.assertEqual([t.Size for t in self.teams],[4,0,1])

    def test_retry_once_when_solo_team_creation_needs_an_online_game(self):
        self.world.NetMode = 0
        self.others = []
        self.gri.PRIArray = self.gri.PRIArray[:1]
        self.game.NumPlayers = self.teams[0].Size = 1
        self.game.CreateTeam.side_effect = None
        self.lobby.toggle(self.pc,True,separate_host=True)
        self.game.ChangeTeam.assert_not_called()
        self.game.CreateTeam.side_effect = self.create_team
        self.world.NetMode = 2
        self.others.append(self.member())
        self.tick()
        self.tick()
        self.game.ChangeTeam.assert_called_once_with(self.pc,2,True)
        self.check_teams()

    def test_partial_join_cannot_latch_a_spurious_lobby_shutdown(self):
        self.enable(1)
        self.world.NetMode = 2
        self.game.ChangeTeam.reset_mock()
        self.pc.SetNeedsUpdateOnlineGameSettings.reset_mock()
        self.game.GameInterface.GetGameSettings.reset_mock()
        # The guest's PRI can appear ahead of NumPlayers. A provisional
        # four-seat view in this poll is not an instruction to close.
        self.others.append(self.member())
        with patch.object(self.game,"NumPlayers",1), patch.object(self.settings,"NumPrivateConnections",4):
            self.tick()
            self.assertFalse(self.lobby.closing)
            self.game.GameInterface.GetGameSettings.assert_not_called()
        self.tick()
        self.check_teams()
        self.assert_limit(5)
        self.game.ChangeTeam.assert_not_called()
        self.pc.SetNeedsUpdateOnlineGameSettings.assert_not_called()

    def test_actual_capacity_change_still_restores_after_pending_join(self):
        self.enable(1)
        self.world.NetMode = 2
        self.game.ChangeTeam.reset_mock()
        self.pc.SetNeedsUpdateOnlineGameSettings.reset_mock()
        self.settings.NumPrivateConnections = 4
        with patch.object(self.game,"NumPendingPlayers",1,create=True):
            self.tick()
            self.assertTrue(self.lobby.active)
            self.assertFalse(self.lobby.closing)
            self.game.ChangeTeam.assert_not_called()
        self.assertEqual(self.tick(),lobby._RESET)
        self.assert_limit(4)
        self.game.ChangeTeam.assert_called_once_with(self.pc,0,True)
        self.pc.SetNeedsUpdateOnlineGameSettings.assert_called_once_with()

    def test_no_vacancy_refresh_while_join_or_travel_in_progress(self):
        self.enable(2)
        self.pc.IsLoadingMoviePlaying = self.pc.IsPaused = lambda:False
        self.pc.SetNeedsUpdateOnlineGameSettings.reset_mock()
        self.game.GameInterface.GetGameSettings.reset_mock()
        self.world.NetDriver = Actor("NetDriver",ClientConnections=[object()])
        members = lobby._members(self.pc)
        for obj,field,value in (
                (self.game,"NumTravellingPlayers",1),(self.game,"NumPendingPlayers",1),
                (self.game,"NumSpectators",1),(self.game,"NumBots",1),
                (self.world.NetDriver,"ClientConnections",[]),
                (self.world.NetDriver,"ClientConnections",[object(),object()]),
                (self.game,"EffectiveNumPlayers",3),(members[1],"bSaveGameLoaded",False)):
            with self.subTest(field=field,value=value),patch.object(obj,field,value,create=True):
                self.assertFalse(self.lobby.refresh_vacancies(self.pc,members))
        self.pc.SetNeedsUpdateOnlineGameSettings.assert_not_called()
        self.game.GameInterface.GetGameSettings.assert_not_called()
        self.assertTrue(self.lobby.refresh_vacancies(self.pc,members))
        self.pc.SetNeedsUpdateOnlineGameSettings.assert_called_once_with()

    def test_refresh_rechecks_for_new_connection_after_settings_lookup(self):
        self.enable(1)
        self.world.NetMode = 2
        self.pc.IsLoadingMoviePlaying = self.pc.IsPaused = lambda:False
        self.pc.SetNeedsUpdateOnlineGameSettings.reset_mock()
        self.world.NetDriver = Actor("NetDriver",ClientConnections=[])
        def joining():
            self.world.NetDriver.ClientConnections.append(object())
            return self.settings
        self.pc.GetOnlineGameSettingsViaDatastore.side_effect = joining
        self.assertFalse(self.lobby.refresh_vacancies(self.pc,lobby._members(self.pc)))
        self.pc.SetNeedsUpdateOnlineGameSettings.assert_not_called()

    def test_connection_opened_by_settings_read_defers_capacity_rollback(self):
        self.enable(1)
        self.world.NetMode = 2
        self.game.ChangeTeam.reset_mock()
        self.pc.SetNeedsUpdateOnlineGameSettings.reset_mock()
        self.world.NetDriver = Actor("NetDriver",ClientConnections=[])
        def joining():
            self.world.NetDriver.ClientConnections.append(object())
            self.settings.NumPrivateConnections = 4
            return self.settings
        self.pc.GetOnlineGameSettingsViaDatastore.side_effect = joining
        self.tick()
        self.assertTrue(self.lobby.active)
        self.assertFalse(self.lobby.closing)
        self.pc.GetOnlineGameSettingsViaDatastore.side_effect = None
        self.others.append(self.member())
        self.settings.NumPrivateConnections = 5
        self.tick()
        self.check_teams()
        self.assert_limit(5)
        self.game.ChangeTeam.assert_not_called()
        self.pc.SetNeedsUpdateOnlineGameSettings.assert_not_called()

    def test_pending_connection_does_not_mask_lost_host_authority(self):
        self.enable(2)
        self.game.ChangeTeam.reset_mock()
        self.game.NumPendingPlayers = 1
        self.world.NetMode = 3
        self.assertEqual(self.tick(),lobby._UNSURE)
        self.assertFalse(self.lobby.active)
        self.assertFalse(party_size.valid_host_size(*self.key,5))
        self.game.ChangeTeam.assert_not_called()

    def test_public_listen_server_rechecks_startup_readiness_before_first_guest(self):
        self.others = []
        self.gri.PRIArray = self.gri.PRIArray[:1]
        self.game.NumPlayers = 1
        self.teams[0].Size = 0
        self.assertEqual(self.world.NetMode,2)
        self.assertEqual(self.lobby.toggle(self.pc,True,separate_host=True),lobby._HOST_PENDING)
        self.tick()
        self.teams[0].Size = 1
        with patch.object(self.pc.PlayerReplicationInfo,"bSaveGameLoaded",False):
            self.tick()
        self.game.CreateTeam.assert_not_called()
        self.tick()
        self.tick()
        self.game.ChangeTeam.assert_called_once_with(self.pc,2,True)
        self.check_teams()

    def test_already_online_solo_retries_native_refusal_once_after_first_guest_loads(self):
        self.gri.PRIArray = self.gri.PRIArray[:1]
        self.game.NumPlayers = self.teams[0].Size = 1
        self.game.CreateTeam.side_effect = None
        self.assertEqual(self.lobby.toggle(self.pc,True,separate_host=True),lobby._HOST_RETRY+" (PatchError)")
        self.tick()
        self.game.CreateTeam.assert_called_once()
        self.others = [self.member()]
        self.teams[0].Size = 1
        self.tick()
        self.game.CreateTeam.assert_called_once()
        self.teams[0].Size = 2
        self.game.CreateTeam.side_effect = self.create_team
        self.tick()
        self.tick()
        self.assertEqual(self.game.CreateTeam.call_count,2)
        self.game.ChangeTeam.assert_called_once_with(self.pc,2,True)
        self.check_teams()

    def test_solo_refusal_retries_without_a_guest_before_publishing(self):
        self.others = []
        self.gri.PRIArray = [self.pc.PlayerReplicationInfo]
        self.game.NumPlayers = self.teams[0].Size = 1
        self.game.ChangeTeam.side_effect = lambda *args: False
        self.lobby.toggle(self.pc,True,separate_host=True)
        self.game.ChangeTeam.side_effect = self.change_team
        for _ in range(4):
            self.tick()
        self.pc.SetNeedsUpdateOnlineGameSettings.assert_not_called()
        self.game.ChangeTeam.assert_called_once()
        self.assertEqual(self.tick(),lobby._HOST_SPLIT)
        self.assertEqual(self.game.ChangeTeam.call_count,2)
        self.pc.SetNeedsUpdateOnlineGameSettings.assert_called_once_with()
        self.check_teams()
        self.assert_limit(5)

    def test_disable_pending_separation_never_changes_online_settings(self):
        self.pc.PlayerReplicationInfo.bSaveGameLoaded = False
        self.lobby.toggle(self.pc,True,separate_host=True)
        self.lobby.toggle(self.pc,False)
        self.pc.PlayerReplicationInfo.bSaveGameLoaded = True
        self.tick()
        self.assert_limit(4)
        self.game.ChangeTeam.assert_not_called()
        self.pc.SetNeedsUpdateOnlineGameSettings.assert_not_called()

    def test_automatic_failed_publication_restores_host_and_never_grants_fifth(self):
        observed = []
        def verify_write():
            observed.append((self.pc.PlayerReplicationInfo.Team.TeamIndex,self.game.MaxPlayers,
                             self.settings.NumPrivateConnections,party_size.valid_host_size(*self.key,5)))
            if len(observed)==1:
                raise RuntimeError("publication failed")
        self.pc.SetNeedsUpdateOnlineGameSettings.side_effect = verify_write
        with self.assertRaises(RuntimeError):
            self.lobby.toggle(self.pc,True,separate_host=True)
        self.assertEqual(observed,[(2,5,5,False),(0,4,4,False)])
        self.assert_limit(4)
        self.assertFalse(self.lobby.separate_host)

    def test_authority_loss_during_start_does_not_publish_or_assign_more_players(self):
        def lose_role(*args):
            changed = self.change_team(*args)
            self.world.NetMode = 3
            return changed
        self.game.ChangeTeam.side_effect = lose_role
        with self.assertRaises(PatchError):
            self.lobby.toggle(self.pc,True,separate_host=True)
        self.assert_limit(4)
        self.game.ChangeTeam.assert_called_once_with(self.pc,2,True)
        self.pc.SetNeedsUpdateOnlineGameSettings.assert_not_called()

    def test_manual_option_after_automatic_session_keeps_host_in_team_zero(self):
        self.enable()
        self.lobby.toggle(self.pc,False)
        self.game.ChangeTeam.reset_mock()
        self.lobby.toggle(self.pc,True)
        fifth = self.join_guest(2)
        self.assertIs(self.pc.PlayerReplicationInfo.Team,self.teams[0])
        self.game.ChangeTeam.assert_called_once_with(fifth,2,True)
        self.assert_limit(5)

    def test_automatic_capacity_adds_one_seat_without_changing_invitation_policy(self):
        for public,private,allowed in ((4,0,0),(2,2,4),(0,4,5),(4,0,8)):
            with self.subTest(public=public,private=private,allowed=allowed):
                self.game.MaxPlayersAllowed = allowed
                self.settings.NumPublicConnections = self.settings.NumOpenPublicConnections = public
                self.settings.NumPrivateConnections = self.settings.NumOpenPrivateConnections = private
                self.lobby.toggle(self.pc,True,separate_host=True)
                self.assertEqual(self.game.MaxPlayers,5)
                self.assertEqual(self.game.MaxPlayersAllowed,max(allowed,5))
                self.assertEqual(self.settings.NumPublicConnections,public if private else 5)
                self.assertEqual(self.settings.NumPrivateConnections,private+1 if private else 0)
                self.assertEqual((self.settings.NumOpenPublicConnections,
                                  self.settings.NumOpenPrivateConnections),(public,private))
                self.lobby.toggle(self.pc,False)
                self.assertEqual((self.game.MaxPlayers,self.game.MaxPlayersAllowed),(4,allowed))
                self.assertEqual((self.settings.NumPublicConnections,
                                  self.settings.NumPrivateConnections),(public,private))

    def join_guest(self,team,*,pending=True):
        guest = self.member(pending=pending)
        self.lobby.joined(self.pc,guest)
        if pending:
            self.gri.PRIArray.append(guest.PlayerReplicationInfo)
            self.game.NumPlayers += 1
        before = self.game.ChangeTeam.call_count
        self.lobby.joined(self.pc,guest)
        self.tick()
        self.assertEqual(self.game.ChangeTeam.call_count,before)
        self.assertIs(guest.PlayerReplicationInfo.Team,self.teams[team])
        return guest

    def leave_guest(self,guest):
        pri = guest.PlayerReplicationInfo
        pri.Team.Size -= 1
        self.gri.PRIArray.remove(pri)
        self.game.NumPlayers -= 1
        self.tick()

    def test_sixth_is_never_assigned_and_vacancy_goes_to_next_guest_in_team_zero(self):
        self.enable()
        fifth = self.join_guest(0)
        self.assertEqual([t.Size for t in self.teams],[4,0,1])
        self.assert_limit(5)
        self.game.ChangeTeam.reset_mock()
        sixth = self.member(pending=True)
        self.lobby.joined(self.pc,sixth)
        self.assertIsNone(sixth.PlayerReplicationInfo.Team)
        self.game.ChangeTeam.assert_not_called()
        self.leave_guest(fifth)
        replacement = self.join_guest(0)
        self.game.ChangeTeam.assert_called_once_with(replacement,0,True)
        self.assertIs(self.pc.PlayerReplicationInfo.Team,self.teams[2])
        self.assertEqual([t.Size for t in self.teams],[4,0,1])
        self.assertEqual(self.game.NumPlayers,5)

    def test_new_guest_preassigned_to_host_is_redirected_to_team_zero(self):
        self.enable()
        guest = self.member(pending=True)
        guest.PlayerReplicationInfo.Team = self.teams[2]
        self.teams[2].Size += 1
        self.gri.PRIArray.append(guest.PlayerReplicationInfo)
        self.game.NumPlayers += 1
        self.game.ChangeTeam.reset_mock()
        self.lobby.joined(self.pc,guest)
        self.lobby.joined(self.pc,guest)
        self.game.ChangeTeam.assert_called_once_with(guest,0,True)
        self.others.append(guest)
        self.check_teams()
        self.assert_limit(5)

    def test_full_lobby_rechecks_host_after_map_travel_without_moving_guests(self):
        self.enable()
        self.others.append(self.join_guest(0))
        self.game.ChangeTeam.reset_mock()
        self.pc.PlayerReplicationInfo.Team = self.teams[0]
        self.teams[0].Size,self.teams[2].Size = 5,0
        self.world.PreparingLevelNames = ["Ash_P"]
        self.tick()
        self.world.PreparingLevelNames = []
        self.level._path_name.return_value = "Loader.TheWorld:PersistentLevel"
        self.tick()
        self.level._path_name.return_value = "Ash_P.TheWorld:PersistentLevel"
        self.game.TravelPostCountdownTime = 1
        self.tick()
        self.game.ChangeTeam.assert_not_called()
        self.game.TravelPostCountdownTime = 0
        self.tick()
        self.tick()
        self.game.ChangeTeam.assert_called_once_with(self.pc,2,True)
        self.pc.SetNeedsUpdateOnlineGameSettings.assert_called_once_with()
        self.check_teams()
        self.assert_limit(5)

    def test_all_damage_branches_stay_armed_until_a_full_lobby_can_be_restored(self):
        from weakref import ref
        from ingame.fifth_damage import FifthDamage
        from test_fifth_damage import definition

        table = definition(0)
        sdk = SimpleNamespace(find_object=Mock(return_value=table),weak=ref)
        damage = FifthDamage()
        self.enterContext(patch("ingame.fifth_damage.monotonic",self.clock))

        def verify(enabled):
            self.game.EffectiveNumPlayers = self.game.NumPlayers
            self.clock.return_value += 3.
            damage.update(lambda:self.pc,sdk,self.lobby)
            rows = table.ConditionalInitialization.ConditionalExpressionList
            self.assertEqual([row.Expressions[0].ComparisonOperator for row in rows],
                             [0,0,0,5]*4 if enabled else [0]*16)

        self.enable(1)
        verify(True)
        self.world.NetMode = 2
        for _ in range(4):
            guest = self.join_guest(0)
        verify(True)
        self.lobby.toggle(self.pc,False)
        self.assertTrue(self.lobby.closing)
        verify(True)
        self.leave_guest(guest)
        verify(False)
        self.assert_limit(4)

    def test_late_assignment_to_host_team_repaired_only_after_duel_and_guest_recovery(self):
        self.enable()
        guest = self.join_guest(0)
        self.others.append(guest)
        self.change_team(guest,2,True)
        self.game.ChangeTeam.reset_mock()
        with patch.object(self.gri,"ActiveDuels",[object()]):
            self.tick()
        with patch.object(guest.Pawn,"InjuredState",1):
            self.tick()
        self.game.ChangeTeam.assert_not_called()
        self.tick()
        self.tick()
        self.game.ChangeTeam.assert_called_once_with(guest,0,True)
        self.check_teams()

    def test_foreign_ai_team_is_never_reassigned(self):
        self.enable()
        guest = self.join_guest(0)
        guest.PlayerReplicationInfo.Team = self.teams[1]
        self.teams[0].Size -= 1
        self.teams[1].Size += 1
        self.game.ChangeTeam.reset_mock()
        self.assertIn("non confermata",self.tick())
        self.game.ChangeTeam.assert_not_called()

    def test_sixth_already_in_roster_revokes_grant_without_team_writes(self):
        self.enable()
        self.join_guest(0)
        sixth = self.member()
        self.game.ChangeTeam.reset_mock()
        self.lobby.joined(self.pc,sixth)
        self.assertEqual(self.tick(),lobby._UNSURE)
        self.assertFalse(self.lobby.active)
        self.assertFalse(party_size.valid_host_size(*self.key,5))
        self.game.ChangeTeam.assert_not_called()

    def test_five_player_shutdown_waits_for_one_departure(self):
        self.enable()
        fifth = self.join_guest(0)
        self.game.ChangeTeam.reset_mock()
        self.lobby.toggle(self.pc,False)
        self.assertTrue(self.lobby.closing)
        self.assert_limit(5)
        self.game.ChangeTeam.assert_not_called()
        self.leave_guest(fifth)
        self.game.ChangeTeam.assert_called_once_with(self.pc,0,True)
        self.assert_limit(4)
        self.assertEqual([t.Size for t in self.teams],[4,0,0])

    def test_refused_guest_assignment_never_moves_existing_players_or_uses_ai_team(self):
        self.enable()
        guest = self.member(pending=True)
        self.game.ChangeTeam.reset_mock()
        self.game.ChangeTeam.side_effect = None
        self.game.ChangeTeam.return_value = False
        with self.assertRaises(PatchError):
            self.lobby.joined(self.pc,guest)
        self.game.ChangeTeam.assert_called_once_with(guest,0,True)
        self.assertIsNone(guest.PlayerReplicationInfo.Team)
        self.check_teams()

    def test_restore_waits_during_save_duel_and_host_injury(self):
        self.enable()
        self.game.ChangeTeam.reset_mock()
        with patch.object(self.others[0].PlayerReplicationInfo,"bIsSaving",True):
            self.lobby.toggle(self.pc,False)
            self.assertTrue(self.lobby.closing)
            self.tick()
        with patch.object(self.gri,"ActiveDuels",[object()]):
            self.tick()
        with patch.object(self.pc.Pawn,"InjuredState",2):
            self.tick()
        self.game.ChangeTeam.assert_not_called()
        self.check_teams()
        self.assert_limit(5)
        self.tick()
        self.game.ChangeTeam.assert_called_once_with(self.pc,0,True)
        self.assert_limit(4)

    def test_role_loss_disarms_without_moving_anyone_as_a_client(self):
        self.enable()
        self.world.NetMode = 3
        self.tick()
        self.assertFalse(self.lobby.active)
        self.game.ChangeTeam.assert_called_once_with(self.pc,2,True)
        self.check_teams()

    def test_role_loss_inside_return_call_never_writes_capacity_or_publishes_settings(self):
        self.enable()
        def lose_role(*args):
            restored = self.change_team(*args)
            self.world.NetMode = 3
            return restored
        self.game.ChangeTeam.reset_mock()
        self.game.ChangeTeam.side_effect = lose_role
        self.pc.SetNeedsUpdateOnlineGameSettings.reset_mock()
        with self.assertRaisesRegex(PatchError,"Ripristino"):
            self.lobby.toggle(self.pc,False)
        self.tick()
        self.assertFalse(self.lobby.active)
        self.assertFalse(party_size.valid_host_size(*self.key,5))
        self.game.ChangeTeam.assert_called_once_with(self.pc,0,True)
        self.assertEqual((self.game.MaxPlayers,self.game.MaxPlayersAllowed),(5,5))
        self.assertEqual(self.settings.NumPrivateConnections,5)
        self.pc.SetNeedsUpdateOnlineGameSettings.assert_not_called()

    def test_refused_host_return_keeps_ownership_and_retries_at_five_second_intervals(self):
        self.enable()
        self.game.ChangeTeam.reset_mock()
        self.game.ChangeTeam.side_effect = None
        self.game.ChangeTeam.return_value = False
        self.lobby.toggle(self.pc,False)
        self.assertTrue(self.lobby.closing)
        self.game.ChangeTeam.assert_called_once_with(self.pc,0,True)
        for _ in range(4):
            self.tick()
        self.game.ChangeTeam.assert_called_once()
        self.tick()
        self.assertEqual(self.game.ChangeTeam.call_count,2)
        self.assert_limit(5)
        self.check_teams()
        self.game.ChangeTeam.side_effect = self.change_team
        for _ in range(4):
            self.tick()
        self.assertEqual(self.game.ChangeTeam.call_count,2)
        self.tick()
        self.assertEqual(self.game.ChangeTeam.call_count,3)
        self.assertIs(self.pc.PlayerReplicationInfo.Team,self.teams[0])
        self.assertFalse(self.lobby.closing)
        self.assert_limit(4)

    def test_replacement_team_is_never_treated_as_owned(self):
        self.enable()
        replacement = Actor("TeamInfo",TeamIndex=2,Size=1)
        self.pc.PlayerReplicationInfo.Team = self.teams[2] = replacement
        self.game.ChangeTeam.reset_mock()
        self.lobby.joined(self.pc,self.member(pending=True))
        self.tick()
        try:
            self.lobby.toggle(self.pc,False)
        except PatchError:
            pass
        self.game.ChangeTeam.assert_not_called()
        self.assertIs(self.pc.PlayerReplicationInfo.Team,replacement)
        self.assertEqual(replacement.Size,1)
