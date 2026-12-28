"""Read-only Windows load samples for the monitor's existing BL2 PID."""
import ctypes as ct
from ctypes import wintypes as w
from time import monotonic_ns


class _Memory(ct.Structure):
    _fields_ = [
        ("dwLength", ct.c_uint32), ("dwMemoryLoad", ct.c_uint32),
        ("ullTotalPhys", ct.c_uint64), ("ullAvailPhys", ct.c_uint64),
        ("ullTotalPageFile", ct.c_uint64), ("ullAvailPageFile", ct.c_uint64),
        ("ullTotalVirtual", ct.c_uint64), ("ullAvailVirtual", ct.c_uint64),
        ("ullAvailExtendedVirtual", ct.c_uint64),
    ]


def _ticks(value):
    return (value.dwHighDateTime << 32) | value.dwLowDateTime


class _Windows:
    def __init__(self):
        dll = ct.WinDLL("kernel32", use_last_error=True)

        def bind(name, result, *args):
            fn = getattr(dll, name)
            fn.argtypes, fn.restype = args, result
            return fn

        stamp = ct.POINTER(w.FILETIME)
        self._system = bind("GetSystemTimes", w.BOOL, stamp, stamp, stamp)
        self._memory = bind("GlobalMemoryStatusEx", w.BOOL, ct.POINTER(_Memory))
        self._open = bind("OpenProcess", w.HANDLE, w.DWORD, w.BOOL, w.DWORD)
        self._times = bind("GetProcessTimes", w.BOOL, w.HANDLE, stamp, stamp, stamp, stamp)
        self._exit = bind("GetExitCodeProcess", w.BOOL, w.HANDLE, ct.POINTER(w.DWORD))
        self._close = bind("CloseHandle", w.BOOL, w.HANDLE)

    def memory(self):
        info = _Memory(dwLength=ct.sizeof(_Memory))
        if self._memory(info) and 0 <= info.ullAvailPhys <= info.ullTotalPhys and info.ullTotalPhys:
            return info.ullAvailPhys // (1 << 20)

    def system(self):
        idle, kernel, user = w.FILETIME(), w.FILETIME(), w.FILETIME()
        if self._system(idle, kernel, user):
            return _ticks(idle), _ticks(kernel), _ticks(user)

    def process(self, pid):
        handle = self._open(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not handle:
            return None
        try:
            created, ended, kernel, user = (w.FILETIME() for _ in range(4))
            code = w.DWORD()
            if (self._times(handle, created, ended, kernel, user)
                    and self._exit(handle, code) and code.value == 259 and _ticks(created)):
                return _ticks(created), _ticks(kernel), _ticks(user)
        finally:
            self._close(handle)


def _optional(read, *args):
    # Failure of one counter should not hide the other measurements.
    try:
        return read(*args)
    except Exception:
        return None


class LoadMeter:
    """Sample cumulative counters without waiting. 100% game CPU means one core."""
    def __init__(self):
        self._win = _optional(_Windows)
        self._previous = None

    @property
    def process_key(self):
        """Local identity only. A recycled PID starts a new GPU query."""
        if self._previous and self._previous[3]:
            return self._previous[0], self._previous[3][0]

    def sample(self, pid: int) -> dict:
        values = dict(cpu=None, game_cpu=None, free_mb=None)
        if self._win is None:
            return values
        try:
            values["free_mb"] = _optional(self._win.memory)
            if type(pid) is not int or not 0 < pid < 2**32:
                self._previous = None
                return values
            system = _optional(self._win.system)
            game = _optional(self._win.process, pid)
            now = monotonic_ns()
            previous = self._previous
            self._previous = pid, now, system, game
            if previous is None or previous[0] != pid:
                return values
            _, start, old_system, old_game = previous
            elapsed = now - start
            if elapsed <= 0:
                self._previous = None
                return values
            if game and old_game and game[0] != old_game[0]:
                # Windows reused the PID. Never mix two game sessions.
                return values
            if system and old_system:
                idle, kernel, user = (a-b for a,b in zip(system, old_system))
                # GetSystemTimes includes idle time in the kernel count.
                total = kernel + user
                if not 0 <= idle <= kernel or user < 0:
                    system = None
                elif total:
                    values["cpu"] = round(100 * (total-idle) / total, 1)
            if game and old_game:
                kernel, user = game[1]-old_game[1], game[2]-old_game[2]
                if kernel < 0 or user < 0:
                    game = None
                else:
                    # Each FILETIME tick represents 100 ns of work across all threads.
                    values["game_cpu"] = round((kernel+user) * 100 * 100 / elapsed, 1)
            # Do not turn a transient counter regression into a spike next time.
            self._previous = pid, now, system, game
        except Exception:
            # Telemetry must never interrupt supervision or a restart.
            self._previous = None
        return values
