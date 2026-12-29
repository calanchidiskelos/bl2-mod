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
        observer = Mock()
        self.c = st.Counters(weak,on_kill=observer)
        v = Obj(Class=Obj(Name="WillowAIPawn"),WorldInfo=self.world,IsEnemy=lambda p:p is self.a.Owner.Pawn,
                _get_address=lambda:27)
        for killer in (self.b.Owner,self.a.Owner,self.a.Owner):
            self.c.killed(self.world.Game,Obj(Killer=killer,KilledPawn=v))
        self.assertEqual(self.c.totals,{"kills":1,"kills_unknown":1})
        observer.assert_called_once_with(self.a.Owner)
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
        normal = info("mods")
        self.assertTrue(all(len(row)<=50 for row in normal))
        rt.rank50 = True
        self.assertEqual(info("mods"),normal)
        self.assertNotRegex(" ".join(normal).lower(),r"rank|grado|50%|100%")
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


class CombatTests(unittest.TestCase):
    def setUp(self):
        self.clock = self.enterContext(patch.object(st,"monotonic",return_value=10.))
        world,self.host,self.a,self.b = party()
        self.world = world
        world.Game = Obj(NumPlayers=3,TravelCountdownTime=0)
        world.GRI = Obj(PRIArray=[self.host,self.a,self.b])
        world.PreparingLevelNames = ()
        world._get_address = lambda:7
        for i,player in enumerate(world.GRI.PRIArray,1):
            player._get_address = lambda i=i:i+10
            pc = player.Owner
            pc.IsPaused = lambda:False
            pc.bIsInHolding = False
            pawn = pc.Pawn
            pawn.Controller = pc
            pawn.PlayerReplicationInfo = player
            pawn.Class = Obj(Name="WillowPlayerPawn")
            pawn.GetHealth = lambda:90.
            pawn.InjuredState = False
            pawn._get_address = lambda i=i:i+20
            pawn.Location = Obj(X=i*100.,Y=100.,Z=-10.)
        self.sample = st.CombatSample()
        self.pc = Mock(return_value=self.host.Owner)

    def take(self,time):
        self.clock.return_value = time
        self.sample.sample(self.pc)
        return self.sample.current()

    def test_no_host_no_menus_no_objects_and_only_one_read_a_second(self):
        self.a.bGFxMenuOpen = True
        self.assertEqual(self.take(10.),(10.,(1,21,7),3,((300.,100.,-10.,False),)))
        self.assertEqual(self.take(10.9)[0],10.)
        self.pc.assert_called_once()
        self.b.Owner.Pawn.InjuredState = True
        self.assertEqual(self.take(11.)[3],())
        self.clock.return_value = 15.
        self.assertIsNone(self.sample.current())

    def test_loss_of_health_and_kill_have_bounded_duration(self):
        self.take(10.)
        self.sample.killed(self.b.Owner)
        self.a.Owner.Pawn.GetHealth = lambda:75.
        self.assertTrue(all(row[-1] for row in self.take(11.)[3]))
        self.assertTrue(all(row[-1] for row in self.take(14.)[3]))
        self.assertFalse(any(row[-1] for row in self.take(15.)[3]))
        self.sample.killed(self.a.Owner)
        self.a.Owner.Pawn._get_address = lambda:50
        self.assertFalse(self.take(16.)[3][0][-1])

    def test_verified_shield_loss_distinct_from_changed_capacity_and_missing_samples(self):
        self.a.Owner.Pawn.ShieldResourcePool = Obj(CurrentValue=100.,MaxValue=100.)
        self.take(10.)
        self.a.Owner.Pawn.ShieldResourcePool = Obj(CurrentValue=50.,MaxValue=50.)
        self.assertFalse(self.take(11.)[3][0][-1])
        self.a.Owner.Pawn.ShieldResourcePool = None
        self.assertFalse(self.take(12.)[3][0][-1])
        pool = self.a.Owner.Pawn.ShieldResourcePool = Obj(CurrentValue=40.,MaxValue=50.)
        self.assertFalse(self.take(13.)[3][0][-1])
        pool.CurrentValue = 15.
        self.assertTrue(self.take(14.)[3][0][-1])

    def test_loading_stale_roster_and_unverified_host_clear_previous_sample(self):
        self.assertIsNotNone(self.take(10.))
        for when,field,key,value in ((11.,self.world,"PreparingLevelNames",["Map"]),
                                     (12.,self.world.Game,"NumPlayers",4),
                                     (13.,self.host.Team,"TeamIndex",0),
                                     (14.,self.world.Game,"TravelCountdownTime",2),
                                     (15.,self.host.Owner,"IsPaused",lambda:True)):
            with patch.object(field,key,value):
                self.assertIsNone(self.take(when))
        self.pc.side_effect = RuntimeError
        self.assertIsNone(self.take(16.))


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
