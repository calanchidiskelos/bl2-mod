"""Verify offline edits with a synthetic LZO stream and a temporary installation."""
from hashlib import sha256
import os
from pathlib import Path
from struct import pack_into
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
import deathtrap as dt


class TuningTests(unittest.TestCase):
    def test_defaults_limits_and_units(self):
        self.assertEqual(dt.DEFAULT.values(), (10., 4.5, 1200.))
        self.assertEqual(dt.Tuning(1, 1, 5).values(), (10., 4.5, 600.))
        self.assertEqual(dt.Tuning(100, 100, 30).values(), (1000., 450., 3600.))
        self.assertEqual(dt.Tuning(7, 3, 13).values(), (70., 13.5, 1560.))

    def test_strict_integer_ranges(self):
        for field, low, high in (("health", 1, 100), ("damage", 1, 100), ("speed", 5, 30)):
            for value in (low - 1, high + 1, True, False, float(low), str(low), None):
                with self.subTest(field=field, value=value), self.assertRaises(dt.PatchError):
                    dt.Tuning(**{field: value})

    def test_server_preset_matches_original_scales_and_display(self):
        self.assertEqual(dt.DEFAULT.values(), (10., 4.5, 1200.))
        self.assertEqual(dt.SERVER_TUNING.values(), (50., 45., 1560.))
        self.assertEqual(dt.SERVER_TUNING.summary(), "salute ×5, danni base ×10 e volo ×1,3")

    def test_untrusted_input_is_rejected_before_decompression(self):
        data = bytes(dt.FILE_SIZE)
        with patch.object(dt.lzo1x, "decode") as decoder:
            for sample in (data, data[:-1], data + b"x"):
                for tuning in (dt.DEFAULT, dt.Tuning(2, 2), None):
                    with self.subTest(size=len(sample), tuning=tuning):
                        with self.assertRaises(dt.PatchError):
                            dt.build(sample, tuning)
            decoder.assert_not_called()


def literal_prefix(size):
    """Encode the length of one long LZO literal run."""
    zeros, tail = divmod(size - 19, 255)
    return bytes(zeros + 1) + bytes([tail + 1])


class PackageTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name) / "game"
        exe = self.root / "Binaries" / "Win32" / "Borderlands2.exe"
        exe.parent.mkdir(parents=True)
        exe.touch()
        self.target = self.root / dt.RELATIVE
        self.target.parent.mkdir(parents=True)
        self.info = {"status": "installed", "folder": self.root, "pid": None}
        self.pid = self.start(patch.object(dt.steam_bl2, "_process_id", return_value=None))
        self.probe = self.start(patch.object(dt.steam_bl2, "probe", return_value=self.info))
        self.start(patch.dict(os.environ, LOCALAPPDATA=str(Path(temp.name) / "data")))

        # A literal-only stream lets the real decoder verify every byte. The
        # synthetic header and trailer are deliberately outside the LZO block.
        self.raw = bytearray(131072)
        self.offsets = [pos - dt.BLOCK_RAW for pos in dt.FIELDS]
        for pos, value in zip(self.offsets, (10., 4.5, 1200.)):
            pack_into("<f", self.raw, pos, value)
        header = b"fixture"
        prefix = literal_prefix(len(self.raw))
        block = prefix + self.raw + b"\x11\x00\x00"
        self.original = header + block + b"trailer"
        self.digest = sha256(self.original).hexdigest()
        first = len(header) + len(prefix)
        self.start(patch.multiple(
            dt, FILE_SIZE=len(self.original), ORIGINAL=self.digest,
            BLOCK_HASH=sha256(self.raw).hexdigest(), BLOCK_BEGIN=len(header),
            BLOCK_SIZE=len(block), LITERALS=tuple(first + pos + 2 for pos in self.offsets),
        ))
        self.target.write_bytes(self.original)
        self.backup = dt._backup()
        self.tuning = dt.Tuning(2, 3, 15)

    def start(self, patcher):
        result = patcher.start()
        self.addCleanup(patcher.stop)
        return result

    def assert_untouched(self):
        self.assertEqual(self.target.read_bytes(), self.original)
        self.assertFalse(self.backup.exists())
        self.assertEqual(list(self.target.parent.glob("*.tmp")), [])

    def test_invalid_block_hash_blocks_proposal(self):
        with patch.object(dt, "BLOCK_HASH", "0" * 64):
            self.assertFalse(dt.inspect_game(self.info).compatible)
            with self.assertRaises(dt.PatchError):
                dt.apply(self.root, self.tuning, self.digest)
        self.assert_untouched()

    def test_wide_literals_preserve_each_float_and_its_neighbors(self):
        # These values need three significant bytes. Decode the two replacement
        # runs independently, with zero padding for their backward references.
        raw = bytes(len(self.raw))
        for start, layout, size, span in ((639126, dt._POWER, 78, 424),
                                          (639838, dt._SPEED, 22, 56)):
            block = bytearray(raw)
            begin = start - dt.BLOCK_RAW
            for pos, value in zip(self.offsets, (970., 445.5, 3480.)):
                if begin <= pos < begin + span:
                    pack_into("<f", block, pos, value)
            with self.subTest(start=start):
                run = dt._encode_range(block, start, layout, size)
                self.assertEqual(len(run), size)
                stream = literal_prefix(2048) + bytes(2048) + run + b"\x11\x00\x00"
                decoded = dt.lzo1x.decode(stream, 2048 + span)
                self.assertEqual(decoded[2048:], block[begin:begin + span])

    def test_running_process_blocks_apply_before_steam_lookup(self):
        self.pid.return_value = 123
        with self.assertRaises(dt.PatchError):
            dt.apply(self.root, self.tuning, self.digest)
        self.pid.assert_called_once_with(strict=True)
        self.probe.assert_not_called()
        self.assert_untouched()

    def test_steam_update_or_pid_blocks_apply(self):
        for status, pid in (("updating", None), ("installed", 123), ("running", 123)):
            self.probe.return_value = dict(self.info, status=status, pid=pid)
            with self.subTest(status=status), self.assertRaises(dt.PatchError):
                dt.apply(self.root, self.tuning, self.digest)
            self.assert_untouched()

    def test_stale_confirmation_and_unknown_package(self):
        with self.assertRaises(dt.PatchError):
            dt.apply(self.root, self.tuning, "0" * 64)
        self.assert_untouched()
        foreign = self.original[:-1] + b"!"
        self.target.write_bytes(foreign)
        self.assertFalse(dt.inspect_game(self.info).compatible)
        with self.assertRaises(dt.PatchError):
            dt.apply(self.root, self.tuning, sha256(foreign).hexdigest())
        self.assertEqual(self.target.read_bytes(), foreign)
        self.assertFalse(self.backup.exists())

    def test_apply_retune_and_restore_exact_original(self):
        state = dt.inspect_game(self.info)
        self.assertEqual((state.tuning, state.digest), (dt.DEFAULT, self.digest))
        self.assert_untouched()
        for tuning in (self.tuning, dt.Tuning(3, 4, 20), dt.DEFAULT):
            state = dt.apply(self.root, tuning, state.digest)
            image = self.target.read_bytes()
            self.assertEqual(state.digest, sha256(image).hexdigest())
            self.assertEqual(state.tuning, tuning)
            self.assertEqual(dt.inspect_game(self.info).tuning, tuning)
            self.assertEqual(self.backup.read_bytes(), self.original)
            expected = self.raw.copy()
            for pos, value in zip(self.offsets, tuning.values()):
                pack_into("<f", expected, pos, value)
            self.assertEqual(dt._block(image), expected)
        self.assertEqual(self.target.read_bytes(), self.original)

    def test_second_check_prevents_replace_if_steam_starts_updating(self):
        self.probe.side_effect = [self.info, dict(self.info, status="updating")]
        with self.assertRaises(dt.PatchError):
            dt.apply(self.root, self.tuning, self.digest)
        self.assertEqual(self.target.read_bytes(), self.original)
        self.assertEqual(self.backup.read_bytes(), self.original)
        self.assertEqual(list(self.target.parent.glob("*.tmp")), [])

    def test_external_change_is_not_overwritten_on_restore(self):
        state = dt.apply(self.root, self.tuning, self.digest)
        changed = self.target.read_bytes()[:-1] + b"!"
        self.target.write_bytes(changed)
        self.assertFalse(dt.inspect_game(self.info).compatible)
        with self.assertRaises(dt.PatchError):
            dt.apply(self.root, dt.DEFAULT, state.digest)
        self.assertEqual(self.target.read_bytes(), changed)
        self.assertEqual(self.backup.read_bytes(), self.original)

    def test_damaged_backup_is_not_replaced(self):
        self.backup.parent.mkdir(parents=True)
        damaged = bytes(len(self.original))
        self.backup.write_bytes(damaged)
        with self.assertRaises(dt.PatchError):
            dt.apply(self.root, self.tuning, self.digest)
        self.assertEqual(self.target.read_bytes(), self.original)
        self.assertEqual(self.backup.read_bytes(), damaged)


if __name__ == "__main__":
    unittest.main()
