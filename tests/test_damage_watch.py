"""Exercise the guest-only damage observer, no game or SDK required."""
import gc
from pathlib import Path
import sys
from types import SimpleNamespace as Obj
import unittest
from unittest.mock import patch
import weakref

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"app"))
from ingame import damage_watch as dw, server_mode
import server_performance
from test_ingame_bridge import load_bridge


class Actor:
    def __init__(self,kind="",**kwargs):
        self.Class = Obj(Name=kind)
        self.bDeleteMe = False
        vars(self).update(kwargs)

    def _get_address(self):
        return id(self)


class DamageTests(unittest.TestCase):
    def setUp(self):
        self.hits = dw.DamageWindow()
        level = Actor()
        self.world = Obj(NetMode=2,CommittedPersistentLevel=level)
        self.guest = self.controller()
        self.key = id(self.guest.PlayerReplicationInfo)
        self.presence = Obj(zone=("Grass_P",id(level)),packet=(1,),slots=[self.key,None,None,None],
                            tags={self.key:7})
        self.report = dict(players=2,zone="Grass_P",pings=[[64,4],[0,0],[0,0],[0,0]])
        self.ai = self.target()
        self.args = Obj(InstigatedBy=self.guest,Damage=100.)

    def controller(self):
        c = Actor("WillowPlayerController",WorldInfo=self.world)
        c.PlayerReplicationInfo = Actor(Owner=c)
        return c

    def target(self):
        return Actor("WillowAIPawn",WorldInfo=self.world,bIsInvulnerable=False,bCanBeDamaged=True,
                     HealthPool=Obj(Data=Actor(CurrentValue=200.)),
                     ShieldArmor=Obj(Data=Actor(CurrentValue=90.)))

    def read(self):
        return self.hits.packet(self.presence,self.report)[1]

    def begin(self,target=None):
        self.assertIsNone(self.hits.begin(target or self.ai,self.args,self.presence))

    def end(self,target=None):
        self.assertIsNone(self.hits.end(target or self.ai))

    def test_split_loss_overkill_and_subunit_rounding(self):
        self.begin()
        self.ai.ShieldArmor.Data.CurrentValue = 0.
        self.ai.HealthPool.Data.CurrentValue = 197.2
        self.end()
        self.assertEqual(self.read(),[1,1,0,0,0,100,3,90,64,0])
        self.args.Damage = 1000.
        self.begin()
        self.ai.HealthPool.Data.CurrentValue = 0.
        self.end()
        self.assertEqual(self.read(),[2,2,0,0,0,1100,200,90,64,0])
        self.assertEqual(self.args.Damage,1000.)

    def test_no_shield_and_a_tiny_damage_never_count_as_flat(self):
        self.ai.ShieldArmor.Data = None
        self.begin()
        self.ai.HealthPool.Data.CurrentValue -= .01
        self.end()
        self.assertEqual(self.read(),[1,1,0,0,0,100,0,0,64,0])

    def test_only_repeated_unexplained_events_on_same_target_raise_streak(self):
        other = self.target()
        for p in (other,self.ai,other,self.ai,self.ai):
            self.begin(p)
            self.end(p)
        self.assertEqual(self.read()[-1],2)
        for field,flag in (("bCanBeDamaged",False),("bIsInvulnerable",True)):
            setattr(self.ai,field,flag)
            self.begin()
            self.end()
            setattr(self.ai,field,not flag)
        self.begin()
        self.end()
        self.assertEqual(self.read(),[8,0,2,6,0,800,0,0,64,2])
        for _ in range(2):
            self.begin()
            self.end()
        self.assertEqual(self.read()[-1],3)

    def test_ignored_non_damage_invalid_sources_and_old_zone(self):
        for amount in (False,None,0,-5,float("nan"),float("inf")):
            self.args.Damage = amount
            self.begin()
            self.end()
        self.args.Damage = 1.
        for owner in (None,self.controller(),Actor("WillowAIController")):
            self.args.InstigatedBy = owner
            self.begin()
            self.end()
        self.args.InstigatedBy = self.guest
        self.world.CommittedPersistentLevel = Actor()
        self.begin()
        self.end()
        self.assertEqual(self.read()[0],0)
        self.assertFalse(self.hits.stack)

    def test_unreadable_missing_replaced_or_destroyed_is_not_flat(self):
        self.begin()
        self.ai.ShieldArmor.Data = None
        self.end()
        self.begin()
        self.ai.HealthPool.Data = Actor(CurrentValue=120.)
        self.end()
        self.begin()
        self.ai.bDeleteMe = True
        self.end()
        self.ai = self.target()
        self.ai.HealthPool.Data = None
        self.begin()
        self.end()
        self.ai = self.target()
        self.begin()
        self.end(self.target())
        self.end()
        self.assertEqual(self.read(),[5,0,0,0,5,500,0,0,64,0])

    def test_nested_hits_never_count_a_delta_twice(self):
        self.begin()
        self.begin()
        self.ai.HealthPool.Data.CurrentValue -= 45.
        self.end()
        self.end()
        self.assertEqual(self.read(),[2,1,0,0,1,200,45,0,64,0])
        other = self.target()
        self.begin()
        self.begin(other)
        other.ShieldArmor.Data.CurrentValue = 0.
        self.end(other)
        self.ai.HealthPool.Data.CurrentValue -= 10.
        self.end()
        self.assertEqual(self.read(),[4,3,0,0,1,400,55,90,64,0])

    def test_unknown_nested_source_does_not_leak_damage(self):
        self.begin()
        self.hits.begin(self.ai,Obj(Damage=500,InstigatedBy=None),self.presence)
        self.ai.HealthPool.Data.CurrentValue -= 5.
        self.end()
        self.end()
        self.assertEqual(self.read(),[1,0,0,0,1,100,0,0,64,0])

    def test_overflow_unwinds_and_no_sdk_objects_are_retained(self):
        ref = weakref.ref(self.ai)
        for _ in range(70):
            self.begin()
        self.assertLessEqual(len(self.hits.stack),16)
        for _ in range(70):
            self.end()
        self.assertFalse(self.hits.stack)
        self.assertFalse(self.hits.overflow)
        self.begin()
        del self.ai
        gc.collect()
        self.assertIsNone(ref())

    def test_seats_rejoins_stale_heartbeat_and_no_identifiers(self):
        self.begin()
        self.end()
        self.assertEqual(self.hits.packet(self.presence,self.report),
                         [1,[1,0,0,1,0,100,0,0,64,1],None,None,None])
        self.presence.tags[self.key] += 1
        self.assertEqual(self.read()[0],0)
        self.begin()
        self.end()
        self.assertEqual(self.read()[0],1)
        self.assertIsNone(self.hits.packet(self.presence,dict(self.report,players=3)))
        self.assertIsNone(self.hits.packet(self.presence,dict(self.report,zone="Other_P")))
        self.presence.packet = None
        self.assertIsNone(self.hits.packet(self.presence,self.report))

    def test_four_guests_independent_counts_same_pawn(self):
        guests = [self.guest]+[self.controller() for _ in range(3)]
        self.presence.slots = [id(x.PlayerReplicationInfo) for x in guests]
        self.presence.tags = dict(zip(self.presence.slots,range(1,5)))
        self.report.update(players=5,pings=[[i*4,0] for i in range(4)])
        for i,c in enumerate(guests):
            self.args.InstigatedBy = c
            for _ in range(i):
                self.begin()
                self.end()
        rows = self.hits.packet(self.presence,self.report)[1:]
        self.assertEqual([(r[0],r[8],r[9]) for r in rows],[(0,0,0),(1,4,1),(2,8,2),(3,12,3)])

    def test_bridge_to_monitor_with_real_seat_mapping_and_unavailable_hook(self):
        mod = load_bridge()
        host = self.controller()
        self.world.CommittedPersistentLevel._path_name = lambda:"Grass_P.TheWorld:PersistentLevel"
        self.world.PreparingLevelNames = []
        self.world.GRI = Obj(PRIArray=[self.guest.PlayerReplicationInfo,host.PlayerReplicationInfo])
        self.world.PawnList = None
        self.world.Game = Obj(NumPlayers=2)
        self.guest.PlayerReplicationInfo.Ping = 17
        self.presence.slots = [None,None,self.key,None]
        runtime = Obj(worker_peak=lambda since:0,scan_metrics=lambda since:{})
        ui = mod.Bridge(runtime,None,None,None,None)
        ui._pc = lambda:host
        ui.server = Obj(presence=self.presence,client=Obj())
        ui.damage_available = True
        ui._frames.start = 1
        ui._frames.hits = self.hits
        for _ in range(3):
            ui._before_damage(self.ai,self.args)
            ui._after_damage(self.ai,self.args)
        ui._frames.completed_hits = self.hits
        ui._frames.start = None
        sample = dict(zone="Grass_P",end=11,seconds=10,peak_at=10,fps=60,peak_ms=20,
                      slow=0,mod_ms=0,drop_ms=0)
        with patch.dict(sys.modules,{"_bridge_test.server_mode":server_mode}):
            ui._performance(sample.copy())
            clean = server_performance._validated(ui.server.client.metrics,11)
            self.assertEqual(clean["hits"]["rows"][2]["ping"],68)
            self.assertEqual(clean["hits"]["rows"][2]["streak"],3)
            self.assertIsNone(clean["hits"]["rows"][0])
            self.world.GRI.PRIArray[0] = self.controller().PlayerReplicationInfo
            ui._performance(sample.copy())
            self.assertNotIn("hits",ui.server.client.metrics)
            ui.damage_available = False
            ui._performance(sample.copy())
            self.assertEqual(ui.server.client.metrics["hits"],[0,None,None,None,None])

    def test_completed_window_detaches_on_report_pause_and_travel(self):
        mod = load_bridge()
        frames = mod._HostFrames()
        mod.monotonic_ns = lambda:now
        server = Obj(started=True,last=Obj(hosting=True,farm_warning="",role="host"),
                     candidate=None,problem="",zone="Grass_P")
        now = 1
        frames.sample(server,False)
        self.hits = frames.hits
        self.begin()
        self.end()
        for i in range(10):
            now += 10**9
            frames.sample(server,False)
        self.assertIs(self.hits,frames.completed_hits)
        self.assertIsNot(self.hits,frames.hits)
        self.assertEqual(frames.hits.packet(self.presence,self.report)[1][0],0)
        frames.sample(server,True)
        self.assertIsNone(frames.completed_hits)
        server.zone = "Next_P"
        now += 20_000_000
        frames.sample(server,False)
        self.assertIsNone(frames.report)
        self.assertIsNot(frames.hits,self.hits)
