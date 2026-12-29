"""Synthetic host telemetry and temporary monitor files only."""
import json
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

    def test_tick_clock_survives_validation_and_logging_without_claiming_rendered_frames(self):
        sample = dict(self.sample,clock="tick",pause_ms=1600,frame_mod_ms=3.,frame_drop_ms=.4,
                      ai_spawns=22,ai_spawn_peak=11,ai_spawn_slow=4)
        _,row,history,_ = self.monitor.poll(11,sample)
        self.assertEqual(row["clock"],"tick")
        self.assertNotIn("p99_ms",row)
        for text in ("59.5 tick/s","tick lenti","pausa tra tick","Nel tick più lento",
                     "massimo per tick 11","nel tick più lento 4"):
            self.assertIn(text,history[-1])
        self.assertNotIn("FPS",history[-1])
        self.assertNotIn("fotogramm",history[-1])
        self.assertEqual(perf.Monitor().history,history)
        _,row,history,_ = self.monitor.poll(12,dict(sample,clock="render"))
        self.assertEqual(row["clock"],"render")
        self.assertIn("59.5 FPS",history[-1])
        self.assertIn("fotogrammi lenti",history[-1])
        self.assertEqual(self.monitor.poll(13,self.sample)[2][-1].split(" · ")[4],"59.5 FPS")

    def test_unknown_clocks_are_never_treated_as_rendered_frames(self):
        for clock in (None,1,True,"","tick/s","Tick",[],{}):
            self.assertIsNone(perf._validated(dict(self.sample,clock=clock),100.))

    def test_periodic_peaks_must_use_the_same_clock(self):
        for t,clock,expected in ((100,"render",False),(160,"render",False),(220,"tick",False),
                                 (280,"tick",False),(340,"tick",True)):
            self.clock.return_value = t
            report = self.monitor.poll(9,dict(self.sample,end=t,peak_at=t-2,clock=clock))[1]
            self.assertEqual(bool(report.get("periodic")),expected)

    def test_session_counters_have_strict_keys_and_no_player_data(self):
        self.sample.update(playing=1,stats=dict(kills=9,shared=True,gear_blue=-1,player="private"),
                           errors=4,recoveries=False,costs=dict(voice=1.234,rank=float("nan"),owner=1),
                           faults=dict(loot=4,gate=1,dialog=0,player=3),missing=["collect","unknown"])
        row = perf._validated(self.sample,100.)
        self.assertEqual(row["playing"],1)
        self.assertEqual(row["stats"],dict(kills=9))
        self.assertEqual(row["errors"],4)
        self.assertNotIn("recoveries",row)
        self.assertEqual(row["costs"],dict(voice=1.23))
        self.assertEqual(row["faults"],dict(loot=4,gate=1))
        self.assertEqual(row["missing"],["collect"])
        self.assertNotIn("private",str(row))
        self.assertNotIn("playing",perf._validated(dict(self.sample,playing=2),100.))

    def test_combat_stats_accept_only_measured_counts_and_anonymous_keys(self):
        stats = dict(weapon_pistol=-1,weapon_smg=True,weapon_launcher=7,roll_refused="private",
                     rarity_unknown=3,rarity_green=1.,rarity_orange=2**31,kills_raid=None,
                     gear_peak_us=0,roll_expired=1,roll_full=0,player="private")
        data = dict(self.sample,stats=stats,hostiles=10,fighting=1,playing=1)
        row = perf._validated(data,100)
        self.assertEqual((row["hostiles"],row["fighting"]),(10,1))
        self.assertEqual(row["stats"],dict(weapon_launcher=7,rarity_unknown=3,gear_peak_us=0,
                                           roll_expired=1,roll_full=0))
        self.assertNotIn("private",str(row))
        for invalid in (True,False,None,"1",1.,-1,257):
            row = perf._validated(dict(data,hostiles=invalid,fighting=invalid),100)
            self.assertNotIn("hostiles",row)
            self.assertNotIn("fighting",row)
        for invalid in (dict(players=1),dict(playing=0),dict(players=6,playing=None,fighting=5)):
            self.assertNotIn("fighting",perf._validated(dict(data,**invalid),100))
        zero = perf._validated(dict(data,playing=0,fighting=0,hostiles=0),100)
        self.assertEqual((zero["hostiles"],zero["fighting"]),(0,0))

    def test_density_is_optional_and_rejects_the_entire_vector_on_an_invalid_counter(self):
        expected = perf._validated(self.sample, 100.)
        for invalid in (None, "private", {"names": ["guest"]}, (), (0,)*8, [0]*7, [0]*9, [0]*7+[2]):
            self.assertEqual(perf._validated(dict(self.sample, dens=invalid), 100.), expected)
        for pos in range(8):
            for value in (None, "guest", -1, True, False, 1., 65536):
                invalid = [0]*8
                invalid[pos] = value
                with self.subTest(pos=pos, value=value):
                    self.assertEqual(perf._validated(dict(self.sample, dens=invalid), 100.), expected)

    def test_damage_windows_preserve_anonymous_seats_and_record_only_sustained_streaks(self):
        second = [10,4,1,3,2,1234,800,216,68,3]
        fourth = [4,0,0,4,0,12,0,0,0,2]
        data = dict(self.sample,players=3,hits=[1,None,second,None,fourth],
                    slow=0,mod_ms=1.,ping_ms=68)
        _,report,history,_ = self.monitor.poll(11,data)
        second[0] = 0
        self.assertIs(report["hits"]["active"],True)
        seats = report["hits"]["rows"]
        self.assertIsNone(seats[0])
        self.assertIsNone(seats[2])
        self.assertEqual(seats[1],dict(events=10,applied=4,protected=1,flat=3,unknown=2,
                                       raw=1234,hp=800,shield=216,ping=68,streak=3))
        self.assertEqual(seats[3]["streak"],2)
        self.assertEqual(report["reason"],"Nessuna soglia superata.")
        self.assertIn("Danni IA posto 2 · eventi 10, con calo 4, protetti 1, senza calo 3, incerti 2",history[-1])
        self.assertIn("danno iniziale 1234, vita persa 800, scudo perso 216",history[-1])
        self.assertIn("ping 68 ms · serie senza calo 3 da verificare",history[-1])
        self.assertIn("Danni IA posto 4",history[-1])
        self.assertIn("ping — · serie senza calo 2",history[-1])
        self.assertEqual(history[-1].count("da verificare"),1)
        self.assertEqual(perf.Monitor().history,history)

    def test_damage_unavailable_differs_from_idle_and_from_older_hosts(self):
        _,row,history,_ = self.monitor.poll(11,dict(self.sample,hits=[0,None,None,None,None]))
        self.assertEqual(row["hits"],dict(active=False,rows=[None]*4))
        self.assertIn("Danni IA non disponibili",history[-1])
        _,row,_,_ = self.monitor.poll(12,dict(self.sample,hits=[1,[0]*10,None,None,None]))
        self.assertEqual(row["hits"]["rows"][0]["events"],0)
        self.assertIn("Danni IA posto 1 · eventi 0",history[-1])
        self.monitor.poll(13,self.sample)
        self.assertNotIn("Danni IA",history[-1])

    def test_extended_damage_keeps_zero_separate_and_reports_observed_context(self):
        second = [12,3,1,3,1,125,50,32,68,3,2,7,2,6,2]
        fourth = [0]*10+[0,100000,0,0,0]
        data = dict(self.sample,players=3,hits=[2,None,second,None,fourth],name="private")
        _,report,history,_ = self.monitor.poll(11,data)
        second[-1] = 7
        seats = report["hits"]["rows"]
        self.assertEqual(seats[1],dict(events=12,applied=3,protected=1,flat=3,unknown=1,raw=125,
                                       hp=50,shield=32,ping=68,streak=3,friendly=2,zero=7,
                                       late=2,family=6,damage=2))
        self.assertEqual((seats[0],seats[2],seats[3]["events"],seats[3]["zero"]),(None,None,0,100000))
        line = history[-1]
        self.assertIn("Danni IA posto 2 · eventi 12",line)
        self.assertIn("non ostili 2, a zero 7, cali successivi 2",line)
        self.assertIn("arma osservata Lanciarazzi, tipo Esplosione",line)
        self.assertIn("Danni IA posto 4 · eventi 0",line)
        self.assertIn("non ostili 0, a zero 100000, cali successivi 0",line)
        self.assertEqual(line.count("arma osservata"),1)
        self.assertNotIn("private",line)
        self.assertEqual(perf.Monitor().history,history)
        self.assertEqual(perf._hits([2,None,None,None,None],1),dict(active=True,rows=[None]*4))

    def test_extended_damage_displays_short_runs_without_flagging_them(self):
        for i,kind in enumerate(("Impatto","Amp"),9):
            first = [1,0,0,1,0,10,0,0,24,1,0,0,0,1,i]
            _,_,history,_ = self.monitor.poll(i,dict(self.sample,hits=[2,first,None,None,None]))
            self.assertIn("arma osservata Pistola, tipo "+kind,history[-1])
            self.assertNotIn("da verificare",history[-1])

    def test_invalid_damage_observation_never_displaces_other_metrics(self):
        expected = perf._validated(self.sample,100.)
        def reject(hits):
            self.assertEqual(perf._validated(dict(self.sample,hits=hits),100.),expected)
        empty = [0]*10
        for active in (True,False,None,1.,-1,3,"private"):
            reject([active,None,None,None,None])
        for invalid in (None,{},[1],[1]+[None]*5,[0,empty,None,None,None],[1,empty,None,None,empty]):
            reject(invalid)
        for bad in ("private",{},tuple(empty),empty[:-1],empty+[0],
                    [1]+empty[1:], [100001,100001]+empty[2:], empty[:8]+[1021,0],empty[:9]+[1]):
            reject([1,None,bad,None,None])
        for index in range(10):
            for invalid in (True,1.,-1,2**31,None,"private"):
                bad = empty.copy()
                bad[index] = invalid
                reject([1,None,None,None,bad])
        extended = [0]*15
        reject([1,extended,None,None,None])
        reject([2,empty,None,None,None])
        for index in range(10,15):
            for invalid in (True,1.,-1,2**31,None,"private",100001 if index==11 else 1):
                bad = extended.copy()
                bad[index] = invalid
                reject([2,None,None,None,bad])
        for context in ([7,1],[1,11]):
            reject([2,[1,0,0,1,0,1,0,0,0,1,0,0,0]+context,None,None,None])
        for count in (1,0,True,None):
            data = dict(self.sample,players=count,hits=[1,None,None,None,empty])
            self.assertNotIn("hits",perf._validated(data,100.))

    def test_density_preserves_partial_readings_measured_zero_and_absence_in_history(self):
        data = [7, 1, 2, 3, 4, 5, 6, 1]
        _, row, history, _ = self.monitor.poll(11, dict(self.sample, dens=data))
        data[0] = 0
        self.assertEqual(row["dens"][0], 7)
        self.assertIn("gruppi ×2 gestiti 7 · scansione parziale", history[-1])
        self.assertIn("gruppo disabilitato 1, area esclusa 2, script o missione 3, gruppo speciale 4, "
                      "varianti non riconosciute 5, dati non verificati 6", history[-1])
        self.monitor.poll(12, dict(self.sample, dens=[0]*8))
        self.assertIn("gruppi ×2 gestiti 0 · scansione completa", history[-1])
        self.assertIn("dati non verificati 0", history[-1])
        self.monitor.poll(13, self.sample)
        self.assertNotIn("gruppi ×2", history[-1])
        self.assertEqual(perf.Monitor().history, history)

    def test_game_checks_are_optional_independent_and_bounded(self):
        legacy = dict(self.sample,dens=[1]*8)
        expected = perf._validated(legacy,100.)
        self.assertNotIn("checks",expected)
        for data in (None,{},range(9),"123456789",[0]*8,[0]*10):
            self.assertEqual(perf._validated(dict(legacy,checks=data),100.),expected)
        for index in range(9):
            for invalid in (False,True,-1,65536,1.0,"private",None):
                data = [0]*9
                data[index] = invalid
                self.assertEqual(perf._validated(dict(legacy,checks=data),100.),expected)
        self.assertEqual(perf._validated(dict(legacy,checks=(0,)*9),100.),dict(expected,checks=[0]*9))

    def test_game_checks_distinguish_group_map_totals_from_session_counts_in_log(self):
        data = [1,2,3,5,4,6,7,8,0]
        _,row,history,_ = self.monitor.poll(11,dict(self.sample,checks=data))
        data[0] = 0
        self.assertEqual(row["checks"][0],1)
        self.assertIn("Gruppi nella mappa · isolati 1, riattivati dal controllo rapido 2, "
                      "già esauriti alla scoperta 3",history[-1])
        self.assertIn("Controlli viaggio nella sessione · menu esclusi 5 "
                      "(di cui stazione dell’iniziatore 4), menu non esclusi 6",history[-1])
        self.assertIn("Abilità dopo le uccisioni nella sessione · picco copie simultanee 7, "
                      "copie in eccesso rimosse 8, anomalie non risolte 0",history[-1])
        self.monitor.poll(12,self.sample)
        self.assertNotIn("Abilità dopo le uccisioni",history[-1])
        self.assertEqual(perf.Monitor().history,history)

    def test_muzzle_counts_are_optional_strict_anonymous_totals(self):
        for value in (None,{},(),[1],[1,0,0],[1.0,0],[1,True],[False,0],[-1,0],[5,-1],
                      [3,4],[2**31,1],[1,"private"]):
            self.assertNotIn("muzzle",perf._validated(dict(self.sample,muzzle=value),100.))
        self.assertNotIn("muzzle",perf._validated(self.sample,100.))
        values = [0,0]
        row = perf._validated(dict(self.sample,muzzle=values),100.)
        values[0] = 100
        self.assertEqual(row["muzzle"],[0,0])
        _,row,history,_ = self.monitor.poll(11,dict(self.sample,muzzle=[11,1]))
        self.assertEqual(row["muzzle"],[11,1])
        self.assertIn("Origine spari dall’avvio · campioni 11 · blocchi 1",history[-1])
        self.assertNotIn("Origine spari",self.monitor.poll(12,self.sample)[2][-1])

    def test_large_counters_and_multibyte_status_preserve_complete_snapshot(self):
        limit = 2**31-1
        peak = [100000,25000,25000,25000,25000,limit,limit,limit,1020,25000]
        self._check_large_snapshot(1,peak)

    def test_extended_damage_fits_four_guests_in_both_snapshot_and_log(self):
        limit = 2**31-1
        peak = [100000,20000,20000,20000,10000,limit,limit,limit,1020,20000,10000,100000,20000,5,2]
        self._check_large_snapshot(2,peak)
        self.assertEqual(self.monitor.history[-1].count("arma osservata Fucile di precisione, tipo Esplosione"),4)

    def _check_large_snapshot(self,version,peak):
        limit = 2**31-1
        sample = dict(self.sample,zone="x"*80,end=10000000.12345679,peak_at=9999998.12345679,
                      seconds=11.999,peak_ms=1499.9,slow=120,fps=9999.9,mod_ms=59999.99,
                      drop_ms=59999.99,worker_ms=119999.99,players=5,ai=256,ping_ms=1020,
                      frame_mod_ms=59999.99,frame_drop_ms=59999.99,section="menu e rianimazione",
                      section_ms=59999.99,ai_spawns=10000,ai_spawn_peak=10000,ai_spawn_slow=10000,
                      p95_ms=1499.5,p99_ms=1499.5,over33=364,over50=240,pressure=2,pause_ms=86400000,
                      deaths=100000,pending_loot=10000,pending_groups=100000,scan_ms=119999.99,
                      pings=[[1020,1020]]*4,playing=4,fighting=4,hostiles=256,dens=[65535]*7+[1],
                      sections=dict.fromkeys(perf._SECTIONS,59999.99),
                      stats={key:2**31-1-i for i,key in enumerate(perf._TOTALS)},
                      hits=[version]+[peak]*4,muzzle=[limit,limit],checks=[65535]*9,
                      costs=dict.fromkeys(perf._SERVICES,59999.99),
                      missing=["loot","enemies","chance","collect"],
                      faults=dict.fromkeys(perf._SERVICES,4),errors=2**31-1,recoveries=2**31-1)
        client = perf.server_link.Client(self.folder)
        if version==2:
            sample["clock"] = "tick"
            client.scene = "external"
            client.graphics = (100,15,2)
            client.exit_ack = ("a"*32,"refused",0)
        client.metrics,client.network,client.token = sample,"Solo amici online","a"*32
        client.presence = (limit,1,limit,limit,1020,limit-1,1020,limit-2,1020,limit-3,1020)
        client.publish("\U0001f642"*360,"a"*64)
        blob = (self.folder/"state.json").read_bytes()
        self.assertLessEqual(len(blob),4096)
        if version==1:
            self.assertIn("stats_v1",json.loads(blob)["metrics"])
            self.assertIn("costs_v1",json.loads(blob)["metrics"])
        self.assertEqual(perf.server_link.SERVICE_FIELDS,perf._SERVICES)
        state = perf.server_link._get(self.folder,"state.json")
        self.assertEqual(state["metrics"],sample)
        self.assertEqual(tuple(state["seats"]),client.presence)
        self.clock.return_value = sample["end"]
        _,row,history,_ = self.monitor.poll(11,state["metrics"])
        self.assertEqual(row["stats"],sample["stats"])
        self.assertEqual(row["muzzle"],sample["muzzle"])
        self.assertEqual(row["checks"],sample["checks"])
        self.assertLessEqual(len((history[-1]+"\n").encode("utf-8")),perf._LINE_LIMIT)
        self.assertIn("ospiti in lotta 4 · nemici attivi 256",history[-1])
        self.assertIn("gruppi ×2 gestiti 65535 · scansione parziale",history[-1])
        self.assertEqual(row["hits"]["rows"][3]["hp"],limit)
        self.assertEqual(row["costs"],sample["costs"])
        self.assertEqual(history[-1].count("da verificare"),4)
        self.assertEqual(perf.Monitor().history,history)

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
        self.assertIn("grado duro 2.0 ms",self.monitor.poll(12,dict(data,section="grado duro"))[2][-1])
        for change in (dict(section="secret"),dict(section_ms=9),dict(section_ms=True),
                       dict(frame_mod_ms=float("nan"))):
            row = perf._validated(dict(data,**change),100.)
            self.assertNotIn("section",row)
            self.assertNotIn("section_ms",row)

    def test_spawn_window_peak_and_slowest_frame_are_distinct_and_do_not_trigger_alerts(self):
        counts = dict(ai_spawns=97,ai_spawn_peak=43,ai_spawn_slow=2)
        data = dict(self.sample,slow=0,peak_ms=50.,mod_ms=1.,ping_ms=16,**counts)
        _,row,history,_ = self.monitor.poll(11,data)
        self.assertEqual({k:row[k] for k in counts},counts)
        self.assertEqual(row["reason"],"Nessuna soglia superata.")
        self.assertIn("IA 13",history[-1])
        self.assertIn("Eventi di comparsa IA nell’intervallo 97",history[-1])
        self.assertIn("massimo per fotogramma 43",history[-1])
        self.assertIn("nel fotogramma più lento 2",history[-1])
        self.assertEqual(perf.Monitor().history,history)
        zeros = dict.fromkeys(counts,0)
        self.assertIn("nell’intervallo 0",self.monitor.poll(12,dict(self.sample,**zeros))[2][-1])
        self.assertNotIn("comparsa IA",self.monitor.poll(13,self.sample)[2][-1])

    def test_invalid_or_partial_spawn_counts_drop_only_the_optional_group(self):
        data = dict(self.sample,frame_mod_ms=3.,frame_drop_ms=.4,section="monitor",section_ms=2.)
        expected = perf._validated(data,100.)
        counts = dict(ai_spawns=4,ai_spawn_peak=2,ai_spawn_slow=1)
        for name in counts:
            other = {k:v for k,v in counts.items() if k!=name}
            self.assertEqual(perf._validated(dict(data,**other),100.),expected)
            for value in (None,True,False,1.,-1,"1",10001):
                with self.subTest(field=name,value=value):
                    group = dict(counts,**{name:value})
                    self.assertEqual(perf._validated(dict(data,**group),100.),expected)
        for change in (dict(ai_spawn_peak=5),dict(ai_spawn_slow=3)):
            self.assertEqual(perf._validated(dict(data,**dict(counts,**change)),100.),expected)

    def test_full_spawn_report_fits_heartbeat_and_single_log_record(self):
        sample = dict(self.sample,zone="x"*80,end=10000000.12345679,peak_at=9999998.12345679,
                      seconds=11.999,peak_ms=1499.9,slow=120,fps=9999.9,mod_ms=59999.99,
                      drop_ms=59999.99,worker_ms=119999.99,players=5,ai=256,ping_ms=1020,
                      frame_mod_ms=59999.99,frame_drop_ms=59999.99,section="menu e rianimazione",
                      section_ms=59999.99,ai_spawns=10000,ai_spawn_peak=10000,ai_spawn_slow=10000)
        self.clock.return_value = sample["end"]
        self.assertLessEqual(len(json.dumps(sample,allow_nan=False)),640)
        client = perf.server_link.Client(self.folder)
        client.metrics,client.network,client.token = sample,"Pubblica online","a"*32
        client.publish("è"*360,"a"*64)
        state = (self.folder/"state.json").read_bytes()
        self.assertLessEqual(len(state),2048)
        self.assertEqual(json.loads(state)["metrics"],sample)
        _,row,history,_ = self.monitor.poll(11,sample)
        self.assertEqual(row["ai_spawns"],10000)
        self.assertIn("menu e rianimazione",history[-1])
        self.assertLessEqual(len((history[-1]+"\n").encode("utf-8")),perf._LINE_LIMIT)
        self.assertEqual(perf.Monitor().history,history)
        lines = [f"{i} {history[-1]}" for i in range(300)]
        (self.folder/perf._LOG).write_bytes(perf._HEADER+("\n".join(lines)+"\n").encode("utf-8"))
        self.assertEqual(list(perf.Monitor().history),lines[-100:])

    def test_pressure_and_anonymous_peers_survive_real_heartbeat_limits(self):
        sample = dict(self.sample,zone="x"*80,p95_ms=26.,p99_ms=79.5,over33=32,over50=11,
                      pressure=2,pause_ms=2000.,deaths=1000,pending_loot=36,pending_groups=12,
                      scan_ms=44.53,players=5,pings=[[100,None],[108,8],[1020,1000],[0,None]],
                      sections=dict.fromkeys(perf._SECTIONS,13.34),frame_mod_ms=34.11,frame_drop_ms=11.12,
                      section="menu e rianimazione",section_ms=13.34,ai_spawns=100,ai_spawn_peak=7,ai_spawn_slow=2)
        client = perf.server_link.Client(self.folder)
        client.metrics,client.network,client.token = sample,"Pubblica online","a"*32
        client.publish("è"*360,"a"*64)
        state = perf.server_link._get(self.folder,"state.json")
        _,report,history,_ = self.monitor.poll(12,state["metrics"])
        self.assertEqual(report["pings"],sample["pings"])
        self.assertIn("ping/variazione per posto in ms 100/— | 108/8 | 1020/1000 | —",history[-1])
        self.assertIn("p99 79.5 ms · pausa 2000.0 ms",history[-1])
        self.assertIn("carico 2",history[-1])
        self.assertIn("sovraccarico",report["reason"])
        self.assertEqual(report["sections"],sample["sections"])
        self.assertLess(len(history[-1].encode("utf-8")),perf._LINE_LIMIT)

    def test_anonymous_peers_and_section_labels_reject_untrusted_values(self):
        for peers in ([[0,None]]*5,[[True,None]]*4,[[10,1]]*4,"name",[[0,"secret"]]*4):
            row = perf._validated(dict(self.sample,pings=peers,sections={"name":4,"telemetria":1.5}),100.)
            self.assertNotIn("pings",row)
            self.assertEqual(row["sections"],{"telemetria":1.5})

    def test_only_three_same_zone_peaks_identify_minute_recurrence(self):
        for t,zone,expected in ((100,"A",False),(160,"A",False),(220,"A",True),(280,"B",False)):
            self.clock.return_value = t
            report = self.monitor.poll(9,dict(self.sample,end=t,peak_at=t-2,zone=zone))[1]
            self.assertEqual(bool(report.get("periodic")),expected)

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
