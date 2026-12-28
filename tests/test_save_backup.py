"""Local synthetic files only. No access to installed games or player data."""
from hashlib import sha1
from pathlib import Path
import os
from struct import pack
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch
from zipfile import ZipFile
from zlib import crc32

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
import save_backup as backup


def _wsg(*, corrupt_crc=False, magic=b"WSG", truncated=False):
    # Two Huffman leaves followed by ABBA and a padding bit, in a literal LZO block.
    bits = "01" + format(65, "08b") + "1" + format(66, "08b") + "01100"
    tree = int(bits, 2).to_bytes(3, "big")
    payload = magic + pack("<III", 2, crc32(b"ABBA") ^ corrupt_crc, 4)
    payload += tree[:1] if truncated else tree
    block = pack(">I", len(payload)) + payload
    content = pack(">I", len(block)) + bytes([17 + len(block)]) + block + b"\x11\0\0"
    return sha1(content).digest() + content


class SaveBackupTests(unittest.TestCase):
    def setUp(self):
        base = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.game = base / "WillowGame"
        self.saves = self.game / "SaveData" / "12345678901234567"
        self.saves.mkdir(parents=True)
        self.local = base / "local"
        self.local.mkdir()
        self.folder = self.local / "BL2 Mod" / "Backup" / "Salvataggi"
        self.enterContext(patch.object(backup.map_bl2, "_directory", return_value=self.game / "Logs"))
        self.enterContext(patch.dict(os.environ, LOCALAPPDATA=str(self.local)))
        self.main = self.saves / "Save000A.sav"
        self.bak = self.saves / "Save000A.sav.bak"
        self.main.write_bytes(b"fixture")

    def saved_exit(self):
        os.utime(self.main, (1000, 1000))
        with patch.object(backup, "time_ns", return_value=2000 * 10**9):
            baseline = backup.exit_baseline()
        self.main.write_bytes(_wsg())
        os.utime(self.main, (3000, 3000))
        return baseline

    def test_exit_checks_only_the_reported_slot_and_archives_that_pair(self):
        (self.saves / "Save000B.sav").write_bytes(b"unrelated")
        baseline = self.saved_exit()
        self.bak.write_bytes(b"previous")
        name = backup.exit_backup(baseline, 10)
        self.assertNotIn(self.saves.name, repr(baseline) + name)
        self.assertEqual(list(self.folder.iterdir()), [self.folder / name])
        with ZipFile(self.folder / name) as archive:
            self.assertEqual(archive.read(self.main.name), _wsg())
            self.assertEqual(archive.read(self.bak.name), b"previous")
        self.assertEqual(backup.exit_backup(baseline, 10), name)

    def test_exit_must_observe_a_new_write_after_request_for_the_same_slot(self):
        baseline = self.saved_exit()
        for slot in (True, -1, 0x10000, 10., "10", 11):
            with self.subTest(slot=slot), self.assertRaises(ValueError):
                backup.exit_backup(baseline, slot)
        for mtime in (1000, 1500, 2000, 4000):
            os.utime(self.main, (mtime, mtime))
            with self.subTest(mtime=mtime), patch.object(backup, "time_ns", return_value=3500*10**9):
                with self.assertRaises(ValueError):
                    backup.exit_backup(baseline, 10)
        self.assertFalse(self.folder.exists())

    def test_exit_refuses_duplicate_slots_and_replaced_profile(self):
        other = self.saves.parent / "23456789012345678"
        other.mkdir()
        second = other / self.main.name
        second.write_bytes(b"other")
        baseline = self.saved_exit()
        with self.assertRaises(ValueError):
            backup.exit_backup(baseline, 10)
        second.unlink()
        baseline = self.saved_exit()
        self.main.rename(second)
        with self.assertRaises(ValueError):
            backup.exit_backup(baseline, 10)
        self.assertFalse(self.folder.exists())

    def test_exit_requires_valid_sha1_wsg_tree_and_crc_before_publication(self):
        baseline = self.saved_exit()
        for data in (b"corrupt", _wsg()[:-1], _wsg(corrupt_crc=True), _wsg(magic=b"BAD"),
                     _wsg(truncated=True)):
            self.main.write_bytes(data)
            os.utime(self.main, (3000, 3000))
            with self.assertRaises(ValueError):
                backup.exit_backup(baseline, 10)
        self.assertEqual(list(self.folder.glob("*.zip")), [])

    def test_exit_rechecks_inventory_after_archive_and_redacts_io_errors(self):
        baseline = self.saved_exit()
        with patch.object(backup.os, "fsync", side_effect=lambda fd:
                          (self.saves / "Save000B.sav").write_bytes(b"new")):
            with self.assertRaises(ValueError):
                backup.exit_backup(baseline, 10)
        with patch.object(backup, "_capture", side_effect=PermissionError(str(self.saves))):
            for check in (backup.exit_baseline, lambda: backup.exit_backup(baseline, 10)):
                with self.assertRaises(OSError) as exc:
                    check()
                self.assertNotIn(self.saves.name, str(exc.exception))

    def test_newest_pair_only_no_account_details(self):
        self.bak.write_bytes(b"old")
        for filename in ("Save0001.sav", "Save0001.sav.bak", "profile.bin"):
            (self.saves / filename).write_bytes(b"ignore")
        os.utime(self.saves / "Save0001.sav", (1000, 1000))
        stamp = self.main.stat().st_mtime_ns
        note = backup.snapshot()
        target, = self.folder.iterdir()
        self.assertIn(target.name, note)
        self.assertNotIn(self.saves.name, note)
        with ZipFile(target) as z:
            self.assertEqual(z.namelist(), [self.main.name, self.bak.name])
            self.assertEqual(z.read(self.main.name), b"fixture")
            self.assertEqual(z.read(self.bak.name), b"old")
        self.assertEqual(self.main.stat().st_mtime_ns, stamp)
        self.assertEqual(self.bak.read_bytes(), b"old")

    def test_copies_are_deduplicated_and_never_replaced(self):
        backup.snapshot()
        target, = self.folder.iterdir()
        first = target.read_bytes()
        os.utime(self.main, (2000, 2000))
        self.assertIn("già presente", backup.snapshot())
        self.assertEqual(list(self.folder.iterdir()), [target])
        self.main.write_bytes(b"updated")
        backup.snapshot()
        self.assertEqual(len(list(self.folder.iterdir())), 2)
        self.assertEqual(target.read_bytes(), first)

    def test_existing_tampered_copy_is_preserved(self):
        backup.snapshot()
        target, = self.folder.iterdir()
        target.write_bytes(b"tampered")
        with self.assertRaises(ValueError):
            backup.snapshot()
        self.assertEqual(target.read_bytes(), b"tampered")
        self.assertEqual(self.main.read_bytes(), b"fixture")

    def test_interrupted_write_never_exposes_a_partial_zip_and_retry_succeeds(self):
        def interrupted(fd):
            self.assertEqual(list(self.folder.glob("*.zip")), [])
            staged, = self.folder.glob("*.part")
            self.assertGreater(staged.stat().st_size, 0)
            raise OSError("disk full")

        with patch.object(backup.os, "fsync", side_effect=interrupted), self.assertRaises(OSError):
            backup.snapshot()
        self.assertEqual(list(self.folder.iterdir()), [])
        self.assertIn("creato e verificato", backup.snapshot())
        target, = self.folder.iterdir()
        with ZipFile(target) as z:
            self.assertEqual(z.read(self.main.name), b"fixture")

    def test_short_write_is_rejected_before_publication(self):
        read = backup._read
        def short_read(path, *args):
            stamp, data = read(path, *args)
            return stamp, data[:-1] if path.suffix == ".part" else data

        with patch.object(backup, "_read", side_effect=short_read), self.assertRaises(ValueError):
            backup.snapshot()
        self.assertEqual(list(self.folder.iterdir()), [])
        self.assertIn("creato e verificato", backup.snapshot())

    def test_legacy_truncated_and_empty_zips_get_a_deduplicated_recovery_copy(self):
        backup.snapshot()
        original, = self.folder.iterdir()
        complete = original.read_bytes()
        for size in (10, 0):
            with self.subTest(size=size):
                original.write_bytes(complete[:size])
                note = backup.snapshot()
                self.assertIn("-recupero.zip", note)
                recovered, = self.folder.glob("*-recupero.zip")
                self.assertEqual(original.read_bytes(), complete[:size])
                self.assertEqual(recovered.read_bytes(), complete)
                self.assertIn("già presente", backup.snapshot())
                self.assertEqual(len(list(self.folder.iterdir())), 2)

    def test_with_new_save_during_staging_no_stale_archive_is_published(self):
        def change(fd):
            self.main.write_bytes(b"new content")
        with patch.object(backup.os, "fsync", side_effect=change), self.assertRaisesRegex(ValueError,"cambiato"):
            backup.snapshot()
        self.assertEqual(list(self.folder.iterdir()), [])

    def test_concurrent_creator_cannot_be_overwritten(self):
        backup.snapshot()
        target, = self.folder.iterdir()
        target.unlink()
        with patch.object(backup.os, "fsync", side_effect=lambda fd: target.write_bytes(b"other")):
            with self.assertRaises(ValueError):
                backup.snapshot()
        self.assertEqual(list(self.folder.iterdir()), [target])
        self.assertEqual(target.read_bytes(), b"other")

    def test_engine_covers_older_slot_and_other_profile_with_identical_slot_name(self):
        import engine
        other = self.saves.parent / "23456789012345678"
        other.mkdir()
        second = other / self.main.name
        second.write_bytes(b"second")
        third = self.saves / "Save000B.sav"
        third.write_bytes(b"third")
        self.bak.write_bytes(b"backup")
        (self.saves / "profile.bin").write_bytes(b"ignore")
        os.utime(self.main, (1000, 1000))
        for path in (second, third):
            os.utime(path, (2000, 2000))

        note = engine._backup()
        self.assertIn("3 salvataggi", note)
        self.assertEqual(note, engine._backup())
        copies = list(self.folder.iterdir())
        self.assertEqual(len(copies), 3)
        contents = []
        for target in copies:
            with ZipFile(target) as z:
                contents.append(tuple(z.read(name) for name in z.namelist()))
                for account in (self.saves.name, other.name):
                    self.assertNotIn(account, note + target.name + str(z.namelist()))
        self.assertCountEqual(contents, [(b"fixture", b"backup"), (b"second",), (b"third",)])
        third.write_bytes(b"changed")
        self.assertNotEqual(engine._backup(), note)
        self.assertEqual(len(list(self.folder.iterdir())), 4)

    def test_batch_limits_apply_before_writes_and_include_bak(self):
        self.bak.write_bytes(b"old")
        with patch.object(backup, "_MAX_BATCH", len(b"fixture")), self.assertRaises(ValueError):
            backup.snapshot(all_characters=True)
        (self.saves / "Save000B.sav").write_bytes(b"other")
        with patch.object(backup, "_MAX_SAVES", 1), self.assertRaises(ValueError):
            backup.snapshot(all_characters=True)
        self.assertFalse(self.folder.exists())

    def test_tied_slots_are_ambiguous(self):
        other = self.saves / "Save000B.sav"
        other.write_bytes(b"other")
        for slot in (self.main, other):
            os.utime(slot, (3000, 3000))
        with self.assertRaisesRegex(ValueError, "stessa data"):
            backup.snapshot()
        self.assertFalse(self.folder.exists())

    def test_change_during_read_prevents_publication(self):
        capture = backup._capture
        def mutate(root):
            result = capture(root)
            self.bak.write_bytes(b"changed")
            return result
        with patch.object(backup, "_capture", side_effect=mutate):
            with self.assertRaisesRegex(ValueError, "cambiato"):
                backup.snapshot()
        self.assertEqual(list(self.folder.iterdir()), [])

    def test_hardlinked_save_is_rejected(self):
        lstat = Path.lstat
        def linked(path):
            info = lstat(path)
            return Mock(wraps=info, st_nlink=2, st_mode=info.st_mode, st_file_attributes=0) if path == self.main else info
        with patch.object(Path, "lstat", linked), self.assertRaises(ValueError):
            backup.snapshot()
        self.assertFalse(self.folder.exists())

    def test_linked_directory_is_rejected(self):
        link = self.local / "BL2 Mod"
        link.mkdir()
        lstat = Path.lstat
        def linked(path):
            info = lstat(path)
            return Mock(wraps=info, st_file_attributes=0x400) if path == link else info
        with patch.object(Path, "lstat", linked), self.assertRaises(ValueError):
            backup.snapshot()
        self.assertFalse((link / "Backup").exists())

    def test_invalid_or_missing_content_and_no_path_in_error(self):
        self.main.write_bytes(b"")
        with self.assertRaises(ValueError):
            backup.snapshot()
        with patch.object(backup, "_capture", side_effect=PermissionError(str(self.saves))):
            with self.assertRaises(OSError) as exc:
                backup.snapshot()
            self.assertNotIn(self.saves.name, str(exc.exception))
        self.assertFalse(self.folder.exists())

    def test_nonlocal_location_is_refused(self):
        for loc in ("", "relative", r"\\server\share", str(self.local / ".." / "other")):
            with self.subTest(path=loc), patch.dict(os.environ, LOCALAPPDATA=loc):
                with self.assertRaises(ValueError):
                    backup.snapshot()
        self.assertFalse(self.folder.exists())
