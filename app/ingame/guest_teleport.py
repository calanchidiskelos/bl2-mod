"""Optional host-side travel requested by a stock BL2 chat command."""
from copy import copy
from dataclasses import dataclass, replace
from math import dist
import re
from time import monotonic

import teleport
import travel_floor
from . import lobby
from .coop import guest_pawn, respawning, valid_size
from .session_tools import connections_ready


_FILTERS = {"quest":"objective","side":"side","hidden":"hidden",
            "echo":"echo","fast":"fast","exit":"exit","ride":"ride"}
_SOURCES = ("side","hidden")
_INTERACTIONS = ("ride","echo")+_SOURCES
_COMMAND = re.compile(r"!tp(?: (help|go|next|prev|team(?: [123])?|(?:list|"+"|".join(_FILTERS)
                      +r")(?: [1-9][0-9]{0,2})?|[1-9][0-9]{0,2}))?",re.ASCII|re.I)
_INFO = ("ping","ammo","mods","stats")
_LOCAL = ("back","stuck")
_HELP = ("!tp go !tp quest !tp side !tp hidden !stats !stuck",
         "!tp team !tp echo !tp fast !tp exit !tp ride !tp N",
         "!tp list !tp next !tp prev !ammo !ping !mods !back")
_TTL = 35.
_BACK_TTL = 120.
_MOVE_WINDOW = 2.
_MOVE_GRACE = .5
_MOVE_FRESH = .3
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
    "no_quest":"Follow the marker or use !tp quest.",
    "no_side":"No reachable side quests here.",
    "no_hidden":"No hidden starter found. Check again after kills.",
    "step":"Quest stop. Follow the marker on foot.",
    "first":"Already on the first page.",
    "last":"Already on the last page.",
    "alone":"No other teammates here.",
    "team_selection":"Teammate unavailable. Retry !tp team.",
    "stale":"Teammate moved or left. Use !tp team.",
    "near":"You are already near that teammate.",
    "joined":"Teleported near your teammate.",
    "back":"Returned to your previous location.",
    "no_back":"No return point here. Use !back within 120s.",
    "stuck":"Moved to a clear spot close by.",
    "no_info":"Information unavailable. Try again later.",
    "scan":"Stand still and repeat the command.",
    "collision":"Try !tp team or !tp fast.",
    "exit_guard":"Use !tp exit for another route.",
    "exit_space":"Try !tp team or !tp fast.",
    "weapon":"Equip a weapon and try again.",
    "done":"Teleported.",
    "adjusted":"Teleported to a clear spot nearby.",
    "floor":"Try !tp team or !tp fast.",
    "terrain":"Try !tp team or !tp fast.",
    "obstacle":"Try !tp team or !tp fast.",
    "occupied":"Try !tp team or !tp fast.",
    "mission":"Follow the marker on foot.",
    "timeout":"Try !tp team or !tp fast.",
    "approach":"Near the marker. Continue on foot.",
    "error":"Check your position before retrying.",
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
    "no_quest":"Nessun obiettivo sicuro. Prosegui a piedi verso il rombo.",
    "no_side":"Nessuna missione secondaria raggiungibile.",
    "no_hidden":"Nessun avvio nascosto verificato. Riprova dopo le uccisioni.",
    "step":"Tappa raggiunta prima dell’evento di missione. Prosegui a piedi.",
    "first":"Prima pagina già visualizzata.",
    "last":"Ultima pagina già visualizzata.",
    "alone":"Nessun compagno disponibile.",
    "stale":"Il compagno si è mosso o non è più disponibile.",
    "near":"Sei già vicino a questo compagno.",
    "joined":"Teletrasporto eseguito vicino al compagno.",
    "back":"Rientro al punto di partenza verificato.",
    "no_back":"Punto di ritorno assente o scaduto.",
    "stuck":"Spostamento breve verificato.",
    "no_info":"Informazioni temporaneamente non disponibili.",
    "scan":"Verifica delle destinazioni non riuscita. Riprova.",
    "collision":"Arrivo occupato o non raggiungibile.",
    "exit_busy":"Arrivo del rombo di transizione occupato da un giocatore.",
    "exit_guard":"Percorso alternativo alla stazione non verificato.",
    "exit_space":"Nessun punto sicuro accanto all’uscita della stazione.",
    "weapon":"Arrivo occupato o non verificato. Equipaggia un’arma e riprova.",
    "done":"Teletrasporto eseguito.",
    "adjusted":"Teletrasporto eseguito in un punto libero vicino all’arrivo.",
    "terrain":"Rombo senza terreno verificato entro 300 unità di dislivello.",
    "obstacle":"Rombo con ostacolo, spazio insufficiente o bordo senza appoggio.",
    "occupied":"Arrivo vicino al rombo occupato da un altro giocatore.",
    "mission":"Il salto verso il rombo supererebbe un evento di missione.",
    "timeout":"Esaurito il tempo di verifica del terreno vicino al rombo.",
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
    "aligned":"Dopo il salto i movimenti ricevuti dall’ospite concordano con la posizione sul server.",
    "diverged":"Dopo il salto l’ospite segnala ancora la partenza mentre il server lo vede all’arrivo.",
    "resent":"Posizione attuale del server reinviata una volta. Attendo i prossimi movimenti.",
    "realigned":"Dopo il reinvio i movimenti ricevuti concordano con la posizione sul server.",
    "still_apart":"Dopo il reinvio l’ospite segnala ancora la partenza. Nessun altro invio.",
    "no_sync":"Confronto con i movimenti dell’ospite non disponibile.",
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
    """A chat choice identifies a person, never a saved destination."""
    identity: tuple


@dataclass(frozen=True)
class _AllyLocation(_Ally):
    position: tuple
    size: tuple


@dataclass(frozen=True)
class _Search:
    """Only scalar scan data may survive a game tick. Never retain a native vector."""
    token: tuple
    size: tuple
    start: tuple
    cursor: int = 0
    reason: str = "terrain"
    proposal: tuple = ()
    rescans: int = 0

    @property
    def verify(self):
        return bool(self.proposal)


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
    search: _Search | None = None


@dataclass
class _Arrival:
    session: tuple
    host: tuple
    guest: tuple
    origin: tuple
    destination: tuple
    kismet: tuple
    respawn_camera: bool
    started: float
    controls_checked: bool = False
    timestamp: float = 0.
    samples: tuple = ()
    resent: float | None = None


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
        token = " ".join(text.split()).lower()
        if token.startswith("! tp"):
            token = "!"+token[2:]
        if token.startswith("!") and token[1:] in _LOCAL+_INFO:
            return token[1:]
        match = _COMMAND.fullmatch(token)
        if match:
            return (match[1] or "help").lower()


def _xyz(vector):
    return vector.X,vector.Y,vector.Z


def _check(pc,owner,session,*,info=False):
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
    if owner.TradeManager is not None or getattr(owner,"bIsTrading",False):
        raise _Blocked("trade")
    if (pri.bGFxMenuOpen or getattr(owner,"bIsShopping",False)
            or getattr(owner,"bUsingVendingMachine",False) or getattr(owner,"ActiveShop",None) is not None):
        raise _Blocked("menu")
    if owner.Pawn is not None and owner.Pawn.Class.Name!="WillowPlayerPawn":
        raise _Blocked("foot")
    guest = tuple(map(lobby._addr,(pri,owner,owner.Pawn)))
    pawn = guest_pawn(pc,guest)
    if pawn is None or not all(guest) or not teleport._vector(_xyz(pawn.Location)):
        return
    if not info and not dist(_xyz(pawn.Velocity),(0,0,0))<8:
        raise _Blocked("moving")
    host = tuple(map(lobby._addr,(pc,pc.Pawn,world,world.CommittedPersistentLevel,world.GRI)))
    if all(host):
        return host,guest,_xyz(pawn.Location)


def _token(point):
    key = (point.key,point.label) if point.category=="side" and point.side_npc is True else point.key
    return (key,tuple(point.position),tuple(point.landing),point.probe,point.barriers,
            point.radius,point.objective,point.alternate,point.station_actor,point.station_position,
            point.step,point.turnin_actor,point.category)


def _matches_choice(point,selected):
    current = _token(point)
    if current==selected:
        return True
    # The worker re-read this mission, NPC, directive, map and arrival.
    # Allow only slight motion, with identical mission barriers. The jump
    # always uses the fresh landing and still needs all live clearance tests.
    return (point.category=="side" and point.side_npc is True
            and type(selected) is tuple and len(selected)==len(current)
            and current[0]==selected[0] and current[3:]==selected[3:]
            and teleport.mission_map.side_near(current[1],selected[1])
            and teleport.mission_map.side_near(current[2],selected[2]))


def needs_sources(job):
    """Include quest givers only for their own pages and the matching private choice."""
    action = getattr(job,"action","")
    if type(action) is not str:
        return False
    kind = action.partition(" ")[0]
    if kind in _SOURCES:
        return kind
    token = getattr(job,"selected",())
    if action.isdecimal() and type(token) is tuple and len(token)==13 and token[-1] in _SOURCES:
        return token[-1]
    return False


def _candidate(point):
    if type(point) is not teleport.Point:
        return False
    if point.step is not False:
        # Never treat a rejected quest stop as an ordinary authorized landing.
        return point.step is True and teleport.step_candidate(point)
    if point.category in _SOURCES:
        if (not teleport._vector(point.position) or not teleport._vector(point.landing)
                or type(point.radius) is not int or not 0<=point.radius<=100000
                or not teleport._barriers_valid(point) or dist(point.landing,point.position)>1600
                or abs(point.landing[2]-point.position[2])>300):
            return False
    return (teleport.probe_candidate(point) or
            (point.allowed is True and not point.probe and not point.notice
             and point.kind!="Passaggio di Tannis" and teleport._vector(point.landing)))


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
    """Read the current anchor. Only the sender needs to stand still with controls free."""
    try:
        target = pri.Owner
        if (pri==owner.PlayerReplicationInfo or target==owner or pri.Class.Name!="WillowPlayerReplicationInfo"
                or not pri.bSaveGameLoaded or target.bReturningToMenu or target.PlayerReplicationInfo!=pri
                or target.Class.Name!="WillowPlayerController" or target.WorldInfo!=pc.WorldInfo
                or target.bDeleteMe or (target==pc)!=(pri==pc.PlayerReplicationInfo)):
            return None,"unavailable"
        if pri.bIsSaving:
            return None,"saving"
        # The target's UI and transactions are untouched. Only the sender
        # must leave their own trade or vending machine before a jump.
        pawn = target.Pawn
        if (pawn is None or pawn==owner.Pawn or pawn.Class.Name!="WillowPlayerPawn" or pawn.bDeleteMe
                or pawn.Controller!=target or pawn.PlayerReplicationInfo!=pri
                or pawn.WorldInfo!=pc.WorldInfo):
            return None,"no position"
        # respawning() also covers live downed players and a possibly stale
        # PRI.InjuredState. Neither moves with us. Never anchor on a dead body.
        if (pri.InjuredDeadState or getattr(pawn,"InjuredDeadState",0)
                or getattr(target,"bIsInHolding",False) or getattr(pawn,"bAwaitingInjuredRespawn",False)
                or getattr(pawn,"bAwaitingRespawn",False) or getattr(pawn,"bIsAwaitingRespawn",False)):
            return None,"respawning"
        health = pawn.GetHealth()
        if (pawn.InjuredState not in (0,1,2) or not 0<=health<float("inf")
                or health==0 and pawn.InjuredState==0):
            return None,"unavailable"
        physics = pawn.Physics
        physics = getattr(physics,"value",physics)
        if isinstance(physics,bool) or physics!=1 or getattr(pawn,"DrivenVehicle",None) is not None:
            return None,"not on foot"
        identity = tuple(map(lobby._addr,(pri,target,pawn)))
        position = _xyz(pawn.Location)
        height,radius = pawn.GetCollisionHeight(),pawn.GetCollisionRadius()
        if all(identity) and 35<=height<=140 and 20<=radius<=70 and teleport._vector(position):
            return _AllyLocation(identity,position,(height,radius)),None
        return None,"no position"
    except Exception:
        # A departing or partially loaded teammate must not hide other players.
        return None,"unavailable"


def _separate_host(pc,pri):
    return pri==pc.PlayerReplicationInfo and getattr(getattr(pri,"Team",None),"TeamIndex",None)==2


def _allies(pc,owner):
    # Reserve 91 for a playing host. Keep a busy guest's slot when the list
    # refreshes, even if BL2 reorders the roster. Only a live token permits a jump.
    number = 91
    for pri in sorted(lobby._members(pc),key=lobby._addr):
        if pri==owner.PlayerReplicationInfo or _separate_host(pc,pri):
            continue
        host = pri==pc.PlayerReplicationInfo
        if not host:
            number += 1
        live,reason = _ally(pc,owner,pri)
        name = getattr(pri,"PlayerName","")
        clean = "".join(c for c in name[:64] if c.isalnum() or c in " ._-").strip()[:16] if type(name) is str else ""
        label = ("Host "+clean if host else clean or "Teammate").strip()
        if reason:
            label += f" ({reason})"
        yield (91 if host else number), label, _Ally(live.identity) if live else None


def _resolve(pc,owner,selected):
    for pri in lobby._members(pc):
        if lobby._addr(pri)==selected.identity[0] and not _separate_host(pc,pri):
            live,_ = _ally(pc,owner,pri)
            if live and live.identity==selected.identity:
                return live


def _impact(pawn,start,end):
    """Use the scripted test ray. Indexed UE3 Trace/FastTrace can return defaults via the SDK."""
    weapon = getattr(pawn,"Weapon",None)
    if weapon is None:
        return
    result = weapon.CalcWeaponFire(StartTrace=start,EndTrace=end,bTestTrace=True)
    if isinstance(result,tuple) and result:
        return result[0]


def _clear(pawn,start,end,target=None,*,at_anchor=()):
    hit = _impact(pawn,start,end)
    if hit is None or hit.HitActor is None:
        return hit is not None
    return ((target is not None and lobby._addr(hit.HitActor)==target.identity[2])
            or bool(at_anchor) and lobby._addr(hit.HitActor) in at_anchor)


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


def _supported(pawn,spot,height,radius,deadline=None):
    for x,y in ((0,0),(radius,0),(-radius,0),(0,radius),(0,-radius)):
        if deadline is not None and monotonic()>=deadline:
            return False
        edge = copy(spot)
        edge.X,edge.Y = spot.X+x,spot.Y+y
        surface = _ground(pawn,edge,height+32)
        if surface is None or not height-2<=spot.Z-surface<=height+28:
            return False
    return True


def _crosses(point,origin,pos,height,radius):
    strict = (getattr(point,"step",False) or getattr(point,"probe",False)
              or getattr(point,"category",None) in _SOURCES)
    for center,extent in point.barriers:
        expanded = extent[0]+radius,extent[1]+radius,extent[2]+height
        if strict:
            if travel_floor._touches(origin,pos,center,expanded):
                return True
            continue
        if all(abs(x-y)<=size for x,y,size in zip(pos,center,expanded)):
            return True
        hit = travel_floor._entry(center,expanded,origin,pos)
        if hit and abs(hit[2]-center[2])<=expanded[2]:
            return True
    return False


def _bodies(pc,pawn):
    # Read the roster once per search, then again before committing the landing.
    others = (getattr(pri.Owner,"Pawn",None) for pri in lobby._members(pc))
    return tuple((lobby._addr(other),_xyz(other.Location)) for other in others
                 if other is not None and other!=pawn)


def _occupied(bodies,pos,size):
    # FindSpot can consider only the level geometry, not other players.
    height,radius = size
    return any(abs(body[2]-pos[2])<height+140 and dist(body[:2],pos[:2])<radius+76 for _,body in bodies)


def _route_party(pc):
    """The compact landing search requires a complete, stable roster on this map."""
    members = lobby._members(pc)
    if not connections_ready(pc.WorldInfo,members):
        raise _Blocked("travel")
    keys = []
    for pri in members:
        player = pri.Owner
        body = getattr(player,"Pawn",None)
        if (not pri.bSaveGameLoaded or body is None or body.bDeleteMe or player.bDeleteMe
                or player.bReturningToMenu or player.WorldInfo!=pc.WorldInfo or body.WorldInfo!=pc.WorldInfo
                or player.PlayerReplicationInfo!=pri or body.Controller!=player
                or body.PlayerReplicationInfo!=pri or body.Class.Name!="WillowPlayerPawn"
                or not teleport._vector(_xyz(body.Location))):
            raise _Blocked("blocked")
        key = tuple(map(lobby._addr,(pri,player,body)))
        if not all(key):
            raise _Blocked("blocked")
        keys.append(key)
    return tuple(sorted(keys))


def _recovery_offsets(route,anchor,origin,bodies,radius,action):
    """Keep the usual berths first. Spend spare probes towards usable space."""
    if action in ("back","step","source"):
        yield 0.,0.
    if action=="source" and route.alternate is not True:
        return
    gap = radius+(48 if action=="stuck" else 90)
    if action=="step":
        gap = min(gap,136.)
    for dx,dy in _DIRECTIONS:
        yield dx*gap,dy*gap
    if action not in ("back","alternate","source"):
        return

    # A terminal may be offset from its diamond. Prefer its pedestrian
    # annulus, or the side away from a nearby giver or enemy carrier.
    extra = gap+min(radius,32.)
    aim = origin
    away = False
    if action!="back":
        terminal = route.station_actor or route.category in ("fast","exit")
        aim = route.station_position if route.station_actor else route.position
        if not teleport._vector(aim):
            return
        distance = dist(anchor[:2],aim[:2])
        if route.radius and distance+route.radius<extra:
            # A narrow search area may only fit a closer offset.
            extra = max(radius+12.,distance+route.radius-3.)
        if terminal or action=="source":
            minimum = 350 if route.kind==teleport._CARRIER else max(100,2*radius)
            away = distance<minimum+gap
    if dist(anchor[:2],aim[:2])<1:
        nearby = [body for _,body in bodies if 1<=dist(anchor[:2],body[:2])<2*gap]
        aim = min(nearby,key=lambda p:dist(anchor[:2],p[:2])) if nearby else origin
        away = bool(nearby)
    length = dist(anchor[:2],aim[:2])
    scale = (-extra if away else extra)/length if length else 0.
    x,y = ((aim[0]-anchor[0])*scale,(aim[1]-anchor[1])*scale) if length else (extra,0.)
    yield from ((x,y),(-y,x),(y,-x),(-x,-y))


def _recovery_spot(pc,pawn,route,anchor,size,action):
    """Probe at most nine local alternatives without moving. Never accept a supplied vector."""
    height,radius = size
    origin = _xyz(pawn.Location)
    center = copy(pawn.Location)
    center.X,center.Y,center.Z = anchor
    extent = copy(center)
    extent.X,extent.Y,extent.Z = radius,radius,height
    bodies = _bodies(pc,pawn)
    at_anchor = tuple(actor for actor,body in bodies if action!="stuck" and dist(anchor,body)<60)
    deadline = monotonic()+.005
    probes = 0
    for dx,dy in _recovery_offsets(route,anchor,origin,bodies,radius,action):
        if probes>=9 or monotonic()>=deadline:
            return
        request = copy(center)
        request.X,request.Y,request.Z = center.X+dx,center.Y+dy,center.Z+32
        if action in ("back","source","alternate"):
            # Skip a point only if even the largest allowed FindSpot shift
            # (12 horizontally, 40 vertically) cannot clear another player.
            xy = request.X,request.Y
            if any(abs(body[2]-center.Z)<height+140-40 and dist(body[:2],xy)<radius+76-12
                   for _,body in bodies):
                continue
            if action!="back" and route.radius and dist(xy,route.position[:2])>route.radius+12:
                continue
        probes += 1
        ground = _ground(pawn,request,height+80)
        if ground is None or abs(ground+height-center.Z)>32:
            continue
        if monotonic()>=deadline:
            return
        request.Z = ground+height+8
        expected = _xyz(request)
        result = pawn.FindSpot(extent,request)
        if monotonic()>=deadline or not isinstance(result,tuple) or len(result)!=2 or type(result[0]) is not bool:
            return
        if not result[0]:
            continue
        spot = result[1]
        pos = _xyz(spot)
        if (not teleport._vector(pos) or dist(pos,expected)>12 or abs(pos[2]-center.Z)>40
                or _occupied(bodies,pos,size) or _crosses(route,origin,pos,height,radius)):
            continue
        if action=="step":
            # The marker's interaction radius is beyond the trigger. Stay
            # beside the verified stop, never search around the marker.
            if dist(pos,anchor)>140:
                continue
        if action in ("alternate","source"):
            if route.radius and dist(pos,route.position)>route.radius:
                continue
            if route.station_actor or route.category in ("fast","exit"):
                # The diamond can be offset. Apply the same pedestrian
                # limits as the scan, measured from the terminal itself.
                terminal = route.station_position if route.station_actor else route.position
                if not (teleport._vector(terminal) and 100<=dist(pos,terminal)<=700
                        and abs(pos[2]-terminal[2])<=300):
                    continue
            elif route.category in _INTERACTIONS or route.turnin_actor:
                if dist(pos,route.position)>1600 or abs(pos[2]-route.position[2])>300:
                    continue
            if action=="source":
                if route.alternate is not True and pos[:2]!=expected[:2]:
                    continue
                minimum = 350 if route.kind==teleport._CARRIER else max(100,2*radius)
                if dist(pos[:2],route.position[:2])<minimum:
                    continue
        if dx or dy or (action in ("step","source") and pos[:2]!=expected[:2]):
            # Keep the short step on the same side of walls, gaps and triggers.
            middle = copy(spot)
            middle.X,middle.Y = (spot.X+center.X)/2,(spot.Y+center.Y)/2
            if _crosses(route,anchor,pos,height,radius) or not _clear(pawn,spot,center,at_anchor=at_anchor):
                continue
            # The final landing needs its entire footprint supported. Midway
            # to an occupied anchor, avoid putting a ground ray inside the ally.
            if at_anchor:
                surface = _ground(pawn,middle,height+32)
                if surface is None or not height-2<=middle.Z-surface<=height+28:
                    continue
            elif not _supported(pawn,middle,height,radius):
                continue
        if monotonic()<deadline and _supported(pawn,spot,height,radius) and monotonic()<deadline:
            return spot


def _marker_offsets(point,origin,radius):
    """Cover near and distant platforms early, even on a short game-thread budget."""
    start = 3*radius+20
    limit = min(1560,point.radius-12 if point.radius else 1560)
    if point.radius and limit<start:
        if limit>=radius+12:
            for dx,dy in _DIRECTIONS:
                yield limit,dx,dy
        return
    # Keep the innermost eight directions. Orient the outer rings towards
    # the player and rotate successive rings to also catch diagonal paths.
    length = dist(point.position[:2],origin[:2])
    x,y = ((origin[i]-point.position[i])/length for i in (0,1)) if length else (1.,0.)
    outer = []
    for k,extra in enumerate((120,320,620,960,1290)):
        gap = min(start+extra,limit)
        if gap<=start:
            break
        dx,dy = (x,y) if k%2==0 else (.707*(x-y),.707*(x+y))
        outer.append((gap,((dx,dy),(-dy,dx),(dy,-dx),(-dx,-dy))))
        if gap==limit:
            break
    yield start,1,0
    for gap,dirs in outer:
        yield gap,*dirs[0]
    for dx,dy in _DIRECTIONS[1:]:
        yield start,dx,dy
    for index in (1,2,3):
        for gap,dirs in outer:
            yield gap,*dirs[index]
    for dx,dy in _DIRECTIONS[:4]:
        yield 2*radius+12,dx,dy
    # Fill gaps between the original rings, including the opposite side of
    # the platform. No more than four additional sets of eight rays.
    for extra in (210,470,790,1120):
        if start+extra>limit:
            break
        for dx,dy in _DIRECTIONS:
            yield start+extra,dx,dy


def _at_marker(pc,pawn,point,size,search):
    """Search locally at the height of this verified objective. No speculative jumps."""
    height,radius = size
    origin = _xyz(pawn.Location)
    bodies = _bodies(pc,pawn)
    x,y,z = point.position
    extent = copy(pawn.Location)
    extent.X,extent.Y,extent.Z = radius,radius,height
    # Bound the cost on PlayerTick. A new list or a group of markers costs
    # no game-thread probes until the player actually requests a jump.
    deadline = monotonic()+.002
    stop = deadline+.003
    reason = search.reason
    for index,(gap,dx,dy) in enumerate(_marker_offsets(point,search.start,radius)):
        if index<search.cursor:
            continue
        if search.verify and index!=search.cursor:
            if search.rescans<3:
                return None,replace(search,cursor=index,reason=reason,proposal=())
            break
        if index>search.cursor and (index-search.cursor>=8 or monotonic()>=deadline):
            return None,replace(search,cursor=index,reason=reason)
        ray = copy(extent)
        ray.X,ray.Y,ray.Z = x+dx*gap,y+dy*gap,z+320-height
        surface = _ground(pawn,ray,640)
        if monotonic()>=stop:
            reason = "timeout"
            continue
        if surface is None:
            continue
        ray.Z = surface+height+10
        expected = _xyz(ray)
        if abs(ray.Z-z)>300:
            continue
        if reason=="terrain":
            reason = "obstacle"
        result = pawn.FindSpot(extent,ray)
        if monotonic()>=stop:
            reason = "timeout"
            continue
        if not isinstance(result,tuple) or len(result)!=2 or type(result[0]) is not bool:
            return None,"obstacle"
        if not result[0]:
            continue
        spot = result[1]
        pos = _xyz(spot)
        if (not teleport._vector(pos) or dist(pos,expected)>12 or abs(pos[2]-z)>300
                or (search.verify and dist(pos,search.proposal)>12)
                or dist(pos,point.position)>min(point.radius or 1600,1600)):
            continue
        if _crosses(point,origin,pos,height,radius):
            reason = "mission"
            continue
        if _occupied(bodies,pos,size):
            if reason!="mission":
                reason = "occupied"
            continue
        # Stop short of the interactive device itself, which can block rays.
        near = copy(spot)
        near.X,near.Y = x+dx*radius,y+dy*radius
        if abs(spot.Z-z)>200:
            near.Z = z
        if (monotonic()<stop and _clear(pawn,spot,near)
                and _supported(pawn,spot,height,radius,stop) and monotonic()<stop):
            # If a search spanned multiple ticks, require one fresh worker
            # read and retest this exact offset before calling TeleportPlayer.
            if not search.verify and (search.cursor or monotonic()>=deadline):
                return None,replace(search,cursor=index,proposal=pos,rescans=search.rescans+1)
            return spot,None
        if monotonic()>=stop:
            reason = "timeout"
    return None,reason


def _bystanders(pc,pawn,target):
    # The anchor's exact collision radius is already included in the gap.
    return tuple(body for body in _bodies(pc,pawn) if body[0]!=target.identity[2])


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
    others = _bystanders(pc,pawn,target)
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
        if _occupied(others,pos,size):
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
            if (pos[:2]!=native[:2] and (not point.alternate
                    or _crosses(point,native,pos,height,radius))):
                continue
        elif point.category in _INTERACTIONS or point.turnin_actor:
            if (pos[:2]!=native[:2] or pos[2]<native[2] or dist(pos,point.position)>1600
                    or abs(pos[2]-point.position[2])>300):
                continue
        elif pos[:2]!=native[:2] or pos[2]<native[2]:
            continue
        if (dist(pos,native)>min(120,2*radius+20) or abs(pos[2]-native[2])>48
                or _crosses(point,_xyz(pawn.Location),pos,height,radius)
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
        self.info = self.on_result = None
        self._last = {}
        self._lists = {}
        self._orders = {}
        self._back = {}
        self._prune_at = 0.
        self._session = None
        self._next = 0.
        self._off_reported = False
        self._probed = None
        self._arrivals = {}
        self._sending = None

    def _move(self,pc,owner,pawn,job,spot):
        _ready(pc,owner,pawn,job)
        self._arrivals.pop(job.guest[1],None)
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

    def _confirm(self,pc,owner,pawn,job,reply,origin):
        if self._session is not job.session or guest_pawn(pc,job.guest)!=pawn:
            return self.note("session")
        if not _free(owner,pawn) or _scene(pc,owner,pawn,job,after_jump=True):
            self.note("controls_locked")
            return self._reply(pc,owner,"error")
        if owner.ClientSetLocation(pawn.Location,owner.Rotation) is False:
            return self._reply(pc,owner,"error")
        if job.action=="back":
            self._back.pop(job.guest,None)
        elif job.action!="stuck":
            # Only a confirmed jump creates an anchor. Cache numbers, never game objects.
            self._back.pop(job.guest,None)
            self._back[job.guest] = monotonic()+_BACK_TTL,job.host,origin
            if len(self._back)>8:
                del self._back[next(iter(self._back))]
        self._arrivals[job.guest[1]] = _Arrival(job.session,job.host,job.guest,origin,
            _xyz(pawn.Location),job.kismet,job.respawn_camera,monotonic())
        self.note("confirmed")
        self._reply(pc,owner,reply)
        return True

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
        if self._back:
            key = next(iter(self._back))
            if stale or now>=self._back[key][0]:
                del self._back[key]

    def observe_move(self,owner,args):
        """Copy only primitive movement samples. Never send RPCs from a movement hook."""
        if not self._arrivals:
            return
        try:
            watch = self._arrivals.get(lobby._addr(owner))
            if watch is None or watch.session is not self._session:
                return
            now = monotonic()
            if not 0<=now-watch.started<_MOVE_WINDOW:
                return
            stamp = args.TimeStamp
            if type(stamp) not in (int,float) or not watch.timestamp<stamp<2**31:
                return  # Duplicate delivery, reordered move or a clock reset.
            pos = _xyz(args.ClientLoc)
            if (any(type(x) not in (int,float) for x in pos) or not teleport._vector(pos)
                    or pos==(1,2,3)):
                return  # A bundled move may contain a placeholder instead of a position.
            watch.timestamp = stamp
            since = watch.started if watch.resent is None else watch.resent
            if now-since<_MOVE_GRACE:
                return  # Track ordering during replication, never use these as evidence.
            watch.samples = (*watch.samples[-1:],(now,pos))
        except Exception:
            return

    def _compare_arrival(self,pc,pawn,watch,now):
        """Return true to retire this watch. Only the server's current position can be sent."""
        samples = watch.samples
        watch.samples = samples[-1:]
        if not 0<=now-samples[0][0]<=_MOVE_FRESH:
            return False
        owner = pawn.Controller
        world = pc.WorldInfo
        current = _check(pc,owner,watch.session)
        if (not current or current[:2]!=(watch.host,watch.guest)
                or not connections_ready(world,world.GRI.PRIArray)
                or not _walking(pawn) or not _free(owner,pawn)
                or getattr(owner,"bIsShopping",False) or getattr(owner,"bUsingVendingMachine",False)
                or _scene(pc,owner,pawn,watch,after_jump=True)
                or dist(current[2],watch.destination)>192):
            return True
        if all(dist(pos,current[2])<192 for _,pos in samples):
            self.note("aligned" if watch.resent is None else "realigned")
            return True
        if not all(dist(pos,watch.origin)<192 and dist(pos,current[2])>640 for _,pos in samples):
            return False
        if watch.resent is not None:
            self.note("still_apart")
            return True
        self.note("diverged")
        # Claim the single correction before the native call. A failed or
        # ambiguous call must not allow another attempt or a second jump.
        watch.resent = now
        watch.samples = ()
        if (self._session is not watch.session or self._arrivals.get(watch.guest[1]) is not watch
                or guest_pawn(pc,watch.guest)!=pawn
                or _xyz(pawn.Location)!=current[2] or monotonic()-watch.started>=_MOVE_WINDOW
                or owner.ClientSetLocation(pawn.Location,owner.Rotation) is False):
            self.note("no_sync")
            return True
        self.note("resent")
        return False

    def service_arrivals(self,get_pc,session):
        """Check arrivals after replication and retire old command data even while idle."""
        if not (self._arrivals or self._last or self._lists or self._orders or self._back):
            return
        now = monotonic()
        if now>=self._prune_at:
            self._prune(session,now)
        if not self._arrivals:
            return
        for key,watch in tuple(self._arrivals.items()):
            if watch.session is not session or self._session is not session:
                del self._arrivals[key]
                continue
            if not 0<=now-watch.started<_MOVE_WINDOW:
                del self._arrivals[key]
                self.note("no_sync")
                continue
            controls = not watch.controls_checked and now-watch.started>=.4
            compare = len(watch.samples)==2
            if not controls and not compare:
                continue
            try:
                pc = get_pc()
                pawn = guest_pawn(pc,watch.guest) if lobby._identity(pc)[:4]==session[0] else None
                if pawn is not None and controls:
                    watch.controls_checked = True
                    free = _free(pawn.Controller,pawn)
                    self.note("controls_ok" if free else "controls_locked")
                    if not free:
                        pawn = None
                if pawn is not None and (not compare or not self._compare_arrival(pc,pawn,watch,now)):
                    continue
            except Exception:
                self.note("no_sync" if watch.controls_checked else "controls_unknown")
            self._arrivals.pop(key,None)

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

    def _inform(self,pc,owner,action):
        try:
            result = self.info(pc,owner,action)
            lines = (result,) if type(result) is str else result
            if type(lines) in (list,tuple) and lines:
                limit = 58 if action=="ammo" else 50
                clean = tuple(line[:limit].strip() for line in lines[:3] if type(line) is str)
                if clean and all(line and line.isascii() and line.isprintable() for line in clean):
                    for line in clean:
                        if not self.tell(pc,owner,line):
                            break
                    return
        except Exception:
            pass
        self._reply(pc,owner,"no_info")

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
                self._back.clear()
                self._arrivals.clear()
                self._next = 0.
                self._session = session
            now = monotonic()
            key = lobby._addr(owner)
            self._last = {k:v for k,v in self._last.items() if v>now}
            if key in self._last:
                return True
            self._last[key] = now+1.5
            limited = now<self._next
            if not limited and action not in _INFO:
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
            snapshot = _check(pc,owner,session,info=action in _INFO or action.startswith("team"))
            if not snapshot:
                self._reply(pc,owner,"blocked")
                return True
            if action in _INFO:
                _ready(pc,owner,owner.Pawn,Request(session,now,*snapshot,action,_kismet(pc,owner),
                                                   respawn_camera=_respawn_camera(owner)))
                self._inform(pc,owner,action)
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
            if action=="back":
                selected = self._back.get(guest)
                if not selected or now>=selected[0] or selected[1]!=host:
                    self._reply(pc,owner,"no_back")
                    return True
            options = self._lists.pop(guest,None) if action not in _LOCAL else None
            if action.isdecimal():
                if options is None or int(action) not in options.choices:
                    team = options is not None and options.kind=="team" and 91<=int(action)<=95
                    self._reply(pc,owner,"team_selection" if team else "selection")
                    return True
                selected = options.choices[int(action)]
            queued = submit(Request(session,now,host,guest,origin,action,_kismet(pc,owner),selected,camera))
            if not queued:
                # Only an explicit queue rejection permits retry. Keep the
                # original expiry, identity and destination tokens unchanged.
                if queued is False and options is not None and self._session is session:
                    self._lists[guest] = options
                self._reply(pc,owner,"busy")
            elif selected or action=="stuck":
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
        attempt = job.action in _LOCAL or job.action=="go" or job.action.isdecimal()
        success = False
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
            listing = job.action.startswith("team")
            snapshot = _check(pc,owner,job.session,info=listing)
            if not snapshot or snapshot[:2]!=(job.host,job.guest):
                return self._reply(pc,owner,"blocked")
            if not listing and dist(snapshot[2],job.origin)>=100:
                return self._reply(pc,owner,"moving")
            if points is None:
                return self._reply(pc,owner,"scan")
            _ready(pc,owner,pawn,job)
            if job.action in _LOCAL:
                if type(points) is not teleport.LocalRoute:
                    return self._reply(pc,owner,"scan")
                success = self._recover(pc,owner,pawn,job,snapshot,points,job.action)
                return
            if isinstance(job.selected,_Ally):
                success = self._join(pc,owner,pawn,job,snapshot)
                return
            sources = needs_sources(job)
            ready = [p for p in points if type(p) is teleport.Point
                     and (p.category==sources if sources else p.category not in _SOURCES)
                     and _candidate(p)]
            if job.selected:
                ready = [p for p in ready if _matches_choice(p,job.selected)]
                if len(ready)!=1:
                    return self._reply(pc,owner,"changed")
            ready.sort(key=lambda p:(p.category!="objective",p.distance,p.key))
            if job.search is not None:
                probes = [p for p in ready if p.category=="objective"]
                if (len(probes)!=1 or not probes[0].probe or _token(probes[0])!=job.search.token):
                    return self._reply(pc,owner,"changed")
            if job.action=="go":
                ready = [p for p in ready if p.category=="objective"]
                if not ready:
                    attempt = False
                    return self._reply(pc,owner,"no_quest")
            if not job.selected and (job.action!="go" or len(ready)!=1):
                attempt = False
                return self._offer(pc,owner,job,ready)
            if ready[0].step or ready[0].category in _SOURCES:
                action = "step" if ready[0].step else "source"
                success = self._recover(pc,owner,pawn,job,snapshot,ready[0],action)
                return
            if ready[0].probe:
                success = self._approach(pc,owner,pawn,job,snapshot,ready[0])
                if type(success) is _Search:
                    attempt = False
                    return replace(job,search=success)
                return
            # The destination only comes from the host's fresh read-only scan.
            # Normal UE3 collision handling can reject the move. No raw writes.
            dest = copy(pawn.Location)
            dest.X,dest.Y,dest.Z = ready[0].landing
            size = _walking(pawn) if hasattr(pawn,"Physics") else None
            if size and _occupied(_bodies(pc,pawn),ready[0].landing,size):
                if ready[0].station_actor:
                    self.note("exit_busy")
                success = self._recover(pc,owner,pawn,job,snapshot,ready[0],"alternate")
                return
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
                # Even a vertical retry at a transition can leave the exit's
                # height range. Use the same guarded search as a busy exit.
                if ready[0].station_actor or (size and ready[0].alternate and
                        (ready[0].category in ("fast","exit")+_INTERACTIONS or ready[0].turnin_actor)):
                    success = self._recover(pc,owner,pawn,job,snapshot,ready[0],"alternate")
                    return
                if getattr(pawn,"Weapon",None) is None:
                    return self._reply(pc,owner,"weapon")
                spot = _nearby(pawn,ready[0])
                if spot is None or (size and _occupied(_bodies(pc,pawn),_xyz(spot),size)):
                    self.note("no_spot")
                    if size and ready[0].alternate:
                        success = self._recover(pc,owner,pawn,job,snapshot,ready[0],"alternate")
                        return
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
                success = self._confirm(pc,owner,pawn,job,"adjusted" if alternate else "done",snapshot[2])
                return
            self._reply(pc,owner,"error")
        except _Blocked as exc:
            self._reply(pc,owner,exc.reason)
        except Exception:
            # Do not repeat a native call with an unknown outcome.
            if owner is None:
                self.note("session")
            else:
                self._reply(pc,owner,"error")
        finally:
            # Count a submitted jump once, including a collision retry, never a page or help.
            if attempt and owner is not None and self.on_result is not None and self._session is job.session:
                try:
                    if guest_pawn(pc,job.guest)==pawn:
                        self.on_result(owner,success is True)
                except Exception:
                    pass

    def _recover(self,pc,owner,pawn,job,snapshot,route,action):
        size = _walking(pawn)
        if not size:
            return self._reply(pc,owner,"foot")
        if getattr(pawn,"Weapon",None) is None:
            return self._reply(pc,owner,"weapon")
        anchor = snapshot[2]
        if action=="back":
            saved = self._back.get(job.guest)
            if not saved or saved!=job.selected or saved[1]!=job.host or monotonic()>=saved[0]:
                return self._reply(pc,owner,"no_back")
            anchor = saved[2]
        elif action in ("step","source"):
            party = _route_party(pc)
            anchor = route.landing
        elif action=="alternate":
            if route.alternate is not True:
                return self._reply(pc,owner,"exit_guard" if route.station_actor else "collision")
            anchor = route.landing
        spot = _recovery_spot(pc,pawn,route,anchor,size,action)
        if self._session is not job.session or guest_pawn(pc,job.guest)!=pawn:
            return self.note("session")
        if spot is None:
            if action=="step":
                return self._reply(pc,owner,"no_quest")
            if action=="alternate" and route.station_actor:
                return self._reply(pc,owner,"exit_space")
            return self._reply(pc,owner,"collision")
        if (_check(pc,owner,job.session)!=snapshot or _walking(pawn)!=size
                or not 0<=monotonic()-job.when<6. or _occupied(_bodies(pc,pawn),_xyz(spot),size)):
            return self._reply(pc,owner,"blocked")
        if action=="back" and (self._back.get(job.guest)!=saved or monotonic()>=saved[0]):
            return self._reply(pc,owner,"no_back")
        if action in ("step","source"):
            pos = _xyz(spot)
            if (_route_party(pc)!=party or not _candidate(route)
                    or not teleport._vector(pos) or _crosses(route,snapshot[2],pos,*size)
                    or action=="step" and dist(pos,anchor)>140):
                return self._reply(pc,owner,"blocked")
            if action=="source":
                return self._move_to_spot(pc,owner,pawn,job,snapshot,spot,"done")
        reply = "adjusted" if action=="alternate" else action
        return self._move_to_spot(pc,owner,pawn,job,snapshot,spot,reply)

    def _approach(self,pc,owner,pawn,job,snapshot,point):
        size = _walking(pawn)
        if not size:
            return self._reply(pc,owner,"foot")
        if getattr(pawn,"Weapon",None) is None:
            return self._reply(pc,owner,"weapon")
        search = job.search or _Search(_token(point),size,snapshot[2])
        if size!=search.size:
            return self._reply(pc,owner,"foot")
        spot,reason = _at_marker(pc,pawn,point,size,search)
        if self._session is not job.session or guest_pawn(pc,job.guest)!=pawn:
            return self.note("session")
        if spot is None:
            if type(reason) is _Search:
                if 0<=monotonic()-job.when<5.:
                    return reason
                reason = "timeout"
            return self._reply(pc,owner,reason)
        if (_check(pc,owner,job.session)!=snapshot or _walking(pawn)!=size
                or not 0<=monotonic()-job.when<6.):
            return self._reply(pc,owner,"blocked")
        if _occupied(_bodies(pc,pawn),_xyz(spot),size):
            return self._reply(pc,owner,"occupied")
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
        if _occupied(_bystanders(pc,pawn,target),_xyz(spot),size):
            return self._reply(pc,owner,"occupied")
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
        return self._confirm(pc,owner,pawn,job,reply,snapshot[2])

    def _map_rows(self,job,points,kind):
        # Keep numbers stable when a guest walks between page requests.
        # Cache only the display order. Authorization uses this fresh scan.
        if kind in _SOURCES:
            points = [p for p in points if p.category==kind]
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
            prefix = "Step " if p.step else "~ " if p.probe else ""
            yield number,f"{prefix}{label} ({p.distance} u)",_token(p)

    def _offer(self,pc,owner,job,points):
        # Six visible messages fit the command, header and four short names.
        # Explicit team pages and longer map labels still use two rows.
        kind,_,arg = job.action.partition(" ")
        if kind=="go":
            kind = "quest"
        page = int(arg or 1)
        full_team = kind=="team" and not arg
        size = 4 if full_team else _PAGE
        start = (page-1)*size
        rows = (sorted(_allies(pc,owner)) if kind=="team"
                else list(self._map_rows(job,points,kind)))
        if not rows:
            if kind in _SOURCES:
                return self._reply(pc,owner,"no_"+kind)
            return self._reply(pc,owner,"alone" if kind=="team" else "empty")
        pages = (len(rows)+size-1)//size
        if page>pages:
            return self.tell(pc,owner,f"No such page. Use !tp {kind}.")
        more = f" | !tp {kind} {page+1}" if page<pages else ""
        header = "Team | !tp N (35s)" if full_team else f"{page}/{pages} | !tp N (35s){more} | !tp help"
        if not self.tell(pc,owner,header):
            return
        options = {}
        for number,label,token in rows[start:start+size]:
            text = f"{number} - {label}" if token is not None else label
            if not self.tell(pc,owner,text):
                return
            if token is not None:
                options[number] = token
        self._lists[job.guest] = _Page(monotonic()+_TTL,job.host,options,kind,page,pages)
        self.note("list")
