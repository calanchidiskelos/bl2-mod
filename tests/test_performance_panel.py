"""Read-only dashboard with synthetic reports, no BL2 or host history."""
from dataclasses import replace
from datetime import timedelta
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"app"))
import performance_panel as panel
import server_performance as perf


def record(**changes):
    row = dict(time="01/01/2027 00:00:04", zone="Ice_P", peak_time="23:59:59",
               fps=59.9, peak_ms=44., slow=0, mod_ms=14., drop_ms=20., ping_ms=200,
               frame_mod_ms=2.04, frame_drop_ms=10.03, section="raccolta", section_ms=1.5,
               ai_spawns=35, ai_spawn_peak=10, ai_spawn_slow=2, reason="Esempio.")
    return perf._line(dict(row, **changes))


class PanelTests(unittest.TestCase):
    def test_old_log_uses_same_frame_only_and_handles_midnight(self):
        point = panel._point(record())
        self.assertEqual((point.fps, point.peak, point.p99), (59.9, 44., None))
        self.assertEqual(len(point.incidents), 1)
        line, = point.incidents
        for text in ("31/12 23:59:59", "Ice_P", "44,0 ms", "bottino 10,0 ms",
                     "raccolta 1,5 ms", "comparse IA 2"):
            self.assertIn(text, line)
        for text in ("20,0 ms", "14,0 ms", "200", "35"):
            self.assertNotIn(text, line)

    def test_pause_is_a_separate_signal_not_assigned_to_a_specific_frame(self):
        point = panel._point(record(peak_ms=21.)+" · p95 17.6 ms · p99 18.3 ms · pausa 1528.1 ms")
        self.assertEqual(point.p99, 18.3)
        pause, = point.incidents
        self.assertIn("01/01 00:00:04", pause)
        self.assertNotIn("23:59:59", pause)
        self.assertNotIn("bottino", pause)
        self.assertEqual(panel._point(record(peak_ms=33.)+" · pausa 0 ms").incidents, ())
        self.assertEqual(len(panel._point(record()+" · pausa 2000 ms").incidents), 2)

    def test_monitor_format_preserves_recurrence_pause_and_rounded_threshold(self):
        line = record(p95_ms=17, p99_ms=20, peak_ms=33., pause_ms=360000, over33=1,
                      reason="Segnali in questo intervallo · picco ricorrente ogni 60 s")
        point = panel._point(line)
        self.assertEqual(point.p99, 20)
        self.assertTrue(point.paused)
        peak, pause = point.incidents
        self.assertIn("ricorrenza ogni 60 s", peak)
        self.assertIn("360,0 s", pause)
        prev = replace(point, end=point.end-timedelta(seconds=10), paused=False)
        self.assertEqual([j for _, _, j in panel._runs([prev, point], "fps")], [False, False])

    def test_bad_lines_and_non_finite_values_do_not_break_the_chart(self):
        for line in ("", "interrupted", record().replace("Ice_P", "other\nmap"),
                     record(fps=float("inf")), record(peak_ms=float("nan")),
                     record(time="invalid"), record(peak_ms=19000)):
            self.assertIsNone(panel._point(line))

    def test_chart_disconnects_missing_values_map_changes_and_gaps(self):
        p = panel._point(record()+" · p99 19 ms")
        points = [replace(p, end=p.end+timedelta(seconds=i), zone=z, p99=v)
                  for i, z, v in ((0,"A",18.), (10,"A",20.), (20,"A",None),
                                  (30,"A",22.), (40,"B",15.), (70,"B",17.))]
        self.assertEqual([join for _, _, join in panel._runs(points, "p99")],
                         [False, True, False, False, False])
        self.assertEqual([join for _, _, join in panel._runs(points, "fps")],
                         [False, True, True, True, False, False])

    def test_both_charts_draw_empty_single_and_full_histories(self):
        p = panel._point(record()+" · p99 19 ms")
        points = [replace(p, end=p.end+timedelta(seconds=10*i)) for i in range(60)]
        for frames in (True, False):
            widget = Mock(px=round, frames=frames, points=())
            widget.winfo_width.return_value = 410
            widget.winfo_height.return_value = 180
            panel._Plot.draw(widget)
            widget.create_line.assert_not_called()
            widget.points = points[:1]
            panel._Plot.draw(widget)
            self.assertEqual(widget.create_oval.call_count, 2 if frames else 1)
            widget.points = points
            panel._Plot.draw(widget)
            self.assertGreater(widget.create_line.call_count, 59)

    def test_anonymous_slots_do_not_shift_when_ping_or_first_delta_is_missing(self):
        missing = ("—", "—")
        self.assertEqual(list(panel._guest_rows(None)), [missing]*4)
        slots = [[100, None], [0, 0], [80, 0], [120, 8], [220, 50]]
        self.assertEqual(list(panel._guest_rows(slots)),
                         [("100 ms","—"), missing, ("80 ms","0 ms"), ("120 ms","8 ms")])

    def test_closed_panel_only_caches_latest_hundred_even_on_repeat_polls(self):
        ui = panel.Panel(None)
        rows = tuple(map(str, range(110)))
        with patch.object(panel, "_point", side_effect=AssertionError):
            ui.update({}, {}, rows, "")
            self.assertEqual(ui.latest[2], rows[-100:])

    def test_rotating_history_reuses_points_and_never_repaints_an_unchanged_series(self):
        ui = panel.Panel(None)
        ui.rows = ui.incidents = ()
        ui.parsed = {}
        ui.tabs = [None, None, {"text":"Scatti  ·  1"}]
        ui.plots = [Mock(), Mock()]
        ui.history, ui.scatti = Mock(), Mock()
        ui.history.yview.return_value = ui.scatti.yview.return_value = (0, .7)
        first, second = record(), record(peak_ms=22.)
        with patch.object(panel, "_point", wraps=panel._point) as read:
            ui._history((first, second))
            ui._history((first, second))
            self.assertEqual(read.call_count, 2)
            ui._history((second, record(peak_ms=35.)))
            self.assertEqual(read.call_count, 3)
            self.assertNotIn(first, ui.parsed)
            for plot in ui.plots:
                self.assertEqual(plot.draw.call_count, 2)
                self.assertEqual([p.peak for p in plot.points], [22., 35.])
