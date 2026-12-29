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
    def dashboard(self):
        class Widget(dict):
            def __init__(self, parent, **kw):
                super().__init__(**kw)

            configure = dict.update
            pack = grid = place = place_forget = lift = rowconfigure = columnconfigure = Mock()

        for name in ("Frame", "Label", "Button"):
            self.enterContext(patch.object(panel.tk, name, Widget))
        self.enterContext(patch.object(panel, "_Plot"))
        self.enterContext(patch.object(panel, "ScrolledText"))
        ui = panel.Panel(None)
        ui.scale, ui.window = 1, Mock()
        ui._layout()
        ui._history = Mock()
        self.assertEqual([tab["text"] for tab in ui.tabs], ["Andamento", "Rete e mod", "Scatti", "Registro",
                                                          "Partita", "Nemici e bottino", "Sessione", "Gruppi ×2",
                                                          "Danni"])
        return ui

    def test_damage_tab_compares_ingress_and_actual_losses_for_each_anonymous_guest(self):
        ui = self.dashboard()
        ui.tabs[8]["command"]()
        self.assertEqual(ui.tabs[8]["bg"], panel.GOLD)
        row = dict(events=8, applied=2, protected=1, flat=4, unknown=1, raw=2147483647,
                   shield=105429, hp=560, ping=76, streak=3, name="secret")
        report = dict(hits=dict(active=True, rows=[None, row, dict(row, ping=0, streak=2), None]))
        ui.update({}, report, (), "")
        self.assertEqual({k:w["text"] for k,w in ui.hit_rows[1].items()},
                         dict(events="8", applied="2", protected="1", flat="4", unknown="1",
                              raw="2.147.483.647", shield="105.429", hp="560", ping="76 ms", streak="3"))
        self.assertTrue(all(w["text"]=="—" for i in (0, 3) for w in ui.hit_rows[i].values()))
        self.assertEqual(ui.hit_rows[2]["ping"]["text"], "—")
        self.assertEqual(ui.hit_rows[1]["streak"]["fg"], panel.GOLD)
        self.assertEqual(ui.hit_rows[2]["streak"]["fg"], panel.TEXT)
        self.assertIn("Ospite 2 ", ui.hit_notice["text"])
        self.assertEqual(ui.hit_notice["fg"], panel.GOLD)
        with patch.object(ui, "_render_hits", side_effect=AssertionError):
            ui.update({}, dict(report, session=dict(label="Online")), (), "")

    def test_extended_damage_details_keep_seats_anonymous_and_clear_for_old_or_stale_reports(self):
        ui = self.dashboard()
        row = dict(events=5, flat=1, streak=1, friendly=2, zero=7, late=2, family=6, damage=2)
        def show(item):
            ui.update({}, dict(hits=dict(active=True, rows=[None,item,None,None])), (), "")
        show(row)
        self.assertEqual({k:w["text"] for k,w in ui.hit_details[1].items()},
                         dict(friendly="2", zero="7", late="2", family="Lanciarazzi", damage="Esplosione"))
        self.assertTrue(all(w["text"]=="—" for i in (0,2,3) for w in ui.hit_details[i].values()))
        self.assertEqual(ui.hit_notice["fg"], panel.BLUE)
        self.assertIn("collegamento con il colpo resta incerto", ui.hit_notice["text"])
        show(dict(row, streak=3, flat=3, events=7, family=5, damage=10))
        self.assertEqual(ui.hit_notice["fg"], panel.GOLD)
        self.assertIn("non dimostra una desincronizzazione", ui.hit_notice["text"])
        self.assertEqual(ui.hit_details[1]["family"]["text"], "Fucile di precisione")
        self.assertEqual(ui.hit_details[1]["damage"]["text"], "Amp")
        for item in (dict(events=1, flat=1, streak=1, family="private", damage=-1),
                     dict(events=8, flat=4, streak=4), None):
            show(item)
            self.assertTrue(all(w["text"]=="—" for row in ui.hit_details for w in row.values()))

    def test_extended_damage_with_only_zero_events_is_not_idle_or_an_alert(self):
        ui = self.dashboard()
        row = dict(events=0, flat=0, streak=0, friendly=0, zero=100000, late=0, family=0, damage=0)
        ui.update({}, dict(hits=dict(active=True,rows=[None,None,None,row])), (), "")
        self.assertEqual(ui.hit_rows[3]["events"]["text"], "0")
        self.assertEqual({k:w["text"] for k,w in ui.hit_details[3].items()},
                         dict(friendly="0", zero="100000", late="0", family="—", damage="—"))
        self.assertIn("solo eventi con danno zero", ui.hit_notice["text"])
        self.assertEqual(ui.hit_notice["fg"], panel.BLUE)

    def test_damage_threshold_requires_a_run_and_does_not_treat_ping_or_protection_as_desync(self):
        ui = self.dashboard()
        row = dict(events=10, protected=5, applied=1, flat=4, unknown=0, ping=1020, streak=2)
        for item, color, message in (
                (dict(row, streak=3), panel.GOLD, "Ospiti 1, 4"),
                (row, panel.DIM, "Nessuna serie"),
                (dict(row, unknown=1, applied=0), panel.BLUE, "Misura parziale")):
            ui.update({}, dict(hits=dict(active=True, rows=[item,None,None,item])), (), "")
            self.assertEqual(ui.hit_notice["fg"], color)
            self.assertIn(message, ui.hit_notice["text"])
            self.assertEqual(ui.hit_rows[0]["streak"]["fg"], panel.GOLD if item["streak"]>=3 else panel.TEXT)

    def test_damage_tab_separates_cumulative_muzzle_samples_from_interval_damage(self):
        ui = self.dashboard()
        ui.update({},dict(muzzle=[13,1]),(),"")
        self.assertEqual(ui.muzzle_notice["text"],"Origine spari dall’avvio  ·  Campioni 13  ·  Blocchi 1")
        ui.update({},dict(muzzle=[0,0]),(),"")
        self.assertIn("Campioni 0",ui.muzzle_notice["text"])
        for report in (dict(muzzle=[1,2]),{}):
            ui.update({},report,(),"")
            self.assertEqual(ui.muzzle_notice["text"],"")

    def test_damage_tab_distinguishes_idle_guests_missing_observer_and_stale_report(self):
        ui = self.dashboard()
        empty = dict.fromkeys((k for k, _, _ in panel._HIT_COLUMNS), 0)
        rows = [empty, None, None, None]
        ui.update({}, dict(hits=dict(active=True, rows=rows)), (), "")
        self.assertEqual(ui.hit_rows[0]["events"]["text"], "0")
        self.assertIn("Nessun evento", ui.hit_notice["text"])
        for hits, expected in ((dict(active=False, rows=rows), "non disponibile"),
                               (dict(active=True, rows=[None]*4), "Nessun ospite"),
                               (dict(active=True, rows=[empty]), "In attesa"), (None, "In attesa")):
            ui.update({}, {"hits":hits} if hits else {}, (record(),), "")
            self.assertIn(expected, ui.hit_notice["text"])
            self.assertTrue(all(w["text"]=="—" for r in ui.hit_rows for w in r.values()))

    def test_density_tab_separates_group_counts_from_enemies_and_scales_exclusions(self):
        ui = self.dashboard()
        ui.tabs[7]["command"]()
        self.assertEqual(ui.tabs[7]["bg"], panel.GOLD)
        for _, bar in ui.den_bars:
            bar.place, bar.place_forget = Mock(), Mock()
        report = dict(dens=[20, 2, 0, 4, 1, 8, 3, 1], hostiles=65, fighting=2, pending_groups=5,
                      scan_ms=11.25, ai_spawns=10, ai_spawn_peak=3)
        ui.update({}, report, (), "")
        self.assertEqual(ui.den_total["text"], "20")
        self.assertEqual(ui.den_scan["text"], "Scansione parziale")
        self.assertEqual(ui.den_scan["fg"], panel.GOLD)
        self.assertEqual({k:w["text"] for k,w in ui.den_activity.items()},
                         dict(hostiles="65", fighting="2", pending_groups="5", scan_ms="11,25 ms",
                              ai_spawns="10", ai_spawn_peak="3"))
        self.assertEqual(len(ui.den_bars), 6)
        with patch.object(ui, "_render_density", side_effect=AssertionError):
            ui.update({}, dict(report, session={"label":"Online"}), (), "")
        for (value, bar), count in zip(ui.den_bars, report["dens"][1:-1]):
            self.assertEqual(value["text"], str(count))
            if count:
                bar.place.assert_called_once_with(relheight=1, relwidth=count/8)
            else:
                bar.place.assert_not_called()
                bar.place_forget.assert_called_once_with()

    def test_density_tab_shows_zero_only_for_reported_values_and_clears_outdated_bars(self):
        ui = self.dashboard()
        ui.update({}, dict(dens=[65535]*7+[1]), (), "")
        ui.update({}, dict(dens=[0]*8), (), "")
        self.assertEqual(ui.den_total["text"], "0")
        self.assertEqual(ui.den_scan["text"], "Scansione completa")
        self.assertTrue(all(w["text"]=="0" for w,_ in ui.den_bars))
        for missing in ({}, {"dens":[1]*7}):
            ui.update({}, dict(missing, hostiles=2), (record(),), "")
            self.assertEqual(ui.den_total["text"], "—")
            self.assertEqual(ui.den_scan["fg"], panel.DIM)
            self.assertTrue(all(w["text"]=="—" for w,_ in ui.den_bars))
            self.assertEqual(ui.den_activity["hostiles"]["text"], "2")
            self.assertEqual(ui.den_activity["scan_ms"]["text"], "—")

    def test_density_suffix_does_not_affect_legacy_chart_or_slow_frame_detection(self):
        self.assertEqual(panel._point(record(dens=[65535]*7+[1])), panel._point(record()))
        self.assertEqual(panel._point(record(checks=[65535]*9)), panel._point(record()))

    def test_map_and_session_checks_are_independent_of_network_updates_and_density(self):
        ui = self.dashboard()
        data = (10,3,2,9,8,4,7,65535,0)
        report = dict(checks=data,costs={"onslaught":1.25},faults={})
        ui.update({}, report, (), "")
        self.assertEqual([ui.check_values[i]["text"] for i in range(9)], list(map(str, data)))
        self.assertEqual(ui.den_total["text"], "—")
        self.assertEqual([w["text"] for w in ui.match_services["onslaught"]], ["1,25","OK"])
        ui.update({}, dict(report,session={"label":"Online"}), (), "")
        self.assertEqual(ui.check_values[7]["text"], "65535")
        ui.update({}, dict(report,checks=(0,0,0)+data[3:]), (), "")
        self.assertEqual(ui.check_values[0]["text"], "0")
        self.assertEqual(ui.check_values[4]["text"], "8")
        for older in (dict(dens=[0]*8), dict(dens=[0]*8,checks=[1]*8+[False])):
            ui.update({}, older, (), "")
            self.assertEqual({w["text"] for w in ui.check_values.values()}, {"—"})
            self.assertEqual(ui.den_total["text"], "0")
            self.assertEqual([w["text"] for w in ui.match_services["onslaught"]], ["—","—"])

    def test_session_shows_occupied_unmeasured_empty_and_unknown_slots_without_game_samples(self):
        ui = self.dashboard()
        ui.tabs[6]["command"]()
        self.assertEqual(ui.tabs[6]["bg"], panel.GOLD)
        measured = dict(occupied=True, now=102, median=94, p95=234, delta=0, samples=35,
                        seconds=90123, quality="Variabile", player_name="private")
        session = dict(label="Partita online", detail="Pubblica · 3/5 posti",
                       peers=[measured, dict(measured, occupied=False), dict(occupied=None),
                              dict(occupied=True, seconds=0, samples=0, quality="Attesa"), measured])
        ui.update({}, {"session": session}, (), "")
        self.assertEqual(ui.session_label["text"], session["label"])
        self.assertEqual(ui.session_detail["text"], session["detail"])
        rows = [tuple(cell["text"] for cell in row) for row in ui.session_peers]
        self.assertEqual(len(rows), 4)
        self.assertEqual(rows[0], ("1    Occupato", "25:02:03", "102 ms", "94 ms", "234 ms",
                                   "0 ms", "35", "Variabile"))
        self.assertEqual(ui.session_peers[0][-1]["fg"], panel.GOLD)
        self.assertEqual(rows[1], ("2    Libero",) + ("—",)*7)
        self.assertEqual(rows[2], ("3    —",) + ("—",)*7)
        self.assertEqual(rows[3], ("4    Occupato", "00:00:00", "—", "—", "—", "—", "0", "Attesa"))
        self.assertTrue(all(w["text"] == "—" for w in ui.match_counts.values()))

    def test_session_events_keep_service_order_change_without_game_refresh_and_clear_stale_data(self):
        ui = self.dashboard()
        data = dict(peers=[dict(occupied=True, seconds=60, quality="Regolare")],
                    events=("13:05:02 · Uscita · causa sconosciuta", "13:05:01 · Cambio mappa",
                            "13:04:00 · Ingresso", "13:03:59 · Riavvio", "13:03:00 · Avvio", "meno recente"))
        report = dict(session=data, stats=dict(kills=1))
        ui.update({}, report, (), "")
        self.assertEqual(tuple(clock["text"]+" · "+msg["text"] for clock, msg in ui.session_events),
                         data["events"][:5])
        data["peers"][0].update(seconds=61, quality="Ping alto")
        data["events"] = ("13:05:04 · Ingresso",)
        with patch.object(panel, "_service_rows", side_effect=AssertionError):
            ui.update({}, report, (), "")
        self.assertEqual(ui.session_events[0][1]["text"], "Ingresso")
        self.assertTrue(all(not w["text"] for row in ui.session_events[1:] for w in row))
        self.assertEqual(ui.session_peers[0][1]["text"], "00:01:01")
        self.assertEqual(ui.session_peers[0][-1]["fg"], panel.RED)
        self.assertIn("session", report)
        ui.update({}, {}, (record(),), "")
        self.assertIn("In attesa", ui.session_label["text"])
        self.assertIn("Nessun evento", ui.session_events[0][1]["text"])
        self.assertTrue(all(w["text"] == "—" for row in ui.session_peers for w in row[1:]))
        self.assertEqual(ui.session_peers[0][-1]["fg"], panel.DIM)

    def test_session_keeps_prior_percentiles_when_current_ping_is_absent(self):
        data = [None, dict(occupied=True, seconds=-1, now=0, p95=110, median=75, samples=10)]
        rows = list(panel._session_rows(data))
        self.assertEqual(rows[1], ("2    Occupato", "—", "—", "75 ms", "110 ms", "—", "10", "—"))
        self.assertEqual(list(panel._session_rows(None)), list(panel._session_rows([False])))
        self.assertEqual(panel._session_events(None), panel._session_events([None, ""]))

    def test_match_tab_uses_the_validated_totals_not_the_history_or_the_host(self):
        ui = self.dashboard()
        ui.tabs[4]["command"]()
        self.assertEqual(ui.tabs[4]["bg"], panel.GOLD)
        values = {key: i for i, key in enumerate(perf._TOTALS) if key in ui.match_counts}
        report = perf._validated(dict(end=15, peak_at=10, seconds=10, zone="Ice_P", slow=0, players=5,
                                      playing=2, fps=60, peak_ms=20, mod_ms=0, drop_ms=1, stats=values,
                                      costs={"bonus": 2.03}, faults={"voice": 3}, errors=3, recoveries=1), 15)
        ui.update({}, report, (), "")
        self.assertEqual({k: w["text"] for k, w in ui.match_counts.items()},
                         {k: str(n) for k, n in dict(values, playing=2).items()})
        self.assertEqual(ui.service_totals["text"], "Errori 3 · Riprese 1")
        self.assertEqual(ui.match_services["bonus"][0]["text"], "2,03")
        self.assertEqual(ui.match_services["voice"][1]["text"], "Sospeso")
        with patch.object(panel, "_service_rows", side_effect=AssertionError):
            ui.update(dict(cpu=33), report, (), "")
        ui.update({}, {}, (record(),), "")
        self.assertTrue(all(w["text"] == "—" for w in ui.match_counts.values()))
        self.assertEqual(ui.match_services["voice"][1]["text"], "—")
        self.assertIn("In attesa", ui.match_notice["text"])

    def test_combat_tab_separates_live_counts_actual_rarity_and_tables(self):
        ui = self.dashboard()
        ui.tabs[5]["command"]()
        self.assertEqual(ui.tabs[5]["bg"], panel.GOLD)
        self.assertEqual(ui.tabs[4]["bg"], panel.SOFT)
        totals = dict.fromkeys(perf._TOTALS, 0)
        totals.update(kills_boss=2, kills_raid=1, rarity_orange=7, rarity_purple=6,
                      gear_purple=12, roll_missing=9, roll_expired=5, roll_ok=11,
                      roll_pending=2, weapon_launcher=3, gear_peak_us=2980, roll_fallback=3, roll_reserved=2)
        row = dict(end=15, peak_at=10, seconds=10, zone="Ice_P", slow=0, players=5, ai=60,
                   playing=4, fighting=2, hostiles=16, fps=60, peak_ms=20, mod_ms=0, drop_ms=1)
        ui.update({}, perf._validated(dict(row, stats=totals), 15), (), "")
        self.assertEqual(set(ui.match_counts) | set(ui.combat_counts),
                         set(perf._TOTALS) | {"playing", "fighting", "hostiles"})
        for key, widget in ui.combat_counts.items():
            expected = "2,98 ms" if key=="gear_peak_us" else str(totals.get(key, row.get(key)))
            self.assertEqual(widget["text"], expected, key)
        self.assertEqual(ui.match_counts["gear_purple"]["text"], "12")
        self.assertEqual(ui.combat_counts["roll_ok"]["text"], "11")
        self.assertEqual(ui.combat_counts["roll_fallback"]["text"], "3")
        self.assertEqual(ui.combat_counts["roll_reserved"]["text"], "2")
        self.assertEqual(ui.match_counts["playing"]["text"], "4")
        self.assertIn("10 s", ui.combat_notice["text"])
        ui.update({}, dict(stats=dict(gear_purple=3), playing=3, players=5), (), "")
        self.assertEqual(ui.combat_counts["roll_fallback"]["text"], "—")
        self.assertEqual(ui.combat_counts["roll_reserved"]["text"], "—")
        self.assertTrue(all(w["text"] == "—" for w in ui.combat_counts.values()))
        self.assertIn("In attesa", ui.combat_notice["text"])

    def test_match_distinguishes_missing_and_zero_cost_and_keeps_faults_without_measurements(self):
        row = dict(costs={"gate": 0, "loot": 1.25}, faults={"teleport": 1, "loot": 2, "rank": 3, "revive": 4})
        data = {key: (ms, state, color) for key, ms, state, color in panel._service_rows(row)}
        self.assertEqual(set(data), set(perf._SERVICES))
        self.assertEqual(data["gate"], ("0,00", "OK", panel.GREEN))
        self.assertEqual(data["voice"], ("—", "—", panel.DIM))
        self.assertEqual(data["teleport"], ("—", "In pausa", panel.GOLD))
        self.assertEqual(data["loot"], ("1,25", "In pausa", panel.GOLD))
        self.assertEqual(data["rank"], ("—", "Sospeso", panel.RED))
        self.assertEqual(data["revive"], ("—", "Verifica", panel.RED))
        self.assertEqual(next(panel._service_rows(dict(costs={"teleport": 0}))), ("teleport", "0,00", "—", panel.DIM))

    def test_match_renders_only_known_modules_and_distinguishes_restoration_from_pause(self):
        report = dict(faults={"dialog": 4}, missing=["enemies", "loot", "chance", "collect", "guest_name"])
        text, color = panel._match_notice(report)
        self.assertEqual(color, panel.GOLD)
        self.assertIn("nemici, bottino, rilascio standard, raccolta", text)
        self.assertNotIn("guest_name", text)
        self.assertIn("Ripristino", text)
        normal, color = panel._match_notice(dict(faults={}, missing=[]))
        self.assertEqual(color, panel.DIM)
        self.assertIn("10 s", normal)
        self.assertNotIn("Ripristino", normal)

    def test_tick_log_preserves_only_measured_data_and_labels_incidents(self):
        point = panel._point(record(clock="tick")+" · pausa 1528.1 ms")
        self.assertEqual((point.clock, point.fps, point.peak, point.p99), ("tick", 59.9, 44., None))
        peak, pause = point.incidents
        for text in ("Tick", "44,0 ms", "bottino 10,0 ms", "raccolta 1,5 ms", "comparse IA 2"):
            self.assertIn(text, peak)
        self.assertIn("Tick", pause)
        self.assertEqual(panel._point(record()).clock, "render")
        self.assertEqual(record(clock="render"), record())
        self.assertIsNone(panel._point(record().replace(" FPS", " xyz")))

    def test_clock_switch_changes_all_labels_and_never_combines_rates_on_one_graph(self):
        ui = self.dashboard()
        del ui._history  # Exercise history and rendering together with synthetic log entries.
        ui.history.yview.return_value = ui.scatti.yview.return_value = (0, .7)
        rows = (record(), record(clock="tick", fps=51.), record(clock="tick", fps=55.))
        ui.update({}, dict(clock="tick", fps=55., peak_ms=44.), rows, "")
        self.assertIn("PlayerTick", ui.details["fps"]["text"])
        self.assertIn("per tick", ui.control_peak["text"])
        titles = [widget["text"] for widget, *_ in ui.clock_labels]
        self.assertIn("Tick/s medi", titles)
        self.assertIn("Tick più lento", titles)
        self.assertEqual(titles.count("Picco IA per tick"), 2)
        self.assertNotIn("fotogramm", str(titles).lower())
        self.assertNotIn("FPS", str(titles))
        self.assertEqual(ui.values["p99_ms"]["text"], "—")
        self.assertEqual(len(ui.incidents), 3)
        for plot in ui.plots:
            self.assertEqual([p.fps for p in plot.points], [51., 55.])
        ui.update({}, {}, rows, "")
        self.assertIn("PlayerTick", ui.details["fps"]["text"])
        self.assertEqual(ui.values["fps"]["text"], "—")
        ui.update({}, dict(fps=59.9), rows+(record(),), "")
        self.assertIn("60 FPS", ui.details["fps"]["text"])
        self.assertIn("fotogramma", ui.control_peak["text"])
        self.assertTrue(all(widget["text"] == rendered for widget, rendered, _ in ui.clock_labels))
        for plot in ui.plots:
            self.assertEqual([p.clock for p in plot.points], ["render"])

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
