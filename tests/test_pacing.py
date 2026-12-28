"""Deterministic frame, load and anonymous peer samples without BL2 or a socket."""
from pathlib import Path
import sys
from types import SimpleNamespace as Obj
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
from ingame import runtime, server_mode
from ingame.pacing import Pacing, Window
from test_ingame_bridge import load_bridge


MS = 1_000_000


def second(pacing, fps, spikes=()):
    """One exact second. Make up time on other frames to isolate the spike rule."""
    for gap in spikes:
        pacing.observe(gap)
    frames = fps-len(spikes)
    gap, remainder = divmod(1000*MS-sum(spikes),frames)
    for i in range(frames):
        pacing.observe(gap+(i<remainder))
    return pacing.level


class PressureTests(unittest.TestCase):
    def test_cleanup_deferral_needs_three_minute_spikes_and_resets_with_session(self):
        budget = Pacing()
        budget.schedule(30.,1.)
        for at in (61.,121.):
            budget.schedule(40.,at)
        self.assertFalse(budget.avoid)
        budget.schedule(40.,181.)
        self.assertEqual(budget.avoid,241.)
        self.assertFalse(Pacing().avoid)

    def test_fps_thresholds_are_strict_and_need_two_consecutive_bad_seconds(self):
        for fps,level in ((61,0),(58,0),(57,1),(50,1),(49,2)):
            with self.subTest(fps=fps):
                p = Pacing()
                self.assertEqual(second(p,fps),0)
                self.assertEqual(second(p,60),0)
                self.assertEqual(second(p,fps),0)
                self.assertEqual(second(p,fps),level)

    def test_three_spikes_per_second_can_trigger_pressure_even_at_sixty_fps(self):
        for spikes,level in (([33*MS]*3,0),([33*MS+1]*3,1),
                             ([50*MS]*3,1),([50*MS+1]*3,2),([55*MS]*2,0)):
            with self.subTest(spikes=spikes):
                p = Pacing()
                self.assertEqual(second(p,60,spikes),0)
                self.assertEqual(second(p,60,spikes),level)

    def test_hysteresis_one_step_down_after_five_consecutive_better_seconds(self):
        p = Pacing()
        stream = [54,54,40,40]+[60]*4+[40]+[60]*10
        self.assertEqual([second(p,n) for n in stream],
                         [0,1,1,2]+[2]*4+[2]+[2]*4+[1]*5+[0])

    def test_single_stall_and_high_network_latency_do_not_set_pressure(self):
        p = Pacing()
        p.observe(1_200*MS)
        for _ in range(10):
            p.peers([(100,1020)])
            self.assertEqual(second(p,60),0)


class HistogramTests(unittest.TestCase):
    def test_percentiles_use_upper_half_millisecond_bins_and_nearest_rank(self):
        w = Window()
        for gap in [16*MS+1]*95+[33*MS]*4+[120*MS]:
            w.record(gap)
        row = w.report(100,Pacing())
        self.assertEqual((row["p95_ms"],row["p99_ms"]),(16.5,33.))
        self.assertEqual((row["over33"],row["over50"]),(1,1))
        w.record(50*MS)
        row = w.report(101,Pacing())
        self.assertEqual((row["p95_ms"],row["p99_ms"]),(33.,50.))
        self.assertEqual((row["over33"],row["over50"]),(2,1))

    def test_fixed_storage_and_saturation_at_1500ms(self):
        w = Window()
        for gap in (1,500_000,500_001,1_500*MS,4_000*MS):
            w.record(gap)
        self.assertEqual((w.hist[1],w.hist[2],w.hist[-1]),(2,1,2))
        self.assertEqual(w.report(5,Pacing())["p99_ms"],1500)
        for _ in range(10_000):
            w.record(20*MS)
        self.assertEqual((len(w.hist),sum(w.hist)),(3001,10_005))


class NetworkTests(unittest.TestCase):
    def setUp(self):
        self.p = Pacing()
        self.host = self.peer(0,255)
        self.world = Obj(GRI=Obj(),PawnList=None,NetMode=2,Game=Obj())
        self.pc = Obj(WorldInfo=self.world,PlayerReplicationInfo=self.host)

    @staticmethod
    def peer(index,ping):
        return Obj(Ping=ping,PlayerName="private",_get_address=lambda:123456700+index)

    def read(self,*peers):
        self.world.GRI.PRIArray = [self.host,*peers]
        self.world.Game.NumPlayers = len(peers)+1
        return server_mode.performance_context(self.pc,self.p)

    def test_four_anonymous_pairs_no_host_name_or_internal_addresses(self):
        row = self.read(*(self.peer(i,i*5) for i in range(1,5)))
        self.assertEqual(row,dict(players=5,ai=0,ping_ms=80,
                                  pings=[[20,None],[40,None],[60,None],[80,None]]))
        # Different wrappers and a reordered roster must preserve the peer slots.
        row = self.read(self.peer(4,19),self.peer(1,3),self.peer(3,15),self.peer(2,14))
        self.assertEqual(row["pings"],[[12,8],[56,16],[60,0],[76,4]])
        self.assertEqual(row["ping_ms"],76)
        self.assertNotIn("1234567",str(row))
        self.assertNotIn("private",str(row))

    def test_departure_new_peer_and_invalid_ping_never_inherit_old_delta(self):
        self.read(self.peer(1,30),self.peer(2,14))
        row = self.read(self.peer(2,13),self.peer(3,10))
        self.assertEqual(row["pings"][:2],[[40,None],[52,4]])
        row = self.read(self.peer(3,0),self.peer(2,None))
        self.assertEqual(row["pings"],[[0,None]]*4)
        self.assertNotIn("ping_ms",row)
        row = self.read(self.peer(2,33),self.peer(3,44))
        self.assertEqual(row["pings"][:2],[[176,None],[132,None]])
        self.assertEqual(self.read()["pings"],[[0,None]]*4)
        self.assertEqual(self.read(self.peer(2,10))["pings"][0],[40,None])

    def test_lost_controller_duplicate_slot_or_transition_forgets_the_previous_ping(self):
        for issue in ("lost","duplicate","travel","count"):
            with self.subTest(issue=issue):
                self.read(self.peer(1,20))
                if issue=="lost":
                    row = server_mode.performance_context(None,self.p)
                elif issue=="duplicate":
                    row = self.read(self.peer(1,18),self.peer(1,30))
                elif issue=="travel":
                    self.world.PreparingLevelNames = ["Other_P"]
                    row = self.read(self.peer(1,18))
                    self.world.PreparingLevelNames = []
                else:
                    self.world.Game.NumPlayers += 1
                    row = server_mode.performance_context(self.pc,self.p)
                self.assertNotIn("pings",row)
                self.assertNotIn("ping_ms",row)
                self.assertEqual(self.p.slots,[None]*4)
                self.assertEqual(self.read(self.peer(1,32))["pings"][0],[128,None])


class FrameIntegrationTests(unittest.TestCase):
    def setUp(self):
        module = load_bridge()
        self.clock = 0
        module.monotonic_ns = lambda:self.clock
        self.runtime = Obj()
        self.bridge = module.Bridge(self.runtime,Obj(),None,None,None)
        self.bridge._tick = lambda *_:None
        self.frames = self.bridge._frames
        self.state = Obj(role="host",hosting=True,farm_warning="")
        self.server = Obj(started=True,zone="Frost_P",last=self.state,candidate=None,problem="")
        self.bridge.server = self.server
        self.render(0)

    def render(self,ms,opened=False):
        self.clock += ms*MS
        self.frames.sample(self.server,opened)
        return self.frames.report

    def fill(self):
        for _ in range(500):
            row = self.render(20)
        return row

    def test_game_frame_propagates_pressure_and_clears_it_on_loss_of_authority(self):
        for _ in range(50):
            self.clock += 40*MS
            self.bridge._frame(None,None)
        self.assertEqual(self.runtime.pressure,2)
        self.frames.pacing.peers([(400,76)])
        self.state.hosting = False
        self.bridge._frame(None,None)
        self.assertEqual(self.runtime.pressure,0)
        self.assertIsNone(self.frames.start)
        self.assertEqual(self.frames.pacing.slots,[None]*4)
        self.assertIsNone(self.frames.report)

    def test_real_heartbeat_keeps_latest_backlog_peak_scan_and_separate_monitor_cost(self):
        self.fill()
        row = self.fill()
        self.assertEqual(row["end"],20.)
        self.server.client = Obj()
        self.runtime._scans = ((9.5,7,999.),(10.,4,75.),(19.,2,23.))
        self.runtime._cycles = ((9.5,777.),(10.,211.),(19.,190.))
        self.runtime.worker_peak = lambda since:runtime.Runtime.worker_peak(self.runtime,since)
        self.runtime.scan_metrics = lambda since:runtime.Runtime.scan_metrics(self.runtime,since)
        def get_pc():
            self.clock += 2*MS
            host = Obj(Ping=251)
            return Obj(PlayerReplicationInfo=host,WorldInfo=Obj(
                GRI=Obj(PRIArray=[host,Obj(Ping=18,PlayerName="private")]),PawnList=None))
        self.bridge._pc = get_pc
        with patch.dict(sys.modules,{"_bridge_test.server_mode":server_mode}):
            self.bridge._performance(row)
        metrics = self.server.client.metrics
        self.assertEqual((metrics["pending_groups"],metrics["scan_ms"],metrics["worker_ms"]),(2,75.,211.))
        self.assertEqual(metrics["pings"][0],[72,None])
        self.assertNotIn("private",str(metrics))
        self.assertNotIn("telemetria",metrics["sections"])
        following = self.fill()
        self.assertEqual(following["sections"]["telemetria"],2.)
        self.assertEqual(following["frame_mod_ms"],2.)

    def test_group_summary_survives_without_fighters_and_rejects_invalid_snapshots(self):
        class Stats:
            def stats(inner):
                return dict(kills=4,dens=inner.groups)
            def scan_metrics(inner,since):
                return dict(pending_groups=0)
            def worker_peak(inner,since):
                return 12.
        self.bridge.runtime = Stats()
        self.bridge._pc = lambda:None
        self.server.client = Obj()
        self.bridge.guard = Obj(snapshot=lambda:dict(errors=0))
        valid = [0,10,5,8,0,3,1,1]
        with patch.dict(sys.modules,{"_bridge_test.server_mode":server_mode}):
            for groups,expected in ((valid,valid),(tuple(valid),valid),([0]*8,[0]*8),
                                    (None,None),([0]*7,None),([0]*7+[2],None),
                                    ([False]*8,None),([-1]*8,None),([65536]*8,None)):
                self.bridge.runtime.groups = groups
                self.bridge._performance(dict(end=12.,seconds=10.))
                data = self.server.client.metrics
                self.assertEqual(data["stats"],{"kills":4})
                if expected is not None:
                    self.assertEqual(data["dens"],expected)
                    self.assertIsNot(data["dens"],groups)
                else:
                    self.assertNotIn("dens",data)

    def test_nested_calls_count_only_outer_death_and_separate_hook_cost_from_game_time(self):
        def hook(*args):
            self.clock += 2*MS
        self.runtime.prepare_drops = self.runtime.finish_drops = hook
        self.bridge._before_drop(None,None)
        self.bridge._before_drop(None,None)
        self.clock += 20*MS
        self.bridge._after_drop(None,None)
        self.bridge._after_drop(None,None)
        self.render(16)
        for _ in range(498):
            row = self.render(20)
        self.assertEqual((row["deaths"],row["peak_ms"],row["drop_ms"]),(1,40.,4.))

    def test_keep_max_pause_only_for_current_map_and_report_it_once(self):
        self.render(100)
        self.render(1500)
        self.assertEqual(self.frames.pacing.pause,1500*MS)
        self.render(2400)
        self.render(1800)
        row = self.fill()
        self.assertEqual((row["pause_ms"],row["peak_ms"],row["slow"]),(2400,20,0))
        self.assertEqual(self.fill()["pause_ms"],0)
        self.render(1800)
        self.server.zone = "Other_P"
        self.render(4000)
        self.assertEqual(self.fill()["pause_ms"],0)

    def test_menu_role_transition_and_loading_discard_partial_history(self):
        for reason in ("menu","role","loading"):
            with self.subTest(reason=reason):
                self.render(2100)
                self.frames.pacing.peers([(125,240)])
                self.frames.window.section("monitor",7*MS)
                if reason=="menu":
                    self.render(5000,True)
                elif reason=="role":
                    self.state.role = "solo"
                else:
                    self.state.farm_warning = "Caricamento della mappa."
                    self.render(5000)
                    self.state.farm_warning = ""
                self.render(0)
                self.assertEqual(self.frames.pacing.slots,[None]*4)
                row = self.fill()
                self.assertNotIn("monitor",row["sections"])
                self.assertEqual((row["pause_ms"],row["over33"]),(0,0))

    def test_window_maxima_are_distinct_from_slowest_frame_and_reset_next_window(self):
        f = self.frames
        f.window.deaths = 4
        f.window.pending = 3
        f.section(self.clock-7*MS,"raccolta")
        f.section(self.clock-2*MS,"raccolta")
        f.drop(self.clock-5*MS)
        self.render(40)
        f.section(self.clock-3*MS,"monitor")
        self.render(60)
        for _ in range(495):
            row = self.render(20)
        self.assertEqual(row["sections"],dict(raccolta=7.,monitor=3.,bottino=5.))
        self.assertEqual((row["section"],row["section_ms"]),("monitor",3.))
        self.assertEqual((row["p95_ms"],row["p99_ms"],row["over33"],row["over50"]),(20,20,2,1))
        self.assertEqual((row["deaths"],row["pending_loot"]),(4,3))
        row = self.fill()
        self.assertEqual(row["sections"],dict(bottino=0.))
        self.assertEqual((row["deaths"],row["pending_loot"],row["over33"],row["over50"]),(0,0,0,0))
