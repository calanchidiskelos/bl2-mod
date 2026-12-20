"""Import the generated archive using a fake SDK. No live BL2 process."""
import importlib
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
import file_sync
import offline_component as component


class ArchiveTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        archive = Path(tmp.name) / "bl2_mod_offline.sdkmod"
        archive.write_bytes(component.package())
        self.pri = object()
        self.world = SimpleNamespace(NetMode=2, GRI=SimpleNamespace(PRIArray=[self.pri]))
        self.pc = SimpleNamespace(WorldInfo=self.world, PlayerReplicationInfo=self.pri,
                                  Class=SimpleNamespace(Name="WillowPlayerController"),
                                  bDeleteMe=False, AttemptOfflineTransition=Mock())
        self.engine = SimpleNamespace(GamePlayers=[SimpleNamespace(Actor=self.pc)],
                                      GetCurrentWorldInfo=lambda: self.world)
        registration = Mock(return_value=SimpleNamespace(is_enabled=True))
        sdk = SimpleNamespace(ENGINE=self.engine, get_pc=lambda **kw: self.pc,
                              Game=SimpleNamespace(BL2=2), CoopSupport=SimpleNamespace(HostOnly=1),
                              build_mod=registration, hook=lambda name: lambda fn: fn)
        self.enterContext(patch.dict(sys.modules, {"mods_base": sdk}))
        self.enterContext(patch.object(sys, "path", [str(archive)] + sys.path))
        self.module = importlib.import_module("bl2_mod_offline")
        registration.assert_called_once()
        self.assertEqual(registration.call_args.kwargs["hooks"], [self.module._tick])

    def test_frontend_no_pawn_no_menu_and_no_double_request(self):
        self.module._tick(None, None, None, None)
        self.pc.AttemptOfflineTransition.assert_not_called()
        self.assertEqual(self.module._offline(), "sent")
        self.assertEqual(self.module._offline(), "busy")
        self.pc.AttemptOfflineTransition.assert_called_once_with(False)

    def test_refuse_joiner_or_incomplete_context(self):
        for mode, players in [(3, [self.pri]), (2, [self.pri, object()]), (2, []), (0, [object()])]:
            self.world.NetMode = mode
            self.world.GRI.PRIArray = players
            self.assertIn(self.module._offline(), ("alone_required", "unavailable"))
        self.world.GRI = None
        self.assertEqual(self.module._offline(), "unavailable")
        self.pc.AttemptOfflineTransition.assert_not_called()

    def test_listener_runs_only_on_request(self):
        with patch.object(self.module, "Listener") as make:
            self.module._enable()
            self.module._tick(None, None, None, None)
            make.return_value.tick.assert_called_once_with(self.module._offline)
            self.module._disable()
            make.return_value.close.assert_called_once()
        self.pc.AttemptOfflineTransition.assert_not_called()


class AutomationTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name) / "game"
        exe = self.root / component._EXE
        exe.parent.mkdir(parents=True)
        exe.touch()
        self.flag = Path(temp.name) / "automazione.local.json"
        self.enterContext(patch.object(file_sync, "_FLAG", self.flag))
        self.enterContext(patch.object(file_sync.local_sdk, "ensure_installed", return_value="SDK simulato"))
        self.info = {"folder": str(self.root), "status": "installed", "build": "9218157", "pid": None}
        self.enterContext(patch.object(component.steam_bl2, "probe", return_value=self.info))

    def test_opt_in_and_repair_only_missing(self):
        target = self.root / "sdk_mods" / component._FILE
        self.assertFalse(file_sync.enabled())
        self.assertEqual(file_sync.sync(self.info), "")
        self.assertFalse(target.exists())
        file_sync.set_enabled(True)
        self.assertIn("creato", file_sync.sync(self.info))
        self.assertEqual(target.read_bytes(), component.package())
        target.unlink()
        self.assertIn("creato", file_sync.sync(self.info))
        target.write_bytes(b"custom")
        file_sync.sync(self.info)
        self.assertEqual(target.read_bytes(), b"custom")
        file_sync.set_enabled(False)
        self.assertFalse(file_sync.enabled())
        self.assertEqual(target.read_bytes(), b"custom")

    def test_dont_touch_unknown_pref_or_game_update(self):
        self.flag.write_bytes(b"custom")
        with self.assertRaises(component.PatchError):
            file_sync.set_enabled(True)
        self.assertEqual(self.flag.read_bytes(), b"custom")
        self.flag.unlink()
        file_sync.set_enabled(True)
        self.assertEqual(file_sync.sync(dict(self.info, status="updating")), "")
        self.assertFalse((self.root / "sdk_mods").exists())
