"""Host preset, scoped to one monitored launch. All SDK reads are on the game thread."""
from time import monotonic, monotonic_ns

import deathtrap
import mod_features
import server_link
import solo_bl2
from . import container_loot, hosting, lobby, server_frontend
from .menu import _FARM
from .session_tools import active_guests, connections_ready
from .host_scene import HostScene
from .minimal_render import MinimalRender


_PLAN = mod_features.server_plan(_FARM)
_WRONG_SAVE = "Seleziona in BL2 il salvataggio del personaggio abbinato al server."
_MANUAL = "Partita avviata a mano. Per l’avvio automatico torna al menu principale con Salva ed esci."
_NETWORK = "Partita avviata a mano. Modalità online non verificata. Controlla la rete in BL2."
_CHECKING = "Partita avviata a mano. Verifico il profilo del server."
_LOST = "Sessione cambiata. Profilo sospeso fino al prossimo avvio."
_WAIT = "Attendo la partita. Verifica eventuali richieste di BL2 sul server."
_TIMEOUT = "Caricamento non confermato. Profilo sospeso. Verifica BL2."
_NO_REPLY = "Attivazione non confermata. Controlla il registro di F8."
_EXIT = {
    "refused": "Salva ed esci annullato. Verifica che l’host sia solo e pronto a salvare.",
    "saving": "Salva ed esci richiesto. Attendo il menu principale di BL2.",
    "menu": "BL2 al menu principale. Attendo la verifica del salvataggio sul disco.",
    "failed": "Uscita non confermata. Controlla BL2 prima di aggiornare.",
}
_LEVELS = ("TheWorld:PersistentLevel", "TheWorld.PersistentLevel")
_VERIFY = "Verifico la nuova mappa prima di ripristinare il profilo."
_PARTS = {"enemies":"Gruppi di nemici", "loot":"Bottino extra", "chance":"Rilascio standard",
          "collect":"Raccolta automatica"}
_RESTORE = "Ripristino non confermato. Controlla il registro di F8 prima di riprovare."
_RESTORE_MODULE = {
    "Ripristino dei gruppi ": _PARTS["enemies"],
    "Ripristino del bottino ": _PARTS["loot"],
    "Ripristino del rilascio ": _PARTS["chance"],
    "Ripristino della raccolta ": _PARTS["collect"],
    "Ripristino di Raduno ": "Raduno",
    "Ripristino dei posti ": "Quinto posto",
    "Ripristino del menu ": "Viaggio con E",
    "Ripristino di Deathtrap ": "Deathtrap",
}


def _active(result, key):
    # DEFAULT and custom Deathtrap tunings are truthy too.
    return result.robot == deathtrap.SERVER_TUNING if key == "robot" else getattr(result, key)


def _gaige_guests(pc, members):
    """A hint for one worker recheck, never authorization to tune the game."""
    world = pc.WorldInfo
    if (not connections_ready(world, members) or pc.IsLoadingMoviePlaying()
            or pc.PlayerReplicationInfo.bGFxMenuOpen):
        return None
    guests = set()
    for pri in members:
        if pri == pc.PlayerReplicationInfo:
            continue
        owner = pri.Owner
        if (not pri.bSaveGameLoaded or owner is None or owner.Class.Name != "WillowPlayerController"
                or owner.bDeleteMe or owner.WorldInfo != world or owner.PlayerReplicationInfo != pri):
            return None
        path = server_frontend._class_path(owner.CharacterClass)
        other = getattr(owner, "PlayerClass", None)
        if other is not None and server_frontend._class_path(other) != path:
            return None
        if path == solo_bl2._GAIGE:
            guests.add(pri._get_address())
    return frozenset(guests)


def _restore_problem(result):
    # Keep the first cause in the monitor even if the next poll replaces the
    # module's note. Never pass game text through to the monitor or Telegram.
    notes = (result.message, result.gate_note, *result.notes)
    if not any("Ripristino" in note for note in notes):
        return ""
    for note in notes:
        for prefix, label in _RESTORE_MODULE.items():
            if note.startswith(prefix):
                return _RESTORE+" Modulo coinvolto • "+label
    return _RESTORE


def _level(world, in_game):
    """The SDK separates subobjects with a colon. Some builds report dots."""
    level = world.CommittedPersistentLevel
    if level is None:
        return "", "Caricamento della mappa in corso."
    package, _, suffix = str(level._path_name()).partition(".")
    if package == "MenuMap":
        return "", _LOST if in_game else _WAIT
    if package == "Loader" or len(world.PreparingLevelNames):
        return "", "Caricamento della mappa in corso."
    if not package or suffix not in _LEVELS:
        return "", "Livello della mappa non riconosciuto. Mod automatiche in attesa."
    return package, ""


def connect(runtime, bind):
    try:
        folder = server_link._root()
    except (ValueError, OSError):
        # A first launch can race the monitor's process check.
        folder = None
    session = Session(runtime, bind, server_link.Client(folder,background=True) if folder else None)
    try:
        if session.client and session._connected():
            session.observe()
    except (OSError, ValueError) as exc:
        if not server_link.busy_io(exc):
            raise
        session._pause(exc)
    return session


def _distance(pc):
    try:
        origin = pc.Pawn.Location
        distances = [container_loot._distance2(origin, p.Pawn.Location)
                     for p, identity in container_loot._collectors(pc) if identity]
        if distances:
            return f" Compagno più lontano a {int(max(distances)**0.5)} unità."
    except Exception:
        pass
    return ""


def _loaded_ai(world):
    """Count loaded AI pawns, including friendlies. Never report a partial scan."""
    # Once per ten seconds. Leave room for a busier co-op map and still
    # withhold the count if the SDK cannot finish within this window.
    deadline = monotonic_ns() + 2_500_000
    seen = set()
    count = 0
    pawn = world.PawnList
    while pawn is not None:
        if len(seen) >= 256 or monotonic_ns() >= deadline:
            return None
        address = pawn._get_address()
        if type(address) is not int or address <= 0 or address in seen:
            return None
        seen.add(address)
        if not pawn.bDeleteMe:
            if pawn.WorldInfo != world:
                return None
            if pawn.Class.Name == "WillowAIPawn":
                count += 1
        pawn = pawn.NextPawn
    return count if monotonic_ns() < deadline else None


def _player_metrics(pc, world, pacing=None, seats=None):
    """Do not infer players or latency from stale replication slots during travel."""
    game = getattr(world, "Game", None)
    if (getattr(pc, "bReturningToMenu", False) or len(getattr(world, "PreparingLevelNames", ()))
            or getattr(game, "TravelCountdownTime", 0)
            or (hasattr(world, "CommittedPersistentLevel") and not _level(world, True)[0])):
        return {}
    members = world.GRI.PRIArray
    if not 1 <= len(members) <= 6:
        return {}
    def identity(pri):
        # Two SDK wrappers can refer to the same player.
        return lobby._addr(pri) if hasattr(pri, "_get_address") else id(pri)

    host = getattr(pc, "PlayerReplicationInfo", None)
    host_id = identity(host) if host is not None else None
    active = set()
    highest = 0
    readings = []
    for pri in members:
        if (pri is None or getattr(pri, "WorldInfo", world) != world
                or any(getattr(pri, flag, False) for flag in (
                    "bDeleteMe", "bIsInactive", "bFromPreviousLevel", "bIsSpectator", "bOnlySpectator", "bBot"))):
            continue
        address = identity(pri)
        if not address or address in active:
            return {}
        active.add(address)
        if address == host_id:
            continue
        value = 0
        try:
            ping = pri.Ping
            if type(ping) is int and 1 <= ping <= 255:
                highest = max(highest, ping)
                value = 4*ping
        except Exception:
            pass
        readings.append((address,value))
    count = len(active)
    if (not count or getattr(game, "NumPlayers", count) != count
            or (host_id is not None and host_id not in active)
            or (getattr(world, "NetMode", 2) != 2 and count != 1)):
        return {}
    metrics = {"players": count}
    if pacing is not None and host_id is not None and len(readings)<=4:
        metrics["pings"] = pacing.peers(readings,seats) if seats is not None else pacing.peers(readings)
        try:
            count_active = active_guests(host,world,members)
            if count_active is not None:
                metrics["playing"] = count_active
        except Exception:
            pass
    if host_id is not None and highest:
        # UE3 replicates Ping as a byte in four-millisecond units.
        metrics["ping_ms"] = highest * 4
    return metrics


def performance_context(pc, pacing=None, seats=None):
    """Sample independent, anonymous counters on the game thread only."""
    metrics = {}
    world = None
    try:
        world = pc.WorldInfo
        metrics.update(_player_metrics(pc, world, pacing, seats))
    except Exception:
        pass
    if pacing is not None and "pings" not in metrics:
        pacing.peers(())
    if world is None:
        return metrics
    try:
        count = _loaded_ai(world)
        if count is not None:
            metrics["ai"] = count
    except Exception:
        pass
    return metrics


class Presence:
    """Four local seats. Only anonymous generations and ping leave this process."""
    def __init__(self):
        self.map = self.serial = self.refreshed = 0
        self.zone = self.update = None
        self.slots = [None]*4
        self.tags = {}
        self.cooldown = self.sample_at = 0.
        self.packet = None

    def read(self,pc,zone,members,now,network,controller):
        host = pc.PlayerReplicationInfo
        level = pc.WorldInfo.CommittedPersistentLevel
        key = (zone,lobby._addr(level))
        if not key[1] or not 1<=len(members)<=5 or host not in members:
            return
        guests = {lobby._addr(p):p for p in members if p!=host}
        if not all(guests) or len(guests)!=len(members)-1:
            return
        changed = key!=self.zone
        if changed:
            self.map += 1
            self.zone = key
            self.slots,self.tags = [None]*4,{}
            self.update = None
        else:
            if self.tags.keys()==guests.keys() and now<self.sample_at:
                return self.packet
            # A confirmed departure may leave a stale vacancy in the browser.
            # Coalesce several changes before requesting a native refresh.
            if self.tags.keys()-guests.keys():
                self.update = (now+5.,now+45.)
            elif self.update and self.tags.keys()!=guests.keys():
                self.update = (now+5.,self.update[1])
        self.packet = None
        self.sample_at = now+2.
        self.slots = [k if k in guests else None for k in self.slots]
        self.tags = {k:v for k,v in self.tags.items() if k in guests}
        for address in guests:
            if address not in self.tags:
                self.serial += 1
                self.tags[address] = self.serial
                self.slots[self.slots.index(None)] = address
        readings = []
        for address in self.slots:
            try:
                ping = guests[address].Ping if address else 0
            except Exception:
                ping = 0
            readings.extend((self.tags.get(address,0),4*ping if type(ping) is int and 0<ping<=255 else 0))
        try:
            game = pc.WorldInfo.Game
            valid = (pc.WorldInfo.NetMode==2 and game.MaxPlayers==5 and game.MaxPlayersAllowed>=5
                     and host.Team.TeamIndex==2 and all(p.Team.TeamIndex==0 for p in guests.values()))
        except Exception:
            valid = False
        if self.update and now>self.update[1]:
            self.update = None
        if (self.update and valid and now>=max(self.cooldown,self.update[0]) and
                network in ("Pubblica online","Solo amici online") and controller is not None):
            self.update = None
            self.cooldown = now+30.
            try:
                # No writes to advertised mode, open-seat counters or teams.
                if controller.refresh_vacancies(pc,members):
                    self.refreshed += 1
            except Exception:
                pass
        self.packet = (self.map,int(valid),self.refreshed,*readings)
        return self.packet


class Session:
    def __init__(self, runtime, bind, client):
        self.runtime, self.bind, self.client = runtime, bind, client
        self.presence = Presence()
        self.front = server_frontend.Frontend()
        self.title = server_frontend.TitleScreen()
        self.until, self.poll = monotonic()+45, 0.
        self._read_conflicts = 0
        self.report = None
        self._quick = False
        self.started = self.attempted = False
        self.paired = self.expected = self.stable = self.problem = ""
        self.observer_role = ""
        self.manual = False
        self.since = 0.
        self.identity = None
        self.todo = list(_PLAN)
        # A successful action, not an incidental worker snapshot, records intent.
        self.enabled = set()
        self.waiting_gaige = None
        self.next_gaige = 0.
        self.zone = self.candidate = None
        self.ready_at = self.reset_until = 0.
        self.recheck, self.recheck_until = set(), 0.
        self.detected = set()
        self.recovering = set()
        self.restored_until = 0.
        self.partial = None
        self.repair_used = False
        self.healthy_since = None
        self.pending, self.last = "", None
        self.deadline = 0.
        self.distance, self.next_distance = "", 0.
        self.next_network = 0.
        self.backup_failed = False
        self.exiting = None
        self.scene = HostScene()
        self.graphics = MinimalRender()

    def _connected(self, *, force=False):
        # After a conflict require a fresh session check, even on a stable map.
        stable = (self.started and self.last and self.last.hosting and self.zone
                  and (not self.todo or self.todo==["exit_key"])
                  and not (self.pending or self.candidate or self.detected or self.problem
                           or self.partial or self._read_conflicts
                           or self.recheck and monotonic()<self.recheck_until))
        self._quick = bool(stable and not force and hasattr(type(self.client),"alive"))
        connected = self.client.alive() if self._quick else self.client.connected()
        return connected is True

    def _pause(self, exc):
        # Keep the original binding, in-flight actions and manual choices. A
        # pause is never permission to bind to another monitor or replay Continue.
        self._read_conflicts += 1
        if self._read_conflicts > server_link.MAX_BUSY_POLLS:
            if not self.started:
                raise exc
            self.poll = monotonic()+2.
        if self._read_conflicts == 1 and self.report:
            self.report("BL2 Mod | Monitor | Lettura sospesa · "+server_link._cause(exc))
        self.stable = self.client.network = ""
        self.title.since = self.candidate = self.partial = None
        self.client.presence = self.client.metrics = None
        self.client.scene = self.scene.restore()
        self.next_network = 0.

    def observe(self):
        expected = self.client.expected()
        self.started = True
        if not self.front.bind(self.bind):
            self.problem = "Menu di BL2 non disponibile. Profilo sospeso."
        elif expected:
            self.title.bind(self.bind)

    def reply(self, result):
        if not self.started or self.problem or self.exiting:
            return
        self.last = result
        action = result.action
        if action == "tick" and result.hosting and result.message == hosting.BACKUP_FAILED:
            self.backup_failed = True
        elif result.ok and result.hosting and (action == "hosting" or
                action == "tick" and result.message == hosting.BACKUP_VERIFIED):
            # Starting Hosting also verifies an initial snapshot.
            self.backup_failed = False
        if self.attempted and result.role == "guest":
            self.problem = _LOST
            return
        if action == "stop" or (action in ("hosting", "gate") and action != self.pending
                                and not result.hosting):
            self.problem = "Profilo automatico fermato da F8. Controlla lo stato delle mod."
            return
        # A successful poll may carry a rollback failure in a module note,
        # while its headline describes the current mission.
        self.problem = _restore_problem(result)
        if self.problem:
            # Never present the last healthy map or seat counts as live.
            self.client.metrics = None
            self.client.presence = None
            self.candidate = None
            return
        automatic = action == self.pending
        if action == "robot":
            if automatic and result.ok and result.robot is None:
                # The host can run without Gaige. Retry only on a new arrival.
                if self.waiting_gaige is None:
                    self.waiting_gaige = frozenset()
            else:
                self.waiting_gaige = None
        if automatic:
            self.pending = ""
            if action in self.recovering and result.ok and _active(result, action):
                self.restored_until = monotonic() + 6.
            if action == "hosting" and (not result.ok or not result.hosting):
                self.problem = "Host permanente non attivo. Controlla il backup e il registro in F8."
        elif action in self.todo:
            # Manual changes always take priority, even before the first guest joins.
            self.todo.remove(action)
        if action in _PLAN:
            if action == "farm":
                self.partial = self.healthy_since = None
                self.repair_used = False
            self.recovering.discard(action)
            self.recheck.discard(action)
            self.detected.discard(action)
            if self.attempted and result.ok and _active(result, action) and not (
                    action == "robot" and not automatic or
                    action == "fifth" and self.runtime.lobby.closing is True):
                self.enabled.add(action)
            else:
                self.enabled.discard(action)
        # Remember a reset observed within the window even if F8 stays open.
        # Only _world, after checking the host and character again, may act.
        if self.recheck and monotonic() < self.recheck_until:
            self.detected.update(key for key in self.recheck if not _active(result, key))

    def _after_travel(self, zone, now):
        """Recover once per verified map change, never on a mere pawn replacement."""
        if self.zone is None:
            self.zone = zone
        if zone != self.zone:
            if zone != self.candidate:
                # The worker can report its final reset after the new level appears.
                self.candidate, self.ready_at = zone, now + 2.
            if now < self.ready_at or self.pending:
                return _VERIFY
            self.zone = zone
            # A slow poll can finish after the map is already playable. Consume
            # each confirmed preference at most once, even on repeated failures.
            self.recheck, self.recheck_until = self.enabled.copy(), now + 8.
            self.detected.clear()
            self.recovering.clear()
            self.restored_until = 0.
            self.repair_used = False
            self.healthy_since = None
        if self.recheck and (self.detected or now < self.recheck_until):
            eligible = self.recheck if now < self.recheck_until else self.detected
            # The worker's cached tuning can outlive the map's class definition.
            # Reinspect it once on travel, even when it still looks active.
            missing = {key for key in eligible if key == "robot" or not _active(self.last, key)}
            self.detected.clear()
            if missing:
                self.recovering.update(missing)
                self.recheck.difference_update(missing)
                self.todo = [key for key in _PLAN if key in missing or key in self.todo]
                if "hosting" in missing:
                    self.deadline = now + 45
        self.candidate = None
        # A failed monitor tick may precede the engine's first loading indication.
        # Do not retry on the old map or infer that the user disabled the profile.
        if ("hosting" in self.enabled and not self.last.hosting
                and "hosting" not in self.todo and self.pending != "hosting"):
            if not self.reset_until:
                self.reset_until = now + 60
            return _VERIFY if now < self.reset_until else _LOST
        self.reset_until = 0.
        return ""

    def _stable(self, key, now):
        if self.stable != key:
            self.stable, self.since = key, now
        return now - self.since >= 4

    def _manual_candidate(self, pc):
        """A player may have clicked Continue first in this monitor's own process."""
        world = pc.WorldInfo
        zone, _ = _level(world, False)
        if not zone or pc.Pawn is None or world.NetMode not in (0, 2) or pc.bReturningToMenu:
            return None, server_frontend._WAIT
        paired = self.client.expected()
        if not paired:
            return None, _MANUAL
        digest = server_frontend.character(pc)
        if not digest:
            return None, "Attendo la conferma del personaggio caricato. Verifica il salvataggio in BL2."
        if digest != paired and not server_frontend.matches_binding(pc, digest, paired, in_game=True):
            return None, _WRONG_SAVE
        if not server_frontend.online_in_game(pc):
            return None, _NETWORK
        return (lobby._identity(pc)[:4], zone, digest, paired), _CHECKING

    def _manual(self, pc, now):
        try:
            key, message = self._manual_candidate(pc)
        except Exception:
            # Pointers can disappear while BL2 moves between maps.
            key, message = None, "Attendo i dati della partita. Verifica la mappa in BL2."
        if not key:
            self.stable = ""
        elif self._stable(("manual", key), now):
            # The next tick goes through every ordinary _world check, including
            # the current save, network settings and roster. Never press Continue.
            self.identity, _, self.expected, self.paired = key
            self.deadline = now + 180
            self.attempted = self.manual = True
        return message

    def _menu(self, pc, idle, now):
        if self.title.address and not self.title.done:
            if not self.client.expected():
                self.title.done = True
            else:
                notice = self.title.advance(pc, idle, now)
                if notice:
                    self.stable = ""
                    self.client.publish(notice)
                    return
        digest, message = self.front.inspect(pc)
        if digest:
            self.title.done = True
        if not idle or not digest:
            if idle and message == server_frontend._WAIT:
                message = self._manual(pc, now)
            else:
                self.stable = ""
            self.client.publish(message if idle else "Chiudi F8 per proseguire.")
            return
        expected = self.client.expected()
        if not expected:
            self.stable = ""
            self.client.publish(message+" Abbina questo personaggio nel monitor.", digest)
            return
        if digest != expected and not server_frontend.matches_binding(pc, digest, expected):
            self.stable = ""
            self.client.publish(_WRONG_SAVE)
            return
        public = self.client.public_online(expected) is True
        if public:
            try:
                pending = self.front.ensure_public(pc,digest,now)
            except ValueError as exc:
                self.problem = str(exc)
                self.client.publish(self.problem)
                return
            if pending:
                self.stable = ""
                self.client.publish(pending)
                return
        if not self._stable(("menu", digest, expected, message, public), now):
            self.client.publish(message+" Avvio tra pochi secondi. Apri F8 per sospendere.")
            return
        self.attempted = True
        # Keep the existing binding on disk. Pin this run to the specific
        # playthrough selected in BL2, even if the original one was different.
        self.paired, self.expected = expected, digest
        self.deadline = now+180
        try:
            self.client.publish(self.front.launch(pc, digest))
        except ValueError as exc:
            self.problem = str(exc)
            self.client.publish(self.problem)

    def _partial_farm(self, pc, members, previous, idle, now):
        """One repair per stable incident, never interpret OFF as a partial toggle."""
        if ("farm" not in self.enabled or not self.last.farm or self.last.role not in ("host","solo")
                or self.pending or self.todo and (self.todo != ["exit_key"] or len(members) > 1)):
            return
        if not self.last.farm_warning:
            # A single successful reply between two failed polls is not recovery.
            if self.healthy_since is None:
                self.healthy_since = now
            elif now - self.healthy_since >= 8.:
                self.repair_used = False
            return
        self.healthy_since = None
        if (self.repair_used or not self.last.farm_warning.startswith("Funzioni inattive")
                or not idle or pc.PlayerReplicationInfo.bGFxMenuOpen or pc.IsLoadingMoviePlaying()
                or not server_frontend.online_in_game(pc)):
            return
        key = (self.zone, lobby._addr(pc.Pawn), tuple(sorted(map(lobby._addr,members))))
        if not previous or key != previous[0]:
            self.partial = key, now
            return
        if now - previous[1] < 4.:
            self.partial = previous
            return
        if self.client.expected() != self.paired:
            return
        if self.runtime.request("repair_farm", _FARM, server_session=self.identity):
            self.pending = "repair_farm"
            self.deadline = now + 45
            self.repair_used = True
            self.partial = None

    def _world(self, pc, idle, now):
        # Only carry the cached mode across consecutive, verified world polls.
        network, self.client.network = self.client.network, ""
        next_network, self.next_network = self.next_network, 0.
        # Any incomplete world check breaks the four-second stability window.
        previous, self.partial = self.partial, None
        world = pc.WorldInfo
        if pc.bReturningToMenu or world.NetMode not in (0, 2):
            return _LOST
        if "hosting" in self.todo and now >= self.deadline:
            return _TIMEOUT
        zone, level_status = _level(world, self.identity is not None)
        if level_status:
            self.candidate = None
            return level_status
        stamp = lobby._identity(pc)[:4]
        if self.identity and self.identity != stamp:
            return _LOST
        pawn = pc.Pawn
        if pawn is None or pawn.bDeleteMe or pawn.Class.Name != "WillowPlayerPawn":
            self.candidate = None
            return "Attendo che l’host sia in mappa e a piedi."
        digest = server_frontend.character(pc)
        if digest and digest != self.expected:
            return _LOST
        if not digest:
            self.candidate = None
            return "Attendo la conferma del personaggio caricato. Verifica il salvataggio in BL2."
        members = lobby._members(pc)
        count = len(members)
        if (count != world.Game.NumPlayers or any(p.bIsSaving for p in members)
                or world.Game.TravelCountdownTime or getattr(world.Game,"TravelPostCountdownTime",0)):
            self.candidate = None
            return "Partita in transizione. Attendo la fine del salvataggio o del viaggio."
        if self.pending and now >= self.deadline:
            return _NO_REPLY
        if (self.waiting_gaige is not None and self.zone == zone and idle and not self.pending
                and not self.todo and self.last.hosting and now >= self.next_gaige):
            self.next_gaige = now + 2.
            try:
                guests = _gaige_guests(pc, members)
            except Exception:
                # A partially loaded controller must not suspend the host.
                guests = None
            if guests is not None:
                if guests - self.waiting_gaige:
                    self.todo.append("robot")
                self.waiting_gaige = guests
        if (self.zone != zone or (self.todo and (self.todo[0] != "exit_key" or count > 1))
                or self.detected or (self.recheck and now < self.recheck_until)):
            if self._quick:
                connected = self._connected(force=True)
                if not connected:
                    return _LOST
            if self.client.expected() != self.paired:
                return _LOST
            if self.manual and not server_frontend.online_in_game(pc):
                self.candidate = None
                return _NETWORK
            # A native popup can be open when the first guest joins. Arming
            # the already authorized travel key does not itself start a trip.
            travel_only = (self.zone == zone and self.todo == ["exit_key"] and count > 1
                           and self.last and self.last.hosting and not self.detected)
            if not idle or pc.IsLoadingMoviePlaying() or (pc.PlayerReplicationInfo.bGFxMenuOpen and not travel_only):
                self.candidate = None
                return "Chiudi i menu e attendi la fine del caricamento per completare il profilo."
        self.identity = stamp
        waiting = self._after_travel(zone, now)
        if waiting:
            return waiting
        if self.todo and not self.pending and idle:
            action = self.todo[0]
            if self.last and _active(self.last, action) and not (
                    action == "robot" and (action in self.recovering or self.waiting_gaige is not None)):
                self.recovering.discard(action)
                self.todo.pop(0)
            elif action != "exit_key" or count > 1:
                value = deathtrap.SERVER_TUNING if action == "robot" else _PLAN[action][1]
                if self.runtime.request(action, value, server_session=stamp):
                    self.pending = self.todo.pop(0)
                    self.deadline = now+45
        if self.pending == "repair_farm":
            return "Verifico le funzioni mancanti di Nemici e bottino."
        if self.pending:
            return "Attivo "+_PLAN[self.pending][0]+"."
        if not self.last or self.todo and self.todo[0] != "exit_key":
            return "Chiudi F8 per completare il profilo." if not idle else "Attendo BL2."
        if not self.last.hosting:
            return _LOST
        self._partial_farm(pc, members, previous, idle, now)
        off = [name for key, (name, _) in _PLAN.items()
               if (key != "exit_key" or count > 1)
               and (key != "robot" or self.waiting_gaige is None) and not _active(self.last, key)]
        if self.backup_failed:
            off.insert(0, hosting.BACKUP_FAILURE)
        if count > 1 and not self.last.gate:
            off.append("Raduno")
        if self.last.farm and self.last.farm_warning:
            state = "in attesa" if self.last.farm_warning.startswith("Caricamento") else "parziale"
            off.append(f"Nemici e bottino ({state})")
            if state == "parziale":
                off.extend(label for key,label in _PARTS.items() if key in self.last.farm_missing)
        status = ("Controlla in F8 • "+", ".join(off) if off else
                  "Mod attive. Raduno e viaggio con E in attesa di ospiti." if count == 1 else
                  "Mod del gruppo attive.")
        roster = "Solo l’host" if count == 1 else f"{count} giocatori"
        if count == 1:
            self.distance, self.next_distance = "", 0.
        elif now >= self.next_distance:
            # Keep both initial readings immediate. If both fall on this frame,
            # move the next roster scan halfway between network checks.
            self.distance = _distance(pc)
            self.next_distance = now + (2.5 if now >= next_network else 5.)
        prefix = ("Mod ripristinate dopo il cambio mappa. "
                  if not off and now < self.restored_until else "")
        if now >= next_network:
            network = server_frontend.live_mode(pc)
            next_network = now+5
        self.client.network, self.next_network = network, next_network
        if hasattr(self.client,"presence"):
            try:
                self.client.presence = self.presence.read(pc,zone,members,now,network,
                    getattr(self.runtime,"lobby",None) if idle and not off else None)
            except Exception:
                self.client.presence = None
        return self._request_exit(pc, members, idle, now) or prefix+roster+" in partita. "+status+self.distance

    def _request_exit(self, pc, members, idle, now):
        """Consume only on a complete game-thread poll, never from the rollback observer."""
        packet = getattr(self.client, "presence", None)
        if packet is None:
            return ""
        try:
            nonce = self.client.take_exit(packet)
        except Exception:
            return ""
        if type(nonce) is not str or len(nonce) != 32:
            return ""
        self.client.exit_ack = (nonce, "refused", 0)
        try:
            if (not idle or self.pending or self.backup_failed or not self.paired or not self.expected
                    or not server_link.seats(packet) or not packet[1] or any(packet[3::2])
                    or len(members) != 1 or not self._connected(force=True)
                    or self.client.expected() != self.paired):
                return _EXIT["refused"]
            world, host, slot = pc.WorldInfo, pc.PlayerReplicationInfo, pc.SaveGameFileId
            if (type(slot) is not int or not 1 <= slot <= 65535 or pc.IsPrimaryPlayer() is not True
                    or pc.bReturningToMenu or pc.IsLoadingMoviePlaying() or pc.IsPaused()
                    or pc.bCinematicMode or host.bGFxMenuOpen or pc.CanSaveGame() is not True
                    or server_frontend.character(pc) != self.expected or lobby._identity(pc)[:4] != self.identity
                    or _level(world, True)[0] != self.zone
                    or self.presence.zone != (self.zone, lobby._addr(world.CommittedPersistentLevel))):
                return _EXIT["refused"]
            # A join can start before a guest's PRI is available. Reject any
            # visible connection, spectator or travelling player as well.
            game, driver = world.Game, getattr(world, "NetDriver", None)
            if (world.NetMode != 2 or not lobby._can_move_host(pc, members, maximum=1)
                    or game.EffectiveNumPlayers != 1 or any(getattr(game, name, 0) for name in (
                        "NumTravellingPlayers", "NumPendingPlayers", "NumSpectators", "NumBots"))
                    or len(getattr(driver, "ClientConnections", ()))
                    or game.NumPlayers != 1 or tuple(lobby._members(pc)) != (host,)):
                return _EXIT["refused"]
        except Exception:
            return _EXIT["refused"]
        # Latch before dispatch. BL2 can re-enter a hook or raise after acting.
        # Neither case allows another Continue or another Save and Quit.
        if self.scene.restore()=="error":
            return _EXIT["refused"]
        self.exiting = nonce, slot, now+45
        self.zone = self.client.metrics = self.client.presence = None
        self.client.network = ""
        self.client.exit_ack = (nonce, "saving", slot)
        try:
            pc.ReturnToTitleScreen(False, False)  # bSkipSave, bRemoveSplitPlayer
        except Exception:
            self.client.exit_ack = (nonce, "failed", slot)
        return _EXIT[self.client.exit_ack[1]]

    def _exit_status(self, get_pc, idle, now):
        """Menu confirmation expires on any loss of evidence. Disk verification belongs to the Monitor."""
        nonce, slot, deadline = self.exiting
        previous = self.client.exit_ack[1]
        pending = previous == "saving" and now < deadline
        state = "saving" if pending else "failed"
        if previous == "menu" or pending:
            self.exit_wait = "chiusura del pannello" if not idle else "controller"
            try:
                if idle and self._at_menu(get_pc(), slot):
                    state = "menu"
            except Exception:
                # BL2 may replace the controller during map unload. Once the
                # menu has been confirmed any unreadable sample invalidates it.
                pass
        self.client.exit_ack = (nonce, state, slot)
        if state=="saving":
            return "Salva ed esci · attendo conferma dal gioco · "+self.exit_wait
        if state=="failed" and hasattr(self,"exit_wait"):
            return _EXIT[state]+" Verifica · "+self.exit_wait
        return _EXIT[state]

    def _at_menu(self, pc, slot):
        # Frontend.inspect is intentionally single-use after Continue.
        if (pc is None or pc.bDeleteMe or pc.bReturningToMenu or pc.IsLoadingMoviePlaying()
                or pc.bWaitingForSaveGameId or pc.bWaitingForAsyncCharacterLoad
                or pc.bLoadingCharacterPackageForClassSwitch or pc.IsPrimaryPlayer() is not True):
            return False
        world = pc.WorldInfo
        self.exit_wait = "gruppo al menu"
        level = world.CommittedPersistentLevel
        if len(world.PreparingLevelNames) or tuple(world.GRI.PRIArray) != (pc.PlayerReplicationInfo,):
            return False
        # After ReturnToTitleScreen the frontend can be fully loaded while
        # CommittedPersistentLevel stays null. Verify its owning world instead.
        if level is None:
            self.exit_wait = "mondo del menu"
            path, end, actor = str(world._path_name()).replace(":",".").rpartition(".")
            # UE3 includes the FName instance on this actor (WorldInfo_0).
            name, sep, instance = actor.casefold().partition("_")
            if (not end or name!="worldinfo"
                    or sep and not (instance.isascii() and instance.isdecimal())):
                return False
        else:
            path = str(level._path_name())
        self.exit_wait = "mappa del menu"
        package, _, suffix = path.partition(".")
        if package.casefold() != "menumap" or suffix.casefold().replace(":",".")!="theworld.persistentlevel":
            return False
        self.exit_wait = "menu principale"
        movie = pc.GetFrontendMovie()
        if (movie is None or movie.Class.Name != "FrontendGFxMovie" or movie.GetWPCOwner() != pc
                or movie.bRenderingDisabled or movie.IsOverlayMenuOpen() or pc.GetCharacterSelectMovie() is not None
                or any(getattr(movie, name) is not None for name in server_frontend._DIALOGS)):
            return False
        self.exit_wait = "slot del personaggio"
        if pc.SaveGameFileId!=slot or self.client.expected()!=self.paired:
            return False
        self.exit_wait = "personaggio selezionato"
        if not pc.HasCachedSaveGame():
            return False
        save, current, play = server_frontend._save(pc)
        self.exit_wait = "abbinamento del personaggio"
        return current == slot and server_frontend._digest(save,current,play)==self.expected

    def _watch_rollback(self, get_pc, now):
        """Keep the error latched. Observe only the original, paired host.

        No profile actions, vacancy refreshes, or automatic repair requests
        may run while a previous change is unaccounted for.
        """
        if (not self.problem.startswith(_RESTORE) or not self.attempted
                or not self.identity or not self.paired or not self.expected):
            return
        pc = get_pc()
        if (pc is None or pc.bReturningToMenu or lobby._identity(pc)[:4]!=self.identity
                or pc.IsLoadingMoviePlaying()):
            return
        world = pc.WorldInfo
        zone,_ = _level(world,True)
        if (not zone or world.Game.TravelCountdownTime or getattr(world.Game,"TravelPostCountdownTime",0)
                or server_frontend.character(pc)!=self.expected or self.client.expected()!=self.paired):
            return
        members = lobby._members(pc)
        if len(members)!=world.Game.NumPlayers or any(p.bIsSaving for p in members):
            return
        packet = self.presence.read(pc,zone,members,now,"",None)
        if packet is None:
            return
        mode = server_frontend.live_mode(pc)
        self.zone = zone
        self.observer_role = "host" if len(members)>1 else "solo"
        self.client.network = mode
        self.client.presence = packet

    def _expire_metrics(self, now):
        # A new heartbeat does not make an old ten-second window current.
        # Retain only windows still accepted by server_performance.
        sample = getattr(self.client,"metrics",None)
        if type(sample) is not dict:
            return
        end = sample.get("end")
        if (type(end) not in (float,int) or not 0<=now-end<=12
                or self.zone!=sample.get("zone") or self.candidate):
            self.client.metrics = None

    def tick(self, get_pc, idle):
        now = monotonic()
        if now < self.poll:
            return True
        self.poll = now + .6
        if self.report and getattr(type(self.client),"take_notice",None):
            notice = self.client.take_notice()
            if notice:
                self.report("BL2 Mod | Monitor | "+notice)
        previous = self._read_conflicts
        try:
            active = self._poll(get_pc,idle,now)
        except (OSError,ValueError) as exc:
            if not server_link.busy_io(exc):
                raise
            self._pause(exc)
            return True
        if previous and self.started and active:
            self._read_conflicts = 0
            if self.report:
                self.report(f"BL2 Mod | Monitor | Lettura ripresa · {previous} verifiche rinviate")
        return active

    def _poll(self, get_pc, idle, now):
        if not self.started and now > self.until:
            return False
        if not self.client:
            try:
                self.client = server_link.Client(server_link._root(),background=True)
            except FileNotFoundError:
                return True
            except (OSError, ValueError) as exc:
                return server_link.busy_io(exc)
        connected = self._connected()
        if not connected or self.problem or self.exiting:
            self.client.scene = self.scene.restore()
        if not connected:
            return not self.started
        if not self.started:
            self.observe()
        if hasattr(self.client,"presence"):
            self.client.presence = None
        if self.exiting:
            self.client.metrics = None
            self.client.publish(self._exit_status(get_pc, idle, now))
            return True
        if self.problem:
            self.client.network = ""
            self.observer_role = ""
            try:
                self._watch_rollback(get_pc, now)
            except Exception:
                # An incomplete roster or unloaded object invalidates this
                # sample without replacing the original diagnostic.
                pass
            if not self.observer_role:
                self.client.metrics = None
            self._expire_metrics(now)
            self.client.publish(self.problem)
            return True
        try:
            pc = get_pc()
        except Exception:
            pc = None
        if pc is None:
            self.client.scene = self.scene.restore()
            self.client.network, self.next_network = "", 0.
            self.stable = ""
            self.title.since = None
            self.candidate = None
            self.partial = None
            self.client.publish(_WAIT)
        elif not self.attempted:
            self.client.scene = self.scene.restore()
            self._menu(pc, idle, now)
        else:
            try:
                status = self._world(pc, idle, now)
            except Exception as exc:
                if server_link.busy_io(exc):
                    raise
                self.candidate = None
                status = "Attendo i dati della partita. Verifica la mappa in BL2."
            if status in (_LOST, _TIMEOUT, _NO_REPLY):
                self.problem = status
            # Scope the setting to the verified host and to this map only.
            # Missing data, menus and travel all restore ordinary rendering.
            packet = server_link.seats(getattr(self.client,"presence",None))
            suspend = (getattr(self.client,"suspend_scene",False) is True
                       and idle and not self.problem and not self.exiting and packet and packet[1]
                       and self.client.network in ("Pubblica online","Solo amici online"))
            guests = bool(packet and any(packet[3::2]))
            if guests:
                # Keep the scene on across the last guest leaving and rejoining.
                self.client.scene = self.scene.joining()
            self.graphics.update(pc,now,bool(suspend and not guests and now>=self.scene.resume_after),
                                 guests and not self.exiting and not self.problem)
            self.client.graphics = self.graphics.report()
            if self.graphics.failed:
                self.client.scene = self.scene.restore()
            elif not guests:
                self.client.scene = self.scene.update(pc,suspend and not self.graphics.hold)
            self._expire_metrics(now)
            self.client.publish(status)
        return True
