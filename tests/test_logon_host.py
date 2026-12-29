"""Exercise automatic startup without changing a registry entry or starting BL2."""
from pathlib import Path
import os
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, Mock, patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"app"))
import server_main as frontend
import server_alerts


class LogonTests(unittest.TestCase):
    def ready_host(self):
        info=dict(state="current", installed_version=frontend.VERSION, busy=False,
                  path="test",token="test")
        return Mock(info=info,auto_host=True,login_enabled=True,job="",pid=None,need_vc=False,
                    bound=True,public_saved=True,closing=False,verify_public=False)

    def test_automatic_start_is_single_use(self):
        host=self.ready_host()
        frontend.Server.start_public_host(host)
        frontend.Server.start_public_host(host)
        host.action.assert_called_once_with()
        self.assertTrue(host.verify_public)

    def test_manual_mode_busy_missing_or_unpaired_never_starts(self):
        for field,value in (("login_enabled",False),("auto_host",False),("need_vc",True),
                            ("bound",False),("public_saved",None),("public_saved",False),
                            ("job","watch"),("pid",42),("closing",True)):
            h=self.ready_host()
            setattr(h,field,value)
            frontend.Server.start_public_host(h)
            h.action.assert_not_called()
        for field,value in (("busy",True),("installed_version","0.10.6"),("state","outdated")):
            h=self.ready_host()
            h.info[field]=value
            frontend.Server.start_public_host(h)
            h.action.assert_not_called()

    def test_registry_only_manages_own_value(self):
        reg=MagicMock()
        with tempfile.TemporaryDirectory() as tmp,patch.dict(sys.modules,winreg=reg):
            exe=Path(tmp).resolve()/f"BL2-Mod-Server-{frontend.VERSION}.exe"
            exe.write_bytes(b"fixture")
            with patch.dict(os.environ,BL2_MONITOR_EXE=str(exe)):
                reg.QueryValueEx.side_effect=FileNotFoundError
                self.assertFalse(frontend._logon_entry())
                self.assertTrue(frontend._logon_entry(True))
                cmd=reg.SetValueEx.call_args.args[-1]
                self.assertEqual(cmd,f'"{exe}" --on-logon')
                reg.QueryValueEx.side_effect=None
                reg.QueryValueEx.return_value=cmd,reg.REG_SZ
                self.assertTrue(frontend._logon_entry())
                self.assertFalse(frontend._logon_entry(False))
                reg.DeleteValue.assert_called_once()
                reg.QueryValueEx.return_value='"other.exe" --on-logon',reg.REG_SZ
                for change in (True,False):
                    with self.assertRaises(ValueError):
                        frontend._logon_entry(change)
                reg.DeleteValue.assert_called_once()
                reg.SetValueEx.assert_called_once()

    def test_confirm_only_bound_public_lobby(self):
        h=self.ready_host()
        h.job="watch"
        h.verify_public=True
        h.pid=42
        h.last_public=None
        h.stop.is_set.return_value=False
        h.link.started_at=frontend.monotonic()
        h.message="Solo l’host in partita. Mod attive. Raduno e viaggio con E in attesa di ospiti."
        h.link.presence=(1.,(2,1,0,0,0,0,0,0,0,0,0))
        h.network="Solo amici online"
        with patch.object(frontend.server_link,"_put") as put:
            frontend.Server.check_public_host(h)
            put.assert_not_called()
            h.network="Pubblica online"
            frontend.Server.check_public_host(h)
            frontend.Server.check_public_host(h)
            put.assert_called_once()
            self.assertEqual(put.call_args.kwargs["status"],"public")

    def test_freeze_announcement_distinct_from_crash(self):
        notices=server_alerts.Alerts()
        notices.session(42)
        notices.session(None)
        text,=notices.log("Blocco confermato di BL2 (5 minuti). Riavvio 1/3 tra 15 s.")
        self.assertIn("5 minuti",text)
        self.assertNotIn("anomalo",text)
