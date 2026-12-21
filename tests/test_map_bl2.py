import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
import map_bl2 as m


WORLD = "[0041.73] Log: Bringing World ThresherRaid_P.TheWorld up for play (0)"


class ReadingCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(dir=Path(__file__).parent)
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.file = self.folder / "Launch.log"
        mock_dir = patch.object(m, "_directory", return_value=self.folder)
        mock_dir.start()
        self.addCleanup(mock_dir.stop)
        self.started = time.time() - 20
        self.header = time.strftime("Log: Log file open, %m/%d/%y %H:%M:%S\r\n",
                                    time.localtime(self.started + 2))
        stub = patch.object(m, "_started", side_effect=lambda pid: self.started if pid == 102 else None)
        stub.start()
        self.addCleanup(stub.stop)

    def log(self, lines=WORLD, encoding="utf-8"):
        self.file.write_bytes((self.header + lines + "\r\n").encode(encoding))

    def test_absent(self):
        self.assertEqual(m.detect(102)["source"], "none")
        self.assertEqual(m.detect(102, self.file)["source"], "manual")

    def test_utf16(self):
        for encoding in ("utf-16", "utf-16-be", "utf-16-le", "utf-8", "utf-8-sig"):
            self.log(encoding=encoding)
            # NTFS last-write time can briefly lead the clock in Python 3.12.
            stamp = self.started + 15
            os.utime(self.file,(stamp,stamp))
            data = m.detect(102)
            self.assertEqual(data["source"], "live")
            self.assertEqual(data["map"], "ThresherRaid_P")
            self.assertEqual(data["file"], "Launch.log")
            self.assertNotIn(str(self.folder), json.dumps(data))

    def test_manual(self):
        self.log()
        self.assertEqual(m.detect(102, self.file)["source"], "manual")
        self.assertEqual(m.detect(None, self.file)["map"], "ThresherRaid_P")

    def test_history(self):
        self.log()
        self.assertEqual(m.detect(101)["source"], "history")
        self.assertEqual(m.detect()["source"], "history")
        self.started += 15
        self.assertEqual(m.detect(102)["source"], "history")

    def test_old_log(self):
        self.started -= 300
        self.header = time.strftime("Log: Log file open, %m/%d/%Y %H:%M:%S\r\n",
                                    time.localtime(self.started + 1))
        self.log()
        os.utime(self.file, (self.started + 10, self.started + 10))
        self.assertEqual(m.detect(102)["source"], "history")

    def test_backup(self):
        self.file = self.folder / "Launch-backup-2024.07.04-12.14.25.log"
        self.log()
        self.assertEqual(m.detect(102)["source"], "history")

    def test_pending(self):
        for text, expected in (
            ("Log: Browse: SouthernShelf_P?Name=Player", "SouthernShelf_P"),
            ("Log: LoadMap: /Game/Maps/Orchid_Refinery_P.umap?game=test", "Orchid_Refinery_P"),
            ("Log: Browse: 127.0.0.1:7777", ""),
        ):
            self.log(WORLD + "\r\n" + text)
            data = m.detect(102)
            self.assertEqual(data["map"], expected)
            self.assertEqual(data["source"], "history")

    def test_transitions(self):
        for line in ("Browse: FrontEnd_P", "Bringing World MenuMap.TheWorld up for play",
                     "LoadMap: Loader", "Log file closed", "Log: TravelFailure", "Exiting."):
            self.log(WORLD + "\r\n" + line)
            self.assertEqual(m.detect(102)["map"], "")

    def test_tail(self):
        self.log("zzzz\r\n" * 250000 + WORLD, encoding="utf-16")
        self.assertEqual(m.detect(102)["map"], "ThresherRaid_P")

    def test_new_map(self):
        self.log(WORLD + "\r\nLog: Bringing World Orchid_Refinery_P.TheWorld up for play")
        self.assertEqual(m.detect(102)["map"], "Orchid_Refinery_P")
        self.log("Log: Bringing World SouthernShelf_P.TheWorld up for play (0)")
        self.assertEqual(m.detect(102)["map"], "SouthernShelf_P")


if __name__ == "__main__":
    unittest.main()
