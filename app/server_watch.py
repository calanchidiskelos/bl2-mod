"""Foreground supervisor for one local BL2 Steam session, started on request.

Run server_watch.py --run <absolute path to Borderlands2.exe> or call watch().
Ctrl+C or the caller's Event detaches. Only the paired Monitor can request
recovery of a confirmed five-minute freeze. Standalone monitoring never does.
"""
from contextlib import contextmanager
import ctypes as ct
from ctypes import wintypes as w
from datetime import datetime, timezone
from hashlib import sha256
import os
from pathlib import Path
import re
import subprocess
from time import monotonic


_GAME = "borderlands2.exe"
_STEAM = "steam.exe"
_HASH = "1231b384aea791bc51286664627d03e27d6a77ffd4ec3bb5001186c136504c17"
_START_TIMEOUT = 120
_BACKOFF = (15, 45, 120)
_FREEZE_SECONDS = 300
_PROBE_INTERVAL = 10
_FREEZE_EXIT = 0xE0424C32
_FROZEN = object()  # Never infer a watchdog intervention from an exit code alone.
WINDOW_SIZES = ((1280, 720), (1024, 576), (960, 540), (800, 600))
# Specific fatal exceptions. In particular, do not interpret End Task, logoff,
# a Steam error, or every nonzero exit as permission to relaunch the game.
_CRASHES = frozenset({
    0xC0000005,  # access violation
    0xC000001D,  # illegal instruction
    0xC0000094,  # integer divide by zero
    0xC00000FD,  # stack overflow
    0xC0000374,  # heap corruption
    0xC0000409,  # fail fast
    0xE06D7363,  # unhandled C++ exception
})
_NO_STEAM = "Apri Steam con il profilo del server in questa sessione di Windows."
_GAME_OPEN = "BL2 risulta già aperto. Nessun avvio o collegamento alla partita esistente."
_PATH = "Controlla il percorso locale del gioco e di Steam."
_STOPPED = "Monitoraggio interrotto. Nessun comando di chiusura inviato a BL2."
_ARCHIVE = "bl2-arresti-1"
_REPORTS = 12
_RECENT = 30
_FAST_FAIL = "0xC0000409 · Arresto immediato del processo. Il codice da solo non identifica la causa."
_SDK_LINE = re.compile(r"^(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d\.\d{3})Z\s+[a-fA-F\d]+\s+"
                       r".{1,300}?\s+(INFO|WARN|ERR|ERROR)\| BL2 Mod \| (.+)$")
_CATEGORIES = ("Lobby", "Danni nemici", "Teleport ospiti", "Bottino nemici", "Risorse vicine",
               "Riserva munizioni", "Riserva temporanea", "Lotta per la vita", "Second Wind",
               "Viaggio rapido", "Viaggio con E", "Raduno", "Chat vocale", "Condivisione",
               "Coda bonus sospesa", "Monitor sospeso", "Quinto posto", "Ospite nella squadra")


class _Refused(Exception):
    """Only these messages are suitable for display to the operator."""


def _require(test, message):
    if not test:
        raise _Refused(message)


def _local_file(path):
    _require(path.is_absolute() and not path.drive.startswith("\\\\")
             and ".." not in path.parts and path.is_file()
             and path.resolve(strict=True) == path, _PATH)
    return path


def _check_game(exe):
    _require(exe.name.casefold() == _GAME and exe.parent.name.casefold() == "win32"
             and exe.parent.parent.name.casefold() == "binaries", _PATH)
    _local_file(exe)
    _require(exe.stat().st_size == 27452248 and sha256(exe.read_bytes()).hexdigest() == _HASH,
             "Questa versione di BL2 non è supportata. Serve la build Steam 9218157.")


def _steam_exe():
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Valve\Steam", 0,
                            winreg.KEY_READ | winreg.KEY_WOW64_32KEY) as key:
            root, kind = winreg.QueryValueEx(key, "InstallPath")
        _require(kind == winreg.REG_SZ, _NO_STEAM)
        return _local_file(Path(root) / "Steam.exe")
    except OSError:
        raise _Refused("Installazione di Steam non trovata nel registro di Windows.") from None


class _Entry(ct.Structure):
    _fields_ = [
        ("dwSize", w.DWORD), ("cntUsage", w.DWORD),
        ("th32ProcessID", w.DWORD), ("th32DefaultHeapID", ct.c_size_t),
        ("th32ModuleID", w.DWORD), ("cntThreads", w.DWORD),
        ("th32ParentProcessID", w.DWORD), ("pcPriClassBase", w.LONG),
        ("dwFlags", w.DWORD), ("szExeFile", w.WCHAR * 260),
    ]


class _Windows:
    def __init__(self):
        _require(os.name == "nt", "Il monitor del server richiede Windows.")
        dll = ct.WinDLL("kernel32", use_last_error=True)

        def bind(name, result, *args):
            fn = getattr(dll, name)
            fn.argtypes, fn.restype = args, result
            return fn

        handle, dword, boolean = w.HANDLE, w.DWORD, w.BOOL
        out = ct.POINTER(dword)
        self._mutex = bind("CreateMutexW", handle, ct.c_void_p, boolean, w.LPCWSTR)
        self._close = bind("CloseHandle", boolean, handle)
        self._snapshot = bind("CreateToolhelp32Snapshot", handle, dword, dword)
        self._first = bind("Process32FirstW", boolean, handle, ct.POINTER(_Entry))
        self._next = bind("Process32NextW", boolean, handle, ct.POINTER(_Entry))
        self._open = bind("OpenProcess", handle, dword, boolean, dword)
        self._image = bind("QueryFullProcessImageNameW", boolean, handle, dword, w.LPWSTR, out)
        self._session = bind("ProcessIdToSessionId", boolean, dword, out)
        self._wait = bind("WaitForSingleObject", dword, handle, dword)
        self._exit = bind("GetExitCodeProcess", boolean, handle, out)
        self._terminate = bind("TerminateProcess", boolean, handle, dword)

    @contextmanager
    def lock(self):
        # Presence of the named object, not thread ownership, is the lock.
        ct.set_last_error(0)
        handle = self._mutex(None, False, r"Global\BL2Mod.Server.49520")
        if not handle:
            raise ct.WinError(ct.get_last_error())
        try:
            _require(ct.get_last_error() != 183, "Un altro monitor BL2 è già attivo.")
            yield
        finally:
            self._close(handle)

    def processes(self):
        """Return all BL2 and Steam PIDs. A failed scan is never an empty result."""
        handle = self._snapshot(2, 0)  # TH32CS_SNAPPROCESS
        if handle in (None, ct.c_void_p(-1).value):
            raise ct.WinError(ct.get_last_error())
        try:
            entry = _Entry()
            entry.dwSize = ct.sizeof(entry)
            if not self._first(handle, ct.byref(entry)):
                raise ct.WinError(ct.get_last_error())
            games, clients = [], []
            while True:
                name = entry.szExeFile.casefold()
                if name == _GAME:
                    games.append(entry.th32ProcessID)
                elif name == _STEAM:
                    clients.append(entry.th32ProcessID)
                if not self._next(handle, ct.byref(entry)):
                    error = ct.get_last_error()
                    if error != 18:  # ERROR_NO_MORE_FILES
                        raise ct.WinError(error)
                    return games, clients
        finally:
            self._close(handle)

    def session(self, pid):
        session = w.DWORD()
        if not self._session(pid, ct.byref(session)):
            raise ct.WinError(ct.get_last_error())
        return session.value

    @contextmanager
    def process(self, pid, path, *, frozen=False):
        # Keep the ordinary query/wait handle across polling and callbacks
        # so a later process with the same name cannot supply the exit code.
        access = 0x00101000  # SYNCHRONIZE | QUERY_LIMITED_INFORMATION
        if frozen:
            _require(path.name.casefold() == _GAME, _PATH)
            access |= 1  # PROCESS_TERMINATE only for the final recheck
        handle = self._open(access, False, pid)
        if not handle:
            raise ct.WinError(ct.get_last_error())
        try:
            buf = ct.create_unicode_buffer(32768)
            size = w.DWORD(len(buf))
            if not self._image(handle, 0, buf, ct.byref(size)):
                raise ct.WinError(ct.get_last_error())
            _require(Path(buf.value) == path and self.session(pid) == self.session(os.getpid()),
                     "Percorso o sessione Windows del processo inattesi. Monitoraggio sospeso.")
            _require(self.exit_code(handle) is None, "Processo terminato durante il controllo.")
            yield handle
        finally:
            self._close(handle)

    def exit_code(self, handle):
        state = self._wait(handle, 0)
        if state == 258:  # WAIT_TIMEOUT
            return None
        code = w.DWORD()
        if state != 0 or not self._exit(handle, ct.byref(code)):
            raise ct.WinError(ct.get_last_error())
        return code.value

    def recover_frozen(self, game, pid, exe, confirm):
        # The original handle must still be alive after opening the second
        # one. This also excludes a recycled PID pointing to a new process.
        _check_game(exe)
        with self.process(pid, exe, frozen=True) as target:
            if self.exit_code(game) is not None or not confirm() or self.exit_code(game) is not None:
                return False
            if not self._terminate(target, _FREEZE_EXIT):
                raise ct.WinError(ct.get_last_error())
            return True


def _hung_window(pid):
    """Double-check the hidden game window. A failed lookup is not a timeout."""
    import server_background
    api = server_background._Windows(pid, monitor_input=False)
    try:
        hwnd = api.find(pid)
        hung = api.u.IsHungAppWindow
        hung.argtypes, hung.restype = (w.HWND,), w.BOOL
        send = api.u.SendMessageTimeoutW
        send.argtypes = (w.HWND, w.UINT, w.WPARAM, w.LPARAM, w.UINT, w.UINT, ct.POINTER(ct.c_size_t))
        send.restype = ct.c_ssize_t
        if not hwnd or not api.alive() or not api.matches(hwnd, pid) or not hung(hwnd):
            return None
        # WM_NULL never changes focus or sends player input. Require a real
        # timeout, then recheck process, window owner/class and Windows state.
        ct.set_last_error(0)
        if send(hwnd, 0, 0, 0, 0x20, 1000, ct.byref(ct.c_size_t())):  # SMTO_ERRORONEXIT
            return None
        if (ct.get_last_error() == 1460 and api.alive() and api.matches(hwnd, pid)
                and hung(hwnd) and not api.u.GetSystemMetrics(0x2000)):  # SM_SHUTTINGDOWN
            return hwnd
    finally:
        api.k.CloseHandle(api.process)


class _FreezeGuard:
    """A new guard per monitored process, called on the worker, never on Tk."""
    def __init__(self, sample, started):
        self.sample, self.started = sample, started
        self.identity = None
        self.due = self.last = self.since = started
        self.requested = self.warned = False

    def _evidence(self, pid):
        beat = self.sample(pid)
        if (type(beat) is not tuple or len(beat) != 2 or type(beat[0]) is not str
                or not re.fullmatch("[0-9a-f]{32}", beat[0]) or type(beat[1]) not in (int, float)
                or not self.started <= beat[1] <= monotonic() - 7):
            return None
        hwnd = _hung_window(pid)
        if hwnd:
            return pid, hwnd, beat

    def poll(self, win, game, pid, exe, stop, can_restart, log):
        now = monotonic()
        if self.requested or now < self.due:
            return
        self.due = now + _PROBE_INTERVAL
        try:
            current = self._evidence(pid)
            now = monotonic()
            if current is None or stop.is_set():
                self.identity = None
                return
            # A sleep/resume or a delayed poll cannot count as five minutes
            # of continuous evidence. Any new heartbeat starts a new interval.
            if current != self.identity or now-self.last > 2*_PROBE_INTERVAL:
                self.identity, self.since = current, now
            self.last = now
            if now-self.since < _FREEZE_SECONDS:
                return
            self.identity = None

            def confirm():
                return (self._evidence(pid) == current and can_restart()
                        and self.sample(pid) == current[2] and not stop.is_set()
                        and monotonic()-now <= _PROBE_INTERVAL)

            if can_restart() and not stop.is_set():
                self.requested = win.recover_frozen(game, pid, exe, confirm)
                if self.requested:
                    log("BL2 bloccato da almeno 5 minuti. Chiusura richiesta per il ripristino.")
        except Exception:
            # A diagnostic failure must never detach the ordinary supervisor.
            self.identity = None
            if not self.warned:
                self.warned = True
                log("Controllo del blocco di BL2 non disponibile. Nessuna chiusura automatica.")


def _check_window(window):
    if window is not None:
        _require(type(window) is tuple and len(window) == 2
                 and all(type(value) is int for value in window) and window in WINDOW_SIZES,
                 "Risoluzione della finestra di gioco non supportata.")


class _SteamWindows:
    """Only the main Steam library, never a modal prompt or a secondary window."""
    def __init__(self):
        self.u = u = ct.WinDLL("user32", use_last_error=True)
        h, b, i = w.HWND, w.BOOL, ct.c_int
        for func,result,args in (
                (u.FindWindowExW,h,(h,h,w.LPCWSTR,w.LPCWSTR)),
                (u.GetWindowThreadProcessId,w.DWORD,(h,ct.POINTER(w.DWORD))),
                (u.GetWindow,h,(h,w.UINT)), (u.GetLastActivePopup,h,(h,)),
                (u.IsWindowVisible,b,(h,)), (u.IsWindowEnabled,b,(h,)), (u.IsIconic,b,(h,)),
                (u.GetClassNameW,i,(h,w.LPWSTR,i)), (u.GetWindowTextW,i,(h,w.LPWSTR,i)),
                (u.GetClientRect,b,(h,ct.POINTER(w.RECT))), (u.ShowWindowAsync,b,(h,i))):
            func.restype,func.argtypes = result,args

    def _owner(self, hwnd):
        pid = w.DWORD()
        self.u.GetWindowThreadProcessId(hwnd,ct.byref(pid))
        return pid.value

    def matches(self, hwnd, pid):
        u = self.u
        title, kind, size = ct.create_unicode_buffer(128),ct.create_unicode_buffer(128),w.RECT()
        return bool(pid and self._owner(hwnd)==pid and u.IsWindowVisible(hwnd)
                    and not u.IsIconic(hwnd) and u.IsWindowEnabled(hwnd)
                    and not u.GetWindow(hwnd,4) and u.GetLastActivePopup(hwnd)==hwnd
                    and u.GetWindowTextW(hwnd,title,len(title)) and title.value=="Steam"
                    and u.GetClassNameW(hwnd,kind,len(kind)) and kind.value=="SDL_app"
                    and u.GetClientRect(hwnd,ct.byref(size)) and size.right>=700 and size.bottom>=400)

    def candidates(self):
        found, hwnd = [], None
        for _ in range(16):
            hwnd = self.u.FindWindowExW(None,hwnd,"SDL_app","Steam")
            if not hwnd:
                return found
            pid = self._owner(hwnd)
            if self.matches(hwnd,pid):
                found.append((hwnd,pid))
        return []

    def minimize(self, hwnd):
        return bool(self.u.ShowWindowAsync(hwnd,7))  # SW_SHOWMINNOACTIVE


def _minimize_steam(win, steam, steam_pid):
    # Modern clients draw the library in Steam's own CEF helper. Hold the
    # verified process handle during the final window ownership check.
    try:
        api = _SteamWindows()
        windows = api.candidates()
        if len(windows)!=1:
            return False
        hwnd,pid = windows[0]
        path = steam if pid==steam_pid else steam.parent/"bin/cef/cef.win64/steamwebhelper.exe"
        with win.process(pid,path):
            return api.matches(hwnd,pid) and api.minimize(hwnd)
    except (OSError, _Refused, AttributeError, ValueError):
        return False


def _launch(steam, *, window=None, graphics=()):
    # Steam owns the game process. This short-lived client just dispatches the request.
    # Skip only the pre-menu reels on monitored launches. -NoMovies would affect story scenes.
    args = [str(steam), "-applaunch", "49520", "-NoLauncher", "-NoStartupMovies"]
    if window is not None:
        _check_window(window)
        width, height = window
        args.extend(("-Windowed", f"-ResX={width}", f"-ResY={height}", "-NoSplash"))
        args.extend(graphics)
    return subprocess.Popen(args,
                            cwd=steam.parent, stdin=subprocess.DEVNULL,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                            creationflags=subprocess.CREATE_NO_WINDOW)


def _wait_for_game(win, stop, client, request):
    deadline = monotonic() + _START_TIMEOUT
    while not stop.is_set():
        games, _ = win.processes()
        _require(len(games) <= 1, "Più copie di BL2 rilevate. Monitoraggio sospeso.")
        _require(win.exit_code(client) is None, _NO_STEAM)
        if games:
            return games[0]
        _require(request.poll() in (None, 0), "Steam ha rifiutato l’avvio di BL2.")
        remaining = deadline - monotonic()
        _require(remaining > 0, "BL2 non rilevato entro due minuti. Controlla la finestra di Steam.")
        stop.wait(min(.5, remaining))
    return None


def _notify(callback, *args):
    if callback is None:
        return
    try:
        if callback(*args) is not False:
            return
    except Exception:
        pass
    raise _Refused("Controllo della sessione non riuscito. Nessun riavvio automatico.")


def _network_detail(message):
    """Only fixed transitions and counts. Never retain the raw message."""
    if message in ("Lobby | Verifica del quinto posto in attesa.",
                   "Lobby | Squadra degli ospiti non confermata."):
        return "in verifica"
    match = re.fullmatch(r"Lobby \| Host separato\. Ospiti nella squadra principale ([0-4])/4\.",message)
    if match:
        return "ospiti "+match[1]
    if message=="Chat vocale · filtro pronto, in attesa di ospiti.":
        return "solo host"
    if message=="Chat vocale · filtro non confermato per tutti. Riprovo.":
        return "in attesa"
    if re.fullmatch(r"Chat vocale · filtro verificato sull’host per [2-6] giocatori\.",message):
        return "verificato"


def _recent_events(exe, stamp, uptime):
    """Keep only fixed categories from the last few seconds of this launch."""
    import save_backup
    path = exe.parent / "Plugins" / "unrealsdk.log"
    _, data = save_backup._read(path, 2*1024*1024)
    events = []
    for line in reversed(data[-65536:].decode("utf-8", "replace").splitlines()[-160:]):
        match = _SDK_LINE.fullmatch(line)
        if not match:
            continue
        category = next((name for name in _CATEGORIES if match[3].startswith(name)), None)
        if not category:
            continue
        try:
            recorded = datetime.fromisoformat(match[1]).replace(tzinfo=timezone.utc)
        except ValueError:
            continue
        age = (stamp-recorded).total_seconds()
        if 0 <= age <= min(uptime, _RECENT):
            events.append(dict(secondi_prima=round(age, 1), livello=match[2], categoria=category))
            detail = _network_detail(match[3])
            if detail:
                events[-1]["stato"] = detail
            if len(events)==8:
                break
    return events[::-1]


def _last_sample(root, pid, started, now, *, observation=None):
    """Check the still-bound session before on_ended releases the token."""
    import server_link
    import server_performance
    session = server_link._get(root, "session.json")
    token = session.get("token")
    if (type(session.get("game")) is not int or session["game"]!=pid
            or type(token) is not str or not re.fullmatch("[a-f0-9]{32}", token)):
        return
    state = server_link._get(root, "state.json")
    beat = state.get("time")
    if (state.get("token")!=token or type(beat) not in (float, int)
            or not started<=beat<=now or now-beat>_RECENT):
        return
    # A join can happen after the last ten-second performance window. Preserve
    # the heartbeat separately, even when a transition cleared that window.
    if observation is not None:
        observation["secondi_prima"] = round(now-beat,1)
        version = session.get("version")
        if type(version) is str and re.fullmatch(r"[0-9]{1,6}\.[0-9]{1,6}\.[0-9]{1,6}",version):
            observation["versione"] = version
        if state.get("scene") in ("normal","paused","external","error"):
            observation["scena"] = state["scene"]
        packet = server_link.seats(state.get("seats"))
        if packet:
            observation["squadre_confermate"] = bool(packet[1])
            observation["ospiti"] = sum(bool(tag) for tag in packet[3::2])
    row = server_performance._validated(state.get("metrics"), beat)
    if not row or row["end"]<started or now-row["end"]>_RECENT:
        return
    keys = ("players", "playing", "fighting", "hostiles", "ping_ms", "pressure", "fps", "clock",
            "peak_ms", "slow", "worker_ms", "mod_ms", "drop_ms", "pending_loot", "errors")
    return dict(secondi_prima=round(now-row["end"], 1), **{k:row[k] for k in keys if k in row})


def _save_crash(exe, pid, code, started):
    """Bounded local ring. Never copy logs, dumps, names or session identifiers."""
    _local_file(exe)
    import save_backup
    import server_link
    now, stamp = monotonic(), datetime.now(timezone.utc)
    root = server_link._root()
    folder = root / "Arresti"
    folder.mkdir(exist_ok=True)
    save_backup._directory(folder)
    serial = 0
    for index in range(_REPORTS):
        prior = server_link._get(folder, f"arresto-{index+1:02}.json")
        if prior:
            n = prior.get("progressivo")
            if (prior.get("tipo")!=_ARCHIVE or type(n) is not int or not 0<n<2**31
                    or (n-1)%_REPORTS!=index):
                raise ValueError
            serial = max(serial, n)
    record = dict(tipo=_ARCHIVE, progressivo=serial+1, codice=f"0x{code:08X}",
                  ora=stamp.astimezone().isoformat(timespec="seconds"))
    if code==0xC0000409:
        record["nota"] = _FAST_FAIL
    # Missing or rotated SDK logs must not discard an authenticated sample.
    try:
        record["eventi"] = _recent_events(exe, stamp, now-started)
    except (OSError, ValueError):
        record["eventi"] = None
    observation = {}
    try:
        record["campione"] = _last_sample(root, pid, started, now, observation=observation)
    except (OSError, ValueError):
        record["campione"] = None
    if observation:
        record["ultima_lettura"] = observation
    name = f"arresto-{serial%_REPORTS+1:02}.json"
    server_link._put(folder, name, **record)
    return name


def _observe(win, game, pid, stop, log, on_started, on_ended, exe, started, on_crash=None,
             on_poll=None, can_restart=None):
    try:
        _notify(on_started, pid)
        sample = getattr(getattr(on_poll, "__self__", None), "freeze_sample", None)
        guard = _FreezeGuard(sample, started) if callable(sample) and can_restart else None
        log("BL2 in esecuzione. Attendi la conferma della partita nel Monitor.")
        while not stop.is_set():
            code = win.exit_code(game)
            if on_poll is not None:
                on_poll(pid,code)
            if code is not None:
                if guard and guard.requested and code == _FREEZE_EXIT:
                    return _FROZEN
                if code in _CRASHES:
                    if on_crash is not None:
                        try:
                            on_crash(code)
                        except Exception:
                            pass
                    if code==0xC0000409:
                        log(_FAST_FAIL)
                    try:
                        report = _save_crash(exe, pid, code, started)
                    except Exception:
                        # Diagnostics never veto the established recovery plan.
                        log("Rapporto di arresto non disponibile.")
                    else:
                        log("Rapporto locale salvato in Server\\Arresti\\"+report)
                return code
            if guard and not stop.is_set():
                guard.poll(win, game, pid, exe, stop, can_restart, log)
            stop.wait(1)
    finally:
        _notify(on_ended)


def _run(win, exe, stop, log, on_started, on_ended, *, window=None, on_crash=None, light=False, on_poll=None):
    games, clients = win.processes()
    _require(not games, _GAME_OPEN)
    _require(len(clients) == 1, _NO_STEAM)
    steam = _steam_exe()
    with win.process(clients[0], steam) as client:
        retries = 0
        while not stop.is_set():
            _check_game(exe)
            games, active = win.processes()
            _require(not games, _GAME_OPEN)
            _require(active == clients and win.exit_code(client) is None
                     and _steam_exe() == steam, _NO_STEAM)
            if stop.is_set():
                break
            started = monotonic()
            graphics = ()
            if light and window is not None:
                try:
                    import server_graphics
                    graphics = server_graphics.launch_args(log)
                except Exception:
                    log("Profilo grafico non disponibile. Uso la finestra predefinita.")
            if stop.is_set():
                break
            if graphics:
                if (window==(960,540) and graphics[0].endswith("MonitorSafe.ini")):
                    window = (1024,576)
                request = _launch(steam, window=window, graphics=graphics)
            else:
                request = _launch(steam) if window is None else _launch(steam, window=window)
            log("Avvio di Borderlands 2 richiesto a Steam.")
            pid = _wait_for_game(win, stop, client, request)
            if pid is None or stop.is_set():
                break
            with win.process(pid, exe) as game:
                if stop.is_set():
                    break
                if window is not None and not retries and _minimize_steam(win,steam,clients[0]):
                    log("Steam ridotto a icona. Puoi riaprirlo dalla barra delle applicazioni.")
                def can_restart():
                    return ((retries < len(_BACKOFF) or monotonic()-started >= 3600)
                            and win.processes() == ([pid], clients)
                            and win.exit_code(client) is None and _steam_exe() == steam)

                code = _observe(win, game, pid, stop, log, on_started, on_ended, exe, started,
                                on_crash, on_poll, can_restart)
            if stop.is_set():
                break
            if code == 0:
                log("BL2 chiuso normalmente. Monitoraggio terminato.")
                return
            if code is not _FROZEN:
                _require(code in _CRASHES, f"Uscita di BL2 non riconosciuta (0x{code:08X}). Nessun riavvio.")
            # After one uninterrupted hour, a later crash begins a new series.
            # Never restart an open process, a normal exit or an unknown failure.
            uptime = monotonic()-started
            if retries and uptime>=3600:
                retries = 0
            if graphics and uptime<90:
                if window==(960,540):
                    window = (1024,576)
                    try:
                        server_graphics.recover()
                    except Exception:
                        log("Profilo di ripristino non memorizzato.")
                light = False
                log("Arresto in avvio. Riprovo con il profilo grafico precedente.")
            _require(retries < len(_BACKOFF), "Raggiunto il limite di riavvii. Controlla BL2.")
            delay = _BACKOFF[retries]
            retries += 1
            reason = ("Blocco confermato di BL2 (5 minuti)." if code is _FROZEN else
                      f"Arresto anomalo di BL2 (0x{code:08X}).")
            log(f"{reason} Riavvio {retries}/{len(_BACKOFF)} tra {delay} s.")
            if stop.wait(delay):
                break
    log(_STOPPED)


def watch(exe, stop, log, *, on_started=None, on_ended=None, window=None, on_crash=None, light=False, on_poll=None):
    """Run on a worker thread. Return True on stop/clean exit, False on refusal.

    stop is a threading.Event. log(text), on_started(pid), on_ended() run on
    this thread. on_ended runs even if on_started fails. Returning False from
    either lifecycle callback prevents any restart. A bound Monitor on_poll
    with freeze_sample(pid) also enables five-minute freeze recovery.
    Pass a (width, height) pair from WINDOW_SIZES for a windowed host, including
    any crash restarts. The default leaves the game's video settings alone.
    """
    try:
        if stop.is_set():
            log(_STOPPED)
            return True
        _check_window(window)
        win = _Windows()
        with win.lock():
            _run(win, Path(exe), stop, log, on_started, on_ended, window=window,
                 on_crash=on_crash,light=light,on_poll=on_poll)
        return True
    except _Refused as exc:
        log(str(exc))
    except (OSError, ValueError, TypeError, RuntimeError, ct.ArgumentError):
        log("Impossibile verificare i file o i processi di Windows. Monitoraggio sospeso.")
    return False


def main():
    import argparse
    from threading import Event
    parser = argparse.ArgumentParser(description="Avvia BL2 da Steam e monitora gli arresti anomali.")
    parser.add_argument("--run", required=True, metavar="PERCORSO", type=Path,
                        help="Percorso completo di Borderlands2.exe. Ctrl+C ferma solo il monitor.")
    try:
        return 0 if watch(parser.parse_args().run, Event(), print) else 1
    except KeyboardInterrupt:
        print(_STOPPED)
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
