"""Exercise the actual monitor/Telegram event path without network, Tk or Windows credentials."""
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch
from threading import get_ident
from time import monotonic, sleep

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
import telegram_service as service
import server_main


class TelegramServiceTests(unittest.TestCase):
    def setUp(self):
        self.log = Mock()
        self.clock = Mock(return_value=100.)
        self.config = service.bot.Config("98765:" + "x"*31, 12345)
        for key in ("load", "discover", "save", "send", "forget"):
            setattr(self, key, self.enterContext(patch.object(service.bot, key)))
        self.load.return_value = None
        self.discover.return_value = self.config
        self.s = service.Service(self.log, clock=self.clock)
        self.ready = "2 giocatori in partita. Mod del gruppo attive."
        self.off = "2 giocatori in partita. Controlla in F8 • Viaggio con E"

    def wait(self):
        until = monotonic()+2
        while monotonic()<until:
            self.s.drain()
            if not self.s._task:
                return
            sleep(.002)
        self.fail("Operazione Telegram non conclusa")

    def pair(self):
        done = Mock()
        self.s.pair(self.config.token, "1"*12, done)
        self.wait()
        self.assertTrue(done.call_args.args[0])
        self.assertTrue(self.s.enabled)

    def test_no_game_notice_or_network_until_opt_in(self):
        self.s.observe("session", 5583)
        self.s.observe("status", self.ready)
        self.wait()
        self.send.assert_not_called()
        self.discover.assert_not_called()
        self.save.assert_not_called()
        self.pair()
        self.save.assert_called_once_with(self.config)
        self.send.assert_not_called()
        self.s.observe("status", self.ready)
        self.wait()
        self.assertEqual(self.send.call_count, 1)
        self.assertIn("Partita avviata", self.send.call_args.args[1])
        self.assertNotIn("5583", self.send.call_args.args[1])

    def test_worker_callbacks_stay_on_ui_thread_and_fail_closed(self):
        main = get_ident()
        worker = []
        def fail(*args):
            worker.append(get_ident())
            raise RuntimeError(self.config.token)
        self.discover.side_effect = fail
        calls = []
        self.s.pair(self.config.token, "a"*12, lambda *r: calls.append((get_ident(), *r)))
        self.wait()
        self.assertNotEqual(worker, [main])
        self.assertEqual(calls[0][:2], (main, False))
        self.assertNotIn(self.config.token, str(calls) + str(self.log.call_args_list))
        self.assertFalse(self.s.enabled)
        self.save.assert_not_called()
        self.send.assert_not_called()

    def test_storage_failure_leaves_bot_off(self):
        self.save.side_effect = service.bot.BotError("Salvataggio non riuscito.")
        done = Mock()
        self.s.pair(self.config.token, "f"*12, done)
        self.wait()
        self.assertFalse(done.call_args.args[0])
        self.assertFalse(self.s.enabled)
        self.send.assert_not_called()

    def test_restart_explicit_test_forget_and_no_old_alert_to_new_chat(self):
        self.load.return_value = self.config
        self.s = service.Service(self.log, clock=self.clock)
        self.assertTrue(self.s.enabled)
        self.send.assert_not_called()
        done = Mock()
        self.s.test(done)
        self.wait()
        self.assertTrue(done.call_args.args[0])
        self.send.assert_called_once_with(self.config, service._TEST)
        self.s.observe("session", 30)
        self.s.observe("status", self.ready)
        self.s.forget(done)
        self.wait()
        self.forget.assert_called_once_with()
        self.assertFalse(self.s.enabled)
        self.clock.return_value += 30
        self.wait()
        self.assertEqual(self.send.call_count, 1)
        self.assertFalse(self.s._pending)

    def test_poll_repeated_messages_and_deduplication(self):
        self.pair()
        self.s.observe("session", 22)
        host = Mock(pid=22, job="watch", telegram=self.s, bound=True, message="", candidate="")
        host.stop.is_set.return_value = False
        host.link.bound.return_value = True
        def poll(text, delta):
            host.link.status.return_value = text
            self.clock.return_value += delta
            server_main.Server.poll(host, refresh=False)
            self.wait()
        poll(self.ready, 0)
        poll(self.off, 2)
        poll(self.off, 21)
        poll(self.off, 50)
        poll(self.ready, 1)
        poll(self.ready, 6)
        self.assertEqual(self.send.call_count, 3)
        self.assertIn("Viaggio con E", self.send.call_args_list[1].args[1])
        self.assertNotIn("Controlla in F8 •", self.send.call_args_list[1].args[1])

    def test_performance_notice_from_monitor_uses_only_anonymous_fixed_text(self):
        self.load.return_value = self.config
        self.s = service.Service(self.log,clock=self.clock)
        self.s.observe("session",2398)
        host = Mock(pid=2398,job="watch",telegram=self.s,bound=True,message="",candidate="")
        host.stop.is_set.return_value = False
        host.link.bound.return_value = True
        host.link.status.return_value = self.ready
        for level in (2,2,2,2,0,0,0):
            self.clock.return_value += 10
            row = dict(end=self.clock.return_value,zone="PrivateMap_123",pressure=level,
                       fps=42. if level else 60.,over33=0,over50=0,pause_ms=0,
                       unexpected=self.config.token)
            host.performance.poll.return_value = ({},row,[],"")
            for _ in range(3):
                server_main.Server.poll(host,refresh=False)
        self.assertEqual(host.performance.poll.call_count,21)
        self.assertEqual(host.performance_panel.update.call_count,21)
        start,warning,clear = self.s._pending
        self.assertIn("Partita avviata",start)
        self.assertIn("Sovraccarico",warning)
        self.assertIn("tornata stabile",clear)
        for private in ("PrivateMap","2398",self.config.token):
            self.assertNotIn(private,warning+clear)
        self.send.assert_not_called()

    def test_performance_not_observed_outside_active_watch(self):
        for pid,job,stopped in ((None,"watch",False),(34,"check",False),(34,"watch",True)):
            with self.subTest(pid=pid,job=job,stopped=stopped):
                host = Mock(pid=pid,job=job,bound=True,message="",candidate="")
                host.stop.is_set.return_value = stopped
                host.link.bound.return_value = True
                host.performance.poll.return_value = ({},{"pressure":2},[],"")
                server_main.Server.poll(host,refresh=False)
                host.telegram.observe.assert_not_called()

    def test_monitor_failure_still_sent_after_done(self):
        self.pair()
        self.s.observe("session", 30)
        self.s.observe("session", None)
        self.s.observe("log", "Uscita di BL2 non riconosciuta (0x12345678). Nessun riavvio.")
        self.s.observe("stop")
        self.wait()
        self.assertEqual(self.send.call_count, 1)
        self.assertNotIn("12345678", self.send.call_args.args[1])

    def test_transport_failure_reported_locally_and_no_automatic_duplicate(self):
        self.pair()
        self.send.side_effect = service.bot.BotError("Errore di rete.")
        self.s.observe("session", 30)
        self.s.observe("status", self.ready)
        self.wait()
        self.clock.return_value += 60
        self.s.observe("status", self.ready)
        self.wait()
        self.assertEqual(self.s.problem, "Errore di rete.")
        self.log.assert_called_once_with("Errore di rete.")
        self.assertEqual(self.send.call_count, 1)
