"""Use only the current, verified BL2 instance from an in-game Python runtime."""
from contextlib import contextmanager, nullcontext
import ctypes as ct
from ctypes import wintypes as w
from functools import lru_cache
import os
from pathlib import Path


# A single snapshot for read-only polls inside this BL2 process. No pointers
# to actors, item pools, players or world-specific instances are retained.
_class_hints = {}


@lru_cache(maxsize=1)
def _image():
    from . import solo_bl2 as live
    live._require(os.name=="nt" and ct.sizeof(ct.c_void_p)==4,
                  "Questa estensione richiede Borderlands 2 per Windows a 32 bit.")
    kernel = ct.WinDLL("kernel32",use_last_error=True)
    name = live._api(kernel.GetModuleFileNameW,[w.HMODULE,w.LPWSTR,w.DWORD],w.DWORD)
    buf = ct.create_unicode_buffer(32768)
    live._require(0 < name(None,buf,len(buf)) < len(buf))
    exe = Path(buf.value)
    live._check_path(exe,exe)
    handle = live._api(kernel.GetCurrentProcess,[],w.HANDLE)()
    base = live._api(kernel.GetModuleHandleW,[w.LPCWSTR],w.HMODULE)(None)
    live._require(handle and base and 0x10000<=base<2**32)
    return exe,exe.stat().st_mtime_ns,kernel,handle,base


def _process_id(strict=False):
    _image()
    return os.getpid()


def probe(folder=None):
    from . import solo_bl2 as live, steam_bl2
    exe,mtime,*_ = _image()
    game = exe.parents[2]
    live._require(folder is None or Path(folder)==game)
    live._require(exe.stat().st_mtime_ns==mtime,"Il gioco è cambiato. Riavvia BL2.")
    data = steam_bl2._describe(game.parent.parent,game)
    live._require(data.get("build")=="9218157" and Path(data["exe"])==exe,
                  "Installazione Steam non riconosciuta.")
    data.update(status="running",pid=os.getpid(),console_f6=True)
    return data


@contextmanager
def session(folder,change=False,*,serialize=True):
    from . import solo_bl2 as live
    with live._lock if serialize else nullcontext():
        data = probe(folder)
        _,_,kernel,handle,base = _image()
        # A current-process pseudo handle must never be closed.
        current = live._Session(kernel,handle,data["pid"],base,change)
        if not change and serialize:
            current._class_hints = _class_hints
        yield current
