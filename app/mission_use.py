"""Read-only checks for the primary interaction prompt on a quest or level exit."""
import struct

import mission_map
from mission_offer import _identity
from deathtrap import PatchError
import solo_bl2 as live


_ERRORS = (OSError, ValueError, LookupError, TypeError, RuntimeError, OverflowError,
           AttributeError, struct.error)


def _check(test, reason="Interazione non verificata."):
    if not test:
        raise PatchError(reason)


def _key(s, index):
    _check(0 <= index < s.name_count)
    entry = s._uint(s.names+4*index)
    _check(entry)
    raw = s._read(entry+16,96)
    _check(len(raw) == 96)
    if raw[1] == 0:
        key, end, _ = raw.decode("utf-16le",errors="replace").partition(chr(0))
    else:
        key, end, _ = raw.decode("ascii",errors="replace").partition(chr(0))
    _check(end and key and key.isascii() and key.isprintable())
    return key.casefold()


def _bindings(s, pc):
    inp = _identity(s,s._uint(pc+0x76C),"WillowPlayerInput")
    # This build uses KeyRebindings. Unrecognized custom commands are unsafe.
    _,commands,capacity = s._unpack("III",inp+0x78)
    _check(commands == 0 and capacity <= 1024)
    ptr,n,cap = header = s._unpack("III",inp+0x2AC)
    _check(n <= cap <= 512 and (not cap or (ptr and ptr % 4 == 0)))
    raw = s._read(ptr,n*16) if n else b""
    _check(len(raw) == n*16)
    for default,number,rebound,new_number in struct.iter_unpack("<IIII",raw):
        _check(not number and not new_number and _key(s,default) != "e" and _key(s,rebound) != "e")
    _check(s._unpack("III",inp+0x2AC) == header)
    return inp,header,raw


def _screen_stack(s, manager, level_exit):
    ptr,n,cap = header = s._unpack("III",manager+0x58)
    _check(n <= cap <= 128 and (not cap or (ptr and ptr % 4 == 0)))
    if n:
        # ScreenMovies includes the passive ECHO overlay during normal play.
        reason = "Chiudi i tuoi menu e torna a mirare all’uscita." if level_exit else "Chiudi i menu di gioco."
        _check(n == 1, reason)
        movie = s._uint(ptr)
        _check(movie and s._object(s._uint(movie+0x20)) == movie
               and s._class(movie) == "EchoVersionGFxMovie"
               and not s._uint(movie+0x1D8) & 0x20      # bBlockingMovie
               and not s._uint(movie+0xC8) & 0x2100,   # pause or capture input
               reason)
        _check(s._uint(ptr) == movie, reason)
    _check(s._unpack("III",manager+0x58) == header)
    return header


def _context(s, player, *, level_exit=False):
    pc,pawn,world = player
    _check(live.authority(s) == player and all(player) and s._uint(pc+0x190) == pawn
           and not s._uint(world+0x418) and not s._uint(pawn+0xB8) & 0x10
           and not s._uint(world+0x348)
           and not s._uint(pc+0xAAC) & (0x2 | 0x10000000 | 0x80000)
           and not s._uint(pc+0xAB0) & 0x200000 and not s._uint(pc+0xAB4) & 8
           and not s._uint(pawn+0x10A4) & 0x70018 and s._read(pawn+0x7AA,1) == b"\0")
    flags = s._uint(pc+0x678)
    # Kismet's 0x80000 can persist after bCinematicMode has cleared.
    _check(not flags & (0x20000 | 0xE00000 | 0x10000000)
           and not s._uint(pc+0x67C) & 0x100 and s._read(pc+0x690,1) == b"\0"
           and not s._uint(pawn+0x10A4) & 0xC000,
           "Comandi bloccati. Chiudi i tuoi menu o attendi la fine del filmato.")
    pri = s._uint(pc+0x194)
    if pri:
        _identity(s,pri,"WillowPlayerReplicationInfo")
        _check(s._read(pri+0x3D2,1)==b"\0","Chiudi i tuoi menu di gioco.")
    level = _identity(s,s._uint(world+0x420),"Level")
    manager = _identity(s,s._uint(pc+0x11C8),"WillowGFxUIManager")
    return level,manager,_screen_stack(s,manager,level_exit)


def clear(s, player):
    """True only for uninterrupted on-foot gameplay, regardless of aim and key bindings."""
    try:
        return _context(s,player) == _context(s,player)
    except _ERRORS:
        return False


def _prompt(s, player, marker, *, level_exit=False):
    _check(level_exit or type(marker) is mission_map.Marker)
    pc = player[0]
    context = _context(s,player,level_exit=level_exit)
    _check(context[0] == marker.level)
    current = s._unpack("II",pc+0xCA4)
    reason = "Mira all’uscita finché compare [E] Spostamento." if level_exit else "Interazione non verificata."
    _check(current[0] == marker.source and current[1] and current == s._unpack("II",pc+0x11B4),reason)
    _check(s._read(pc+0xA4B,1) == b"\x01" and s._read(pc+0xA4D,1) == b"\x01",reason)
    icon,override,_,cost,amount = prompt = s._unpack("IIIB3xI",pc+0xCAC)
    _check((icon or override) and not cost and not amount)
    for obj in (icon,override):
        if obj:
            _identity(s,obj,"InteractionIconDefinition")
    return context,current,prompt


def ready(s, player, marker):
    """Check the selected source twice. The caller owns focus and confirmation."""
    try:
        if type(marker) is not mission_map.Marker or not marker.source:
            return False
        prompt = _prompt(s,player,marker)
        bindings = _bindings(s,player[0])
        if marker not in mission_map.available(s,player):
            return False
        return bindings == _bindings(s,player[0]) and prompt == _prompt(s,player,marker)
    except _ERRORS:
        return False
