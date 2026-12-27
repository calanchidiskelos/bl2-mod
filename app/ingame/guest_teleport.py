"""Optional host-side travel requested by a stock BL2 chat command."""
from copy import copy
from dataclasses import dataclass
from math import dist
import re
from time import monotonic

import teleport
import travel_floor
from . import lobby
from .coop import guest_pawn, respawning, valid_size


_FILTERS = {"quest":"objective","echo":"echo","fast":"fast","exit":"exit","ride":"ride"}
_COMMAND = re.compile(r"!tp(?: (help|go|next|prev|team(?: [123])?|(?:list|"+"|".join(_FILTERS)
                      +r")(?: [1-9][0-9]{0,2})?|[1-9][0-9]{0,2}))?",re.ASCII|re.I)
_HELP = ("!tp go | !tp list | !tp quest | !tp team",
         "!tp echo | !tp fast | !tp exit | !tp ride",
         "!tp N | !tp next | !tp prev | !tp list 2")
_TTL = 35.
_PAGE = 2
_LABELS = {"obiettivo attivo":"Objective", "consegna":"Turn in", "consegna missione":"Turn in quest",
           "uscita":"Exit", "uscita a piedi":"Exit", "viaggio rapido":"Fast travel",
           "echo perduta":"Lost ECHO","registrazione echo":"ECHO log","registratore echo":"ECHO recorder",
           "appunti di tannis":"Tannis' notes","notiziario":"News"}
_REPLIES = {
    "wait":"Checking destination. Stand still on foot.",
    "busy":"Host busy. Try again in a few seconds.",
    "blocked":"Session changed. Use !tp list.",
    "menu":"Close the menu and try again.",
    "movie":"Wait for the cutscene to end.",
    "inputs":"Wait for the game to unlock your controls.",
    "duel":"Wait for the duel to end.",
    "travel":"Game paused or changing maps. Please wait.",
    "saving":"Saving. Try again in a few seconds.",
    "trade":"Finish trading before teleporting.",
    "injured":"Wait until you revive or respawn.",
    "respawn":"Wait for respawn to finish. Try again on foot.",
    "camera":"Stand still on foot and retry after respawn.",
    "foot":"Exit your vehicle and stand on the ground.",
    "moving":"Stand still on foot and try again.",
    "expired":"Request expired. Try again.",
    "selection":"Invalid or expired choice. Use !tp list.",
    "changed":"Destination changed. Use !tp list.",
    "empty":"No destinations here. Use !tp help.",
    "first":"Already on the first page.",
    "last":"Already on the last page.",
    "alone":"No teammate standing still. Retry !tp team.",
    "stale":"Teammate moved or left. Use !tp team.",
    "near":"You are already near that teammate.",
    "joined":"Teleported near your teammate.",
    "scan":"Scan failed. Try again.",
    "collision":"Destination blocked or out of reach.",
    "weapon":"Equip a weapon and try again.",
    "done":"Teleported.",
    "adjusted":"Teleported to a clear spot nearby.",
    "floor":"No safe spot near the marker. Move closer.",
    "approach":"Near the marker. Continue on foot.",
    "error":"Teleport unconfirmed. Check before retrying.",
}
_NOTES = {
    "wait":"Cerco le destinazioni. Resta fermo a piedi.",
    "busy":"Host occupato. Riprova fra qualche secondo.",
    "blocked":"Partita o personaggio cambiato.",
    "menu":"BL2 segnala un menu aperto. Chiudilo e riprova.",
    "movie":"Scena di gioco in corso. Attendi la fine della scena.",
    "inputs":"BL2 ha bloccato i comandi. Riprova quando sono attivi.",
    "duel":"Duello in corso o in attesa. Riprova alla fine.",
    "travel":"La partita è in pausa o sta cambiando mappa. Attendi.",
    "saving":"Salvataggio in corso. Attendi qualche secondo.",
    "trade":"Scambio in corso. Chiudilo prima del salto.",
    "injured":"Attendi la rianimazione o il rientro in partita.",
    "respawn":"Personaggio in attesa di rientro o rianimazione.",
    "camera":"Visuale di rientro cambiata o personaggio a piedi non confermato.",
    "foot":"Scendi dal veicolo e attendi di essere a terra.",
    "moving":"Ti sei mosso. Fermati a piedi e riprova.",
    "expired":"Richiesta scaduta. Riprova.",
    "selection":"Selezione non valida o scaduta.",
    "changed":"Destinazione cambiata.",
    "empty":"Nessun arrivo in questa lista.",
    "first":"Prima pagina già visualizzata.",
    "last":"Ultima pagina già visualizzata.",
    "alone":"Nessun compagno disponibile.",
    "stale":"Il compagno si è mosso o non è più disponibile.",
    "near":"Sei già vicino a questo compagno.",
    "joined":"Teletrasporto eseguito vicino al compagno.",
    "scan":"Verifica delle destinazioni non riuscita. Riprova.",
    "collision":"Arrivo occupato o non raggiungibile.",
    "weapon":"Arrivo occupato o non verificato. Equipaggia un’arma e riprova.",
    "done":"Teletrasporto eseguito.",
    "adjusted":"Teletrasporto eseguito in un punto libero vicino all’arrivo.",
    "floor":"Nessun arrivo sicuro alla quota del rombo. Avvicinati a piedi e riprova.",
    "approach":"Arrivo verificato vicino al rombo. Prosegui a piedi.",
    "error":"Operazione non confermata. Controlla la partita prima di riprovare.",
    "off":"Funzione disattivata.",
    "hook":"Errore nella lettura del comando.",
    "format":"Formato non riconosciuto.",
    "session":"Sessione o giocatore cambiato.",
    "failed":"Risposta privata non inviata.",
    "list":"Elenco inviato al giocatore.",
    "refused":"BL2 ha rifiutato il punto di arrivo.",
    "no_spot":"Nessun punto alternativo verificato.",
    "alt_refused":"BL2 ha rifiutato anche il punto alternativo.",
    "unknown":"Esito di TeleportPlayer non riconosciuto. Nessun altro tentativo.",
    "probe_ok":"Verifica host riuscita. TeleportPlayer disponibile, spazio e terreno confermati.",
    "probe_ground":"Verifica host. Terreno non confermato sotto il personaggio.",
    "probe_size":"Verifica host. Personaggio non fermo a piedi o dimensioni non disponibili.",
    "probe_space":"Verifica host. Spazio non confermato da FindSpot.",
    "probe_api":"Verifica host. Comandi di movimento o verifica non disponibili.",
    "ally_spot":"Nessun punto libero con terreno verificato vicino al compagno.",
    "confirmed":"Posizione confermata dal server.",
    "restored":"Terminata la modalità cinematografica attivata dal salto.",
    "controls_ok":"Dopo il salto il personaggio è visibile e i comandi sono attivi sul server.",
    "controls_locked":"Dopo il salto BL2 segnala ancora un blocco dei comandi o della visuale.",
    "controls_unknown":"Controllo dei comandi dopo il salto non disponibile.",
}


class _Blocked(Exception):
    def __init__(self,reason):
        self.reason = reason


@dataclass(frozen=True)
class _Ally:
    identity: tuple
    position: tuple
    size: tuple


@dataclass(frozen=True)
class Request:
    session: tuple
    when: float
    host: tuple
    guest: tuple
    origin: tuple
    action: str
    kismet: tuple
    selected: tuple | _Ally = ()
    respawn_camera: bool = False


@dataclass(frozen=True)
class _Page:
    expires: float
    host: tuple
    choices: dict
    kind: str
    number: int
    pages: int


def _parse(text):
    if (type(text) is str and len(text)<=32 and text.isascii()
            and text.replace("\t"," ").isprintable()):
        match = _COMMAND.fullmatch(" ".join(text.split()))
        if match:
            return (match[1] or "help").lower()


def _xyz(vector):
    return vector.X,vector.Y,vector.Z


def _check(pc,owner,session):
    if pc==owner or lobby._identity(pc)[:4]!=session[0]:
        return
    world = pc.WorldInfo
    members = lobby._members(pc)
    if (world.NetMode!=2 or not valid_size(pc,len(members)) or pc.Pawn is None
            or pc.Pawn.Class.Name!="WillowPlayerPawn" or pc.Pawn.Controller!=pc
            or pc.Pawn.bDeleteMe or pc.Pawn.WorldInfo!=world):
        return
    if (not world.CommittedPersistentLevel or len(world.PreparingLevelNames) or pc.IsPaused()
            or pc.bReturningToMenu or owner.bReturningToMenu or world.Game.TravelCountdownInProcess()
            or world.Game.TravelPostCountdownInProcess()):
        raise _Blocked("travel")
    if any(world.GRI.PotentialDuels) or any(world.GRI.ActiveDuels):
        raise _Blocked("duel")
    pri = owner.PlayerReplicationInfo
    if pri not in members or pri.Owner!=owner or not pri.bSaveGameLoaded:
        return
    if pri.bIsSaving:
        raise _Blocked("saving")
    if pri.InjuredState or pri.InjuredDeadState:
        raise _Blocked("injured")
    if owner.TradeManager is not None:
        raise _Blocked("trade")
    if pri.bGFxMenuOpen:
        raise _Blocked("menu")
    if owner.Pawn is not None and owner.Pawn.Class.Name!="WillowPlayerPawn":
        raise _Blocked("foot")
    guest = tuple(map(lobby._addr,(pri,owner,owner.Pawn)))
    pawn = guest_pawn(pc,guest)
    if pawn is None or not all(guest) or not teleport._vector(_xyz(pawn.Location)):
        return
    if not dist(_xyz(pawn.Velocity),(0,0,0))<8:
        raise _Blocked("moving")
    host = tuple(map(lobby._addr,(pc,pc.Pawn,world,world.CommittedPersistentLevel,world.GRI)))
    if all(host):
        return host,guest,_xyz(pawn.Location)


def _token(point):
    return (point.key,tuple(point.position),tuple(point.landing),point.probe,point.barriers,
            point.radius,point.objective)


def _kismet(pc,owner):
    # This flag can outlive a cutscene (e.g. Tundra Express). Never write it.
    return pc.bKismetEnabledCinematicMode,owner.bKismetEnabledCinematicMode


def _respawn_camera(owner):
    # This controller flag can persist after the player's body is back in play.
    # Observe it only. The pawn and PRI describe an actual respawn.
    return bool(getattr(owner,"bAwaitingRespawnDontSetCinematicMode",False))


def _scene(pc,owner,pawn,job,*,after_jump=False):
    """Exclude live scenes and changes during the request, including the native jump."""
    if pc.IsLoadingMoviePlaying():
        return "travel"
    # The jump itself can end the sender's stale flag. Never tolerate a
    # newly asserted flag or a change on the host during a guest-only move.
    flags = _kismet(pc,owner)
    cleared = after_jump and job.kismet[1] and flags==(job.kismet[0],False)
    if (pc.bCinematicMode or (flags!=job.kismet and not cleared)
            or pc.IsMissionMoviePlaying() or pc.IsAnyBinkMoviePlaying()
            or any(getattr(body,"bUnderMatineeControl",False) or getattr(body,"bUnderMatineeAnimControl",False)
                   for body in (pc.Pawn,pawn))):
        return "movie"
    if owner.CurrentThirdPersonMovie is not None or owner.bViewingThirdPersonMenu or pawn.bViewingThirdPersonMenu:
        return "menu"
    if respawning(owner,pawn):
        return "respawn"
    camera = _respawn_camera(owner)
    # Never release a cinematic lock if this flag first appeared during
    # the request. Movement physics may change inside TeleportPlayer itself.
    if (camera and not job.respawn_camera) or (not after_jump and job.respawn_camera
                                               and (not camera or not _walking(pawn))):
        return "camera"


def _ready(pc,owner,pawn,job):
    reason = _scene(pc,owner,pawn,job)
    if reason:
        raise _Blocked(reason)
    if owner.bCinematicMode:
        raise _Blocked("movie")
    if not _free(owner,pawn):
        raise _Blocked("inputs")


def _inputs(owner):
    # BL2 counts nested input blocks. Never clear the counters directly.
    return owner.bIgnoreMoveInput,owner.bIgnoreLookInput,owner.bIgnoreButtonInput


def _free(owner,pawn):
    return not owner.bCinematicMode and not pawn.bHidden and _inputs(owner)==(0,0,0)


def _walking(pawn):
    physics = pawn.Physics
    physics = getattr(physics,"value",physics)
    if (isinstance(physics,bool) or physics!=1 or getattr(pawn,"DrivenVehicle",None) is not None
            or not dist(_xyz(pawn.Velocity),(0,0,0))<8):
        return
    height,radius = pawn.GetCollisionHeight(),pawn.GetCollisionRadius()
    if 35<=height<=140 and 20<=radius<=70:
        return height,radius


def _ally(pc,owner,pri):
    """No SDK objects, player names or list indexes survive as authorization."""
    try:
        target = pri.Owner
        if (pri==owner.PlayerReplicationInfo or target==owner or pri.Class.Name!="WillowPlayerReplicationInfo"
                or not pri.bSaveGameLoaded or pri.bIsSaving or pri.bGFxMenuOpen
                or pri.InjuredState or pri.InjuredDeadState or target.bReturningToMenu
                or target.TradeManager is not None or target.PlayerReplicationInfo!=pri
                or target.Class.Name!="WillowPlayerController" or target.WorldInfo!=pc.WorldInfo
                or target.bDeleteMe or (target==pc)!=(pri==pc.PlayerReplicationInfo)):
            return
        pawn = target.Pawn
        if (pawn is None or pawn==owner.Pawn or pawn.Class.Name!="WillowPlayerPawn" or pawn.bDeleteMe
                or pawn.Controller!=target or pawn.PlayerReplicationInfo!=pri
                or pawn.WorldInfo!=pc.WorldInfo or pawn.InjuredState or respawning(target,pawn)
                or not pawn.GetHealth()>0):
            return
        identity = tuple(map(lobby._addr,(pri,target,pawn)))
        position,size = _xyz(pawn.Location),_walking(pawn)
        if all(identity) and size and teleport._vector(position):
            return _Ally(identity,position,size)
    except Exception:
        # A departing or partially loaded teammate must not hide map destinations.
        return


def _allies(pc,owner):
    # Ally IDs 91-95 are reserved across all pages and filters.
    number = 91
    for pri in lobby._members(pc):
        if pri==owner.PlayerReplicationInfo:
            continue
        host = pri==pc.PlayerReplicationInfo
        if not host:
            number += 1
        token = _ally(pc,owner,pri)
        if token is None:
            continue
        name = getattr(pri,"PlayerName","")
        clean = "".join(c for c in name[:64] if c.isalnum() or c in " ._-").strip()[:16] if type(name) is str else ""
        yield (91 if host else number), ("Host "+clean if host else clean or "Teammate").strip(), token


def _resolve(pc,owner,selected):
    for pri in lobby._members(pc):
        if lobby._addr(pri)==selected.identity[0]:
            live = _ally(pc,owner,pri)
            if (live and live.identity==selected.identity and live.size==selected.size
                    and dist(live.position,selected.position)<16):
                return live


def _impact(pawn,start,end):
    """Use the scripted test ray. Indexed UE3 Trace/FastTrace can return defaults via the SDK."""
    weapon = getattr(pawn,"Weapon",None)
    if weapon is None:
        return
    result = weapon.CalcWeaponFire(StartTrace=start,EndTrace=end,bTestTrace=True)
    if isinstance(result,tuple) and result:
        return result[0]


def _clear(pawn,start,end,target=None):
    hit = _impact(pawn,start,end)
    return hit is not None and (hit.HitActor is None or
                                (target is not None and lobby._addr(hit.HitActor)==target.identity[2]))


def _ground(pawn,start,depth):
    """A passing actor is not a landing surface, even when a test ray hits it."""
    end = copy(start)
    end.Z -= depth
    hit = _impact(pawn,start,end)
    if hit is None or hit.HitActor is None:
        return
    body = hit.HitActor
    if (body!=pawn.WorldInfo and not (getattr(body,"bWorldGeometry",False)
                                      and body.WorldInfo==pawn.WorldInfo and not body.bDeleteMe)):
        return
    pos = hit.HitLocation
    if (.9<=hit.HitNormal.Z<=1.01 and dist(_xyz(pos)[:2],_xyz(start)[:2])<2
            and end.Z<=pos.Z<=start.Z):
        return pos.Z


_DIRECTIONS = ((1,0),(-1,0),(0,1),(0,-1),(.707,.707),(-.707,-.707),(-.707,.707),(.707,-.707))


def _supported(pawn,spot,height,radius):
    for x,y in ((0,0),(radius,0),(-radius,0),(0,radius),(0,-radius)):
        edge = copy(spot)
        edge.X,edge.Y = spot.X+x,spot.Y+y
        surface = _ground(pawn,edge,height+32)
        if surface is None or not height-2<=spot.Z-surface<=height+28:
            return False
    return True


def _crosses(point,origin,pos,height,radius):
    for center,extent in point.barriers:
        expanded = extent[0]+radius,extent[1]+radius,extent[2]+height
        if all(abs(x-y)<=size for x,y,size in zip(pos,center,expanded)):
            return True
        hit = travel_floor._entry(center,expanded,origin,pos)
        if hit and abs(hit[2]-center[2])<=expanded[2]:
            return True
    return False


def _at_marker(pc,pawn,point,size):
    """Search locally at the height of this verified objective. No speculative jumps."""
    height,radius = size
    origin = _xyz(pawn.Location)
    bodies = tuple(_xyz(pri.Owner.Pawn.Location) for pri in lobby._members(pc)
                   if pri.Owner.Pawn is not None and pri.Owner.Pawn!=pawn)
    x,y,z = point.position
    extent = copy(pawn.Location)
    extent.X,extent.Y,extent.Z = radius,radius,height
    # Bound the cost on PlayerTick. A new list or a group of markers costs
    # no game-thread probes until the player actually requests a jump.
    deadline = monotonic()+.005
    for extra in (0.,120.,320.,620.):
        gap = 3*radius+20+extra
        if point.radius and gap-12>point.radius:
            break
        for dx,dy in _DIRECTIONS:
            if monotonic()>=deadline:
                return
            ray = copy(extent)
            ray.X,ray.Y,ray.Z = x+dx*gap,y+dy*gap,z+height+80
            surface = _ground(pawn,ray,height+360)
            if surface is None:
                continue
            ray.Z = surface+height+10
            expected = _xyz(ray)
            if abs(ray.Z-z)>200:
                continue
            result = pawn.FindSpot(extent,ray)
            if not isinstance(result,tuple) or len(result)!=2 or type(result[0]) is not bool:
                return
            if not result[0]:
                continue
            spot = result[1]
            pos = _xyz(spot)
            if (not teleport._vector(pos) or dist(pos,expected)>12 or abs(pos[2]-z)>200
                    or (point.radius and dist(pos,point.position)>point.radius)
                    or any(dist(body[:2],pos[:2])<radius+76 for body in bodies)
                    or _crosses(point,origin,pos,height,radius)):
                continue
            # Stop short of the interactive device itself, which can block rays.
            near = copy(spot)
            near.X,near.Y = x+dx*radius,y+dy*radius
            if _clear(pawn,spot,near) and _supported(pawn,spot,height,radius):
                return spot


def _beside(pc,pawn,target,size):
    """Find one walkable berth beside the ally. Never attempt speculative moves."""
    height,radius = size
    tall,wide = target.size
    center = copy(pawn.Location)
    center.X,center.Y,center.Z = target.position
    extent = copy(center)
    extent.X,extent.Y,extent.Z = radius,radius,height
    gap = radius+wide+44.
    floor = center.Z-tall
    for dx,dy in _DIRECTIONS:
        probe = copy(center)
        probe.X,probe.Y,probe.Z = center.X+dx*gap,center.Y+dy*gap,floor+height+32
        z = _ground(pawn,probe,height+64)
        if z is None or abs(z-floor)>24:
            continue
        probe.Z = z+height+10
        expected = _xyz(probe)
        result = pawn.FindSpot(extent,probe)
        if not isinstance(result,tuple) or len(result)!=2 or type(result[0]) is not bool:
            return
        if not result[0]:
            continue
        spot = result[1]
        pos = _xyz(spot)
        if (not teleport._vector(pos) or dist(pos,expected)>12
                or not _clear(pawn,spot,center,target)):
            continue
        # Avoid other party members even if FindSpot only checks world geometry.
        bodies = (getattr(pri.Owner,"Pawn",None) for pri in lobby._members(pc)
                  if lobby._addr(pri)!=target.identity[0])
        if any(p is not None and p!=pawn and dist(_xyz(p.Location)[:2],pos[:2])<radius+76 for p in bodies):
            continue
        # Check the footprint as well as the center to avoid ledges and drops.
        if _supported(pawn,spot,height,radius):
            return spot


def _nearby(pawn,point):
    """Ask UE3 for nearby clearance without moving anyone or changing collision."""
    if not callable(getattr(pawn,"FindSpot",None)):
        return
    height,radius = pawn.GetCollisionHeight(),pawn.GetCollisionRadius()
    if not (35<=height<=140 and 20<=radius<=70):
        return
    extent = copy(pawn.Location)
    extent.X,extent.Y,extent.Z = radius,radius,height
    anchor = copy(pawn.Location)
    anchor.X,anchor.Y,anchor.Z = point.landing
    # UE3 stores a Vector as three floats. Compare proposals to that exact
    # anchor, not to the higher-precision navmesh centroid used by the scan.
    native = _xyz(anchor)
    # A marker may sit just below the available headroom for the guest's
    # cylinder. Probe at most twice. Neither probe performs a teleport.
    for lift in (0.,24.):
        probe = copy(anchor)
        probe.Z += lift
        result = pawn.FindSpot(extent,probe)
        if not isinstance(result,tuple) or len(result)!=2 or type(result[0]) is not bool:
            return
        if not result[0]:
            continue
        spot = result[1]
        pos = _xyz(spot)
        if not teleport._vector(pos):
            return
        if dist(pos,native)<1:
            continue
        # Never shift a reviewed mission route sideways. Only a station can
        # use a nearby berth, still within the bounds of its pedestrian exit.
        if point.category in ("fast","exit"):
            if not (100<=dist(pos,point.position)<=700 and abs(pos[2]-point.position[2])<=300):
                continue
        elif pos[:2]!=native[:2] or pos[2]<native[2]:
            continue
        if (dist(pos,native)>min(120,2*radius+20) or abs(pos[2]-native[2])>48
                or (point.radius and dist(pos,point.position)>point.radius)
                or not _clear(pawn,spot,anchor)):
            continue
        # FindSpot checks free space. Also require walkable world geometry
        # below the proposal, not a pawn or an unsupported drop.
        floor = _ground(pawn,spot,height+130)
        if floor is not None and height-2<=pos[2]-floor<=height+125:
            return spot


class Guests:
    """Use controller identity, never a name, player number, or supplied position."""
    available = False

    def __init__(self):
        self.log = None
        self._last = {}
        self._lists = {}
        self._orders = {}
        self._prune_at = 0.
        self._session = None
        self._next = 0.
        self._off_reported = False
        self._probed = None
        self._arrivals = {}
        self._sending = None

    def _move(self,pc,owner,pawn,job,spot):
        _ready(pc,owner,pawn,job)
        # An on-foot jump within the same map is not a respawn. Suppress
        # NotifyTeleported and the tunnel effect, both of which use travel state.
        try:
            return owner.TeleportPlayer(spot,owner.Rotation,True,True)
        finally:
            # Attribute a lock to this call only inside its synchronous scope.
            # Never change an existing lock or act on a later, unrelated scene.
            if (self._session is job.session and guest_pawn(pc,job.guest)==pawn
                    and owner.bCinematicMode and owner.bCinematicModeHidePlayer and pawn.bHidden
                    and _inputs(owner)==(1,1,1) and not _scene(pc,owner,pawn,job,after_jump=True)):
                current = _check(pc,owner,job.session)
                if current and current[:2]==(job.host,job.guest):
                    # BL2's script restores the pawn and synchronizes controls
                    # and HUD with the owning client. Leave other systems alone.
                    owner.SetCinematicMode(False,True,True,True,True,True,False,False,False,False,False)
                    self.note("restored" if _free(owner,pawn) else "controls_locked")

    def _confirm(self,pc,owner,pawn,job,reply):
        if self._session is not job.session or guest_pawn(pc,job.guest)!=pawn:
            return self.note("session")
        if not _free(owner,pawn) or _scene(pc,owner,pawn,job,after_jump=True):
            self.note("controls_locked")
            return self._reply(pc,owner,"error")
        owner.ClientSetLocation(pawn.Location,owner.Rotation)
        self._arrivals[job.guest] = job.session,monotonic()+.4
        self.note("confirmed")
        self._reply(pc,owner,reply)

    def _prune(self,session,now):
        """Drop at most one guest per cache per pass, without looking up any game objects."""
        self._prune_at = now+.25
        stale = session is None or self._session is not session
        if self._last:
            key = next(iter(self._last))
            if stale or now>=self._last[key]:
                del self._last[key]
        if self._lists:
            key = next(iter(self._lists))
            if stale or now>=self._lists[key].expires:
                del self._lists[key]
            elif len(self._lists)>1:
                # A busy queue can restore an older page behind a newer one.
                self._lists[key] = self._lists.pop(key)
        if self._orders:
            key = next(iter(self._orders))
            if stale or now>=self._orders[key][0]:
                del self._orders[key]

    def service_arrivals(self,get_pc,session):
        """Check arrivals after replication and retire old command data even while idle."""
        if not (self._arrivals or self._last or self._lists or self._orders):
            return
        now = monotonic()
        if now>=self._prune_at:
            self._prune(session,now)
        if not self._arrivals:
            return
        for identity,(stamp,due) in tuple(self._arrivals.items()):
            if stamp is session and now<due:
                continue
            del self._arrivals[identity]
            if stamp is not session or now-due>2:
                continue
            try:
                pc = get_pc()
                if lobby._identity(pc)[:4]!=stamp[0]:
                    continue
                pawn = guest_pawn(pc,identity)
                if pawn is not None:
                    self.note("controls_ok" if _free(pawn.Controller,pawn) else "controls_locked")
            except Exception:
                self.note("controls_unknown")

    def probe(self,get_pc,session):
        """Once per host session on the game thread. Never move the host."""
        if session is self._probed or not session:
            return
        self._probed = session
        try:
            pc = get_pc()
            if lobby._identity(pc)[:4]!=session[0] or not callable(getattr(pc,"TeleportPlayer",None)):
                return self.note("probe_api")
            pawn = pc.Pawn
            size = _walking(pawn)
            if not size:
                return self.note("probe_size")
            height,radius = size
            extent = copy(pawn.Location)
            extent.X,extent.Y,extent.Z = radius,radius,height
            start = copy(pawn.Location)
            start.Z += 8
            fits,spot = pawn.FindSpot(extent,copy(start))
            if fits is not True or dist(_xyz(start),_xyz(spot))>12:
                return self.note("probe_space")
            if getattr(pawn,"Weapon",None) is None:
                return self.note("weapon")
            floor = _ground(pawn,start,height+40)
            self.note("probe_ok" if floor is not None and height-2<=start.Z-floor<=height+36
                      else "probe_ground")
        except Exception:
            self.note("probe_api")

    @staticmethod
    def is_command(text):
        return _parse(text) is not None

    def inactive(self,text):
        if not self._off_reported and self.is_command(text):
            self._off_reported = True
            self.note("off")

    def note(self,reason):
        # Only static diagnostics. No player names, chat contents or SDK errors.
        try:
            if self.log is not None and reason in _NOTES:
                self.log.info("BL2 Mod | Teleport ospiti | "+_NOTES[reason])
        except Exception:
            pass

    def is_reply(self,owner,text):
        # Only trust our own synchronous delivery, never a prefix in player text.
        return self._sending is not None and self._sending==(owner,text)

    def tell(self,pc,owner,message):
        # Target the sender's controller only. Never broadcast through GameInfo.
        text = "BL2 Mod | "+message[:140]
        previous = self._sending
        try:
            self._sending = owner,text
            if owner.TeamMessage(pc.PlayerReplicationInfo,text,"Say",8.) is not False:
                return True
        except Exception:
            pass
        finally:
            self._sending = previous
        try:
            if owner.ClientMessage(text,"Event",4.) is not False:
                return True
        except Exception:
            pass
        self.note("failed")
        return False

    def _reply(self,pc,owner,reason):
        if self.tell(pc,owner,_REPLIES[reason]):
            self.note(reason)

    def receive(self,get_pc,owner,text,session,submit):
        action = _parse(text)
        if not session or action is None:
            return False
        try:
            pc = get_pc()
            if pc==owner or pc.WorldInfo.NetMode!=2 or owner.WorldInfo!=pc.WorldInfo:
                return False
            if session is not self._session:
                self._off_reported = False
                self._last.clear()
                self._lists.clear()
                self._orders.clear()
                self._next = 0.
                self._session = session
            now = monotonic()
            key = lobby._addr(owner)
            self._last = {k:v for k,v in self._last.items() if v>now}
            if key in self._last:
                return True
            self._last[key] = now+1.5
            limited = now<self._next
            if not limited:
                self._next = now+.5
        except Exception:
            self.note("session")
            return False
        try:
            if action=="help":
                # Help does not require standing still, a scan, or a new selection.
                pri = owner.PlayerReplicationInfo
                if (lobby._identity(pc)[:4]==session[0] and pri in lobby._members(pc)
                        and pri.Owner==owner and pri.bSaveGameLoaded):
                    for line in _HELP:
                        if not self.tell(pc,owner,line):
                            break
                return True
            snapshot = _check(pc,owner,session)
            if not snapshot:
                self._reply(pc,owner,"blocked")
                return True
            if limited:
                # A different sender deserves one private reply. Repeated
                # deliveries of that same command still hit the sender limit.
                self._reply(pc,owner,"busy")
                return True
            host,guest,origin = snapshot
            pawn = owner.Pawn
            if respawning(owner,pawn):
                raise _Blocked("respawn")
            camera = _respawn_camera(owner)
            if camera and (not _free(owner,pawn) or not _walking(pawn)):
                raise _Blocked("camera")
            self._lists = {k:v for k,v in self._lists.items() if v.expires>now and v.host==host}
            if action in ("next","prev"):
                page = self._lists.get(guest)
                if page is None:
                    self._reply(pc,owner,"selection")
                    return True
                target = page.number+(1 if action=="next" else -1)
                if not 1<=target<=page.pages:
                    self._reply(pc,owner,"first" if target<1 else "last")
                    return True
                action = f"{page.kind} {target}"
            selected = ()
            options = self._lists.pop(guest,None)
            if action.isdecimal():
                if options is None or int(action) not in options.choices:
                    self._reply(pc,owner,"selection")
                    return True
                selected = options.choices[int(action)]
            queued = submit(Request(session,now,host,guest,origin,action,_kismet(pc,owner),selected,camera))
            if not queued:
                # Only an explicit queue rejection permits retry. Keep the
                # original expiry, identity and destination tokens unchanged.
                if queued is False and options is not None and self._session is session:
                    self._lists[guest] = options
                self._reply(pc,owner,"busy")
            elif selected:
                self._reply(pc,owner,"wait")
        except _Blocked as exc:
            self._reply(pc,owner,exc.reason)
        except Exception:
            self._reply(pc,owner,"error")
        return True

    def finish(self,get_pc,job,points):
        if self._session is not job.session:
            self.note("session")
            return
        owner = None
        try:
            pc = get_pc()
            if pc.WorldInfo.NetMode!=2 or lobby._identity(pc)[:4]!=job.session[0]:
                self.note("session")
                return
            pawn = guest_pawn(pc,job.guest)
            if pawn is None:
                self.note("session")
                return
            owner = pawn.Controller
            if not 0<=monotonic()-job.when<6.:
                return self._reply(pc,owner,"expired")
            snapshot = _check(pc,owner,job.session)
            if not snapshot or snapshot[:2]!=(job.host,job.guest):
                return self._reply(pc,owner,"blocked")
            if dist(snapshot[2],job.origin)>=100:
                return self._reply(pc,owner,"moving")
            if points is None:
                return self._reply(pc,owner,"scan")
            _ready(pc,owner,pawn,job)
            if isinstance(job.selected,_Ally):
                return self._join(pc,owner,pawn,job,snapshot)
            ready = [p for p in points if teleport.probe_candidate(p)
                     or (type(p) is teleport.Point and p.allowed is True and not p.probe and not p.notice
                         and p.kind!="Passaggio di Tannis" and teleport._vector(p.landing))]
            if job.selected:
                ready = [p for p in ready if _token(p)==job.selected]
                if len(ready)!=1:
                    return self._reply(pc,owner,"changed")
            ready.sort(key=lambda p:(p.category!="objective",p.distance,p.key))
            objectives = [p for p in ready if p.category=="objective"]
            if job.action=="go" and len(objectives)==1:
                ready = objectives
            elif not job.selected:
                return self._offer(pc,owner,job,ready)
            if ready[0].probe:
                return self._approach(pc,owner,pawn,job,snapshot,ready[0])
            # The destination only comes from the host's fresh read-only scan.
            # Normal UE3 collision handling can reject the move. No raw writes.
            dest = copy(pawn.Location)
            dest.X,dest.Y,dest.Z = ready[0].landing
            # BL2's scripted controller command runs movement inside UnrealScript.
            # Calling the indexed Actor.SetLocation opcode directly can return
            # False through ProcessEvent without ever attempting the move.
            moved = self._move(pc,owner,pawn,job,dest)
            alternate = None
            if moved is False:
                self.note("refused")
                # Never repeat after even a partial move or a stale session.
                if self._session is not job.session or guest_pawn(pc,job.guest)!=pawn:
                    self.note("session")
                    return
                if _check(pc,owner,job.session)!=snapshot:
                    return self._reply(pc,owner,"error")
                if getattr(pawn,"Weapon",None) is None:
                    return self._reply(pc,owner,"weapon")
                spot = _nearby(pawn,ready[0])
                if spot is None:
                    self.note("no_spot")
                    return self._reply(pc,owner,"collision")
                if (self._session is not job.session or not 0<=monotonic()-job.when<6.
                        or _check(pc,owner,job.session)!=snapshot):
                    return self._reply(pc,owner,"blocked")
                alternate = _xyz(spot)
                moved = self._move(pc,owner,pawn,job,spot)
            if moved is not True:
                if moved is False and _xyz(pawn.Location)==snapshot[2]:
                    self.note("alt_refused")
                    return self._reply(pc,owner,"collision")
                self.note("unknown")
                return self._reply(pc,owner,"error")
            if guest_pawn(pc,job.guest)!=pawn:
                self.note("session")
                return
            if (dist(_xyz(pawn.Location),ready[0].landing)<150
                    and (alternate is None or dist(_xyz(pawn.Location),alternate)<5)):
                return self._confirm(pc,owner,pawn,job,"adjusted" if alternate else "done")
            self._reply(pc,owner,"error")
        except _Blocked as exc:
            self._reply(pc,owner,exc.reason)
        except Exception:
            # Do not repeat a native call with an unknown outcome.
            if owner is None:
                self.note("session")
            else:
                self._reply(pc,owner,"error")

    def _approach(self,pc,owner,pawn,job,snapshot,point):
        size = _walking(pawn)
        if not size:
            return self._reply(pc,owner,"foot")
        if getattr(pawn,"Weapon",None) is None:
            return self._reply(pc,owner,"weapon")
        spot = _at_marker(pc,pawn,point,size)
        if self._session is not job.session or guest_pawn(pc,job.guest)!=pawn:
            return self.note("session")
        if spot is None:
            return self._reply(pc,owner,"floor")
        if (_check(pc,owner,job.session)!=snapshot or _walking(pawn)!=size
                or not 0<=monotonic()-job.when<6.):
            return self._reply(pc,owner,"blocked")
        return self._move_to_spot(pc,owner,pawn,job,snapshot,spot,"approach")

    def _join(self,pc,owner,pawn,job,snapshot):
        target = _resolve(pc,owner,job.selected)
        if target is None:
            return self._reply(pc,owner,"stale")
        if dist(snapshot[2],target.position)<256:
            return self._reply(pc,owner,"near")
        size = _walking(pawn)
        if not size:
            return self._reply(pc,owner,"foot")
        if getattr(pawn,"Weapon",None) is None:
            return self._reply(pc,owner,"weapon")
        spot = _beside(pc,pawn,target,size)
        if self._session is not job.session or guest_pawn(pc,job.guest)!=pawn:
            self.note("session")
            return
        if spot is None:
            self.note("ally_spot")
            return self._reply(pc,owner,"collision")
        if (_check(pc,owner,job.session)!=snapshot or _walking(pawn)!=size
                or not 0<=monotonic()-job.when<6.):
            return self._reply(pc,owner,"blocked")
        if _resolve(pc,owner,job.selected)!=target:
            return self._reply(pc,owner,"stale")
        return self._move_to_spot(pc,owner,pawn,job,snapshot,spot,"joined")

    def _move_to_spot(self,pc,owner,pawn,job,snapshot,spot,reply):
        expected = _xyz(spot)
        moved = self._move(pc,owner,pawn,job,spot)
        if guest_pawn(pc,job.guest)!=pawn:
            self.note("session")
            return
        if moved is False and _xyz(pawn.Location)==snapshot[2]:
            return self._reply(pc,owner,"collision")
        if moved is not True or not dist(_xyz(pawn.Location),expected)<5:
            return self._reply(pc,owner,"error")
        self._confirm(pc,owner,pawn,job,reply)

    def _map_rows(self,job,points,kind):
        # Keep numbers stable when a guest walks between page requests.
        # Cache only the display order. Authorization uses this fresh scan.
        now = monotonic()
        self._orders = {k:v for k,v in self._orders.items() if v[0]>now and v[1]==job.host}
        # Move a refreshed entry to the end so idle cleanup sees the oldest first.
        previous = self._orders.pop(job.guest,None)
        if previous:
            order = previous[2]
            points.sort(key=lambda p:(p.category!="objective",order.get(p.key,len(order))))
        self._orders[job.guest] = now+_TTL,job.host,{p.key:i for i,p in enumerate(points)}
        category = _FILTERS.get(kind)
        for i,p in enumerate(points,1):
            if category and p.category!=category:
                continue
            number = i if i<91 else i+5  # Never use a teammate's number for a map point.
            if number>999:
                break  # Only offer numbers that the command grammar accepts.
            # Translate the mod's prefixes and fallbacks. Keep game-localized titles.
            title = " ".join(_LABELS.get(part.casefold(),part) for part in p.label.split(" · "))
            label = "".join(c for c in title if c.isalnum() or c in " .,-'()").strip() or "Target"
            if len(label)>25:
                label = label[:16]+"…"+label[-8:]
            prefix = "~ " if p.probe else ""
            yield number,f"{prefix}{label} ({p.distance} u)",_token(p)

    def _offer(self,pc,owner,job,points):
        # BL2 shows six chat messages. Leave room for the command and wrapping.
        kind,_,arg = job.action.partition(" ")
        if kind=="go":
            kind = "list"
        page = int(arg or 1)
        start = (page-1)*_PAGE
        rows = (sorted(_allies(pc,owner)) if kind=="team"
                else list(self._map_rows(job,points,kind)))
        if not rows:
            return self._reply(pc,owner,"alone" if kind=="team" else "empty")
        pages = (len(rows)+_PAGE-1)//_PAGE
        if page>pages:
            return self.tell(pc,owner,f"No such page. Use !tp {kind}.")
        more = f" | !tp {kind} {page+1}" if page<pages else ""
        if not self.tell(pc,owner,f"{page}/{pages} | !tp N (35s){more} | !tp help"):
            return
        options = {}
        for number,label,token in rows[start:start+_PAGE]:
            if not self.tell(pc,owner,f"{number} - {label}"):
                return
            options[number] = token
        self._lists[job.guest] = _Page(monotonic()+_TTL,job.host,options,kind,page,pages)
        self.note("list")
