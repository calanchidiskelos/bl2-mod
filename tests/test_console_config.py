"""Synthetic, temporary INIs. Never probe BL2 or the user's configuration."""
import codecs
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"app"))
import console_config as cfg
from deathtrap import PatchError


_OTHER = 'ManualAutoCompleteList=(Command="show fps",Desc="Frames per second")'
_STOCK = ('[Engine.PlayerInput]\r\nBindings=(Name="F5",Command="other")\r\n'
          '[Engine.Console]\r\n; ConsoleKey=Tab\r\nConsoleKey=Undefine\r\n'
          'TypeKey=Undefine\r\n'+_OTHER+'\r\nHistory=prova\r\n'
          '[Other]\r\nConsoleKey=Other\r\nHistory=altro\r\n'
          '[UnrealEd.EditorViewportInput]\r\nBindings=(Command="EDCALLBACK LEVELPROPS",Name=F6)\r\n')

# Exact autocomplete entries from the previous in-game installer. Do not
# derive the old file from production constants, which can change together.
_PREVIOUS = (
    ("stato", "Stato della sessione e delle mod"),
    ("aiuto", "Mostra i comandi della console"),
    ("farm on", "Attiva Nemici e bottino x3"),
    ("farm off", "Disattiva Nemici e bottino"),
    ("basta on", "Attiva Basta Uno per il gruppo"),
    ("basta off", "Disattiva Basta Uno"),
    ("loot", "Mostra dettagli e bottino"),
    ("farm", "Mostra lo stato di Nemici e bottino"),
    ("deathtrap", "Mostra lo stato di Deathtrap"),
    ("teleport", "Apri le destinazioni del teletrasporto"),
    ("missioni", "Apri le missioni secondarie"),
    ("sblocco", "Apri i controlli di Noclip"),
    ("sessione", "Apri la gestione della sessione"),
    ("registro", "Apri il registro dei comandi"),
)


class ConsoleConfigTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.path = root/"WillowGame"/"Config"/"WillowInput.ini"
        self.path.parent.mkdir(parents=True)
        self.path.write_bytes(_STOCK.encode())
        local = root/"Local"
        local.mkdir()
        self.backups = local/"BL2 Mod"/"Backup"/"Console"
        self.enterContext(patch.object(cfg.map_bl2,"_directory",return_value=root/"WillowGame"/"Logs"))
        self.enterContext(patch.dict(os.environ,LOCALAPPDATA=str(local)))
        self.pid = self.enterContext(patch.object(cfg.steam_bl2,"_process_id",return_value=None))

    def test_change_only_stock_key_and_suggestions_then_exact_restore(self):
        self.assertEqual(cfg.status(),"missing")
        self.pid.assert_not_called()
        self.assertFalse(self.backups.exists())
        self.assertIn("F6",cfg.install())
        self.assertEqual(cfg.status(),"ready")
        expected = "".join(f'ManualAutoCompleteList=(Command="{key}",Desc="{hint}")\r\n'
                           for key,hint in cfg.SUGGESTIONS)
        self.assertEqual(self.path.read_bytes(),_STOCK.replace("ConsoleKey=Undefine",
                          expected+"ConsoleKey=F6").encode())
        backup, = self.backups.iterdir()
        self.assertEqual(backup.read_bytes(),_STOCK.encode())
        stamp = self.path.stat().st_mtime_ns
        self.assertIn("già",cfg.install())
        self.assertEqual(self.path.stat().st_mtime_ns,stamp)
        cfg.restore()
        self.assertEqual(self.path.read_bytes(),_STOCK.encode())
        self.assertIn("già",cfg.restore())
        cfg.install()
        self.assertEqual(list(self.backups.iterdir()),[backup])
        self.assertEqual(backup.read_bytes(),_STOCK.encode())
        self.assertTrue(all(c.kwargs=={"strict":True} for c in self.pid.call_args_list))

    def test_encoding_endings_comments_and_last_line(self):
        for bom,codec in ((b"","cp1252"),(b"","utf8"),(codecs.BOM_UTF8,"utf8"),
                          (codecs.BOM_UTF16_LE,"utf-16-le"),(codecs.BOM_UTF16_BE,"utf-16-be"),
                          (b"","utf-16-le"),(b"","utf-16-be")):
            for newline in ("\r\n","\n","\r"):
                with self.subTest(bom=bom,codec=codec,newline=newline):
                    source = ("[engine.CONSOLE]"+newline+"History=già attivo"+newline+
                              "TypeKey=Tab"+newline+"  ConsoleKey = Undefine   ; personale")
                    data = bom+source.encode(codec)
                    self.path.write_bytes(data)
                    cfg.install()
                    installed = self.path.read_bytes()
                    self.assertTrue(installed.startswith(bom))
                    text = installed[len(bom):].decode(codec)
                    self.assertTrue(text.endswith(newline+"  ConsoleKey = F6   ; personale"))
                    self.assertEqual(text.count(newline),len(cfg.SUGGESTIONS)+3)
                    cfg.restore()
                    self.assertEqual(self.path.read_bytes(),data)

    def test_restore_keeps_current_game_history_other_settings_and_reordered_suggestions(self):
        cfg.install()
        lines = self.path.read_bytes().decode().splitlines()
        start = lines.index("[Engine.Console]")+1
        end = lines.index("[Other]")
        lines[start:end] = reversed(lines[start:end])
        lines[lines.index("History=prova")] = "History=aggiunta"
        lines[lines.index("TypeKey=Undefine")] = "TypeKey=Tab"
        lines.insert(start,_OTHER.replace("fps","help"))
        self.path.write_bytes("\r\n".join(lines).encode())
        self.assertEqual(cfg.status(),"ready")
        cfg.restore()
        expected = [line.replace("ConsoleKey=F6","ConsoleKey=Undefine")
                    for line in lines if '(Command="bl2 ' not in line]
        self.assertEqual(self.path.read_bytes(),"\r\n".join(expected).encode())

    def test_reject_custom_keys_duplicates_rebound_f6_and_foreign_commands(self):
        for old,new in (("ConsoleKey=Undefine","ConsoleKey=F6"),
                        ("ConsoleKey=Undefine","ConsoleKey=Tilde"),
                        ("ConsoleKey=Undefine","ConsoleKey=Undefine\nConsoleKey=Undefine"),
                        ("[Engine.Console]","[Engine.Console]\n[Engine.Console]"),
                        ("TypeKey=Undefine","TypeKey=F6"),
                        ("TypeKey=Undefine",'TypeKey = "f6"  '),
                        ("Name=\"F5\"","Name=\"F6\""),
                        ("Name=\"F5\"","Name=F6"),
                        ('Name="F5",Command="other"','Command="other",Name="F6"'),
                        (_OTHER,'ManualAutoCompleteList=(Command="bl2 stato",Desc="User")')):
            with self.subTest(new=new):
                data = _STOCK.replace(old,new).encode()
                self.path.write_bytes(data)
                self.assertEqual(cfg.status(),"conflict")
                for action in (cfg.install,cfg.restore):
                    with self.assertRaises(PatchError):
                        action()
                self.assertEqual(self.path.read_bytes(),data)
                self.assertFalse(self.backups.exists())

    def test_changed_managed_lines_preserved_even_if_one_entry_conflicts(self):
        cfg.install()
        data = self.path.read_bytes()
        label = cfg.SUGGESTIONS[0][1].encode()
        line = next(row for row in data.splitlines(keepends=True) if label in row)
        for modified in (data.replace(label,b"Edited",1),data.replace(line,b"",1),
                         data.replace(line,line*2,1),data.replace(b"ConsoleKey=F6",b"ConsoleKey=F1")):
            self.path.write_bytes(modified)
            self.assertEqual(cfg.status(),"conflict")
            with self.assertRaises(PatchError):
                cfg.restore()
            self.assertEqual(self.path.read_bytes(),modified)

    def test_game_running_or_unknown_blocks_writes(self):
        for result in (123,OSError("inspection")):
            with self.subTest(result=result), patch.object(cfg.steam_bl2,"_process_id",side_effect=[result]):
                with self.assertRaises(PatchError):
                    cfg.install()
                self.assertEqual(self.path.read_bytes(),_STOCK.encode())
                self.assertFalse(self.backups.exists())
        cfg.install()
        installed = self.path.read_bytes()
        self.pid.return_value = 41
        with self.assertRaises(PatchError):
            cfg.restore()
        self.assertEqual(self.path.read_bytes(),installed)

    def test_start_during_backup_and_concurrent_edit_never_overwrite_live_file(self):
        self.pid.side_effect = [None,55]
        with self.assertRaises(PatchError):
            cfg.install()
        self.assertEqual(self.path.read_bytes(),_STOCK.encode())
        self.assertEqual(list(self.path.parent.iterdir()),[self.path])
        changed = _STOCK.encode()+b"Extra=1"
        def mutate(*,strict):
            self.assertTrue(strict)
            if self.pid.call_count==2:
                self.path.write_bytes(changed)
        self.pid.reset_mock()
        self.pid.side_effect = mutate
        with self.assertRaises(PatchError):
            cfg.install()
        self.assertEqual(self.path.read_bytes(),changed)
        self.assertEqual(list(self.path.parent.iterdir()),[self.path])

    def test_no_write_when_atomic_replace_fails_or_backup_is_damaged(self):
        with patch.object(cfg.os,"replace",side_effect=PermissionError()):
            with self.assertRaises(PatchError):
                cfg.install()
        self.assertEqual(self.path.read_bytes(),_STOCK.encode())
        self.assertEqual(list(self.path.parent.iterdir()),[self.path])
        backup, = self.backups.iterdir()
        backup.write_bytes(b"edited")
        with self.assertRaises(PatchError):
            cfg.install()
        self.assertEqual(self.path.read_bytes(),_STOCK.encode())
        self.assertEqual(backup.read_bytes(),b"edited")

    def test_invalid_missing_or_unsafe_files_are_unavailable(self):
        self.path.unlink()
        self.assertEqual(cfg.status(),"unavailable")
        for data in (b"",b"[Other]\r\nConsoleKey=Undefine",b"\0[Engine.Console]\nConsoleKey=Undefine"):
            self.path.write_bytes(data)
            self.assertEqual(cfg.status(),"unavailable")
            with self.assertRaises(PatchError):
                cfg.install()
            self.assertEqual(self.path.read_bytes(),data)
        self.path.write_bytes(_STOCK.encode())
        with patch.object(cfg.save_backup,"_directory",side_effect=ValueError("not local")):
            self.assertEqual(cfg.status(),"unavailable")
            with self.assertRaises(PatchError):
                cfg.install()
        self.assertFalse(self.backups.exists())

    def test_native_migration_preserves_f6_history_layout_encoding_and_backups(self):
        for bom,codec in ((b"","cp1252"),(codecs.BOM_UTF16_LE,"utf-16-le")):
            with self.subTest(codec=codec):
                original = bom+_STOCK.replace("prova","già").encode(codec)
                self.path.write_bytes(original)
                cfg.install()
                old = self.path.read_bytes()[len(bom):].decode(codec)
                old = old.replace("Desc=", "Desc = ").replace("già","F7 già")
                old = old.replace("ConsoleKey=F6","ConsoleKey=F6 ; F7")
                before = bom+old.encode(codec)
                self.path.write_bytes(before)
                self.assertTrue(cfg.migrate_native())
                updated = self.path.read_bytes()
                expected = old
                self.assertEqual(len(cfg.SUGGESTIONS),len(cfg.NATIVE))
                for cmd,old_label in cfg.SUGGESTIONS:
                    new_cmd = cmd.replace("bl2 basta ","bl2 raduno ")
                    label = dict(cfg.NATIVE)[new_cmd]
                    self.assertNotIn("F7",label)
                    self.assertIn("Invio",label)
                    expected = expected.replace(f'Command="{cmd}"',f'Command="{new_cmd}"')
                    expected = expected.replace(old_label,label)
                self.assertEqual(updated,bom+expected.encode(codec))
                backups = {p.read_bytes() for p in self.backups.iterdir()}
                self.assertTrue({original,before} <= backups)
                with patch.object(cfg,"_replace") as write:
                    self.assertTrue(cfg.migrate_native())
                    write.assert_not_called()
                self.assertTrue(cfg.migrate_native(remove=True))
                restored = _STOCK.replace("prova","F7 già").replace("Desc=", "Desc = ")
                restored = restored.replace("ConsoleKey=Undefine","ConsoleKey=Undefine ; F7")
                self.assertEqual(self.path.read_bytes(),bom+restored.encode(codec))
                self.assertFalse(cfg.migrate_native(remove=True))

    def test_native_rename_preserves_custom_history_formatting_and_original_backup(self):
        cfg.install()
        def image(rows):
            entries = "".join(f'  ManualAutoCompleteList = (Command = "{cmd}", Desc = "{desc}   ")\n'
                              for cmd,desc in reversed(rows))
            custom = _STOCK.replace("History=prova","History=bl2 basta on")
            return custom.replace("ConsoleKey=Undefine",entries+"ConsoleKey=F6").encode()
        source = image([("bl2 "+key,"BL2 Mod | Invio | "+hint) for key,hint in _PREVIOUS])
        self.path.write_bytes(source)
        self.assertTrue(cfg.migrate_native())
        self.assertEqual(self.path.read_bytes(),image(cfg.NATIVE))
        self.assertEqual({p.read_bytes() for p in self.backups.iterdir()},{_STOCK.encode(),source})
        for action in ("on","off"):
            self.assertIn("Raduno con un giocatore",dict(cfg.NATIVE)["bl2 raduno "+action])
            self.assertNotIn("bl2 basta "+action,dict(cfg.NATIVE))
        self.assertTrue(all(k.isascii() and v.isascii() for k,v in cfg.NATIVE))
        with patch.object(cfg,"_replace") as write:
            self.assertTrue(cfg.migrate_native())
            write.assert_not_called()

    def test_native_remove_also_recognizes_exact_previous_set(self):
        old = cfg._plan(_STOCK.encode(),cfg.PREVIOUS_NATIVE)[1]
        self.path.write_bytes(old)
        self.assertTrue(cfg.migrate_native(remove=True))
        self.assertEqual(self.path.read_bytes(),_STOCK.encode())
        self.assertEqual([p.read_bytes() for p in self.backups.iterdir()],[old])

    def test_migration_skips_missing_or_foreign_settings_and_partial_edits(self):
        self.path.unlink()
        self.assertFalse(cfg.migrate_native())
        self.assertFalse(self.path.exists())
        stock = _STOCK.encode()
        legacy = cfg._plan(stock)[1]
        native = cfg._plan(stock,cfg.NATIVE)[1]
        previous = cfg._plan(stock,cfg.PREVIOUS_NATIVE)[1]
        for data in (stock, stock.replace(b"Undefine",b"F6"), b"broken",
                     legacy.replace(b"F7",b"F8",1), native.replace(b"Invio",b"F7",1),
                     previous.replace(b"bl2 basta on",b"bl2 raduno on"),
                     previous.replace(b"Attiva Basta Uno",b"Attiva altro"),
                     previous.replace(cfg.PREVIOUS_NATIVE[0][1].encode(),cfg.NATIVE[0][1].encode()),
                     previous.replace(_OTHER.encode(),_OTHER.replace("show fps","bl2 custom").encode()),
                     native.replace(b"ConsoleKey=F6",b"ConsoleKey=Tab"),
                     native.replace(b"BL2 Mod",b"Edited",1)):
            self.path.write_bytes(data)
            self.assertFalse(cfg.migrate_native())
            self.assertFalse(cfg.migrate_native(remove=True))
            self.assertEqual(self.path.read_bytes(),data)
        self.path.write_bytes(legacy)
        self.assertFalse(cfg.migrate_native(remove=True))
        self.assertEqual(self.path.read_bytes(),legacy)
        self.assertFalse(self.backups.exists())

    def test_migration_declines_running_game_or_failed_backup_and_replace(self):
        cfg.install()
        before = self.path.read_bytes()
        self.pid.side_effect = [None,55]
        self.assertFalse(cfg.migrate_native())
        self.pid.side_effect = None
        with patch.object(cfg,"_backup",side_effect=PatchError("unavailable")):
            self.assertFalse(cfg.migrate_native())
        with patch.object(cfg.os,"replace",side_effect=PermissionError()):
            self.assertFalse(cfg.migrate_native())
        self.assertEqual(self.path.read_bytes(),before)
        self.assertEqual(list(self.path.parent.iterdir()),[self.path])
