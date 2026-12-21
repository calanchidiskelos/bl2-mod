"""Accept one selected, advertised side quest via the local BL2 controller.

Only accept() runs on the game thread. No SDK object crosses the queue. A
successful call is not a receipt: confirmed() must observe the journal change.
"""
from dataclasses import dataclass

import bl2_sdk
from deathtrap import PatchError
import mission_map
import mission_offer
import solo_bl2 as live


_STALE = "L’offerta è cambiata. Aggiorna le missioni e scegli di nuovo."
_SESSION = "Partita cambiata. Riapri le missioni in singolo o da host."
_UNAVAILABLE = "Accettazione a distanza non disponibile. Apri la proposta nel gioco."
_ERRORS = live._ERRORS + (LookupError,TypeError,RuntimeError,ReferenceError)
_SOURCES = {"WillowAIPawn":"Personaggio", "WillowInteractiveObject":"Bacheca"}


@dataclass(frozen=True)
class Ticket:
    quest: bl2_sdk.Quest
    identity: tuple
    source: int
    kind: str
    tracker: int
    indices: tuple

    @property
    def title(self):
        return self.quest.title

    @property
    def mission(self):
        return self.quest.mission


def _check(condition,message=_STALE):
    if not condition:
        raise PatchError(message)


def _session(data):
    _check(data.get("role") in ("solo","host") and data.get("folder"),_SESSION)
    return live._session(data["folder"])


def _context(s,data,quest):
    identity,_ = bl2_sdk.context(s,data)
    _,pc,_,world,gri = identity
    tracker = mission_offer._identity(s,s._uint(gri+0x354),"MissionTracker")
    mission_offer._identity(s,quest.mission,"MissionDefinition")
    _check(mission_offer._name(s,quest.mission)==quest.title)
    indices = tuple(s._uint(ptr+0x20) for ptr in (pc,world,gri,tracker,quest.mission))
    return identity,tracker,indices


def _selection(s,data,quest):
    _check(type(quest) is bl2_sdk.Quest and not quest.dialog and quest.mission)
    identity,tracker,indices = _context(s,data,quest)
    matches = [m for m in mission_map.available(s,identity[1:4])
               if m.level==identity[0][1] and m.mission==quest.mission
               and m.title==quest.title and m.more==quest.more
               and bl2_sdk._key(s,identity,m)==quest.key]
    _check(len(matches)==1)
    actor = matches[0].source
    kind = s._class(actor)
    _check(kind in _SOURCES and _SOURCES[kind]==quest.source)
    # The key includes the source and mission object indices. A moving actor's
    # distance is deliberately not part of the selection.
    _check(_context(s,data,quest)==(identity,tracker,indices),_SESSION)
    return Ticket(quest,identity,actor,kind,tracker,indices)


def prepare(data,quest):
    """Validate the current marker before requesting a save backup."""
    try:
        with _session(data) as s:
            return _selection(s,data,quest)
    except PatchError:
        raise
    except _ERRORS:
        raise PatchError(_STALE) from None


def _find(sdk,kind,address):
    # Use existing Unreal wrappers only. Never construct an object from an
    # address or load an inactive package to satisfy an old selection.
    found = None
    for obj in sdk.find_all(kind):
        if obj._get_address()==address:
            _check(found is None and obj.Class.Name==kind)
            found = obj
    _check(found is not None)
    return found


def _native_tracker(pc,ticket):
    level,controller,pawn,world,gri = ticket.identity
    _check(pc._get_address()==controller and pc.Pawn._get_address()==pawn,_SESSION)
    info = pc.WorldInfo
    _check(info._get_address()==world and info.CommittedPersistentLevel._get_address()==level[1]
           and info.GRI._get_address()==gri,_SESSION)
    tracker = info.GRI.MissionTracker
    _check(tracker._get_address()==ticket.tracker,_SESSION)
    return tracker


def accept(data,ticket,pc,sdk):
    """Game thread only. Resolve the exact NPC or board, then ask BL2 once."""
    try:
        _check(type(ticket) is Ticket)
        with _session(data) as s:
            _check(_selection(s,data,ticket.quest)==ticket)
            tracker = _native_tracker(pc,ticket)
            mission = _find(sdk,"MissionDefinition",ticket.mission)
            actor = _find(sdk,ticket.kind,ticket.source)
            _check(tracker.CanStartMission(mission) is True,
                   "BL2 non consente di iniziare questa missione adesso.")
            _check(pc.IsEligibleForMission(mission,tracker) is True,
                   "Il personaggio non soddisfa i requisiti della missione.")
            # Eligibility callbacks can run game logic. Reacquire the live
            # marker and controller before the one operation with effects.
            _check(_selection(s,data,ticket.quest)==ticket)
            _native_tracker(pc,ticket)
            _check(mission._get_address()==ticket.mission and actor._get_address()==ticket.source
                   and actor.WorldInfo._get_address()==ticket.identity[3] and not actor.bDeleteMe)
            try:
                pc.AcceptMission(mission,actor)
            except Exception:
                raise PatchError("Accettazione non confermata. Controlla il diario prima di riprovare.") from None
    except PatchError:
        raise
    except _ERRORS:
        raise PatchError(_UNAVAILABLE) from None


def confirmed(data,ticket):
    """A marker may disappear without the mission being accepted."""
    try:
        _check(type(ticket) is Ticket)
        with _session(data) as s:
            expected = ticket.identity,ticket.tracker,ticket.indices
            _check(_context(s,data,ticket.quest)==expected,_SESSION)
            status = mission_offer.journal(s,ticket.identity[3]).get(ticket.mission)
            _check(_context(s,data,ticket.quest)==expected,_SESSION)
            # Active, required objectives complete, ready to turn in, complete.
            return bool(status and status[0] in (1,2,3,4))
    except PatchError:
        raise
    except _ERRORS:
        raise PatchError("Diario non leggibile. Controlla la missione in BL2.") from None
