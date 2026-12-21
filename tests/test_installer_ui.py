"""Installer behavior without any window, game process, or real file changes."""
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, call, patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"app"))
import installer_ui as ui


def report(state="missing",**changes):
    return dict(dict(state=state,busy=False,detail="Esito",dependency="",path="Gioco"),**changes)


class InstallerTests(unittest.TestCase):
    def setUp(self):
        self.root = Mock()
        self.service = Mock(spec=["inspect","install","remove"])
        self.service.inspect.return_value = report()
        self.service.install.return_value = "Installazione completata."
        self.service.remove.return_value = "Rimozione completata."
        self.thread = self.enterContext(patch.object(ui,"Thread"))
        self.confirm = self.enterContext(patch.object(ui.messagebox,"askokcancel",return_value=False))
        self.select = self.enterContext(patch.object(ui.filedialog,"askopenfilename"))
        self.enterContext(patch.object(ui.Surface,"__init__",return_value=None))
        self.p = ui.Installer(self.root,1,self.service,autostart=False)
        self.p.root,self.p.draw,self.p.after = self.root,Mock(),Mock()

    def finish(self):
        self.assertTrue(self.p.pending)
        self.thread.call_args.kwargs["target"]()
        self.p.receive()
        self.assertFalse(self.p.pending)

    def test_one_startup_check_no_polling_or_panel(self):
        with patch.object(ui.Surface,"after") as after:
            p = ui.Installer(self.root,1,self.service)
            after.assert_called_once_with(30,p.refresh_now)
        self.root.title.assert_called_with(f"Installazione BL2 Mod {ui.VERSION}")
        self.p.refresh_now()
        self.p.refresh_now()
        self.thread.assert_called_once()
        self.p.after.assert_called_once_with(75,self.p.receive)
        self.p.after.reset_mock()
        self.finish()
        self.assertEqual(self.service.method_calls,[call.inspect(None)])
        self.p.after.assert_not_called()

    def test_install_update_and_repair_require_confirmation_and_verification(self):
        for state in ("missing","outdated","damaged"):
            self.p.info = report(state)
            self.confirm.return_value = False
            self.p.change("install")
            self.assertEqual(self.confirm.call_args.kwargs["default"],"cancel")
            self.assertIn("Gioco",self.confirm.call_args.args[1])
            self.assertFalse(self.p.pending)
            self.confirm.return_value = True
            self.service.reset_mock()
            self.service.inspect.side_effect = [report(state),report("current")]
            self.p.change("install")
            self.p.change("install")
            self.finish()
            self.assertEqual(self.service.method_calls,[call.inspect(None),call.install(None),call.inspect(None)])
            self.assertEqual(self.p.info["state"],"current")
            self.assertEqual(self.p.note,self.service.install.return_value)

    def test_remove_even_if_update_dependency_is_missing(self):
        self.p.info = report("outdated",dependency="Serve un archivio")
        self.p.change("install")
        self.confirm.assert_not_called()
        self.p.change("remove")
        self.assertFalse(self.p.pending)
        self.confirm.return_value = True
        self.service.inspect.side_effect = [self.p.info,report("missing")]
        self.p.change("remove")
        self.finish()
        self.assertEqual(self.service.method_calls,[call.inspect(None),call.remove(),call.inspect(None)])
        self.assertEqual(self.p.info["state"],"missing")

    def test_no_write_when_live_state_changed_during_confirmation(self):
        self.confirm.return_value = True
        for now in (report(busy=True), report("damaged"), report(path="Altro gioco"),
                    report("conflict"), report(dependency="Serve un archivio")):
            self.p.info = report()
            self.service.inspect.return_value = now
            self.p.change("install")
            self.finish()
            self.assertTrue(self.p.error)
            self.assertEqual(self.p.info,now)
        self.service.install.assert_not_called()

    def test_block_conflicts_and_unavailable_or_busy_destinations(self):
        for state in (report("conflict"),report("unavailable"),report("outdated",busy=True),
                      report("current",busy=True),report(path="")):
            self.p.info = state
            for action in ("install","remove"):
                self.p.change(action)
        self.confirm.assert_not_called()
        self.thread.assert_not_called()

    def test_local_zip_is_user_selected_inspected_and_confirmed_before_copy(self):
        self.p.info = report()
        self.p.choose_zip()
        self.select.assert_not_called()
        self.p.info = report(dependency="Scegli un archivio.")
        for rejected in ("","relative.zip","//server/share/test.zip",str(Path.cwd()/"bad.exe")):
            self.select.return_value = rejected
            self.p.choose_zip()
            self.assertIsNone(self.p.source)
            self.assertFalse(self.p.pending)
        path = Path.cwd()/"Locale.ZIP"
        self.select.return_value = str(path)
        self.p.choose_zip()
        self.finish()
        self.assertEqual(self.service.method_calls,[call.inspect(path)])
        self.confirm.return_value = True
        self.service.inspect.side_effect = [report(),report("current")]
        self.p.change("install")
        self.assertIn(str(path),self.confirm.call_args.args[1])
        self.finish()
        self.service.install.assert_called_once_with(path)
        self.assertIsNone(self.p.source)

    def test_reinspection_after_zip_change_and_error_handling(self):
        self.p.info = report(dependency="Scegli un archivio.")
        self.select.return_value = str(Path.cwd()/"invalid.zip")
        self.service.inspect.side_effect = ui.PatchError("Archivio non valido.")
        self.p.choose_zip()
        self.finish()
        self.assertTrue(self.p.error)
        self.assertEqual(self.p.note,"Archivio non valido.")
        self.service.inspect.side_effect = OSError("private")
        self.select.return_value = str(Path.cwd()/"retry.zip")
        self.p.choose_zip()
        self.finish()
        self.assertEqual(self.p.source.name,"retry.zip")
        self.assertNotIn("private",self.p.note)

    def test_close_waits_for_change(self):
        self.confirm.return_value = True
        self.p.info = report()
        self.service.inspect.side_effect = [report(),report("current")]
        self.p.change("install")
        self.p.back()
        self.p.receive()
        self.root.destroy.assert_not_called()
        self.finish()
        self.root.destroy.assert_called_once()

    def test_vc_setup_only_requested_by_user_and_blocks_install(self):
        self.p.need_vc = True
        self.p.info = report()
        self.p.change("install")
        self.confirm.assert_not_called()
        self.assertFalse(self.p.request_vc)
        self.p.prerequisite()
        self.assertTrue(self.p.request_vc)
        self.root.destroy.assert_called_once()

    def test_cleanup_preview_preserves_custom_files_and_confirms_removal(self):
        self.p.info = report("cleanup",token="token",obsolete=("old.sdkmod",),protected=("custom",))
        self.p.change("install")
        self.assertIn("1 da rimuovere",self.confirm.call_args.args[1])
        self.assertIn("backup",self.confirm.call_args.args[1])
        self.assertIn("old.sdkmod",ui._report(self.p.info))
        self.assertIn("custom",ui._report(self.p.info))
        self.assertFalse(self.p.pending)

    def test_drawing_only_offers_installer_controls(self):
        for attr in ("delete","box","tag","txt","line","focus_ring","button"):
            setattr(self.p,attr,Mock())
        self.enterContext(patch.object(ui,"panorama"))
        self.enterContext(patch.object(ui,"mark"))
        self.enterContext(patch.object(ui,"icon"))
        for width,height in ((968,650),(1120,798),(1920,1009)):
            self.p.w,self.p.h = width,height
            for state,buttons in (("current",{"Rimuovi"}),("missing",{"Installa"}),
                                  ("outdated",{"Aggiorna","Rimuovi"}),("damaged",{"Ripara"}),
                                  ("conflict",set()),("unavailable",set())):
                self.p.button.reset_mock()
                self.p.info = report(state)
                ui.Installer.draw(self.p)
                labels = set()
                for args,_ in self.p.button.call_args_list:
                    x,y,w,label,callback = args[:5]
                    self.assertTrue(0<=x<x+w<=width and 0<=y<y+44<=height)
                    self.assertTrue(callable(callback))
                    labels.add(label)
                self.assertEqual(labels,buttons|{"Verifica","Chiudi"})
