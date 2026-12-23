"""Replay the monitored boot up to the title without sending any OS input."""
from pathlib import Path
import sys
from types import SimpleNamespace as Obj
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
from ingame import server_frontend as front, server_mode as mode


TITLE = "WillowGame.WillowGFxMoviePressStart:"


class ServerTitleTests(unittest.TestCase):
    def setUp(self):
        self.clock = self.enterContext(patch.object(mode, "monotonic", return_value=0.))
        self.client = Mock()
        self.client.connected.return_value = True
        self.client.expected.return_value = "a" * 64
        self.hooks = {}
        self.session = mode.Session(Mock(), self.bind, self.client)
        self.movie = Obj(Class=Obj(Name="WillowGFxMoviePressStart"), Name="WillowGFxMoviePressStart_0",
                         _get_address=lambda:123, GetWillowOwner=lambda:self.pc,
                         bRenderingDisabled=False, bAsyncInProgress=False, CurrentStartupStep=0,
                         IsDialogOpen=lambda:False, IsAttractPlaying=lambda:False,
                         GetControllerId=lambda index:0, HandleInputKey_AtTitle=Mock())
        self.pc = Obj(Class=Obj(Name="WillowPlayerController"), PressStartMovie=self.movie,
                      Pawn=None, WorldInfo=Obj(NetMode=0, PreparingLevelNames=[],
                          CommittedPersistentLevel=Obj(_path_name=lambda:"MenuMap.TheWorld:PersistentLevel")),
                      bDeleteMe=False, bReturningToMenu=False, bWaitingForSaveGameId=False,
                      bWaitingForAsyncCharacterLoad=False, bLoadingCharacterPackageForClassSwitch=False,
                      IsPrimaryPlayer=lambda:True, IsLoadingMoviePlaying=lambda:False,
                      GetFrontendMovie=lambda:None)
        self.send = self.movie.HandleInputKey_AtTitle

    def bind(self, name, callback, *, required, post=False):
        self.hooks[name, post] = callback
        return True

    def tick(self, idle=True):
        self.clock.return_value += 1
        return self.session.tick(lambda:self.pc, idle)

    def ready(self):
        self.tick()
        self.hooks[TITLE+"extBeginWait", True](self.movie, None)
        self.tick()
        self.send.assert_not_called()

    def test_only_after_title_post_event_and_two_observations(self):
        self.tick()
        self.tick()
        self.send.assert_not_called()
        self.ready()
        self.tick()
        self.send.assert_called_once_with(0, "Enter", 1)  # IE_Released
        self.client.publish.assert_called_with(front._TITLE_SENT)
        self.hooks[TITLE+"extBeginWait", True](self.movie, None)
        self.tick()
        self.tick()
        self.send.assert_called_once()
        self.assertFalse(self.session.attempted)
        self.session.runtime.request.assert_not_called()

    def test_unpaired_start_never_arms_title(self):
        self.client.expected.return_value = ""
        self.tick()
        self.assertFalse(any(name.startswith(TITLE) for name, post in self.hooks))
        self.send.assert_not_called()

    def test_lost_pairing_before_dispatch(self):
        self.ready()
        self.client.expected.return_value = ""
        self.tick()
        self.send.assert_not_called()

    def test_monitor_disconnect_cancels_pending_dispatch(self):
        self.ready()
        self.client.connected.return_value = False
        self.assertFalse(self.tick())
        self.send.assert_not_called()

    def test_missing_controller_breaks_the_stability_window(self):
        self.ready()
        with patch.object(self, "pc", None):
            self.tick()
        self.tick()
        self.send.assert_not_called()
        self.tick()
        self.send.assert_called_once_with(0, "Enter", 1)

    def test_missing_hook_keeps_continue_available_for_manual_title(self):
        self.session.bind = lambda name, *a, **kw: name != TITLE+"OnClose" and self.bind(name, *a, **kw)
        self.tick()
        self.assertFalse(self.session.problem)
        self.assertFalse(self.session.title.ready)
        self.assertIn(("WillowGame.WillowScrollingList:AddListItem", False), self.hooks)
        self.send.assert_not_called()

    def test_manual_release_cancels_automatic_action(self):
        self.ready()
        self.hooks[TITLE+"HandleInputKey_AtTitle", False](self.movie, Obj(uevent=1))
        self.tick()
        self.send.assert_not_called()

    def test_close_cancels_even_if_title_pointer_is_reused(self):
        self.ready()
        self.hooks[TITLE+"OnClose", False](self.movie, None)
        self.hooks[TITLE+"extBeginWait", True](self.movie, None)
        self.tick()
        self.tick()
        self.send.assert_not_called()

    def test_native_continue_preempts_automatic_action(self):
        self.ready()
        self.hooks[TITLE+"extContinue", False](self.movie, None)
        self.tick()
        self.send.assert_not_called()

    def test_changed_title_movie_is_never_used(self):
        self.ready()
        with patch.object(self.movie, "_get_address", return_value=124):
            self.tick()
        self.tick()
        self.send.assert_not_called()

    def test_invalid_movie_addresses_cannot_arm_title(self):
        self.tick()
        for value in (0, True, None, -1, 2**32):
            with self.subTest(value=value), patch.object(self.movie, "_get_address", return_value=value):
                self.hooks[TITLE+"extBeginWait", True](self.movie, None)
                self.assertIsNone(self.session.title.address)

    def test_interrupted_readiness_requires_a_fresh_stable_title(self):
        self.ready()
        self.tick(idle=False)
        self.client.publish.assert_called_with("Chiudi F8 per proseguire.")
        self.tick()
        self.send.assert_not_called()
        guards = ((self.movie, "GetWillowOwner", lambda:object()),
                  (self.movie, "GetControllerId", lambda index:False),
                  (self.movie, "IsDialogOpen", lambda:True),
                  (self.movie, "IsAttractPlaying", lambda:True),
                  (self.movie, "bRenderingDisabled", True),
                  (self.movie, "bAsyncInProgress", True),
                  (self.movie, "CurrentStartupStep", 1),
                  (self.movie, "CurrentStartupStep", False),
                  (self.movie.Class, "Name", "FrontendGFxMovie"),
                  (self.pc, "IsLoadingMoviePlaying", lambda:True),
                  (self.pc, "IsPrimaryPlayer", lambda:False),
                  (self.pc.WorldInfo, "NetMode", 3))
        for obj, field, value in guards:
            with self.subTest(field=field):
                with patch.object(obj, field, value):
                    self.tick()
                self.tick()
                self.send.assert_not_called()
        self.tick()
        self.send.assert_called_once_with(0, "Enter", 1)

    def test_sdk_error_after_acting_never_replays_title(self):
        self.ready()
        self.send.side_effect = RuntimeError("private engine data")
        self.tick()
        self.client.publish.assert_called_with(front._TITLE_MANUAL)
        self.tick()
        self.tick()
        self.send.assert_called_once_with(0, "Enter", 1)
