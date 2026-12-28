"""Synthetic PostRender times. No SDK, game windows, monitor files or network."""
from dataclasses import replace
from types import SimpleNamespace
import unittest

from test_ingame_bridge import load_bridge
from test_ingame_menu import Reply, ui
from test_ingame_panel import Canvas, load_panel


class HostFrameTests(unittest.TestCase):
    def setUp(self):
        module = load_bridge()
        self.ns = 0
        module.monotonic_ns = lambda: self.ns
        self.requests = []
        def request(*args):
            self.requests.append(args)
            return True
        runtime = SimpleNamespace(request=request)
        self.menu = ui.Menu(runtime)
        self.bridge = module.Bridge(runtime,self.menu,None,None,None)
        self.bridge._tick = lambda *_: None
        self.reply = Reply("status",True,"",role="host",hosting=True,notes=("Bottino","Raduno"))
        self.server = SimpleNamespace(started=True,last=self.reply,zone="First_P",candidate=None,problem="")
        self.bridge.server = self.server

    def render(self,ms=0):
        self.ns += ms*1_000_000
        self.bridge._frame(None,None)
        return self.menu.host_frames

    def measure(self):
        self.render()
        for _ in range(500):
            note = self.render(20)
        self.assertIn("50,0 FPS medi",note)
        self.assertIn("0 fotogrammi oltre 100 ms",note)
        self.assertIn("Durata massima 20 ms",note)
        return note

    def test_strict_threshold_includes_the_final_interval_and_resets_counters(self):
        self.render()
        for _ in range(98):
            pending = self.render(100)
        self.assertNotIn("FPS",pending)
        note = self.render(200)
        self.assertIn("9,9 FPS medi",note)
        self.assertIn("1 fotogramma oltre 100 ms",note)
        self.assertIn("Durata massima 200 ms",note)
        self.assertEqual(self.render(),note)
        self.measure()
        self.assertFalse(self.requests)

    def test_only_service_time_counts_and_calls_are_summed_within_each_frame(self):
        self.render()
        frames = self.bridge._frames
        for _ in range(100):
            self.ns += 2_000_000
            frames.serviced(self.ns - 2_000_000)
            self.ns += 3_000_000
            frames.serviced(self.ns - 3_000_000)
            self.render(45)
        for _ in range(100):
            note = self.render(50)
        self.assertIn("20,0 FPS medi",note)
        self.assertIn("Media 2,5 ms · Picco 5,0 ms",note)
        frames.serviced(self.ns - 12_000_000)
        frames.sample(self.server,True)
        self.assertIn("Media 0,0 ms · Picco 0,0 ms", self.measure())

    def test_single_window_separates_native_drop_time_and_finds_time_of_slowest_frame(self):
        self.render()
        frames = self.bridge._frames
        frames.drop(self.ns - 2_000_000)
        self.ns += 80_000_000  # time inside BL2, outside both hooks
        frames.drop(self.ns - 3_000_000)
        frames.serviced(self.ns - 1_000_000)
        self.render(120)
        for _ in range(490):
            self.render(20)
        self.assertEqual(frames.report["slow"],1)
        self.assertEqual(frames.report["drop_ms"],5)
        self.assertEqual(frames.report["mod_ms"],1)
        self.assertEqual(frames.report["peak_at"],.2)
        self.assertEqual(frames.report["peak_ms"],200)
        self.render(20)
        self.assertIsNone(frames.report)

    def test_ai_spawns_distinguish_busiest_and_slowest_frame_and_reset(self):
        frames = self.bridge._frames
        frames.observe_ai = True
        self.bridge._ai_spawn(None,None)
        self.render()
        for _ in range(8):
            self.bridge._ai_spawn(None,None)
        self.render(50)
        for _ in range(2):
            self.bridge._ai_spawn(None,None)
        self.render(150)
        for _ in range(490):
            self.render(20)
        self.assertEqual([frames.report[k] for k in ("ai_spawns","ai_spawn_peak","ai_spawn_slow")],
                         [10,8,2])
        self.measure()
        # The last frame in measure starts the next interval.
        self.assertEqual(frames.ai_total,0)

    def test_ai_counts_absent_without_spawn_hook(self):
        self.measure()
        self.assertNotIn("ai_spawns",self.bridge._frames.report)

    def test_worst_frame_does_not_inherit_work_from_an_unrelated_peak(self):
        self.render()
        frames = self.bridge._frames
        frames.serviced(self.ns-18_000_000)
        frames.drop(self.ns-9_000_000)
        frames.section(self.ns-14_000_000,"monitor")
        self.render(50)
        frames.serviced(self.ns-5_000_000)
        frames.drop(self.ns-1_000_000)
        frames.section(self.ns-4_000_000,"raccolta")
        frames.section(self.ns-1_000_000,"dialoghi")
        self.render(150)
        for _ in range(490):
            self.render(20)
        row = frames.report
        self.assertEqual((row["mod_ms"],row["drop_ms"]),(18,9))
        self.assertEqual((row["frame_mod_ms"],row["frame_drop_ms"]),(5,1))
        self.assertEqual((row["section"],row["section_ms"]),("raccolta",4))

    def test_status_tip_and_final_report_page_are_local_and_read_only(self):
        note = self.measure()
        self.menu.home()
        self.menu.refresh(self.reply)
        self.menu.select(4)
        status = self.menu.select(1)
        self.assertEqual(status.buttons[1],"Resoconto delle mod")
        self.assertEqual(status.tips[1],note)
        panel = load_panel().Panel()
        for width,height in ((1280,720),(1600,900)):
            canvas = Canvas(width,height)
            panel.draw(canvas,status,1,None)
            rendered = " ".join(call.text for call in canvas.calls if call.text)
            self.assertIn(note.replace("·","/"),rendered)
        first = self.menu.select(1)
        self.assertIn("1/3",first.message)
        self.assertIn("Bottino",first.message)
        for _ in range(2):
            page = self.menu.select(self.menu.page.buttons.index("Successiva"))
        self.assertEqual(page.title,"Resoconto delle mod")
        self.assertIn("3/3",page.message)
        self.assertIn(note,page.message)
        self.assertNotIn(self.server.zone,page.message)
        self.assertNotIn("Successiva",page.buttons)
        self.assertEqual(self.menu.back().title,"Stato delle mod")
        self.assertEqual(self.reply.notes,("Bottino","Raduno"))
        self.assertEqual(self.menu.select(2).message,"Nessun evento.")
        self.assertEqual(self.requests,[("status",None)])

    def test_open_panel_holds_last_sample_and_discards_partial_interval(self):
        note = self.measure()
        for _ in range(9):
            self.render(1000)
        for _ in range(24):
            self.ns += 500_000_000
            self.assertEqual(self.bridge._frames.sample(self.server,True),note)
        for _ in range(10):
            self.assertEqual(self.render(1000),note)
        self.assertIn("10 fotogrammi oltre 100 ms",self.render(1000))

    def test_level_change_loading_and_long_gap_discard_completed_and_partial_windows(self):
        self.measure()
        self.server.zone = "Second_P"
        self.assertNotIn("FPS",self.render(10))
        self.measure()
        self.assertNotIn("FPS",self.render(1500))
        self.measure()
        self.server.candidate = "Third_P"
        self.assertEqual(self.render(20),"")
        self.server.candidate = None
        self.assertNotIn("FPS",self.render(20))
        self.server.last = replace(self.reply,farm_warning="Caricamento della mappa.")
        self.assertEqual(self.render(20),"")

    def test_only_a_monitored_host_can_sample_or_view_diagnostics(self):
        for reply in (None,replace(self.reply,role="guest"),replace(self.reply,role="waiting"),
                      replace(self.reply,hosting=False)):
            self.server.last = reply
            self.assertEqual(self.render(20),"")
        self.server.last = replace(self.reply,role="solo")
        self.measure()
        self.server.last = self.reply
        self.assertNotIn("FPS",self.render(20))
        self.measure()
        self.menu.state = replace(self.reply,role="guest")
        self.assertFalse(self.menu._status().tips)
        self.assertIn("1/2",self.menu._notes().message)
        self.bridge.server = None
        self.assertEqual(self.render(20),"")

    def test_missing_monitor_fields_are_harmless(self):
        self.measure()
        self.bridge.server = SimpleNamespace(started=True)
        self.assertEqual(self.render(20),"")
        self.bridge.server = self.server
        self.assertNotIn("FPS",self.render(20))

    def test_rollback_sampling_needs_a_fresh_verified_observation(self):
        self.measure()
        self.server.problem = "Ripristino del bottino incompleto."
        self.assertEqual(self.render(20),"")
        self.server.last = replace(self.reply,role="waiting",hosting=False)
        self.server.observer_role = "host"
        self.measure()
        self.server.observer_role = ""
        self.assertEqual(self.render(20),"")
        self.server.zone = "Next_P"
        self.server.observer_role = "solo"
        self.measure()
        self.assertEqual(self.bridge._frames.report["zone"],"Next_P")
        self.assertFalse(self.requests)


if __name__ == "__main__":
    unittest.main()
