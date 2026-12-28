"""Only synthetic UE3 INIs in per-test directories. Never start BL2 or Steam."""
import codecs
import os
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
import server_graphics as graphics
import server_watch


_INI = """[Engine.Engine]
NetworkDevice=KeepNetwork
MaxSmoothedFrameRate=62
AudioDevice=KeepAudio
[SystemSettings]
bUseMaxQualityMode=True
  FramerateLocking = 6  ; keep comment
UseVsync=True
bAutoDetectSettings=True
Fullscreen=True
WindowedFullscreen=True
TextureQuality=0
ViewDistance=2
DetailMode=2
FoliageDrawRadiusMultiplier=1.000000
PhysXLevel=2
MaxAnisotropy=8
FXAA=True
NumberOfDecals=2
DynamicDecals=True
DynamicShadows=True
LightEnvironmentShadows=True
Bloom=True
LensFlares=True
bAllowLightShafts=True
AmbientOcclusion=True
DepthOfField=True
MotionBlur=True
Distortion=True
FilteredDistortion=True
PopulationAdjustment=-40
DynamicLights=True
ShadowSplit=0.10
ShadowSplit=0.90
TEXTUREGROUP_UI=(LODBias=0)
[SystemSettingsMobile]
DynamicShadows=True
[WillowGame.WillowGameEngine]
bPauseLostFocusWindowed=TRUE
bMuteAudioWhenNotInFocus=False
[IniVersion]
0=123.00
; qualità"""


class GraphicsTests(unittest.TestCase):
    def test_native_60_fps_and_low_settings_in_private_profile_only(self):
        profile = graphics._profile(_INI.encode()).decode()
        for setting in ("  FramerateLocking = 3  ; keep comment", "UseVsync=False",
                        "DynamicShadows=False", "LightEnvironmentShadows=False","DynamicLights=False",
                        "TextureQuality=2", "ViewDistance=0", "PhysXLevel=0",
                        "DetailMode=0", "MaxAnisotropy=0", "DynamicDecals=False",
                        "FXAA=False", "Bloom=False", "LensFlares=False",
                        "MotionBlur=False", "AmbientOcclusion=False", "Distortion=False",
                        "FilteredDistortion=False", "bAllowLightShafts=False",
                        "bPauseLostFocusWindowed=False", "Fullscreen=False"):
            self.assertIn(setting, profile.splitlines())
        self.assertEqual(profile.count("\n"), _INI.count("\n"))
        for keep in ("NetworkDevice=KeepNetwork", "AudioDevice=KeepAudio",
                     "PopulationAdjustment=-40", "bMuteAudioWhenNotInFocus=False",
                     "TEXTUREGROUP_UI=(LODBias=0)",
                     "ShadowSplit=0.10\nShadowSplit=0.90", "MaxSmoothedFrameRate=62",
                     "[SystemSettingsMobile]\nDynamicShadows=True", "[IniVersion]\n0=123.00"):
            self.assertIn(keep, profile)

    def test_reversible_optional_settings_only_in_the_pc_section(self):
        post = "DefaultPostProcessName=WillowEngineMaterials.WillowScenePostProcess"
        sample = _INI.replace("[Engine.Engine]","[Engine.Engine]\n"+post)
        sample = sample.replace("FXAA=True","FXAA=True\nSpeedTreeFronds=True\nSpeedTreeLeaves=True\n"
            "ScreenPercentage=100.000000\nUpscaleScreenPercentage=True\nSkeletalMeshLODBias=0\n"
            "StaticDecals=True\nDropParticleDistortion=False\nFogVolumes=True\nMaxMultiSamples=4")
        sample = sample.replace("[SystemSettingsMobile]","[SystemSettingsMobile]\nSpeedTreeLeaves=True")
        result = graphics._profile(sample.encode()).decode()
        for line in ("DynamicLights=False","ScreenPercentage=50.000000","SpeedTreeLeaves=False",
                     "SpeedTreeFronds=False","StaticDecals=False","DropParticleDistortion=True",
                     "FogVolumes=False","MaxMultiSamples=1","SkeletalMeshLODBias=0",
                     "DefaultPostProcessName=WillowEngineMaterials.RyanScenePostProcess",
                     "[SystemSettingsMobile]\nSpeedTreeLeaves=True"):
            self.assertIn(line,result)
        self.assertEqual(graphics._profile(result.encode()),result.encode())
        previous = graphics._profile(sample.encode(),minimum=False).decode()
        for line in ("DynamicLights=True","ScreenPercentage=100.000000","SpeedTreeFronds=True",post):
            self.assertIn(line,previous)
        for edit in ("UpscaleScreenPercentage=unavailable","", "UpscaleScreenPercentage=True\n"
                     "UpscaleScreenPercentage=True"):
            self.assertIn(b"ScreenPercentage=100.000000",graphics._profile(
                sample.replace("UpscaleScreenPercentage=True",edit).encode()))
        for edit in (post+"\n"+post,"DefaultPostProcessName=Custom"):
            self.assertNotIn(b"RyanScene",graphics._profile(sample.replace(post,edit).encode()))

    def test_encoding_newlines_and_reapplication_are_lossless(self):
        for codec, bom in (("latin-1", b""), ("utf-8", codecs.BOM_UTF8),
                           ("utf-16-le", codecs.BOM_UTF16_LE), ("utf-16-be", codecs.BOM_UTF16_BE)):
            with self.subTest(codec=codec):
                sample = _INI.replace("\n", "\r\n")
                output = graphics._profile(bom + sample.encode(codec))
                self.assertTrue(output.startswith(bom))
                self.assertTrue(output.endswith("\r\n; qualità".encode(codec)))
                self.assertEqual(output.count("\r\n".encode(codec)), sample.count("\n"))
                self.assertEqual(graphics._profile(output), output)

    def test_ambiguous_or_incomplete_ini_is_rejected(self):
        for edit in ("", "Bloom=True\nBLOOM=False", "Bloom=Unknown", "+Bloom=True",
                     "Bloom=True\n[systemsettings]", "Bloom=True\n[Broken", "Bloom=True\0"):
            with self.subTest(edit=edit), self.assertRaises(ValueError):
                graphics._profile(_INI.replace("\nBloom=True", "\n" + edit).encode())
        with self.assertRaises(ValueError):
            graphics._profile(_INI.replace("[IniVersion]", "[Other]").encode())

    def test_steam_argument_does_not_rely_on_nested_quoting(self):
        self.assertTrue(graphics._single_token(r"C:\Local\BL2ModHost\MonitorEngine.ini"))
        for invalid in ("name", "C:/Local Profile/app.ini", "C:/Local+exec/app.ini",
                        'C:/Local/"-foo"', "C:/Local/\r-injected.ini", "C:/"+"x"*250):
            self.assertFalse(graphics._single_token(invalid))


class GraphicsLaunchTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.local = root / "Local"
        self.local.mkdir()
        self.engine = root / "Game" / "Config" / "WillowEngine.ini"
        self.engine.parent.mkdir(parents=True)
        self.engine.write_bytes(_INI.encode())
        self.target = self.local / "BL2ModHost" / "MonitorEngine.ini"
        self.enterContext(patch.object(graphics.map_bl2, "_directory", return_value=root/"Game"/"Logs"))
        self.enterContext(patch.dict(os.environ, LOCALAPPDATA=str(self.local)))
        # Test runners may place temporary folders under a path containing spaces.
        self.safe = self.enterContext(patch.object(graphics, "_single_token", return_value=True))
        self.log = []

    def test_monitor_override_is_rebuilt_without_editing_game_config(self):
        before = self.engine.stat().st_mtime_ns
        args = graphics.launch_args(self.log.append)
        self.assertEqual(args, ("-ENGINEINI=" + str(self.target),))
        self.assertEqual(self.target.read_bytes(), graphics._profile(_INI.encode()))
        self.assertEqual(self.engine.stat().st_mtime_ns, before)
        self.assertEqual(self.engine.read_bytes(), _INI.encode())
        self.assertEqual(list(self.engine.parent.iterdir()), [self.engine])
        self.target.write_bytes(b"changed by UE3")
        current = _INI.replace("KeepAudio", "NewAudio").encode()
        self.engine.write_bytes(current)
        self.assertEqual(graphics.launch_args(self.log.append), args)
        self.assertEqual(self.target.read_bytes(), graphics._profile(current))
        self.assertEqual(self.engine.read_bytes(), current)
        self.assertEqual(len(list(self.target.parent.iterdir())), 2)
        self.assertNotIn(str(self.local), "".join(self.log))

    def test_recovery_survives_monitor_restart_and_preserves_personal_settings(self):
        self.assertTrue(graphics.launch_args(self.log.append))
        graphics.recover()
        safe = self.target.with_name("MonitorSafe.ini")
        self.assertEqual(graphics.launch_args(self.log.append),("-ENGINEINI="+str(safe),))
        self.assertIn(b"DynamicLights=True",safe.read_bytes())
        self.assertIn(b"DynamicLights=False",self.target.read_bytes())
        self.assertEqual(self.engine.read_bytes(),_INI.encode())

    def test_missing_source_or_unsuitable_path_falls_back_with_no_side_effects(self):
        self.safe.return_value = False
        self.assertEqual(graphics.launch_args(self.log.append), ())
        self.safe.return_value = True
        self.engine.unlink()
        self.assertEqual(graphics.launch_args(self.log.append), ())
        self.assertFalse(self.target.parent.exists())
        self.assertFalse(self.engine.exists())
        self.assertNotIn(str(self.local), "".join(self.log))

    def test_only_windowed_monitor_passes_a_single_engine_override_to_steam(self):
        args = graphics.launch_args(self.log.append)
        steam = self.local / "Steam.exe"
        with patch.object(server_watch.subprocess, "Popen") as popen, \
                patch.object(server_watch.subprocess, "CREATE_NO_WINDOW", 0x08000000, create=True):
            server_watch._launch(steam, window=(1024, 576), graphics=args)
            self.assertEqual(popen.call_args.args[0], [
                str(steam), "-applaunch", "49520", "-NoLauncher", "-NoStartupMovies",
                "-Windowed", "-ResX=1024", "-ResY=576", "-NoSplash",
                "-ENGINEINI=" + str(self.target)])
            self.assertFalse(popen.call_args.kwargs.get("shell"))
            server_watch._launch(steam, graphics=args)
            self.assertEqual(popen.call_args.args[0], [
                str(steam), "-applaunch", "49520", "-NoLauncher", "-NoStartupMovies"])

    def test_unowned_folder_is_never_overwritten(self):
        self.target.parent.mkdir()
        self.target.write_bytes(b"private")
        self.assertEqual(graphics.launch_args(self.log.append), ())
        self.assertEqual(self.target.read_bytes(), b"private")

    def test_linked_source_and_target_are_rejected(self):
        self.assertTrue(graphics.launch_args(self.log.append))
        original = Path.lstat
        for linked in (self.engine, self.target):
            def lstat(path):
                info = original(path)
                if path == linked:
                    # Simulate a second hard link without requiring NTFS privileges.
                    return SimpleNamespace(st_mode=info.st_mode, st_nlink=2)
                return info
            with self.subTest(linked=linked.name), patch.object(Path, "lstat", lstat):
                self.assertEqual(graphics.launch_args(self.log.append), ())
            self.assertEqual(self.engine.read_bytes(), _INI.encode())
            self.assertEqual(self.target.read_bytes(), graphics._profile(_INI.encode()))

    def test_concurrent_edit_cancels_publication_without_reverting_user_changes(self):
        read = graphics.save_backup._read
        def changing(path, limit, expected=None):
            if path == self.engine and expected is not None:
                self.engine.write_bytes(b"changed during launch")
            return read(path, limit, expected)
        with patch.object(graphics.save_backup, "_read", changing):
            self.assertEqual(graphics.launch_args(self.log.append), ())
        self.assertFalse(self.target.exists())
        self.assertEqual(self.engine.read_bytes(), b"changed during launch")

    def test_write_error_preserves_both_configs_and_never_uses_stale_profile(self):
        self.assertTrue(graphics.launch_args(self.log.append))
        self.target.write_bytes(b"previous")
        with patch.object(graphics.os, "replace", side_effect=PermissionError("private path")):
            self.assertEqual(graphics.launch_args(self.log.append), ())
        self.assertEqual(self.target.read_bytes(), b"previous")
        self.assertEqual(self.engine.read_bytes(), _INI.encode())
        self.assertEqual(len(list(self.target.parent.iterdir())), 2)
        self.assertNotIn("private path", "".join(self.log))
