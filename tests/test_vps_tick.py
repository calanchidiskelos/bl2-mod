"""Exercise both game clocks without launching or attaching to BL2."""
import os
from pathlib import Path
import runpy
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace as Record
import unittest
from unittest.mock import Mock, patch

from test_ingame_bridge import load_bridge


def player():
    return Record(Class=Record(Name="WillowPlayerController"),bDeleteMe=False,
                  IsLocalPlayerController=lambda:True,IsPrimaryPlayer=lambda:True,
                  WorldInfo=Record(_get_address=lambda:77,RealTimeSeconds=0.))


class StartupTests(unittest.TestCase):
    def test_archive_uses_first_safe_callback_once(self):
        app = Path(__file__).resolve().parents[1]/"app"
        with patch.object(sys,"path",[str(app),*sys.path]):
            import game_install as service
            files = service._own()
        with TemporaryDirectory() as folder:
            entry = Path(folder)/"__main__.py"
            entry.write_bytes(files[service._START])
            (entry.parent/"bl2_mod.zip").write_bytes(files[service._BUNDLE])
            for first in ("PlayerTick","PostRender"):
                sdk = Mock()
                sdk.hooks.add_hook.return_value = False  # queued during early startup
                with (self.subTest(first=first),patch.dict(os.environ,BL2_MOD_VPS="1"),
                      patch.dict(sys.modules,{"unrealsdk":sdk}),patch("atexit.register")):
                    launch = runpy.run_path(str(entry))["_bl2_mod"]
                    events = {name.split(":")[-1]:fn
                              for (name,phase,ident,fn),_ in sdk.hooks.add_hook.call_args_list}
                    self.assertEqual(set(events),{"PlayerTick","PostRender"})
                    launch.api.start = Mock()
                    invalid = player()
                    invalid.IsLocalPlayerController = lambda:False
                    events["PlayerTick"](invalid,None,None,None)
                    self.assertFalse(launch.attempted)
                    with patch("bl2_mod.driver.hybrid"):
                        for event in (first,"PlayerTick","PostRender"):
                            events[event](player(),None,None,None)
                    launch.api.start.assert_called_once()
                    self.assertIs(launch.instance,launch.api.start.return_value)
                    self.assertEqual(sdk.hooks.remove_hook.call_count,2)


class Worker:
    calls = 0

    def pump_drops(self,pc,sdk,level):
        self.calls += 1
        return 0,""


class TickTests(unittest.TestCase):
    def setUp(self):
        self.module = load_bridge()
        self.now = 10.
        self.module.monotonic = lambda:self.now
        self.module.monotonic_ns = lambda:round(self.now*1e9)
        self.pc = player()
        self.server = Record(started=True,zone="Grass_P",candidate=None,problem="",
                             last=Record(role="solo",hosting=True,farm_warning=""),
                             client=Record(metrics=None))
        self.worker = Worker()

    def bridge(self,vps=True):
        with patch.dict(os.environ,BL2_MOD_VPS="1" if vps else "0"):
            bridge = self.module.Bridge(self.worker,Record(),Mock(),None,Mock())
        bridge.server = self.server
        bridge._tick = Mock()
        bridge._performance = Mock()
        return bridge

    def tick(self,bridge,delta=.02):
        self.now += delta
        self.pc.WorldInfo.RealTimeSeconds += delta
        bridge._player_tick(self.pc,None)

    def test_no_render_and_multiple_controllers_one_turn_per_world_tick(self):
        bridge = self.bridge()
        deleting = player()
        deleting.bDeleteMe = True
        for bad in (None,Record(),deleting):
            bridge._player_tick(bad,None)
        guest = player()
        guest.IsLocalPlayerController = lambda:False
        secondary = player()
        secondary.IsPrimaryPlayer = lambda:False
        for _ in range(501):
            bridge._player_tick(guest,None)
            bridge._player_tick(secondary,None)
            self.tick(bridge,.018)
            self.now += .002
            bridge._player_tick(self.pc,None)
        self.assertEqual(bridge._tick.call_count,501)
        self.assertEqual(self.worker.calls,501)
        bridge._performance.assert_called_once()
        report = bridge._performance.call_args.args[0]
        self.assertEqual((report["clock"],report["fps"],report["peak_ms"]),("tick",50.,20.))
        self.assertIn("50,0 tick/s",bridge.menu.host_frames)
        self.assertNotIn("FPS",bridge.menu.host_frames)

    def test_real_canvas_draws_even_while_tick_drives_services(self):
        bridge = self.bridge()
        bridge.controls.show(1)
        bridge.page = Record()
        bridge._pointer = Mock()
        args = Record(Canvas=Record(SizeX=800,SizeY=600))
        for _ in range(3):
            self.tick(bridge)
            bridge._frame(None,args)
            bridge._frame(None,args)
        self.assertEqual(bridge.panel.draw.call_count,6)
        self.assertEqual(self.worker.calls,3)
        self.now += .26
        bridge._frame(None,args)
        self.assertEqual(self.worker.calls,4)
        self.assertEqual(bridge._frames.clock,"render")

    def test_monitor_falls_back_after_silence_and_resumes_render_cleanly(self):
        bridge = self.bridge(False)
        bridge._frame(None,None)
        bridge._frames.observe_ai = True
        self.server.client.metrics = {"fps":60.}
        self.tick(bridge,.24)
        self.assertEqual(self.worker.calls,1)
        self.tick(bridge)
        self.assertEqual(bridge._frames.clock,"tick")
        self.assertTrue(bridge._frames.observe_ai)
        self.assertIsNone(self.server.client.metrics)
        self.tick(bridge)
        self.assertEqual(self.worker.calls,3)
        self.now += .008
        bridge._frame(None,None)
        self.assertEqual(self.worker.calls,3)
        self.tick(bridge)
        bridge._frame(None,None)
        self.assertEqual(self.worker.calls,4)
        self.assertIsNone(bridge._frames.clock)
        self.assertEqual(bridge._frames.frames,0)

    def test_unmonitored_or_not_started_keeps_ordinary_poll_only(self):
        bridge = self.bridge(False)
        self.server.started = False
        self.tick(bridge,1.)
        bridge.server = None
        self.tick(bridge,1.)
        self.assertEqual(bridge._tick.call_count,2)
        self.assertEqual(self.worker.calls,0)

    def test_nested_callbacks_never_advance_the_queue_twice(self):
        bridge = self.bridge()
        bridge._tick.side_effect = lambda *_:self.tick(bridge)
        self.tick(bridge)
        self.assertEqual(self.worker.calls,1)

    def test_missing_postrender_is_optional_only_in_explicit_vps_mode(self):
        for vps in (False,True):
            with self.subTest(vps=vps),patch.dict(os.environ,BL2_MOD_VPS="1" if vps else "0"):
                driver = Mock()
                driver.watch.side_effect = lambda name,*args:not name.endswith(":PostRender")
                driver.claim.return_value = True
                bridge = self.module.Bridge(Mock(),Mock(),Mock(),self.module.Events(driver),Mock())
                if vps:
                    bridge.start(monitor=False)
                    self.assertTrue(any(args[0].endswith(":PlayerTick") for args,_ in driver.watch.call_args_list))
                else:
                    with self.assertRaisesRegex(RuntimeError,"PostRender"):
                        bridge.start(monitor=False)

    def test_monitor_owns_scene_only_on_the_game_thread(self):
        runtime = Mock()
        runtime.drain.return_value = ()
        runtime.service_gate.return_value = None
        driver = Mock()
        driver.watch.return_value = driver.claim.return_value = True
        sdk = Mock()
        bridge = self.module.Bridge(runtime,Record(visible=False,state=None),sdk,
                                    self.module.Events(driver),Mock())
        self.server.scene = Mock()
        self.server.client.close = Mock()
        self.server.tick = Mock(side_effect=RuntimeError())
        monitor = Record(connect=Mock(return_value=self.server))
        with patch.dict(sys.modules,{"_bridge_test.server_mode":monitor}):
            bridge.start()
        self.assertIs(self.server.scene.weak,sdk.weak)
        bridge._restore(True)
        self.server.scene.restore.assert_not_called()
        bridge._restore(False)
        self.server.scene.restore.assert_called_once()
        bridge._tick(self.pc,None)
        self.assertIsNone(bridge.server)
        self.assertEqual(self.server.scene.restore.call_count,2)
