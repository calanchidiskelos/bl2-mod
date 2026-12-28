"""Synthetic PDH readings. No Windows counters, processes or GUI required."""
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock,patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"app"))
import server_gpu as gpu
import server_performance as perf


class CounterTests(unittest.TestCase):
    def test_busiest_3d_engine_belongs_to_the_exact_game_pid(self):
        name = "pid_32_luid_0x00000000_0x0000B65F_phys_0_eng_0_engtype_3D"
        rows = [(name,0,17.15),(name+"#1",1,19.82),(name,2,95.),
                (name.replace("pid_32","pid_320"),0,100.),
                (name.replace("3D","Copy"),0,100.),(None,0,60.)]
        self.assertEqual(gpu._busiest(rows,32),19.8)
        self.assertIsNone(gpu._busiest(rows,3))

    def test_measured_zero_differs_from_invalid_or_missing_counter(self):
        name = "pid_15_engtype_3D"
        self.assertEqual(gpu._busiest([(name,0,0.)],15),0.)
        self.assertIsNone(gpu._busiest([(name,0,n) for n in (-1.,101.,float("nan"))],15))

    def test_no_wait_in_monitor_and_no_query_if_provider_missing(self):
        with patch.object(gpu,"Thread") as thread,patch.object(gpu,"_Query",side_effect=OSError) as query:
            meter = gpu.GpuMeter((15,11))
            query.assert_not_called()
            thread.return_value.start.assert_called_once()
            meter._run()
            self.assertEqual(meter.samples,())

    def test_query_closes_on_unavailable_counter_and_transient_failure(self):
        q = object.__new__(gpu._Query)
        q.open,q.add,q.close = Mock(return_value=0),Mock(return_value=1),Mock()
        q.collect = Mock(side_effect=[0,1,0])
        q.read = Mock(return_value=0.)
        stop = Mock()
        stop.wait.side_effect = [False,False,True]
        samples = []
        q.run(11,stop,samples.append)
        q.collect.assert_not_called()
        q.close.assert_called_once()
        q.add.return_value = 0
        q.run(11,stop,samples.append)
        self.assertEqual(q.close.call_count,2)
        self.assertEqual(samples,[None,0.])


class MonitorTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(perf.server_link,"_root",side_effect=FileNotFoundError))
        self.enterContext(patch.object(perf,"_append"))
        self.enterContext(patch.object(perf.time,"monotonic",return_value=100.))
        self.start = self.enterContext(patch.object(gpu,"Thread"))
        self.mon = perf.Monitor()
        self.mon.meter = Mock(process_key=(33,100001))
        self.mon.meter.sample.side_effect = lambda pid: dict(cpu=23.,game_cpu=78.,free_mb=4096)
        self.mon.poll(33,None)
        self.sample = dict(zone="Ice_P",end=99.,peak_at=98.,seconds=10.,fps=60.,
                           peak_ms=20.,slow=0,mod_ms=3.,drop_ms=0.,gpu=99.9)

    def test_current_and_interval_values_are_distinct_and_local(self):
        self.mon.gpu.samples = ((88.9,95.),(89.,12.5),(92.,None),(98.,0.),(99.5,30.))
        load,row,history,_ = self.mon.poll(33,self.sample)
        self.assertEqual(load["gpu"],30.)
        self.assertEqual(row["gpu"],12.5)
        self.assertIn("GPU 3D BL2 max 12.5%",history[-1])
        self.start.assert_called_once()

    def test_late_samples_expire_and_missing_local_readings_ignore_remote_values(self):
        self.mon.gpu.samples = ((85.,74.),)
        load,row,history,_ = self.mon.poll(33,self.sample)
        self.assertIsNone(load.get("gpu"))
        self.assertIsNone(row["gpu"])
        self.assertEqual(load["cpu"],23.)
        self.assertNotIn("GPU",history[-1])

    def test_pid_reuse_and_stop_end_the_old_query(self):
        old = self.mon.gpu
        old.samples = ((99.,77.),)
        self.mon.meter.process_key = (33,200002)
        self.assertIsNone(self.mon.poll(33,self.sample)[1]["gpu"])
        self.assertTrue(old.stop.is_set())
        new = self.mon.gpu
        self.assertFalse(new.stop.is_set())
        self.mon.poll(None,None)
        self.assertTrue(new.stop.is_set())
        self.assertIsNone(self.mon.gpu)
