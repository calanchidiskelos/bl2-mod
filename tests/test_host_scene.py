"""Local viewport ownership, monitor lease and safe fallback without launching a game."""
import os
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace as Obj
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"app"))
import server_link as link
from ingame.host_scene import HostScene
from ingame import server_mode


def viewport():
    return Obj(Class=Obj(Name="WillowGameViewportClient"),bDisableWorldRendering=False)


class SceneTests(unittest.TestCase):
    def setUp(self):
        self.scene = HostScene()
        self.scene.weak = lambda obj: lambda:obj
        self.view = viewport()
        self.pc = Obj(Player=Obj(Class=Obj(Name="LocalPlayer"),ViewportClient=self.view),
                      IsPrimaryPlayer=lambda:True,IsLoadingMoviePlaying=lambda:False,bReturningToMenu=False,
                      bCinematicMode=False,PlayerReplicationInfo=Obj(bGFxMenuOpen=False))
        self.pc.Player.Actor = self.pc

    def test_repeated_restore_and_enable(self):
        self.assertEqual(self.scene.update(self.pc,False),"normal")
        for _ in range(2):
            self.assertEqual(self.scene.update(self.pc,True),"paused")
            self.assertIs(self.view.bDisableWorldRendering, True)
        self.assertEqual(self.scene.restore(),"normal")
        self.assertEqual(self.scene.restore(),"normal")
        self.assertIs(self.view.bDisableWorldRendering, False)

    def test_never_undo_external_suppression(self):
        self.view.bDisableWorldRendering=True
        self.assertEqual(self.scene.update(self.pc,True),"external")
        self.scene.restore()
        self.assertIs(self.view.bDisableWorldRendering,True)

    def test_never_modify_guest_or_menu_viewport(self):
        for instance,key,value in ((self.pc,"IsPrimaryPlayer",lambda:False),
                (self.pc.Player,"Actor",None),(self.pc,"IsLoadingMoviePlaying",lambda:True),
                (self.pc,"bReturningToMenu",True),(self.pc,"bCinematicMode",True),
                (self.pc.PlayerReplicationInfo,"bGFxMenuOpen",True)):
            with self.subTest(key=key):
                self.scene.update(self.pc,True)
                with patch.object(instance,key,value):
                    self.scene.update(self.pc,True)
                    self.assertIs(self.view.bDisableWorldRendering,False)

    def test_viewport_replaced_or_disposed(self):
        self.scene.update(self.pc,True)
        new = self.pc.Player.ViewportClient = viewport()
        self.assertEqual(self.scene.update(self.pc,True),"paused")
        self.assertFalse(self.view.bDisableWorldRendering)
        self.assertTrue(new.bDisableWorldRendering)
        self.scene.owner = lambda:None
        self.assertEqual(self.scene.restore(),"normal")

    def test_missing_or_invalid_flag_does_not_write(self):
        for bad in (1,None,"false"):
            self.view.bDisableWorldRendering = bad
            self.assertEqual(self.scene.update(self.pc,True),"error")
            self.assertIs(self.view.bDisableWorldRendering,bad)
        del self.view.bDisableWorldRendering
        self.assertEqual(self.scene.update(self.pc,True),"error")
        self.assertFalse(hasattr(self.view,"bDisableWorldRendering"))

    def test_session_loss_and_travel(self):
        client = Obj(connected=lambda:True,suspend_scene=True,network="Pubblica online",presence=None,
                     publish=lambda *args:None)
        session = server_mode.Session(None,None,client)
        session.scene = self.scene
        session.started = session.attempted = True
        def live(*args):
            client.presence = (1,1,0,0,0,0,0,0,0,0,0)
            return "ok"
        session._world = live
        def tick():
            session.poll = 0
            return session.tick(lambda:self.pc,True)
        self.assertTrue(tick())
        self.assertTrue(self.view.bDisableWorldRendering)
        session._world = lambda *a:"travel"
        tick()
        self.assertFalse(self.view.bDisableWorldRendering)
        session._world = live
        tick()
        self.assertTrue(self.view.bDisableWorldRendering)
        client.connected = lambda:False
        self.assertFalse(tick())
        self.assertFalse(self.view.bDisableWorldRendering)


class LeaseTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.enterContext(patch.dict(os.environ,LOCALAPPDATA=str(self.root)))
        self.time = self.enterContext(patch.object(link,"monotonic",return_value=500.))
        self.enterContext(patch.object(link,"_event",return_value=True))
        self.enterContext(patch.object(link,"_close"))
        self.control = link.Control()
        self.control.start(os.getpid())
        self.addCleanup(self.control.end)
        self.client = link.Client(self.control.folder)
        self.assertTrue(self.client.connected())

    def test_success_expires_without_renewal_and_status_roundtrip(self):
        self.assertFalse(self.client.suspend_scene)
        self.control.request_scene(True)
        self.assertTrue(self.client.connected())
        self.assertTrue(self.client.suspend_scene)
        self.client.scene="paused"
        self.client.publish("test")
        self.control.status()
        self.assertEqual(self.control.scene,"paused")
        self.time.return_value += 13
        self.assertFalse(self.client.suspend_scene)
        self.control.request_scene(True)
        self.assertTrue(self.client.connected())
        self.assertTrue(self.client.suspend_scene)
        self.control.request_scene(False)
        self.assertTrue(self.client.connected())
        self.assertFalse(self.client.suspend_scene)

    def test_preserve_exit_command_and_refuse_replaced_pid(self):
        folder=self.control.folder
        link._put(folder,"session.json",token=self.control.token,game=os.getpid(),update_exit={"zone":1})
        self.control.request_scene(True)
        self.assertEqual(link._get(folder,"session.json")["update_exit"],{"zone":1})
        link._put(folder,"session.json",token=self.control.token,game=os.getpid()+1)
        with self.assertRaises(ValueError):
            self.control.request_scene(False)
        self.assertNotIn("scene_until",link._get(folder,"session.json"))

    def test_malformed_and_unbounded_timestamps_ignored(self):
        for bad in (True,object(),"500",float('nan'),float('inf'),490.,600.):
            self.client._scene_until=bad
            self.assertFalse(self.client.suspend_scene)
