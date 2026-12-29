"""Test the local handshake with temporary files and real Windows events, without BL2."""
import json
import os
from pathlib import Path
import sys
import tempfile
from threading import Event, get_ident
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
import server_link as link


_A = "1a" * 32
_B = "2b" * 32
_LABEL = "Salvataggio 3, partita 1."


@unittest.skipUnless(os.name == "nt", "The server requires local Windows events.")
class ServerLinkTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.enterContext(patch.dict(os.environ, LOCALAPPDATA=str(self.root)))
        self.folder = self.root / "BL2 Mod" / "Server"
        self.session = self.folder / "session.json"
        self.state = self.folder / "state.json"
        self.character = self.folder / "character.json"
        self.game = os.getpid()
        self.clock = self.enterContext(patch.object(link, "monotonic", return_value=100.))
        self.control = link.Control()
        self.addCleanup(self.control.end)
        self.client = link.Client(self.folder)

    def start(self):
        self.control.start(self.game)
        self.assertTrue(self.client.connected())

    def show(self, digest=_A):
        self.client.publish(_LABEL, digest)
        self.assertEqual(self.control.status(), _LABEL)
        self.assertEqual(self.control.selection(), digest)

    def test_poll_without_disk_checks_event_even_when_writer_refreshes_stamp(self):
        self.client = link.Client(self.folder,background=True)
        self.start()
        stamp = self.client._verified
        def refresh():
            self.client._verified = None
            return stamp+.1
        with patch.object(link,"monotonic",side_effect=refresh), patch.object(link,"_get") as read:
            self.assertTrue(self.client.alive())
            read.assert_not_called()
        with patch.object(link,"monotonic",return_value=stamp+2),patch.object(link,"_get",return_value={}):
            self.assertFalse(self.client.alive())
        self.client._verified = stamp
        with patch.object(link,"_event",return_value=False):
            self.assertFalse(self.client.alive())

    def test_busy_status_writer_keeps_latest_snapshot_and_never_blocks_game(self):
        self.client = link.Client(self.folder,background=True)
        self.start()
        started,release,done = Event(),Event(),Event()
        caller = get_ident()
        writes = []
        put = link._put
        def slow(folder,name,**kwargs):
            writes.append((get_ident(),kwargs["message"],kwargs["metrics"]["players"]))
            started.set()
            if not release.wait(3):
                raise TimeoutError
            put(folder,name,**kwargs)
            if kwargs["message"]=="Ultimo":
                done.set()
        with patch.object(link,"_put",side_effect=slow):
            self.client.metrics = {"players":4}
            self.client.publish("Primo")
            worker = self.client._writer
            try:
                self.assertTrue(started.wait(2))
                self.client.publish("Intermedio")
                self.client.metrics["players"] = 5
                self.client.publish("Ultimo")
                self.client.metrics["players"] = 1
                self.assertEqual(len(writes),1)
                release.set()
                self.assertTrue(done.wait(3))
            finally:
                release.set()
                self.client.close()
                worker.join(3)
        self.assertFalse(worker.is_alive())
        self.assertTrue(all(thread!=caller for thread,_,_ in writes))
        self.assertEqual([(text,count) for _,text,count in writes],[("Primo",4),("Ultimo",5)])
        self.assertEqual(self.control.status(),"Ultimo")

    def test_delayed_status_does_not_overwrite_after_expiry_or_session_change(self):
        self.client = link.Client(self.folder,background=True)
        self.start()
        with patch.object(link,"_put") as put:
            self.client._write(93.,"Scaduto","",{})
            put.assert_not_called()
        self.control.end()
        with patch.object(link,"_put") as put:
            self.client._write(100.,"Chiuso","",{})
            put.assert_not_called()
        self.client.close()
        self.client.publish("Fermo")
        self.assertIsNone(self.client._writer)

    def test_public_preference_is_explicit_and_bound_to_paired_save(self):
        self.assertFalse(self.control.public_online())
        with self.assertRaises(ValueError):
            self.control.set_public_online(True)
        self.start()
        self.show()
        self.control.pair(_A)
        self.assertFalse(self.client.public_online(_A))
        with self.assertRaises(ValueError):
            self.control.set_public_online(True)
        self.control.end()
        self.control.set_public_online(True)
        self.assertTrue(self.control.public_online())
        self.assertTrue(self.client.public_online(_A))
        self.assertFalse(self.client.public_online(_B))
        self.control.set_public_online(False)
        self.assertFalse(self.client.public_online(_A))
        link._put(self.folder,"character.json",save=_A,public_online=1)
        self.assertFalse(self.client.public_online(_A))
        self.control.set_public_online(True)
        self.control.forget()
        self.assertFalse(self.control.public_online())

    def test_live_network_is_separate_from_status_and_cleared_on_stop(self):
        self.start()
        self.client.network = "Pubblica online"
        self.show()
        self.assertEqual(self.control.network,"Pubblica online")
        self.control.end()
        self.assertEqual(self.control.network,"")

    def test_idle_lookups_and_stop_create_nothing(self):
        self.assertFalse(self.client.connected())
        self.assertFalse(self.control.bound())
        self.assertFalse(self.control.selection())
        self.assertFalse(self.client.expected())
        self.control.forget()
        self.control.end()
        self.assertFalse(self.folder.exists())

    def test_metrics_share_heartbeat_and_never_override_pairing_or_status(self):
        self.start()
        self.show()
        self.client.metrics = {"fps":60,"zone":"City_P"}
        with patch.object(link,"_put",wraps=link._put) as write:
            self.show()
            write.assert_not_called()
            self.clock.return_value += 3
            self.show()
            self.assertEqual(write.call_count,1)
            self.assertEqual(self.control.metrics,self.client.metrics)
        self.client.metrics = {"zone":"x"*3000}
        self.clock.return_value += 3
        self.show()
        self.assertIsNone(self.control.metrics)

    def test_new_drop_counters_preserve_098_wire_positions(self):
        self.start()
        # 0.9.8 ended with the successful drop count and generation time.
        old = [None] * 49 + [11, 2980]
        values = {"roll_ok":11, "gear_peak_us":2980}
        for vector,expected in ((old,values),(old+[3,2],dict(values,roll_fallback=3,roll_reserved=2))):
            link._put(self.folder,"state.json",token=self.control.token,time=self.clock.return_value,
                      message=_LABEL,candidate=_A,metrics={"stats_v1":vector})
            self.assertEqual(self.control.status(),_LABEL)
            self.assertEqual(self.control.metrics["stats"],expected)

    def test_short_cost_vector_rejects_bad_values_and_never_overwrites_named_data(self):
        self.start()
        for vector,expected in (([0,1.25,None,True,-1,60001,"guest",60000],
                                 {"teleport":0,"lobby":1.25,"loot":60000}),
                                ([1]*100,None),({"name":"guest"},None)):
            link._put(self.folder,"state.json",token=self.control.token,time=self.clock.return_value,
                      message=_LABEL,candidate=_A,metrics={"costs_v1":vector})
            self.assertEqual(self.control.status(),_LABEL)
            self.assertEqual(self.control.metrics.get("costs"),expected)
            self.assertNotIn("costs_v1",self.control.metrics)
        link._put(self.folder,"state.json",token=self.control.token,time=self.clock.return_value,
                  message=_LABEL,candidate=_A,metrics={"costs_v1":[1],"costs":{"rank":3}})
        self.assertEqual(self.control.status(),_LABEL)
        self.assertEqual(self.control.metrics,{"costs":{"rank":3}})

    def test_section_and_fault_vectors_keep_positions_and_reject_invalid_values(self):
        self.start()
        for field,keys,vector,expected in (
            ("sections",link.SECTION_FIELDS,[0,1.25,None,True,-1,60001,"guest",60000,{},2],
             {"teleport":0,"lobby e viaggio":1.25,"monitor":60000,"bottino":2}),
            ("faults",link.SERVICE_FIELDS,[4,2,0,True,-1,5,"guest",1.0,3,None,{},[],1],
             {"teleport":4,"lobby":2,"revive":3,"onslaught":1}),
        ):
            wire = field+"_v1"
            for values,result in ((vector,expected),([1],{"teleport":1}),([],{}),
                                  ([1]*(len(keys)+1),None),({"teleport":1},None),("guest",None)):
                with self.subTest(field=field,values=values):
                    link._put(self.folder,"state.json",token=self.control.token,time=self.clock.return_value,
                              message=_LABEL,candidate=_A,metrics={wire:values,"fps":60})
                    self.assertEqual(self.control.status(),_LABEL)
                    self.assertEqual(self.control.selection(),_A)
                    clean = {"fps":60}
                    if result is not None:
                        clean[field] = result
                    self.assertEqual(self.control.metrics,clean)
        named = {"sections":{"teleport":1.5},"faults":{"bonus":3}}
        link._put(self.folder,"state.json",token=self.control.token,time=self.clock.return_value,
                  message=_LABEL,candidate=_A,metrics=dict(named,sections_v1=[2],faults_v1=[4]))
        self.assertEqual(self.control.status(),_LABEL)
        self.assertEqual(self.control.metrics,named)

    def test_full_heartbeat_compacts_sections_and_faults_without_losing_control_fields(self):
        self.clock.return_value = 10000000.12345679
        self.start()
        limit = 2**31-1
        message = "\U0001f642"*360
        self.client.network = "Solo amici online"
        self.client.presence = (limit,1,limit,limit,1020,limit-1,1020,limit-2,1020,limit-3,1020)
        self.client.scene = "external"
        self.client.graphics = (100,15,2)
        self.client.exit_ack = ("a"*32,"refused",0)
        self.client.publish(message,_A)
        envelope = self.state.read_bytes()
        # Fill the remaining space with an opaque payload so the last vector
        # is necessary even if the set of named counters changes in the future.
        fields = (("stats",link.STAT_FIELDS,limit),("costs",link.SERVICE_FIELDS,59999.99),
                  ("faults",link.SERVICE_FIELDS,4),("sections",link.SECTION_FIELDS,59999.99))
        compact = {name+"_v1":[value]*len(keys) for name,keys,value in fields}
        data = {name:dict.fromkeys(keys,value) for name,keys,value in fields}
        compact.update(checks=[65535]*9,extra="")
        compact["extra"] = "x"*(4096-len(envelope)-16-len(link._state_bytes(compact)))
        data.update(checks=compact["checks"],extra=compact["extra"])
        self.client.metrics = data
        self.clock.return_value += 3
        self.client.publish(message,_A)
        raw = self.state.read_bytes()
        self.assertLessEqual(len(raw),4096)
        self.assertEqual(json.loads(raw),dict(json.loads(envelope),time=self.clock.return_value,metrics=compact))
        self.assertEqual(self.control.status(),message)
        self.assertEqual(self.control.metrics,data)
        self.assertEqual(self.control.scene,self.client.scene)
        self.assertEqual(self.control.graphics,self.client.graphics)
        self.assertEqual(self.control.presence,(self.clock.return_value,self.client.presence))
        self.assertEqual(self.control.selection(),_A)
        # Even the shortest representation no longer fits. Preserve the
        # save acknowledgement and roster, clearing the previous metrics.
        self.client.metrics = dict(data,extra=data["extra"]+"x"*32)
        self.clock.return_value += 3
        self.client.publish(message,_A)
        self.assertEqual(json.loads(self.state.read_bytes()),dict(json.loads(envelope),time=self.clock.return_value))
        self.assertEqual(self.control.status(),message)
        self.assertIsNone(self.control.metrics)

    def test_normal_damage_reports_keep_named_metrics_and_invalid_reports_keep_status(self):
        self.start()
        self.client.metrics = dict(stats={"kills":2},costs={"rank":1.25},hits=[1,[0]*10,None,None,None])
        self.show()
        self.assertEqual(json.loads(self.state.read_bytes())["metrics"],self.client.metrics)
        for invalid in ({"hits":[float("nan")]},{"hits":["x"*3000],"stats":{"kills":2},"costs":{"rank":1}}):
            self.clock.return_value += 3
            self.client.metrics = invalid
            self.show()
            self.assertIsNone(self.control.metrics)

    def test_four_damage_rows_keep_their_details_when_only_compact_timings_fit(self):
        self.start()
        limit = 2**31-1
        self.client.network = "Solo amici online"
        self.client.presence = (limit,1,limit,limit,1020,limit-1,1020,limit-2,1020,limit-3,1020)
        self.client.scene = "external"
        self.client.graphics = (100,15,2)
        self.client.exit_ack = ("a"*32,"refused",0)
        message = "\U0001f642"*360
        self.client.publish(message,_A)
        budget = link._STATE_LIMIT-len(self.state.read_bytes())-20
        peak = [100000,20000,20000,20000,10000,limit,limit,limit,1020,20000,15000,100000,15000,6,10]
        sample = dict(hits=[2]+[peak]*4,extra="",**dict.fromkeys(link._TIMINGS,120.5))
        sample["extra"] = "x"*(budget-len(link._state_bytes(sample))+50)
        self.client.metrics = sample
        self.clock.return_value += 3
        self.client.publish(message,_A)
        blob = self.state.read_bytes()
        self.assertLessEqual(len(blob),4096)
        self.assertIn("timings_v1",json.loads(blob)["metrics"])
        self.assertNotIn("timings_v1",sample)
        self.assertEqual(self.control.status(),message)
        self.assertEqual(self.control.metrics,sample)
        self.assertEqual(self.control.presence,(self.clock.return_value,self.client.presence))
        self.assertEqual(self.control.graphics,self.client.graphics)
        self.assertEqual(self.control.selection(),_A)

    def test_compact_timings_cannot_inject_fields_or_override_named_values(self):
        self.start()
        vector = [False,"value",None,-1,120001,100.,1.25]+[None]*(len(link._TIMINGS)-7)
        for values,expected in ((vector,{"mod_ms":3.,"drop_ms":1.25}),
                                (vector[:-1],{"mod_ms":3.}),("bad",{"mod_ms":3.})):
            link._put(self.folder,"state.json",token=self.control.token,time=self.clock.return_value,
                      message=_LABEL,candidate=_A,metrics=dict(timings_v1=values,mod_ms=3.))
            self.assertEqual(self.control.status(),_LABEL)
            self.assertEqual(self.control.metrics,expected)

    def test_short_counter_vector_tolerates_absent_values_and_cannot_override_status(self):
        self.start()
        first,_,_,fourth = link.STAT_FIELDS[:4]
        for vector,expected in (([3,None,True,7],{first:3,fourth:7}),([0],{first:0}),
                                (["secret",-1,2**31],{}),([1]*100,None),("secret",None)):
            link._put(self.folder,"state.json",token=self.control.token,time=self.clock.return_value,
                      message=_LABEL,candidate=_A,metrics={"stats_v1":vector})
            self.assertEqual(self.control.status(),_LABEL)
            self.assertEqual(self.control.selection(),_A)
            self.assertEqual(self.control.metrics.get("stats"),expected)
            self.assertNotIn("stats_v1",self.control.metrics)

    def test_pair_persists_only_fingerprint_and_forget_requires_stop(self):
        self.start()
        self.show()
        self.control.pair(_A)
        self.assertFalse(self.control.selection())
        self.assertTrue(self.control.bound())
        self.assertEqual(self.client.expected(), _A)
        self.assertEqual(json.loads(self.character.read_bytes()),
                         {"format": link._RECORD, "save": _A})
        with self.assertRaises(ValueError):
            self.control.forget()
        self.control.end()
        self.assertFalse(self.client.connected())
        self.assertFalse(self.control.selection())
        fresh = link.Control()
        self.assertTrue(fresh.bound())
        fresh.forget()
        self.assertFalse(self.client.expected())
        self.assertFalse(fresh.bound())

    def test_matching_hash_alone_without_display_cannot_pair(self):
        self.start()
        self.client.publish(_LABEL, _A)
        self.assertFalse(self.control.selection())
        with self.assertRaises(ValueError):
            self.control.pair(_A)
        self.assertFalse(self.character.exists())

    def test_startup_grace_ends_on_first_report_or_timeout(self):
        self.start()
        self.assertIn("in avvio", self.control.status())
        self.clock.return_value += 30
        self.assertIn("non risponde", self.control.status())
        self.control.end()
        self.client = link.Client(self.folder)
        self.start()
        self.show()
        self.clock.return_value += 8
        self.assertIn("non risponde", self.control.status())

    def test_changed_selection_during_confirmation_is_rejected(self):
        self.start()
        self.show()
        chosen = self.control.selection()
        self.client.publish(_LABEL, _B)
        # A heartbeat changed before the monitor redisplayed the selection.
        with self.assertRaises(ValueError):
            self.control.pair(chosen)
        # The monitor refreshed while an earlier confirmation was still open.
        self.assertEqual(self.control.status(), _LABEL)
        self.assertEqual(self.control.selection(), _B)
        with self.assertRaises(ValueError):
            self.control.pair(chosen)
        self.assertFalse(self.character.exists())
        self.control.pair(_B)
        self.assertEqual(self.client.expected(), _B)

    def test_bound_character_never_replaced_by_a_different_candidate(self):
        self.start()
        self.show()
        self.control.pair(_A)
        original = self.character.read_bytes()
        self.client.publish(_LABEL, _B)
        self.control.status()
        with self.assertRaises(ValueError):
            self.control.pair(_B)
        self.assertEqual(self.character.read_bytes(), original)

    def test_heartbeat_timeout_future_and_malformed_timestamps(self):
        self.start()
        self.show()
        self.clock.return_value += 7
        self.assertEqual(self.control.status(), _LABEL)
        self.clock.return_value += .01
        with self.assertRaises(ValueError):
            self.control.pair(_A)
        self.assertNotEqual(self.control.status(), _LABEL)
        self.assertFalse(self.control.selection())
        for stamp in (self.clock.return_value + 1, None, "107", True):
            with self.subTest(stamp=stamp):
                link._put(self.folder, "state.json", token=self.control.token,
                          time=stamp, message=_LABEL, candidate=_A)
                self.assertNotEqual(self.control.status(), _LABEL)
                self.assertFalse(self.control.selection())
        self.assertFalse(self.character.exists())

    def test_identical_heartbeat_rate_limit_and_immediate_changes(self):
        self.start()
        with patch.object(link, "_put", wraps=link._put) as put:
            self.client.publish("  Uno\n due \t tre  ", _A)
            self.assertEqual(self.control.status(), "Uno due tre")
            self.clock.return_value += 2.9
            self.client.publish("Uno due tre", _A)
            self.assertEqual(put.call_count, 1)
            self.clock.return_value += .1
            self.client.publish("Uno due tre", _A)
            self.assertEqual(put.call_count, 2)
            self.client.publish("Uno due tre", _B)
            self.assertEqual(put.call_count, 3)
            self.client.publish("è" * 500, _B)
            self.assertEqual(self.control.status(), "è" * 360)
            self.assertEqual(put.call_count, 4)

    def test_reader_holding_state_does_not_lose_heartbeat_or_replay_stale_candidate(self):
        self.start()
        self.show()
        previous = self.state.read_bytes()
        self.clock.return_value += .6
        # A normal Windows reader does not share delete access with os.replace.
        with self.state.open("rb") as reader:
            self.client.publish("Altro salvataggio", _B)
            self.assertEqual(reader.read(), previous)
        self.assertEqual(self.state.read_bytes(), previous)
        self.assertEqual(self.client.written, 100.)
        self.assertFalse(list(self.folder.glob("*.tmp")))
        self.clock.return_value += .6
        self.client.metrics = {"players":2}
        self.show()
        self.assertEqual(self.client.written, self.clock.return_value)
        self.assertEqual(self.control.metrics, {"players":2})

    def test_replace_conflicts_have_a_finite_budget_reset_by_a_successful_write(self):
        self.start()
        for digest in (_A, _B):
            with patch.object(link.os, "replace", side_effect=PermissionError()) as replace:
                for _ in range(link.MAX_BUSY_POLLS):
                    self.clock.return_value += .6
                    self.client.publish(_LABEL, digest)
                self.assertEqual(replace.call_count, link.MAX_BUSY_POLLS)
                if digest == _B:
                    with self.assertRaises(PermissionError):
                        self.client.publish(_LABEL, digest)
            self.assertFalse(list(self.folder.glob("*.tmp")))
            self.show(digest)

    def test_unrelated_state_errors_and_pairing_conflicts_still_propagate(self):
        self.start()
        self.show()
        for error in (OSError("disk"), ValueError("invalid")):
            with patch.object(link, "_put", side_effect=error), self.assertRaises(type(error)):
                self.client.publish(_LABEL, _B)
        with patch.object(link.os, "replace", side_effect=PermissionError()):
            with self.assertRaises(PermissionError):
                self.control.pair(_A)
        self.assertFalse(self.control.bound())

    def test_malformed_candidate_or_status_is_not_selectable(self):
        self.start()
        for msg, digest in ((_LABEL, None), (_LABEL, 42), (_LABEL, _A.upper()),
                            (_LABEL, _A[:-1]), (_LABEL, "../path"), ("", _A),
                            ("abc\x00def", _A), (True, _A), ("x" * 361, _A)):
            with self.subTest(message=msg, candidate=digest):
                link._put(self.folder, "state.json", token=self.control.token,
                          time=self.clock.return_value, message=msg, candidate=digest)
                self.control.status()
                self.assertFalse(self.control.selection())
                with self.assertRaises(ValueError):
                    self.control.pair(digest)
        self.assertFalse(self.character.exists())

    def test_session_requires_valid_pid_before_start(self):
        for pid in (True, 1.0, None, -1, 0, 2**32, "1234"):
            with self.subTest(pid=pid):
                with self.assertRaises(ValueError):
                    self.control.start(pid)
                self.assertFalse(self.session.exists())
                self.assertFalse(self.control.token)
        self.start()
        before = self.session.read_bytes()
        with self.assertRaises(ValueError):
            self.control.start(self.game)
        self.assertEqual(self.session.read_bytes(), before)

    def test_client_rejects_wrong_pid_or_invalid_record_even_with_live_event(self):
        self.start()
        for pid in (self.game + 1, str(self.game), float(self.game), None, True):
            with self.subTest(pid=pid):
                link._put(self.folder, "session.json", token=self.control.token, game=pid)
                self.assertFalse(self.client.connected())
        for token in ("", None, True, 123, "g" * 32, "../other"):
            with self.subTest(token=token):
                link._put(self.folder, "session.json", token=token, game=self.game)
                self.assertFalse(link.Client(self.folder).connected())

    def test_stale_session_file_without_event_cannot_reconnect(self):
        self.start()
        original = self.session.read_bytes()
        self.control.end()
        self.session.write_bytes(original)
        self.assertFalse(self.client.connected())
        self.assertFalse(link.Client(self.folder).connected())

    def test_duplicate_event_cannot_replace_live_monitor(self):
        self.start()
        with self.assertRaises(ValueError):
            link._event(self.control.token, create=True)
        self.assertTrue(self.client.connected())
        token = self.control.token
        self.control.end()
        self.assertFalse(link._event(token))

    def test_old_client_and_state_cannot_follow_a_restarted_session(self):
        self.start()
        old = self.control.token
        self.show()
        self.control.end()
        self.control.start(self.game)
        self.assertNotEqual(self.control.token, old)
        self.assertFalse(self.client.connected())
        self.assertNotEqual(self.control.status(), _LABEL)
        self.assertFalse(self.control.selection())
        with self.assertRaises(ValueError):
            self.control.pair(_A)
        fresh = link.Client(self.folder)
        self.assertTrue(fresh.connected())
        fresh.publish(_LABEL, _B)
        self.assertEqual(self.control.status(), _LABEL)
        self.assertEqual(self.control.selection(), _B)

    def test_lost_token_disarms_without_erasing_replacement_session(self):
        self.start()
        self.show()
        link._put(self.folder, "session.json", token="f" * 32)
        replacement = self.session.read_bytes()
        with self.assertRaises(ValueError):
            self.control.pair(_A)
        self.assertNotEqual(self.control.status(), _LABEL)
        self.control.end()
        self.assertEqual(self.session.read_bytes(), replacement)
        self.assertFalse(self.character.exists())

    def test_invalid_or_unrelated_record_never_overwritten(self):
        link._root(create=True)
        for payload in (b"", b"{", b"[]", b'{"format":"foreign"}', b"x" * 2049):
            with self.subTest(payload=payload[:32]):
                self.session.write_bytes(payload)
                with self.assertRaises(ValueError):
                    self.control.start(self.game)
                self.assertFalse(self.control.token)
                self.assertEqual(self.session.read_bytes(), payload)

    def test_failed_publication_releases_event(self):
        raw = os.urandom(16)
        with patch.object(link.os, "urandom", return_value=raw), \
                patch.object(link, "_put", side_effect=OSError("test")):
            with self.assertRaises(OSError):
                self.control.start(self.game)
        self.assertFalse(link._event(raw.hex()))
        self.assertFalse(self.control.token)

    def test_invalid_saved_fingerprint_kept_for_manual_review(self):
        self.start()
        self.show()
        link._put(self.folder, "character.json", save="../other")
        before = self.character.read_bytes()
        for action in (self.control.bound, self.client.expected, lambda: self.control.pair(_A)):
            with self.assertRaises(ValueError):
                action()
        self.control.end()
        with self.assertRaises(ValueError):
            self.control.forget()
        self.assertEqual(self.character.read_bytes(), before)

    def test_failed_replace_leaves_no_temporary_file_or_half_pair(self):
        self.start()
        self.show()
        with patch.object(link.os, "replace", side_effect=OSError("test")):
            with self.assertRaises(OSError):
                self.control.pair(_A)
        self.assertFalse(self.control.bound())
        self.assertFalse(list(self.folder.glob("*.tmp")))
        self.control.pair(_A)
        self.assertEqual(self.client.expected(), _A)

    def test_other_local_profile_cannot_see_or_change_binding(self):
        self.start()
        self.show()
        self.control.pair(_A)
        self.control.end()
        other = self.root / "other-user"
        other.mkdir()
        with patch.dict(os.environ, LOCALAPPDATA=str(other)):
            different = link.Control()
            self.assertFalse(different.bound())
            different.forget()
            self.assertFalse(list(other.iterdir()))
        self.assertTrue(self.control.bound())
