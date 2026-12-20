"""Recognize an offered side quest in a read-only BL2 Steam 9218157 session."""
from dataclasses import dataclass
import struct

from deathtrap import PatchError
import solo_bl2 as live


@dataclass(frozen=True)
class Offer:
    screen: tuple
    selected: int
    target: int
    mission: int
    title: str
    rows: tuple
    stack: tuple = ()

    @property
    def action(self):
        if self.selected == self.target:
            return "accept"
        return "down" if self.selected < self.target else "up"


def _check(test):
    if not test:
        raise PatchError("Proposta non verificabile. Nessun comando inviato.")


def _identity(s, ref, kind):
    _check(ref and s._object(s._uint(ref+0x20)) == ref and s._class(ref) == kind)
    return ref


def _name(s, mission):
    ptr,n,cap = s._unpack("III",mission+0x48)
    _check(ptr and 1 < n <= cap <= 512)
    data = s._read(ptr,n*2).decode("utf-16le").rstrip(chr(0)).strip()
    _check(data and data.isprintable())
    return data[:90]


def journal(s, world):
    gri = _identity(s,s._uint(world+0x36C),"WillowGameReplicationInfo")
    tracker = _identity(s,s._uint(gri+0x354),"MissionTracker")
    ptr,n,cap = header = s._unpack("III",tracker+0x194)
    _check(ptr and 1 <= n <= cap <= 8192)
    entries = {}
    for mission,status,flags in struct.iter_unpack("<IB31xI",s._read(ptr,n*40)):
        if not mission:
            continue
        _check(mission not in entries)
        entries[mission] = status,flags & 7
    _check(s._unpack("III",tracker+0x194) == header and s._uint(gri+0x354) == tracker)
    return entries


def _dialog_stack(s,pc):
    """One local accept movie, optionally sharing the stack with passive ECHO."""
    manager = _identity(s,s._uint(pc+0x11C8),"WillowGFxUIManager")
    ptr,n,cap = header = s._unpack("III",manager+0x58)
    if n not in (1,2) or not ptr or ptr % 4 or not n <= cap <= 128:
        return None
    stack = s._unpack(f"{n}I",ptr)
    if not all(stack) or len(set(stack)) != n:
        return None
    movies = [obj for obj in stack if s._class(obj) == "QuestAcceptGFxMovie"]
    if len(movies) != 1:
        return None
    movie = movies[0]
    if n == 2:
        echo = stack[1] if stack[0] == movie else stack[0]
        if s._class(echo) != "EchoVersionGFxMovie":
            return None
        _identity(s,echo,"EchoVersionGFxMovie")
        # A blocking, pausing or input-capturing overlay is not passive.
        if s._uint(echo+0x1D8) & 0x20 or s._uint(echo+0xC8) & 0x2100:
            return None
    _identity(s,movie,"QuestAcceptGFxMovie")
    _check(s._uint(movie+0x260) == pc and s._uint(movie+0xC8) & 0x61 == 0x61)
    _identity(s,s._uint(movie+0x390),"QuestAcceptGFxDefinition")
    indices = tuple(s._uint(obj+0x20) for obj in stack)
    _check(s._uint(pc+0x11C8) == manager and s._unpack("III",manager+0x58) == header
           and s._unpack(f"{n}I",ptr) == stack)
    return manager,movie,header,stack,indices


def _screen(s,pc):
    dialog = _dialog_stack(s,pc)
    return dialog[:2] if dialog else None


def _source(s,movie,world):
    actor = s._uint(movie+0x3A4)
    if not actor:
        return None
    kind = s._class(actor)
    if kind == "WillowInteractiveObject":
        definition = _identity(s,s._uint(actor+0x1EC),"InteractiveObjectDefinition")
        # Boards in the main game and the DLCs. Mission items share this UI.
        if "bountyboard" not in s._name(definition).casefold():
            return None
    elif kind != "WillowAIPawn":
        return None
    _identity(s,actor,kind)
    _check(s._uint(actor+0xE0) == world and not s._uint(actor+0xB8) & 0x14)
    return actor


def _rewards(s,movie):
    return bool(s._uint(movie+0x3DC) or s._uint(movie+0x3E4) or s._uint(movie+0x3E8)
                or s._uint(movie+0x3E0) & 2)


def inspect(s, player, sent=(), *, only=None):
    """No call to the game, only the visible mission list and current journal."""
    pc,_,world = player
    stack = _dialog_stack(s,pc)
    if stack is None:
        return None
    manager,movie = stack[:2]
    source = _source(s,movie,world)
    if not source or (only is not None and source != only.source):
        return None
    # Stay out of reward selection, redemption screens and pending confirmations.
    if _rewards(s,movie):
        return None
    redeemable,eligible,in_progress = counts = s._unpack("III",movie+0x3B8)
    if redeemable or not 1 <= eligible <= 64 or in_progress > 256:
        return None
    lst = _identity(s,s._uint(movie+0x394),"GFxTextListContainer")
    index = s._uint(lst+0x70)
    ptr,count,cap = header = s._unpack("III",movie+0x3C4)
    _check(ptr and 1 <= count <= cap <= 256 and index < count)
    raw = s._read(ptr,count*12)
    rows = tuple(struct.iter_unpack("<IB3xI",raw))
    missions = [m for m,_,_ in rows if m]
    _check(len(set(missions)) == len(missions))
    book = journal(s,world)
    valid = []
    for i,(mission,status,flags) in enumerate(rows):
        if only is not None and mission != only.mission:
            continue
        if not mission or status != 0 or flags & 3 or mission in sent:
            continue
        _identity(s,mission,"MissionDefinition")
        # MS_NotStarted in both places, initialized, not filtered, not plot.
        if book.get(mission) != (0,1) or s._uint(mission+0xA4) & 1:
            continue
        valid.append(i)
    if not valid or not rows[index][0]:
        return None
    target = min(valid,key=lambda i:(abs(i-index),i))
    mode = s._uint(movie+0x3E0) & 7
    if mode & 4 and (target != index or eligible != 1):
        return None
    mission = rows[target][0]
    title = _name(s,mission)
    level = _identity(s,s._uint(world+0x420),"Level")
    if only is not None and (level != only.level or title != only.title):
        return None
    _check(not s._uint(world+0x418) and s._unpack("III",movie+0x3C4) == header
           and s._read(ptr,count*12) == raw and s._uint(lst+0x70) == index
           and s._uint(movie+0x394) == lst and _source(s,movie,world) == source
           and s._unpack("III",movie+0x3B8) == counts and not _rewards(s,movie)
           and s._uint(movie+0x3E0) & 7 == mode and not s._uint(mission+0xA4) & 1
           and _dialog_stack(s,pc) == stack and live.authority(s) == player)
    return Offer((level,manager,movie,lst,source),index,target,mission,title,rows,stack)
