"""Simulate an isolated Monitor session. Never contact a running game."""
from hashlib import sha256
import os
from pathlib import Path
import sys
import tempfile
from threading import Event
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"app"))
import server_handoff as handoff
import server_link as link


class HandoffTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        exe = root / "BL2-Mod-Server-0.9.11.exe"
        exe.write_bytes(b"MZold")
        self.target = root / "BL2-Mod-Server-0.9.12.exe"
        self.target.write_bytes(b"MZnew")
        self.enterContext(patch.dict(os.environ,LOCALAPPDATA=str(root),BL2_MONITOR_EXE=str(exe)))
        self.t = 100.
        for m in (handoff,link):
            self.enterContext(patch.object(m,"monotonic",side_effect=lambda:self.t))
        self.enterContext(patch.object(link,"_event",return_value=True))
        self.enterContext(patch.object(link,"_close"))
        self.close = self.enterContext(patch.object(handoff.server_background,"close_saved_game"))
        self.baseline = self.enterContext(patch.object(handoff.save_backup,"exit_baseline"))
        self.backup = self.enterContext(patch.object(handoff.save_backup,"exit_backup",return_value="copy.zip"))
        self.control = link.Control()
        self.addCleanup(self.control.end)
        self.update = handoff.Update(self.control,"0.9.11",Event(),lambda s:None)
        self.pid = os.getpid()
        self.update.started(self.pid)
        self.root = self.control.folder
        self.group = (2,1,0,0,0,0,0,0,0,0,0)
        self.guest = (2,1,0,1,72,0,0,0,0,0,0)
        self.client = link.Client(self.root)
        self.assertTrue(self.client.connected())
        link._put(self.root,"character.json",save="a"*64)
        self.nonce = "b"*32
        self.req = dict(token=self.control.token,game=self.pid,nonce=self.nonce,time=self.t,
                        version="0.9.12",digest=sha256(b"MZnew").hexdigest(),zone=2)
        self.client.presence = self.group
        self.client.publish("Online")

    def begin(self, **changes):
        link._put(self.root,"update.json",**dict(self.req,**changes))
        self.update.poll(self.pid,None)
        self.assertTrue(self.client.connected())

    def ack(self,kind="menu",slot=1,nonce=None):
        self.t += 1
        self.client.presence = None
        self.client.exit_ack = (nonce or self.nonce,kind,slot)
        self.client.publish("Esito")
        self.update.poll(self.pid,None)

    def result(self):
        return link._get(self.root,"update-result.json").get("status")

    def test_watchdog_requires_same_heartbeat_and_no_update(self):
        self.t += 320
        self.assertEqual(self.update.freeze_sample(self.pid),(self.control.token,100.0))
        self.assertIsNone(self.update.freeze_sample(self.pid+1))
        self.update.pending = self.nonce
        self.assertIsNone(self.update.freeze_sample(self.pid))
        self.update.pending = None
        self.update.stop.set()
        self.assertIsNone(self.update.freeze_sample(self.pid))
        self.update.stop.clear()
        link._put(self.root,"state.json",token="9"*32,time=100.)
        self.assertIsNone(self.update.freeze_sample(self.pid))

    def test_watchdog_ignores_menu_and_requests(self):
        self.begin()
        self.assertIsNone(self.update.freeze_sample(self.pid))
        self.ack()
        self.assertIsNone(self.update.freeze_sample(self.pid))

    def test_only_after_verified_zip_fresh_menu_and_exit_zero(self):
        self.begin()
        self.assertEqual(self.client.take_exit(self.group),self.nonce)
        self.assertIsNone(self.client.take_exit(self.group))
        self.ack("saving")
        self.backup.assert_not_called()
        self.ack()
        self.backup.assert_called_once_with(self.baseline.return_value,1)
        self.close.assert_not_called()
        self.update.poll(self.pid,None)
        self.close.assert_not_called()
        self.ack()
        self.ack()
        self.close.assert_called_once_with(self.pid)
        self.assertIsNone(self.result())
        self.update.poll(self.pid,0)
        self.assertEqual(self.result(),"ready")
        self.assertTrue(self.update.finished)

    def test_never_arm_from_guest_or_different_map(self):
        for presence in (self.guest,(3,*self.group[1:]),None):
            self.t+=1
            self.client.presence = presence
            self.client.publish(str(self.t))
            self.begin(nonce=os.urandom(16).hex())
            self.assertEqual(self.result(),"busy")
            self.assertIsNone(self.client.take_exit(self.group))
        self.baseline.assert_not_called()

    def test_join_between_monitor_and_game_checks_invalidates_request(self):
        self.begin()
        self.assertIsNone(self.client.take_exit(self.guest))
        self.assertIsNone(self.client.take_exit(self.group))
        self.assertEqual(self.client.exit_ack[1],"refused")
        self.ack("refused",0)
        self.assertEqual(self.result(),"busy")
        self.close.assert_not_called()

    def test_no_update_for_same_or_older_or_changed_file(self):
        for version in ("0.9.11","0.9.10","../0.9.20","0.9.12"):
            self.begin(nonce=os.urandom(16).hex(),version=version,digest="e"*64)
            self.assertEqual(self.result(),"failed")
            self.assertIsNone(self.client.take_exit(self.group))
        self.baseline.assert_not_called()

    def test_invalid_session_or_expired(self):
        for change in (dict(token="0"*32),dict(game=self.pid+1),dict(time=30),dict(time=150)):
            self.begin(**change)
            self.assertIsNone(self.client.take_exit(self.group))
        self.baseline.assert_not_called()
        self.begin()
        self.t+=5
        self.assertIsNone(self.client.take_exit(self.group))

    def test_save_failure_blocks_close(self):
        self.begin()
        self.backup.side_effect = ValueError
        self.ack()
        self.ack()
        self.close.assert_not_called()
        self.assertEqual(self.result(),"failed")

    def test_lost_menu_after_copy(self):
        self.begin()
        self.ack()
        self.ack("failed")
        self.close.assert_not_called()
        self.assertEqual(self.result(),"failed")

    def test_stale_menu_or_unrelated_ack_does_not_close(self):
        self.begin()
        self.ack(nonce="3"*32)
        self.backup.assert_not_called()
        self.ack()
        self.t+=9
        self.update.poll(self.pid,None)
        self.close.assert_not_called()
        self.assertEqual(self.result(),"failed")

    def test_abnormal_exit_is_never_ready(self):
        self.begin()
        self.ack()
        self.ack()
        self.update.poll(self.pid,0xc0000409)
        self.assertFalse(self.update.finished)
        self.assertEqual(self.result(),"failed")

    def test_stop_never_closes(self):
        self.begin()
        self.ack()
        self.update.stop.set()
        self.ack()
        self.close.assert_not_called()
