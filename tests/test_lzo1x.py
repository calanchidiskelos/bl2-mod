"""Synthetic, independently specified LZO1X v0 blocks. No external fixtures."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
import lzo1x


END = b"\x11\x00\x00"
MAX_BLOCK = 128 * 1024


class DecodeTests(unittest.TestCase):
    def test_short_initial_literals(self):
        for size in (1, 2, 3, 4, 17, 18, 19, 238):
            with self.subTest(size=size):
                literal = bytes(range(size))
                block = bytes([17 + size]) + literal + END
                self.assertEqual(lzo1x.decode(block, size), literal)

    def test_regular_and_extended_literals(self):
        for prefix, size in ((b"\x01", 4), (b"\x0f", 18), (b"\x00\x01", 19),
                             (b"\x00\xff", 273), (b"\x00\x00\x01", 274)):
            with self.subTest(size=size):
                literal = (bytes(range(256)) * 2)[:size]
                self.assertEqual(lzo1x.decode(prefix + literal + END, size), literal)

    def test_m3_match_and_overlapping_copy(self):
        # M3 length 3, distance 4, then length 9, distance 3.
        block = b"\x15abcd\x21\x0c\x00\x27\x08\x00" + END
        self.assertEqual(lzo1x.decode(block, 16), b"abcdabcabcabcabc")

    def test_m3_two_byte_distance(self):
        literal = bytes(range(193))
        # Little-endian offset 0x0301 means distance 193 and a one-byte tail.
        block = bytes([210]) + literal + b"\x22\x01\x03!" + END
        self.assertEqual(lzo1x.decode(block, 198), literal + literal[:4] + b"!")

    def test_m3_tail_and_following_short_match(self):
        for tail in (b"X", b"XY", b"XYZ"):
            with self.subTest(tail=tail):
                # The low two bits of the offset encode the trailing literals.
                match = b"\x21" + bytes([8 | len(tail), 0])
                block = b"\x14abc" + match + tail + b"\x00\x00" + END
                expected = b"abcabc" + tail + tail[-1:] * 2
                self.assertEqual(lzo1x.decode(block, len(expected)), expected)

    def test_m3_extended_lengths(self):
        for code, size in ((b"\x3f", 33), (b"\x20\x01", 34),
                           (b"\x20\xff", 288), (b"\x20\x00\x01", 289)):
            with self.subTest(size=size):
                block = b"\x12Q" + code + b"\x00\x00" + END
                self.assertEqual(lzo1x.decode(block, size + 1), b"Q" * (size + 1))

    def test_m2_and_new_literal_run(self):
        # Length 8 with distance 2, then a fresh run of four literal bytes.
        block = b"\x13xy\xe4\x00\x01done" + END
        self.assertEqual(lzo1x.decode(block, 14), b"xy" * 5 + b"done")

    def test_far_matches_after_literal_run(self):
        # Distance 2049 using a short code after a run and both M4 forms.
        for size, match in ((2049, b"\x00\x00"), (16385, b"\x11\x04\x00"),
                            (32768, b"\x19\x00\x00")):
            with self.subTest(size=size):
                zeros, rest = divmod(size - 18, 255)
                run = b"\x00" * (zeros + 1) + bytes([rest])
                literal = b"ABC" + b"-" * (size - 3)
                block = run + literal + match + END
                self.assertEqual(lzo1x.decode(block, size + 3), literal + b"ABC")

    def test_exact_limit_with_one_repeated_byte(self):
        # 1 literal + (33 + 513 * 255 + 223) copied bytes = 131072 bytes.
        block = b"\x12Z\x20" + bytes(513) + b"\xdf\x00\x00" + END
        self.assertEqual(lzo1x.decode(block, MAX_BLOCK), b"Z" * MAX_BLOCK)
        with self.assertRaises(ValueError):
            lzo1x.decode(block, MAX_BLOCK - 1)


class MalformedTests(unittest.TestCase):
    def test_bounds(self):
        for size in (-1, 0, MAX_BLOCK + 1):
            with self.subTest(size=size), self.assertRaises(ValueError):
                lzo1x.decode(b"\x12x" + END, size)
        with self.assertRaises(ValueError):
            lzo1x.decode(bytes(2 * MAX_BLOCK + 1), MAX_BLOCK)

    def test_terminal_marker_must_be_final_and_size_must_match(self):
        for block, expected in ((b"\x12x" + END + b"!", 1),
                                (b"\x12x\x12\x00\x00", 1),
                                (b"\x12x" + END, 2),
                                (b"\x13xy" + END, 1),
                                (b"\x15abcd", 4)):
            with self.subTest(block=block, expected=expected), self.assertRaises(ValueError):
                lzo1x.decode(block, expected)

    def test_every_truncated_prefix(self):
        examples = (
            (b"\x13xy\xe4\x00" + END, 10),
            (b"\x14abc\x23\x0b\x00XYZ\x00\x00" + END, 13),
            (b"\x12Q\x20\x00\x01\x00\x00" + END, 290),
            (b"\x00\x00\x01" + b"r" * 274 + END, 274),
        )
        for block, size in examples:
            self.assertEqual(len(lzo1x.decode(block, size)), size)
            for cut in range(len(block)):
                with self.subTest(size=size, cut=cut), self.assertRaises(ValueError):
                    lzo1x.decode(block[:cut], size)

    def test_corrupt_back_references_and_tails(self):
        for block in (b"\x12x\x21\x04\x00" + END,   # M3 distance 2 with 1 byte
                      b"\x12x\x44\x00" + END,       # M2 distance 2 with 1 byte
                      b"\x15abcd\x00\x00" + END,    # distance 2049 with 4 bytes
                      b"\x12x\x11\x04\x00" + END,   # M4 before start
                      b"\x12x\x21\x03\x00yz",       # 3 trailing literals promised
                      b"\x00\x00\x00"):             # missing length extension
            with self.subTest(block=block), self.assertRaises(ValueError):
                lzo1x.decode(block, 12)


if __name__ == "__main__":
    unittest.main()
