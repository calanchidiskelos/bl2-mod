"""Replay a host boot using the bridge and worker boundaries, without launching BL2."""
from pathlib import Path
import sys
from types import SimpleNamespace as Obj
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"app"))
import deathtrap
from ingame import runtime, server_mode as mode


SAVE = "a"*64
STAMP = (101,102,103,104)
ROBOT = deathtrap.Tuning(5,10,13)
SOLO_PLAN = ("hosting","commands_only","voice_muted","fifth","farm","missions","party_tp","rank50","robot")
COOP_PLAN = (*SOLO_PLAN,"exit_key")
PAYLOADS = {"farm":mode._FARM, "robot":ROBOT}


class PerformanceContextTests(unittest.TestCase):
    def setUp(self):
        self.clock = self.enterContext(patch.object(mode, "monotonic_ns", return_value=0))
        self.host = Obj(Ping=254)
        self.world = Obj(GRI=Obj(PRIArray=[self.host]), PawnList=None)
        self.pc = Obj(WorldInfo=self.world, PlayerReplicationInfo=self.host)

    def pawn(self, addr, kind="WillowAIPawn", deleted=False):
        self.world.PawnList = Obj(Class=Obj(Name=kind), WorldInfo=self.world, bDeleteMe=deleted,
                                  NextPawn=self.world.PawnList, _get_address=lambda:addr)
        return self.world.PawnList

    def test_max_guest_ping_and_only_loaded_undeleted_ai(self):
        self.world.GRI.PRIArray = [Obj(Ping=10), self.host, Obj(Ping=0), Obj(Ping=31), Obj()]
        self.pawn(1)
        self.pawn(2, "WillowPlayerPawn")
        self.pawn(3, "WillowVehicle")
        self.pawn(4, deleted=True)
        self.pawn(5)
        self.assertEqual(mode.performance_context(self.pc), {"players":5, "ping_ms":124, "ai":2})

    def test_unavailable_or_invalid_ping_is_not_zero_or_a_host_measurement(self):
        self.assertEqual(mode.performance_context(self.pc), {"players":1, "ai":0})
        for value in (0, True, -1, 256, 11.5, None):
            with self.subTest(value=value):
                self.world.GRI.PRIArray = [self.host, Obj(Ping=value)]
                self.assertEqual(mode.performance_context(self.pc), {"players":2, "ai":0})
        self.world.GRI.PRIArray = [self.host, Obj(Ping=255)]
        self.assertEqual(mode.performance_context(self.pc)["ping_ms"], 1020)
        del self.pc.PlayerReplicationInfo
        self.assertEqual(mode.performance_context(self.pc), {"players":2, "ai":0})

    def test_no_invalid_roster_or_stale_sdk_object_can_break_other_metrics(self):
        self.pawn(1)
        for members in ([], [self.host]*6, None):
            self.world.GRI.PRIArray = members
            self.assertEqual(mode.performance_context(self.pc), {"ai":1})
        self.assertEqual(mode.performance_context(None), {})
        self.world.GRI.PRIArray = [self.host, Obj(Ping=20)]
        self.world.PawnList._get_address = Mock(side_effect=RuntimeError("private"))
        self.assertEqual(mode.performance_context(self.pc), {"players":2, "ping_ms":80})

    def test_inactive_or_missing_slots_do_not_inflate_guest_ping_or_headcount(self):
        self.world.Game = Obj(NumPlayers=1)
        self.world.GRI.PRIArray = [self.host, None, Obj(bIsInactive=True, Ping=250)]
        self.assertEqual(mode.performance_context(self.pc), {"players":1, "ai":0})
        self.world.Game.NumPlayers = 2
        for flag in ("bIsInactive", "bDeleteMe", "bIsSpectator", "bOnlySpectator", "bFromPreviousLevel", "bBot"):
            with self.subTest(flag=flag):
                stale = Obj(Ping=250, **{flag:True})
                self.world.GRI.PRIArray = [self.host, Obj(Ping=12), stale]
                self.assertEqual(mode.performance_context(self.pc), {"players":2, "ping_ms":48, "ai":0})

    def test_unconfirmed_roster_during_loading_or_join_omits_player_metrics(self):
        self.world.Game = Obj(NumPlayers=2)
        self.world.PreparingLevelNames = []
        guest = Obj(Ping=48, _get_address=lambda:55)
        self.world.GRI.PRIArray = [self.host, guest]
        for obj, key, value in (
                (self.world.Game, "NumPlayers", 3),
                (self.world.Game, "TravelCountdownTime", 2),
                (self.world, "NetMode", 0),
                (self.world, "PreparingLevelNames", ["City_P"]),
                (self.world, "CommittedPersistentLevel", None),
                (self.pc, "bReturningToMenu", True),
                (self.world.GRI, "PRIArray", [guest, Obj(Ping=1)]),
                (self.world.GRI, "PRIArray", [self.host, guest, Obj(_get_address=lambda:55)])):
            with self.subTest(key=key), patch.object(obj, key, value, create=True):
                self.assertEqual(mode.performance_context(self.pc), {"ai":0})
        self.assertEqual(mode.performance_context(self.pc), {"players":2, "ping_ms":192, "ai":0})

    def test_identical_ping_values_are_not_an_identity_check(self):
        self.world.GRI.PRIArray = [self.host, Obj(Ping=254)]
        self.assertEqual(mode.performance_context(self.pc), {"players":2, "ping_ms":1016, "ai":0})

    def test_no_partial_ai_count_on_cycle_bad_world_or_missing_link(self):
        tail = self.pawn(1)
        head = self.pawn(2)
        for node, field, value in ((tail, "NextPawn", head), (tail, "WorldInfo", None),
                                   (head, "_get_address", lambda:1), (tail, "_get_address", lambda:0)):
            with self.subTest(field=field), patch.object(node, field, value):
                self.assertEqual(mode.performance_context(self.pc), {"players":1})
        del tail.NextPawn
        self.assertEqual(mode.performance_context(self.pc), {"players":1})

    def test_ai_scan_never_exceeds_256_or_returns_a_count_after_deadline(self):
        for i in range(256):
            self.pawn(i+1)
        self.assertEqual(mode.performance_context(self.pc), {"players":1, "ai":256})
        self.pawn(257)
        self.assertEqual(mode.performance_context(self.pc), {"players":1})
        self.world.PawnList = None
        self.pawn(1)
        self.clock.side_effect = [0, 1, 2_500_000]
        self.assertEqual(mode.performance_context(self.pc), {"players":1})


class SaveExitTests(unittest.TestCase):
    nonce = "b"*32

    def setUp(self):
        self.clock = self.enterContext(patch.object(mode, "monotonic", return_value=0.))
        self.client = Mock()
        self.client.connected.return_value = True
        self.client.take_exit.return_value = self.nonce
        self.client.exit_ack = None
        self.game = Obj(_get_address=lambda:105, Class=Obj(Name="WillowCoopGameInfo"),
                        NumPlayers=1, EffectiveNumPlayers=1, MaxPlayers=5, MaxPlayersAllowed=5,
                        TravelCountdownTime=0, TravelPostCountdownTime=0)
        self.world = Obj(_get_address=lambda:102, NetMode=2, PreparingLevelNames=[], Game=self.game,
                         CommittedPersistentLevel=Obj(_path_name=lambda:"City_P.TheWorld:PersistentLevel",
                                                      _get_address=lambda:107),
                         GRI=Obj(_get_address=lambda:103, ActiveDuels=[], PotentialDuels=[]))
        desc = Obj(Class=Obj(Name="PlayerClassDefinition"), _path_name=lambda:"GD_Test.Character.CharClass_Test")
        self.save = Obj(Class=Obj(Name="PlayerSaveGame"), PlayerClassDefinition=desc,
                        SaveGuid=Obj(A=1,B=2,C=3,D=4), SaveGameId=7, LastPlaythroughNumber=1)
        self.pc = Obj(_get_address=lambda:101, Class=Obj(Name="WillowPlayerController"), WorldInfo=self.world,
                      SaveGameFileId=7, GetCurrentPlaythrough=lambda:1, CharacterClass=desc,
                      LastLoadedSaveGame=self.save, bWaitingForSaveGameId=False, bWaitingForAsyncCharacterLoad=False,
                      bLoadingCharacterPackageForClassSwitch=False, bReturningToMenu=False, bDeleteMe=False,
                      bCinematicMode=False, bIsInHolding=False, TradeManager=None, IsLoadingMoviePlaying=lambda:False,
                      IsPaused=lambda:False, IsPrimaryPlayer=lambda:True, CanSaveGame=lambda:True,
                      ReturnToTitleScreen=Mock(), GetCharacterSelectMovie=lambda:None,
                      HasCachedSaveGame=lambda:True, GetCachedSaveGame=lambda:self.save)
        self.host = self.pc.PlayerReplicationInfo = Obj(
            _get_address=lambda:104, Team=Obj(TeamIndex=2), WorldInfo=self.world, Owner=self.pc,
            bDeleteMe=False, bIsSpectator=False, bOnlySpectator=False, bBot=False, bFromPreviousLevel=False,
            bIsInactive=False, bIsSaving=False, bSaveGameLoaded=True, bGFxMenuOpen=False, InjuredState=0,
            InjuredDeadState=0)
        self.pc.Pawn = Obj(Class=Obj(Name="WillowPlayerPawn"), WorldInfo=self.world, bDeleteMe=False,
                           PlayerReplicationInfo=self.host, Controller=self.pc, InjuredState=0, GetHealth=lambda:10)
        self.world.GRI.PRIArray = [self.host]
        self.mode = mode.Session(Mock(), Mock(), self.client)
        self.mode.attempted = self.mode.started = True
        self.mode.identity = STAMP
        self.mode.expected = mode.server_frontend.character(self.pc)
        # A character paired in normal mode can be playing on TVHM.
        self.client.expected.return_value = self.mode.paired = mode.server_frontend._digest(self.save,7,0)
        self.mode.last = runtime.Reply("tick",True,"",role="solo",
                                       **{**dict.fromkeys(SOLO_PLAN,True),"robot":ROBOT})
        self.mode.todo = ["exit_key"]
        self.mode.front = Mock()

    def tick(self, dt=1, *, idle=True):
        self.clock.return_value += dt
        self.assertTrue(self.mode.tick(lambda:self.pc, idle))
        self.mode.front.launch.assert_not_called()
        self.mode.runtime.request.assert_not_called()

    def menu(self):
        self.world.CommittedPersistentLevel = Obj(_path_name=lambda:"MenuMap.TheWorld:PersistentLevel")
        self.movie = Obj(Class=Obj(Name="FrontendGFxMovie"), GetWPCOwner=lambda:self.pc,
                         bRenderingDisabled=False, IsOverlayMenuOpen=lambda:False,
                         **dict.fromkeys(mode.server_frontend._DIALOGS))
        self.pc.GetFrontendMovie = lambda:self.movie

    def test_dispatch_once_with_save_and_confirm_cached_menu_continuously(self):
        self.tick()
        self.client.take_exit.assert_called_once_with((1,1,0,0,0,0,0,0,0,0,0))
        self.assertEqual(self.client.exit_ack,(self.nonce,"saving",7))
        self.assertIsNone(self.client.presence)
        self.assertIsNone(self.client.metrics)
        self.assertFalse(self.client.network)
        self.mode.reply(runtime.Reply("stop", True, ""))
        self.pc.bReturningToMenu = True
        self.tick()
        self.pc.bReturningToMenu = False
        with patch.object(self,"pc",None):
            self.tick()
        self.assertEqual(self.client.exit_ack,(self.nonce,"saving",7))
        self.menu()
        self.tick()
        self.tick(60)
        self.assertEqual(self.client.exit_ack,(self.nonce,"menu",7))
        self.movie.SaveGameDlg = object()
        self.tick()
        self.movie.SaveGameDlg = None
        self.tick()
        self.assertEqual(self.client.exit_ack,(self.nonce,"failed",7))
        self.pc.ReturnToTitleScreen.assert_called_once_with(False,False)
        self.client.take_exit.assert_called_once()

    def test_incomplete_polls_never_consume_even_with_a_previous_valid_roster(self):
        self.client.presence = (1,1,0,0,0,0,0,0,0,0,0)
        for obj,field,value in ((self.host,"bIsSaving",True),(self.game,"TravelCountdownTime",2),
                                (self.world,"PreparingLevelNames",["Next"]),(self.game,"NumPlayers",2),
                                (self.world.CommittedPersistentLevel,"_get_address",lambda:0)):
            with self.subTest(field=field), patch.object(obj,field,value):
                self.tick()
        self.mode.problem = mode._RESTORE
        self.tick()
        self.client.take_exit.assert_not_called()
        self.pc.ReturnToTitleScreen.assert_not_called()

    def test_native_return_without_committed_level_requires_menu_world_and_frontend(self):
        self.tick()
        self.menu()
        self.world.CommittedPersistentLevel = None
        for path in ("Grass_P.TheWorld.PersistentLevel.WorldInfo",
                     "menumap.TheWorld.PersistentLevel.WorldInfo_",
                     "menumap.TheWorld.PersistentLevel.WorldInfo_x",
                     "menumap.TheWorld.PersistentLevel.Other"):
            self.world._path_name = lambda:path
            self.tick()
            self.assertEqual(self.client.exit_ack,(self.nonce,"saving",7))
        self.world._path_name = lambda:"menumap.TheWorld:PersistentLevel.WorldInfo"
        self.tick()
        self.assertEqual(self.client.exit_ack,(self.nonce,"menu",7))
        self.world._path_name = lambda:"menumap.TheWorld:PersistentLevel.WorldInfo_0"
        self.tick()
        self.assertEqual(self.client.exit_ack,(self.nonce,"menu",7))

    def test_exit_checks_controller_slot_and_names_the_unconfirmed_stage(self):
        self.tick()
        self.menu()
        self.pc.SaveGameFileId = 8
        self.tick()
        self.assertEqual(self.client.exit_ack,(self.nonce,"saving",7))
        self.assertIn("slot del personaggio",self.client.publish.call_args.args[0])
        self.pc.SaveGameFileId = 7
        self.world.CommittedPersistentLevel = None
        self.world._path_name = lambda:"MenuMap.TheWorld.PersistentLevel:WorldInfo"
        self.tick()
        self.assertEqual(self.client.exit_ack,(self.nonce,"menu",7))

    def test_transient_controller_loss_during_travel_then_lowercase_menu(self):
        self.tick()
        self.menu()
        getter = Mock(side_effect=RuntimeError("unload"))
        self.clock.return_value += 1
        self.mode.tick(getter,True)
        self.assertEqual(self.client.exit_ack,(self.nonce,"saving",7))
        self.world.CommittedPersistentLevel._path_name = lambda:"menumap.TheWorld.PersistentLevel"
        self.tick()
        self.assertEqual(self.client.exit_ack,(self.nonce,"menu",7))
        self.clock.return_value += 1
        self.mode.tick(getter,True)
        self.assertEqual(self.client.exit_ack,(self.nonce,"failed",7))

    def test_guest_in_lobby_refused_even_if_ipc_returns_a_nonce(self):
        self.mode.todo = []
        self.game.NumPlayers = self.game.EffectiveNumPlayers = 2
        guest = Obj(**vars(self.host))
        guest.Team,guest._get_address = Obj(TeamIndex=0),lambda:203
        self.world.GRI.PRIArray.append(guest)
        self.tick()
        self.assertEqual(self.client.exit_ack,(self.nonce,"refused",0))
        self.pc.ReturnToTitleScreen.assert_not_called()

    def test_late_join_and_pending_connections_always_refused(self):
        for obj,field,value in ((self.game,"EffectiveNumPlayers",2), (self.game,"NumTravellingPlayers",1),
                                (self.game,"NumSpectators",1), (self.game,"NumPendingPlayers",1),
                                (self.world,"NetDriver",Obj(ClientConnections=[object()]))):
            with self.subTest(field=field), patch.object(obj,field,value,create=True):
                self.client.exit_ack = None
                self.tick()
                self.assertEqual(self.client.exit_ack,(self.nonce,"refused",0))
        self.pc.CanSaveGame = lambda:self.world.GRI.PRIArray.append(None) is None
        self.client.exit_ack = None
        self.tick()
        self.assertEqual(self.client.exit_ack,(self.nonce,"refused",0))
        self.pc.ReturnToTitleScreen.assert_not_called()

    def test_refuse_changed_binding_open_menu_and_unsavable_host(self):
        for obj,field,value in ((self.pc,"IsPrimaryPlayer",lambda:False), (self.pc,"CanSaveGame",lambda:False),
                                (self.host,"bGFxMenuOpen",True),(self.pc,"IsLoadingMoviePlaying",lambda:True),
                                (self.mode,"backup_failed",True), (self.client.expected,"return_value",SAVE)):
            with self.subTest(field=field), patch.object(obj,field,value):
                self.client.exit_ack = None
                self.tick()
                self.assertEqual(self.client.exit_ack,(self.nonce,"refused",0))
        self.tick(idle=False)
        self.pc.ReturnToTitleScreen.assert_not_called()

    def test_no_action_for_missing_or_broken_request(self):
        self.client.take_exit.side_effect = [None, "", Mock(), PermissionError()]
        for _ in range(4):
            self.tick()
        self.pc.ReturnToTitleScreen.assert_not_called()
        self.assertIsNone(self.client.exit_ack)
        self.assertFalse(self.mode.problem)

    def test_exception_after_dispatch_never_retries_or_confirms(self):
        self.pc.ReturnToTitleScreen.side_effect = RuntimeError("private")
        self.tick()
        self.menu()
        self.tick()
        self.assertEqual(self.client.exit_ack,(self.nonce,"failed",7))
        self.pc.ReturnToTitleScreen.assert_called_once_with(False,False)
        self.assertNotIn("private",str(self.client.publish.call_args_list))

    def test_wrong_slot_digest_or_modal_never_authorizes_closing(self):
        self.tick()
        self.menu()
        for obj,field,value in ((self.save,"SaveGameId",8), (self.save.SaveGuid,"A",42),
                                (self.save,"LastPlaythroughNumber",0), (self.movie,"SaveGameDlg",object()),
                                (self.client.expected,"return_value",SAVE), (self.movie,"GetWPCOwner",lambda:None)):
            with self.subTest(field=field), patch.object(obj,field,value):
                self.tick()
                self.assertNotEqual(self.client.exit_ack[1],"menu")
        self.tick(45)
        self.tick()
        self.assertEqual(self.client.exit_ack,(self.nonce,"failed",7))
        self.pc.ReturnToTitleScreen.assert_called_once_with(False,False)


class HostPresetTests(unittest.TestCase):
    def setUp(self):
        self.clock = self.enterContext(patch.object(mode, "monotonic", return_value=0.))
        self.runtime = Mock()
        self.client = Mock()
        self.client.connected.return_value = True
        self.client.expected.return_value = SAVE
        self.client.public_online.return_value = False
        self.mode = mode.Session(self.runtime, Mock(), self.client)
        self.front = self.mode.front = Mock()
        self.front.inspect.return_value = SAVE, "Solo amici online."
        self.front.launch.return_value = "Avvio."
        self.members = [Obj(bIsSaving=False)]
        self.world = Obj(NetMode=0, PreparingLevelNames=[],
                         CommittedPersistentLevel=Obj(_path_name=lambda:"City_P.TheWorld.PersistentLevel"),
                         Game=Obj(NumPlayers=1, TravelCountdownTime=0))
        self.pc = Obj(WorldInfo=self.world, bReturningToMenu=False,
                      IsLoadingMoviePlaying=lambda:False, PlayerReplicationInfo=Obj(bGFxMenuOpen=False),
                      Pawn=Obj(bDeleteMe=False, Class=Obj(Name="WillowPlayerPawn")))
        self.identity = self.enterContext(patch.object(mode.lobby,"_identity",return_value=STAMP+(105,)))
        self.enterContext(patch.object(mode.lobby,"_members",return_value=self.members))
        self.character = self.enterContext(patch.object(mode.server_frontend,"character",return_value=SAVE))

    def tick(self, dt=1, idle=True):
        self.clock.return_value += dt
        return self.mode.tick(lambda:self.pc, idle)

    def start(self):
        self.tick()
        self.tick(4)
        self.front.launch.assert_called_once_with(self.pc,SAVE)

    def test_wait_for_public_mode_and_stable_menu_before_continue(self):
        self.client.public_online.return_value = True
        self.front.ensure_public.return_value = "Attendo conferma"
        self.tick()
        self.tick(5)
        self.front.launch.assert_not_called()
        self.front.ensure_public.return_value = ""
        self.front.inspect.return_value = SAVE, "Pubblica online."
        self.start()

    def test_private_default_does_not_change_any_network_option(self):
        self.start()
        self.front.ensure_public.assert_not_called()

    def test_public_transition_failure_is_visible_and_does_not_launch(self):
        self.client.public_online.return_value = True
        self.front.ensure_public.side_effect = ValueError("Rete non confermata")
        self.tick()
        self.tick(5)
        self.front.ensure_public.assert_called_once()
        self.front.launch.assert_not_called()
        self.assertEqual(self.mode.problem,"Rete non confermata")

    def coop(self, robot=None, robot_ok=True):
        self.start()
        self.world.NetMode = 2
        self.world.Game.NumPlayers = 2
        self.members.append(Obj(bIsSaving=False))
        flags = {"gate": True}
        for action in COOP_PLAN:
            self.tick()
            self.assertEqual(self.mode.pending, action)
            flags[action] = robot if action == "robot" else True
            self.mode.reply(runtime.Reply(action, action != "robot" or robot_ok, "", role="host", **flags))
        self.tick()
        self.runtime.request.reset_mock()
        return flags

    def change_zone(self, package="Ash_P"):
        self.world.CommittedPersistentLevel = Obj(_path_name=lambda:package+".TheWorld:PersistentLevel")

    def reset_tick(self):
        self.mode.reply(runtime.Reply("tick", False, "Dati di gioco non riconosciuti.",
                                      role="waiting", fifth=True))

    def test_periodic_failure_stays_visible_across_other_replies_until_verified(self):
        flags = self.coop()
        for message in (mode.hosting.BACKUP_FAILED, "In attesa di un dialogo.", ""):
            self.mode.reply(runtime.Reply("tick", True, message, role="host", **flags))
            self.tick()
            text = self.client.publish.call_args.args[0]
            self.assertIn("Controlla in F8 • Backup periodico non riuscito", text)
            self.assertNotIn("Mod del gruppo attive", text)
            self.assertFalse(self.mode.problem)
        self.mode.reply(runtime.Reply("tick", True, mode.hosting.BACKUP_VERIFIED, role="host", **flags))
        self.tick()
        self.assertIn("Mod del gruppo attive", self.client.publish.call_args.args[0])
        self.runtime.request.assert_not_called()

    def test_distance_and_network_refresh_on_separate_polls_after_initial_read(self):
        distance = self.enterContext(patch.object(mode, "_distance", return_value=" Compagno lontano."))
        network = self.enterContext(patch.object(mode.server_frontend, "live_mode", return_value="Pubblica online"))
        self.coop()
        self.assertEqual((distance.call_count, network.call_count), (1, 1))
        for step, calls in ((2.5, (2, 1)), (2.5, (2, 2)), (2.5, (3, 2)), (2.5, (3, 3))):
            self.tick(step)
            self.assertEqual((distance.call_count, network.call_count), calls)
            self.assertEqual(self.client.network, "Pubblica online")
            self.assertIn("Compagno lontano", self.client.publish.call_args.args[0])
        self.world.Game.NumPlayers = 1
        self.members.pop()
        self.tick()
        self.assertNotIn("Compagno lontano", self.client.publish.call_args.args[0])

    def test_network_is_dropped_on_return_to_menu_and_remains_unverified(self):
        with patch.object(mode.server_frontend, "live_mode", return_value="Pubblica online") as read:
            self.coop()
            self.assertEqual(self.client.network, "Pubblica online")
            self.pc.bReturningToMenu = True
            self.tick()
            self.assertEqual(self.client.network, "")
            self.client.publish.assert_called_with(mode._LOST)
            self.tick(10)
            self.assertEqual(self.client.network, "")
            read.assert_called_once()

    def test_loading_and_missing_controller_drop_network_until_fresh_confirmation(self):
        with patch.object(mode.server_frontend, "live_mode", side_effect=[
                "Pubblica online", "Solo amici online", "Pubblica online"]) as read:
            self.coop()
            self.tick()
            read.assert_called_once()
            self.world.PreparingLevelNames = ["Ash_P"]
            self.tick()
            self.assertEqual(self.client.network, "")
            self.world.PreparingLevelNames = []
            self.tick()
            self.assertEqual(self.client.network, "Solo amici online")
            with patch.object(self, "pc", None):
                self.tick()
                self.assertEqual(self.client.network, "")
            self.tick()
            self.assertEqual(self.client.network, "Pubblica online")
            self.mode.reply(runtime.Reply("stop", True, ""))
            self.tick()
            self.assertEqual(self.client.network, "")

    def test_partial_farm_is_reported_without_toggling_it(self):
        flags = self.coop()
        for warning, state in (("Funzioni inattive - nemici.", "parziale"),
                               ("Caricamento mappa.", "in attesa")):
            self.mode.reply(runtime.Reply("tick", True, "", role="host", farm_warning=warning, **flags))
            self.tick()
            status = self.client.publish.call_args.args[0]
            self.assertIn(f"Nemici e bottino ({state})", status)
            self.assertNotIn("Mod del gruppo attive", status)
        self.runtime.request.assert_not_called()

    def partial_host(self):
        flags = self.coop()
        self.pc.Pawn._get_address = lambda:999
        for i,p in enumerate(self.members):
            p._get_address = lambda i=i: 100+i
        self.friends = self.enterContext(patch.object(mode.server_frontend,"online_in_game",return_value=True))
        flags.update(farm_warning="Funzioni inattive — bottino e filtro Blu+, rilascio standard, nemici.",
                     farm_missing=("enemies","loot","chance"))
        self.mode.reply(runtime.Reply("tick",True,"",role="host",**flags))
        self.tick()
        return flags

    def test_partial_repair_once_per_incident_and_detailed_labels(self):
        flags = self.partial_host()
        self.assertIn("Nemici e bottino (parziale), Gruppi di nemici, Bottino extra, Rilascio standard",
                      self.client.publish.call_args.args[0])
        self.tick(3)
        self.runtime.request.assert_not_called()
        self.tick()
        self.runtime.request.assert_called_once_with("repair_farm",mode._FARM,server_session=STAMP)
        self.tick(1)
        self.assertEqual(self.mode.pending,"repair_farm")
        self.mode.reply(runtime.Reply("repair_farm",False,"",role="host",**flags))
        for dt in (1,5,50):
            self.tick(dt)
        self.assertEqual(self.runtime.request.call_count,1)
        healthy = dict(flags,farm_warning="",farm_missing=())
        self.mode.reply(runtime.Reply("tick",True,"",role="host",**healthy))
        self.tick()
        self.tick(8)
        self.mode.reply(runtime.Reply("tick",True,"",role="host",**flags))
        self.tick()
        self.tick(4)
        self.assertEqual(self.runtime.request.call_count,2)
        self.mode.reply(runtime.Reply("repair_farm",True,"",role="host",**healthy))
        self.tick()
        self.assertIn("Mod del gruppo attive",self.client.publish.call_args.args[0])

    def test_partial_requires_continuous_stability_in_friends_lobby(self):
        flags = self.partial_host()
        for obj,key in ((self.pc.PlayerReplicationInfo,"bGFxMenuOpen"),(self.members[0],"bIsSaving"),
                        (self.world.Game,"TravelCountdownTime"),(self.world,"PreparingLevelNames")):
            with patch.object(obj,key,["Next"] if key=="PreparingLevelNames" else True):
                self.tick(6)
            self.tick()
        self.tick(5,idle=False)
        self.tick()
        self.members[1]._get_address = lambda:777
        self.tick(5)
        self.friends.return_value = False
        self.tick(5)
        self.friends.return_value = True
        self.tick()
        self.client.expected.return_value = "b"*64
        self.tick(5)
        self.runtime.request.assert_not_called()
        self.mode.reply(runtime.Reply("farm",True,"",role="host",**dict(flags,farm=False,farm_warning="")))
        self.client.expected.return_value = SAVE
        self.tick(5)
        self.tick(5)
        self.runtime.request.assert_not_called()
        self.assertNotIn("farm",self.mode.enabled)

    def test_changed_pairing_breaks_partial_repair_stability_window(self):
        self.partial_host()
        self.client.expected.return_value = "b"*64
        self.tick(5)
        self.client.expected.return_value = SAVE
        self.tick()
        self.tick(3)
        self.runtime.request.assert_not_called()
        self.tick()
        self.runtime.request.assert_called_once_with("repair_farm",mode._FARM,server_session=STAMP)

    def test_loading_and_incomplete_restore_cannot_trigger_repair(self):
        flags = self.partial_host()
        self.mode.reply(runtime.Reply("tick",True,"",role="host",**dict(flags,farm_warning="Caricamento della mappa.")))
        self.tick(7)
        self.tick(7)
        self.mode.reply(runtime.Reply("tick",True,"",role="host",notes=("Ripristino incompleto.",),**flags))
        self.tick(7)
        self.tick(7)
        self.assertIn("Ripristino",self.mode.problem)
        self.runtime.request.assert_not_called()

    def test_worker_repair_needs_bound_request_current_host_and_recent_stamp(self):
        rt = runtime.Runtime()
        try:
            self.assertFalse(rt.request("repair_farm",mode._FARM))
            self.assertFalse(rt.request("repair_farm",None,server_session=STAMP))
            job = runtime._ServerJob(mode._FARM,STAMP)
            data = {"role":"host"}
            rt._role = "host"
            with patch.object(rt,"_context",return_value=data), patch.object(
                    runtime.hosting,"_identity",return_value=(STAMP,True)) as identity, patch.object(
                    rt._core,"repair_farm",return_value=Obj(message="ok")) as repair, patch.object(rt,"_emit") as emit:
                dispatch = lambda value, age=0: rt._dispatch("repair_farm",value,runtime.monotonic()-age)
                with self.assertRaises(runtime.PatchError):
                    dispatch(job)
                rt._hosting = Obj(waiting_until=0)
                with self.assertRaises(runtime.PatchError):
                    dispatch(mode._FARM)
                with self.assertRaises(runtime.PatchError):
                    dispatch(job,6)
                identity.return_value = ((5,6,7,8),True)
                with self.assertRaises(runtime.PatchError):
                    dispatch(job)
                repair.assert_not_called()
                identity.return_value = (STAMP,True)
                dispatch(job)
                repair.assert_called_once_with(data,mode._FARM)
                self.assertEqual(emit.call_args.args[0],"repair_farm")
        finally:
            rt._hosting = None
            rt.close(2.)

    def test_map_reset_while_hosting_restores_only_missing_toggles_in_order(self):
        self.coop(robot=ROBOT)
        self.reset_tick()  # The worker may stop before the SDK sees travel.
        self.tick()
        self.world.PreparingLevelNames = ["Ash_P"]
        self.tick()
        self.world.PreparingLevelNames = []
        self.change_zone("Loader")
        self.tick()
        self.change_zone()
        self.tick()
        self.tick()
        self.runtime.request.assert_not_called()
        flags = {"fifth": True, "gate": True}
        for action in COOP_PLAN:
            if action == "fifth":
                continue
            self.tick()
            self.runtime.request.assert_called_with(action, PAYLOADS.get(action, True),
                                                    server_session=STAMP)
            flags[action] = ROBOT if action == "robot" else True
            self.mode.reply(runtime.Reply(action, True, "", role="host", **flags))
        self.tick()
        self.assertTrue(self.client.publish.call_args.args[0].startswith("Mod ripristinate dopo il cambio mappa. "))
        self.tick(10)
        self.assertNotIn("Mod ripristinate", self.client.publish.call_args.args[0])
        self.assertEqual(self.runtime.request.call_count, len(COOP_PLAN)-1)
        self.assertIn("Mod del gruppo attive", self.client.publish.call_args.args[0])
        self.front.launch.assert_called_once()

    def test_manual_off_before_and_during_recovery_has_priority(self):
        flags = self.coop()
        self.mode.reply(runtime.Reply("dialog_skip", True, "", role="host", dialog_skip=True, **flags))
        for action in ("farm", "dialog_skip", "party_tp", "commands_only", "voice_muted", "rank50", "exit_key"):
            flags[action] = False
            self.mode.reply(runtime.Reply(action, True, "", role="host", **flags))
        self.change_zone()
        self.tick()
        self.reset_tick()
        self.tick(2)
        self.runtime.request.assert_called_once_with("hosting", True, server_session=STAMP)
        self.mode.reply(runtime.Reply("hosting", True, "", role="host", hosting=True, fifth=True))
        self.mode.reply(runtime.Reply("missions", True, "", role="host", hosting=True, fifth=True))
        self.tick(4)
        self.runtime.request.assert_called_once()
        self.assertIn("Nemici e bottino", self.client.publish.call_args.args[0])
        self.assertNotIn("Salta dialoghi", self.client.publish.call_args.args[0])

    def test_manual_teleport_off_survives_travel_while_other_features_recover(self):
        flags = self.coop()
        flags["party_tp"] = False
        self.mode.reply(runtime.Reply("party_tp",True,"",role="host",**flags))
        self.assertNotIn("party_tp",self.mode.enabled)
        self.change_zone()
        self.tick()
        flags["missions"] = flags["exit_key"] = False
        self.mode.reply(runtime.Reply("tick",True,"",role="host",**flags))
        for action in ("missions","exit_key"):
            self.tick(2)
            self.runtime.request.assert_called_with(action,True,server_session=STAMP)
            flags[action] = True
            self.mode.reply(runtime.Reply(action,True,"",role="host",**flags))
        self.tick(10)
        self.assertEqual(self.runtime.request.call_count,2)
        self.assertFalse(self.mode.last.party_tp)
        self.assertIn("party_tp",mode.Session(self.runtime,Mock(),self.client).todo)

    def test_manual_session_settings_stay_off_until_the_next_profile_launch(self):
        flags = self.coop()
        for key in ("commands_only","voice_muted"):
            flags[key] = False
            self.mode.reply(runtime.Reply(key,True,"",role="host",**flags))
            self.assertNotIn(key,self.mode.enabled)
        self.assertIn("party_tp",self.mode.enabled)
        self.change_zone()
        self.tick()
        self.tick(3)
        self.runtime.request.assert_not_called()
        self.assertIn("Chat solo comandi",self.client.publish.call_args.args[0])
        self.assertIn("Silenzia voce",self.client.publish.call_args.args[0])
        self.assertNotIn("Bonus Grado Duro +100%",self.client.publish.call_args.args[0])
        restarted = mode.Session(self.runtime,Mock(),self.client)
        self.assertTrue({"commands_only","voice_muted"}.issubset(restarted.todo))
        self.assertIn("rank50",restarted.todo)

    def test_rank50_stays_on_after_guest_rejoins_and_map_changes(self):
        flags = self.coop()
        self.assertTrue(self.mode.last.rank50)
        guest = self.members.pop()
        self.world.Game.NumPlayers = 1
        self.tick()
        self.members.append(guest)
        self.world.Game.NumPlayers = 2
        self.tick()
        self.change_zone()
        self.tick()
        self.mode.reply(runtime.Reply("tick",True,"",role="host",**flags))
        self.tick(3)
        self.tick(10)
        self.runtime.request.assert_not_called()
        self.assertTrue(self.mode.last.rank50)
        self.assertIn("Mod del gruppo attive",self.client.publish.call_args.args[0])

    def test_rank50_manual_off_survives_travel_but_not_a_new_launch(self):
        flags = self.coop()
        self.assertIn("rank50",self.mode.enabled)
        flags["rank50"] = False
        self.mode.reply(runtime.Reply("rank50",True,"",role="host",**flags))
        self.change_zone()
        self.tick()
        self.mode.reply(runtime.Reply("tick",True,"",role="host",**flags))
        self.tick(3)
        self.assertFalse(self.mode.last.rank50)
        self.runtime.request.assert_not_called()
        self.assertEqual(self.mode.enabled,set(COOP_PLAN)-{"rank50","robot"})
        self.assertIn("Bonus Grado Duro +100%",self.client.publish.call_args.args[0])
        self.assertIn("rank50",mode.Session(self.runtime,Mock(),self.client).todo)
        flags["rank50"] = True
        self.mode.reply(runtime.Reply("rank50",True,"",role="host",**flags))
        self.tick()
        self.assertIn("rank50",self.mode.enabled)
        self.assertIn("Mod del gruppo attive",self.client.publish.call_args.args[0])

    def test_rank50_only_recovered_once_after_map_reset(self):
        flags = self.coop()
        self.change_zone()
        self.tick()
        flags["rank50"] = False
        self.mode.reply(runtime.Reply("tick",True,"",role="host",**flags))
        self.tick(3)
        self.runtime.request.assert_called_once_with("rank50",True,server_session=STAMP)
        flags["rank50"] = True
        self.mode.reply(runtime.Reply("rank50",True,"",role="host",**flags))
        self.tick(10)
        self.runtime.request.assert_called_once()

    def test_robot_rechecks_once_even_with_stale_target_in_cache_after_travel(self):
        flags = self.coop(robot=ROBOT)
        self.assertIn("robot",self.mode.enabled)
        self.pc.Pawn = Obj(bDeleteMe=False, Class=Obj(Name="WillowPlayerPawn"))
        self.tick(10)
        self.change_zone()
        self.tick()
        self.tick(3,idle=False)
        self.tick()
        self.runtime.request.assert_not_called()
        self.tick(2)
        self.runtime.request.assert_called_once_with("robot",ROBOT,server_session=STAMP)
        self.mode.reply(runtime.Reply("robot",True,"",role="host",**flags))
        self.tick()
        self.tick(20)
        self.runtime.request.assert_called_once()

    def test_robot_manual_tuning_and_disable_cancel_automatic_recovery(self):
        flags = self.coop(robot=ROBOT)
        for index,tuning in enumerate((deathtrap.Tuning(3,2,15),deathtrap.DEFAULT)):
            flags["robot"] = tuning
            self.mode.reply(runtime.Reply("robot",True,"",role="host",**flags))
            self.change_zone("Map%d_P"%index)
            self.tick()
            self.tick(2)
            self.assertNotIn("robot",self.mode.enabled)
            self.assertIn("Deathtrap",self.client.publish.call_args.args[0])
        self.runtime.request.assert_not_called()

    def test_robot_failure_does_not_block_other_mods_but_stays_visible(self):
        self.coop(robot_ok=False)
        self.tick(5)
        self.assertIn("Deathtrap",self.client.publish.call_args.args[0])
        self.assertTrue(self.mode.last.exit_key)
        self.assertNotIn("robot",self.mode.enabled)
        self.assertFalse(self.mode.problem)
        self.runtime.request.assert_not_called()

    def guest_gaige(self):
        self.members[0] = self.pc.PlayerReplicationInfo
        self.members[0].bIsSaving = False
        guest = self.members[1]
        guest._get_address = lambda:207
        guest.bSaveGameLoaded = True
        guest.Owner = Obj(Class=Obj(Name="WillowPlayerController"),WorldInfo=self.world,
                          PlayerReplicationInfo=guest,bDeleteMe=False,
                          CharacterClass=Obj(Class=Obj(Name="PlayerClassDefinition"),
                                             _path_name=lambda:mode.solo_bl2._GAIGE))
        return guest

    def test_without_gaige_wait_for_new_loaded_guest_and_recheck_only_once(self):
        flags = self.coop()
        self.assertTrue(self.mode.last.exit_key)
        self.assertIn("Mod del gruppo attive",self.client.publish.call_args.args[0])
        guest = self.guest_gaige()
        for obj,key,bad in ((guest,"bSaveGameLoaded",False),(guest.Owner,"bDeleteMe",True),
                            (guest.Owner,"WorldInfo",None),(guest.Owner,"PlayerReplicationInfo",None),
                            (self.pc.PlayerReplicationInfo,"bGFxMenuOpen",True),
                            (self.world.Game,"NumPendingPlayers",1)):
            with self.subTest(key=key),patch.object(obj,key,bad,create=True):
                self.tick(3)
                self.runtime.request.assert_not_called()
        self.tick(3)
        self.runtime.request.assert_called_once_with("robot",ROBOT,server_session=STAMP)
        # A disagreement with the worker must not cause a busy retry loop.
        self.mode.reply(runtime.Reply("robot",True,"",role="host",**flags))
        self.tick(3)
        self.tick(10)
        self.runtime.request.assert_called_once()
        guest._get_address = lambda:208
        # A status inspection may already carry the target. Revalidate this guest.
        flags["robot"] = ROBOT
        self.mode.reply(runtime.Reply("status",True,"",role="host",**flags))
        self.tick(3)
        self.assertEqual(self.runtime.request.call_count,2)
        self.mode.reply(runtime.Reply("robot",True,"",role="host",**flags))
        self.tick(3)
        self.assertIn("robot",self.mode.enabled)
        self.assertIn("Mod del gruppo attive",self.client.publish.call_args.args[0])

    def test_manual_robot_off_while_waiting_prevents_later_guest_activation(self):
        flags = self.coop()
        flags["robot"] = deathtrap.DEFAULT
        self.mode.reply(runtime.Reply("robot",True,"",role="host",**flags))
        self.guest_gaige()
        self.tick(3)
        self.change_zone()
        self.tick()
        self.tick(2)
        self.runtime.request.assert_not_called()

    def test_late_gaige_cannot_bypass_monitor_pairing(self):
        self.coop()
        self.guest_gaige()
        self.client.expected.return_value = "b"*64
        self.tick(3)
        self.assertEqual(self.mode.problem,mode._LOST)
        self.runtime.request.assert_not_called()

    def test_missing_chat_does_not_block_guest_travel_or_loop_on_new_map(self):
        self.start()
        self.world.NetMode = 2
        self.world.Game.NumPlayers = 2
        self.members.append(Obj(bIsSaving=False))
        flags = {"gate":True}
        for action in COOP_PLAN:
            self.tick()
            self.assertEqual(self.mode.pending,action)
            ok = action not in ("party_tp","commands_only")
            flags[action] = None if action == "robot" else ok
            self.mode.reply(runtime.Reply(action,ok,"" if ok else "Chat di BL2 non disponibile.",
                                          role="host",**flags))
        self.tick()
        self.assertIn("Teleport per tutti",self.client.publish.call_args.args[0])
        self.assertIn("Chat solo comandi",self.client.publish.call_args.args[0])
        self.assertNotIn("commands_only",self.mode.enabled)
        self.assertIn("voice_muted",self.mode.enabled)
        self.assertIn("rank50",self.mode.enabled)
        self.assertNotIn("party_tp",self.mode.enabled)
        self.assertTrue(self.mode.last.exit_key)
        self.change_zone()
        self.tick()
        self.tick(3)
        self.tick(10)
        self.assertEqual(self.runtime.request.call_count,len(COOP_PLAN))

    def test_manual_dialog_skip_never_becomes_a_server_preference(self):
        flags = self.coop()
        self.assertFalse(self.mode.last.dialog_skip)
        self.assertIn("Mod del gruppo attive", self.client.publish.call_args.args[0])
        self.mode.reply(runtime.Reply("dialog_skip", True, "", role="host", dialog_skip=True, **flags))
        self.tick()
        self.assertTrue(self.mode.last.dialog_skip)
        self.assertNotIn("dialog_skip", self.mode.enabled)
        restarted = mode.Session(self.runtime, Mock(), self.client)
        self.assertNotIn("dialog_skip", restarted.todo)
        # A world change can revoke the manual toggle. Never silently restore it.
        self.change_zone()
        self.tick()
        self.mode.reply(runtime.Reply("tick", True, "", role="host", **flags))
        self.tick(3)
        self.tick(10)
        self.runtime.request.assert_not_called()
        self.assertFalse(self.mode.last.dialog_skip)
        self.assertIn("Mod del gruppo attive", self.client.publish.call_args.args[0])

    def test_partial_reset_and_subsequent_unchanged_map_do_not_duplicate_requests(self):
        flags = self.coop()
        self.change_zone()
        self.tick()
        flags["farm"] = False
        self.mode.reply(runtime.Reply("tick", True, "", role="host", **flags))
        self.tick(3)
        self.runtime.request.assert_called_once_with("farm", mode._FARM, server_session=STAMP)
        flags["farm"] = True
        self.mode.reply(runtime.Reply("farm", True, "", role="host", **flags))
        self.change_zone("New_P")
        self.tick()
        self.tick(3)
        self.runtime.request.assert_called_once()

    def test_slow_tick_after_travel_can_rearm_only_once(self):
        flags = self.coop()
        self.change_zone()
        self.tick()
        self.tick(3)
        self.tick(3)
        self.runtime.request.assert_not_called()
        self.reset_tick()
        self.tick()
        self.runtime.request.assert_called_once_with("hosting", True, server_session=STAMP)
        self.mode.reply(runtime.Reply("hosting", True, "", role="host", **flags))
        self.reset_tick()
        self.tick()
        self.tick(3)
        self.runtime.request.assert_called_once()

    def test_delayed_worker_reset_cannot_override_manual_setting_or_expiry(self):
        flags = self.coop()
        self.change_zone()
        self.tick()
        self.tick(2)
        flags["farm"] = False
        self.mode.reply(runtime.Reply("farm", True, "", role="host", **flags))
        self.tick()
        self.tick(9)
        self.reset_tick()
        self.tick()
        self.runtime.request.assert_not_called()

    def test_f8_can_delay_but_not_lose_a_detected_reset(self):
        self.coop()
        self.change_zone()
        self.tick()
        self.tick(2)
        self.reset_tick()
        self.tick(1, idle=False)
        self.tick(12, idle=False)
        self.runtime.request.assert_not_called()
        self.tick()
        self.runtime.request.assert_called_once_with("hosting", True, server_session=STAMP)

    def test_manual_off_clears_a_reset_detected_with_f8_open(self):
        flags = self.coop()
        self.change_zone()
        self.tick()
        self.tick(2)
        flags["farm"] = False
        self.mode.reply(runtime.Reply("tick", True, "", role="host", **flags))
        self.tick(idle=False)
        self.mode.reply(runtime.Reply("farm", True, "", role="host", **flags))
        self.tick(10)
        self.runtime.request.assert_not_called()

    def test_failed_backup_during_reactivation_never_starts_remaining_toggles(self):
        self.coop()
        self.change_zone()
        self.reset_tick()
        self.tick()
        self.tick(2)
        self.mode.reply(runtime.Reply("hosting", False, "Backup non disponibile.", role="host"))
        self.tick(5)
        self.change_zone("Another_P")
        self.tick()
        self.tick(3)
        self.runtime.request.assert_called_once_with("hosting", True, server_session=STAMP)
        self.assertIn("backup", self.mode.problem)

    def test_same_map_reset_is_not_a_license_to_retry(self):
        self.coop()
        self.reset_tick()
        self.tick()
        self.change_zone("City_P")  # delimiter change alone is not travel
        self.pc.Pawn = Obj(bDeleteMe=False, Class=Obj(Name="WillowPlayerPawn"))
        self.tick(61)
        self.change_zone()
        self.tick()
        self.tick(4)
        self.runtime.request.assert_not_called()
        self.assertEqual(self.mode.problem, mode._LOST)

    def test_recovery_waits_for_confirmed_save_closed_menus_and_idle_world(self):
        self.coop()
        self.reset_tick()
        self.change_zone()
        self.tick()
        self.character.return_value = ""
        self.tick(3)
        self.character.return_value = SAVE
        self.members[1].bIsSaving = True
        self.tick()
        self.members[1].bIsSaving = False
        self.world.Game.TravelCountdownTime = 1
        self.tick()
        self.world.Game.TravelCountdownTime = 0
        self.pc.IsLoadingMoviePlaying = lambda:True
        self.tick()
        self.pc.IsLoadingMoviePlaying = lambda:False
        self.pc.PlayerReplicationInfo.bGFxMenuOpen = True
        self.tick()
        self.pc.PlayerReplicationInfo.bGFxMenuOpen = False
        self.tick(idle=False)
        self.tick()
        self.runtime.request.assert_not_called()
        self.tick(2)
        self.runtime.request.assert_called_once_with("hosting", True, server_session=STAMP)

    def test_changed_difficulty_or_character_blocks_reactivation(self):
        self.coop()
        self.change_zone()
        self.reset_tick()
        self.tick()
        # server_frontend.character includes save GUID, class, slot and playthrough.
        self.character.return_value = "b"*64
        self.tick(2)
        self.character.return_value = SAVE
        self.tick(5)
        self.runtime.request.assert_not_called()
        self.assertEqual(self.mode.problem, mode._LOST)

    def test_saved_pair_must_still_match_at_reactivation(self):
        self.coop()
        self.change_zone()
        self.reset_tick()
        self.tick()
        self.client.expected.return_value = ""
        self.tick(2)
        self.runtime.request.assert_not_called()
        self.assertEqual(self.mode.problem, mode._LOST)

    def test_guest_worker_reply_is_terminal_even_if_sdk_later_reports_host(self):
        self.coop()
        self.change_zone()
        self.mode.reply(runtime.Reply("tick", False, "", role="guest"))
        self.tick()
        self.tick(3)
        self.runtime.request.assert_not_called()
        self.assertEqual(self.mode.problem, mode._LOST)

    def test_travel_must_keep_controller_world_gri_and_host(self):
        self.coop()
        self.change_zone()
        self.reset_tick()
        self.tick()
        self.identity.return_value = STAMP[:3]+(999,105)
        self.tick(3)
        self.runtime.request.assert_not_called()
        self.assertEqual(self.mode.problem, mode._LOST)

    def test_return_to_menu_while_preparing_stops_recovery(self):
        self.coop()
        self.reset_tick()
        self.change_zone("MenuMap")
        self.world.PreparingLevelNames = ["New_P"]
        self.tick()
        self.world.PreparingLevelNames = []
        self.change_zone()
        self.tick()
        self.tick(3)
        self.runtime.request.assert_not_called()
        self.assertEqual(self.mode.problem, mode._LOST)

    def test_manual_gate_shutdown_cancels_travel_recovery(self):
        self.coop()
        self.reset_tick()
        self.change_zone()
        self.tick()
        self.mode.reply(runtime.Reply("gate", True, "", role="host", fifth=True))
        self.tick(3)
        self.runtime.request.assert_not_called()
        self.assertIn("F8", self.mode.problem)

    def test_no_retry_after_failed_rollback(self):
        self.coop()
        self.mode.reply(runtime.Reply("tick", False, "Ripristino non confermato.", fifth=True))
        self.change_zone()
        self.tick()
        self.tick(3)
        self.runtime.request.assert_not_called()
        self.assertIn("Ripristino", self.mode.problem)

    def test_module_rollback_failure_takes_priority_over_successful_mission_poll(self):
        self.coop()
        self.mode.reply(runtime.Reply("tick", True, "In attesa di un dialogo.", role="host",
                                      hosting=True, fifth=True, missions=True, exit_key=True,
                                      notes=("Ripristino del bottino incompleto.",)))
        self.change_zone()
        self.tick()
        self.tick(3)
        self.runtime.request.assert_not_called()
        self.assertIn("Ripristino", self.mode.problem)

    def test_preserve_first_rollback_module_without_game_text_even_after_new_poll(self):
        self.coop()
        self.mode.reply(runtime.Reply("tick",True,"",role="host",hosting=True,
                        notes=("Ripristino dei gruppi non confermato. NON INOLTRARE",)))
        self.mode.reply(runtime.Reply("tick",True,"",role="host",hosting=True))
        self.tick()
        self.assertEqual(self.mode.problem,mode._RESTORE+" Modulo coinvolto • Gruppi di nemici")
        self.client.publish.assert_called_with(self.mode.problem)
        self.runtime.request.assert_not_called()
        self.assertEqual(mode._restore_problem(runtime.Reply("tick",False,"Ripristino ignoto")),
                         mode._RESTORE)

    def test_wait_for_explicit_pairing_and_friends_only_match(self):
        self.client.expected.return_value = ""
        self.tick()
        self.assertEqual(self.client.publish.call_args.args[1],SAVE)
        self.tick(10)
        self.client.expected.return_value = "b"*64
        self.tick()
        self.tick(10)
        self.client.expected.return_value = SAVE
        self.front.inspect.return_value = "", "Solo invito"
        self.tick(8)
        self.front.launch.assert_not_called()
        self.runtime.request.assert_not_called()

    def test_sdk_persistent_level_starts_paired_host_only_after_real_map(self):
        self.start()
        self.world.NetMode = 2
        self.world.Game.NumPlayers = 2
        self.members.append(Obj(bIsSaving=False))
        for path in ("MenuMap.TheWorld:PersistentLevel", "Loader.TheWorld:PersistentLevel",
                     "Ash_P.TheWorld:PersistentLevel.Pawn_0", "Ash_P.Other.TheWorld:PersistentLevel",
                     ".TheWorld:PersistentLevel", "Ash_P.TheWorld:Other"):
            self.world.CommittedPersistentLevel._path_name = lambda:path
            self.tick()
            self.runtime.request.assert_not_called()
        self.world.CommittedPersistentLevel._path_name = lambda:"Ash_P.TheWorld:PersistentLevel"
        self.tick()
        self.runtime.request.assert_called_once_with("hosting", True, server_session=STAMP)
        self.mode.reply(runtime.Reply("hosting",True,"",hosting=True))
        self.world.CommittedPersistentLevel._path_name = lambda:"MenuMap.TheWorld:PersistentLevel"
        self.tick()
        self.assertEqual(self.mode.problem, mode._LOST)
        self.runtime.request.assert_called_once()

    def test_unpaired_manual_game_shows_hint_and_never_arms_profile(self):
        self.front.inspect.return_value = "", mode.server_frontend._WAIT
        self.client.expected.return_value = ""
        self.tick()
        self.tick(10)
        self.assertIn("Salva ed esci", self.client.publish.call_args.args[0])
        self.front.launch.assert_not_called()
        self.runtime.request.assert_not_called()
        self.client.expected.return_value = SAVE
        self.front.inspect.return_value = SAVE, "Solo amici online."
        self.start()

    def test_same_binding_launches_actual_difficulty_and_stays_pinned(self):
        actual = "c"*64
        self.front.inspect.return_value = actual, "Solo amici online."
        self.character.return_value = actual
        with patch.object(mode.server_frontend, "matches_binding", return_value=True) as matches:
            self.tick()
            self.tick(4)
            matches.assert_called_with(self.pc, actual, SAVE)
        self.front.launch.assert_called_once_with(self.pc, actual)
        self.tick()
        self.runtime.request.assert_called_once_with("hosting", True, server_session=STAMP)
        self.mode.reply(runtime.Reply("hosting", True, "", hosting=True))
        self.character.return_value = SAVE
        self.tick()
        self.assertEqual(self.mode.problem, mode._LOST)

    def test_public_lobby_requires_a_new_stable_selection(self):
        self.tick()
        self.front.inspect.return_value = SAVE, "Pubblica online."
        self.tick(4)
        self.tick(3)
        self.front.launch.assert_not_called()
        self.tick()
        self.front.launch.assert_called_once_with(self.pc,SAVE)

    def test_difficulty_change_restarts_stability_window(self):
        self.tick()
        self.front.inspect.return_value = "b"*64, "Solo amici online."
        with patch.object(mode.server_frontend, "matches_binding", return_value=True):
            self.tick(4)
            self.tick(3)
            self.front.launch.assert_not_called()
            self.tick()
        self.front.launch.assert_called_once_with(self.pc, "b"*64)

    def test_manual_start_adopts_only_verified_host_without_a_second_continue(self):
        self.front.inspect.return_value = "", mode.server_frontend._WAIT
        self.character.return_value = "c"*64
        with patch.object(mode.server_frontend, "matches_binding", return_value=True) as matches, \
                patch.object(mode.server_frontend, "online_in_game", return_value=True):
            self.tick()
            matches.assert_called_with(self.pc, "c"*64, SAVE, in_game=True)
            self.tick(4, idle=False)
            self.tick()
            self.tick(3)
            self.assertFalse(self.mode.attempted)
            self.tick()
            self.assertTrue(self.mode.manual)
            self.members[0].bIsSaving = True
            self.tick()
            self.members[0].bIsSaving = False
            self.pc.PlayerReplicationInfo.bGFxMenuOpen = True
            self.tick()
            self.runtime.request.assert_not_called()
            self.pc.PlayerReplicationInfo.bGFxMenuOpen = False
            self.tick()
        self.runtime.request.assert_called_once_with("hosting", True, server_session=STAMP)
        self.front.launch.assert_not_called()

    def test_manual_start_rechecks_privacy_before_arming(self):
        self.front.inspect.return_value = "", mode.server_frontend._WAIT
        with patch.object(mode.server_frontend, "online_in_game", return_value=True) as friends:
            self.tick()
            self.tick(4)
            friends.return_value = False
            self.tick()
            self.tick(20)
            self.client.publish.assert_called_with(mode._NETWORK)
            self.runtime.request.assert_not_called()
            friends.return_value = True
            self.tick()
        self.runtime.request.assert_called_once_with("hosting", True, server_session=STAMP)

    def test_manual_start_wrong_save_unknown_network_and_guests_stay_off(self):
        self.front.inspect.return_value = "", mode.server_frontend._WAIT
        self.tick()
        self.tick(10)
        self.client.publish.assert_called_with(mode._NETWORK)
        with patch.object(mode.server_frontend, "online_in_game", return_value=True):
            self.character.return_value = "d"*64
            self.tick()
            self.tick(6)
            self.client.publish.assert_called_with(mode._WRONG_SAVE)
            self.character.return_value = SAVE
            self.world.NetMode = 3
            self.tick()
            self.tick(6)
        self.assertFalse(self.mode.attempted)
        self.front.launch.assert_not_called()
        self.runtime.request.assert_not_called()

    def test_stable_selection_requires_closed_panel(self):
        self.tick()
        self.tick(5,False)
        self.tick()
        self.tick(3)
        self.front.launch.assert_not_called()
        self.tick()
        self.front.launch.assert_called_once()

    def test_failed_or_interrupted_continue_not_repeated(self):
        self.front.launch.side_effect = ValueError("Annullato")
        self.start()
        self.tick(50)
        self.front.launch.assert_called_once()
        self.runtime.request.assert_not_called()

    def test_no_monitor_no_actions(self):
        self.client.connected.return_value = False
        self.tick()
        self.assertFalse(self.tick(46))
        self.front.bind.assert_not_called()
        self.front.inspect.assert_not_called()

    def test_unrelated_save_or_missing_identity_never_gets_mods(self):
        self.start()
        self.character.return_value = ""
        self.tick()
        self.character.return_value = "c"*64
        self.tick()
        self.character.return_value = SAVE
        self.tick()
        self.runtime.request.assert_not_called()

    def test_stop_monitor_or_disconnect_before_start(self):
        self.tick()
        self.client.connected.return_value = False
        self.assertFalse(self.tick(8))
        self.front.launch.assert_not_called()

    def test_busy_first_connection_defers_observation_to_another_tick(self):
        self.client.connected.side_effect = [PermissionError(), True]
        with patch.object(mode.server_link, "_root", return_value=Path("local")), \
                patch.object(mode.server_link, "Client", return_value=self.client):
            self.mode = mode.connect(self.runtime, Mock(return_value=True))
        self.assertFalse(self.mode.started)
        self.client.expected.assert_not_called()
        self.mode.front = self.front
        self.assertTrue(self.tick())
        self.front.bind.assert_called_once()
        self.front.inspect.assert_called_once()
        self.front.launch.assert_not_called()

    def test_busy_connection_pauses_actions_and_requires_fresh_stable_menu(self):
        self.tick()
        self.client.connected.side_effect = [PermissionError(), True, True]
        self.assertTrue(self.tick(4))
        self.front.inspect.assert_called_once()
        self.client.publish.assert_called_once()
        self.assertTrue(self.tick(.1))
        self.assertEqual(self.client.connected.call_count, 2)
        self.assertTrue(self.tick())
        self.front.launch.assert_not_called()
        self.assertTrue(self.tick(4))
        self.front.launch.assert_called_once_with(self.pc, SAVE)

    def test_busy_session_read_cannot_adopt_replacement_monitor(self):
        self.start()
        link = mode.server_link
        self.mode.client = client = link.Client(Path("local"))
        client.token = "1" * 32
        replacement = {"token":"2" * 32, "game":link.os.getpid()}
        with patch.object(link, "_get", side_effect=[PermissionError(), replacement]), \
                patch.object(link, "_event", return_value=True), patch.object(link, "_put") as write:
            self.assertTrue(self.tick())
            self.assertFalse(self.tick())
            write.assert_not_called()
        self.assertEqual(client.token, "1" * 32)
        self.runtime.request.assert_not_called()

    def test_bound_session_survives_long_conflict_and_restores_only_enabled_mods(self):
        flags = self.coop()
        self.mode.report = Mock()
        flags["party_tp"] = False
        self.mode.reply(runtime.Reply("party_tp",True,"",role="host",**flags))
        self.change_zone()
        self.client.presence, self.client.metrics = (1,1,0), {"players":1}
        self.client.publish.reset_mock()
        self.client.connected.side_effect = mode.server_link.save_backup.ReadConflict("private")
        for _ in range(mode.server_link.MAX_BUSY_POLLS+3):
            self.assertTrue(self.tick(2))
        flags["farm"] = False
        self.mode.reply(runtime.Reply("tick",True,"",role="host",**flags))
        self.assertIsNone(self.client.presence)
        self.assertIsNone(self.client.metrics)
        self.client.publish.assert_not_called()
        self.client.connected.side_effect = None
        self.tick(.7)
        self.client.publish.assert_not_called()
        self.tick(2)
        self.runtime.request.assert_not_called()
        self.tick(2)
        self.assertEqual(self.mode.pending,"farm")
        flags["farm"] = True
        self.mode.reply(runtime.Reply("farm",True,"",role="host",**flags))
        self.tick(10)
        self.runtime.request.assert_called_once_with("farm",mode._FARM,server_session=STAMP)
        self.front.launch.assert_called_once()
        self.front.bind.assert_called_once()
        self.assertEqual(self.mode.report.call_count,2)
        self.assertNotIn("private",str(self.mode.report.call_args_list))

    def test_character_renewal_before_observe_and_during_menu_binds_once(self):
        conflict = mode.server_link.save_backup.ReadConflict("private")
        self.client.expected.side_effect = [conflict,SAVE,conflict,SAVE,SAVE]
        self.assertTrue(self.tick())
        self.front.bind.assert_not_called()
        self.assertTrue(self.tick())
        self.front.launch.assert_not_called()
        self.start()
        self.front.bind.assert_called_once()

    def test_busy_bound_session_keeps_pending_action_and_rejects_bad_data(self):
        self.start()
        self.tick()
        self.client.connected.side_effect = PermissionError()
        for _ in range(mode.server_link.MAX_BUSY_POLLS+2):
            self.assertTrue(self.tick(2))
        self.client.connected.side_effect = None
        self.assertTrue(self.tick(2))
        self.assertEqual(self.mode.pending,"hosting")
        self.runtime.request.assert_called_once_with("hosting",True,server_session=STAMP)
        self.client.connected.side_effect = ValueError("invalid")
        with self.assertRaises(ValueError):
            self.tick()

    def test_connection_conflicts_are_bounded_and_other_errors_propagate(self):
        self.client.connected.side_effect = PermissionError()
        for _ in range(mode.server_link.MAX_BUSY_POLLS):
            self.assertTrue(self.tick())
        with self.assertRaises(PermissionError):
            self.tick()
        self.client.connected.side_effect = OSError("disk")
        with self.assertRaises(OSError):
            self.tick()
        self.front.inspect.assert_not_called()
        self.runtime.request.assert_not_called()

    def test_revalidated_connection_resets_budget_and_preserves_pending_action(self):
        self.start()
        for _ in range(2):
            self.client.connected.side_effect = [PermissionError()] * mode.server_link.MAX_BUSY_POLLS + [True]
            for _ in range(mode.server_link.MAX_BUSY_POLLS + 1):
                self.assertTrue(self.tick())
            self.assertEqual(self.mode.pending, "hosting")
            self.runtime.request.assert_called_once_with("hosting", True, server_session=STAMP)

    def test_failed_heartbeat_never_replays_continue_or_pending_preset(self):
        link = mode.server_link
        self.client.publish = link.Client(Path("local")).publish
        with patch.object(link, "_put", side_effect=[None, PermissionError(), PermissionError(), None]) as put:
            self.start()
            self.assertTrue(self.tick())
            self.assertEqual(self.mode.pending, "hosting")
            self.assertTrue(self.tick())
            self.assertEqual(put.call_count, 4)
        self.front.launch.assert_called_once_with(self.pc, SAVE)
        self.runtime.request.assert_called_once_with("hosting", True, server_session=STAMP)

    def test_no_preset_while_saving_loading_or_in_menu(self):
        self.start()
        self.members[0].bIsSaving = True
        self.tick()
        self.members[0].bIsSaving = False
        self.world.PreparingLevelNames = ["next"]
        self.tick()
        self.world.PreparingLevelNames = []
        self.tick(idle=False)
        self.runtime.request.assert_not_called()
        self.tick(181)
        self.assertTrue(self.mode.problem)

    def test_guest_change_or_replaced_controller_stops_preset(self):
        self.start()
        self.tick()
        self.mode.reply(runtime.Reply("hosting",True,"",hosting=True))
        self.identity.return_value = (1,2,3,4,5)
        self.tick()
        self.identity.return_value = STAMP+(105,)
        self.tick()
        self.runtime.request.assert_called_once()

    def test_session_never_becomes_guest(self):
        self.start()
        self.world.NetMode = 3
        self.tick()
        self.world.NetMode = 0
        self.tick()
        self.runtime.request.assert_not_called()

    def test_failed_host_backup_stops_extra_mods(self):
        self.start()
        self.tick()
        self.mode.reply(runtime.Reply("hosting",False,""))
        self.tick()
        self.runtime.request.assert_called_once()
        self.assertIn("backup",self.mode.problem)

    def test_manual_off_wins(self):
        self.start()
        self.tick()
        self.mode.reply(runtime.Reply("hosting",True,"",hosting=True))
        self.mode.reply(runtime.Reply("stop",True,""))
        self.tick()
        self.runtime.request.assert_called_once()

    def test_default_preset_enables_rank50_and_robot_leaves_dialog_skip_off_and_delays_coop_travel(self):
        self.start()
        flags = {"robot":deathtrap.DEFAULT}
        for action in SOLO_PLAN:
            self.tick()
            self.runtime.request.assert_called_with(action, PAYLOADS.get(action, True),
                                                    server_session=STAMP)
            self.tick()
            flags[action] = ROBOT if action == "robot" else True
            self.mode.reply(runtime.Reply(action,True,"",role="solo",**flags))
        self.tick()
        self.assertEqual(self.runtime.request.call_count,len(SOLO_PLAN))
        self.assertTrue(self.mode.last.rank50)
        self.assertEqual(self.mode.last.robot,ROBOT)
        self.assertFalse(self.mode.last.dialog_skip)
        self.assertIn("Mod attive.", self.client.publish.call_args.args[0])
        self.world.NetMode = 2
        self.world.Game.NumPlayers = 5
        self.members.extend([Obj(bIsSaving=False) for _ in range(4)])
        self.tick()
        self.runtime.request.assert_called_with("exit_key", True, server_session=STAMP)
        self.mode.reply(runtime.Reply("exit_key",True,"",role="host",exit_key=True,gate=True,**flags))
        self.tick()
        self.assertIn("5 giocatori",self.client.publish.call_args.args[0])
        self.assertIn("Mod del gruppo attive",self.client.publish.call_args.args[0])
        self.assertTrue(self.mode.last.rank50)
        self.mode.reply(runtime.Reply("farm",True,"",hosting=True))
        self.tick()
        self.assertEqual(self.runtime.request.call_count,len(COOP_PLAN))

    def test_busy_slot_retries_without_duplicating_jobs(self):
        self.runtime.request.side_effect = [False, True]
        self.start()
        self.tick()
        self.tick()
        self.tick()
        self.assertEqual(self.runtime.request.call_count,2)
        self.assertEqual(self.mode.pending,"hosting")

    def test_guest_join_arms_travel_even_if_host_has_a_popup(self):
        self.start()
        flags = {}
        for action in SOLO_PLAN:
            self.tick()
            flags[action] = ROBOT if action == "robot" else True
            self.mode.reply(runtime.Reply(action,True,"",role="solo",**flags))
        self.tick()
        self.runtime.request.reset_mock()
        self.pc.PlayerReplicationInfo.bGFxMenuOpen = 1
        self.world.NetMode = 2
        self.world.Game.NumPlayers = 2
        self.members.append(Obj(bIsSaving=True))
        self.tick()
        self.runtime.request.assert_not_called()
        self.members[1].bIsSaving = False
        self.tick()
        self.runtime.request.assert_called_once_with("exit_key", True, server_session=STAMP)
        self.assertEqual(self.pc.PlayerReplicationInfo.bGFxMenuOpen, 1)

    def test_worker_checks_identity_and_whitelist(self):
        rt = runtime.Runtime()
        try:
            self.assertFalse(rt.request("ghost",server_session=STAMP))
            self.assertFalse(rt.request("missions",False,server_session=STAMP))
            self.assertFalse(rt.request("hosting",True,server_session=(0,)*4))
            with patch.object(rt,"_context",return_value={}), patch.object(
                    runtime.hosting,"_identity",return_value=((5,6,7,8),True)), patch.object(
                        rt,"_set_hosting") as enable:
                with self.assertRaises(runtime.PatchError):
                    rt._dispatch("hosting",runtime._ServerJob(True,STAMP),runtime.monotonic())
                enable.assert_not_called()
        finally:
            rt.close(2.)
