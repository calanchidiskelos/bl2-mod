"""One private Telegram destination per monitor. Tk owns settings and alert state."""
from collections import deque
from queue import Empty, SimpleQueue
from threading import Thread
from time import monotonic

import server_alerts
import telegram_bot as bot


_FAILED = "Telegram non disponibile. Controlla la configurazione sul server."
_TEST = "BL2 Mod Server\nProva riuscita. Riceverai avvisi per avvio della partita, problemi e ripristini."


def _worker(done, task, args):
    # Never call Tk, print exceptions or return Telegram responses to the UI.
    try:
        if task == "pair":
            config = bot.discover(*args)
            bot.save(config)
            result = config, "Chat privata collegata. Avvisi attivi."
        elif task == "forget":
            bot.forget()
            result = None, "Bot scollegato. Credenziale rimossa da Windows."
        else:
            bot.send(*args)
            result = None, "Messaggio di prova inviato." if task == "test" else ""
    except bot.BotError as exc:
        done.put((False, None, str(exc)))
    except Exception:
        done.put((False, None, _FAILED))
    else:
        done.put((True, *result))


class Service:
    def __init__(self, log, *, clock=monotonic):
        self._log, self._clock = log, clock
        self._alerts = server_alerts.Alerts(clock=clock)
        self._pid = None
        self._done = SimpleQueue()
        self._task, self._callback = "", None
        self._pending = deque()
        self._next_send = 0.
        self.problem = ""
        self._config = None
        try:
            self._config = bot.load()
        except bot.BotError as exc:
            self.problem = str(exc)
        except Exception:
            self.problem = _FAILED

    @property
    def enabled(self):
        return self._config is not None

    def _submit(self, task, args, callback=None):
        if self._task:
            if callback:
                callback(False, "Operazione Telegram in corso. Riprova tra qualche secondo.")
            return
        self._task, self._callback = task, callback
        try:
            Thread(target=_worker, args=(self._done, task, args), daemon=True).start()
        except RuntimeError:
            self._done.put((False, None, _FAILED))

    def pair(self, token, code, callback):
        if self.enabled:
            callback(False, "Prima scollega la chat attuale.")
            return
        self._submit("pair", (token.strip(), code), callback)

    def test(self, callback):
        if not self.enabled:
            callback(False, "Prima collega la chat.")
            return
        self._submit("test", (self._config, _TEST), callback)

    def forget(self, callback):
        self._submit("forget", (), callback)

    def drain(self):
        """Called from Tk even without a game. At most one request is in flight."""
        try:
            ok, config, message = self._done.get_nowait()
        except Empty:
            pass
        else:
            task, callback = self._task, self._callback
            self._task, self._callback = "", None
            if ok and task in ("pair", "forget"):
                self._config = config
                self._pending.clear()
                self._alerts.stop()
                if self.enabled and self._pid:
                    self._alerts.session(self._pid)
            if task in ("send", "test"):
                self._next_send = self._clock() + 1.1
            if not ok and self.problem != message:
                self._log(message)
            self.problem = "" if ok else message
            if callback:
                callback(ok, message)
        if self.enabled and not self._task and self._pending and self._clock() >= self._next_send:
            self._submit("send", (self._config, self._pending.popleft()))

    def observe(self, event, value=None):
        if event == "session":
            self._pid = value
        elif event == "stop":
            self._pid = None
            self._alerts.stop()
            return
        if not self.enabled:
            return
        # The classifier returns fixed, non-personal summaries only. Never send
        # raw monitor logs, which can include paths, player info and error data.
        handler = {"session": self._alerts.session, "status": self._alerts.status,
                   "log": self._alerts.log, "performance": self._alerts.performance}[event]
        for message in handler(value):
            if len(self._pending) >= 12:
                self._pending.popleft()
                self._log("Telegram in ritardo. Un avviso precedente è stato scartato.")
            self._pending.append(message)
