"""Use a private temporary directory and synthetic executables. Never start a monitor."""
from contextlib import nullcontext
from dataclasses import replace
from hashlib import sha256
import os
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
import server_update as update


class MonitorUpdateTests(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.new = self.folder / "BL2-Mod-Server-0.8.14.exe"
        self.data = b"MZ" + bytes(range(255))
        self.release = update.gh.Setup("0.8.14", 22, len(self.data), sha256(self.data).hexdigest())
        self.latest = self.enterContext(patch.object(update.gh, "latest_server", return_value=self.release))
        self.download = self.enterContext(patch.object(update.gh, "download_server", return_value=self.data))
        self.start = self.enterContext(patch.object(update.subprocess, "Popen"))

    def test_only_on_explicit_install_and_no_automatic_launch(self):
        old = self.folder / "BL2-Mod-Server-0.8.9.exe"
        old.write_bytes(b"old")
        other = self.folder / "BL2-Mod-Setup-0.9.9.exe"
        other.write_bytes(b"client")
        token = "dummy"
        offer = update.check(self.folder, token)
        self.assertEqual((offer.current, offer.version, offer.state), ("0.8.9", "0.8.14", "new"))
        self.assertFalse(self.new.exists())
        self.download.assert_not_called()
        current = update.install(self.folder, offer, token)
        self.download.assert_called_once_with(self.release, token)
        self.assertEqual(current, update.check(self.folder))
        self.assertEqual(current.state, "ready")
        self.assertEqual(self.new.read_bytes(), self.data)
        self.assertEqual(old.read_bytes(), b"old")
        self.assertEqual(other.read_bytes(), b"client")
        self.assertEqual(len(list(self.folder.iterdir())), 3)
        self.start.assert_not_called()

    def test_first_download_and_corruption(self):
        plan = update.check(self.folder)
        self.assertIsNone(plan.current)
        for data in (b"MZ", b"MZ" + bytes(255)):
            self.download.return_value = data
            with self.assertRaises(update.PatchError):
                update.install(self.folder, plan)
            self.assertEqual(list(self.folder.iterdir()), [])

    def test_reject_conflicts_and_downgrade(self):
        self.new.write_bytes(b"other")
        with self.assertRaises(update.PatchError):
            update.check(self.folder)
        self.assertEqual(self.new.read_bytes(), b"other")
        self.new.rename(self.folder / "BL2-Mod-Server-0.10.0.exe")
        plan = update.check(self.folder)
        self.assertEqual(plan.state, "older")
        with self.assertRaises(update.PatchError):
            update.install(self.folder, plan)
        self.download.assert_not_called()

    def test_reject_changed_version_and_injected_name(self):
        plan = update.check(self.folder)
        self.latest.return_value = replace(self.release, asset_id=23)
        with self.assertRaises(update.PatchError):
            update.install(self.folder, plan)
        self.latest.return_value = replace(self.release, version="../0.8.14")
        with self.assertRaises(update.PatchError):
            update.check(self.folder)
        self.download.assert_not_called()

    def test_file_appears_while_downloading(self):
        def concurrent(*args):
            self.new.write_bytes(b"existing")
            return self.data
        self.download.side_effect = concurrent
        with self.assertRaises(update.PatchError):
            update.install(self.folder, update.check(self.folder))
        self.assertEqual(self.new.read_bytes(), b"existing")
        self.assertEqual(list(self.folder.iterdir()), [self.new])

    def test_cleanup_if_write_fails(self):
        with patch.object(os, "fsync", side_effect=OSError):
            with self.assertRaises(update.PatchError):
                update.install(self.folder, update.check(self.folder))
        self.assertEqual(list(self.folder.iterdir()), [])

    def test_link_to_existing_file_never_accepted(self):
        other = self.folder / "other.exe"
        other.write_bytes(self.data)
        try:
            os.link(other, self.new)
        except PermissionError:
            # Some Windows sandboxes forbid hard links even within a temporary directory.
            self.new.write_bytes(self.data)
            original = Path.lstat
            def double_link(path):
                info = original(path)
                if path == self.new:
                    return SimpleNamespace(st_mode=info.st_mode, st_nlink=2, st_file_attributes=0)
                return info
            self.enterContext(patch.object(Path, "lstat", double_link))
        with self.assertRaises(update.PatchError):
            update.check(self.folder)

    def test_launch_requires_verified_file_and_no_session(self):
        windows = self.enterContext(patch.object(update.server_watch, "_Windows"))
        windows.return_value.processes.return_value = ([], [37])
        windows.return_value.lock.return_value = nullcontext()
        self.enterContext(patch.object(update, "_read_lock", return_value=nullcontext()))
        busy = self.enterContext(patch.object(update, "_busy", return_value=True))
        with self.assertRaises(update.PatchError):
            update.launch(self.folder, update.check(self.folder))
        self.new.write_bytes(self.data)
        ready = update.check(self.folder)
        with self.assertRaises(update.PatchError):
            update.launch(self.folder, ready)
        busy.return_value = False
        self.new.write_bytes(b"changed")
        with self.assertRaises(update.PatchError):
            update.launch(self.folder, ready)
        self.start.assert_not_called()
        self.new.write_bytes(self.data)
        update.launch(self.folder, ready)
        self.start.assert_called_once()
        self.assertEqual(self.start.call_args.args[0], [str(self.new)])
        self.assertFalse(self.start.call_args.kwargs["shell"])

    def _running(self):
        self.root = self.folder / "Server"
        self.root.mkdir()
        self.enterContext(patch.object(update.server_link, "_root", return_value=self.root))
        self.event = self.enterContext(patch.object(update.server_link, "_event", return_value=True))
        self.windows = self.enterContext(patch.object(update.server_watch, "_Windows")).return_value
        self.windows.processes.return_value = ([42], [37])
        self.windows.lock.return_value = nullcontext()
        self.enterContext(patch.object(update, "_read_lock", return_value=nullcontext()))
        self.busy = self.enterContext(patch.object(update, "_busy", return_value=False))
        self.clock = self.enterContext(patch.object(update, "monotonic", return_value=100.))
        self.pause = self.enterContext(patch.object(update, "sleep"))
        self.session = dict(token="f"*32, game=42, version="0.9.11",
                            home=sha256(str(self.folder).casefold().encode()).hexdigest())
        self.state = dict(token=self.session["token"], time=99., seats=[7,1,0]+[0]*8)
        update.server_link._put(self.root, "session.json", **self.session)
        update.server_link._put(self.root, "state.json", **self.state)
        self.latest.return_value = replace(self.release, version="0.9.12")
        self.target = self.folder / "BL2-Mod-Server-0.9.12.exe"
        self.ready = update.install(self.folder, update.check(self.folder))
        self.assertFalse((self.root / "update.json").exists())

    def _result(self, status, **changes):
        request = update.server_link._get(self.root, "update.json")
        fields = {k:request[k] for k in ("token","game","nonce")}
        update.server_link._put(self.root, "update-result.json", status=status, **(fields | changes))

    def test_newer_verified_launch_waits_for_matching_response_and_idle(self):
        self._running()
        self.busy.side_effect = [True, False, False]
        def tick(_):
            self.assertLessEqual(self.pause.call_count, 3)
            self.windows.lock.assert_not_called()
            self.start.assert_not_called()
            if self.pause.call_count == 1:
                self._result("ready", nonce="stale")
            elif self.pause.call_count == 2:
                self._result("ready")
        self.pause.side_effect = tick
        update.launch(self.folder, self.ready)
        request = update.server_link._get(self.root, "update.json")
        self.assertEqual((request["token"], request["game"], request["zone"], request["time"]),
                         (self.session["token"], 42, 7, 100.))
        self.assertEqual((request["version"], request["digest"]), ("0.9.12", self.release.digest))
        self.assertRegex(request["nonce"], r"^[0-9a-f]{32}$")
        self.assertEqual(self.pause.call_count, 3)
        self.windows.lock.assert_called_once()
        self.start.assert_called_once()

    def test_refuses_guests_stale_session_menu_or_bad_identity_before_any_request(self):
        self._running()
        for change in (dict(version="0.9.12"),dict(version="0.10.0"),dict(version=None),
                       dict(game=52),dict(home="0"*64),dict(token="bad")):
            with self.subTest(change=change):
                update.server_link._put(self.root, "session.json", **(self.session | change))
                with self.assertRaises(update.PatchError):
                    update.launch(self.folder, self.ready)
        update.server_link._put(self.root, "session.json", **self.session)
        for change in (dict(time=92.),dict(time=101.),dict(token="b"*32),dict(seats=None),
                       dict(seats=[7,0,0]+[0]*8),dict(seats=[7,1,0]+[0]*6+[1,0])):
            with self.subTest(change=change):
                update.server_link._put(self.root, "state.json", **(self.state | change))
                with self.assertRaisesRegex(update.PatchError, "Attendi"):
                    update.launch(self.folder, self.ready)
        update.server_link._put(self.root, "state.json", **self.state)
        self.event.return_value = False
        with self.assertRaises(update.PatchError):
            update.launch(self.folder, self.ready)
        self.event.return_value = True
        self.target.write_bytes(b"changed")
        with self.assertRaises(update.PatchError):
            update.launch(self.folder, self.ready)
        self.assertFalse((self.root / "update.json").exists())
        self.start.assert_not_called()

    def test_join_during_handover_failed_save_or_tamper_blocks_launch(self):
        self._running()
        for status in ("busy","failed","invalid"):
            self.pause.side_effect = lambda _: self._result(status)
            with self.assertRaisesRegex(update.PatchError, "Attendi" if status=="busy" else "Salvataggio"):
                update.launch(self.folder, self.ready)
        def tamper(_):
            self._result("ready")
            self.target.write_bytes(b"changed")
        self.pause.side_effect = tamper
        with self.assertRaises(update.PatchError):
            update.launch(self.folder, self.ready)
        self.start.assert_not_called()

    def test_handover_timeout_does_not_start_another_monitor(self):
        self._running()
        def stale(_):
            self._result("ready", game=43)
            self.clock.return_value += 40
        self.pause.side_effect = stale
        with self.assertRaisesRegex(update.PatchError, "Salvataggio"):
            update.launch(self.folder, self.ready)
        self.start.assert_not_called()
        self.windows.lock.assert_not_called()

    def test_ready_requires_real_shutdown_and_final_lock_recheck(self):
        self._running()
        def ready(_):
            self._result("ready")
            self.clock.return_value += 7
        self.pause.side_effect = ready
        self.busy.return_value = True
        with self.assertRaises(update.PatchError):
            update.launch(self.folder, self.ready)
        self.windows.lock.assert_not_called()
        self.clock.return_value = 100.
        self.busy.side_effect = [False, True]
        with self.assertRaises(update.PatchError):
            update.launch(self.folder, self.ready)
        self.windows.lock.assert_called_once()
        self.start.assert_not_called()

    @unittest.skipUnless(os.name == "nt", "Windows sharing mode")
    def test_windows_lock_allows_verification_and_prevents_replacement(self):
        self.new.write_bytes(self.data)
        with update._read_lock(self.new):
            self.assertEqual(update.check(self.folder).state, "ready")
            with self.assertRaises(OSError):
                self.new.write_bytes(b"different")
