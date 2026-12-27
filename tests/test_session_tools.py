"""Host services against synthetic actors only."""
from pathlib import Path
import sys
from types import SimpleNamespace as Obj
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"app"))
import den_scale
from ingame import session_tools as st
from ingame.runtime import Runtime


def weak(value):
    return lambda:value


def party():
    world = Obj(NetMode=2,Game=object())
    def spawn(i,team):
        pri = Obj(Team=Obj(TeamIndex=team),WorldInfo=world,bIsSpectator=False,bOnlySpectator=False,
                  bBot=False,bDeleteMe=False,bFromPreviousLevel=False,bIsInactive=False,
                  bSaveGameLoaded=True,bIsSaving=False,bGFxMenuOpen=False,InjuredState=0,InjuredDeadState=0,
                  PlayerName="private",Ping=14)
        pri.Owner = Obj(WorldInfo=world,bDeleteMe=False,PlayerReplicationInfo=pri,_get_address=lambda:i,
                        bCinematicMode=False,bReturningToMenu=False,Pawn=Obj(WorldInfo=world,bDeleteMe=False),
                        Class=Obj(Name="WillowPlayerController"))
        return pri
    return world,spawn(1,2),spawn(2,0),spawn(3,0)


class CounterTests(unittest.TestCase):
    def setUp(self):
        self.world,self.host,self.a,self.b = party()
        self.c = st.Counters(weak)

    def test_count_only_host_confirmed_hostiles_once_for_the_killer(self):
        v = Obj(Class=Obj(Name="WillowAIPawn"),WorldInfo=self.world,IsEnemy=lambda p:p is self.a.Owner.Pawn,
                _get_address=lambda:27)
        for killer in (self.b.Owner,self.a.Owner,self.a.Owner):
            self.c.killed(self.world.Game,Obj(Killer=killer,KilledPawn=v))
        self.assertEqual(self.c.totals,{"kills":1})
        self.assertIn("Kills 1",self.c.lines(self.a.Owner)[0])
        self.assertIn("Kills 0",self.c.lines(self.b.Owner)[0])
        self.assertNotIn("private",str(self.c.totals))

    def test_stats_never_cross_controllers_even_if_address_is_reused(self):
        self.c.teleport(self.a.Owner,False)
        self.c.teleport(self.b.Owner,True)
        self.c.pickup(self.a.Owner)
        self.c.credit("second_wind",self.b.Owner)
        self.assertIn("Pickups 1",self.c.lines(self.a.Owner)[0])
        self.assertIn("1 failed",self.c.lines(self.a.Owner)[1])
        self.assertIn("Second winds 1",self.c.lines(self.b.Owner)[2])
        _,_,new,_ = party()
        self.assertIn("0 failed",self.c.lines(new.Owner)[1])
        new.bDeleteMe = True
        self.assertIn("unavailable",self.c.lines(new.Owner)[0])
        self.assertEqual(self.c.totals["travel_ok"],1)

    def test_private_information_only_for_the_requested_owner(self):
        rt = Obj(counters=self.c,_containers=Mock(),_collect_for=object(),rank50=False,
                 service_paused=lambda k:False,_core=Obj(gate_active=True,farm_active=True),_party_session=True,_exit_key=True,
                 commands_only=True,voice_muted=True)
        self.c.credit("revive",self.a.Owner)
        def info(action):
            return Runtime._guest_info(rt,self.host.Owner,self.b.Owner,action)
        self.assertIn("Revived 0",info("stats")[-1])
        self.assertEqual(info("ping"),"Your ping: 56 ms")
        self.b.Ping = True
        self.assertEqual(info("ping"),"Ping unavailable.")
        self.assertTrue(all(len(row)<=50 for row in info("mods")))
        rt.service_paused = lambda k:k=="teleport"
        self.assertIn("TP PAUSED",info("mods")[0])
        info("ammo")
        rt._containers.ammo_lines.assert_called_once_with(self.host.Owner,self.b.Owner,rt._collect_for)
        self.assertEqual(info("who"),())

    def test_only_active_guests_contribute_to_optional_pacing(self):
        members = (self.host,self.a,self.b)
        def playing():
            return st.active_guests(self.host,self.world,members)
        self.assertEqual(playing(),2)
        self.a.bGFxMenuOpen = True
        self.assertEqual(playing(),1)
        self.b.Team = None
        self.assertEqual(playing(),0)
        self.b.Team = Obj(TeamIndex=0)
        self.b.Owner.Pawn = None
        self.assertEqual(playing(),0)
        self.host.Team.TeamIndex = 0
        self.assertIsNone(playing())

    def test_pacing_delays_extra_slots_without_changing_budget(self):
        for fixed,count,available in ((True,1,False),(True,4,True),(False,1,True),(True,None,True)):
            mod = den_scale.DenScale(fixed=fixed)
            mod._records = {1:Obj(active_since=1.,waiting_since=1.,group=Obj(index=1))}
            mod._scale = 2
            mod.set_party(count)
            with patch.object(den_scale,"monotonic",return_value=2.2):
                self.assertEqual(mod._choose() is not None,available)
            self.assertEqual(mod._scale,2)
            mod._reset()
            self.assertIsNone(mod._playing)


class GuardTests(unittest.TestCase):
    def setUp(self):
        self.guard = st.ServiceGuard(Mock())
        self.clock = self.enterContext(patch.object(st,"monotonic",return_value=10.))
        self.fail = Mock(side_effect=ValueError("private"))

    def test_one_module_pauses_and_recovers_without_replaying_the_bad_request(self):
        cleanup = Mock(return_value=True)
        self.guard.call("travel",self.fail,restore=cleanup)
        cleanup.assert_called_once()
        task = Mock(return_value="ok")
        self.guard.call("travel",task)
        task.assert_not_called()
        self.assertEqual(self.guard.call("loot",task),"ok")
        snap = self.guard.snapshot()
        self.assertEqual(snap["faults"],{"travel":1})
        self.assertEqual(set(snap["costs"]),{"travel","loot"})
        self.assertEqual(self.guard.snapshot()["costs"],{})
        self.clock.return_value += 2.
        self.assertEqual(self.guard.call("travel",task),"ok")
        self.assertEqual(self.fail.call_count,1)
        self.assertEqual(self.guard.snapshot()["recoveries"],1)
        self.assertNotIn("private",str(self.guard.log.mock_calls))

    def test_uncertain_restore_locks_only_affected_module(self):
        self.guard.call("travel",self.fail,restore=lambda:False)
        self.clock.return_value += 600.
        self.guard.call("travel",self.fail)
        self.assertEqual(self.fail.call_count,1)
        self.assertEqual(self.guard.snapshot()["faults"],{"travel":4})

    def test_backoff_and_final_lock(self):
        for t in (10.,11.,12.,19.,20.,200.):
            self.clock.return_value = t
            self.guard.call("loot",self.fail)
        self.assertEqual(self.fail.call_count,3)
        self.assertEqual(self.guard.snapshot()["faults"],{"loot":3})
