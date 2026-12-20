"""Local synthetic files only. No access to installed games or player data."""
from pathlib import Path
import os
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
import save_backup as backup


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
