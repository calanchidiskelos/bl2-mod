"""Synthetic in-game requests. No game, SDK, files, windows or keyboard input."""
from dataclasses import FrozenInstanceError, replace
import os
from pathlib import Path
import sys
from threading import Event, get_ident
from time import monotonic, sleep
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"app"))
from ingame import runtime as rt


class Core:
    def __init__(self):
        self.farm_active = self.gate_active = self.missions_active = self.single_active = False
        self.mission_status = SimpleNamespace(last="",note="")
        self.single = SimpleNamespace(stop=self.cancel)
        self.travel = Mock()
        self.changes = []
        self.threads = set()
        self.tick = Event()
        self.stopped = Event()
        self.notes = {}

    @property
    def active(self):
        return self.farm_active or self.gate_active or self.missions_active

    def report(self,message="",travel=None):
        self.threads.add(get_ident())
        return rt.engine.Report(self.notes,"",message=message,travel=travel)

    def farm(self,data,choice):
        self.changes.append(("farm",choice))
        self.farm_active = choice is not None
        return self.report("Bottino")

    def gate(self,data,enable):
        self.changes.append(("gate",enable))
        self.gate_active = enable
        return self.report("Gruppo")

    def jump(self,data,point):
        self.changes.append(("jump",point))
        return self.report("Posizione",self.travel.inspect(data))

    def choose_one(self,data,quest):
        self.changes.append(("choose",quest))
        self.missions_active = self.single_active = True
        return self.report("Missione")

    def set_missions(self,data,enable):
        self.changes.append(("missions",enable))
        self.missions_active = enable
        return self.report("Dialogo")

    def cancel(self):
        self.missions_active = self.single_active = False
        return "Annullata"

    def poll(self,data):
        self.tick.set()
        return self.report()

    def stop(self):
        self.farm_active = self.gate_active = False
        self.cancel()
        self.stopped.set()
        return self.report()


class RuntimeTest(unittest.TestCase):
    def setUp(self):
        self.game = dict(status="running",pid=os.getpid(),folder="fixture",build="9218157")
        self.probe = Mock(return_value=self.game)
        def fake(module,method,result=None):
            return self.enterContext(patch.object(module,method,return_value=result))
        self.info = fake(rt.bl2_sdk,"session_info",("solo","Gaige"))
        self.menu = fake(rt.bl2_sdk,"menu")
        self.robot = fake(rt.live,"inspect",(rt.deathtrap.State(rt.deathtrap.DEFAULT,"ok","a"),"",True))
        self.disk = fake(rt.deathtrap,"inspect_game")
        self.apply = fake(rt.live,"apply_robot")
        self.ghost = fake(rt.live,"ghost_for_escape")
        self.narrow = fake(rt.live,"narrow_for_escape")
        self.preview = fake(rt.party_exit,"inspect",("Uscita",object()))
        self.travel = fake(rt.party_exit,"attempt","Viaggio")
        self.assist = fake(rt.party_exit,"attempt_key","Uscita assistita")
        self.core = Core()
        self.app = rt.Runtime(self.probe,core=self.core)
        self.addCleanup(self.app.close,2)
        self.received = []

    def wait(self,action):
        until = monotonic()+2
        while monotonic()<until:
            self.received.extend(self.app.drain())
            for i,reply in enumerate(self.received):
                if reply.action==action:
                    return self.received.pop(i)
            sleep(.002)
        self.fail(f"Nessuna risposta {action!r} in {self.received!r}")

    def send(self,action,value=None):
        self.assertTrue(self.app.request(action,value))
        return self.wait(action)

    def host(self):
        self.info.return_value = ("host","Axton")

    def test_idle_until_requested_and_replies_are_frozen(self):
        self.probe.assert_not_called()
        self.assertEqual(self.app.drain(),())
        self.info.return_value = ("waiting","")
        self.core.notes["loot"] = "Pronto"
        result = self.send("status")
        self.core.notes.clear()
        self.assertEqual(result.notes,("Pronto",))
        self.assertEqual(result.role,"waiting")
        self.assertFalse(result.farm or result.missions or result.gate or result.exit_key)
        self.assertEqual(self.core.changes,[])
        self.robot.assert_not_called()
        with self.assertRaises(FrozenInstanceError):
            result.farm = True
        self.assertTrue(self.app.close(timeout=2))
        self.assertTrue(self.app.close(timeout=0))
        self.assertFalse(self.app.request("farm",rt.engine.FarmSettings()))

    def test_only_local_build_and_typed_requests(self):
        for action,value in (("inject",None),("farm",True),("missions",1),("gate",None),
                             ("jump",None),("robot",{}),("back","x"),("choose","quest"),
                             ("confirm_exit",2),("status",1),("stop_escape",None)):
            self.assertFalse(self.app.request(action,value))
        self.probe.assert_not_called()
        for fields in ({"pid":os.getpid()+1},{"build":"stale"},{"folder":""},{"status":"installed"}):
            self.probe.return_value = {**self.game,**fields}
            self.assertFalse(self.send("farm",rt.engine.FarmSettings()).ok)
        self.info.assert_not_called()
        self.assertEqual(self.core.changes,[])

    def test_guest_after_status_cannot_activate_any_mod(self):
        self.assertEqual(self.send("status").character,"Gaige")
        self.info.return_value = ("guest","Maya")
        for action,value in (("farm",rt.engine.FarmSettings()),("gate",True),("robot",None),
                             ("missions",True),("back",None),("ghost",None),("narrow",None),
                             ("exit",None),("exit_key",True)):
            result = self.send(action,value)
            self.assertFalse(result.ok)
            self.assertEqual(result.role,"guest")
        self.assertEqual(self.core.changes,[])
        for guard in (self.ghost,self.narrow,self.apply,self.preview):
            guard.assert_not_called()

    def test_farm_and_gate_delegate_to_one_worker_and_stop(self):
        values = rt.engine.FarmSettings(2,3,True,False,True)
        self.assertTrue(self.send("farm",values).farm)
        self.assertTrue(self.core.tick.wait(2))
        self.assertFalse(self.send("gate",True).ok)
        self.host()
        self.assertTrue(self.send("gate",True).gate)
        self.assertFalse(self.send("gate",False).gate)
        self.assertFalse(self.send("farm").farm)
        self.assertEqual(self.core.changes,[("farm",values),("gate",True),("gate",False),("farm",None)])
        self.assertTrue(self.send("stop").ok)
        self.assertTrue(self.core.stopped.is_set())
        self.assertEqual(len(self.core.threads),1)
        self.assertNotIn(get_ident(),self.core.threads)

    def test_tuning_reset_and_verified_rollback_on_close(self):
        choice = rt.deathtrap.Tuning(100,50,12)
        default = rt.deathtrap.DEFAULT
        def apply(folder,value,digest):
            state = rt.deathtrap.State(value,"ok",digest+"x")
            self.robot.return_value = (state,"",True)
            return state
        self.apply.side_effect = apply
        self.assertEqual(self.send("robot",choice).robot,choice)
        self.apply.assert_called_once_with("fixture",choice,"a")
        self.assertEqual(self.send("robot").robot,default)
        self.apply.assert_called_with("fixture",default,"ax")
        self.send("robot",choice)
        self.assertTrue(self.app.close(timeout=2))
        self.apply.assert_called_with("fixture",default,"axxx")
        self.assertTrue(self.core.stopped.is_set())

    def test_unknown_robot_or_new_session_prevents_write(self):
        self.robot.return_value = rt.deathtrap.State(None,"Non disponibile"),"",False
        self.assertFalse(self.send("robot",rt.deathtrap.Tuning(2,2,10)).ok)
        self.apply.assert_not_called()
        self.robot.return_value = rt.deathtrap.State(rt.deathtrap.DEFAULT,"ok","old"),"",True
        self.apply.return_value = rt.deathtrap.State(rt.deathtrap.Tuning(2,2,10),"ok","new")
        self.send("robot",self.apply.return_value.tuning)
        self.probe.return_value = {**self.game,"pid":os.getpid()+1}
        self.assertFalse(self.send("stop").ok)
        self.assertEqual(self.apply.call_count,1)

    def test_travel_selection_and_return_only_use_verified_points(self):
        point = rt.teleport.Point("k",(1,2,3),"Uscita","Porta",42,True,"ok",(1,2,4))
        other = replace(point,key="b",allowed=False)
        self.core.travel.inspect.return_value = rt.teleport.View("Punti",(0,0,0),(point,other),True)
        self.assertFalse(self.send("jump",point).ok)
        self.send("travel")
        self.assertFalse(self.send("jump",replace(point)).ok)
        self.send("travel")
        self.assertFalse(self.send("jump",other).ok)
        stored = self.send("travel").travel.points[0]
        self.assertTrue(self.send("jump",stored).ok)
        self.assertTrue(self.send("back").ok)
        self.assertEqual(self.core.changes,[("jump",point),("jump",None)])

    def test_mission_must_be_offered_and_selected_then_can_cancel(self):
        quest = rt.bl2_sdk.Quest("a","A","B",10,False,42,True)
        unavailable = replace(quest,key="b",dialog=False)
        self.menu.return_value = rt.bl2_sdk.Menu((quest,unavailable),"Offerte")
        self.assertFalse(self.send("choose",quest).ok)
        self.send("quests")
        self.assertFalse(self.send("choose",unavailable).ok)
        stored = self.send("quests").quests.quests[0]
        self.assertTrue(self.send("choose",stored).single)
        self.assertFalse(self.send("missions",False).single)
        self.assertTrue(self.send("missions",True).missions)
        self.assertFalse(self.send("missions",False).missions)
        self.assertEqual(self.core.changes,[("choose",quest),("missions",True),("missions",False)])

    def test_ghost_keeps_monitoring_on_same_thread_and_allows_stop(self):
        def flight(folder,stop,pid,on_active):
            self.core.tick.clear()
            on_active()
            while not stop.wait(.025):
                pass
        self.ghost.side_effect = flight
        self.send("farm",rt.engine.FarmSettings())
        self.assertEqual(self.send("ghost").escape,"ghost")
        self.assertFalse(self.app.request("back"))
        self.assertTrue(self.core.tick.wait(2.5))
        self.assertEqual(self.send("stop_escape").escape,"")
        self.assertTrue(self.send("status").farm)
        self.assertEqual(len(self.core.threads),1)

    def test_narrow_can_be_interrupted_by_global_stop(self):
        def narrow(folder,stop,pid):
            stop.wait(10)
        self.narrow.side_effect = narrow
        self.assertEqual(self.send("narrow").escape,"narrow")
        self.assertTrue(self.send("stop").ok)
        self.assertTrue(self.core.stopped.is_set())
        self.assertFalse(self.app.request("stop_escape"))

    def test_close_cancels_pending_work_and_does_not_block_sdk(self):
        started = Event()
        release = Event()
        def delayed():
            started.set()
            release.wait(2)
            return self.game
        self.probe.side_effect = delayed
        self.assertTrue(self.app.request("farm",rt.engine.FarmSettings()))
        self.assertTrue(started.wait(1))
        self.assertFalse(self.app.request("status"))
        self.assertFalse(self.app.close(timeout=0))
        release.set()
        self.assertTrue(self.app.close(timeout=2))
        self.assertEqual(self.core.changes,[])
        self.assertTrue(self.core.stopped.is_set())

    def test_exit_confirmation_is_one_time_fresh_and_bound_to_the_same_group(self):
        self.host()
        token = self.send("exit").ticket
        self.assertTrue(token)
        self.travel.assert_not_called()
        self.preview.return_value = "Altra uscita",object()
        self.assertFalse(self.send("confirm_exit",token).ok)
        self.travel.assert_not_called()
        token = self.send("exit").ticket
        with patch.object(rt,"_EXIT_TIME",-1):
            self.assertFalse(self.send("confirm_exit",token).ok)
        self.travel.assert_not_called()
        token = self.send("exit").ticket
        self.assertTrue(self.send("confirm_exit",token).ok)
        self.assertFalse(self.send("confirm_exit",token).ok)
        self.travel.assert_called_once()

    def test_e_requires_separate_opt_in_and_verified_host(self):
        self.host()
        self.assertFalse(self.app.request("assist_exit"))
        self.assertTrue(self.send("exit_key",True).exit_key)
        before = monotonic()
        self.assertTrue(self.send("assist_exit").ok)
        self.assist.assert_called_once()
        data,_,when = self.assist.call_args.args
        self.assertEqual(data["role"],"host")
        self.assertGreaterEqual(when,before)
        self.info.return_value = ("guest","Maya")
        self.assertFalse(self.send("status").exit_key)
        self.assertFalse(self.app.request("assist_exit"))
        self.assertFalse(self.send("exit_key",True).ok)
        self.assist.assert_called_once()

    def test_failed_probe_revokes_exit_ticket_and_key_opt_in(self):
        self.host()
        self.send("exit_key",True)
        ticket = self.send("exit").ticket
        self.probe.side_effect = OSError("private path")
        status = self.send("status")
        self.assertEqual(status.role,"waiting")
        self.assertFalse(status.ok or status.exit_key)
        self.assertNotIn("private",status.message)
        self.probe.side_effect = None
        self.assertFalse(self.app.request("assist_exit"))
        self.assertFalse(self.send("confirm_exit",ticket).ok)
        self.travel.assert_not_called()

    def test_closed_quest_and_unavailable_arrival_never_trigger_game_actions(self):
        self.menu.return_value = rt.bl2_sdk.Menu()
        self.assertEqual(self.send("quests").quests.quests,())
        self.core.travel.inspect.return_value = rt.teleport.View("Nessuna destinazione")
        self.assertEqual(self.send("travel").travel.points,())
        self.assertEqual(self.core.changes,[])

    def test_failed_monitor_stops_core_without_leaking_exceptions(self):
        self.core.poll = Mock(side_effect=RuntimeError("private path"))
        self.send("farm",rt.engine.FarmSettings())
        failure = self.wait("tick")
        self.assertFalse(failure.ok or failure.farm)
        self.assertNotIn("private",failure.message)
        self.assertTrue(self.core.stopped.is_set())
