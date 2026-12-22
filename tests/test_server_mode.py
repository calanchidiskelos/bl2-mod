"""Replay a host boot using the bridge and worker boundaries, without launching BL2."""
from pathlib import Path
import sys
from types import SimpleNamespace as Obj
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"app"))
from ingame import runtime, server_mode as mode


SAVE = "a"*64
STAMP = (101,102,103,104)


class HostPresetTests(unittest.TestCase):
    def setUp(self):
        self.clock = self.enterContext(patch.object(mode, "monotonic", return_value=0.))
        self.runtime = Mock()
        self.client = Mock()
        self.client.connected.return_value = True
        self.client.expected.return_value = SAVE
        self.mode = mode.Session(self.runtime, Mock(), self.client)
        self.front = self.mode.front = Mock()
        self.front.inspect.return_value = SAVE, "Solo amici online."
        self.front.launch.return_value = "Avvio."
        self.members = [Obj(bIsSaving=False)]
        self.world = Obj(NetMode=0, PreparingLevelNames=[],
                         CommittedPersistentLevel=Obj(_path_name=lambda:"City_P.TheWorld.PersistentLevel"),
                         Game=Obj(NumPlayers=1, TravelCountdownTime=0))
        self.pc = Obj(WorldInfo=self.world, bReturningToMenu=False,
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

    def test_manual_game_shows_hint_and_never_arms_profile(self):
        self.front.inspect.return_value = "", mode.server_frontend._WAIT
        self.tick()
        self.tick(10)
        self.assertIn("Salva ed esci", self.client.publish.call_args.args[0])
        self.front.launch.assert_not_called()
        self.runtime.request.assert_not_called()
        self.front.inspect.return_value = SAVE, "Solo amici online."
        self.start()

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

    def test_all_toggles_except_robot_plus_delayed_coop_travel(self):
        self.start()
        flags = {}
        for action in ("hosting","fifth","farm","missions"):
            self.tick()
            self.runtime.request.assert_called_with(action, mode._FARM if action=="farm" else True,
                                                    server_session=STAMP)
            self.tick()
            flags[action] = True
            self.mode.reply(runtime.Reply(action,True,"",role="solo",**flags))
        self.tick()
        self.assertEqual(self.runtime.request.call_count,4)
        self.world.NetMode = 2
        self.world.Game.NumPlayers = 5
        self.members.extend([Obj(bIsSaving=False) for _ in range(4)])
        self.tick()
        self.runtime.request.assert_called_with("exit_key", True, server_session=STAMP)
        self.mode.reply(runtime.Reply("exit_key",True,"",role="host",exit_key=True,gate=True,**flags))
        self.tick()
        self.assertIn("5 giocatori",self.client.publish.call_args.args[0])
        self.mode.reply(runtime.Reply("farm",True,"",hosting=True))
        self.tick()
        self.assertEqual(self.runtime.request.call_count,5)

    def test_busy_slot_retries_without_duplicating_jobs(self):
        self.runtime.request.side_effect = [False, True]
        self.start()
        self.tick()
        self.tick()
        self.tick()
        self.assertEqual(self.runtime.request.call_count,2)
        self.assertEqual(self.mode.pending,"hosting")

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
