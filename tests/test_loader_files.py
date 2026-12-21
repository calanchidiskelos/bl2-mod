"""Synthetic in-memory archives only. No game, SDK or real files required."""
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import stat
import sys
import tomllib
import unittest
from unittest.mock import patch
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"app"))
import loader_files as files
from deathtrap import PatchError


class LoaderFilesTests(unittest.TestCase):
    def setUp(self):
        self.path = Path.cwd()/"test.zip"
        self.read = self.enterContext(patch.object(files.save_backup,"_read"))
        self.entries = {key:key.encode("ascii") for key in files.FILES}
        self.entries[files.CONFIG] = files.TOML+b"\n[mod_manager]\nlegacy_mod_migration = true\n"
        self.entries["Binaries/Win32/Plugins/python314._pth"] = b"python314.zip\nDLLs\n"
        self.hashes = {key:sha256(data).hexdigest() for key,data in self.entries.items()}
        self.hashes[files.CONFIG] = sha256(files.TOML).hexdigest()

    def pack(self,symlink=None):
        stream = BytesIO()
        with ZipFile(stream,"w") as archive:
            for name,data in self.entries.items():
                entry = ZipInfo(name)
                if name==symlink:
                    entry.external_attr = (stat.S_IFLNK|0o777)<<16
                archive.writestr(entry,data,compress_type=ZIP_DEFLATED)
        raw = stream.getvalue()
        self.read.return_value = (None,raw)
        # Pin only this fixture for tests beyond the outer size/hash check.
        self.enterContext(patch.object(files,"ARCHIVE_SHA",sha256(raw).hexdigest()))
        self.enterContext(patch.object(files,"ARCHIVE_SIZE",len(raw)))
        self.enterContext(patch.object(files,"HASHES",self.hashes))

    def test_exact_inventory_and_startup_configuration(self):
        base = "Binaries/Win32/Plugins/"
        names = {"python314._pth","python314.zip","python314.dll","python3.dll","unrealsdk.dll",
                 "pyunrealsdk.dll","DLLs/_ctypes.pyd","DLLs/libffi-8.dll","unrealsdk.toml"}
        self.assertEqual(files.LOADER,"Binaries/Win32/ddraw.dll")
        self.assertEqual(set(files.FILES),{base+name for name in names}|{files.LOADER})
        self.assertEqual(files.HASHES[files.CONFIG],sha256(files.TOML).hexdigest())
        cfg = tomllib.loads(files.TOML.decode("ascii"))
        self.assertEqual(cfg,{"unrealsdk":{"locking_function_calls":True},
                              "pyunrealsdk":{"init_script":r"..\..\..\sdk_mods\__main__.py",
                                             "pyexec_root":r"..\..\..\sdk_mods"}})

    def test_rejects_bad_size_and_digest_before_zip_parsing(self):
        self.pack()
        _,raw = self.read.return_value
        with patch.object(files,"ZipFile") as parse:
            for bad in (raw[:-1],bytes(len(raw))):
                self.read.return_value = (None,bad)
                with self.assertRaises(PatchError):
                    files.payload(self.path)
            parse.assert_not_called()
        self.read.assert_called_with(self.path,len(raw))

    def test_unsafe_source_or_changed_file_yields_italian_error(self):
        for error in (OSError("private"),ValueError("private")):
            self.read.side_effect = error
            with self.assertRaises(PatchError) as caught:
                files.payload(self.path)
            self.assertIn("Willow2",str(caught.exception))
            self.assertNotIn("private",str(caught.exception))

    def test_ignores_all_non_runtime_entries_and_preserves_binary_bytes(self):
        for extra in ("sdk_mods/__main__.py","sdk_mods/other.sdkmod","sdk_mods/.stubs/a.pyi",
                      "Binaries/Win32/Plugins/DLLs/_tkinter.pyd","Binaries/Win32/Plugins/DLLs/_socket.pyd",
                      "Binaries/Win32/Plugins/../other"):
            self.entries[extra] = b"unused"
        self.pack()
        result = files.payload(self.path)
        self.assertEqual(result,{k:files.TOML if k==files.CONFIG else self.entries[k] for k in files.FILES})

    def test_block_duplicate_name_even_with_different_case(self):
        self.entries[files.LOADER.upper()] = b"duplicate"
        self.pack()
        with self.assertRaises(PatchError):
            files.payload(self.path)

    def test_block_symlink_or_missing_entry(self):
        self.pack(symlink=files.LOADER)
        with self.assertRaises(PatchError):
            files.payload(self.path)
        del self.entries[files.LOADER]
        self.pack()
        with self.assertRaises(PatchError):
            files.payload(self.path)

    def test_reject_modified_runtime_or_config_without_partial_output(self):
        for name in (files.LOADER,files.CONFIG,"Binaries/Win32/Plugins/python314._pth"):
            self.entries[name] = b"altered"+self.entries[name]
            self.pack()
            with self.assertRaises(PatchError):
                files.payload(self.path)
            self.entries[name] = self.entries[name][7:]
