"""Local PC only. One bounded calibration, only in a private Monitor launch."""
import ctypes
import os
import re

from .host_scene import _alone
from .muzzle_guard import MuzzleGuard


_FLAGS = ("fog","foliage","staticmeshes","particles")
_SCALES = (50,25,20,10)


def _profile():
    """Require the actual Steam child to have our single private engine INI."""
    try:
        cmd = ctypes.WinDLL("kernel32").GetCommandLineW
        cmd.argtypes,cmd.restype = (),ctypes.c_wchar_p
        options = [part for part in cmd().casefold().split() if "engineini" in part]
        base = os.environ["LOCALAPPDATA"].casefold()
        if os.path.isabs(base):
            for name in ("MonitorEngine.ini","MonitorSafe.ini"):
                if options==["-engineini="+os.path.join(base,"bl2modhost",name.lower())]:
                    return name
    except Exception:
        pass
    return ""


def _read(pc,command):
    result = pc.ConsoleCommand(command,False)
    return result if type(result) is str and len(result)<=65536 else ""


def _scale(pc):
    rows = re.findall(r"(?im)^\s*(?:system settings:\s*)?ScreenPercentage\s*[:=]\s*(\d{1,3})(?:\.0+)?\s*$",
                      _read(pc,"SCALE DUMP"))
    return int(rows[0]) if len(rows)==1 else None


def _flags(pc):
    """SHOW is a toggle. Don't issue even one toggle without exact state feedback."""
    state = {}
    for key,value in re.findall(
            r"(?im)^\s*(fog|foliage|particles|staticmeshes|skel(?:etal)?meshes)\s*[:=]\s*(0|1|true|false)\s*$",
            _read(pc,"SHOW")):
        key = "skel" if key.lower().startswith("skel") else key.lower()
        if key in state:
            return {}
        state[key] = value.lower() in ("true","1")
    return state if len(state)==5 else {}


class MinimalRender:
    """No saved game object references. A join interrupts calibration immediately."""
    def __init__(self):
        self.guard = MuzzleGuard()
        self.profile = None
        self.scale = self.mask = 0
        self.until = 0.
        self.done = self.failed = self.changed = False
        self.flags = []
        self.hold = False

    def _rollback(self,pc):
        self.failed = self.done = True
        self.hold = False
        # Do not toggle a flag which someone else already restored. The Monitor
        # also selects the complete previous profile at the next safe launch.
        if self.mask:
            for bit,key in enumerate(_FLAGS):
                if self.mask & (1<<bit):
                    try:
                        if _flags(pc).get(key) is False:
                            _read(pc,"SHOW "+key.upper())
                        if _flags(pc).get(key) is True:
                            self.mask &= ~(1<<bit)
                    except Exception:
                        pass
        if self.changed or self.scale in _SCALES:
            try:
                _read(pc,"SCALE SET ScreenPercentage 100")
                self.scale = 100 if _scale(pc)==100 else 0
            except Exception:
                self.scale = 0

    def _step(self,pc,now):
        if not self.scale:
            # The launch INI alone is never proof that a render scale took effect.
            value = _scale(pc)
            self.scale = value if value in (*_SCALES,100) else 0
            if value!=50:
                self.done = True
                return
            state = _flags(pc)
            if state.get("skel") is True:
                self.flags = [key for key in _FLAGS if state[key]]
        elif self.flags:
            key = self.flags.pop(0)
            state = _flags(pc)
            if not (state.get("skel") and state.get(key)):
                self.flags.clear()
                return
            self.mask |= 1<<_FLAGS.index(key)
            _read(pc,"SHOW "+key.upper())
            state[key] = False
            if _flags(pc)!=state:
                self._rollback(pc)
                return
        elif self.scale!=10:
            target = _SCALES[_SCALES.index(self.scale)+1]
            if _scale(pc)!=self.scale:
                self.done = True
                return
            self.changed = True
            _read(pc,"SCALE SET ScreenPercentage "+str(target))
            if _scale(pc)!=target:
                self._rollback(pc)
                return
            self.scale = target
        else:
            self.done = True
        self.until = now+6.

    def update(self,pc,now,solo,guests):
        self.hold = False
        if self.profile is None:
            self.profile = _profile()
        # Keep measuring shot origins after a rollback. Never repeat the
        # graphics changes or try a second rollback during this session.
        if self.profile!="MonitorEngine.ini" or self.failed:
            if guests:
                self.guard.observe(pc,now)
            return
        try:
            if guests:
                self.done = True
                if self.guard.observe(pc,now):
                    self._rollback(pc)
                return
            if (self.done or not solo or not _alone(pc) or not pc.IsPrimaryPlayer()
                    or pc.IsLoadingMoviePlaying() or pc.bReturningToMenu or pc.bCinematicMode
                    or pc.PlayerReplicationInfo.bGFxMenuOpen
                    or pc.Player.ViewportClient.bDisableWorldRendering):
                return
            if now>=self.until:
                self._step(pc,now)
            self.hold = not self.done
        except Exception:
            if self.changed or self.mask:
                self._rollback(pc)
            else:
                self.done = True

    def report(self):
        if self.profile=="MonitorSafe.ini":
            return (0,0,2)
        if self.profile=="MonitorEngine.ini":
            return self.scale,self.mask,int(self.failed)
