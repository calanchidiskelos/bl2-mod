"""Smoke-test the real isolated archive, without launching or attaching to BL2."""
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"app"))
import game_install as service


class TestRuntimeBuild(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.own = service._own()
        cls.payload = cls.own[service._BUNDLE]

    def test_self_contained(self):
        boot = self.own[service._START]
        self.assertIn(sha256(self.payload).hexdigest().encode(),boot)
        self.assertNotIn(b"__BUNDLE_SHA__",boot)
        compile(boot,"__main__.py","exec")
        with ZipFile(BytesIO(self.payload)) as z:
            self.assertIn("bl2_mod/loot_filter.py",z.namelist())
            self.assertIn("bl2_mod/map_target.py",z.namelist())
            for name in z.namelist():
                self.assertTrue(name.startswith("bl2_mod/") and name.endswith(".py"))
                for token in (b"import tkinter",b"from tkinter",b"OpenProcess",b"import subprocess"):
                    self.assertNotIn(token,z.read(name))

    def test_import_and_idle(self):
        with tempfile.TemporaryDirectory() as folder:
            p = Path(folder)/"bl2_mod.zip"
            p.write_bytes(self.payload)
            script = """
import sys, importlib, zipfile
sys.path.insert(0,sys.argv[1])
with zipfile.ZipFile(sys.argv[1]) as z:
    for name in z.namelist():
        importlib.import_module(name[:-3].replace("/","."))
from bl2_mod import runtime, menu, local_session, solo_bl2, steam_bl2
assert solo_bl2._session is local_session.session
assert steam_bl2.probe is local_session.probe
rt = runtime.Runtime()
try:
    ui = menu.Menu(rt)
    assert not ui.visible and not rt._core.active and not rt.drain()
    assert "unrealsdk" not in sys.modules and "tkinter" not in sys.modules
finally:
    assert rt.close(2.)
"""
            run = subprocess.run([sys.executable,"-B","-I","-c",script,str(p)],
                                 capture_output=True,text=True,timeout=30)
            self.assertEqual(run.returncode,0,run.stderr)

    def test_installer_inventory(self):
        sys.path.insert(0,str(ROOT))
        try:
            from build_installer import files
            items = files()
        finally:
            sys.path.remove(str(ROOT))
        self.assertEqual(items["app/bl2_mod.zip"],self.payload)
        self.assertNotIn("app/manager.py",items)
        self.assertNotIn("app/overlay.py",items)
        self.assertNotIn(b"Dashboard",items["app/__main__.py"])
        self.assertEqual([p for p in items if p.endswith((".dll",".pyd",".sdkmod",".zip"))],
                         ["app/bl2_mod.zip"])
