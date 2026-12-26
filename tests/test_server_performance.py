"""Synthetic host telemetry and temporary monitor files only."""
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"app"))
import server_performance as perf


class PerformanceTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.enterContext(patch.dict(os.environ,LOCALAPPDATA=str(root)))
        self.folder = perf.server_link._root(True)
        self.clock = self.enterContext(patch.object(perf.time,"monotonic",return_value=100.))
        self.monitor = perf.Monitor()
        self.load = self.enterContext(patch.object(self.monitor.meter,"sample",
            return_value=dict(cpu=12.,game_cpu=101.,free_mb=8000)))
        self.sample = dict(zone="Ice_P",end=100.,peak_at=98.,seconds=10.,fps=59.5,
            peak_ms=109.,slow=1,mod_ms=9.,drop_ms=.7,worker_ms=12.,players=2,ai=13,ping_ms=168)

    def test_one_anonymous_record_per_window_and_session(self):
        self.clock.return_value = 95
        self.load.return_value = dict(cpu=93.,game_cpu=199.,free_mb=800)
        self.monitor.poll(11,None)
        self.clock.return_value = 101
        self.load.return_value = dict(cpu=10.,game_cpu=90.,free_mb=2100)
        data = dict(self.sample,token="not-for-the-log",message="private")
        for _ in range(2):
            load,row,history,status = self.monitor.poll(11,data)
            self.assertEqual(len(history),1)
            self.assertEqual(load["cpu"],10)
            self.assertEqual(row["cpu"],93)
            self.assertEqual(row["free_mb"],800)
            self.assertIn("ping",row["reason"])
            self.assertIn("controlli",row["reason"])
            self.assertIn("CPU",row["reason"])
        self.assertEqual(perf.Monitor().history,history)
        self.assertNotIn("private",history[0])
        self.assertNotIn("not-for-the-log",history[0])
        self.assertEqual(self.monitor.poll(None,None)[1],{})
        self.assertEqual(self.monitor.poll(12,None)[1],{})

    def test_actual_worst_frame_accepts_only_known_controls_and_valid_durations(self):
        data = dict(self.sample,frame_mod_ms=3.,frame_drop_ms=.4,section="raccolta",section_ms=2.)
        self.assertIn("raccolta 2.0 ms",self.monitor.poll(11,data)[2][-1])
        for change in (dict(section="secret"),dict(section_ms=9),dict(section_ms=True),
                       dict(frame_mod_ms=float("nan"))):
            row = perf._validated(dict(data,**change),100.)
            self.assertNotIn("section",row)
            self.assertNotIn("section_ms",row)

    def test_invalid_stale_or_incomplete_samples(self):
        for change in (dict(zone="bad\nname"),dict(peak_at=10),dict(fps=float("nan")),
                       dict(end=101),dict(end=78),dict(seconds=0),dict(slow=True)):
            self.assertFalse(self.monitor.poll(11,dict(self.sample,**change))[1])
        self.assertFalse(self.monitor.history)
        self.monitor.poll(11,self.sample)
        self.clock.return_value += 21
        self.assertFalse(self.monitor.poll(11,self.sample)[1])
        self.assertEqual(len(self.monitor.history),1)

    def test_refuse_foreign_log_and_keep_live_values(self):
        target = self.folder/perf._LOG
        target.write_bytes(b"other")
        _,report,_,status = self.monitor.poll(11,self.sample)
        self.assertIn("non disponibile",status)
        self.assertEqual(target.read_bytes(),b"other")
        self.assertEqual(report["zone"],"Ice_P")

    def test_rotation_only_replaces_owned_history(self):
        perf._append("first")
        with patch.object(perf,"_LIMIT",len(perf._HEADER)+8):
            perf._append("second")
            self.assertEqual(list(perf.Monitor().history),["first","second"])
            perf._append("third")
            self.assertEqual(list(perf.Monitor().history),["second","third"])
