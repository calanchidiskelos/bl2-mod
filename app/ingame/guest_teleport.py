"""Optional host-side travel requested by a stock BL2 chat command."""
from copy import copy
from dataclasses import dataclass
from math import dist
import re
from time import monotonic

import teleport
from . import lobby
from .coop import guest_pawn, valid_size


_COMMAND = re.compile(r"!tp(?: (lista(?: [1-9])?|[1-9][0-9]?))?",re.ASCII|re.I)
_TTL = 35.
_PAGE = 4


@dataclass(frozen=True)
class Request:
    session: tuple
    when: float
    host: tuple
    guest: tuple
    origin: tuple
    action: str
    selected: tuple = ()


def _xyz(vector):
    return vector.X,vector.Y,vector.Z


def _tell(owner,message):
    # Private feedback only. Never rebroadcast guest text or other players' names.
    try:
        owner.ClientMessage("BL2 Mod | "+message[:140],"Event",4.)
    except Exception:
        pass


def _check(pc,owner,session):
    if pc==owner or lobby._identity(pc)[:4]!=session[0]:
        return
    world = pc.WorldInfo
    members = lobby._members(pc)
    if (world.NetMode!=2 or not valid_size(pc,len(members))
            or not world.CommittedPersistentLevel or len(world.PreparingLevelNames)
            or pc.IsPaused() or pc.bReturningToMenu or pc.Pawn is None
            or pc.Pawn.Class.Name!="WillowPlayerPawn" or pc.Pawn.Controller!=pc
            or pc.Pawn.bDeleteMe or pc.Pawn.WorldInfo!=world
            or any(world.GRI.PotentialDuels) or any(world.GRI.ActiveDuels)
            or world.Game.TravelCountdownInProcess() or world.Game.TravelPostCountdownInProcess()):
        return
    pri = owner.PlayerReplicationInfo
    if (pri not in members or pri.Owner!=owner or not pri.bSaveGameLoaded or pri.bIsSaving
            or pri.bGFxMenuOpen or pri.InjuredState or pri.InjuredDeadState
            or owner.bReturningToMenu or owner.TradeManager is not None):
        return
    guest = tuple(map(lobby._addr,(pri,owner,owner.Pawn)))
    pawn = guest_pawn(pc,guest)
    if (pawn is None or not all(guest) or not dist(_xyz(pawn.Velocity),(0,0,0))<8
            or not teleport._vector(_xyz(pawn.Location))):
        return
    host = tuple(map(lobby._addr,(pc,pc.Pawn,world,world.CommittedPersistentLevel,world.GRI)))
    if all(host):
        return host,guest,_xyz(pawn.Location)


def _token(point):
    return point.key,tuple(point.position),tuple(point.landing)


class Guests:
    """Use controller identity, never a name, player number, or supplied position."""
    available = False

    def __init__(self):
        self._last = {}
        self._lists = {}
        self._session = None
        self._next = 0.

    def receive(self,get_pc,owner,text,session,submit):
        if not session or type(text) is not str or len(text)>16:
            return False
        match = _COMMAND.fullmatch(text)
        if not match:
            return False
        try:
            pc = get_pc()
            if pc==owner or pc.WorldInfo.NetMode!=2 or owner.WorldInfo!=pc.WorldInfo:
                return False
            if session is not self._session:
                self.__init__()
                self._session = session
            now = monotonic()
            key = lobby._addr(owner)
            self._last = {k:v for k,v in self._last.items() if v>now}
            if key in self._last or now<self._next:
                return True
            self._last[key] = now+1.5
            self._next = now+.5
            snapshot = _check(pc,owner,session)
            if not snapshot:
                _tell(owner,"Fermati a piedi, fuori dai menu e dai duelli. Poi riprova.")
                return True
            host,guest,origin = snapshot
            action = (match[1] or "quick").lower()
            self._lists = {k:v for k,v in self._lists.items() if v[0]>now and v[1]==host}
            selected = ()
            if action.isdecimal():
                options = self._lists.pop(guest,None)
                if options is None or int(action) not in options[2]:
                    _tell(owner,"Selezione non valida o scaduta. Scrivi !tp lista.")
                    return True
                selected = options[2][int(action)]
            else:
                self._lists.pop(guest,None)
            if not submit(Request(session,now,host,guest,origin,action,selected)):
                _tell(owner,"Host occupato. Riprova fra qualche secondo.")
            return True
        except Exception:
            return False

    def finish(self,get_pc,job,points):
        if self._session is not job.session or not 0<=monotonic()-job.when<6.:
            return
        try:
            pc = get_pc()
            pawn = guest_pawn(pc,job.guest)
            if pawn is None:
                return
            owner = pawn.Controller
            snapshot = _check(pc,owner,job.session)
            if (not snapshot or snapshot[:2]!=(job.host,job.guest)
                    or dist(snapshot[2],job.origin)>=100):
                return
            ready = [p for p in points if type(p) is teleport.Point and p.allowed and not p.notice
                     and p.kind!="Passaggio di Tannis" and teleport._vector(p.landing)]
            if job.selected:
                ready = [p for p in ready if _token(p)==job.selected]
                if len(ready)!=1:
                    _tell(owner,"Destinazione cambiata. Scrivi !tp lista.")
                    return
            ready.sort(key=lambda p:(p.category!="objective",p.distance,p.key))
            objectives = [p for p in ready if p.category=="objective"]
            if job.action=="quick" and len(objectives)==1:
                ready = objectives
            elif not job.selected:
                return self._offer(owner,job,ready)
            # The destination only comes from the host's fresh read-only scan.
            # Normal UE3 collision handling can reject the move. No raw writes.
            dest = copy(pawn.Location)
            dest.X,dest.Y,dest.Z = ready[0].landing
            if pawn.SetLocation(dest) is not True:
                _tell(owner,"Arrivo occupato o non raggiungibile.")
                return
            if guest_pawn(pc,job.guest)==pawn and dist(_xyz(pawn.Location),ready[0].landing)<150:
                owner.ClientSetLocation(pawn.Location,owner.Rotation)
                _tell(owner,"Teletrasporto eseguito.")
        except Exception:
            # Do not repeat a native call with an unknown outcome.
            return

    def _offer(self,owner,job,points):
        page = int(job.action[-1]) if job.action.startswith("lista ") else 1
        start = (page-1)*_PAGE
        shown = points[start:start+_PAGE]
        if not shown:
            _tell(owner,"Nessun arrivo verificato. Riprova a piedi con !tp lista.")
            return
        self._lists[job.guest] = (monotonic()+_TTL,job.host,
                                  {i:_token(p) for i,p in enumerate(shown,start+1)})
        text = "Scrivi !tp N entro 35 s."
        if start+_PAGE<len(points) and page<9:
            text += f" Altre mete con !tp lista {page+1}."
        _tell(owner,text)
        for i,p in enumerate(shown,start+1):
            label = "".join(c for c in p.label if c.isalnum() or c in " .,-'()")[:63]
            _tell(owner,f"{i} - {label} ({p.distance} unita)")
