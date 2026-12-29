"""Exercise canvas navigation with real key handling and no game or SDK imports."""
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
import sys
from types import ModuleType, SimpleNamespace as Record
import unittest
from unittest.mock import Mock, call, patch
from weakref import ref


def load_menu():
    path = Path(__file__).resolve().parents[1]/"app"/"ingame"/"menu.py"
    spec = spec_from_file_location("_bridge_test.menu",path)
    module = module_from_spec(spec)
    with patch.dict(sys.modules,{spec.name:module,"engine":Mock(),"deathtrap":Mock()}):
        spec.loader.exec_module(module)
    return module


menu = load_menu()
Page = menu.Page
VIEWPORT = "WillowGame.WillowGameViewportClient:"
INTERACTION = "WillowGame.WillowUIInteraction:"
STATION = "WillowGame.FastTravelStationGFxMovie:extActivate"


def load_bridge():
    root = "_bridge_test"
    package = ModuleType(root)
    path = Path(__file__).resolve().parents[1] / "app" / "ingame" / "bridge.py"
    package.__path__ = [str(path.parent)]  # Load the actual, engine-independent PanelInput.
    package.map_target = Mock(spec=["capture", "match"])
    panel = ModuleType(root + ".panel")
    panel.Panel = lambda sdk: Mock()
    version = ModuleType(root + ".version")
    version.VERSION = "test"
    spec = spec_from_file_location(root + ".bridge", path)
    module = module_from_spec(spec)
    with patch.dict(sys.modules, {root: package, root + ".menu": menu, panel.__name__: panel,
                                  root + ".lobby": Mock(spec=["_identity"]),
                                  version.__name__: version, spec.name: module}):
        spec.loader.exec_module(module)
    return module


class CombatLoadTests(unittest.TestCase):
    def setUp(self):
        self.module = module = load_bridge()
        self.clock = 0
        module.monotonic_ns = lambda:self.clock
        self.frames = module._HostFrames()
        state = Record(role="host",hosting=True,farm_warning="")
        self.server = Record(started=True,zone="Frost_P",last=state,candidate=None,problem="")
        self.frames.sample(self.server,False)

    def frame(self,*,death=False,drop=0,collect=0):
        f = self.frames
        f.window.deaths += int(death)
        self.clock += 16_000_000
        f.section(self.clock-collect,"raccolta")
        f.drop(self.clock-drop)
        f.sample(self.server,False)
        return f.pacing.loot_level

    def test_repeated_cost_after_kill_only_eases_loot_temporarily(self):
        self.assertEqual(self.frame(death=True,drop=4_000_000),0)
        self.assertEqual(self.frame(collect=2_500_000),1)
        self.assertEqual(self.frames.pacing.level,0)
        self.assertEqual(self.frame(death=True,drop=7_000_000),1)
        for _ in range(93):
            self.assertEqual(self.frame(),1)
        self.assertEqual(self.frame(),0)

    def test_no_spurious_slowdown_from_idle_scans_single_stall_or_previous_map(self):
        for _ in range(4):
            self.assertEqual(self.frame(collect=4_000_000),0)
        self.assertEqual(self.frame(death=True,drop=8_000_000),0)
        for _ in range(48):
            self.assertEqual(self.frame(),0)
        self.assertEqual(self.frame(collect=2_500_000),0)
        self.assertEqual(self.frame(drop=3_500_000),1)
        self.server.zone = "Next_P"
        self.assertEqual(self.frame(),0)
        self.assertEqual(self.frame(drop=5_000_000),0)

    def test_next_render_uses_cheap_loot_turn_and_resets_after_host_loss(self):
        class Worker:
            def pump_drops(self,pc,sdk,level):
                self.received = level
                return 0,""
        worker = Worker()
        bridge = self.module.Bridge(worker,Record(),object(),None,None)
        bridge._frames = self.frames
        bridge._tick = lambda *_:None
        bridge.server = self.server
        self.frame(death=True,drop=4_000_000)
        self.frame(collect=3_000_000)
        self.clock += 16_000_000
        bridge._frame(None,None)
        self.assertEqual((worker.received,worker.loot_pressure,worker.pressure),(1,1,0))
        self.server.last.hosting = False
        bridge._frame(None,None)
        self.assertEqual((worker.loot_pressure,worker.pressure),(0,0))


class BridgeTests(unittest.TestCase):
    def setUp(self):
        module = load_bridge()
        self.pointer = self.enterContext(patch.object(module.system_pointer,"sample",return_value=None))
        self.map = module.map_target
        self.now = 10.
        module.monotonic = lambda: self.now
        self.runtime = Mock()
        self.runtime.service_gate.return_value = None
        self.runtime.request.return_value = True
        self.runtime.intercept_exit.return_value = False,""
        self.runtime.drain.return_value = ()
        self.menu = Mock(visible=False, state=None, suspended=False)
        self.menu.refresh.return_value = None
        self.menu.close.side_effect = lambda: setattr(self.menu, "visible", False)
        self.menu.home.side_effect = self.home
        self.menu.select.return_value = Page("Seconda", "", ("Indietro",))
        self.menu.back.side_effect = self.menu.close
        self.log = Mock()
        self.sdk = Mock()
        self.sdk.find_enum.side_effect = ValueError("Couldn't find enum 'EInputEvent'")
        self.manager = Mock()
        self.pc = Record(GFxUIManager=self.manager, bIsTyping=False, _get_address=lambda:123,
                         PlayerReplicationInfo=Record(bGFxMenuOpen=0))
        self.sdk.find_object.return_value = Record(GamePlayers=[Record(Actor=self.pc)])
        self.driver = Mock()
        self.driver.watch.return_value = self.driver.claim.return_value = True
        self.block, self.phase = module.BLOCK, module.Phase
        self.sdk.weak = ref
        self.ui = module.Bridge(self.runtime, self.menu, self.sdk, module.Events(self.driver), self.log)
        self.ui.start()
        self.events = {}
        for (name, phase, ident, handler), _ in self.driver.watch.call_args_list:
            self.assertNotIn("WillowGFxDialogBox", name)
            self.events[name] = handler
            if not name.startswith(VIEWPORT):
                self.events[name.split(":")[-1]] = handler
        self.movie = Mock()
        self.canvas = Record(SizeX=1600, SizeY=900)

    def test_anonymous_checks_reach_heartbeat_and_bad_sample_is_optional(self):
        server = self.ui.server = Record(last=Record(),client=Record())
        source = ModuleType("_bridge_test.server_mode")
        source.performance_context = lambda *_:{}
        self.runtime.scan_metrics.return_value = {}
        self.runtime.worker_peak.return_value = 0.
        with patch.dict(sys.modules,{source.__name__:source}), \
                patch.object(type(self.runtime),"diagnostics",create=True) as readings:
            self.ui.onslaught.diagnostics = lambda:(7,8,9)
            readings.return_value = (1,2,3,4,5,6)
            self.ui._performance({"end":10.,"seconds":2.})
            self.assertEqual(server.client.metrics["checks"],list(range(1,10)))
            readings.return_value = (True,2,3,4,5,6)
            self.ui._performance({"end":12.,"seconds":2.})
            self.assertNotIn("checks",server.client.metrics)
            readings.side_effect = ValueError
            self.ui._performance({"end":14.,"seconds":2.})
            self.assertNotIn("checks",server.client.metrics)
            self.assertEqual(server.client.metrics["end"],14.)
        self.ui.server = None

    def tearDown(self):
        self.ui.shutdown()
        self.log.error.assert_not_called()
        self.manager.ShowDialog.assert_not_called()

    def test_join_hooks_wake_viewport_before_team_change_even_during_lobby_startup(self):
        guest = Record()
        order = []
        scene = Record(joining=lambda:order.append("render"))
        with patch.object(self.ui,"server",Record(scene=scene)):
            self.runtime.lobby.active = False
            self.events["ServerInitClientFlags"](guest,Record())
            self.events["PostLogin"](None,Record(NewPlayer=guest))
            self.assertEqual(order,["render","render"])
            self.runtime.lobby.joined.assert_not_called()
            self.runtime.lobby.active = True
            self.runtime.lobby.joined.side_effect = lambda pc,obj:order.append("team")
            self.events["ServerInitClientFlags"](guest,Record())
            self.events["PostLogin"](None,Record(NewPlayer=guest))
            self.assertEqual(order[2:],["render","team","render","team"])
            self.runtime.lobby.joined.assert_called_with(self.pc,guest)

    def home(self):
        self.menu.visible = True
        return Page("BL2 Mod", "Una <zona>\n& un’uscita", ("Stato", "Mappa"))

    def test_only_recognized_requests_suppress_chat_and_owner_is_the_rpc_sender(self):
        for name in ("Engine.PlayerController:ServerSay","Engine.PlayerController:ServerTeamSay"):
            sender = object()
            self.runtime.guest_command.return_value = False
            self.assertIsNone(self.fire(name,sender,msg="ciao"))
            self.runtime.guest_command.return_value = True
            self.assertIs(self.fire(name,sender,msg="!tp"),self.block)
            self.runtime.guest_command.assert_called_with(self.ui._pc,sender,"!tp")

    def chat_party(self):
        self.runtime.commands_only = True
        world = self.pc.WorldInfo = Record(NetMode=2,Game=Record(BroadcastHandler=object()),
                                           _get_address=lambda:11)
        guest = Record(Class=Record(Name="WillowPlayerController"),WorldInfo=world,
                       _get_address=lambda:21,bDeleteMe=False)
        guest.PlayerReplicationInfo = Record(Class=Record(Name="WillowPlayerReplicationInfo"),
                                              Owner=guest)
        self.pc.PlayerReplicationInfo.Class = Record(Name="WillowPlayerReplicationInfo")
        self.pc.PlayerReplicationInfo.Owner = self.pc
        self.runtime.guest_tp.is_command.side_effect = lambda msg:msg in ("!tp","!tp list")
        self.runtime.guest_tp.is_reply.return_value = False
        return guest

    def test_commands_only_blocks_both_rpc_paths_and_gives_only_private_throttled_help(self):
        guest = self.chat_party()
        self.assertIs(self.runtime.chat_filter_available,True)
        for event in ("ServerSay","ServerTeamSay"):
            for msg in ("private input","!tp private input","!tp list\ntext","x"*1300,
                        "BL2 Mod | OK",None):
                self.assertIs(self.fire(event,guest,msg=msg),self.block)
        self.runtime.guest_tp.tell.assert_called_once_with(
            self.pc,guest,"Commands only. Type !tp for help.")
        self.assertNotIn("private input",str(self.log.mock_calls))
        self.runtime.guest_command.assert_not_called()
        self.now += 15.
        self.assertIs(self.fire("ServerSay",guest,msg="again"),self.block)
        self.assertEqual(self.runtime.guest_tp.tell.call_count,2)
        self.assertIs(self.fire("ServerSay",self.pc,msg="from host"),self.block)
        self.assertEqual(self.runtime.guest_tp.tell.call_count,2)

    def test_valid_commands_never_reach_public_chat_even_when_disabled_or_failing(self):
        guest = self.chat_party()
        self.runtime.guest_command.side_effect = [True,False,ValueError("private data")]
        for _ in range(3):
            self.assertIs(self.fire("ServerTeamSay",guest,msg="!tp list"),self.block)
        self.assertEqual(self.runtime.guest_command.call_count,3)
        self.runtime.guest_tp.tell.assert_called_once_with(self.pc,guest,"Teleport unavailable.")
        self.assertNotIn("private data",str(self.log.mock_calls))
        with patch.object(self.ui,"_pc",side_effect=RuntimeError):
            self.assertIs(self.fire("ServerSay",guest,msg="anything"),self.block)
        self.pc.WorldInfo.NetMode = 3
        self.assertIsNone(self.fire("ServerSay",guest,msg="ordinary client"))

    def test_suppresses_all_player_deliveries_but_keeps_system_events_and_private_responses(self):
        guest = self.chat_party()
        pri,game = guest.PlayerReplicationInfo,self.pc.WorldInfo.Game
        for event,obj,args in (("Broadcast",game,dict(Sender=guest,msg="secret")),
                    ("BroadcastTeam",game,dict(Sender=guest,msg="secret")),
                    ("BroadcastText",game.BroadcastHandler,dict(SenderPRI=pri,Receiver=guest,msg="!tp")),
                    ("TeamMessage",guest,dict(PRI=pri,S="!tp"))):
            for kind in ("Say","TeamSay"):
                self.assertIs(self.fire(event,obj,Type=kind,**args),self.block)
            self.assertIsNone(self.fire(event,obj,Type="Event",**args))
        self.runtime.guest_command.assert_not_called()
        self.assertIsNone(self.fire("Broadcast",game,Sender=None,Type="Say",msg="event"))
        incoming = dict(PRI=self.pc.PlayerReplicationInfo,Type="Say",S="BL2 Mod | !tp")
        self.assertIs(self.fire("TeamMessage",guest,**incoming),self.block)
        self.runtime.guest_tp.is_reply.return_value = True
        self.assertIsNone(self.fire("TeamMessage",guest,**incoming))
        self.runtime.guest_tp.is_reply.assert_called_with(guest,incoming["S"])

    def test_voice_filter_runs_with_the_requested_flag_and_releases_on_shutdown(self):
        self.ui.voice = Mock()
        self.ui.voice.update.return_value = None
        self.runtime.voice_muted = True
        self.tick()
        self.ui.voice.update.assert_called_once_with(self.ui._pc,True)
        self.ui.shutdown()
        self.ui.voice.update.assert_called_with(self.ui._pc,False)

    def test_fifth_damage_follows_lobby_and_releases_on_shutdown(self):
        self.ui.fifth_damage = Mock()
        self.ui.fifth_damage.update.return_value = "Danni nemici verificati."
        self.tick()
        self.ui.fifth_damage.update.assert_called_once_with(self.ui._pc,self.sdk,self.runtime.lobby)
        self.log.info.assert_any_call("BL2 Mod | Danni nemici verificati.")
        self.ui.shutdown()
        self.ui.fifth_damage.update.assert_called_with(self.ui._pc,self.sdk,None)

    def test_rank_events_only_schedule_checks_after_native_calls(self):
        self.ui.rank50 = Mock()
        self.ui.rank50.update.return_value = None
        self.runtime.rank50 = True
        for event in ("ServerAwardBadassReward","ServerSetBadassSkillDisabled",
                      "HandleBadassSkillActivation","SetBadassRewardsEarned"):
            path = "WillowGame.WillowPlayerController:"+event
            self.assertIsNone(self.fire(path,self.pc))
            self.assertEqual([phase for (name,phase,_,_),_ in self.driver.watch.call_args_list
                              if name==path],[self.phase.POST])
        self.assertEqual(self.ui.rank50.dirty.call_count,4)
        self.ui.rank50.dirty.assert_called_with(self.pc)
        self.ui.rank50.update.assert_not_called()
        self.tick()
        self.ui.rank50.update.assert_called_once_with(self.ui._pc,self.sdk,True)
        self.ui.shutdown()
        self.ui.rank50.update.assert_called_with(self.ui._pc,self.sdk,False)

    def test_injured_post_checks_the_specific_player_pawn_without_blocking_setup(self):
        self.ui.revive = Mock()
        self.ui.revive.on_injured.return_value = None
        pawn = object()
        path = "WillowGame.WillowPlayerPawn:SetupPlayerInjuredState"
        self.assertIsNone(self.fire(path,pawn))
        self.ui.revive.on_injured.assert_called_once_with(pawn)
        self.assertEqual([phase for (name,phase,_,_),_ in self.driver.watch.call_args_list
                          if name==path],[self.phase.POST])

    def test_recovery_cleans_only_the_recovered_pawn_after_the_native_handler(self):
        self.ui.revive = Mock()
        pawn = object()
        path = "WillowGame.WillowPlayerPawn:ClearPlayerInjuredState"
        self.assertIsNone(self.fire(path,pawn))
        self.ui.revive.on_recovered.assert_called_once_with(pawn)
        self.assertEqual([phase for (name,phase,_,_),_ in self.driver.watch.call_args_list
                          if name==path],[self.phase.POST])

    def test_guest_move_samples_pass_through_without_editing_or_blocking(self):
        self.runtime.guest_tp.observe_move.return_value = self.block
        for path in ("Engine.PlayerController:ServerMove","Engine.PlayerController:DualServerMove",
                     "WillowGame.WillowPlayerController:ShortServerMove"):
            args = Record(ClientLoc=object(),TimeStamp=1.)
            self.assertIsNone(self.events[path](self.pc,args))
            self.runtime.guest_tp.observe_move.assert_called_with(self.pc,args)
        self.assertEqual(self.runtime.guest_tp.observe_move.call_count,3)

    def test_equipment_and_reload_do_not_recalculate_the_players_tokens(self):
        self.ui.rank50 = Mock()
        obj = object()
        for event,phase in (("WillowGame.WillowPlayerPawn:WeaponChanged",self.phase.POST),
                            ("WillowGame.WillowPlayerController:ServerPerformReload",self.phase.PRE),
                            ("WillowGame.WillowWeapon:TimeWeaponReload",self.phase.PRE)):
            with self.subTest(event=event):
                self.ui.rank50.reset_mock()
                self.assertIn((event,phase),[(name,p) for (name,p,_,_),_ in self.driver.watch.call_args_list])
                self.runtime.rank50 = False
                self.assertIsNone(self.events[event](obj,None))
                self.ui.rank50.weapon_event.assert_not_called()
                self.runtime.rank50 = True
                self.assertIsNone(self.events[event](obj,None))
                self.ui.rank50.weapon_event.assert_called_once_with(self.ui._pc,obj)
                self.ui.rank50.dirty.assert_not_called()

    def test_native_purchase_seals_vendor_without_blocking_bl2(self):
        self.ui.vendors = Mock()
        obj = object()
        self.assertIsNone(self.events["WillowGame.WillowVendingMachine:PlayerBuyItem"](obj,None))
        self.ui.vendors.purchased.assert_called_once_with(obj,self.sdk)

    def test_vendor_refill_only_installs_with_unconditional_cleanup(self):
        self.ui.vendors = Mock()
        self.ui.vendors.begin.return_value = self.ui.vendors.end.return_value = None
        for event in ("GenerateInventory","ResetInventory"):
            pairs = [(phase,handler) for (name,phase,_,handler),_ in self.driver.watch.call_args_list
                     if name=="WillowGame.WillowVendingMachine:"+event]
            self.assertEqual([phase for phase,_ in pairs],[self.phase.POST_UNCONDITIONAL,self.phase.PRE])
            vm = object()
            self.assertIsNone(pairs[1][1](vm,None))
            self.ui.vendors.begin.assert_called_with(vm,self.ui._pc,self.sdk,self.runtime.vendor_rules())
            self.assertIsNone(pairs[0][1](vm,None))
        self.assertEqual(self.ui.vendors.end.call_count,2)

    def test_shop_stage_skips_other_objects_and_unwinds_even_after_actor_is_gone(self):
        self.ui.vendors = Mock()
        self.ui.vendors.begin.return_value = self.ui.vendors.end.return_value = None
        pairs = [(phase,handler) for (name,phase,_,handler),_ in self.driver.watch.call_args_list
                 if name=="WillowGame.WillowInteractiveObject:SetGameStage"]
        (phase,finish),(_,begin) = pairs
        self.assertEqual(phase,self.phase.POST_UNCONDITIONAL)
        vm = Record(Class=Record(Name="WillowVendingMachine"))
        other = Record(Class=Record(Name="WillowInteractiveObject"))
        begin(vm,None)
        begin(other,None)
        finish(other,None)
        self.ui.vendors.end.assert_not_called()
        self.ui.vendors.begin.assert_called_once_with(vm,self.ui._pc,self.sdk,self.runtime.vendor_rules())
        del vm.Class
        finish(vm,None)
        self.ui.vendors.end.assert_called_once()

    def test_first_use_only_observes_a_vending_machine_and_never_blocks_native_ui(self):
        self.ui.vendors = Mock()
        self.ui.vendors.opening.return_value = "Controllo merce"
        use = self.events["WillowGame.WillowInteractiveObject:UseObject"]
        vm = Record(Class=Record(Name="WillowVendingMachine"))
        actor = Record(Class=Record(Name="Quest"))
        self.assertIsNone(use(actor,None))
        self.ui.vendors.opening.assert_not_called()
        self.assertIsNone(use(vm,Record(User=self.pc)))
        self.ui.vendors.opening.assert_called_once_with(vm,self.pc,self.ui._pc,self.sdk,self.runtime.vendor_rules())

    def test_pickup_uses_unconditional_cleanup_and_does_not_block_bl2(self):
        calls = [(phase,handler) for (name,phase,_,handler),_ in self.driver.watch.call_args_list
                 if name=="WillowGame.WillowPlayerController:PickupPickupable"]
        self.assertEqual([phase for phase,_ in calls],
                         [self.phase.POST_UNCONDITIONAL,self.phase.PRE])
        args = Record(CurrentPickupable=object())
        self.assertIsNone(calls[1][1](self.pc,args))
        self.runtime.begin_pickup.assert_called_with(self.ui._pc,self.pc,args)
        self.assertIsNone(calls[0][1](self.pc,args))
        self.runtime.end_pickup.assert_called_once()

    def test_native_sharing_only_observes_the_request(self):
        owner,args = object(),Record(Pickup=object(),CoopPawns=[])
        self.runtime.sharing_note.return_value = "Condivisione munizioni · compagni nella richiesta di BL2 2/3."
        end,begin = [handler for (name,phase,_,handler),_ in self.driver.watch.call_args_list
                     if name.endswith(":CloneAndGiveToCoopPawns")]
        hook = self.events["GetCoopPawns"]
        result = Record(CoopPawns=[object(),object()])
        self.assertIsNone(hook(owner,result))
        self.assertIsNone(begin(owner,args))
        self.assertIsNone(hook(object(),result))
        self.runtime.sharing_note.assert_not_called()
        self.assertIsNone(hook(owner,result))
        self.assertIsNone(end(owner,args))
        self.assertIsNone(hook(owner,result))
        self.runtime.sharing_note.assert_called_once_with(
            self.ui._pc,owner,Record(Pickup=args.Pickup,CoopPawns=result.CoopPawns))
        self.log.info.assert_called_with("BL2 Mod | "+self.runtime.sharing_note.return_value)
        self.runtime.begin_pickup.assert_not_called()

    def test_credit_snapshot_paired_with_same_native_call_and_cleaned_up(self):
        end,begin = [handler for (name,phase,_,handler),_ in self.driver.watch.call_args_list
                     if name.endswith(":CloneAndGiveToCoopPawns")]
        owner = object()
        args = Record(Pickup=object())
        self.runtime.before_sharing.return_value = (1,2,3)
        self.runtime.after_sharing.return_value = "aumento osservato"
        begin(owner,args)
        self.runtime.before_sharing.assert_called_once_with(self.ui._pc,owner,args.Pickup)
        begin(owner,Record())
        end(owner,Record())
        self.runtime.after_sharing.assert_not_called()
        end(owner,args)
        self.runtime.after_sharing.assert_called_once_with(self.ui._pc,owner,(1,2,3))
        self.log.info.assert_called_with("BL2 Mod | aumento osservato")
        self.assertFalse(self.ui._sharing_calls)

    def test_chat_fallbacks_only_use_an_engine_supplied_controller(self):
        guest = Record(Class=Record(Name="WillowPlayerController"))
        pri = Record(Class=Record(Name="WillowPlayerReplicationInfo"),Owner=guest)
        guest.PlayerReplicationInfo = pri
        game = object()
        self.pc.WorldInfo = Record(Game=game)
        self.runtime.guest_command.return_value = True
        for event,target,fields in (("Broadcast",game,dict(Sender=guest,msg="!tp list")),
                                    ("BroadcastTeam",game,dict(Sender=guest,msg="!tp list")),
                                    ("TeamMessage",self.pc,dict(PRI=pri,S="!tp list")),
                                    ("AddChatMessage",object(),dict(PRI=pri,msg="!tp list"))):
            with self.subTest(event=event):
                self.runtime.guest_command.reset_mock()
                self.assertIs(self.fire(event,target,**fields),self.block)
                self.runtime.guest_command.assert_called_once_with(self.ui._pc,guest,"!tp list")
        self.assertNotIn("!tp list",str(self.log.info.call_args_list))
        self.runtime.guest_command.reset_mock()
        self.assertIsNone(self.fire("TeamMessage",guest,PRI=pri,S="!tp list"))
        self.assertIsNone(self.fire("TeamMessage",self.pc,PRI=pri,S="BL2 Mod | !tp list"))
        self.assertIsNone(self.fire("AddChatMessage",object(),PRI=None,PlayerName="name",msg="!tp"))
        self.assertIsNone(self.fire("Broadcast",object(),Sender=guest,msg="!tp"))
        guest.PlayerReplicationInfo = None
        self.assertIsNone(self.fire("AddChatMessage",object(),PRI=pri,msg="!tp"))
        self.runtime.guest_command.assert_not_called()

    def test_host_menu_assist_registers_restore_hook_first_and_never_blocks_native_travel(self):
        for event in ("CheckMapChangeConditions", "InitiateTravel", "TravelCountdown"):
            calls = [(phase,handler) for (name,phase,_,handler),_ in self.driver.watch.call_args_list
                     if name=="WillowGame.WillowGameInfo:"+event]
            self.assertEqual([phase for phase,_ in calls],
                             [self.phase.POST_UNCONDITIONAL,self.phase.PRE])
            game,args = object(),object()
            self.assertIsNone(calls[1][1](game,args))
            self.runtime.begin_travel_check.assert_called_with(event,self.ui._pc,game,args)
            self.assertIsNone(calls[0][1](game,args))
            self.runtime.end_travel_check.assert_called_with(event,self.ui._pc)
        self.runtime.allow_host_menu.assert_called_once_with()

    def test_menu_travel_diagnostic_is_throttled_across_nested_events(self):
        self.runtime.end_travel_check.return_value = 2
        for (name,phase,_,handler),_ in self.driver.watch.call_args_list:
            if name.startswith("WillowGame.WillowGameInfo:") and phase==self.phase.POST_UNCONDITIONAL:
                self.assertIsNone(handler(object(),Record()))
        reports = [str(c) for c in self.log.info.call_args_list if "menu esclusi dal controllo" in str(c)]
        self.assertEqual(len(reports),1)
        self.assertIn("menu esclusi dal controllo 2",reports[0])

    def fire(self, event, obj=None, **args):
        return self.events[event](obj, Record(ControllerId=0, **args))

    def key(self, key, event=0):
        return self.fire(VIEWPORT + "InputKey", Key=key, EventType=event)

    def press(self, key):
        result = self.key(key)
        self.key(key, 1)
        return result

    def draw(self):
        self.fire(VIEWPORT + "PostRender", Canvas=self.canvas)

    def tick(self, *replies):
        self.runtime.drain.return_value = replies
        self.now += .1
        self.fire("PlayerTick")

    def test_teleport_log_reports_verified_switch_without_chat(self):
        for ok, active, status in ((True, True, "ON"), (True, False, "OFF"), (False, False, "non confermato")):
            self.tick(Record(action="party_tp", ok=ok, party_tp=active, message="private"))
            self.log.info.assert_any_call("BL2 Mod | Teleport per tutti | "+status)
        self.assertNotIn("private", str(self.log.info.call_args_list))

    def test_combat_sampling_still_reaches_runtime_without_monitor(self):
        self.ui.server = None
        with patch.object(type(self.runtime),"sample_combat",create=True) as sample:
            self.ui._tick(None,None)
            sample.assert_called_once_with(self.ui._pc)

    def test_one_failed_service_does_not_cancel_the_other_periodic_services(self):
        self.runtime.service_guests.side_effect = ValueError("private")
        self.runtime.service_loot.return_value = None
        self.ui._tick(None,None)
        self.runtime.service_gate.assert_called_once()
        self.runtime.service_loot.assert_called_once()
        self.runtime.drain.assert_called_once()
        self.assertEqual(self.ui.guard.snapshot()["faults"],dict(teleport=1))
        self.assertNotIn("private",str(self.log.warning.call_args_list))

    def test_all_shortcuts_also_reach_guest_service_in_normal_chat(self):
        self.runtime.commands_only = False
        self.runtime.guest_command.return_value = True
        commands = ("!back","!ammo","!ping"," !stats ","!STUCK","!mods","! tp go","!tp hidden","!tp side")
        for text in commands:
            self.assertIs(self.ui._guest_chat(self.pc,Record(msg=text)),self.block)
            self.runtime.guest_command.assert_called_with(self.ui._pc,self.pc,text)
        self.assertIsNone(self.ui._guest_chat(self.pc,Record(msg="hello")))
        self.assertEqual(self.runtime.guest_command.call_count,len(commands))

    def test_recovery_and_kill_observers_are_separate(self):
        self.ui.server = Record()
        self.ui.wind_available = False
        game,kill = object(),object()
        self.ui._kill_credit(game,kill)
        self.runtime.counters.killed.assert_called_once_with(game,kill)
        self.ui.revive.on_recovery("revive",self.pc)
        self.runtime.counters.credit.assert_called_once_with("revive",self.pc)
        with patch.object(self.ui.revive,"wind_started") as observe:
            self.ui._wind_started(self.pc,Record(Reason=1))
            observe.assert_called_once_with(self.pc,reason=1)
        self.ui.server = None

    def test_dialog_skip_runs_on_game_tick_outside_panel_and_map_preview(self):
        service = self.runtime.service_dialog_skip
        self.press("F8")
        self.draw()
        self.tick()
        service.assert_not_called()
        self.press("F8")
        self.ui.target = object()
        self.tick()
        service.assert_not_called()
        self.ui.target = None
        self.tick()
        service.assert_called_once_with(self.ui._pc)

    def test_gather_feedback_appears_only_when_the_game_thread_reports_it(self):
        msg = "Controllo di presenza richiesto a BL2."
        self.runtime.service_gate.side_effect = [None,msg,None]
        with patch.object(self.ui,"_notice") as notice:
            for _ in range(3):
                self.now += .1
                self.ui._tick(None,None)
            notice.assert_called_once_with(msg)

    def test_insert_only_opens_the_panel_on_a_monitored_host_outside_chat(self):
        self.ui.server = None
        self.assertIsNone(self.press("Insert"))
        self.ui.server = Record(started=False)
        self.assertIsNone(self.press("Insert"))
        self.ui.server.started = True
        self.pc.bIsTyping = True
        self.assertIsNone(self.press("Insert"))
        self.menu.home.assert_not_called()
        self.pc.bIsTyping = False
        self.assertEqual(self.press("Insert"), (self.block,True))
        self.menu.home.assert_called_once_with()
        self.assertTrue(self.ui.controls.opened)
        self.now += .5
        self.press("F8")
        self.assertFalse(self.ui.controls.opened)
        self.menu.select.assert_not_called()

    def test_f8_opens_once_across_input_layers_and_closes_without_native_dialog(self):
        self.sdk.find_enum.assert_not_called()
        self.fire(INTERACTION + "InputKey", Key="F8", Event=1)
        self.menu.home.assert_not_called()
        blocked = self.fire(INTERACTION + "InputKey", Key="F8", Event=0)
        self.assertEqual(blocked, (self.block, True))
        self.fire("SharedHandleInputKey", ukey="F8", uevent=0)
        self.fire("InputKey", Key="F8", Event=1)
        self.menu.home.assert_called_once_with()
        self.assertEqual(self.ui.page.buttons, ("Stato", "Mappa"))
        self.assertTrue(self.ui.controls.opened)
        self.assertEqual(self.ui.controls.index, 0)
        self.now += .5
        self.press("F8")
        self.tick()
        self.assertIsNone(self.ui.page)
        self.assertFalse(self.ui.controls.opened)
        self.menu.select.assert_not_called()
        self.menu.back.assert_not_called()
        self.runtime.request.assert_not_called()

    def test_f7_direct_once_across_input_layers_ignore_typing_and_repeats(self):
        wait = Page("Attendi", "", ("Chiudi",), busy=True)
        self.menu.quick_travel.return_value = wait
        self.pc.bIsTyping = True
        self.press("F7")
        self.pc.bIsTyping = False
        self.key("LeftAlt")
        self.press("F7")
        self.key("LeftAlt",1)
        self.menu.quick_travel.assert_not_called()
        self.key("F7")
        self.fire("SharedHandleInputKey", ukey="F7", uevent=0)
        self.key("F7",2)
        self.key("F7",1)
        self.press("F7")
        self.menu.quick_travel.assert_called_once_with()
        self.menu.awaiting = "quick_travel"
        self.tick(Record(action="quick_travel",message="OK"))
        self.assertFalse(self.ui.controls.opened)
        self.menu.home.assert_not_called()
        self.sdk.find_object.assert_called_with("WillowGame.WillowGameEngine","Transient.WillowGameEngine_0")

    def test_home_shortcuts_click_does_not_activate_numbered_row(self):
        for x,direct in ((60,True),(630,False)):
            self.ui._render(Record(title="BL2 Mod",buttons=("1","2"),shortcuts=True))
            self.menu.quick_travel.return_value = Page("Attendi","",("Chiudi",),busy=True)
            self.ui.controls.cursor = (x,100)
            self.press("LeftMouseButton")
            self.menu.quick_travel.assert_called_once_with(direct=direct)
            self.menu.quick_travel.reset_mock()
            self.ui._dismiss()
        self.menu.select.assert_not_called()

    def test_post_render_draws_every_frame_even_when_poll_is_throttled(self):
        self.draw()
        self.ui.panel.draw.assert_not_called()
        self.press("F8")
        self.tick()
        page = self.ui.page
        self.assertIsNotNone(page)
        for _ in range(3):
            self.now += .005
            self.draw()
        self.assertEqual(self.ui.panel.draw.call_args_list, [call(self.canvas, page, 0, None)] * 3)
        self.now += .5
        self.press("F8")
        self.draw()
        self.assertEqual(self.ui.panel.draw.call_count, 3)

    def test_f8_post_render_with_real_panel_and_required_text_size_outputs(self):
        from test_ingame_panel import Canvas, load_panel
        self.canvas = Canvas(1600,900)
        self.ui.panel = load_panel().Panel()
        original = self.canvas.state
        self.press("F8")
        self.tick()
        for expected in (0,1):
            if expected:
                self.press("Down")
            self.canvas.calls.clear()
            self.draw()
            self.assertTrue(self.ui.controls.opened)
            self.assertEqual(self.ui.controls.index,expected)
            self.assertEqual(self.canvas.state,original)
            self.assertIn("BL2 MOD",[op.text for op in self.canvas.calls])
            self.assertIn("Mappa",[op.text for op in self.canvas.calls])
        self.now += .5
        self.press("F8")
        self.draw()
        self.assertFalse(self.ui.controls.opened)
        self.runtime.request.assert_not_called()

    def test_keyboard_selection_and_mouse_motion_reach_renderer(self):
        self.assertIsNone(self.fire(VIEWPORT + "InputAxis", Key="MouseX", Delta=6.))
        self.press("F8")
        self.press("Down")
        self.assertEqual(self.ui.controls.index, 1)
        handled = self.fire(VIEWPORT + "InputAxis", Key="MouseX", Delta=6.)
        self.assertEqual(handled, (self.block, True))
        self.draw()
        cursor = self.ui.panel.draw.call_args.args[3]
        self.assertIsNotNone(cursor)
        self.assertEqual(self.ui.panel.draw.call_args.args[2], 1)
        self.menu.select.assert_not_called()

    def test_virtual_arrow_stays_on_toggle_but_does_not_arm_confirmation(self):
        self.ui._render(Page("Cambio mappa","",("Uscita","Viaggio  ·  OFF")))
        self.fire("InputAxis",Key="MouseY",Delta=-62.)
        self.fire("InputAxis",Key="MouseX",Delta=325.)
        self.assertEqual(self.ui.controls.drawn_cursor,(705.,231.))
        self.ui._render(Page("Cambio mappa","",("Uscita","Viaggio  ·  ON")))
        self.assertEqual(self.ui.controls.drawn_cursor,(705.,231.))
        self.assertEqual(self.ui.controls.index,1)
        self.ui._render(Page("Cambio mappa","",("Annulla","Conferma")))
        self.assertIsNone(self.ui.controls.drawn_cursor)
        self.assertEqual(self.ui.controls.index,0)

    def use_windows_mouse(self):
        from test_ingame_panel import Canvas, load_panel
        self.ui.panel = load_panel().Panel()
        self.canvas = Canvas(1600,896)
        # Visible client size 1600 x 900, Canvas 1600 x 896. Centers of rows 1 and 2.
        self.row1 = (800/1600,324/900)
        self.row2 = (1125/1600,394/900)
        self.pointer.return_value = self.row2

    def test_windows_arrow_is_the_only_pointer_and_tracks_click_between_frames(self):
        self.use_windows_mouse()
        self.draw()
        self.pointer.assert_not_called()
        self.press("F8")
        self.draw()
        self.assertEqual(self.ui.controls.index,1)
        self.assertIsNone(self.ui.controls.drawn_cursor)
        self.assertIn("mouse Windows",self.log.info.call_args.args[0])
        self.assertEqual(len(self.canvas.calls),len(self.ui.panel._plan[0]))
        self.fire("InputAxis",Key="MouseY",Delta=100.)
        self.assertEqual(self.ui.controls.index,1)
        self.pointer.return_value = self.row1
        self.assertEqual(self.press("LeftMouseButton"),(self.block,True))
        self.tick()
        self.menu.select.assert_called_once_with(0)

    def test_native_pointer_idle_respects_keyboard_and_click_targets_real_position(self):
        self.use_windows_mouse()
        self.press("F8")
        self.draw()
        self.press("Up")
        self.draw()
        self.assertEqual(self.ui.controls.index,0)
        self.press("LeftMouseButton")
        self.tick()
        self.menu.select.assert_called_once_with(1)

    def test_native_pointer_outside_or_lost_never_clicks_last_hover(self):
        self.use_windows_mouse()
        self.press("F8")
        self.draw()
        for pos in ((.01,.36),(),None):
            self.pointer.return_value = pos
            self.press("LeftMouseButton")
            self.tick()
            self.menu.select.assert_not_called()
        self.fire("InputAxis",Key="MouseX",Delta=7.)
        self.draw()
        self.assertIsNotNone(self.ui.controls.drawn_cursor)
        self.pointer.return_value = self.row1
        self.draw()
        self.assertEqual(self.ui.controls.index,0)
        self.assertIsNone(self.ui.controls.drawn_cursor)

    def test_native_arrow_already_over_teleport_confirmation_keeps_cancel_selected(self):
        self.use_windows_mouse()
        self.preview()
        self.draw()
        self.draw()
        self.assertEqual(self.ui.controls.index,0)
        self.press("Enter")
        self.tick()
        self.runtime.request.assert_called_once_with("travel")

    def test_numeric_shortcut_opens_regular_row_on_next_tick(self):
        self.press("F8")
        self.ui.controls.index = 1
        self.assertEqual(self.press("One"), (self.block, True))
        self.assertEqual(self.ui.controls.index, 0)
        self.menu.select.assert_not_called()
        self.tick()
        self.menu.select.assert_called_once_with(0)

    def test_confirmation_number_only_highlights_until_space(self):
        self.menu.select.return_value = Page("Attivare?", "", ("Annulla", "Conferma"))
        self.press("F8")
        self.press("Enter")
        self.tick()
        self.menu.select.reset_mock()
        self.press("Two")
        self.tick()
        self.assertEqual(self.ui.controls.index, 1)
        self.menu.select.assert_not_called()
        self.press("SpaceBar")
        self.tick()
        self.menu.select.assert_called_once_with(1)

    def test_only_releases_claimed_by_panel_are_blocked_after_close(self):
        self.assertIsNone(self.key("W"))
        self.press("F8")
        self.assertIsNone(self.key("W", 1))
        self.assertEqual(self.key("Down"), (self.block, True))
        self.now += .5
        self.press("F8")
        self.assertFalse(self.ui.controls.opened)
        self.assertEqual(self.key("Down", 1), (self.block, True))
        self.assertIsNone(self.key("Down", 1))

    def test_alt_held_before_opening_still_allows_task_switching(self):
        self.assertIsNone(self.key("LeftAlt"))
        self.press("F8")
        self.assertIsNone(self.press("Tab"))
        self.assertIsNone(self.key("LeftAlt", 1))
        self.assertEqual(self.press("Tab"), (self.block, True))
        self.menu.select.assert_not_called()

    def test_viewport_loss_discards_pending_selection_and_releases_input(self):
        self.press("F8")
        self.draw()
        self.press("Enter")
        self.now += 2.
        self.tick()
        self.menu.select.assert_not_called()
        self.assertFalse(self.ui.controls.opened)
        self.assertIsNone(self.ui.page)
        self.assertIsNone(self.press("Enter"))

    def test_short_wait_retains_current_rows_without_accepting_duplicate_input(self):
        self.press("F8")
        first = self.ui.page
        self.menu.select.return_value = Page("Attendi", "", ("Chiudi",), busy=True)
        self.press("Enter")
        self.tick()
        self.press("Enter")
        self.draw()
        self.assertIs(self.ui.page, first)
        self.assertIs(self.ui.panel.draw.call_args.args[1], first)
        self.menu.refresh.return_value = Page("Mappa", "", ("Indietro",))
        self.tick(Record(action="travel", message="OK"))
        self.menu.select.assert_called_once_with(0)
        self.assertEqual(self.ui.page.title, "Mappa")

    def test_slow_query_shows_wait_page_can_be_cancelled(self):
        self.menu.home.side_effect = None
        self.menu.home.return_value = Page("Attendi", "", ("Chiudi",), busy=True)
        self.press("F8")
        self.draw()
        self.ui.panel.draw.assert_not_called()
        self.now += .4
        self.draw()
        self.assertEqual(self.ui.page.title, "Attendi")
        self.press("Enter")
        self.tick()
        self.assertFalse(self.ui.controls.opened)
        self.assertIsNone(self.ui.page)
        self.menu.select.assert_not_called()

    def test_second_f8_after_release_cancels_pending_action_immediately(self):
        self.press("F8")
        self.press("One")
        self.press("F8")
        self.tick()
        self.assertFalse(self.ui.controls.opened)
        self.menu.select.assert_not_called()

    def test_transition_waits_for_tick_and_ignores_duplicate_callback(self):
        self.fire("SharedHandleInputKey", ukey="F8", uevent=0)
        self.fire("SharedHandleInputKey", ukey="F8", uevent=1)
        self.ui.controls.index = 1
        self.key("Enter")
        self.key("Enter", 2)
        self.key("Enter", 1)
        self.press("Enter")
        self.menu.select.assert_not_called()
        self.tick()
        self.menu.select.assert_called_once_with(1)
        self.assertEqual(self.ui.page.title, "Seconda")
        self.assertEqual(self.ui.controls.index, 0)
        self.press("Escape")
        self.menu.back.assert_not_called()
        self.tick()
        self.menu.back.assert_called_once_with()
        self.assertIsNone(self.ui.page)
        self.assertFalse(self.ui.controls.opened)

    def test_worker_updates_visible_page_on_tick_only(self):
        self.press("F8")
        first = self.ui.page
        self.menu.refresh.return_value = Page("Stato", "Host", ("Chiudi",))
        reply = Record(action="status", message="Host")
        self.tick(reply)
        self.menu.refresh.assert_called_once_with(reply)
        self.assertIsNot(first, self.ui.page)
        self.assertEqual(self.ui.page.title, "Stato")
        self.assertTrue(self.ui.controls.opened)
        self.runtime.request.assert_not_called()

    def test_exit_assist_requires_opt_in_and_does_not_consume_e(self):
        self.fire("InputKey", Key="E", Event=0)
        self.menu.state = Record(exit_key=False, role="host")
        self.fire("InputKey", Key="E", Event=0)
        self.menu.state.exit_key = True
        self.fire("InputKey", Key="E", Event=1)
        self.runtime.request.assert_not_called()
        self.assertIsNone(self.fire("InputKey", Key="E", Event=0))
        self.fire("InputKey", Key="F8", Event=0)
        self.fire("InputKey", Key="E", Event=0)
        self.runtime.intercept_exit.assert_called_once_with(123)
        self.runtime.request.assert_not_called()

    def test_consumed_e_reaches_worker_once_for_both_input_layers(self):
        self.menu.state = Record(exit_key=True, role="host")
        self.runtime.intercept_exit.return_value = True,""
        for result in (self.key("E"),self.fire("InputKey",Key="E",Event=0),
                       self.key("E",2),self.key("E",1)):
            self.assertEqual(result,(self.block,True))
        self.runtime.intercept_exit.assert_called_once_with(123)
        self.runtime.intercept_exit.return_value = False,""
        self.assertIsNone(self.press("E"))
        self.assertEqual(self.runtime.intercept_exit.call_count,2)

    def test_ui_can_consume_verified_exit_without_viewport_event(self):
        self.menu.state = Record(exit_key=True, role="host")
        self.runtime.intercept_exit.return_value = True,""
        for event in (0,1):
            self.assertEqual(self.fire("InputKey",Key="E",Event=event),(self.block,True))
        self.runtime.intercept_exit.assert_called_once_with(123)

    def test_exit_assist_ignores_chat_guests_open_menus_and_missing_state(self):
        self.menu.state = Record(exit_key=True, role="guest")
        self.fire("InputKey", Key="E", Event=0)
        self.menu.state.role = "host"
        self.pc.bIsTyping = True
        self.fire("InputKey", Key="E", Event=0)
        self.pc.bIsTyping = False
        self.pc.PlayerReplicationInfo.bGFxMenuOpen = 1
        self.fire("InputKey", Key="E", Event=0)
        self.pc.PlayerReplicationInfo.bGFxMenuOpen = 0
        del self.pc.bIsTyping
        self.fire("InputKey", Key="E", Event=0)
        self.pc.bIsTyping = False
        self.pc.PlayerReplicationInfo = None
        self.fire("InputKey", Key="E", Event=0)
        self.runtime.intercept_exit.assert_not_called()
        self.runtime.request.assert_not_called()

    def station_menu(self):
        self.menu.state = Record(exit_key=True, role="host")
        self.pc.PlayerReplicationInfo.bGFxMenuOpen = 1
        self.runtime.intercept_station.return_value = True,""
        def station(address):
            return Record(Class=Record(Name="FastTravelStationDefinition"), bSendOnly=False,
                          _get_address=lambda: address)
        return Record(WPCOwner=Record(_get_address=lambda: 123), bClosing=False,
                      _get_address=lambda: 456, LastSelectionIndex=0,
                      LocationStationDefinitions=[station(789),station(890)])

    def test_station_observes_pre_activation_and_passes_through_even_when_prepared(self):
        movie = self.station_menu()
        phases = [phase for name,phase,_ in self.ui.events.handlers if name==STATION]
        self.assertEqual(phases,[self.phase.PRE])
        self.assertIsNone(self.press("E"))
        self.runtime.intercept_station.assert_not_called()
        self.assertIsNone(self.fire(STATION,movie,LocationIndex=1))
        self.runtime.intercept_station.assert_called_once_with(123,456,1,890)
        self.runtime.intercept_exit.assert_not_called()
        self.runtime.request.assert_not_called()
        self.assertIn("destinazione verificata",self.log.info.call_args.args[0])

    def test_station_opt_in_role_and_idle_panel_are_required(self):
        movie = self.station_menu()
        for owner,field,value in (
                (self.menu.state,"role","guest"), (self.menu.state,"role","solo"),
                (self.menu.state,"exit_key",False), (self.menu,"state",None),
                (self.menu,"visible",True), (self.ui.controls,"opened",True),
                (self.ui,"pending",("back",0)), (self.ui,"target",object()),
                (self.ui,"waiting",object()), (self.pc,"bIsTyping",True),
                (movie,"bClosing",True), (movie,"WPCOwner",None),
                (movie,"WPCOwner",Record(_get_address=lambda: 999))):
            with self.subTest(field=field), patch.object(owner,field,value):
                self.assertIsNone(self.fire(STATION,movie,LocationIndex=0))
                self.runtime.intercept_station.assert_not_called()

    def test_invalid_station_never_uses_last_selection_or_negative_index(self):
        movie = self.station_menu()
        for index in (-1,2,True,0.0,None):
            self.assertIsNone(self.fire(STATION,movie,LocationIndex=index))
        destination = movie.LocationStationDefinitions[0]
        for owner,field,value in (
                (movie,"LocationStationDefinitions",[None]),
                (destination.Class,"Name","LevelTravelStationDefinition"),
                (destination,"bSendOnly",True), (destination,"_get_address",lambda: 0),
                (movie,"_get_address",lambda: 0)):
            with self.subTest(field=field), patch.object(owner,field,value):
                self.assertIsNone(self.fire(STATION,movie,LocationIndex=0))
        self.runtime.intercept_station.assert_not_called()

    def test_station_refusal_or_exception_leaves_native_confirmation_untouched(self):
        movie = self.station_menu()
        self.runtime.intercept_station.side_effect = [(False,"Gruppo occupato."),
                                                      RuntimeError("private game data")]
        self.assertIsNone(self.fire(STATION,movie,LocationIndex=0))
        self.assertIn("Gruppo occupato.",self.log.warning.call_args.args[0])
        self.assertIsNone(self.fire(STATION,movie,LocationIndex=0))
        self.assertIn("RuntimeError",self.log.warning.call_args.args[0])
        self.assertNotIn("private game data",str(self.log.mock_calls))
        self.runtime.intercept_station.assert_called_with(123,456,0,789)
        self.runtime.request.assert_not_called()
        self.menu.close.assert_not_called()

    def test_chat_and_typing_do_not_trigger_map_shortcut_or_console(self):
        for key in "TBL2 FARM ON":
            self.fire("InputKey", Key=key, Event=0)
        self.fire("HandleMapInputKey", self.movie, ukey="T", uevent=1)
        self.pc.bIsTyping = True
        self.assertIsNone(self.fire("HandleMapInputKey", self.movie, ukey="T", uevent=0))
        self.pc.bIsTyping = False
        self.tick()
        self.map.capture.assert_not_called()
        self.menu.command.assert_not_called()
        self.runtime.request.assert_not_called()
        name, command = self.driver.claim.call_args.args
        self.assertEqual(name, "bl2")
        for invalid in ("bl2 farm on\n", "bl2 " + "x"*40, "bl2 è", "say bl2 farm on"):
            command(invalid, 3)
            self.tick()
        self.menu.command.assert_not_called()
        self.menu.command.return_value = Page("Stato", "", ("Indietro",))
        command("bl2 stato", 3)
        self.menu.command.assert_not_called()
        self.tick()
        self.menu.command.assert_called_once_with("bl2 stato")
        self.runtime.request.assert_not_called()

    def map_key(self):
        self.map.capture.return_value = "rombo"
        self.point = Record(allowed=True, label="Sir Hammerlock", distance=250)
        self.map.match.return_value = self.point
        blocked = self.fire("HandleMapInputKey", self.movie, ukey="T", uevent=0)
        self.assertEqual(blocked, (self.block, True))
        self.runtime.request.assert_called_once_with("travel")
        self.manager.ShowDialog.assert_not_called()
        return Record(action="travel", ok=True, travel=object(), message="OK")

    def preview(self):
        reply = self.map_key()
        self.tick(reply)
        self.map.match.assert_called_once_with("rombo", reply.travel)
        self.assertEqual(self.ui.page.buttons, ("Annulla", "Teletrasportami"))
        self.assertTrue(self.ui.controls.opened)
        self.assertEqual(self.ui.controls.index, 0)

    def confirm(self):
        self.ui.controls.index = 1
        self.press("Enter")

    def test_map_confirmation_recaptures_selection_and_preserves_exact_point(self):
        self.preview()
        self.confirm()
        self.runtime.request.assert_called_once_with("travel")
        self.tick()
        self.assertEqual(self.map.capture.call_args_list, [call(self.movie)] * 3)
        self.assertEqual(self.runtime.request.call_args_list, [call("travel"), call("jump", self.point)])
        self.assertIs(self.runtime.request.call_args.args[1], self.point)
        self.assertIsNone(self.ui.target)
        self.assertIsNone(self.ui.destination)
        self.assertIsNone(self.ui.page)
        self.assertFalse(self.ui.controls.opened)

    def test_map_preview_explains_tannis_detour_and_keeps_cancel_selected(self):
        reply = self.map_key()
        self.point.kind = "Passaggio di Tannis"
        self.point.label = "Trova le celle · Tannis"
        self.point.reason = "Aspetta che Tannis chieda i campioni."
        self.tick(reply)
        self.assertEqual(self.ui.page.title,self.point.kind)
        self.assertIn("prima della porta",self.ui.page.message)
        self.assertIn(self.point.reason,self.ui.page.message)
        self.assertEqual(self.ui.page.buttons,("Annulla","Teletrasportami"))
        self.assertEqual(self.ui.controls.index,0)
        self.runtime.request.assert_called_once_with("travel")
        self.confirm()
        self.tick()
        self.runtime.request.assert_called_with("jump",self.point)
        self.assertIs(self.runtime.request.call_args.args[1],self.point)

    def test_map_mission_stop_shows_the_approach_and_escape_cancels(self):
        reply = self.map_key()
        self.point.notice = "Passaggio di missione"
        self.point.reason = "Continua a piedi fino al dialogo."
        self.point.radius = 540
        self.tick(reply)
        self.assertEqual(self.ui.page.title,self.point.notice)
        self.assertIn("Tappa intermedia",self.ui.page.message)
        self.assertIn(self.point.label,self.ui.page.message)
        self.assertIn(self.point.reason,self.ui.page.message)
        self.assertNotIn("porta",self.ui.page.message)
        self.assertEqual(self.ui.controls.index,0)
        self.press("Escape")
        self.tick()
        self.assertIsNone(self.ui.page)
        self.runtime.request.assert_called_once_with("travel")

    def test_map_direct_jump_with_warning_waits_for_explicit_confirmation(self):
        reply = self.map_key()
        self.point.notice = "Verifica il percorso"
        self.point.reason = "Potresti saltare un dialogo."
        self.tick(reply)
        self.assertEqual(self.ui.page.title,self.point.notice)
        self.assertIn("Salto diretto",self.ui.page.message)
        self.assertIn(self.point.reason,self.ui.page.message)
        self.assertNotIn("Tappa",self.ui.page.message)
        self.assertEqual(self.ui.page.buttons,("Annulla","Teletrasportami"))
        self.assertEqual(self.ui.controls.index,0)
        self.press("Two")
        self.tick()
        self.runtime.request.assert_called_once_with("travel")
        self.confirm()
        self.tick()
        self.runtime.request.assert_called_with("jump",self.point)

    def test_escape_from_preview_does_not_jump(self):
        self.preview()
        self.press("Escape")
        self.tick()
        self.runtime.request.assert_called_once_with("travel")
        self.assertIsNone(self.ui.target)

    def test_escape_supersedes_confirmation_before_the_next_tick(self):
        self.preview()
        self.confirm()
        self.press("Escape")
        self.tick()
        self.runtime.request.assert_called_once_with("travel")
        self.assertIsNone(self.ui.target)

    def test_default_button_does_not_jump(self):
        self.preview()
        self.press("Enter")
        self.tick()
        self.runtime.request.assert_called_once_with("travel")

    def test_numeric_shortcut_highlights_destination_without_confirming_it(self):
        self.preview()
        self.press("Two")
        self.tick()
        self.assertEqual(self.ui.controls.index, 1)
        self.runtime.request.assert_called_once_with("travel")
        self.press("Enter")
        self.tick()
        self.runtime.request.assert_called_with("jump", self.point)

    def test_changed_marker_before_results_dismisses_preview(self):
        reply = self.map_key()
        self.map.capture.return_value = "uscita"
        self.tick(reply)
        self.assertIsNone(self.ui.page)
        self.map.match.assert_not_called()
        self.assertIsNone(self.ui.target)

    def test_changed_marker_after_confirmation_blocks_jump(self):
        self.preview()
        self.confirm()
        self.map.capture.return_value = None
        self.tick()
        self.runtime.request.assert_called_once_with("travel")
        self.assertIsNone(self.ui.target)

    def test_expired_preview_blocks_jump(self):
        self.preview()
        # Keep the viewport active so this tests the target age, not loss of focus.
        self.runtime.drain.return_value = ()
        for _ in range(16):
            self.now += 1.
            self.draw()
        self.assertTrue(self.ui.controls.opened)
        self.confirm()
        self.tick()
        self.runtime.request.assert_called_once_with("travel")

    def test_rejected_destination_only_offers_close(self):
        reply = self.map_key()
        self.point.allowed = False
        self.tick(reply)
        self.assertEqual(self.ui.page.buttons, ("Chiudi",))
        self.press("Enter")
        self.tick()
        self.assertIsNone(self.ui.page)
        self.assertFalse(self.ui.controls.opened)
        self.assertIsNone(self.ui.target)
        self.runtime.request.assert_called_once_with("travel")

    def test_close_clears_destination_and_allows_next_t(self):
        self.preview()
        self.press("F8")
        self.tick()
        self.assertIsNone(self.ui.target)
        self.assertIsNone(self.ui.destination)
        self.assertIsNone(self.ui.page)
        self.fire("HandleMapInputKey", self.movie, ukey="T", uevent=0)
        self.assertEqual(self.runtime.request.call_args_list, [call("travel")] * 2)

    def test_closed_panel_passes_through_enter_and_does_not_repeat_last_action(self):
        self.preview()
        self.press("Escape")
        self.tick()
        self.assertIsNone(self.press("Enter"))
        self.tick()
        self.menu.select.assert_not_called()
        self.runtime.request.assert_called_once_with("travel")

    def test_death_only_wraps_the_outer_call_and_never_blocks_native_drop(self):
        calls = {phase:handler for (name,phase,_,handler),_ in self.driver.watch.call_args_list
                 if name=="WillowGame.WillowPawn:DropLootOnDeath"}
        pre,post = (calls[self.phase.PRE],calls[self.phase.POST_UNCONDITIONAL])
        self.runtime.finish_drops.return_value = (1,3,3,0)
        pawn,nested = object(),object()
        for fn,obj in [(pre,pawn),(pre,nested),(post,nested),(post,pawn)]:
            self.assertIsNone(fn(obj,None))
        self.runtime.prepare_drops.assert_called_once_with(pawn,self.ui._pc,self.sdk)
        self.runtime.finish_drops.assert_called_once_with(pawn,self.ui._pc,self.sdk)
        self.ui.log.info.assert_called_with("BL2 Mod | Bottino nemici | Comune | Risorse normali 1 | Aggiunte confermate 3/3")
        self.ui.log.info.reset_mock()
        self.runtime.finish_drops.return_value = (1,7,7,1)
        for _ in range(2):
            pre(pawn,None)
            post(pawn,None)
        self.ui.log.info.assert_called_once_with("BL2 Mod | Bottino nemici | Élite o Badass | Risorse normali 1 | Aggiunte confermate 7/7")

    def test_finalizer_off_game_thread_only_stops_workers(self):
        with patch.object(self.ui.events,"is_owner",return_value=False):
            with self.assertRaises(RuntimeError):
                self.ui.shutdown()
            self.assertFalse(self.ui.stopped)
            self.ui.shutdown(exiting=True)
            self.runtime.close.assert_called_once_with(timeout=1.)
            self.driver.forget.assert_not_called()
            self.driver.release.assert_not_called()
            self.assertTrue(self.ui.stopped)

    def test_failure_to_restore_one_mod_does_not_leave_others_running(self):
        self.ui.fifth_damage.update = Mock(side_effect=ValueError("private"))
        self.ui.rank50.update = Mock()
        self.ui.revive.update = Mock()
        self.ui.voice.update = Mock()
        self.ui.shutdown()
        self.ui.rank50.update.assert_called_once_with(self.ui._pc,self.sdk,False)
        self.ui.revive.update.assert_called_once_with(self.sdk,False)
        self.ui.voice.update.assert_called_once_with(self.ui._pc,False)
        self.assertNotIn("private", str(self.log.warning.call_args))
        self.assertTrue(self.ui.events.closed)

    def test_shutdown_unregisters_its_callbacks_once_and_ignores_late_events(self):
        registered = list(self.ui.events.handlers)
        self.ui.shutdown()
        self.ui.shutdown()
        self.runtime.close.assert_called_once_with(timeout=1.)
        self.driver.release.assert_called_once_with("bl2")
        self.assertEqual(self.driver.forget.call_args_list,
                         [call(*hook) for hook in reversed(registered)])
        self.fire("InputKey", Key="F8", Event=0)
        self.driver.claim.call_args.args[1]("bl2 stato", 3)
        self.tick()
        self.menu.home.assert_not_called()
        self.menu.command.assert_not_called()
        self.runtime.request.assert_not_called()
