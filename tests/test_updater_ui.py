"""Use fake Tk controls and a synchronous worker. No network or filesystem writes."""
from pathlib import Path
from queue import Queue
import sys
import unittest
from unittest.mock import Mock,patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"app"))
import updater_main as ui


class UpdaterTests(unittest.TestCase):
    def setUp(self):
        self.window = p = ui.Updater.__new__(ui.Updater)
        p.window,p.root = Mock(),"folder"
        p.pending = p.writing = p.closing = False
        p.responses = Queue()
        p.versions = [Mock() for _ in range(3)]
        p.option,p.title,p.note,p.apply,p.refresh = (Mock() for _ in range(5))
        p.include = Mock()
        p.include.get.return_value = False
        plan = self.plan = Mock(current="0.8.8",desktop=True,steam=True,
                                game=dict(busy=False,installed_version="0.8.2"))
        plan.release.version = "0.8.9"
        self.check = self.enterContext(patch.object(ui.updates,"check",return_value=plan))
        self.install = self.enterContext(patch.object(ui.updates,"apply",return_value="Fatto"))
        self.thread = self.enterContext(patch.object(ui,"Thread"))

    def respond(self):
        self.thread.call_args.kwargs["target"]()
        self.window.receive()

    def test_check_displays_versions_and_requires_a_click(self):
        p = self.window
        p.check()
        p.confirm()
        self.respond()
        self.check.assert_called_once_with("folder")
        self.install.assert_not_called()
        for label,value in zip(p.versions,("0.8.8","0.8.9","0.8.2")):
            label.configure.assert_called_with(text=value)
        p.include.set.assert_called_once_with(False)
        p.confirm()
        p.confirm()
        self.respond()
        self.install.assert_called_once_with("folder",self.plan,False)
        self.assertIsNone(p.plan)

    def test_game_only_update_is_opt_in_and_close_waits_for_commit(self):
        self.plan.desktop = False
        p = self.window
        p.check()
        self.respond()
        p.confirm()
        self.assertFalse(p.pending)
        p.include.get.return_value = True
        p.confirm()
        p.close()
        p.window.destroy.assert_not_called()
        self.respond()
        self.install.assert_called_once_with("folder",self.plan,True)
        p.window.destroy.assert_called_once()

    def test_busy_game_disables_the_optional_checkbox(self):
        self.plan.game["busy"] = True
        self.plan.steam = False
        p = self.window
        p.check()
        self.respond()
        p.option.configure.assert_called_with(state="disabled")
        self.assertIn("aperto",p.note.configure.call_args.kwargs["text"])
        self.install.assert_not_called()

    def test_failed_check_cannot_authorize_an_update(self):
        self.check.side_effect = RuntimeError("private detail")
        p = self.window
        p.check()
        self.respond()
        p.confirm()
        self.assertIsNone(p.plan)
        self.assertNotIn("private detail",p.note.configure.call_args.kwargs["text"])
        self.install.assert_not_called()
