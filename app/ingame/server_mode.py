"""Host preset, scoped to one monitored launch. All SDK reads are on the game thread."""
from time import monotonic

import server_link
from . import container_loot, lobby, server_frontend
from .menu import _FARM


_PLAN = {"hosting": ("Host permanente", True), "fifth": ("Quinto posto", True),
         "farm": ("Nemici e bottino", _FARM), "missions": ("Missioni in dialogo", True),
         "exit_key": ("Viaggio con E", True)}
_LOST = "Sessione cambiata. Profilo sospeso fino al prossimo avvio."
_WAIT = "Attendo la partita. Verifica eventuali richieste di BL2 sul server."
_TIMEOUT = "Caricamento non confermato. Profilo sospeso. Verifica BL2."
_NO_REPLY = "Attivazione non confermata. Controlla il registro di F8."
_LEVELS = ("TheWorld:PersistentLevel", "TheWorld.PersistentLevel")


def _level_status(world, in_game):
    """The SDK separates subobjects with a colon. Some builds report dots."""
    level = world.CommittedPersistentLevel
    if level is None or len(world.PreparingLevelNames):
        return "Caricamento della mappa in corso."
    package, _, suffix = str(level._path_name()).partition(".")
    if package == "MenuMap":
        return _LOST if in_game else _WAIT
    if package == "Loader":
        return "Caricamento della mappa in corso."
    if not package or suffix not in _LEVELS:
        return "Livello della mappa non riconosciuto. Mod automatiche in attesa."
    return ""


def connect(runtime, bind):
    try:
        folder = server_link._root()
    except (ValueError, OSError):
        # A first launch can race the monitor's process check.
        folder = None
    session = Session(runtime, bind, server_link.Client(folder) if folder else None)
    if session.client and session.client.connected():
        session.observe()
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


class Session:
    def __init__(self, runtime, bind, client):
        self.runtime, self.bind, self.client = runtime, bind, client
        self.front = server_frontend.Frontend()
        self.until, self.poll = monotonic()+45, 0.
        self.started = self.attempted = False
        self.expected = self.stable = self.problem = ""
        self.since = 0.
        self.identity = None
        self.todo = list(_PLAN)
        self.pending, self.last = "", None
        self.deadline = 0.
        self.distance, self.next_distance = "", 0.

    def observe(self):
        self.started = True
        if not self.front.bind(self.bind):
            self.problem = "Menu di BL2 non disponibile. Profilo sospeso."

    def reply(self, result):
        if not self.started or self.problem:
            return
        self.last = result
        action = result.action
        if action == "stop" or (action in ("hosting", "gate") and action != self.pending
                                and not result.hosting):
            self.problem = "Profilo automatico fermato da F8. Controlla lo stato delle mod."
        elif action == self.pending:
            self.pending = ""
            if action == "hosting" and (not result.ok or not result.hosting):
                self.problem = "Host permanente non attivo. Controlla il backup e il registro in F8."
        elif action in self.todo:
            # Manual changes always take priority, even before the first guest joins.
            self.todo.remove(action)
        elif self.identity and action == "tick" and "hosting" not in self.todo and not self.pending:
            if result.role == "guest" or not result.hosting:
                self.problem = _LOST

    def _menu(self, pc, idle, now):
        digest, message = self.front.inspect(pc)
        if not idle or not digest:
            self.stable = ""
            if idle and message == server_frontend._WAIT:
                try:
                    if pc.Pawn is not None and pc.WorldInfo.NetMode in (0, 2) and not _level_status(pc.WorldInfo, False):
                        message = "Partita avviata a mano. Per l’avvio automatico torna al menu principale con Salva ed esci."
                except Exception:
                    pass  # The hint is optional during level transitions.
            self.client.publish(message if idle else "Chiudi F8 per proseguire.")
            return
        expected = self.client.expected()
        if not expected:
            self.stable = ""
            self.client.publish(message+" Abbina questo personaggio nel monitor.", digest)
            return
        if digest != expected:
            self.stable = ""
            self.client.publish("Seleziona in BL2 il personaggio e la partita abbinati al server.")
            return
        if self.stable != digest:
            self.stable, self.since = digest, now
        if now-self.since < 4:
            self.client.publish(message+" Avvio tra pochi secondi. Apri F8 per sospendere.")
            return
        self.attempted = True
        self.expected = expected
        self.deadline = now+180
        try:
            self.client.publish(self.front.launch(pc, expected))
        except ValueError as exc:
            self.problem = str(exc)
            self.client.publish(self.problem)

    def _world(self, pc, idle, now):
        world = pc.WorldInfo
        if pc.bReturningToMenu or world.NetMode == 3:
            return _LOST
        if "hosting" in self.todo and now >= self.deadline:
            return _TIMEOUT
        level_status = _level_status(world, self.identity is not None)
        if level_status:
            return level_status
        stamp = lobby._identity(pc)[:4]
        if self.identity and self.identity != stamp:
            return _LOST
        if pc.Pawn is None or pc.Pawn.bDeleteMe or pc.Pawn.Class.Name != "WillowPlayerPawn":
            return "Attendo che l’host sia in mappa e a piedi."
        digest = server_frontend.character(pc)
        if digest and digest != self.expected:
            return _LOST
        if not self.identity and not digest:
            return "Attendo la conferma del personaggio caricato. Verifica il salvataggio in BL2."
        members = lobby._members(pc)
        count = len(members)
        if count != world.Game.NumPlayers or any(p.bIsSaving for p in members) or world.Game.TravelCountdownTime:
            return "Partita in transizione. Attendo la fine del salvataggio o del viaggio."
        self.identity = stamp
        if self.pending and now >= self.deadline:
            return _NO_REPLY
        if self.todo and not self.pending and idle:
            action = self.todo[0]
            if action != "exit_key" or count > 1:
                if self.runtime.request(action, _PLAN[action][1], server_session=stamp):
                    self.pending = self.todo.pop(0)
                    self.deadline = now+45
        if self.pending:
            return "Attivo "+_PLAN[self.pending][0]+"."
        if not self.last or self.todo and self.todo[0] != "exit_key":
            return "Chiudi F8 per completare il profilo." if not idle else "Attendo BL2."
        if not self.last.hosting:
            return _LOST
        off = [name for key, (name, _) in _PLAN.items()
               if (key != "exit_key" or count > 1) and not getattr(self.last, key)]
        if count > 1 and not self.last.gate:
            off.append("Raduno")
        status = ("Controlla in F8 le mod spente • "+", ".join(off) if off else
                  "Mod attive. Raduno e viaggio con E in attesa di ospiti." if count == 1 else
                  "Mod del gruppo attive.")
        roster = "Solo l’host" if count == 1 else f"{count} giocatori"
        if count == 1:
            self.distance, self.next_distance = "", 0.
        elif now >= self.next_distance:
            self.distance, self.next_distance = _distance(pc), now+5
        return roster+" in partita. "+status+self.distance

    def tick(self, get_pc, idle):
        now = monotonic()
        if now < self.poll:
            return True
        self.poll = now + .6
        if not self.started and now > self.until:
            return False
        if not self.client:
            try:
                self.client = server_link.Client(server_link._root())
            except FileNotFoundError:
                return True
            except (OSError, ValueError):
                return False
        if not self.client.connected():
            return not self.started
        if not self.started:
            self.observe()
        if self.problem:
            self.client.publish(self.problem)
            return True
        try:
            pc = get_pc()
        except Exception:
            pc = None
        if pc is None:
            self.stable = ""
            self.client.publish(_WAIT)
        elif not self.attempted:
            self._menu(pc, idle, now)
        else:
            try:
                status = self._world(pc, idle, now)
            except Exception:
                status = "Attendo i dati della partita. Verifica la mappa in BL2."
            if status in (_LOST, _TIMEOUT, _NO_REPLY):
                self.problem = status
            self.client.publish(status)
        return True
