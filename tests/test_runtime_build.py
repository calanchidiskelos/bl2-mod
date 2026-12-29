"""Smoke-test the real isolated archive, without launching or attaching to BL2."""
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import os
import shutil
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
            self.assertIn("bl2_mod/rank50.py",z.namelist())
            self.assertIn("bl2_mod/onslaught.py",z.namelist())
            self.assertIn("bl2_mod/vendors.py",z.namelist())
            self.assertIn("bl2_mod/shop_pools.py",z.namelist())
            self.assertIn("bl2_mod/fifth_damage.py",z.namelist())
            self.assertIn("bl2_mod/damage_watch.py",z.namelist())
            for name in z.namelist():
                self.assertTrue(name.startswith("bl2_mod/") and name.endswith(".py"))
                for token in (b"unrealsdk",b"import tkinter",b"from tkinter",b"OpenProcess",b"import subprocess"):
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
from bl2_mod import runtime, menu, local_session, solo_bl2, steam_bl2, deathtrap, diagnostic
report = diagnostic.self_test()
assert report["handlers"] >= 42
assert report["simulated"] == ["ServerSay","ServerTeamSay","F8","PostBeginPlay","TakeDamage"]
assert solo_bl2._session is local_session.session
assert steam_bl2.probe is local_session.probe
assert not {"apply","_ensure_closed","_keep_original"}.intersection(vars(deathtrap))
assert callable(deathtrap.build) and callable(deathtrap._identify)
assert deathtrap.inspect_game({}).compatible is False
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

    def test_early_boot_and_f8_without_engine_enums(self):
        self._boot(False)

    @unittest.skipUnless(os.getenv("BL2_DRIVER_TEST_DIR"), "Set BL2_DRIVER_TEST_DIR to test the native driver")
    def test_boot_with_verified_native_driver(self):
        self._boot(True)

    def _boot(self, native):
        # Exercise the installed entry point, including its exception handler.
        with tempfile.TemporaryDirectory() as folder:
            boot = Path(folder)/"__main__.py"
            boot.write_bytes(self.own[service._START])
            (boot.parent/"bl2_mod.zip").write_bytes(self.payload)
            if native:
                target = Path(folder)/"Programs/BL2 Mod/Indipendente/0.3.0/native/x64"
                target.mkdir(parents=True)
                shutil.copyfile(Path(os.environ["BL2_DRIVER_TEST_DIR"])/"x64/bl2_driver.dll",
                                target/"bl2_driver.dll")
            script = """
import runpy, sys, threading
from enum import IntFlag
from types import SimpleNamespace
from unittest.mock import Mock, patch
sdk = sys.modules["unrealsdk"] = Mock()
sdk.find_enum.side_effect = ValueError("Couldn't find enum 'EInputEvent'")
sdk.commands.has_command.return_value = False
sys.path.insert(0,sys.argv[1])
from bl2_mod import local_session
sys.path.pop(0)
local_session.probe = Mock()

def workers():
    return [t for t in threading.enumerate() if t.name=="BL2 Mod"]

def startup():
    result = {}
    loader = threading.Thread(target=lambda: result.update(runpy.run_path(sys.argv[2])))
    loader.start()
    loader.join()
    launch = result["_bl2_mod"]
    assert launch.instance is None and not workers()
    name,phase,_,begin = sdk.hooks.add_hook.call_args.args
    assert name.endswith(":PostRender") and phase is sdk.hooks.Type.PRE
    begin(None,None,None,None)
    begin(None,None,None,None)
    return launch.instance

with patch("bl2_mod.bridge.Panel",side_effect=RuntimeError("test")):
    assert startup() is None
    assert not workers()
    sdk.logging.error.assert_called_once()
    sdk.logging.error.reset_mock()

# A missing mandatory event must roll back only the callbacks already bound.
sdk.hooks.add_hook.side_effect = lambda event,*_: event != "WillowGame.WillowUIInteraction:InputKey"
assert startup() is None
assert not workers()
assert sdk.hooks.remove_hook.call_count == sdk.hooks.add_hook.call_count-1 > 0
assert not sdk.commands.remove_command.called
sdk.reset_mock()
# Losing either damage observer during a real launch leaves the game and
# the rest of the bridge running, unlike the strict offline inventory check.
for missing in (sdk.hooks.Type.POST_UNCONDITIONAL, sdk.hooks.Type.PRE):
    sdk.hooks.add_hook.side_effect = lambda event,phase,*_: (
        event != "WillowGame.WillowAIPawn:TakeDamage" or phase is not missing)
    ui = startup()
    assert ui is not None and not ui.damage_available
    try:
        sdk.logging.error.assert_not_called()
        assert ui.runtime.chat_filter_available and ui.runtime.lobby.available
    finally:
        ui.shutdown()
    assert not workers()
    sdk.reset_mock()
# The real adapter may return False for the first subscription and still
# deliver the PRE callback several seconds later on the game thread.
sdk.hooks.add_hook.side_effect = lambda event,phase,ident,fn: ident != "bl2_mod.start"
ui = startup()
assert ui is not None, sdk.logging.error.call_args
from bl2_mod.driver import Driver
assert isinstance(ui.events.driver, Driver) == (sys.argv[3] == "native")
if sys.argv[3] == "native":
    assert ui.events.driver.count == len(ui.events.handlers)+1
sdk.logging.info.assert_any_call("BL2 Mod | Attendo il primo fotogramma di gioco.")
sdk.logging.error.assert_not_called()
try:
    assert len(workers())==1
    sdk.find_enum.assert_not_called()
    sdk.find_object.assert_not_called()
    callbacks = {args[0]: args[3] for args, _ in sdk.hooks.add_hook.call_args_list}
    key = callbacks["WillowGame.FrontendGFxMovie:SharedHandleInputKey"]
    class Input(IntFlag):
        Pressed, Released, Repeat = 0, 1, 2
    with patch.object(ui.runtime,"request",return_value=True) as request:
        for event in (Input.Pressed,Input.Repeat,Input.Released):
            assert key(None,SimpleNamespace(ukey="F8",uevent=event),None,None)==(sdk.hooks.Block, True)
        assert ui.controls.opened
        request.assert_called_once_with("status",None)
        key(None,SimpleNamespace(ukey="F8",uevent=Input.Pressed),None,None)
        assert not ui.controls.opened
    host = SimpleNamespace(WorldInfo=SimpleNamespace(NetMode=2))
    sdk.find_object.return_value = SimpleNamespace(GamePlayers=[SimpleNamespace(Actor=host)])
    ui.runtime._session_options["commands_only"] = True
    chat = callbacks["Engine.PlayerController:ServerSay"]
    assert chat(host,SimpleNamespace(msg="example"),None,None) is sdk.hooks.Block
    sdk.logging.error.assert_not_called()
finally:
    ui.shutdown()
assert chat(host,SimpleNamespace(msg="stale"),None,None) is None
if sys.argv[3] == "native":
    assert ui.events.driver.closed and not ui.events.driver.count
assert not workers()
"""
            run = subprocess.run([sys.executable,"-B","-I","-c",script,
                                  str(boot.parent/"bl2_mod.zip"),str(boot),"native" if native else "compat"],
                                 env=dict(os.environ,LOCALAPPDATA=str(boot.parent.resolve())),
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
        desktop = items["app/deathtrap.py"]
        self.assertIn(b"class PatchError(",desktop)
        self.assertIn(b"import lzo1x",desktop)
        for token in (b"def apply(",b"os.replace(",b"def _keep_original(",b"from . import"):
            self.assertNotIn(token,desktop)
        self.assertNotIn("app/manager.py",items)
        self.assertNotIn("app/overlay.py",items)
        self.assertNotIn(b"Dashboard",items["app/__main__.py"])
        self.assertEqual([p for p in items if p.endswith((".dll",".pyd",".sdkmod",".zip"))],
                         ["app/bl2_mod.zip"])
