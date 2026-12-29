"""One optional update on the ordinary Monitor worker. No launch or input here."""
from hashlib import sha256
import os
from pathlib import Path
import re
from time import monotonic

import save_backup
import server_background
import server_link


def _version(number):
    if type(number) is str and re.fullmatch(r"(?:0|[1-9][0-9]{0,5})(?:\.(?:0|[1-9][0-9]{0,5})){2}",number):
        return tuple(map(int,number.split(".")))
    return ()


class Update:
    def __init__(self, link, version, stop, log):
        self.link, self.version, self.stop, self.log = link, version, stop, log
        self.exe = Path(os.environ.get("BL2_MONITOR_EXE",""))
        self.home = ""
        if (self.exe.is_absolute() and self.exe.name.casefold()==f"bl2-mod-server-{version}.exe"
                and self.exe.is_file() and self.exe.resolve()==self.exe):
            self.home = sha256(str(self.exe.parent).casefold().encode("utf-8")).hexdigest()
        self.pending = self.last = self.baseline = None
        self.closed = self.finished = False

    def started(self, pid):
        self.link.start(pid,version=self.version,home=self.home)
        self.pid = pid
        self.closed = False

    def freeze_sample(self, pid):
        """Return only a heartbeat from this live session, even when stale.

        No missing record, update or lost session authorizes a forced exit.
        The watcher additionally checks the pinned game process and its window.
        """
        link = self.link
        if self.pending or self.closed or self.finished or self.stop.is_set() or self.pid != pid:
            return None
        try:
            with link.lock:
                token = link.token
                if not token or link.pid != pid or not server_link._event(token):
                    return None
                rec = server_link._get(link.folder, "session.json")
                state = server_link._get(link.folder, "state.json")
                stamp = state.get("time")
                if (rec.get("game") != pid or rec.get("token") != token
                        or rec.get("version") != self.version or rec.get("home") != self.home
                        or state.get("token") != token or "exit_ack" in state
                        or "update_exit" in rec or type(stamp) not in (int,float)
                        or not link.started_at <= stamp <= monotonic() or self.stop.is_set()):
                    return None
                return token, float(stamp)
        except (OSError, ValueError, OverflowError):
            return None

    def _reply(self, state):
        nonce, self.pending = self.pending, None
        self.baseline = None
        self.log({"busy":"Aggiornamento sospeso. Attendi che l’host sia solo e pronto.",
                  "failed":"Aggiornamento sospeso. Controlla il salvataggio e BL2.",
                  "ready":"BL2 chiuso normalmente. Apro il nuovo Monitor."}[state])
        server_link._put(self.link.folder,"update-result.json",token=self.link.token,game=self.pid,
                         nonce=nonce,status=state)
        self.finished = state=="ready"

    def _begin(self):
        link = self.link
        req = server_link._get(link.folder,"update.json")
        nonce, when = req.get("nonce"), req.get("time")
        if (req.get("token")!=link.token or type(req.get("game")) is not int
                or req["game"]!=self.pid or nonce==self.last or type(nonce) is not str
                or not re.fullmatch("[0-9a-f]{32}",nonce) or type(when) not in (int,float)
                or not 0<=monotonic()-when<=5. or when<link.started_at):
            return
        self.pending = self.last = nonce
        version = req.get("version")
        if (_version(version)<=_version(self.version) or not server_link._hash(req.get("digest"))):
            return self._reply("failed")
        target = self.exe.with_name(f"BL2-Mod-Server-{version}.exe")
        data = save_backup._read(target,32<<20)[1]
        if not data.startswith(b"MZ") or sha256(data).hexdigest()!=req["digest"]:
            return self._reply("failed")
        with link.lock:
            group = server_link.seats(link._active().get("seats"))
            rec = server_link._get(link.folder,"session.json")
            paired = server_link._expected(link.folder)
            if (not group or group[1]!=1 or any(group[3::2]) or type(req.get("zone")) is not int
                    or req["zone"]!=group[0] or rec.get("token")!=link.token
                    or rec.get("game")!=self.pid or rec.get("home")!=self.home
                    or rec.get("version")!=self.version or not server_link._hash(paired)):
                return self._reply("busy")
            self.baseline = save_backup.exit_baseline()
            self.sent = monotonic()
            if self.stop.is_set() or not 0<=self.sent-when<=5.:
                return self._reply("busy")
            self.slot = self.checked = None
            rec.pop("format")
            rec["update_exit"] = dict(nonce=nonce, time=self.sent, zone=group[0], paired=paired)
            server_link._put(link.folder,"session.json",**rec)
        self.log("Aggiornamento a "+version+" · nessun ospite, richiedo Salva ed esci.")

    def _wait(self):
        info = self.link._active()
        ack = info.get("exit_ack")
        if monotonic()-self.sent>52.:
            return self._reply("failed")
        if (type(ack) is not list or len(ack)!=3 or ack[0]!=self.pending
                or info["time"]<self.sent):
            if self.slot or monotonic()-self.sent>8.:
                return self._reply("failed")
            return
        _, status, slot = ack
        if status=="refused":
            return self._reply("busy")
        if (status not in ("saving","menu") or type(slot) is not int or not 1<=slot<=65535
                or self.slot not in (None,slot) or "seats" in info or "network" in info):
            return self._reply("failed")
        self.slot = slot
        if status=="menu":
            if self.checked is None:
                name = save_backup.exit_backup(self.baseline,slot)
                self.checked = monotonic()
                self.log("Salvataggio verificato · "+name)
            elif info["time"]>self.checked and monotonic()-info["time"]<=1.5 and not self.stop.is_set():
                # Require a new menu observation AFTER validating the save and ZIP.
                server_background.close_saved_game(self.pid)
                self.closed = True
        elif self.checked:
            self._reply("failed")

    def poll(self, pid, code):
        """Never turn a malformed request into a watcher failure or an automatic retry."""
        if not self.home or self.pid!=pid or self.finished or self.stop.is_set():
            return
        try:
            if code is not None:
                if self.pending:
                    self._reply("ready" if self.closed and code==0 else "failed")
            elif not self.pending:
                self._begin()
            elif not self.closed:
                self._wait()
            elif monotonic()-self.checked>18.:
                self._reply("failed")
        except Exception:
            if self.pending:
                try:
                    self._reply("failed")
                except Exception:
                    pass
