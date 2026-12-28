"""Synthetic crash codes and temporary files only. No actual Steam or BL2 session."""
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"app"))
import server_link as link
import server_watch as watch
from test_server_watch import Fixture


_CODE = 0xC0000409
_STAMP = datetime(2026, 12, 28, 11, 18, 53, tzinfo=timezone.utc)


def line(age, text, level="INFO"):
    at = (_STAMP-timedelta(seconds=age)).strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]
    return f"{at}Z   154a    ~ sdk_mods\\private.py@17  {level}| BL2 Mod | {text}\n"


def unsafe_file(path, *, links=1, flags=0):
    # Exercise the actual pre-open safety checks even in sandboxes that
    # disallow creating links. All unrelated paths still use their real stat.
    original = Path.lstat
    info = SimpleNamespace(st_nlink=links, st_file_attributes=flags, st_mode=original(path).st_mode)
    return patch.object(Path,"lstat",lambda self:info if self==path else original(self))


class CrashHistoryTests(unittest.TestCase):
    def setUp(self):
        self.temp = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.enterContext(patch.dict(os.environ,LOCALAPPDATA=str(self.temp)))
        self.root = link._root(True)
        self.folder = self.root / "Arresti"
        self.exe = self.temp / "Binaries" / "Win32" / "Borderlands2.exe"
        self.sdk = self.exe.parent / "Plugins" / "unrealsdk.log"
        self.sdk.parent.mkdir(parents=True)
        self.exe.write_bytes(b"fixture")
        self.enterContext(patch.object(watch,"monotonic",return_value=100.))
        clock = self.enterContext(patch.object(watch,"datetime",wraps=datetime))
        clock.now.return_value = _STAMP
        self.info = dict(zone="private_P",end=96.,peak_at=93.,seconds=10.,fps=59.5,
                         peak_ms=109.,slow=1,mod_ms=9.,drop_ms=.7,worker_ms=12.,
                         players=2,ai=13,ping_ms=168,hostiles=9,playing=1,fighting=1,
                         pressure=0,player="private",stats=dict(kills=5,guest="secret"))
        self.bind()

    def bind(self, pid=62166, token="a"*32, time=99.):
        link._put(self.root,"session.json",game=pid,token="a"*32)
        link._put(self.root,"state.json",token=token,time=time,metrics=self.info,
                  message="private",candidate="c"*64)

    def save(self):
        return self.folder / watch._save_crash(self.exe,62166,_CODE,60.)

    def test_preserves_only_whitelisted_numbers_categories_and_local_time(self):
        self.sdk.write_text("".join([line(31,"Lobby | old"),line(18,"Lobby | private"),
            line(13,"secret"),line(5,"Coda bonus sospesa | secret","WARN"),
            line(1,"Teleport ospiti | guest ID"),line(-1,"Lobby | future")]),encoding="utf-8")
        path = self.save()
        raw = path.read_text(encoding="utf-8")
        for forbidden in ("private","secret","guest ID","62166","a"*32,"c"*64,"bifrost"):
            self.assertNotIn(forbidden,raw)
        record = json.loads(raw)
        self.assertEqual(datetime.fromisoformat(record["ora"]),_STAMP)
        self.assertEqual(record["codice"],"0xC0000409")
        self.assertIn("non identifica",record["nota"])
        self.assertEqual(record["eventi"],[
            dict(secondi_prima=18,livello="INFO",categoria="Lobby"),
            dict(secondi_prima=5,livello="WARN",categoria="Coda bonus sospesa"),
            dict(secondi_prima=1,livello="INFO",categoria="Teleport ospiti")])
        self.assertEqual(record["campione"]["secondi_prima"],4.)
        self.assertEqual(record["campione"]["hostiles"],9)
        self.assertEqual(record["campione"]["ping_ms"],168)
        self.assertNotIn("zone",record["campione"])

    def test_recent_join_is_distinct_from_previous_performance_sample(self):
        token = "a"*32
        link._put(self.root,"session.json",game=62166,token=token,version="0.10.1")
        seats = [99,1,12,843221,48,513533,60,0,0,0,0]
        link._put(self.root,"state.json",token=token,time=99.,metrics=self.info,
                  seats=seats,scene="paused")
        self.sdk.write_text(line(3,"Lobby | Host separato. Ospiti nella squadra principale 2/4.")+
                            line(2,"Chat vocale · filtro non confermato per tutti. Riprovo.")+
                            line(1,"Chat vocale · filtro verificato sull’host per 3 giocatori."),
                            encoding="utf-8")
        raw = self.save().read_text(encoding="utf-8")
        for secret in ("843221","513533",token,"private"):
            self.assertNotIn(secret,raw)
        report = json.loads(raw)
        self.assertEqual(report["ultima_lettura"],dict(ospiti=2,squadre_confermate=True,
                         versione="0.10.1",scena="paused",secondi_prima=1.))
        self.assertEqual(report["campione"]["players"],2)
        self.assertEqual([e["stato"] for e in report["eventi"]],
                         ["ospiti 2","in attesa","verificato"])

    def test_transition_without_metrics_and_untrusted_details(self):
        link._put(self.root,"session.json",game=62166,token="a"*32,version="private")
        link._put(self.root,"state.json",token="a"*32,time=99.,scene="private",
                  seats=[1,1,0,8,20,8,20,0,0,0,0])
        self.sdk.write_text(line(1,"Lobby | Host separato. Ospiti nella squadra principale 2/4. private"),
                            encoding="utf-8")
        data = self.save().read_bytes()
        self.assertNotIn(b"private",data)
        record = json.loads(data)
        self.assertEqual(record["ultima_lettura"],{"secondi_prima":1.})
        self.assertIsNone(record["campione"])
        self.assertNotIn("stato",record["eventi"][0])
        self.bind(token="b"*32)
        self.assertNotIn("ultima_lettura",json.loads(self.save().read_bytes()))

    def test_stale_mismatched_missing_and_untrusted_metrics_are_not_saved(self):
        for args in (dict(pid=11),dict(token="b"*32),dict(time=101.),dict(time=70.)):
            self.bind(**args)
            self.assertIsNone(json.loads(self.save().read_bytes())["campione"])
        self.bind()
        self.assertIsNone(watch._last_sample(self.root,62166,97.,100.))
        self.assertIsNone(watch._last_sample(self.root,62166,50.,127.))
        self.info.update(fps=99999)
        self.bind()
        self.assertIsNone(json.loads(self.save().read_bytes())["campione"])
        self.assertIsNone(json.loads(self.save().read_bytes())["eventi"])

    def test_skips_prior_launch_and_large_or_linked_logs_without_losing_report(self):
        self.sdk.write_text(line(15,"Lobby") + line(4,"Teleport ospiti"),encoding="utf-8")
        self.assertEqual(len(watch._recent_events(self.exe,_STAMP,6)),1)
        self.sdk.write_bytes(b"1"*(2*1024*1024+1))
        self.assertIsNone(json.loads(self.save().read_bytes())["eventi"])
        self.sdk.write_text(line(3,"Lobby"),encoding="utf-8")
        with unsafe_file(self.sdk,flags=0x400):
            record = json.loads(self.save().read_bytes())
        self.assertIsNone(record["eventi"])
        self.assertEqual(record["campione"]["players"],2)

    def test_archive_rotation_has_fixed_slots_and_limits_recent_events(self):
        self.sdk.write_text("".join(line(n,"Coda bonus sospesa | private","ERROR")
                                    for n in range(29,0,-1)),encoding="utf-8")
        for _ in range(watch._REPORTS+3):
            path = self.save()
            self.assertLessEqual(path.stat().st_size,2048)
        files = list(self.folder.iterdir())
        self.assertEqual(len(files),watch._REPORTS)
        self.assertEqual(sorted(json.loads(p.read_bytes())["progressivo"] for p in files),
                         list(range(4,watch._REPORTS+4)))
        record = json.loads(path.read_bytes())
        self.assertEqual([e["secondi_prima"] for e in record["eventi"]],list(range(8,0,-1)))

    def test_foreign_or_linked_files_in_report_slots_remain_untouched(self):
        self.folder.mkdir()
        path = self.folder/"arresto-01.json"
        for data in (b"other",b'{"format":"bl2-host-1"}',
                     b'{"format":"bl2-host-1","tipo":"bl2-arresti-1","progressivo":2}'):
            path.write_bytes(data)
            with self.assertRaises(ValueError):
                self.save()
            self.assertEqual(path.read_bytes(),data)
        path.write_text("keep",encoding="utf-8")
        with unsafe_file(path,links=2), self.assertRaises(ValueError):
            self.save()
        self.assertEqual(path.read_text(encoding="utf-8"),"keep")

    def run_fixture(self, exits):
        win = Fixture()
        win.game_path = self.exe
        win.exits = exits
        messages = []
        def started(pid):
            self.bind(pid=pid)
        def ended():
            link._put(self.root,"session.json",token="")
        with patch.object(watch,"_Windows",return_value=win),patch.object(watch,"_check_game"), \
             patch.object(watch,"_steam_exe",return_value=self.exe.parents[2]/"Steam.exe"), \
             patch.object(watch,"_launch",side_effect=win.launch), \
             patch.object(watch,"monotonic",side_effect=lambda:60.+win.now), \
             patch("test_server_watch._STEAM",self.exe.parents[2]/"Steam.exe"):
            result = watch.watch(self.exe,win,messages.append,on_started=started,on_ended=ended)
        return result, messages, win

    def test_crashes_reported_before_end_and_including_final_restart_limit(self):
        # Use _observe directly to check the ordering of storage and token release.
        win = Mock()
        win.exit_code.return_value = _CODE
        win.is_set.return_value = False
        end = lambda:link._put(self.root,"session.json",token="")
        result = watch._observe(win,1,62166,win,Mock(),None,end,self.exe,60.)
        self.assertEqual(result,_CODE)
        report = json.loads((self.folder/"arresto-01.json").read_bytes())
        self.assertEqual(report["campione"]["players"],2)
        self.assertEqual(link._get(self.root,"session.json")["token"],"")
        ok, messages, win = self.run_fixture([_CODE]*4)
        self.assertFalse(ok)
        self.assertEqual(win.waits,[15,45,120])
        self.assertIn("limite",messages[-1])
        self.assertEqual(messages.count(watch._FAST_FAIL),4)
        self.assertEqual(len(list(self.folder.iterdir())),5)

    def test_storage_failure_does_not_interrupt_restart_or_expose_exception(self):
        with patch.object(watch,"_save_crash",side_effect=OSError("private")) as save:
            ok, messages, win = self.run_fixture([_CODE,0])
            self.assertTrue(ok)
            self.assertEqual(win.waits,[15])
            self.assertIn("Rapporto di arresto non disponibile.",messages)
            self.assertNotIn("private",str(messages))
            save.assert_called_once()
            ok, messages, win = self.run_fixture([1])
            self.assertFalse(ok)
            save.assert_called_once()
