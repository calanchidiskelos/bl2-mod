"""Read-only WillowConsole adapter for the verified Steam build."""
from deathtrap import PatchError


_UNAVAILABLE = "Console non riconosciuta. Verifica F6 nel gestore e riavvia BL2."


def _check(ok):
    if not ok:
        raise PatchError(_UNAVAILABLE)


def _object(s,ref,kind):
    _check(ref and s._object(s._uint(ref+0x20))==ref and s._class(ref)==kind)
    return ref


def _console(s):
    viewport = _object(s,s._uint(s.engine+0x498),"WillowGameViewportClient")
    console = _object(s,s._uint(viewport+0x60),"WillowConsole")
    _check(s._uint(console+0x28)==viewport)
    return console


def _state(s,console):
    # FStateFrame.Object and StateNode on BL2 9218157. The inactive state
    # points at the console's own UClass. The input flags can be zero in
    # both states and a closed console can retain its edit line.
    frame = s._uint(console+0x14)
    _check(frame and s._uint(frame+0x14)==console)
    node = s._uint(frame+0x28)
    if node==s._uint(console+0x34):
        _object(s,node,"Class")
        return "None"
    _object(s,node,"State")
    name = s._path(node)
    _check(name in ("Engine.Console.Open","Engine.Console.Typing"))
    return name.rsplit(".",1)[1]


def closed(s):
    return _state(s,_console(s))=="None"


def command(s,allowed):
    """Return only exact local commands. Never inspect history or other UI fields."""
    console = _console(s)
    if _state(s,console)!="Open":
        return None
    address = console+0x17C
    ptr,n,cap = header = s._unpack("III",address)
    if not ptr or not 5<n<=min(cap,33) or cap>4096:
        return None
    if s._read(ptr,8).lower()!="bl2 ".encode("utf-16le"):
        return None
    raw = s._read(ptr,2*n)
    if not raw.endswith(b"\0\0") or raw[1::2]!=bytes(n) or not raw[::2].isascii():
        return None
    text = raw[:-2:2].decode("ascii").lower().strip(" ")
    if text not in allowed:
        return None
    _check(_console(s)==console and _state(s,console)=="Open"
           and s._unpack("III",address)==header and s._read(ptr,2*n)==raw)
    return text
