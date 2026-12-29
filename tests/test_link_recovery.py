"""Exercise the real status writer without a game, host files or network."""
import os
from pathlib import Path
from queue import Queue
import sys
from tempfile import TemporaryDirectory
from threading import get_ident
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
import server_link as link


@unittest.skipUnless(os.name == "nt", "Requires local Windows events.")
class LinkRecoveryTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.enterContext(patch.dict(os.environ, LOCALAPPDATA=str(root)))
        self.clock = self.enterContext(patch.object(link, "monotonic", return_value=100.))
        self.monitor = link.Control()
        self.monitor.start(os.getpid())
        self.addCleanup(self.monitor.end)
        self.folder = self.monitor.folder
        self.session = self.folder / "session.json"
        self.state = self.folder / "state.json"
        self.client = link.Client(self.folder, background=True)
        self.assertTrue(self.client.connected())
        self.completed = Queue()
        self.published = []
        put = link._put
        write = self.client._write

        def record(folder, name, **values):
            put(folder, name, **values)
            if name == "state.json":
                self.published.append(values["message"])

        def observe(*args):
            try:
                return write(*args)
            finally:
                self.completed.put((args[1], get_ident()))

        self.enterContext(patch.object(link, "_put", record))
        self.enterContext(patch.object(self.client, "_write", observe))
        self.addCleanup(self.stop_writer)
        self.send("Baseline")
        self.original = self.state.read_bytes()
        self.published.clear()

    def stop_writer(self):
        worker = self.client._writer
        self.client.close()
        if worker is not None:
            worker.join(3)
            self.assertFalse(worker.is_alive())

    def send(self, message, delay=60.):
        # Synchronize against the writer's attempt, independently of simulated time.
        self.clock.return_value += delay
        self.assertFalse(self.client._failed, f"Writer stopped before {message}")
        self.client.publish(message)
        received, thread = self.completed.get(timeout=3)
        self.assertNotEqual(thread, get_ident())
        self.assertEqual(received, message)

    def expect_recovery(self):
        self.assertEqual(self.state.read_bytes(), self.original)
        self.client.metrics = {"players":4}
        self.send("Recovered")
        self.assertEqual(self.published, ["Recovered"])
        self.published.clear()
        self.assertEqual(self.monitor.status(), "Recovered")
        self.assertEqual(self.monitor.metrics, {"players":4})
        self.assertEqual(self.client.token, self.monitor.token)
        self.assertTrue(self.client.alive())
        self.assertFalse(list(self.folder.glob("*.tmp")))

    def test_session_renewed_between_stat_and_open_does_not_kill_writer(self):
        # Reproduce the real atomic rename while the game is reading the old
        # identity. The replacement is the Monitor's normal scene lease update.
        lstat = Path.lstat
        replaced = []

        def renew(path):
            result = lstat(path)
            if path == self.session and not replaced:
                replaced.append(result.st_ino)
                self.monitor.request_scene(True)
            return result

        with patch.object(Path, "lstat", renew):
            self.send("Conflicting")
        self.assertEqual(len(replaced), 1)
        self.assertNotEqual(replaced[0], self.session.lstat().st_ino)
        self.expect_recovery()

    def test_repeated_transient_errors_drop_failed_reports_and_keep_latest(self):
        read = link.save_backup._read
        seen = []
        sharing = OSError("sharing violation")
        sharing.winerror = 32
        failures = (PermissionError(), sharing, link.save_backup.ReadConflict("renewed"))
        for path in (self.session, self.state):
            def conflict(file, *args, **kwargs):
                if file == path:
                    seen.append(file)
                    raise failures[(len(seen)-1) % len(failures)]
                return read(file, *args, **kwargs)

            seen.clear()
            with patch.object(link.save_backup, "_read", conflict):
                for i in range(6):
                    self.client.metrics = {"players":1}
                    self.send(f"Discard {i}")
                    self.assertEqual(self.state.read_bytes(), self.original)
            self.assertGreaterEqual(len(seen), 6)
            self.expect_recovery()
            self.original = self.state.read_bytes()

    def test_real_state_replace_conflicts_beyond_old_budget_recover(self):
        with self.state.open("rb") as reader:
            for i in range(6):
                self.send(f"Reader still open {i}")
            self.assertEqual(reader.read(), self.original)
        self.expect_recovery()

    def test_stale_update_ack_is_not_replayed_after_a_busy_snapshot(self):
        self.client.exit_ack = ("a"*32, "menu", 1)
        with patch.object(link, "_put", side_effect=PermissionError()):
            self.send("Menu")
        self.client.exit_ack = None
        self.expect_recovery()
        self.assertNotIn("exit_ack", link._get(self.folder, "state.json"))

    def test_busy_writer_limits_io_and_reports_recovery_without_sensitive_text(self):
        error = PermissionError("private test data " + self.monitor.token)
        with patch.object(link, "_put", side_effect=error) as put:
            for i in range(link.MAX_BUSY_POLLS):
                self.send(f"Busy {i}", .6)
                note = self.client.take_notice()
                if i == 0:
                    self.assertIn("pubblicazione stato", note)
                    self.assertNotIn("private test data", note)
                    self.assertNotIn(self.monitor.token, note)
                else:
                    self.assertEqual(note, "")
            self.send("Cooling down", .6)
            self.assertEqual(put.call_count, link.MAX_BUSY_POLLS)
        self.expect_recovery()
        note = self.client.take_notice()
        self.assertIn("ripreso", note)
        self.assertNotIn(self.monitor.token, note)
        self.assertNotIn("private test data", note)
        self.assertEqual(self.client.take_notice(), "")

    def test_malformed_record_is_not_treated_as_a_busy_file(self):
        good = self.session.read_bytes()
        try:
            self.session.write_bytes(b"{")
            self.send("Invalid")
            self.client._writer.join(3)
            self.assertTrue(self.client._failed)
        finally:
            self.session.write_bytes(good)
        self.assertFalse(self.client.connected())
        self.assertEqual(self.state.read_bytes(), self.original)

    def test_recovery_cannot_follow_a_replacement_monitor_for_the_same_pid(self):
        old = self.client.token
        with patch.object(link, "_put", side_effect=PermissionError()):
            self.send("Blocked")
        self.monitor.end()
        self.monitor.start(os.getpid())
        self.assertNotEqual(old, self.monitor.token)
        self.send("Old writer")
        self.assertFalse(self.client.connected())
        self.assertEqual(self.state.read_bytes(), self.original)
        self.assertNotEqual(self.monitor.status(), "Old writer")

    def test_recovery_cannot_follow_a_changed_pid_under_the_original_token(self):
        with patch.object(link, "_put", side_effect=PermissionError()):
            self.send("Blocked")
        link._put(self.folder, "session.json", token=self.monitor.token, game=os.getpid()+1)
        self.send("Unrelated process")
        self.assertFalse(self.client.connected())
        self.assertEqual(self.state.read_bytes(), self.original)
        self.assertEqual(self.published, [])
