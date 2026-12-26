"""Replay the menu hook boundary without a running game or SDK."""
from enum import IntEnum
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"app"))
from ingame.server_frontend import Frontend, character, live_mode, online_in_game, matches_binding


class Object:
    def __init__(self, kind, address, **attrs):
        self.Class = SimpleNamespace(Name=kind)
        self.Name = kind+"_0"
        self._get_address = lambda:address
        self.__dict__.update(attrs)


class ServerFrontendTests(unittest.TestCase):
    def setUp(self):
        self.handlers = {}
        self.front = Frontend()
        self.assertTrue(self.front.bind(self.bind))
        self.desc = Object("PlayerClassDefinition", 9,
                           _path_name=Mock(return_value="GD_Soldier.Character.CharClass_Soldier"))
        self.save = Object("PlayerSaveGame", 8, PlayerClassDefinition=self.desc,
                           SaveGuid=SimpleNamespace(A=-1, B=1, C=2, D=3), SaveGameId=1,
                           LastPlaythroughNumber=0, bShowNewPlaythroughNotification=False)
        self.settings = Object("WillowOnlineGameSettings", 7)
        self.provider = Object("WillowScrollingListDataProviderFrontEnd", 6,
                               HandleClick=Mock(return_value=True))
        self.items = Object("WillowScrollingList", 5, GetCurrentDataProvider=lambda:self.provider,
                            IndexToEventId=[6, 0, 3], GetSelectedIndex=lambda:0)
        self.movie = Object("FrontendGFxMovie", 4, TheList=self.items, GetWPCOwner=lambda:self.pc,
                            IsOverlayMenuOpen=Mock(return_value=False), bRenderingDisabled=False,
                            bSplitJoinInProgress=False, bSplitJoinAwaitingNetworkTransition=False,
                            bMatchmakingInProgress=False, ConnectingDlg=None, ConfirmDisconnectDlg=None,
                            ConfirmReturnToTitleDlg=None, SaveGameDlg=None, MatchmakingDialog=None,
                            OptionsMovie=None, MatchmakingMovie=None, ServerBrowserMovie=None,
                            AccountMovie=None, MarketplaceMovie=None, NetworkOptionsMovie=None,
                            GetNetworkType=Mock(return_value=0), GetInviteType=Mock(return_value=1))
        self.items.MyOwnerMovie = self.movie
        self.pc = Object("WillowPlayerController", 3, WorldInfo=SimpleNamespace(NetMode=0),
                         SaveGameFileId=1, PlayerClass=self.desc, GetCurrentPlaythrough=lambda:0,
                         LastLoadedSaveGame=None,
                         bDeleteMe=False, bReturningToMenu=False, bWaitingForSaveGameId=False,
                         bWaitingForAsyncCharacterLoad=False, bLoadingCharacterPackageForClassSwitch=False,
                         IsLoadingMoviePlaying=lambda:False, GetFrontendMovie=lambda:self.movie,
                         GetCharacterSelectMovie=lambda:None, HasCachedSaveGame=lambda:True,
                         IsPublicModeDisabled=Mock(return_value=False),
                         CheckCanUpdateInviteType=Mock(return_value=True),
                         AttemptInternetInviteTypeTransition=Mock(),
                         GetCachedSaveGame=lambda:self.save, GetOnlineGameSettingsViaDatastore=lambda:self.settings)
        self.expected = character(self.pc)
        self.assertRegex(self.expected, r"^[0-9a-f]{64}$")

    def bind(self, name, handler, *, required):
        self.assertFalse(required)
        self.assertNotIn(name, self.handlers)
        self.handlers[name] = handler
        return True

    def add(self, disabled=False, event=0):
        hook = self.handlers["WillowGame.WillowScrollingList:AddListItem"]
        self.assertIsNone(hook(self.items, SimpleNamespace(EventID=event, bDisabled=disabled)))

    def refused(self):
        digest, status = self.front.inspect(self.pc)
        self.assertEqual(digest, "")
        self.assertTrue(status)
        with self.assertRaises(ValueError):
            self.front.launch(self.pc, self.expected)
        self.provider.HandleClick.assert_not_called()

    def test_only_enabled_continue_can_be_dispatched_never_selected_index(self):
        self.assertTrue(self.front.bind(self.bind))
        self.refused()
        self.assertIn("Riapri il menu principale", self.front.inspect(self.pc)[1])
        self.add(event=6)
        self.refused()
        self.add(disabled=True)
        self.refused()
        self.add()
        self.add(event=6)
        digest, msg = self.front.inspect(self.pc)
        self.assertEqual(digest, self.expected)
        self.assertIn("Solo amici online", msg)
        self.provider.HandleClick.assert_not_called()
        self.assertIn("richiesto", self.front.launch(self.pc, digest))
        self.provider.HandleClick.assert_called_once_with(0, self.items)
        self.pc.CheckCanUpdateInviteType.assert_not_called()
        self.pc.AttemptInternetInviteTypeTransition.assert_not_called()
        self.add()
        with self.assertRaises(ValueError):
            self.front.launch(self.pc, digest)
        self.provider.HandleClick.assert_called_once()

    def test_hooks_missing_or_partial(self):
        for result in ([False], [True, False], RuntimeError("no hooks")):
            with self.subTest(result=result):
                self.front = Frontend()
                self.assertFalse(self.front.bind(Mock(side_effect=result)))
                self.refused()

    def test_clear_disable_reuse_and_missing_row_revoke_previous_observation(self):
        self.add()
        clear = self.handlers["WillowGame.WillowScrollingList:ClearListItems"]
        self.assertIsNone(clear(self.items, None))
        self.refused()
        self.add()
        self.add(disabled=True)
        self.refused()
        self.add()
        for bad in ([6, 2], [], [False], [0, 0], ["0"]):
            with self.subTest(events=bad), patch.object(self.items, "IndexToEventId", bad):
                self.refused()
        for obj in (self.movie, self.items):
            with patch.object(obj, "_get_address", return_value=99):
                self.refused()

    def test_other_menus_and_same_event_in_different_provider_cannot_launch(self):
        self.add()
        for obj, kind in ((self.movie, "PauseGFxMovie"), (self.movie, "LobbyGFxMovie"),
                          (self.provider, "WillowScrollingListDataProviderExtras"),
                          (self.provider, "WillowScrollingListDataProviderLobby")):
            with self.subTest(kind=kind), patch.object(obj.Class, "Name", kind):
                self.refused()
        with patch.object(self.movie, "GetWPCOwner", return_value=object()):
            self.refused()
        with patch.object(self.items, "MyOwnerMovie", object()):
            self.refused()

    def test_network_guard_rejects_invite_only_and_unresolved_settings(self):
        self.add()
        for field, mode in (("GetNetworkType", 1), ("GetNetworkType", 2),
                            ("GetNetworkType", False), ("GetNetworkType", None),
                            ("GetInviteType", 3), ("GetInviteType", 0), ("GetInviteType", "1"),
                            ("GetInviteType", True), ("GetInviteType", None)):
            with self.subTest(field=field, mode=mode), patch.object(self.movie, field, return_value=mode):
                self.refused()
        with patch.object(self.settings, "Name", "Default__WillowOnlineGameSettings"):
            self.refused()
        for net in (3, False, None):
            with patch.object(self.pc.WorldInfo, "NetMode", net):
                self.refused()
        class Invite(IntEnum):
            FriendsOnly = 1
        self.movie.GetInviteType.return_value = Invite.FriendsOnly
        self.assertEqual(self.front.inspect(self.pc)[0], self.expected)

    def test_public_can_continue_with_a_verified_selection_and_no_invite_change(self):
        self.add()
        class Invite(IntEnum):
            Public = 2
        self.movie.GetInviteType.return_value = Invite.Public
        digest, message = self.front.inspect(self.pc)
        self.assertEqual(self.expected,digest)
        self.assertIn("Pubblica online",message)
        self.assertEqual(self.front.ensure_public(self.pc, digest, 0), "")
        self.pc.CheckCanUpdateInviteType.assert_not_called()
        self.pc.AttemptInternetInviteTypeTransition.assert_not_called()
        self.front.launch(self.pc,digest)
        self.provider.HandleClick.assert_called_once_with(0,self.items)

    def test_public_request_once_waits_for_readback_and_separate_continue(self):
        self.add()
        digest, _ = self.front.inspect(self.pc)
        attempt = self.pc.AttemptInternetInviteTypeTransition
        attempt.return_value = True
        waiting = self.front.ensure_public(self.pc, digest, 0)
        self.assertIn("Pubblica online", waiting)
        self.assertEqual(self.front.ensure_public(self.pc, digest, 3), waiting)
        self.pc.IsPublicModeDisabled.assert_called_once_with()
        self.pc.CheckCanUpdateInviteType.assert_called_once_with(2, False)
        attempt.assert_called_once_with(2, False)
        self.movie.GetInviteType.return_value = 2
        self.assertEqual(self.front.ensure_public(self.pc, digest, 4), "")
        self.assertIn("Pubblica online", self.front.inspect(self.pc)[1])
        self.provider.HandleClick.assert_not_called()
        self.front.launch(self.pc, digest)
        self.provider.HandleClick.assert_called_once_with(0, self.items)

    def test_public_timeout_never_resends_and_manual_public_is_recognized(self):
        self.add()
        del self.pc.IsPublicModeDisabled
        waiting = self.front.ensure_public(self.pc, self.expected, 100)
        self.assertEqual(self.front.ensure_public(self.pc, self.expected, 114.99), waiting)
        for now in (115, 130):
            with self.assertRaisesRegex(ValueError, "Pubblica online"):
                self.front.ensure_public(self.pc, self.expected, now)
        self.movie.GetInviteType.return_value = 2
        self.assertEqual(self.front.ensure_public(self.pc, self.expected, 131), "")
        self.pc.AttemptInternetInviteTypeTransition.assert_called_once_with(2, False)
        self.provider.HandleClick.assert_not_called()

    def test_public_request_rechecks_menu_save_and_network_before_dispatch(self):
        self.add()
        digest, _ = self.front.inspect(self.pc)
        for obj, field, value in ((self.save, "SaveGameId", 2), (self.movie, "ConnectingDlg", object()),
                                  (self.movie, "GetInviteType", Mock(return_value=0)),
                                  (self.movie, "GetNetworkType", Mock(return_value=1)),
                                  (self.movie, "GetNetworkType", Mock(return_value=2)),
                                  (self.pc.WorldInfo, "NetMode", 3)):
            with self.subTest(field=field, value=value), patch.object(obj, field, value):
                with self.assertRaises(ValueError):
                    self.front.ensure_public(self.pc, digest, 1)
        with self.assertRaises(ValueError):
            self.front.ensure_public(self.pc, "", 1)
        self.pc.CheckCanUpdateInviteType.assert_not_called()
        self.pc.AttemptInternetInviteTypeTransition.assert_not_called()

    def test_public_request_requires_explicit_game_permission(self):
        self.add()
        for check, rejected in (("IsPublicModeDisabled", (True, None, 0)),
                                ("CheckCanUpdateInviteType", (False, None, 1))):
            for value in rejected:
                with self.subTest(check=check, value=value), patch.object(self.pc, check, return_value=value):
                    with self.assertRaisesRegex(ValueError, "Pubblica online"):
                        self.front.ensure_public(self.pc, self.expected, 1)
        self.pc.AttemptInternetInviteTypeTransition.assert_not_called()
        self.provider.HandleClick.assert_not_called()

    def test_public_uncertain_dispatch_redacts_error_and_never_retries(self):
        self.add()
        attempt = self.pc.AttemptInternetInviteTypeTransition
        attempt.side_effect = RuntimeError("private data")
        with self.assertRaises(ValueError) as error:
            self.front.ensure_public(self.pc, self.expected, 0)
        self.assertNotIn("private data", str(error.exception))
        self.assertTrue(self.front.ensure_public(self.pc, self.expected, 1))
        attempt.assert_called_once_with(2, False)
        self.provider.HandleClick.assert_not_called()

    def test_busy_or_prompt_blocks_request_without_dismissing_anything(self):
        self.add()
        for obj, field in ((self.pc, "bWaitingForAsyncCharacterLoad"), (self.pc, "bWaitingForSaveGameId"),
                           (self.pc, "bReturningToMenu"), (self.save, "bShowNewPlaythroughNotification"),
                           (self.movie, "bMatchmakingInProgress"), (self.movie, "bSplitJoinInProgress"),
                           (self.movie, "bRenderingDisabled"), (self.movie, "SaveGameDlg"),
                           (self.movie, "NetworkOptionsMovie"), (self.movie, "ConfirmDisconnectDlg")):
            with self.subTest(field=field), patch.object(obj, field, True):
                self.refused()
        for active in (True, None):
            with patch.object(self.movie, "IsOverlayMenuOpen", return_value=active):
                self.refused()
        with patch.object(self.pc, "GetCharacterSelectMovie", return_value=object()):
            self.refused()
        self.assertEqual(self.front.inspect(self.pc)[0], self.expected)

    def test_launch_rechecks_network_and_digest_after_successful_inspect(self):
        self.add()
        self.assertEqual(self.front.inspect(self.pc)[0], self.expected)
        for invite in (0, 2):
            self.movie.GetInviteType.return_value = invite
            with self.assertRaisesRegex(ValueError, "Solo amici online"):
                self.front.launch(self.pc, self.expected)
            self.provider.HandleClick.assert_not_called()
        self.movie.GetInviteType.return_value = 1
        for obj, field, new in ((self.save, "SaveGameId", 2), (self.save, "LastPlaythroughNumber", 1),
                                (self.save.SaveGuid, "D", -80),
                                (self.desc._path_name, "return_value", "GD_Siren.Character.CharClass_Siren")):
            with self.subTest(field=field), patch.object(obj, field, new):
                self.assertNotEqual(character(self.pc), self.expected)
                with self.assertRaises(ValueError):
                    self.front.launch(self.pc, self.expected)
        for wrong in ("", None, self.expected.upper(), Mock()):
            with self.assertRaises(ValueError):
                self.front.launch(self.pc, wrong)
        self.provider.HandleClick.assert_not_called()

    def test_cached_save_required_for_binding_and_empty_guid_is_rejected(self):
        self.add()
        for obj, field, value in ((self.pc, "HasCachedSaveGame", lambda:False),
                                  (self.pc, "GetCachedSaveGame", lambda:None),
                                  (self.save, "SaveGuid", SimpleNamespace(A=0, B=0, C=0, D=0)),
                                  (self.save.SaveGuid, "A", True), (self.save.SaveGuid, "B", 2**32),
                                  (self.save, "SaveGameId", -1), (self.save, "LastPlaythroughNumber", 3),
                                  (self.save, "PlayerClassDefinition", None)):
            with self.subTest(field=field), patch.object(obj, field, value):
                self.assertFalse(character(self.pc))
                self.refused()
        self.save.SaveGuid.A = 2**32-1
        self.save.ExpLevel = 30
        self.assertEqual(character(self.pc), self.expected)

    def test_failure_after_dispatch_is_not_replayed_or_logged_verbatim(self):
        self.add()
        for error in (False, RuntimeError("private data")):
            self.front = Frontend()
            self.handlers.clear()
            self.front.bind(self.bind)
            self.add()
            self.provider.HandleClick = Mock(side_effect=[error, True])
            for attempt in range(2):
                with self.assertRaises(ValueError) as caught:
                    self.front.launch(self.pc, self.expected)
                self.assertNotIn("private data", str(caught.exception))
            self.provider.HandleClick.assert_called_once_with(0, self.items)

    def test_loaded_save_identity_uses_live_controller_not_transient_fields_or_cache(self):
        self.add()
        paired = self.front.inspect(self.pc)[0]
        self.pc.LastLoadedSaveGame = Object("PlayerSaveGame", 30, PlayerClassDefinition=self.desc,
                                            SaveGuid=SimpleNamespace(A=2**32-1, B=1, C=2, D=3))
        self.pc.HasCachedSaveGame = Mock(return_value=False)
        self.pc.GetCachedSaveGame = Mock(return_value=None)
        self.assertEqual(character(self.pc), paired)
        self.pc.LastLoadedSaveGame.SaveGameId = -1
        self.pc.LastLoadedSaveGame.LastPlaythroughNumber = 2
        self.assertEqual(character(self.pc), paired)
        self.pc.HasCachedSaveGame.assert_not_called()
        self.pc.GetCachedSaveGame.assert_not_called()

    def test_different_or_invalid_loaded_guid_never_uses_matching_menu_cache(self):
        self.pc.LastLoadedSaveGame = Object("PlayerSaveGame", 30, PlayerClassDefinition=self.desc,
                                            SaveGuid=SimpleNamespace(A=-1, B=1, C=2, D=9))
        self.assertNotEqual(character(self.pc), self.expected)
        self.pc.LastLoadedSaveGame.SaveGuid = SimpleNamespace(A=0, B=0, C=0, D=0)
        self.assertEqual(character(self.pc), "")
        self.pc.LastLoadedSaveGame = object()
        self.assertEqual(character(self.pc), "")

    def test_live_character_class_fallback_and_mismatch(self):
        self.desc._path_name.return_value = "GD_Tulip_Mechromancer.Character.CharClass_Mechromancer"
        self.pc.SaveGameFileId = self.save.SaveGameId = 6
        self.add()
        paired = self.front.inspect(self.pc)[0]
        self.assertTrue(paired)
        self.pc.CharacterClass = self.desc
        self.pc.PlayerClass = None
        self.assertEqual(character(self.pc), paired)
        self.pc.PlayerClass = Object("PlayerClassDefinition", 17,
                                     _path_name=lambda:"GD_Siren.Character.CharClass_Siren")
        self.assertEqual(character(self.pc), "")
        self.pc.PlayerClass = None
        self.save.SaveGuid.D += 1
        self.assertNotEqual(character(self.pc), paired)

    def test_controller_must_confirm_class_slot_and_difficulty_for_either_source(self):
        other = Object("PlayerClassDefinition", 31, _path_name=lambda:"GD_Siren.Character.CharClass_Siren")
        for loaded in (self.save, None):
            self.pc.LastLoadedSaveGame = loaded
            for name, value in (("SaveGameFileId", 2), ("GetCurrentPlaythrough", lambda:1),
                                ("SaveGameFileId", True), ("GetCurrentPlaythrough", lambda:False),
                                ("PlayerClass", other), ("PlayerClass", None),
                                ("bWaitingForAsyncCharacterLoad", True), ("bWaitingForSaveGameId", True)):
                with self.subTest(loaded=loaded is not None, field=name), patch.object(self.pc, name, value):
                    actual = character(self.pc)
                    self.assertNotEqual(actual, self.expected)
                    if loaded is None or name not in ("SaveGameFileId", "GetCurrentPlaythrough"):
                        self.assertEqual(actual, "")
            self.assertEqual(character(self.pc), self.expected)

    def test_binding_follows_only_the_paired_save_across_all_three_playthroughs(self):
        self.add()
        digests = []
        for play in range(3):
            self.save.LastPlaythroughNumber = play
            digests.append(self.front.inspect(self.pc)[0])
        self.assertEqual(len(set(digests)), 3)
        self.pc.SetCurrentPlaythrough = Mock()
        self.pc.SetCurrentOverpowerLevel = Mock()
        self.save.LastOverpowerChoice = 3
        for play, digest in enumerate(digests):
            self.save.LastPlaythroughNumber = play
            self.pc.GetCurrentPlaythrough = Mock(return_value=play)
            for paired in digests:
                for in_game in (False, True):
                    with self.subTest(play=play, paired=paired, in_game=in_game):
                        self.assertTrue(matches_binding(self.pc, digest, paired, in_game=in_game))
                        if paired != digest:
                            self.assertFalse(matches_binding(self.pc, paired, paired, in_game=in_game))
            self.assertEqual(self.save.LastPlaythroughNumber, play)
            self.assertEqual(self.save.LastOverpowerChoice, 3)
        self.pc.SetCurrentPlaythrough.assert_not_called()
        self.pc.SetCurrentOverpowerLevel.assert_not_called()
        # Continue still requires the exact digest from the latest menu observation.
        with self.assertRaises(ValueError):
            self.front.launch(self.pc, digests[0])
        self.provider.HandleClick.assert_not_called()
        self.front.launch(self.pc, digests[2])
        self.provider.HandleClick.assert_called_once_with(0, self.items)

    def test_binding_rejects_other_guid_slot_class_and_malformed_digests(self):
        self.add()
        self.save.LastPlaythroughNumber = 1
        self.pc.GetCurrentPlaythrough = lambda:1
        self.pc.LastLoadedSaveGame = self.save
        for obj, field, value in ((self.save.SaveGuid, "A", 10), (self.save, "SaveGameId", 5),
                                  (self.desc._path_name, "return_value", "GD_Siren.Character.CharClass_Siren")):
            with self.subTest(field=field), patch.object(obj, field, value):
                with patch.object(self.pc, "SaveGameFileId", self.save.SaveGameId):
                    digest = self.front.inspect(self.pc)[0]
                    self.assertTrue(digest)
                    self.assertEqual(digest, character(self.pc))
                    for in_game in (False, True):
                        self.assertFalse(matches_binding(self.pc, digest, self.expected, in_game=in_game))
        digest = self.front.inspect(self.pc)[0]
        for bad in (None, "", Mock(), self.expected.upper(), "a"*64):
            with self.subTest(bad=bad):
                self.assertFalse(matches_binding(self.pc, digest, bad))
                self.assertFalse(matches_binding(self.pc, bad, self.expected, in_game=True))
        self.save.LastPlaythroughNumber = 3
        self.pc.GetCurrentPlaythrough = lambda:3
        self.assertFalse(matches_binding(self.pc, digest, self.expected))
        self.assertFalse(matches_binding(self.pc, digest, self.expected, in_game=True))

    def test_binding_checks_actual_loaded_controller_even_if_cache_still_matches(self):
        self.pc.LastLoadedSaveGame = Object("PlayerSaveGame", 30, PlayerClassDefinition=self.desc,
                                            SaveGuid=SimpleNamespace(A=2**32-1, B=1, C=2, D=3))
        self.pc.GetCurrentPlaythrough = lambda:2
        digest = character(self.pc)
        self.assertTrue(matches_binding(self.pc, digest, self.expected, in_game=True))
        self.assertFalse(matches_binding(self.pc, digest, self.expected))
        self.assertFalse(matches_binding(self.pc, self.expected, self.expected, in_game=True))
        self.pc.LastLoadedSaveGame.SaveGuid.B = 2
        self.assertFalse(matches_binding(self.pc, character(self.pc), self.expected, in_game=True))
        self.pc.LastLoadedSaveGame = None
        self.assertFalse(matches_binding(self.pc, digest, self.expected, in_game=True))
        self.assertTrue(matches_binding(self.pc, self.expected, self.expected))

    def game_hud(self):
        live = Object("WillowOnlineGameSettings", 16)
        interface = SimpleNamespace(GetGameSettings=Mock(return_value=live))
        self.pc.WorldInfo.Game = SimpleNamespace(GameInterface=interface)
        self.pc.WorldInfo.NetMode = 2
        self.pc.PlayerReplicationInfo = SimpleNamespace(SessionName="Game")
        self.pc.GetFrontendMovie = Mock(side_effect=AssertionError())
        hud = Object("WillowHUDGFxMovie", 15, GetWillowOwner=lambda:self.pc,
                     GetNetworkType=Mock(return_value=0), GetInviteType=Mock(return_value=1))
        self.pc.GetHUDMovie = Mock(return_value=hud)
        return hud, interface, live

    def test_in_game_friends_checks_every_available_source_through_hud_only(self):
        hud, interface, live = self.game_hud()
        class Invite(IntEnum):
            FriendsOnly = 1
        hud.GetInviteType.return_value = Invite.FriendsOnly
        self.assertTrue(online_in_game(self.pc))
        self.pc.GetFrontendMovie.assert_not_called()
        interface.GetGameSettings.assert_called_once_with("Game")
        for settings in (self.settings, live):
            hud.GetNetworkType.assert_any_call(settings)
            hud.GetInviteType.assert_any_call(settings)
        with patch.object(self.pc, "GetOnlineGameSettingsViaDatastore", return_value=None):
            self.assertTrue(online_in_game(self.pc))
            interface.GetGameSettings.return_value = None
            self.assertFalse(online_in_game(self.pc))
        self.pc.WorldInfo.NetMode = 0
        self.assertTrue(online_in_game(self.pc))
        interface.GetGameSettings.side_effect = RuntimeError("unavailable session")
        self.assertFalse(online_in_game(self.pc))

    def test_live_and_cached_public_lobby_are_accepted_but_not_invite_only(self):
        hud, interface, _ = self.game_hud()
        hud.GetInviteType.return_value = 2
        self.assertTrue(online_in_game(self.pc))
        interface.GetGameSettings.return_value = None
        self.assertTrue(online_in_game(self.pc))
        for value in (0,3,"2",2.,None,False):
            hud.GetInviteType.return_value = value
            self.assertFalse(online_in_game(self.pc))

    def test_live_mode_reports_only_consistent_available_settings(self):
        hud, interface, live = self.game_hud()
        self.assertEqual(live_mode(self.pc), "Solo amici online")
        hud.GetInviteType.side_effect = lambda item: 2 if item is live else 1
        self.assertEqual(live_mode(self.pc), "")
        hud.GetInviteType.side_effect = None
        hud.GetInviteType.return_value = 2
        self.assertEqual(live_mode(self.pc), "Pubblica online")
        interface.GetGameSettings.return_value = None
        self.assertEqual(live_mode(self.pc), "Pubblica online")
        self.pc.GetOnlineGameSettingsViaDatastore = lambda:None
        self.assertEqual(live_mode(self.pc), "")
        interface.GetGameSettings.side_effect = RuntimeError("private data")
        self.assertEqual(live_mode(self.pc), "")

    def test_in_game_friends_rejects_conflicting_or_malformed_settings(self):
        hud, _, live = self.game_hud()
        for settings in (live, self.settings):
            for field, mode, allowed in (("GetInviteType", 0, 1), ("GetInviteType", 2, 1),
                                         ("GetInviteType", True, 1), ("GetNetworkType", 1, 0),
                                         ("GetNetworkType", None, 0), ("GetNetworkType", False, 0)):
                def check(item):
                    return mode if item is settings else allowed
                with self.subTest(field=field, mode=mode), patch.object(hud, field, side_effect=check):
                    self.assertFalse(online_in_game(self.pc))
            with patch.object(settings, "Name", "Default__WillowOnlineGameSettings"):
                self.assertFalse(online_in_game(self.pc))
            with patch.object(settings.Class, "Name", "OnlineGameSettings"):
                self.assertFalse(online_in_game(self.pc))

    def test_in_game_friends_rejects_wrong_owner_client_and_missing_hud(self):
        hud, _, _ = self.game_hud()
        for obj, field, value in ((self.pc, "GetHUDMovie", lambda:None), (self.pc, "bDeleteMe", True),
                                  (self.pc, "bReturningToMenu", True), (self.pc.WorldInfo, "NetMode", 3),
                                  (self.pc.WorldInfo, "NetMode", False), (hud, "GetWillowOwner", lambda:object()),
                                  (hud, "Name", "Default__WillowHUDGFxMovie"),
                                  (hud.Class, "Name", "FrontendGFxMovie")):
            with self.subTest(field=field), patch.object(obj, field, value):
                self.assertFalse(online_in_game(self.pc))
        hud.GetNetworkType.assert_not_called()
        hud.GetInviteType.assert_not_called()
        self.pc.GetFrontendMovie.assert_not_called()

    def test_native_dispatch_cannot_reenter(self):
        self.add()
        def reenter(event, items):
            with self.assertRaises(ValueError):
                self.front.launch(self.pc, self.expected)
            return True
        self.provider.HandleClick.side_effect = reenter
        self.front.launch(self.pc, self.expected)
        self.provider.HandleClick.assert_called_once_with(0, self.items)
