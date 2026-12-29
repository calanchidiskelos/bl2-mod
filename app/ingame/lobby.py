"""Experimental extra seats on a live BL2 listen server.

All methods except reads of the published status run on the game thread.
Do not change defaults, invite permissions, files or the network driver.
"""
from dataclasses import dataclass
from time import monotonic

import party_size
from deathtrap import PatchError
from . import server_frontend
from .session_tools import connections_ready


_HOST = "Carica una mappa da host. Per la prova si consiglia Solo invito o LAN."
_SHAPE = "Posti della lobby non riconosciuti. Controlla la modalità rete di BL2."
_LOST = "Quinto giocatore OFF. La sessione è cambiata."
_FULL = "Quinto posto occupato. Si chiuderà quando resteranno al massimo quattro giocatori."
_HOST_WAIT = "Attendo un posto libero nella squadra e la fine delle operazioni dell’host."
_HOST_SPLIT = "Limite locale 5. Host separato e quattro posti per gli ospiti nella squadra principale."
_HOST_PENDING = "Separazione host in attesa. Verifico il personaggio e la squadra principale."
_HOST_RETRY = "Separazione host non confermata. Riprovo tra pochi secondi."
_RESET = "BL2 ha cambiato le impostazioni. Verifica la lobby e riattiva il quinto posto."
_UNSURE = "Ripristino dei posti non confermato. Riavvia BL2 prima di ospitare di nuovo."


def _require(test,message=_SHAPE):
    if not test:
        raise PatchError(message)


def _addr(obj):
    return obj._get_address() if obj is not None else 0


def _identity(pc):
    world = pc.WorldInfo
    host = pc.PlayerReplicationInfo
    _require(world.NetMode in (0,2) and world.Game is not None
             and world.Game.Class.Name=="WillowCoopGameInfo"
             and not pc.bDeleteMe and host is not None and host.Owner==pc
             and not host.bDeleteMe and host.WorldInfo==world and world.GRI is not None,_HOST)
    key = tuple(map(_addr,(pc,world,world.GRI,host,world.Game)))
    _require(all(key),_HOST)
    return key


def _members(pc):
    world = pc.WorldInfo
    members = tuple(world.GRI.PRIArray)
    _require(1<=len(members)<=5 and pc.PlayerReplicationInfo in members
             and len(set(map(_addr,members)))==len(members)
             and (world.NetMode==2 or len(members)==1)
             and all(p is not None and p.WorldInfo==world and not p.bDeleteMe
                     and not p.bIsSpectator and not p.bOnlySpectator and not p.bBot
                     and not p.bFromPreviousLevel and not p.bIsInactive for p in members),_HOST)
    return members


def _can_move_host(pc,players,*,maximum=4):
    world,pri,pawn = pc.WorldInfo,pc.PlayerReplicationInfo,pc.Pawn
    return (world.Game.NumPlayers==len(players)<=maximum and not world.Game.TravelCountdownTime
            and not world.Game.TravelPostCountdownTime and not len(world.PreparingLevelNames)
            and not any(world.GRI.ActiveDuels) and not any(world.GRI.PotentialDuels)
            and not any(p.bIsSaving for p in players) and pri.bSaveGameLoaded
            and not pri.InjuredState and not pri.InjuredDeadState
            and not pc.bIsInHolding and pc.TradeManager is None
            and pawn is not None and pawn.Class.Name=="WillowPlayerPawn"
            and not pawn.bDeleteMe and pawn.WorldInfo==world and pawn.Controller==pc
            and pawn.PlayerReplicationInfo==pri and not pawn.InjuredState and pawn.GetHealth()>0)


def _settings(pc):
    # The menu datastore and the live session can point to the same object.
    candidates = []
    try:
        interface = pc.WorldInfo.Game.GameInterface
        candidates.append(interface.GetGameSettings(pc.PlayerReplicationInfo.SessionName))
    except (AttributeError,RuntimeError,ValueError,TypeError):
        pass
    try:
        candidates.append(pc.GetOnlineGameSettingsViaDatastore())
    except (AttributeError,RuntimeError,ValueError,TypeError):
        pass
    result = {}
    for item in candidates:
        if item is not None:
            _require(item.Class.Name=="WillowOnlineGameSettings" and _addr(item)
                     and not str(item.Name).startswith("Default__"))
            result[_addr(item)] = item
    _require(result)
    return result


@dataclass(frozen=True)
class _Seat:
    address: int
    field: str
    original: int
    target: int


def _changes(pc,settings,limit):
    game = pc.WorldInfo.Game
    _require(game.MaxPlayers in (0,4) and game.MaxPlayersAllowed>=0
             and game.MaxPlayersAllowed not in (1,2,3))
    if game.MaxPlayersAllowed<limit:
        yield _Seat(_addr(game),"MaxPlayersAllowed",game.MaxPlayersAllowed,limit)
    yield _Seat(_addr(game),"MaxPlayers",game.MaxPlayers,limit)
    for address,item in settings.items():
        public,private = item.NumPublicConnections,item.NumPrivateConnections
        _require(min(public,private)>=0 and public+private==4 and not item.bIsDedicated)
        # Preserve the invitation policy. Mixed lobbies gain private seats.
        name = "Private" if private else "Public"
        total = private or public
        yield _Seat(address,"Num"+name+"Connections",total,total+limit-4)
        # Open counts change as players join. BL2 owns those counters and
        # refreshes them through the ordinary online settings update.


class Lobby:
    available = False
    limit = 5
    separate_host = False
    identity = None
    status = ""
    closing = False
    changes = ()
    next_check = 0.
    extra_team = None
    original_team = None
    retry_at = 0.
    retry_solo = False
    known = frozenset()
    _four = None
    _last_four_refresh = None

    @property
    def active(self):
        return self.identity is not None

    def clear(self):
        party_size.authorize(None)
        self.separate_host = False
        self.identity = None
        self.closing = False
        self.changes = ()
        self.status = ""
        self.known = frozenset()
        self._four = None
        self._last_four_refresh = None
        self.original_team = None
        self.retry_at = 0.
        self.retry_solo = False

    def _extra(self,pc):
        game = pc.WorldInfo.Game
        if len(game.Teams)==2:
            game.CreateTeam(2,"BL2Mod5")
            _require(_identity(pc)==self.identity and len(game.Teams)==3 and game.Teams[2].TeamIndex==2)
            self.extra_team = self.identity,_addr(game.Teams[2])
        _require(len(game.Teams)==3 and self.extra_team==(self.identity,_addr(game.Teams[2]))
                 and game.Teams[2].TeamIndex==2)
        return game.Teams[2]

    def _owns_split(self,pc):
        teams = pc.WorldInfo.Game.Teams
        return (self.original_team is not None and len(teams)==3
                and self.original_team==_addr(teams[0]) and teams[0].TeamIndex==0
                and self.extra_team==(self.identity,_addr(teams[2])) and teams[2].TeamIndex==2
                and pc.PlayerReplicationInfo.Team==teams[2])

    def _separate(self,pc,players):
        # Only automatic permanent hosts request this. Never change the order
        # of PRIArray, hide a character, flag a spectator or use the AI team.
        game = pc.WorldInfo.Game
        primary = game.Teams[0]
        if (primary.TeamIndex!=0 or self.original_team not in (None,_addr(primary))
                or not _can_move_host(pc,players,maximum=self.limit) or primary.Size!=len(players)
                or not all(p.Team==primary for p in players)):
            # No native team operation has been attempted. This includes the
            # initial save load and a roster whose Team.Size is still stale.
            return None
        extra = self._extra(pc)
        if extra.Size!=0 or _identity(pc)!=self.identity or _members(pc)!=players:
            return False
        self.original_team = _addr(primary)
        try:
            game.ChangeTeam(pc,2,True)
        finally:
            if pc.PlayerReplicationInfo.Team==primary:
                self.original_team = None
        _require(_identity(pc)==self.identity,_LOST)
        return self._owns_split(pc)

    def _try_separate(self,pc,players):
        reason = ""
        try:
            split = self._separate(pc,players)
        except Exception as exc:
            reason = " ("+type(exc).__name__+")"
            try:
                _require(_identity(pc)==self.identity,_LOST)
            except Exception:
                self.clear()
                raise PatchError(_LOST) from None
            split = self._owns_split(pc)
        # The native change can be unavailable before the first guest loads.
        # A refusal is retried slowly, or immediately on the first join.
        self.retry_at = 0.
        self.retry_solo = False
        if split is None:
            return _HOST_PENDING
        if not split:
            self.retry_at = monotonic()+5.
            self.retry_solo = len(players)==1
            return _HOST_RETRY+reason
        return _HOST_SPLIT

    def _objects(self,pc):
        _require(_identity(pc)==self.identity,_LOST)
        objects = _settings(pc)
        objects[_addr(pc.WorldInfo.Game)] = pc.WorldInfo.Game
        return objects

    def _restore(self,pc,objects):
        try:
            _require(_identity(pc)==self.identity,_UNSURE)
        except Exception:
            self.clear()
            raise PatchError(_UNSURE) from None
        failed = False
        if self.original_team is not None:
            try:
                game = pc.WorldInfo.Game
                if self._owns_split(pc):
                    _require(game.Teams[0].Size<4 and _can_move_host(pc,_members(pc)))
                    game.ChangeTeam(pc,0,True)
                _require(_identity(pc)==self.identity and _addr(pc.PlayerReplicationInfo.Team)==self.original_team)
            except Exception:
                failed = True
            # A native team switch can change the world or lose authority.
            # Do not touch settings cached before the call in that case.
            try:
                _require(_identity(pc)==self.identity,_UNSURE)
            except Exception:
                self.clear()
                raise PatchError(_UNSURE) from None
            if failed and self._owns_split(pc) and not getattr(pc,"bReturningToMenu",False):
                self.closing = True
                self.status = _HOST_WAIT
                self.next_check = monotonic()+5.
                return False
        for op in reversed(self.changes):
            try:
                obj = objects[op.address]
                current = getattr(obj,op.field)
                if current==op.target:
                    setattr(obj,op.field,op.original)
                failed |= getattr(obj,op.field)!=op.original
            except Exception:
                failed = True
        if self.changes:
            try:
                pc.SetNeedsUpdateOnlineGameSettings()
            except Exception:
                failed = True
        self.clear()
        _require(not failed,_UNSURE)

    def toggle(self,pc,enable,*,expected=None,separate_host=False):
        if not enable:
            if not self.active:
                return "Quinto giocatore OFF."
            objects = self._objects(pc)
            if len(_members(pc))>4 or pc.WorldInfo.Game.NumPlayers>4:
                self.closing = True
                self.status = _FULL
                return _FULL
            if (self._owns_split(pc) and (pc.WorldInfo.Game.Teams[0].Size>=4
                    or not _can_move_host(pc,_members(pc)))):
                self.closing = True
                self.status = _HOST_WAIT
                return _HOST_WAIT
            if self._restore(pc,objects) is False:
                return self.status
            return "Quinto giocatore OFF. Limite ripristinato."
        _require(self.available,"Evento di ingresso non disponibile in questa versione di BL2.")
        _require(not self.active,"Il quinto posto è già attivo.")
        identity = _identity(pc)
        _require(expected is None or identity[:4]==expected,_LOST)
        world = pc.WorldInfo
        game = world.Game
        players = _members(pc)
        _require(not getattr(pc,"bReturningToMenu",False)
                 and len(players)<=4 and game.NumPlayers==len(players)
                 and world.CommittedPersistentLevel is not None and not len(world.PreparingLevelNames)
                 and not str(world.CommittedPersistentLevel._path_name()).startswith(("MenuMap.","Loader."))
                 and not any(p.bIsSaving for p in players) and not game.TravelCountdownTime,_HOST)
        _require(len(game.Teams)>=2 and game.Teams[0].TeamIndex==0 and game.Teams[1].TeamIndex==1)
        _require(len(game.Teams)==2 or (len(game.Teams)==3 and self.extra_team==(
            identity,_addr(game.Teams[2]))),"La partita usa già squadre personalizzate.")
        objects = _settings(pc)
        changes = tuple(_changes(pc,objects,self.limit))
        _require(identity==_identity(pc) and tuple(map(_addr,players))==tuple(map(_addr,_members(pc))))
        self.identity,self.separate_host = identity,separate_host is True
        self.next_check = 0.
        if self.separate_host:
            self.status = self._try_separate(pc,players)
            if not self._owns_split(pc):
                return self.status
        else:
            self.status = "Limite locale 5. In attesa del quinto giocatore."
        self._publish(pc,players,changes)
        return self.status

    def _publish(self,pc,players,changes):
        # The automatic profile never advertises five seats before the host
        # has actually moved. Re-resolve settings after the native team call.
        objects = {}
        try:
            _require(_identity(pc)==self.identity,_LOST)
            objects = _settings(pc)
            _require(tuple(_changes(pc,objects,self.limit))==changes)
            objects[_addr(pc.WorldInfo.Game)] = pc.WorldInfo.Game
            _require(_identity(pc)==self.identity and _members(pc)==players
                     and pc.WorldInfo.Game.NumPlayers==len(players)<=4)
            _require(not self.separate_host or self._owns_split(pc))
            for op in changes:
                obj = objects[op.address]
                _require(getattr(obj,op.field)==op.original)
                self.changes += (op,)
                setattr(obj,op.field,op.target)
                _require(getattr(obj,op.field)==op.target)
            pc.SetNeedsUpdateOnlineGameSettings()
            _require(_identity(pc)==self.identity,_LOST)
            _require(not self.separate_host or self._owns_split(pc))
        except Exception:
            self._restore(pc,objects)
            raise
        self.known = frozenset(map(_addr,players))
        party_size.authorize(self.identity[:3],self.limit)

    def joined(self,pc,other):
        """ServerInitClientFlags. Never replace or suppress BL2's original event."""
        if not self.active or self.closing or other is None or other==pc:
            return
        if _identity(pc)!=self.identity or pc.WorldInfo.NetMode!=2:
            return
        game = pc.WorldInfo.Game
        pri = other.PlayerReplicationInfo
        if (game.MaxPlayers!=self.limit or other.Class.Name!="WillowPlayerController"
                or other.bDeleteMe or other.WorldInfo!=pc.WorldInfo
                or pri is None or pri.Owner!=other or pri.WorldInfo!=pc.WorldInfo
                or pri.bDeleteMe or pri.bIsSpectator or pri.bOnlySpectator or pri.bBot
                or pri.bIsInactive or pri.bFromPreviousLevel or not game.Teams):
            return
        # During login the new PRI can already be in the array or still pending.
        if _addr(pri) in self.known or len(pc.WorldInfo.GRI.PRIArray)>self.limit:
            return
        previous = [p for p in _members(pc) if p!=pri]
        if self.separate_host:
            return self._join_server(pc,other,previous)
        if len(previous)!=4 or not all(p.Team==game.Teams[0] for p in previous):
            return
        # Only the manual fifth seat puts a guest on the extra team.
        extra = self._extra(pc)
        if pri.Team==extra:
            return
        _require(game.Teams[2].Size==0 and _identity(pc)==self.identity)
        _require(game.ChangeTeam(other,2,True),"BL2 non ha confermato la squadra del quinto giocatore.")
        self.known = self.known.union((_addr(pri),))
        return "Richiesta la squadra per il quinto giocatore."

    def _join_server(self,pc,other,previous):
        """Team 2 belongs exclusively to the host. Guests only join team 0."""
        game,pri = pc.WorldInfo.Game,other.PlayerReplicationInfo
        if len(previous)>=self.limit or not self._owns_split(pc):
            return
        primary = game.Teams[0]
        if (any(p.Team!=primary for p in previous if p!=pc.PlayerReplicationInfo)
                or pri.Team not in (None,primary,game.Teams[2])):
            return
        if pri.Team!=primary:
            if primary.Size>=4 or _identity(pc)!=self.identity or other.PlayerReplicationInfo!=pri:
                return
            _require(game.ChangeTeam(other,0,True) and _identity(pc)==self.identity
                     and other.PlayerReplicationInfo==pri and pri.Team==primary and self._owns_split(pc),
                     "Squadra dell’ospite non confermata.")
        self.known = self.known.union((_addr(pri),))
        return "Ospite nella squadra principale."

    def refresh_vacancies(self,pc,members,*,public_level=None):
        """Request a native refresh. Only BL2 owns the open counts."""
        if (not self.active or not self.separate_host or self.closing or not self.changes
                or (len(members)==4 and self._last_four_refresh is not None
                    and monotonic()-self._last_four_refresh<30.)
                or not 1<=len(members)<self.limit or _identity(pc)!=self.identity):
            return False
        def ready():
            world = pc.WorldInfo
            game = world.Game
            return (world.NetMode==2 and not pc.bReturningToMenu
                    and (public_level is None or _addr(world.CommittedPersistentLevel)==public_level)
                    and not pc.IsLoadingMoviePlaying() and not pc.IsPaused()
                    and not pc.PlayerReplicationInfo.bGFxMenuOpen and self._owns_split(pc)
                    and _members(pc)==tuple(members)
                    and all(p.bSaveGameLoaded and not p.bIsSaving for p in members)
                    and all(p.Team==game.Teams[0] for p in members if p!=pc.PlayerReplicationInfo)
                    and getattr(game,"EffectiveNumPlayers",len(members))==len(members)
                    and connections_ready(world,members))
        if not ready():
            return False
        if public_level is not None and server_frontend.live_mode(pc)!=server_frontend._PUBLIC:
            return False
        objects = self._objects(pc)
        if public_level is not None:
            settings = [v for k,v in objects.items() if k!=_addr(pc.WorldInfo.Game)]
            if not settings or not all(s.NumPublicConnections==self.limit and s.NumPrivateConnections==0
                    and s.bShouldAdvertise and s.bAllowJoinInProgress and not s.bIsLanMatch for s in settings):
                return False
        # The native settings lookup may have admitted a new connection.
        if (any(op.address not in objects or getattr(objects[op.address],op.field)!=op.target
                for op in self.changes) or _identity(pc)!=self.identity or not ready()):
            return False
        if len(members)==4:
            # Coalesce with the Monitor's departure refresh, even on failure.
            self._last_four_refresh = monotonic()
        pc.SetNeedsUpdateOnlineGameSettings()
        return True

    def _last_seat(self,pc,players,level,objects):
        # The friends panel can report 4/4 while the public game still has
        # an open seat. Ask once after a stable transition, even without IPC.
        if (len(players)!=4 or not self.changes or pc.WorldInfo.NetMode!=2
                or any(obj.NumPublicConnections!=self.limit for k,obj in objects.items()
                       if k!=self.identity[-1])):
            self._four = None
            return
        key = _addr(level),frozenset(map(_addr,players))
        now = monotonic()
        if not self._four or key!=self._four[0]:
            self._four = key,now
            return
        since = self._four[1]
        if since is None or now-since<5.:
            return
        if now-since>45. or (self._last_four_refresh is not None and self._last_four_refresh>=since):
            self._four = key,None
            return
        try:
            if self.refresh_vacancies(pc,players,public_level=key[0]):
                self._four = key,None
                return "Quattro presenti su cinque. Richiesto a BL2 l’aggiornamento della lobby pubblica."
        except Exception:
            self._four = key,None
            return "Aggiornamento della lobby pubblica non confermato."

    def _guest_status(self,pc,players):
        # PostLogin and travel can replace an earlier team assignment. Only
        # repair a single misplaced guest in the extra team we still own.
        teams = pc.WorldInfo.Game.Teams
        guests = [p for p in players if p!=pc.PlayerReplicationInfo]
        misplaced = [p for p in guests if p.Team!=teams[0]]
        if not misplaced:
            return f"Host separato. Ospiti nella squadra principale {len(guests)}/4."
        if (len(misplaced)==1 and misplaced[0].Team==teams[2] and teams[2].Size==2
                and teams[0].Size==len(guests)-1 and monotonic()>=self.retry_at
                and _can_move_host(pc,players,maximum=self.limit)):
            pri = misplaced[0]
            owner = pri.Owner
            if (owner is not None and owner.Class.Name=="WillowPlayerController" and not owner.bDeleteMe
                    and owner.WorldInfo==pc.WorldInfo and owner.PlayerReplicationInfo==pri
                    and _can_move_host(owner,players,maximum=self.limit)):
                self.retry_at = monotonic()+5.
                if self._join_server(pc,owner,[p for p in players if p!=pri]):
                    self.retry_at = 0.
                    return f"Host separato. Ospiti nella squadra principale {len(guests)}/4."
        return "Squadra degli ospiti non confermata."

    def check(self,get_pc):
        if not self.active or monotonic()<self.next_check:
            return
        self.next_check = monotonic()+1.
        try:
            pc = get_pc()
            _require(_identity(pc)==self.identity and len(pc.WorldInfo.GRI.PRIArray)<=self.limit)
        except Exception:
            self.clear()
            return _UNSURE
        try:
            world = pc.WorldInfo
            level = world.CommittedPersistentLevel
            if getattr(pc,"bReturningToMenu",False) or (
                    level is not None and str(level._path_name()).startswith("MenuMap.")):
                try:
                    if world.Game.NumPlayers<=4 and len(_members(pc))<=4:
                        self._restore(pc,self._objects(pc))
                        return _LOST
                    return _UNSURE
                finally:
                    self.clear()
            if len(world.PreparingLevelNames) or level is None or str(level._path_name()).startswith("Loader."):
                return
            players = _members(pc)
            if len(players)<self.limit:
                self.known = self.known.intersection(map(_addr,players))
            # During a join, PRIArray and NumPlayers can change in either order.
            # A provisional capacity must not latch a shutdown of the host split.
            if self.separate_host and not connections_ready(world,players):
                return
            if self.closing:
                if len(players)<=4 and world.Game.NumPlayers<=4:
                    previous = self.status
                    result = self.toggle(pc,False)
                    return result if result!=previous else None
                return
            objects = self._objects(pc)
            if any(op.address not in objects or getattr(objects[op.address],op.field)!=op.target
                   for op in self.changes):
                if self.separate_host and (_members(pc)!=players or not connections_ready(world,players)):
                    return
                if len(players)<5 and world.Game.NumPlayers<=4:
                    self._restore(pc,objects)
                    return _RESET
                self.status = f"{len(players)} presenti. BL2 ha cambiato i posti della lobby."
                self.closing = True
                return self.status
            if self.separate_host:
                # BL2 may return everyone to team 0 after travel. Move only
                # the host, and only in this same verified, fully loaded world.
                if not self._owns_split(pc):
                    if monotonic()<self.retry_at and not (self.retry_solo and len(players)>1):
                        return
                    if not self.changes:
                        _require(len(players)<=4)
                        changes = tuple(_changes(pc,_settings(pc),self.limit))
                    text = self._try_separate(pc,players)
                    if not self.changes and self._owns_split(pc):
                        self._publish(pc,players,changes)
                else:
                    text = self._guest_status(pc,players)
                    notice = self._last_seat(pc,players,level,objects)
                    if notice:
                        return notice
            elif len(players)==5:
                count = sum(p.Team==world.Game.Teams[0] for p in players)
                extra = len(world.Game.Teams)==3 and any(p.Team==world.Game.Teams[2] for p in players)
                text = ("Cinque giocatori rilevati nella partita." if count==4 and extra else
                        "Cinque presenti. Squadra del quinto giocatore non confermata.")
            else:
                text = "Limite locale 5. In attesa del quinto giocatore."
            if self.status!=text:
                self.status = text
                return text
        except Exception:
            if not self.active:
                return _UNSURE
            text = "Verifica del quinto posto in attesa."
            if self.status!=text:
                self.status = text
                return text
