from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
import server_network as sn
from ingame.pacing import Pacing


class NetworkTests(unittest.TestCase):
    def setUp(self):
        self.clock = self.enterContext(patch.object(sn.time,"monotonic",return_value=100.))
        self.write = self.enterContext(patch.object(sn,"_append"))
        self.s = sn.Network()

    def read(self,ping=44,*,tag=1,zone=1,valid=1,refresh=0,step=3,mode="Pubblica online",pid=312):
        self.clock.return_value += step
        packet = (zone,valid,refresh,tag,ping,0,0,0,0,0,0)
        return self.s.poll(pid,(self.clock.return_value,packet),mode)

    def test_occupied_without_latency_is_not_a_vacancy(self):
        row = self.read(0)
        self.assertEqual(row["peers"][0]["quality"],"Senza dato")
        self.assertTrue(row["peers"][0]["occupied"])
        self.assertIsNone(row["peers"][0]["now"])
        self.assertFalse(row["peers"][1]["occupied"])
        self.assertIn("2/5",row["detail"])
        self.assertNotIn("312",str(row))

    def test_ping_times_dedup_and_percentiles(self):
        self.read(4)
        for i in range(50):
            row = self.read(4,step=0)
        self.assertEqual(row["peers"][0]["samples"],1)
        for i in range(2,21):
            row = self.read(4*i)
        peer = row["peers"][0]
        self.assertEqual((peer["samples"],peer["now"],peer["median"],peer["p95"],peer["delta"]),
                         (20,80,42,76,4))
        self.assertEqual(peer["seconds"],57)
        self.assertEqual(peer["quality"],"Regolare")
        self.read(0)
        self.assertIsNone(self.read()["peers"][0]["delta"])

    def test_four_distinct_peers_and_full_lobby(self):
        row = self.s.poll(312,(100.,(1,1,0,1,88,2,0,3,164,4,36)),"Solo amici online")
        self.assertEqual(row["label"],"Lobby completa")
        self.assertEqual([p["now"] for p in row["peers"]],[88,None,164,36])
        self.assertIn("5/5",row["detail"])
        self.assertEqual(len(row["events"]),5)

    def test_scale_and_recover(self):
        for ping in (28,108,36):
            row = self.read(ping)
        self.assertEqual(row["peers"][0]["quality"],"Variabile")
        for ping in (164,152,160):
            row = self.read(ping)
        self.assertEqual(row["peers"][0]["quality"],"Ping alto")
        for i in range(120):
            row = self.read(44)
        self.assertEqual(row["peers"][0]["quality"],"Regolare")
        self.assertEqual(row["peers"][0]["samples"],60)
        self.assertEqual(row["peers"][0]["p95"],44)

    def test_absence_requires_confirmation(self):
        self.read()
        self.assertIsNone(self.read(0,tag=0)["peers"][0]["occupied"])
        row = self.read(80)
        self.assertFalse(any("libero" in msg for msg in row["events"]))
        self.assertEqual(row["peers"][0]["samples"],2)
        self.read(0,tag=0)
        row = self.read(0,tag=0)
        self.assertFalse(row["peers"][0]["occupied"])
        self.assertIn("causa non confermata",row["events"][0])
        self.assertNotIn("volontaria",str(row))
        self.assertIn("aggiornamento",self.read(0,tag=0,refresh=1)["events"][0])

    def test_slot_replacement_reset_and_no_cross_person_delta(self):
        self.read(400)
        row = self.read(32,tag=2)
        self.assertEqual(row["peers"][0]["median"],32)
        self.assertIsNone(row["peers"][0]["delta"])
        self.assertIn("ingresso",row["events"][0])
        self.assertIn("libero",row["events"][1])

    def test_gap_and_travel_are_not_logouts(self):
        self.read()
        self.read(zone=2,tag=2)
        self.clock.return_value += 15
        missing = self.s.poll(312,None,"")
        self.assertIsNone(missing["peers"][0]["occupied"])
        row = self.read(0,tag=0,zone=2)
        self.assertFalse(any("libero" in call.args[0] for call in self.write.call_args_list))
        self.assertIn("Ripresa",row["events"][0])

    def test_invalid_samples_never_read_as_empty(self):
        for sample in (None,(101.,[1]*11),(90.,[1]*11),(100.,[1]*11),(100.,[1]*2)):
            row = self.s.poll(312,sample,"Pubblica online")
            self.assertIsNone(row["peers"][0]["occupied"])
        self.assertIsNone(self.read(mode="not acceptable")["peers"][0]["occupied"])

    def test_repair_after_repeated_inconsistency(self):
        for i in range(6):
            row = self.read(valid=0)
        self.assertIn("Verifica",row["label"])
        self.assertEqual(sum("Verificare" in msg for msg in row["events"]),1)
        self.assertIn("ripristinati",self.read()["events"][0])

    def test_crash_and_restart(self):
        self.read()
        self.s.crash(0xC0000409)
        self.s.poll(None,None,"")
        row = self.read(0,pid=726,tag=0)
        self.assertIn("0xC0000409",str(row))
        self.assertIn("ripristinata",row["events"][0])
        self.assertNotIn("libero",str(row))
        self.assertFalse(row["peers"][0]["occupied"])

    def test_logging_problem_cannot_stop_tracking(self):
        self.write.side_effect = PermissionError
        row = self.read()
        self.assertIn("registro non disponibile",row["detail"])
        self.assertTrue(row["peers"][0]["occupied"])

    def test_pacing_uses_verified_seats_or_existing_order(self):
        p = Pacing()
        self.assertEqual(p.peers([(88,16)],[None,88,None,None])[1],[16,None])
        self.assertEqual(p.peers([(88,32)],[None,997,None,None])[1],[32,16])
        self.assertEqual(p.peers([(44,96)],[None,44,None,None])[1],[96,None])


class LogTests(unittest.TestCase):
    def test_bounded_log_rotation_and_protection(self):
        with TemporaryDirectory() as tmp, patch.object(sn.server_link,"_root",return_value=Path(tmp)):
            f = Path(tmp)/"sessioni.log"
            sn._append("Test")
            self.assertIn(b"Test",f.read_bytes())
            f.write_bytes(sn._HEADER+b"x"*(256*1024))
            previous = Path(tmp)/"sessioni.precedenti.log"
            previous.write_bytes(b"user")
            with self.assertRaises(ValueError):
                sn._append("Blocca")
            self.assertEqual(previous.read_bytes(),b"user")
            previous.write_bytes(sn._HEADER)
            sn._append("Nuovo")
            self.assertIn(b"Nuovo",f.read_bytes())
            self.assertGreater(previous.stat().st_size,256*1024)
