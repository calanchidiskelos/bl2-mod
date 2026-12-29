"""Synthetic host and guest exits. No game, SDK or real timers."""
from pathlib import Path
import sys
from types import SimpleNamespace as Record
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
import party_size
from ingame.fast_travel import FastTravel, FACTOR, HostMenu


def obj(address, **fields):
    return Record(_get_address=lambda: address, **fields)


class Game(Record):
    @property
    def TravelCountdownTime(self):
        return self.remaining

    @TravelCountdownTime.setter
    def TravelCountdownTime(self, value):
        if self.set_countdown(value):
            self.remaining = value


class _TravelScene(unittest.TestCase):
    def setUp(self):
        self.clock = self.enterContext(patch("ingame.fast_travel.monotonic", return_value=100.))
        self.fast = FastTravel()
        self.ticket = Record(identity=((11, 12, 13, "Shelf_P"), 14, 15, 16, 17),
                             level=12, game=18, station=(16, 12, 19, 20, 21, 22))
        self.game = game = Game(_get_address=lambda: 18, TravelStationDef=obj(22), remaining=4,
                                set_countdown=Mock(return_value=True), TravelPostCountdownTime=0)
        self.world = obj(16, Game=game, NetMode=2, PreparingLevelNames=[],
                         GRI=obj(17), CommittedPersistentLevel=obj(12))
        self.pc = obj(14, WorldInfo=self.world, Pawn=obj(15))
        self.get_pc = Mock(return_value=self.pc)
        game.TravelInstigator = self.pc
        self.timer = Record(TimerObj=game, FuncName="TravelCountdown", bPaused=False,
                            TimerTimeDilation=1., Rate=1.)
        game.Timers = [self.timer]
        game.IsTimerActive = Mock(return_value=True)

        def set_speed(name, speed, owner):
            for timer in game.Timers:
                if timer.FuncName == name and timer.TimerObj is owner:
                    timer.TimerTimeDilation = speed

        game.ModifyTimerTimeDilation = Mock(side_effect=set_speed)
        game.ResetTimerTimeDilation = Mock(side_effect=lambda name, owner: set_speed(name, 1., owner))

    def untouched(self):
        self.game.ModifyTimerTimeDilation.assert_not_called()
        self.game.ResetTimerTimeDilation.assert_not_called()


class FastTravelTests(_TravelScene):
    def boost(self):
        self.fast.arm(self.ticket)
        self.untouched()
        note = self.fast.update(self.get_pc)
        self.game.IsTimerActive.assert_any_call("TravelCountdown", self.game)
        self.game.ModifyTimerTimeDilation.assert_called_once_with("TravelCountdown", FACTOR, self.game)
        self.assertEqual(self.timer.TimerTimeDilation, FACTOR)
        return note

    def test_only_the_last_native_tick_remains_after_verified_boost(self):
        self.game.TravelCountdown = Mock()
        self.game.TravelPostCountdown = Mock()

        def verify_before_write(value):
            self.assertEqual(self.timer.TimerTimeDilation, FACTOR)
            self.assertEqual(self.game.IsTimerActive.call_count, 2)
            return True

        self.game.set_countdown.side_effect = verify_before_write
        self.assertIn("ridotto a 1", self.boost())
        self.fast.update(self.get_pc)
        self.fast.cancel()
        self.fast.update(self.get_pc)
        self.game.set_countdown.assert_called_once_with(1)
        self.assertEqual(self.game.TravelCountdownTime, 1)
        self.assertEqual(self.game.TravelPostCountdownTime, 0)
        self.game.TravelCountdown.assert_not_called()
        self.game.TravelPostCountdown.assert_not_called()

    def test_already_on_last_tick_never_writes(self):
        self.game.remaining = 1
        self.boost()
        self.game.set_countdown.assert_not_called()

    def test_station_rechecks_host_menu_on_engine_thread(self):
        self.ticket.movie = 45
        self.ticket.station = (16,12,19,3,22)
        for depth,movie,viewing in ((1,None,False),(0,obj(45),False),(0,None,True),(0,obj(48),False)):
            self.pc.CurrentThirdPersonMovie = movie
            self.pc.bViewingThirdPersonMenu = viewing
            self.pc.PlayerReplicationInfo = Record(bGFxMenuOpen=depth)
            self.fast.arm(self.ticket)
            self.assertIn("Menu",self.fast.update(self.get_pc))
            self.untouched()
            self.game.set_countdown.assert_not_called()
        self.pc.CurrentThirdPersonMovie = None
        self.assertIn("ridotto a 1",self.boost())

    def test_station_menu_reopening_during_native_call_restores_speed(self):
        self.ticket.movie = 45
        self.pc.PlayerReplicationInfo = Record(bGFxMenuOpen=0)
        self.pc.CurrentThirdPersonMovie = None
        self.pc.bViewingThirdPersonMenu = False
        set_speed = self.game.ModifyTimerTimeDilation.side_effect
        def reopen(*args):
            set_speed(*args)
            self.pc.bViewingThirdPersonMenu = True
        self.game.ModifyTimerTimeDilation.side_effect = reopen
        self.fast.arm(self.ticket)
        self.assertIn("Menu",self.fast.update(self.get_pc))
        self.assertEqual(self.timer.TimerTimeDilation,1.)
        self.game.set_countdown.assert_not_called()
        self.fast.update(self.get_pc)
        self.game.ResetTimerTimeDilation.assert_called_once_with("TravelCountdown",self.game)

    def test_unconfirmed_dilation_never_shortens(self):
        self.game.ModifyTimerTimeDilation.side_effect = None
        self.fast.arm(self.ticket)
        self.assertIn("non confermata", self.fast.update(self.get_pc))
        self.game.set_countdown.assert_not_called()
        self.assertEqual(self.game.TravelCountdownTime, 4)

    def test_read_only_or_ignored_countdown_keeps_dilation_without_retry(self):
        for result in (AttributeError("read-only"), False):
            with self.subTest(result=result):
                self.game.set_countdown.side_effect = [result]
                self.fast = FastTravel()
                self.fast.arm(self.ticket)
                self.assertEqual(self.fast.update(self.get_pc), "Conto alla rovescia accelerato.")
                self.fast.update(self.get_pc)
                self.game.set_countdown.assert_called_once_with(1)
                self.assertEqual(self.game.TravelCountdownTime, 4)
                self.assertEqual(self.timer.TimerTimeDilation, FACTOR)
                self.fast.cancel()
                self.fast.update(self.get_pc)
                self.assertEqual(self.timer.TimerTimeDilation, 1.)
                self.game.set_countdown.reset_mock()

    def test_recheck_route_host_and_timer_after_dilation(self):
        modify = self.game.ModifyTimerTimeDilation
        set_speed = modify.side_effect
        for owner, field, value in (
                (self.world, "NetMode", 3), (self.pc, "Pawn", obj(51)),
                (self.world, "CommittedPersistentLevel", obj(52)),
                (self.world, "PreparingLevelNames", ["AnotherMap"]),
                (self.game, "TravelStationDef", obj(21)), (self.game, "TravelStationDef", obj(53)),
                (self.game, "TravelInstigator", None), (self.game, "TravelInstigator", obj(54)),
                (self.game, "TravelPostCountdownTime", 1), (self.game, "remaining", 0),
                (self.game, "remaining", 1), (self.game, "remaining", 6),
                (self.timer, "bPaused", True), (self.timer, "Rate", .5),
                (self.timer, "TimerObj", obj(55)), (self.timer, "FuncName", "TravelPostCountdown"),
                (self.game, "Timers", [self.timer, self.timer]),
                (self.game, "IsTimerActive", Mock(return_value=False)),
                (self.clock, "return_value", 100.5)):
            def change_during_call(*args):
                set_speed(*args)
                setattr(owner, field, value)

            with self.subTest(field=field):
                self.timer.TimerTimeDilation = 1.
                modify.side_effect = change_during_call
                original = getattr(owner, field)
                fast = FastTravel()
                fast.arm(self.ticket)
                try:
                    fast.update(self.get_pc)
                finally:
                    setattr(owner, field, original)
                self.assertEqual(self.timer.TimerTimeDilation, FACTOR)
                self.game.set_countdown.assert_not_called()

    def test_cancel_or_rearm_while_verifying_timer_blocks_write(self):
        for change in (self.fast.cancel, lambda: self.fast.arm(self.ticket)):
            def active(*args):
                if self.timer.TimerTimeDilation == FACTOR:
                    change()
                return True

            with self.subTest(change=change):
                self.game.IsTimerActive.side_effect = active
                self.fast.arm(self.ticket)
                self.fast.update(self.get_pc)
                self.assertEqual(self.timer.TimerTimeDilation, FACTOR)
                self.game.set_countdown.assert_not_called()
                self.game.IsTimerActive.side_effect = None
                self.fast.update(self.get_pc)
                self.assertEqual(self.timer.TimerTimeDilation, 1.)

    def test_idle_and_cancelled_tickets_cannot_accelerate_normal_travel(self):
        self.fast.update(self.get_pc)
        self.fast.arm(self.ticket)
        self.fast.cancel()
        self.fast.update(self.get_pc)
        self.untouched()

    def test_expired_request_never_accelerates_a_later_countdown(self):
        self.fast.arm(self.ticket)
        self.clock.return_value += .5
        self.fast.update(self.get_pc)
        self.untouched()

    def test_boost_timeout_restores_once_without_rearming(self):
        self.boost()
        self.clock.return_value += 1.1
        self.fast.update(self.get_pc)
        self.fast.update(self.get_pc)
        self.game.ResetTimerTimeDilation.assert_called_once_with("TravelCountdown", self.game)
        self.game.ModifyTimerTimeDilation.assert_called_once()
        self.assertEqual(self.timer.TimerTimeDilation, 1.)

    def test_boosts_once_and_only_restores_on_engine_update_after_cancel(self):
        self.boost()
        for remaining in (4, 3, 2, 1):
            self.game.TravelCountdownTime = remaining
            self.fast.update(self.get_pc)
            self.assertEqual(self.game.TravelCountdownTime, remaining)
            self.assertEqual(self.game.TravelPostCountdownTime, 0)
        self.fast.cancel()
        self.game.ResetTimerTimeDilation.assert_not_called()
        self.fast.update(self.get_pc)
        self.fast.update(self.get_pc)
        self.game.ModifyTimerTimeDilation.assert_called_once()
        self.game.ResetTimerTimeDilation.assert_called_once_with("TravelCountdown", self.game)
        self.assertEqual(self.timer.TimerTimeDilation, 1.)

    def test_exit_may_use_source_station_and_no_instigator(self):
        self.game.TravelInstigator = None
        self.game.TravelStationDef = obj(21)
        self.game.TravelCountdownTime = 5
        self.boost()
        self.assertEqual(self.game.TravelCountdownTime, 1)

    def test_never_touches_post_countdown_or_other_timers(self):
        post = Record(TimerObj=self.game, FuncName="TravelPostCountdown", bPaused=False,
                      TimerTimeDilation=1., Rate=1.)
        self.game.Timers.insert(0, post)
        self.boost()
        self.assertEqual(post.TimerTimeDilation, 1.)
        self.fast.cancel()
        self.fast.update(self.get_pc)
        self.game.ResetTimerTimeDilation.assert_called_once_with("TravelCountdown", self.game)
        self.assertEqual(post.TimerTimeDilation, 1.)

    def test_require_the_same_host_world_level_and_station(self):
        for owner, field, value in (
                (self.pc, "Pawn", obj(51)), (self.world, "NetMode", 3),
                (self.world, "GRI", obj(52)), (self.world, "CommittedPersistentLevel", obj(53)),
                (self.world, "PreparingLevelNames", ["AnotherMap"]),
                (self.game, "_get_address", lambda: 54),
                (self.pc, "_get_address", lambda: 57),
                (self.world, "_get_address", lambda: 58),
                (self.game, "TravelStationDef", obj(55)), (self.game, "TravelStationDef", None),
                (self.game, "TravelInstigator", obj(56))):
            with self.subTest(field=field, case=str(value)), patch.object(owner, field, value):
                fast = FastTravel()
                fast.arm(self.ticket)
                fast.update(self.get_pc)
                self.untouched()

    def test_require_only_the_active_unpaused_travel_countdown(self):
        for owner, field, value in (
                (self.game, "remaining", 0), (self.game, "remaining", 6),
                (self.game, "remaining", 4.0),
                (self.game, "TravelPostCountdownTime", 1), (self.game, "Timers", []),
                (self.game, "Timers", [self.timer, self.timer]),
                (self.game, "IsTimerActive", Mock(return_value=False)),
                (self.timer, "TimerObj", obj(61)), (self.timer, "FuncName", "TravelPostCountdown"),
                (self.timer, "bPaused", True), (self.timer, "TimerTimeDilation", 2.),
                (self.timer, "Rate", 0.)):
            with self.subTest(field=field), patch.object(owner, field, value):
                fast = FastTravel()
                fast.arm(self.ticket)
                fast.update(self.get_pc)
                self.untouched()

    def test_cancel_does_not_overwrite_another_change(self):
        self.boost()
        self.timer.TimerTimeDilation = 3.
        self.fast.cancel()
        self.fast.update(self.get_pc)
        self.game.ResetTimerTimeDilation.assert_not_called()
        self.assertEqual(self.timer.TimerTimeDilation, 3.)

    def test_cancel_after_travel_never_touches_the_new_map_timer(self):
        self.boost()
        self.world.CommittedPersistentLevel = obj(67)
        self.fast.cancel()
        self.fast.update(self.get_pc)
        self.game.ResetTimerTimeDilation.assert_not_called()
        self.game.ModifyTimerTimeDilation.assert_called_once()


class GuestTravelTests(_TravelScene):
    def setUp(self):
        super().setUp()
        self.pc.IsPaused = Mock(return_value=False)
        self.pc.CurrentThirdPersonMovie = None
        self.pc.bViewingThirdPersonMenu = False
        self.game.Class = Record(Name="WillowCoopGameInfo")
        self.game.TravelStationDef.Class = Record(Name="FastTravelStationDefinition")
        self.game.TravelCountdown = Mock()
        self.game.InitiateTravel = Mock()
        self.game.TravelCountdownInProcess = Mock(return_value=True)
        self.game.TravelPostCountdownInProcess = Mock(return_value=False)
        self.game.TravelPostCountdown = Mock()
        self.gri = self.world.GRI
        self.gri.PotentialDuels = [None]*6
        self.gri.ActiveDuels = [None]*2
        self.gri.PRIArray = []
        self.add_player(self.pc)
        self.guest = self.add_player()
        self.game.TravelInstigator = self.guest

    def add_player(self,owner=None):
        addr = 100+len(self.gri.PRIArray)*3
        if owner is None:
            owner = obj(addr+1,WorldInfo=self.world,Pawn=obj(addr+2))
        owner.Class = Record(Name="WillowPlayerController")
        owner.TradeManager = None
        owner.CurrentThirdPersonMovie = None
        owner.bViewingThirdPersonMenu = False
        owner.bDeleteMe = False
        pri = obj(addr,Class=Record(Name="WillowPlayerReplicationInfo"),WorldInfo=self.world,
                  Owner=owner,bGFxMenuOpen=0,bIsSaving=False,bSaveGameLoaded=True,InjuredState=0,
                  InjuredDeadState=0,bDeleteMe=False,bIsSpectator=False,bOnlySpectator=False,
                  bIsInactive=False,bFromPreviousLevel=False,bBot=False)
        self.gri.PRIArray.append(pri)
        self.game.NumPlayers = len(self.gri.PRIArray)
        owner.PlayerReplicationInfo = pri
        pawn = owner.Pawn
        pawn.Class = Record(Name="WillowPlayerPawn")
        pawn.WorldInfo = self.world
        pawn.Controller = owner
        pawn.PlayerReplicationInfo = pri
        pawn.InjuredState = 0
        pawn.bViewingThirdPersonMenu = False
        pawn.bDeleteMe = False
        pawn.GetHealth = Mock(return_value=100)
        return owner

    def tick(self,team=True):
        self.clock.return_value += .05
        return self.fast.update(self.get_pc,team=team)

    def tearDown(self):
        self.game.TravelCountdown.assert_not_called()
        self.game.TravelPostCountdown.assert_not_called()
        self.game.InitiateTravel.assert_not_called()

    def test_guest_requires_explicit_opt_in_and_two_matching_samples(self):
        self.tick(False)
        self.tick(False)
        self.get_pc.assert_not_called()
        self.tick()
        self.tick(False)
        self.tick()
        self.untouched()
        self.assertIn("ridotto a 1",self.tick())
        self.game.ModifyTimerTimeDilation.assert_called_once_with("TravelCountdown",FACTOR,self.game)
        self.game.set_countdown.assert_called_once_with(1)
        self.tick(False)
        self.game.ResetTimerTimeDilation.assert_called_once_with("TravelCountdown",self.game)

    def test_on_foot_guest_needs_complete_roster_and_active_native_countdown(self):
        for kind in ("FastTravelStationDefinition","LevelTravelStationDefinition"):
            self.game.TravelStationDef.Class.Name = kind
            for field,value in (("NumPlayers",3),("TravelCountdownInProcess",lambda:False),
                                ("TravelPostCountdownInProcess",lambda:True)):
                with self.subTest(kind=kind,field=field),patch.object(self.game,field,value):
                    self.tick()
                    self.tick()
                    self.untouched()
                    self.game.set_countdown.assert_not_called()
        self.tick()
        self.untouched()
        self.assertIn("ridotto a 1",self.tick())

    def test_guest_roster_change_during_boost_restores_speed_before_shortening(self):
        set_speed = self.game.ModifyTimerTimeDilation.side_effect
        def join(*args):
            set_speed(*args)
            self.game.NumPlayers += 1
        self.game.ModifyTimerTimeDilation.side_effect = join
        self.tick()
        self.assertIn("Durata normale",self.tick())
        self.game.set_countdown.assert_not_called()
        self.game.ResetTimerTimeDilation.assert_called_once_with("TravelCountdown",self.game)
        self.assertEqual(self.timer.TimerTimeDilation,1.)

    def host_menu(self):
        self.pc.bReturningToMenu = False
        self.pc.IsLoadingMoviePlaying = lambda: False
        self.pc.PlayerReplicationInfo.bGFxMenuOpen = 1
        self.pc.CurrentThirdPersonMovie = obj(71)
        self.pc.bViewingThirdPersonMenu = True
        self.pc.Pawn.bViewingThirdPersonMenu = True
        return HostMenu()

    def test_guest_can_pass_initial_check_and_nested_countdown_while_host_in_menu(self):
        guard = self.host_menu()
        args = Record(InstigatingPlayer=self.guest)
        for depth in (1,2):
            pri = self.pc.PlayerReplicationInfo
            pri.bGFxMenuOpen = depth
            guard.begin("InitiateTravel",self.get_pc,self.game,args,lambda:True)
            self.assertEqual(pri.bGFxMenuOpen,0)
            guard.begin("CheckMapChangeConditions",self.get_pc,self.game,args,lambda:True)
            guard.end("CheckMapChangeConditions",self.get_pc)
            self.assertEqual(pri.bGFxMenuOpen,0)
            guard.end("InitiateTravel",self.get_pc)
            self.assertEqual(pri.bGFxMenuOpen,depth)
            guard.begin("TravelCountdown",self.get_pc,self.game,Record(),lambda:True)
            self.assertEqual(pri.bGFxMenuOpen,0)
            guard.end("TravelCountdown",self.get_pc)
            self.assertEqual(pri.bGFxMenuOpen,depth)
            self.assertTrue(self.pc.bViewingThirdPersonMenu)
            self.assertEqual(self.guest.PlayerReplicationInfo.bGFxMenuOpen,0)
        self.assertEqual(guard.stack,[])
        self.untouched()

    def test_guest_host_menu_precheck_can_run_before_countdown_starts(self):
        guard = self.host_menu()
        self.game.remaining = 0
        self.game.TravelCountdownInProcess.return_value = False
        args = Record(InstigatingPlayer=self.guest)
        for event in ("CheckMapChangeConditions","InitiateTravel"):
            guard.begin(event,self.get_pc,self.game,args,lambda:True)
            self.assertEqual(self.pc.PlayerReplicationInfo.bGFxMenuOpen,0)
            guard.end(event,self.get_pc)
            self.assertEqual(self.pc.PlayerReplicationInfo.bGFxMenuOpen,1)
        self.untouched()

    def test_host_menu_guard_never_touches_unverified_or_unsafe_request(self):
        guard = self.host_menu()
        pri = self.pc.PlayerReplicationInfo
        args = Record(InstigatingPlayer=self.guest)
        for target,field,value in (
                (self.world,"NetMode",3),(self.game,"NumPlayers",3),
                (self.pc,"bReturningToMenu",True),(self.pc,"IsLoadingMoviePlaying",lambda:True),
                (self.pc,"TradeManager",obj(210)),(self.guest,"TradeManager",obj(211)),
                (pri,"bIsSaving",True),(self.guest.PlayerReplicationInfo,"bIsSaving",True),
                (self.gri,"ActiveDuels",[True]),(args,"InstigatingPlayer",self.pc),
                (args,"InstigatingPlayer",obj(217)),(self.game,"TravelPostCountdownTime",1)):
            with self.subTest(field=field),patch.object(target,field,value):
                guard.begin("CheckMapChangeConditions",self.get_pc,self.game,args,lambda:True)
                self.assertEqual(pri.bGFxMenuOpen,1)
                guard.end("CheckMapChangeConditions",self.get_pc)
        guard.begin("CheckMapChangeConditions",self.get_pc,self.game,args,lambda:False)
        self.assertEqual(pri.bGFxMenuOpen,1)
        guard.end("CheckMapChangeConditions",self.get_pc)
        self.untouched()

    def test_guard_does_not_overwrite_new_menu_or_new_host(self):
        guard = self.host_menu()
        pri = self.pc.PlayerReplicationInfo
        guard.begin("TravelCountdown",self.get_pc,self.game,Record(),lambda:True)
        self.assertEqual(pri.bGFxMenuOpen,0)
        pri.bGFxMenuOpen = 2
        guard.end("TravelCountdown",self.get_pc)
        self.assertEqual(pri.bGFxMenuOpen,2)
        guard.begin("TravelCountdown",self.get_pc,self.game,Record(),lambda:True)
        self.pc.PlayerReplicationInfo = obj(512,bGFxMenuOpen=0)
        guard.end("TravelCountdown",self.get_pc)
        self.assertEqual(self.pc.PlayerReplicationInfo.bGFxMenuOpen,0)

    def test_unattributed_native_level_countdown_with_host_menu_and_verified_group(self):
        self.level_exit()
        guard = self.host_menu()
        pri = self.pc.PlayerReplicationInfo
        self.fast.host_menu = True
        self.tick()
        self.assertIn("ridotto a 1",self.tick())
        self.assertEqual(pri.bGFxMenuOpen,1)
        guard.begin("TravelCountdown",self.get_pc,self.game,Record(),lambda:True)
        self.assertEqual(pri.bGFxMenuOpen,0)
        guard.end("TravelCountdown",self.get_pc)
        self.assertEqual(pri.bGFxMenuOpen,1)

    def team_menus(self,depths=(1,2)):
        self.pc.bReturningToMenu = False
        self.pc.IsLoadingMoviePlaying = lambda: False
        for depth in depths:
            owner = self.add_player()
            owner.PlayerReplicationInfo.bGFxMenuOpen = depth
            owner.CurrentThirdPersonMovie = obj(700+depth)
            owner.bViewingThirdPersonMenu = owner.Pawn.bViewingThirdPersonMenu = True
        args = Record(InstigatingPlayer=self.guest,StationDefinition=self.game.TravelStationDef)
        return HostMenu(),args

    def depths(self):
        return tuple(pri.bGFxMenuOpen for pri in self.gri.PRIArray)

    def station_open(self):
        guard,args = self.team_menus()
        self.game.remaining = 0
        self.game.TravelCountdownInProcess.return_value = False
        self.guest.bUsingFastTravelStation = True
        self.guest.bUsingVehicleSpawnStation = False
        self.guest.PlayerReplicationInfo.bGFxMenuOpen = 1
        args.StationDefinition.bSendOnly = False
        return guard,args

    def test_five_players_allow_station_guest_and_other_menus_before_countdown(self):
        guard,args = self.station_open()
        self.addCleanup(party_size.authorize,None)
        self.add_player()
        party_size.authorize((14,16,17))
        # No remote movie or station argument exists on the early check.
        precheck = Record(InstigatingPlayer=self.guest)
        for i,(event,params) in enumerate((("CheckMapChangeConditions",precheck),
                                           ("InitiateTravel",args)),1):
            guard.begin(event,self.get_pc,self.game,params,lambda:True)
            self.assertEqual(self.depths(),(0,0,0,0,0))
            self.assertIs(self.guest.bUsingFastTravelStation,True)
            self.assertEqual(guard.end(event,self.get_pc),3)
            self.assertEqual(self.depths(),(0,1,1,2,0))
            self.assertEqual(guard.diagnostics(),(i,i,0))
        self.assertEqual(self.game.TravelCountdownTime,0)
        self.untouched()

    def test_five_player_preflight_without_instigator_restores_nested_guest_menus(self):
        guard,_ = self.station_open()
        peer = self.add_player()
        self.addCleanup(party_size.authorize,None)
        party_size.authorize((14,16,17))
        self.guest.PlayerReplicationInfo.bGFxMenuOpen = 2
        peer.bStatusMenuOpen = True
        peer.PlayerReplicationInfo.bGFxMenuOpen = 3
        original = self.depths()
        self.assertEqual(original,(0,2,1,2,3))
        guard.begin("CheckMapChangeConditions",self.get_pc,self.game,Record(),lambda:True)
        self.assertEqual(self.depths(),(0,0,0,0,0))
        self.assertEqual(guard.end("CheckMapChangeConditions",self.get_pc),4)
        self.assertEqual(self.depths(),original)
        self.assertEqual(guard.diagnostics(),(1,1,0))
        self.assertIsNone(guard.refusal)
        self.untouched()

    def test_empty_preflight_order_never_leaves_menus_masked_or_starts_travel(self):
        guard,_ = self.team_menus()
        self.game.remaining = 0
        self.game.TravelCountdownInProcess.return_value = False
        guard.begin("CheckMapChangeConditions",self.get_pc,self.game,Record(),lambda:True)
        self.assertEqual(self.depths(),(0,0,0,0))
        guard.end("CheckMapChangeConditions",self.get_pc)
        self.assertEqual(self.depths(),(0,0,1,2))
        self.gri.PRIArray[-1].bIsSaving = True
        guard.begin("CheckMapChangeConditions",self.get_pc,self.game,Record(),lambda:True)
        guard.end("CheckMapChangeConditions",self.get_pc)
        self.assertEqual(self.depths(),(0,0,1,2))
        self.assertIn("salvataggio",guard.refusal)
        self.untouched()

    def test_station_user_still_in_movie_at_four_seconds_with_another_guest_in_car(self):
        guard,args = self.station_open()
        self.drive(self.add_player())
        self.addCleanup(party_size.authorize,None)
        party_size.authorize((14,16,17))
        original = self.depths()
        guard.begin("InitiateTravel",self.get_pc,self.game,args,lambda:True)
        self.assertEqual(self.depths(),(0,0,0,0,0))
        guard.end("InitiateTravel",self.get_pc)
        self.assertEqual(self.depths(),original)
        self.game.remaining = 4
        self.game.TravelCountdownInProcess.return_value = True
        guard.begin("TravelCountdown",self.get_pc,self.game,Record(),lambda:True)
        self.assertEqual(self.depths(),(0,0,0,0,0))
        guard.end("TravelCountdown",self.get_pc)
        self.assertEqual(self.depths(),original)
        self.fast.host_menu = True
        self.assertIsNone(self.tick())
        self.assertIn("ridotto a 1",self.tick())
        self.assertEqual(self.depths(),original)
        self.game.set_countdown.assert_called_once_with(1)

    def test_fast_station_timer_remains_observable_after_remote_movie_and_sender_clear(self):
        self.team_menus((1,))
        self.fast.host_menu = True
        self.game.TravelInstigator = None
        self.game.remaining = 4
        self.tick()
        self.untouched()
        self.assertIn("ridotto a 1",self.tick())
        self.assertEqual(self.depths(),(0,0,1))

    def test_anonymous_station_timer_with_a_verified_rider_after_movie_closes(self):
        guard,_ = self.team_menus()
        self.drive(self.add_player())
        self.addCleanup(party_size.authorize,None)
        party_size.authorize((14,16,17))
        self.fast.host_menu = True
        self.game.TravelInstigator = None
        self.game.remaining = 4
        original = self.depths()
        guard.begin("TravelCountdown",self.get_pc,self.game,Record(),lambda:True)
        self.assertEqual(self.depths(),(0,0,0,0,0))
        guard.end("TravelCountdown",self.get_pc)
        self.assertEqual(self.depths(),original)
        self.assertIsNone(self.tick())
        self.assertIn("ridotto a 1",self.tick())
        self.game.set_countdown.assert_called_once_with(1)

    def test_ambiguous_station_users_cannot_bypass_checks_or_countdown(self):
        guard,_ = self.station_open()
        self.gri.PRIArray[-1].Owner.bUsingFastTravelStation = True
        original = self.depths()
        guard.begin("CheckMapChangeConditions",self.get_pc,self.game,Record(),lambda:True)
        self.assertEqual(self.depths(),original)
        guard.end("CheckMapChangeConditions",self.get_pc)
        self.fast.host_menu = True
        self.game.TravelInstigator = None
        self.game.remaining = 4
        self.game.TravelCountdownInProcess.return_value = True
        self.tick()
        self.tick()
        self.untouched()

    def test_unattributed_fast_timer_skips_unsafe_travel_and_reports_once(self):
        self.team_menus((1,))
        self.fast.host_menu = True
        self.game.TravelInstigator = None
        self.game.remaining = 2
        self.game.NumPendingPlayers = 1
        self.assertIn("Durata normale",self.tick())
        self.assertIsNone(self.tick())
        self.game.NumPendingPlayers = 0
        self.game.TravelStationDef.bSendOnly = True
        self.tick()
        self.tick()
        self.untouched()

    def test_station_nested_checks_count_once_and_preserve_new_menu(self):
        guard,args = self.station_open()
        movie = obj(820,Class=Record(Name="FastTravelStationGFxMovie"),
                    WPCOwner=self.guest,bClosing=False)
        self.guest.CurrentThirdPersonMovie = movie
        guard.begin("InitiateTravel",self.get_pc,self.game,args,lambda:True)
        guard.begin("CheckMapChangeConditions",self.get_pc,self.game,
                    Record(InstigatingPlayer=self.guest),lambda:True)
        self.assertEqual(self.depths(),(0,0,0,0))
        guard.end("CheckMapChangeConditions",self.get_pc)
        self.assertEqual(guard.diagnostics(),(0,0,0))
        self.guest.PlayerReplicationInfo.bGFxMenuOpen = 2
        guard.end("InitiateTravel",self.get_pc)
        self.assertEqual(guard.diagnostics(),(1,1,0))
        self.assertEqual(self.depths(),(0,2,1,2))
        self.assertIs(self.guest.CurrentThirdPersonMovie,movie)
        self.assertFalse(movie.bClosing)

    def test_station_without_party_authorization_or_after_travel_never_edits_new_map(self):
        guard,args = self.station_open()
        self.addCleanup(party_size.authorize,None)
        self.add_player()
        party_size.authorize(None)
        guard.begin("InitiateTravel",self.get_pc,self.game,args,lambda:True)
        self.assertEqual(self.depths(),(0,1,1,2,0))
        self.assertIsNone(guard.end("InitiateTravel",self.get_pc))
        party_size.authorize((14,16,17))
        guard.begin("InitiateTravel",self.get_pc,self.game,args,lambda:True)
        self.assertEqual(self.depths(),(0,0,0,0,0))
        self.world.CommittedPersistentLevel = obj(772)
        guard.end("InitiateTravel",self.get_pc)
        self.assertEqual(self.depths(),(0,0,0,0,0))
        self.assertEqual(guard.diagnostics(),(1,1,1))

    def test_station_mask_ends_before_unrelated_guest_menu_or_countdown(self):
        guard,args = self.station_open()
        guard.begin("InitiateTravel",self.get_pc,self.game,args,lambda:True)
        self.assertEqual(guard.end("InitiateTravel",self.get_pc),3)
        self.guest.bUsingFastTravelStation = False
        guard.begin("CheckMapChangeConditions",self.get_pc,self.game,
                    Record(InstigatingPlayer=self.guest),lambda:True)
        self.assertEqual(self.depths(),(0,1,1,2))
        self.assertIsNone(guard.end("CheckMapChangeConditions",self.get_pc))
        self.game.remaining = 4
        self.game.TravelCountdownInProcess.return_value = True
        guard.begin("TravelCountdown",self.get_pc,self.game,Record(),lambda:True)
        self.assertEqual(self.depths(),(0,1,1,2))
        self.assertIsNone(guard.end("TravelCountdown",self.get_pc))
        self.assertEqual(guard.diagnostics(),(1,1,2))

    def test_station_check_rejects_ambiguous_or_unsafe_group_before_writing(self):
        guard,args = self.station_open()
        other = self.gri.PRIArray[-1]
        self.guest.CurrentThirdPersonMovie = movie = obj(
            820,Class=Record(Name="FastTravelStationGFxMovie"),WPCOwner=self.guest,bClosing=False)
        invalid = (
            (self.guest,"bUsingFastTravelStation",False),
            (self.guest,"bUsingFastTravelStation",1),
            (self.guest,"bUsingVehicleSpawnStation",True),
            (self.guest,"bCinematicMode",True),
            (self.guest,"TradeManager",obj(905)),
            (self.guest.PlayerReplicationInfo,"bGFxMenuOpen",2),
            (self.guest.PlayerReplicationInfo,"bGFxMenuOpen",True),
            (self.guest.PlayerReplicationInfo,"bIsSaving",True),
            (movie.Class,"Name","InventoryMovie"),
            (movie,"WPCOwner",self.pc),
            (movie,"bClosing",True),
            (args.StationDefinition,"bSendOnly",True),
            (args.StationDefinition.Class,"Name","LevelTravelStationDefinition"),
            (args,"InstigatingPlayer",self.pc),
            (args,"InstigatingPlayer",None),
            (other,"bIsSaving",True),
            (other,"InjuredState",2),
            (other.Owner,"TradeManager",obj(818)),
            (self.game,"NumPendingPlayers",1),
            (self.game,"remaining",3))
        for target,field,value in invalid:
            with self.subTest(field=field), patch.object(target,field,value,create=True):
                original = self.depths()
                guard.begin("InitiateTravel",self.get_pc,self.game,args,lambda:True)
                self.assertEqual(self.depths(),original)
                self.assertIsNone(guard.end("InitiateTravel",self.get_pc))
                self.assertEqual(self.depths(),original)
        self.assertEqual(guard.diagnostics(),(0,0,len(invalid)))
        self.untouched()

    def test_station_rechecks_owner_and_team_after_validation(self):
        for what in ("station","saving","destination","level"):
            with self.subTest(what=what):
                guard,args = self.station_open()
                first = True
                def allowed():
                    nonlocal first
                    if first:
                        first = False
                    elif what=="station":
                        self.guest.bUsingFastTravelStation = False
                    elif what=="saving":
                        self.gri.PRIArray[-1].bIsSaving = True
                    elif what=="destination":
                        args.StationDefinition = obj(962,Class=Record(Name="FastTravelStationDefinition"))
                    else:
                        self.world.CommittedPersistentLevel = obj(976)
                    return True
                before = self.depths()
                guard.begin("InitiateTravel",self.get_pc,self.game,args,allowed)
                self.assertEqual(self.depths(),before)
                guard.end("InitiateTravel",self.get_pc)
                self.assertEqual(guard.diagnostics(),(0,0,1))
                self.gri.PRIArray = self.gri.PRIArray[:2]

    def test_vendors_keep_nested_screens_and_balances_on_all_checks(self):
        guard,args = self.team_menus((3,5))
        left,right = (p.Owner for p in self.gri.PRIArray[2:])
        left.bIsShopping = right.bUsingVendingMachine = True
        left.Money,right.Money = 94,365
        for event in ("CheckMapChangeConditions","InitiateTravel","TravelCountdown"):
            active = event=="TravelCountdown"
            self.game.remaining = 4 if active else 0
            self.game.TravelCountdownInProcess.return_value = active
            guard.begin(event,self.get_pc,self.game,Record() if active else args,lambda:True)
            self.assertEqual(self.depths(),(0,0,0,0))
            self.assertEqual(guard.end(event,self.get_pc),2)
            self.assertEqual(self.depths(),(0,0,3,5))
            self.assertIs(left.bIsShopping,True)
            self.assertIs(right.bUsingVendingMachine,True)
            self.assertEqual((left.Money,right.Money),(94,365))
        self.fast.host_menu = True
        self.tick()
        self.assertIn("ridotto a 1",self.tick())
        self.assertEqual(self.depths(),(0,0,3,5))
        self.assertEqual(guard.diagnostics(),(3,0,0))

    def test_vending_guard_rechecks_vendor_and_never_revives_a_closed_shop(self):
        guard,args = self.team_menus((4,))
        buyer = self.gri.PRIArray[-1].Owner
        buyer.bIsShopping = True
        for target,key,value in (
                (buyer,"bIsShopping",1),(buyer,"bUsingVehicleSpawnStation",True),
                (buyer.PlayerReplicationInfo,"bGFxMenuOpen",-1),
                (buyer.PlayerReplicationInfo,"bGFxMenuOpen",256),
                (buyer.PlayerReplicationInfo,"bIsSaving",True),
                (buyer,"TradeManager",obj(901)),(self.game,"NumPendingPlayers",1),
                (self.guest,"bUsingVendingMachine",True)):
            with self.subTest(key=key),patch.object(target,key,value,create=True):
                initial = self.depths()
                guard.begin("TravelCountdown",self.get_pc,self.game,Record(),lambda:True)
                self.assertEqual(self.depths(),initial)
                self.assertIsNone(guard.end("TravelCountdown",self.get_pc))
        def stop_shopping():
            buyer.bIsShopping = False
            return True
        guard.begin("TravelCountdown",self.get_pc,self.game,Record(),lambda:True)
        self.assertEqual(self.depths(),(0,0,0))
        stop_shopping()
        guard.end("TravelCountdown",self.get_pc)
        self.assertEqual(self.depths(),(0,0,0))
        buyer.PlayerReplicationInfo.bGFxMenuOpen = 4
        buyer.bIsShopping = True
        checks = iter((lambda:True,stop_shopping))
        guard.begin("InitiateTravel",self.get_pc,self.game,args,lambda:next(checks)())
        self.assertEqual(self.depths(),(0,0,4))
        self.assertIsNone(guard.end("InitiateTravel",self.get_pc))

    def offer(self):
        guard,args = self.station_open()
        pair = self.gri.PRIArray[2:]
        for i,pri in enumerate(pair):
            pri.Owner.TradeManager = obj(
                908+i,Class=Record(Name="WillowTradeManager"),Owner=pri.Owner,WorldInfo=self.world,
                PartnerPRI=pair[1-i],PartnerWPC=pair[1-i].Owner,DuelInfo=None,
                IsResolving=lambda:False,IsDueling=lambda:False,IsTradeInitialized=lambda:True,
                Status=3,Stance=i,PartnerStance=1-i,
                bInitialized=True,bAccepted=True,UnresolvedFlags=0,CancelTrade=Mock(),
                ServerCancelTrade=Mock())
        first,second = (pri.Owner.TradeManager for pri in pair)
        first.Partner,second.Partner = second,first
        def close():
            for pri in pair:
                pri.Owner.TradeManager = None
                pri.bGFxMenuOpen = 0
        first.CancelTrade.side_effect = close
        return guard,args,first,second

    def test_request_cancels_reciprocal_offer_once_then_rechecks_menu_depths(self):
        guard,args,first,second = self.offer()
        self.addCleanup(party_size.authorize,None)
        party_size.authorize((14,16,17))
        shopper = self.add_player()
        shopper.bIsShopping = True
        shopper.PlayerReplicationInfo.bGFxMenuOpen = 4
        guard.begin("CheckMapChangeConditions",self.get_pc,self.game,args,lambda:True)
        self.assertIsNone(guard.end("CheckMapChangeConditions",self.get_pc))
        self.assertEqual(self.depths(),(0,1,1,2,4))
        first.CancelTrade.assert_not_called()
        guard.begin("InitiateTravel",self.get_pc,self.game,args,lambda:True)
        first.CancelTrade.assert_called_once_with()
        self.assertEqual(self.depths(),(0,0,0,0,0))
        self.assertEqual(guard.end("InitiateTravel",self.get_pc),2)
        self.assertEqual(self.depths(),(0,1,0,0,4))
        second.CancelTrade.assert_not_called()
        first.ServerCancelTrade.assert_not_called()
        self.assertEqual(guard.diagnostics(),(1,1,1))
        self.untouched()

    def test_named_destination_needs_verified_station_before_cancelling_offer(self):
        guard,args,first,second = self.offer()
        args.StationDefinition = None
        for name in (None,"","None","NONE"," travel","bad!name",19):
            args.StationDefinitionName = name
            guard.begin("InitiateTravel",self.get_pc,self.game,args,lambda:True)
            self.assertIsNone(guard.end("InitiateTravel",self.get_pc))
        args.StationDefinitionName = "Sanctuary_P"
        with patch.object(self.guest,"bUsingFastTravelStation",False):
            guard.begin("InitiateTravel",self.get_pc,self.game,args,lambda:True)
            self.assertIsNone(guard.end("InitiateTravel",self.get_pc))
        first.CancelTrade.assert_not_called()
        guard.begin("InitiateTravel",self.get_pc,self.game,args,lambda:True)
        self.assertEqual(guard.end("InitiateTravel",self.get_pc),1)
        first.CancelTrade.assert_called_once_with()
        second.CancelTrade.assert_not_called()

    def test_native_countdown_can_cancel_offer_but_passive_observer_cannot(self):
        guard,args,first,second = self.offer()
        self.game.remaining = 3
        self.guest.PlayerReplicationInfo.bGFxMenuOpen = 0
        self.game.TravelCountdownInProcess.return_value = True
        self.fast.host_menu = True
        self.tick()
        self.tick()
        self.untouched()
        first.CancelTrade.assert_not_called()
        self.pc.PlayerReplicationInfo.bGFxMenuOpen = 1
        guard.begin("TravelCountdown",self.get_pc,self.game,Record(),lambda:True)
        self.assertEqual(self.depths(),(0,0,0,0))
        first.CancelTrade.assert_called_once_with()
        second.CancelTrade.assert_not_called()
        guard.end("TravelCountdown",self.get_pc)
        self.assertEqual(self.depths(),(1,0,0,0))

    def test_pending_offer_never_resubmitted_or_hidden_during_nested_calls(self):
        guard,args,first,second = self.offer()
        def pending():
            guard.begin("InitiateTravel",self.get_pc,self.game,args,lambda:True)
            guard.end("InitiateTravel",self.get_pc)
        first.CancelTrade.side_effect = pending
        for _ in range(2):
            guard.begin("InitiateTravel",self.get_pc,self.game,args,lambda:True)
            self.assertIsNone(guard.end("InitiateTravel",self.get_pc))
            self.gri.PRIArray.reverse()
        self.assertEqual(self.depths(),(0,1,1,2))
        first.CancelTrade.assert_called_once_with()
        second.CancelTrade.assert_not_called()
        self.assertEqual(guard.stack,[])

    def test_only_verified_non_resolving_trades_are_cancellable(self):
        guard,args,first,second = self.offer()
        for target,key,value in (
                (first,"Partner",first),(second,"Partner",None),(first,"PartnerPRI",self.pc.PlayerReplicationInfo),
                (second,"PartnerWPC",self.guest),(first,"Owner",self.pc),(second,"bInitialized",False),
                (first,"IsDueling",lambda:True),(second,"IsResolving",lambda:True),
                (second,"IsTradeInitialized",lambda:False),(first,"DuelInfo",obj(833)),
                (second,"Status",2),(first,"Status",4),(first,"Status",5),
                (second,"Stance",0),(first,"Stance",False),(first,"PartnerStance",True),
                (first,"Stance",2),(second,"Stance",3),
                (first,"UnresolvedFlags",1),(first,"bDeleteMe",True),
                (first.Owner,"TradeManager",None),(first.Owner,"bIsShopping",True),
                (first.Owner.PlayerReplicationInfo,"bIsSaving",True),
                (args,"InstigatingPlayer",first.Owner),(args,"InstigatingPlayer",None),
                (args.StationDefinition,"bSendOnly",True),(self.game,"NumPendingPlayers",1),
                (self.gri,"ActiveDuels",[True]),(self.game,"TravelPostCountdownTime",1)):
            with self.subTest(key=key),patch.object(target,key,value,create=True):
                guard.begin("InitiateTravel",self.get_pc,self.game,args,lambda:True)
                self.assertIsNone(guard.end("InitiateTravel",self.get_pc))
                first.CancelTrade.assert_not_called()
                second.CancelTrade.assert_not_called()
                self.assertEqual(self.depths(),(0,1,1,2))
        first.Stance = second.PartnerStance = 1
        guard.begin("InitiateTravel",self.get_pc,self.game,args,lambda:True)
        self.assertIsNone(guard.end("InitiateTravel",self.get_pc))
        first.CancelTrade.assert_not_called()
        self.untouched()

    def test_trade_changed_before_action_or_partly_closed_never_masks_other_menus(self):
        guard,args,first,second = self.offer()
        original = second._get_address
        def replaced():
            second._get_address = lambda: 974
            return True
        checks = iter((lambda:True,replaced))
        guard.begin("InitiateTravel",self.get_pc,self.game,args,lambda:next(checks)())
        self.assertIsNone(guard.end("InitiateTravel",self.get_pc))
        first.CancelTrade.assert_not_called()
        second._get_address = original
        def partial():
            first.Owner.TradeManager = None
            first.Owner.PlayerReplicationInfo.bGFxMenuOpen = 0
        first.CancelTrade.side_effect = partial
        guard.begin("InitiateTravel",self.get_pc,self.game,args,lambda:True)
        first.CancelTrade.assert_called_once_with()
        second.CancelTrade.assert_not_called()
        self.assertEqual(self.depths(),(0,1,0,2))
        self.assertIsNone(guard.end("InitiateTravel",self.get_pc))
        self.assertEqual(self.depths(),(0,1,0,2))

    def test_diagnostics_exclude_idle_and_disabled_checks_and_saturate(self):
        guard,args = self.team_menus(())
        for enabled in (True,False):
            self.pc.PlayerReplicationInfo.bGFxMenuOpen = int(not enabled)
            guard.begin("InitiateTravel",self.get_pc,self.game,args,lambda:enabled)
            guard.end("InitiateTravel",self.get_pc)
        self.assertEqual(guard.diagnostics(),(0,0,0))
        guard.begin("InitiateTravel",self.get_pc,self.game,args,lambda:True)
        guard.end("InitiateTravel",self.get_pc)
        self.assertEqual(guard.diagnostics(),(1,0,0))
        guard._masked = guard._station = guard._skipped = 65535
        self.game.remaining = 0
        self.guest.PlayerReplicationInfo.bGFxMenuOpen = 1
        for using in (False,True):
            self.guest.bUsingFastTravelStation = using
            guard.begin("InitiateTravel",self.get_pc,self.game,args,lambda:True)
            guard.end("InitiateTravel",self.get_pc)
        self.assertEqual(guard.diagnostics(),(65535,65535,65535))

    def test_guest_request_masks_only_other_players_menus_during_each_native_call(self):
        guard,args = self.team_menus()
        for host in (0,1):
            self.pc.PlayerReplicationInfo.bGFxMenuOpen = host
            for event in ("CheckMapChangeConditions","InitiateTravel","TravelCountdown"):
                active = event=="TravelCountdown"
                self.game.remaining = 4 if active else 0
                self.game.TravelCountdownInProcess.return_value = active
                with self.subTest(host=host,event=event):
                    guard.begin(event,self.get_pc,self.game,Record() if active else args,lambda:True)
                    self.assertEqual(self.depths(),(0,0,0,0))
                    for pri in self.gri.PRIArray[2:]:
                        self.assertTrue(pri.Owner.bViewingThirdPersonMenu)
                        self.assertTrue(pri.Owner.Pawn.bViewingThirdPersonMenu)
                        self.assertIsNotNone(pri.Owner.CurrentThirdPersonMovie)
                    guard.end(event,self.get_pc)
                    self.assertEqual(self.depths(),(host,0,1,2))
        self.assertEqual(guard.stack,[])
        self.untouched()

    def test_nested_travel_checks_restore_at_outer_return_and_preserve_new_depth(self):
        guard,args = self.team_menus()
        guard.begin("InitiateTravel",self.get_pc,self.game,args,lambda:True)
        self.assertEqual(self.depths(),(0,0,0,0))
        guard.begin("CheckMapChangeConditions",self.get_pc,self.game,args,lambda:True)
        guard.end("CheckMapChangeConditions",self.get_pc)
        self.assertEqual(self.depths(),(0,0,0,0))
        self.gri.PRIArray[2].bGFxMenuOpen = 2
        guard.end("InitiateTravel",self.get_pc)
        self.assertEqual(self.depths(),(0,0,2,2))
        self.assertEqual(guard.stack,[])

    def test_team_menu_guard_leaves_host_on_foot_to_existing_worker(self):
        guard,args = self.team_menus((1,))
        self.fast.host_menu = True
        self.game.TravelInstigator = args.InstigatingPlayer = self.pc
        for kind in ("FastTravelStationDefinition","LevelTravelStationDefinition"):
            self.game.TravelStationDef.Class.Name = kind
            for event in ("CheckMapChangeConditions","InitiateTravel","TravelCountdown"):
                guard.begin(event,self.get_pc,self.game,args,lambda:True)
                self.assertEqual(self.depths(),(0,0,1))
                guard.end(event,self.get_pc)
            self.tick()
            self.tick()
            self.untouched()
            self.game.set_countdown.assert_not_called()

    def test_replaced_guest_pri_does_not_prevent_restore_for_remaining_teammates(self):
        guard,args = self.team_menus()
        guard.begin("InitiateTravel",self.get_pc,self.game,args,lambda:True)
        self.assertEqual(self.depths(),(0,0,0,0))
        former = self.gri.PRIArray[2]
        replacement = Record(**vars(former))
        replacement._get_address = lambda: 801
        self.gri.PRIArray[2] = former.Owner.PlayerReplicationInfo = replacement
        former.Owner.Pawn.PlayerReplicationInfo = replacement
        guard.end("InitiateTravel",self.get_pc)
        self.assertEqual(self.depths(),(0,0,0,2))
        self.assertEqual(former.bGFxMenuOpen,0)

    def test_peer_leaves_during_native_check_without_losing_remaining_menus(self):
        guard,args = self.team_menus()
        guard.begin("InitiateTravel",self.get_pc,self.game,args,lambda:True)
        self.assertEqual(self.depths(),(0,0,0,0))
        departed = self.gri.PRIArray.pop(2)
        departed.bDeleteMe = True
        self.game.NumPlayers -= 1
        self.assertEqual(guard.end("InitiateTravel",self.get_pc),2)
        self.assertEqual(self.depths(),(0,0,2))
        self.assertEqual(departed.bGFxMenuOpen,0)

    def test_refused_menu_write_restores_prior_peer_immediately(self):
        class ReadOnlyMenu(Record):
            def __setattr__(self,name,value):
                if name=="bGFxMenuOpen" and value==0:
                    return
                super().__setattr__(name,value)
        guard,args = self.team_menus()
        last = ReadOnlyMenu(**vars(self.gri.PRIArray[-1]))
        self.gri.PRIArray[-1] = last.Owner.PlayerReplicationInfo = last.Owner.Pawn.PlayerReplicationInfo = last
        with self.assertRaises(ValueError):
            guard.begin("InitiateTravel",self.get_pc,self.game,args,lambda:True)
        self.assertEqual(self.depths(),(0,0,1,2))
        self.assertIsNone(guard.end("InitiateTravel",self.get_pc))
        self.assertEqual(guard.stack,[])

    def test_vehicle_exit_before_countdown_requires_a_verified_station_or_instigator(self):
        guard,args = self.team_menus((1,))
        self.drive(self.guest)
        self.level_exit()
        self.game.remaining = 0
        self.game.TravelCountdownInProcess.return_value = False
        for event,station,origin,expected in (
                ("CheckMapChangeConditions",None,self.guest,0),
                ("CheckMapChangeConditions",None,None,1),
                ("InitiateTravel",self.game.TravelStationDef,None,0),
                ("InitiateTravel",self.game.TravelStationDef,self.guest,0),
                ("InitiateTravel",None,None,1)):
            with self.subTest(event=event,station=station is not None,known=origin is not None):
                args.StationDefinition,args.InstigatingPlayer = station,origin
                guard.begin(event,self.get_pc,self.game,args,lambda:True)
                self.assertEqual(self.depths(),(0,0,expected))
                guard.end(event,self.get_pc)
                self.assertEqual(self.depths(),(0,0,1))

    def test_unknown_station_or_anonymous_fast_travel_cannot_exclude_menus(self):
        guard,args = self.team_menus()
        self.game.remaining = 0
        for kind,origin in (("ResurrectTravelStationDefinition",self.guest),
                            ("FastTravelStationDefinition",None)):
            args.StationDefinition.Class.Name = kind
            args.InstigatingPlayer = origin
            guard.begin("InitiateTravel",self.get_pc,self.game,args,lambda:True)
            self.assertEqual(self.depths(),(0,0,1,2))
            guard.end("InitiateTravel",self.get_pc)

    def test_team_exemption_rejects_initiator_menu_and_unsafe_peer_before_any_write(self):
        guard,args = self.team_menus()
        last = self.gri.PRIArray[-1]
        self.fast.host_menu = True
        for target,field,value in (
                (self.guest.PlayerReplicationInfo,"bGFxMenuOpen",1),
                (self.guest.PlayerReplicationInfo,"bGFxMenuOpen",2),
                (last,"bGFxMenuOpen",3),(last,"bGFxMenuOpen",True),
                (last,"InjuredState",2),(last,"InjuredDeadState",1),
                (last.Owner.Pawn,"InjuredState",2),(last.Owner.Pawn,"bAwaitingRespawn",True),
                (last.Owner,"TradeManager",obj(802)),(last,"bIsSaving",True),
                (last,"bSaveGameLoaded",False),(self.world,"PreparingLevelNames",["next"])):
            with self.subTest(field=field,value=value),patch.object(target,field,value,create=True):
                original = self.depths()
                for event in ("CheckMapChangeConditions","InitiateTravel","TravelCountdown"):
                    guard.begin(event,self.get_pc,self.game,args,lambda:True)
                    self.assertEqual(self.depths(),original)
                    guard.end(event,self.get_pc)
                    self.assertEqual(self.depths(),original)
                self.tick()
                self.tick()
                self.untouched()

    def test_team_menu_observation_requires_authorized_fifth_and_preserves_all_depths(self):
        guard,_ = self.team_menus()
        self.addCleanup(party_size.authorize,None)
        self.add_player()
        self.fast.host_menu = True
        for authorized in (False,True):
            party_size.authorize((14,16,17) if authorized else None)
            guard.begin("TravelCountdown",self.get_pc,self.game,Record(),lambda:True)
            self.assertEqual(self.depths(),(0,0,0,0,0) if authorized else (0,0,1,2,0))
            guard.end("TravelCountdown",self.get_pc)
            self.assertEqual(self.depths(),(0,0,1,2,0))
            self.tick()
            self.untouched()
            note = self.tick()
            if not authorized:
                self.untouched()
            else:
                self.assertIn("ridotto a 1",note)
                self.game.set_countdown.assert_called_once_with(1)
            self.assertEqual(self.depths(),(0,0,1,2,0))

    def test_guest_menu_can_open_after_native_level_exit_countdown_starts(self):
        guard,_ = self.team_menus(())
        self.level_exit()
        self.fast.host_menu = True
        peer = self.add_player()
        guard.begin("TravelCountdown",self.get_pc,self.game,Record(),lambda:True)
        guard.end("TravelCountdown",self.get_pc)
        peer.PlayerReplicationInfo.bGFxMenuOpen = 2
        peer.CurrentThirdPersonMovie = obj(802)
        peer.bViewingThirdPersonMenu = peer.Pawn.bViewingThirdPersonMenu = True
        guard.begin("TravelCountdown",self.get_pc,self.game,Record(),lambda:True)
        self.assertEqual(self.depths(),(0,0,0))
        guard.end("TravelCountdown",self.get_pc)
        self.assertEqual(self.depths(),(0,0,2))
        self.tick()
        self.assertIn("ridotto a 1",self.tick())
        self.assertEqual(self.depths(),(0,0,2))

    def test_exit_validates_all_four_players_and_the_specific_initiator(self):
        self.game.TravelStationDef.Class.Name = "LevelTravelStationDefinition"
        self.add_player()
        fourth = self.add_player()
        self.tick()
        self.game.TravelInstigator = fourth
        self.tick()
        self.untouched()
        self.assertIn("ridotto a 1",self.tick())

    def test_fifth_requires_extended_roster_authorization(self):
        self.addCleanup(party_size.authorize,None)
        self.add_player()
        self.add_player()
        self.game.TravelInstigator = self.add_player()
        party_size.authorize((14,16,19))
        self.tick()
        self.tick()
        self.untouched()
        party_size.authorize((14,16,17))
        self.tick()
        self.assertIn("ridotto a 1",self.tick())
        party_size.authorize(None)
        self.tick()
        self.game.ResetTimerTimeDilation.assert_called_once_with("TravelCountdown",self.game)

    def level_exit(self):
        self.game.TravelStationDef.Class.Name = "LevelTravelStationDefinition"
        self.game.TravelInstigator = None

    def drive(self, owner, address=500):
        body = owner.Pawn
        # The controlled actor has no player-only menu or injury fields.
        car = obj(address,Class=Record(Name="WillowVehicle_WheeledVehicle"),WorldInfo=self.world,
                  Controller=owner,PlayerReplicationInfo=owner.PlayerReplicationInfo,bDeleteMe=False,
                  Driver=body,Seats=[])
        body.DrivenVehicle = owner.Pawn = car
        body.Controller = body.PlayerReplicationInfo = None
        car.Seats.append(Record(SeatPawn=car,StoragePawn=body,bExiting=False,bSwitchingSeats=False))
        return car

    def ride(self,owner,car):
        body = owner.Pawn
        passenger = obj(501,Class=Record(Name="WillowWeaponPawn"),WorldInfo=self.world,
                        Controller=owner,PlayerReplicationInfo=owner.PlayerReplicationInfo,
                        bDeleteMe=False,MyVehicle=car,MySeatIndex=1,Driver=None)
        body.DrivenVehicle = owner.Pawn = passenger
        body.Controller = body.PlayerReplicationInfo = None
        car.Seats.append(Record(SeatPawn=passenger,StoragePawn=body,bExiting=False,bSwitchingSeats=False))
        return passenger

    def test_vehicle_exit_without_instigator_uses_only_final_native_tick(self):
        self.level_exit()
        car = self.drive(self.guest)
        self.assertFalse(hasattr(car,"bViewingThirdPersonMenu"))
        self.assertIsNone(self.tick())
        self.untouched()
        self.assertIn("ridotto a 1",self.tick())
        self.assertEqual(self.game.TravelCountdownTime,1)
        self.assertEqual(self.timer.TimerTimeDilation,FACTOR)
        self.game.set_countdown.assert_called_once_with(1)
        self.assertIsNone(self.game.TravelInstigator)
        self.assertIs(self.guest.Pawn,car)

    def test_guest_driving_with_host_menu_and_passenger(self):
        self.level_exit()
        self.host_menu()
        self.fast.host_menu = True
        car = self.drive(self.guest)
        self.ride(self.add_player(),car)
        self.game.TravelInstigator = self.guest
        self.tick()
        self.assertIn("ridotto a 1",self.tick())
        self.assertEqual(self.pc.PlayerReplicationInfo.bGFxMenuOpen,1)

    def test_native_host_exit_only_with_occupied_vehicle(self):
        self.level_exit()
        self.game.TravelInstigator = self.pc
        self.tick()
        self.tick()
        self.untouched()
        self.drive(self.pc)
        self.tick()
        self.assertIn("ridotto a 1",self.tick())

    def test_riders_do_not_authorize_unverified_groups_or_incomplete_seats(self):
        self.level_exit()
        car = self.drive(self.guest)
        passenger = self.add_player()
        seat = self.ride(passenger,car)
        for obj_,field,value in (
                (car.Class,"Name","UnknownVehicle"),(car,"Controller",self.pc),
                (car,"PlayerReplicationInfo",self.pc.PlayerReplicationInfo),
                (car.Driver,"WorldInfo",None),(car.Driver,"bViewingThirdPersonMenu",True),
                (car.Driver,"GetHealth",lambda:0),(car.Driver,"InjuredState",1),
                (car.Seats[0],"bExiting",True),(car.Seats[1],"bSwitchingSeats",True),
                (self.guest,"TradeManager",obj(700)),(self.guest.PlayerReplicationInfo,"bIsSaving",True),
                (self.guest.PlayerReplicationInfo,"bIsSpectator",True),
                (passenger.PlayerReplicationInfo,"bGFxMenuOpen",1),
                (seat,"MySeatIndex",0),(seat,"MySeatIndex",3),(seat,"MyVehicle",None),
                (car.Seats[1],"SeatPawn",car),(car.Seats[1],"StoragePawn",None),
                (car.Seats[1],"StoragePawn",car.Driver),(self.game,"NumPlayers",2)):
            with self.subTest(field=field),patch.object(obj_,field,value):
                self.assertIsNone(self.tick())
                self.assertIsNone(self.tick())
                self.untouched()
        self.game.TravelStationDef.Class.Name = "FastTravelStationDefinition"
        self.game.TravelInstigator = self.guest
        self.tick()
        self.tick()
        self.untouched()

    def test_vehicle_replacement_requires_new_samples_and_rechecks_on_timer_change(self):
        self.level_exit()
        car = self.drive(self.guest)
        self.tick()
        self.guest.Pawn = car.Driver
        car = self.drive(self.guest,550)
        self.tick()
        self.untouched()
        set_speed = self.game.ModifyTimerTimeDilation.side_effect
        def change_seat(*args):
            set_speed(*args)
            car.Seats[0].bSwitchingSeats = True
        self.game.ModifyTimerTimeDilation.side_effect = change_seat
        self.assertIn("Durata normale", self.tick())
        self.assertEqual(self.timer.TimerTimeDilation,1.)
        self.game.set_countdown.assert_not_called()

    def test_unattributed_exit_only_shortens_existing_native_countdown(self):
        self.level_exit()
        self.game.remaining = 0
        self.tick()
        self.tick()
        self.game.remaining = 4
        self.tick(False)
        self.tick(False)
        self.tick()
        self.untouched()
        self.game.set_countdown.assert_not_called()
        self.game.remaining = 3
        self.assertIn("ridotto a 1",self.tick())
        self.game.ModifyTimerTimeDilation.assert_called_once_with("TravelCountdown",FACTOR,self.game)
        self.game.set_countdown.assert_called_once_with(1)
        self.assertIsNone(self.game.TravelInstigator)
        self.assertEqual(self.game.TravelPostCountdownTime,0)
        self.tick(False)
        self.game.ResetTimerTimeDilation.assert_called_once_with("TravelCountdown",self.game)

    def test_unattributed_exit_rejects_menus_partial_group_or_non_native_state(self):
        self.level_exit()
        for owner,field,value in (
                (self.game,"TravelCountdownInProcess",lambda:False),
                (self.game,"TravelPostCountdownInProcess",lambda:True),
                (self.game,"TravelPostCountdownTime",1),(self.game,"NumPlayers",3),
                (self.game,"TravelInstigator",obj(0)),(self.game,"TravelInstigator",self.pc),
                (self.game,"TravelStationDef",None),(self.game,"Timers",[]),
                (self.game,"IsTimerActive",lambda *_:False),(self.timer,"bPaused",True),
                (self.timer,"FuncName","TravelPostCountdown"),
                (self.world,"NetMode",3),(self.world,"PreparingLevelNames",["Next"]),
                (self.guest,"CurrentThirdPersonMovie",obj(70)),(self.guest,"bViewingThirdPersonMenu",True),
                (self.pc.Pawn,"bViewingThirdPersonMenu",True),(self.guest.Pawn,"bViewingThirdPersonMenu",True),
                (self.guest.PlayerReplicationInfo,"bGFxMenuOpen",2),(self.pc.PlayerReplicationInfo,"bGFxMenuOpen",1),
                (self.guest.PlayerReplicationInfo,"bIsSaving",True),(self.pc,"TradeManager",obj(11))):
            with self.subTest(field=field),patch.object(owner,field,value):
                self.tick()
                self.tick()
                self.untouched()
                self.game.set_countdown.assert_not_called()
                self.assertIs(getattr(owner,field),value)

    def test_unattributed_exit_requires_stable_session_route_and_timer(self):
        self.level_exit()
        station = obj(71,Class=Record(Name="LevelTravelStationDefinition"))
        for owner,field,value in ((self.game,"TravelStationDef",station),
                                  (self.game,"TravelInstigator",self.guest),
                                  (self.world,"CommittedPersistentLevel",obj(72)),
                                  (self.timer,"Rate",.5),(self.game,"remaining",2)):
            with self.subTest(field=field):
                self.fast = FastTravel()
                self.tick()
                with patch.object(owner,field,value):
                    self.tick()
                self.tick()
                self.untouched()
                self.game.set_countdown.assert_not_called()

    def test_unattributed_exit_rechecks_guest_before_shortening(self):
        self.level_exit()
        set_speed = self.game.ModifyTimerTimeDilation.side_effect
        def reopen(*args):
            set_speed(*args)
            self.guest.PlayerReplicationInfo.bGFxMenuOpen = 1
        self.game.ModifyTimerTimeDilation.side_effect = reopen
        self.tick()
        self.assertIn("Durata normale",self.tick())
        self.game.set_countdown.assert_not_called()
        self.assertEqual(self.timer.TimerTimeDilation,1.)
        self.assertEqual(self.guest.PlayerReplicationInfo.bGFxMenuOpen,1)
        self.assertIsNone(self.game.TravelInstigator)

    def test_unreadable_level_exit_reports_once_per_countdown_without_sdk_details(self):
        self.level_exit()
        self.game.TravelCountdownInProcess.side_effect = RuntimeError("private")
        for _ in range(2):
            message = self.tick()
            self.assertIn("RuntimeError",message)
            self.assertNotIn("private",message)
            self.assertIsNone(self.tick())
            self.game.remaining = 0
            self.tick()
            self.game.remaining = 4
        self.untouched()
        self.game.set_countdown.assert_not_called()

    def test_skip_note_distinguishes_invalid_timer_from_group_and_does_not_repeat(self):
        self.level_exit()
        self.timer.bPaused = True
        self.assertIsNone(self.tick())
        self.game.remaining = 2
        self.assertIn("Timer",self.tick())
        self.assertIsNone(self.tick())
        self.game.remaining = 0
        self.tick()
        self.timer.bPaused = False
        self.game.remaining = 2
        self.guest.PlayerReplicationInfo.bGFxMenuOpen = 1
        self.assertIn("Gruppo",self.tick())
        self.assertIsNone(self.tick())
        self.untouched()
        self.game.set_countdown.assert_not_called()

    def test_never_accelerate_unattributed_fast_travel_busy_or_non_native_travel(self):
        guest = self.guest.PlayerReplicationInfo
        for owner,field,value in (
                (self.game,"TravelInstigator",None),(self.game,"TravelInstigator",self.pc),
                (self.game,"TravelInstigator",obj(99)),(self.game,"TravelPostCountdownTime",1),
                (self.game,"remaining",1),(self.game,"remaining",0),(self.game,"remaining",6),
                (self.game,"TravelStationDef",obj(9,Class=Record(Name="ResurrectTravelStationDefinition"))),
                (self.game,"TravelStationDef",None),(self.game,"Class",Record(Name="Other")),
                (self.world,"NetMode",3),(self.world,"PreparingLevelNames",["Map"]),
                (self.pc,"CurrentThirdPersonMovie",obj(41)),(self.pc,"bViewingThirdPersonMenu",True),
                (self.pc.PlayerReplicationInfo,"bGFxMenuOpen",1),(self.pc,"IsPaused",lambda:True),
                (self.gri,"ActiveDuels",[obj(41)]),(self.gri,"PotentialDuels",[obj(42)]),
                (self.gri,"PRIArray",[guest,guest]),(self.gri,"PRIArray",[guest]),
                (guest,"bIsSaving",True),(guest,"bGFxMenuOpen",2),(guest,"bIsSpectator",True),
                (guest,"bSaveGameLoaded",False),(guest,"Owner",None),(self.guest,"TradeManager",obj(43)),
                (self.guest.Pawn,"GetHealth",lambda:0),(self.guest.Pawn,"Controller",self.pc),
                (self.guest.Pawn,"WorldInfo",obj(44)),(self.guest,"Pawn",None),
                (self.timer,"bPaused",True),(self.timer,"TimerTimeDilation",2.)):
            with self.subTest(field=field),patch.object(owner,field,value):
                self.tick()
                self.tick()
                self.untouched()
                self.game.set_countdown.assert_not_called()

    def test_stale_or_interrupted_candidate_must_start_over(self):
        self.tick()
        self.clock.return_value += .5
        self.tick()
        self.fast.cancel()
        self.tick()
        self.guest.PlayerReplicationInfo.bGFxMenuOpen = 1
        self.tick()
        self.guest.PlayerReplicationInfo.bGFxMenuOpen = 0
        self.tick()
        self.untouched()
        self.assertIn("ridotto a 1",self.tick())

    def test_revalidate_team_after_native_timer_call(self):
        set_speed = self.game.ModifyTimerTimeDilation.side_effect
        def reopen(*args):
            set_speed(*args)
            self.guest.PlayerReplicationInfo.bGFxMenuOpen = 1
        self.game.ModifyTimerTimeDilation.side_effect = reopen
        self.tick()
        self.tick()
        self.game.set_countdown.assert_not_called()
        self.assertEqual(self.timer.TimerTimeDilation,1.)
        self.tick()
        self.game.ResetTimerTimeDilation.assert_called_once_with("TravelCountdown",self.game)

    def test_timeout_does_not_repeat_before_a_new_countdown(self):
        self.game.set_countdown.return_value = False
        self.tick()
        self.tick()
        self.clock.return_value += 1.5
        self.tick()
        self.tick()
        self.tick()
        self.game.ModifyTimerTimeDilation.assert_called_once()
        self.game.remaining = 0
        self.tick()
        self.game.remaining = 4
        self.tick()
        self.tick()
        self.assertEqual(self.game.ModifyTimerTimeDilation.call_count,2)


if __name__ == "__main__":
    unittest.main()
