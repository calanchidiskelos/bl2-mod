"""Synthetic viewport and INI. No installed game or external services."""
from pathlib import Path
import sys
from types import SimpleNamespace as Obj
import unittest
from unittest.mock import patch
from zipfile import ZipFile
from io import BytesIO

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"app"))
from ingame import minimal_render as m
import runtime_build
import server_link


class Trial(unittest.TestCase):
    def setUp(self):
        self.r = m.MinimalRender()
        self.r.profile = "MonitorEngine.ini"
        self.alone = self.enterContext(patch.object(m,"_alone",return_value=True))
        self.pc = Obj(IsPrimaryPlayer=lambda:True,IsLoadingMoviePlaying=lambda:False,
                      bCinematicMode=False,bReturningToMenu=False,PlayerReplicationInfo=Obj(bGFxMenuOpen=False),
                      Player=Obj(ViewportClient=Obj(bDisableWorldRendering=False)),ConsoleCommand=self.command)
        self.commands = []
        self.flags = dict(fog=True,foliage=False,particles=True,staticmeshes=True,skelmeshes=True)
        self.scale = 50

    def command(self,text,log):
        self.assertIs(log,False)
        self.commands.append(text)
        if text=="SHOW":
            return "\n".join(f"{k}={int(v)}" for k,v in self.flags.items())
        if text.startswith("SHOW "):
            key = text.split()[1].lower()
            self.flags[key] = not self.flags[key]
        if text=="SCALE DUMP":
            return "UpscaleScreenPercentage=True\r\nScreenPercentage="+str(self.scale)+".000000\r\n"
        if text.startswith("SCALE SET"):
            self.scale = int(text.split()[-1])
        return ""

    def calibrate(self):
        for t in range(0,60):
            self.r.update(self.pc,t,True,False)

    def test_steps_are_bounded_and_leave_skeletal_and_external_flags_untouched(self):
        self.calibrate()
        self.assertEqual(self.r.report(),(10,13,0))
        self.assertEqual([int(c.split()[-1]) for c in self.commands if c.startswith("SCALE SET")],[25,20,10])
        self.assertNotIn("SHOW FOLIAGE",self.commands)
        self.assertTrue(self.flags["skelmeshes"])
        self.assertFalse(self.r.hold)
        count = len(self.commands)
        self.calibrate()
        self.assertEqual(len(self.commands),count)

    def test_muzzle_stall_latches_restoration_no_double_toggle(self):
        self.calibrate()
        self.flags["fog"] = True
        with patch.object(self.r.guard,"observe",return_value=True) as observe:
            self.r.update(self.pc,80,False,True)
            after = self.commands[:]
            self.r.update(self.pc,81,False,True)
            self.r.update(self.pc,82,True,False)
            self.assertEqual(observe.call_count,2)
            observe.assert_called_with(self.pc,81)
            self.assertEqual(self.commands,after)
        self.assertEqual(self.r.report(),(100,0,1))
        self.assertTrue(self.flags["fog"] and self.flags["skelmeshes"] and self.flags["particles"])
        self.assertFalse(self.flags["foliage"])
        self.assertEqual(self.commands.count("SHOW FOG"),1)
        self.assertEqual(self.commands.count("SCALE SET ScreenPercentage 100"),1)

    def test_join_interrupts_calibration_and_pending_connection_prevents_it(self):
        self.alone.return_value = False
        self.calibrate()
        self.assertFalse(self.commands)
        self.alone.return_value = True
        self.r.update(self.pc,62,True,False)
        self.r.update(self.pc,69,True,True)
        self.r.update(self.pc,90,True,False)
        self.assertEqual(self.commands,["SCALE DUMP","SHOW"])
        self.assertFalse(self.r.hold)

    def test_unsupported_commands_never_cause_blind_writes(self):
        for response in ("","UpscaleScreenPercentage=True","ScreenPercentage=50\nScreenPercentage=50",
                         "command not recognized","ScreenPercentage=100.0"):
            with self.subTest(response=response):
                self.set_trial(response)
                self.assertFalse(self.r.hold)
                self.assertFalse(any(c.startswith(("SHOW ","SCALE SET")) for c in self.commands))

    def set_trial(self,response):
        self.r = m.MinimalRender()
        self.r.profile = "MonitorEngine.ini"
        self.pc.ConsoleCommand = lambda c,log:self.commands.append(c) or response
        self.calibrate()

    def test_previous_profile_and_unmanaged_launch_never_write(self):
        for name in ("MonitorSafe.ini",""):
            self.r.profile = name
            self.calibrate()
            self.assertFalse(self.commands)

    def test_ignored_set_rolls_back(self):
        self.flags = {}
        def ignored(c,log):
            if c=="SCALE SET ScreenPercentage 25":
                return ""
            return self.command(c,log)
        self.pc.ConsoleCommand = ignored
        self.calibrate()
        self.assertEqual(self.r.report(),(100,0,1))

    def test_wire_validation(self):
        self.assertEqual(server_link.graphics_state([20,15,0]),(20,15,0))
        for row in ([],None,[30,0,0],[10,16,0],[10,True,0],[10,1,3],{},[0,0,0,1]):
            self.assertIsNone(server_link.graphics_state(row))

    def test_bundle_has_both_helpers(self):
        with ZipFile(BytesIO(runtime_build.portable_bundle("0.10.3"))) as data:
            for name in ("minimal_render","muzzle_guard"):
                self.assertIn("bl2_mod/"+name+".py",data.namelist())
