"""Session-only BL2 gameplay mutes. Called on the game thread."""
from copy import copy
from time import monotonic

from .session_tools import connections_ready


_INTERVAL = 2.
_WAIT = "Chat vocale · attendo una sessione host valida."
_PARTIAL = "Chat vocale · filtro non confermato per tutti. Riprovo."
_RESTORE = "Chat vocale · ripristino non confermato. Riprovo."
_OFF = "Chat vocale · filtro della mod disattivato."
_ALONE = "Chat vocale · filtro pronto, in attesa di ospiti."


def _addr(obj):
    value = obj._get_address()
    if type(value) is not int or value<=0:
        raise ValueError
    return value


def _uid(net):
    # BL2's UniqueNetId contains the UE3 QWord plus a platform-specific
    # payload. Never manufacture an ID or pass just the QWord to the game.
    value = net.Uid
    if type(value) is int:
        a,b = value & 0xffffffff,value >> 32
    else:
        a,b = value.A,value.B
    if (type(a) is not int or type(b) is not int or not (a or b)
            or not all(-0x80000000<=word<=0xffffffff for word in (a,b))):
        raise ValueError
    # Static byte arrays are tuples in pyunrealsdk.
    shift = net.ShiftId
    if len(shift)!=16:
        raise ValueError
    return a & 0xffffffff,b & 0xffffffff,bytes(shift)


def _overlap(left,right):
    # SHiFT peers can share the UE3 QWord. It only disambiguates peers
    # without a SHiFT identity, and only if the QWords are different.
    if any(left[2]) and any(right[2]):
        return left[2]==right[2]
    return left[:2]==right[:2]


def _entry(items,uid):
    match = None
    for item in items:
        value = _uid(item)
        if _overlap(value,uid):
            if value!=uid or match is not None:
                raise ValueError
            match = item
    return match


def _contains(items,uid):
    return _entry(items,uid) is not None


def _member(pc,world):
    pri = pc.PlayerReplicationInfo
    if (pc.Class.Name!="WillowPlayerController" or pc.bDeleteMe or pc.WorldInfo!=world
            or pri.Class.Name!="WillowPlayerReplicationInfo" or pri.Owner!=pc
            or pri.WorldInfo!=world or pri.bDeleteMe or pri.bIsInactive or pri.bFromPreviousLevel
            or pri.bIsSpectator or pri.bOnlySpectator or pri.bBot):
        raise ValueError
    return _addr(pc),_addr(pri),_uid(pri.UniqueId)


def _ready(pc,world):
    # A completed voice handshake alone does not mean the character is in
    # the world yet. Do not require a nonzero ping, a particular team or level.
    pri,pawn = pc.PlayerReplicationInfo,pc.Pawn
    player = getattr(pc,"Player",None)
    return (pc.bHasVoiceHandshakeCompleted is True and not pc.bReturningToMenu
            and not getattr(pc,"bIsInHolding",False) and pri.bSaveGameLoaded and not pri.bIsSaving
            and pawn is not None and not pawn.bDeleteMe and pawn.WorldInfo==world
            and pawn.Controller==pc and player is not None and getattr(player,"Actor",pc)==pc)


def _roster(pc):
    world = pc.WorldInfo
    game,gri = world.Game,world.GRI
    if (game.Class.Name!="WillowCoopGameInfo" or not 1<=len(gri.PRIArray)<=6
            or pc.bReturningToMenu or not connections_ready(world,world.GRI.PRIArray) or (world.NetMode==0 and game.NumPlayers!=1)):
        raise ValueError
    host = _member(pc,world)
    members = {}
    for pri in gri.PRIArray:
        owner = pri.Owner
        key = _member(owner,world)
        if (owner.PlayerReplicationInfo!=pri or any(_overlap(key[2],uid) for uid in members)
                or any(key[0]==k[0] or key[1]==k[1] for k,_ in members.values())):
            raise ValueError
        members[key[2]] = key,owner
    if members[host[2]][0]!=host:
        raise ValueError
    return (_addr(world),_addr(game),_addr(gri),host),members


class Voice:
    """Only the receiving controller owns each directional mute.

    Keep only immutable identity values. Re-fetch the actual UniqueNetId from
    the current roster before every call. Leave manual and prior mutes alone.
    """
    def __init__(self):
        self._next = 0.
        self._enabled = False
        self._session = None
        self._owned = set()
        self._unlinked = set()
        self._status = None

    def _change(self,status):
        if status!=self._status:
            self._status = status
            return status

    def _ready_ids(self,world,members):
        # BL2 can supply a QWord before SHiFT fills in the remaining bytes.
        # Accept a QWord-only player after two consistent polls. Keep only the
        # current roster's immutable keys, never a controller or a native ID.
        unlinked,ready = set(),set()
        for key,pc in members.values():
            if not _ready(pc,world):
                continue
            if not any(key[2][2]):
                unlinked.add(key)
                if key not in self._unlinked:
                    continue
            ready.add(key[2])
        self._unlinked = unlinked
        return ready

    def _filtered(self,members,ready):
        # The steady-state check crosses the SDK boundary once per list,
        # not once per direction. Revalidate live objects before any write.
        result = set()
        for key,pc in members.values():
            if key[2] not in ready:
                continue
            try:
                filtered = {_uid(item) for item in pc.VoicePacketFilter}
                gameplay = {_uid(item) for item in pc.GameplayVoiceMuteList}
            except Exception:
                continue
            for uid in ready.intersection(filtered):
                if uid not in gameplay:
                    self._owned.discard((key,uid))
                result.add((key,uid))
        return result

    def _pair(self,world,receiver,sender,enable):
        key,pc = receiver
        other,source = sender
        uid = other[2]
        pair = key,uid
        if not enable and pair not in self._owned:
            return True
        if (not connections_ready(world,world.GRI.PRIArray) or _member(pc,world)!=key or _member(source,world)!=other
                or pc.PlayerReplicationInfo not in world.GRI.PRIArray
                or source.PlayerReplicationInfo not in world.GRI.PRIArray
                or not _ready(pc,world) or not _ready(source,world)):
            return False
        gameplay = _contains(pc.GameplayVoiceMuteList,uid)
        filtered = _contains(pc.VoicePacketFilter,uid)
        if not gameplay:
            self._owned.discard(pair)
        if enable:
            if filtered:
                return True
            if ((gameplay and pair not in self._owned) or _contains(pc.VoiceMuteList,uid)
                    or _contains(source.VoiceMuteList,key[2])):
                return False
            # The native function updates its lists and notifies the client.
            # Record even an insertion followed by a failed client notification.
            try:
                pc.GameplayMutePlayer(source.PlayerReplicationInfo.UniqueId)
            finally:
                if _contains(pc.GameplayVoiceMuteList,uid):
                    self._owned.add(pair)
            return pair in self._owned and _contains(pc.VoicePacketFilter,uid)
        if gameplay:
            # UE3 removes only the gameplay entry and checks both personal
            # mute lists before allowing voice packets through again.
            _entry(pc.VoiceMuteList,uid)
            _entry(source.VoiceMuteList,key[2])
            pc.GameplayUnmutePlayer(source.PlayerReplicationInfo.UniqueId)
            if _contains(pc.GameplayVoiceMuteList,uid):
                return False
            self._owned.discard(pair)
        return True

    def _departed(self,world,members,ready):
        # The owner can outlive its peer. Take the native value directly
        # from our gameplay entry, not a stale PRI or a newly built net ID.
        for pair in tuple(self._owned):
            key,uid = pair
            if uid in members:
                continue
            pc = members[key[2]][1]
            if (key[2] not in ready or not connections_ready(world,world.GRI.PRIArray) or _member(pc,world)!=key or not _ready(pc,world)
                    or any(_overlap(active,uid) for active in members)):
                continue
            item = _entry(pc.GameplayVoiceMuteList,uid)
            if item is not None:
                _entry(pc.VoiceMuteList,uid)
                pc.GameplayUnmutePlayer(copy(item))
                if _contains(pc.GameplayVoiceMuteList,uid):
                    continue
            self._owned.discard(pair)

    def update(self,get_pc,enabled):
        enabled = enabled is True
        if not enabled and not self._enabled and not self._owned:
            return
        now = monotonic()
        if self._enabled==enabled and now<self._next:
            return
        self._next,self._enabled = now+_INTERVAL,enabled
        if not enabled and not self._owned:
            self._session = None
            self._unlinked.clear()
            return self._change(_OFF)
        try:
            pc = get_pc()
            session,members = _roster(pc)
            if self._session!=session:
                self._owned.clear()
                self._unlinked.clear()
                self._session = session
            # Never call into a departed controller.
            active = {key for key,_ in members.values()}
            self._owned = {pair for pair in self._owned if pair[0] in active}
            ready = self._ready_ids(pc.WorldInfo,members)
            filtered = self._filtered(members,ready) if enabled and len(members)>1 else set()
            ok = True
            for receiver in members.values():
                for sender in members.values():
                    pair = receiver[0],sender[0][2]
                    if receiver[0]==sender[0] or pair in filtered or (not enabled and pair not in self._owned):
                        continue
                    if receiver[0][2] not in ready or sender[0][2] not in ready:
                        ok = False
                        continue
                    try:
                        if not self._pair(pc.WorldInfo,receiver,sender,enabled):
                            ok = False
                    except Exception:
                        ok = False
            if not enabled:
                self._departed(pc.WorldInfo,members,ready)
                if not ok or self._owned:
                    return self._change(_RESTORE)
                self._session = None
                self._unlinked.clear()
                return self._change(_OFF)
            if not ok:
                return self._change(_PARTIAL)
            if len(members)==1:
                return self._change(_ALONE)
            return self._change(f"Chat vocale · filtro verificato sull’host per {len(members)} giocatori.")
        except Exception:
            self._unlinked.clear()
            return self._change(_WAIT if enabled else _RESTORE)
