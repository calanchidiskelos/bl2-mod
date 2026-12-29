"""BL2 canvas and key events. SDK objects never leave the game thread."""
import os
from time import monotonic, monotonic_ns
from types import SimpleNamespace

from . import map_target, system_pointer
from .events import BLOCK, Events, Phase
from .driver import Driver
from .objects import GameObjects
from .fifth_damage import FifthDamage
from .onslaught import Onslaught
from .vendors import Vendors
from .damage_watch import DamageWindow
from .menu import Page, travel_notice
from .version import VERSION
from .panel import Panel
from .panel_input import PRESS, RELEASE, PanelInput
from .rank50 import Rank50
from .revive import Revive
from .session_tools import ServiceGuard
from .voice import Voice
from .pacing import Pacing, Window


_VIEW = "WillowGame.WillowGameViewportClient:"
_DEATH = "WillowGame.WillowPawn:DropLootOnDeath"
_DAMAGE = "WillowGame.WillowAIPawn:TakeDamage"
_PICKUP = "WillowGame.WillowPlayerController:PickupPickupable"
_CLONE = "WillowGame.WillowPlayerController:CloneAndGiveToCoopPawns"
_TRAVEL = "WillowGame.WillowGameInfo:"
_TRAVEL_EVENTS = ("CheckMapChangeConditions","InitiateTravel","TravelCountdown")
_TRAVEL_METHODS = frozenset(_TRAVEL+name for name in _TRAVEL_EVENTS)
_SHOP_STAGE = "WillowGame.WillowInteractiveObject:SetGameStage"
_REFILL = (_SHOP_STAGE,"WillowGame.WillowVendingMachine:GenerateInventory",
           "WillowGame.WillowVendingMachine:ResetInventory")
_MOVES = ("Engine.PlayerController:ServerMove","Engine.PlayerController:DualServerMove",
          "WillowGame.WillowPlayerController:ShortServerMove")
_DROP_RANKS = ("Comune","Élite o Badass","Super Badass","Ultimate Badass")


def _literal(text):
    return str(text).replace("&","&amp;").replace("<","&lt;").replace(">","&gt;").replace("\n","<br>")


def _primary(pc):
    """PlayerTick may run on several controllers. Only the first local player owns the clock."""
    try:
        return (pc.Class.Name=="WillowPlayerController" and pc.bDeleteMe is False
                and pc.IsLocalPlayerController() is True and pc.IsPrimaryPlayer() is True)
    except Exception:
        return False


class _HostFrames:
    """Intervals from a single clock. Never mix PlayerTick and rendered frames."""
    zone = role = start = last = None
    note = ""
    report = None
    observe_ai = False

    def __init__(self,clock=None):
        self.clock = clock
        self.pacing = Pacing()
        self.window = Window()
        self.hits = self.completed_hits = None

    def drop(self, started):
        # Time only our hooks. The native death handler runs in between.
        if started is not None and self.start is not None:
            self.drop_ns += max(0, monotonic_ns()-started)

    def serviced(self, started):
        # PlayerTick and PostRender both pump services. Sum their actual work
        # between rendered frames, excluding time spent waiting for the game.
        if started is not None and self.start is not None:
            self.pending_ns += max(0, monotonic_ns() - started)

    def section(self,started,kind):
        if started is not None and self.start is not None:
            now = monotonic_ns()
            self.window.section(kind, now-started)
            if kind=="raccolta":
                self.pickup_ns += max(0,now-started)
            if now-started>self.longest_ns:
                self.longest_ns,self.longest = now-started,kind
            return now

    def sample(self,server,panel_open):
        self.report = None
        self.completed_hits = None
        state = server.last if server is not None and server.started is True else None
        # The worker can stop hosting actions on a failed rollback. A fresh
        # read-only observation still permits frame and occupancy telemetry.
        role = ""
        if state is not None:
            if server.problem:
                role = getattr(server,"observer_role","")
            elif state.hosting is True and not state.farm_warning.startswith("Caricamento"):
                role = state.role
        if role not in ("host","solo") or server.candidate or not server.zone:
            if self.zone is not None:
                self.pacing = Pacing()
            self.zone = self.start = self.last = None
            return ""
        now = monotonic_ns()
        if (server.zone!=self.zone or role!=self.role or self.last is None
                or now<self.last or now-self.last>=1_500_000_000):
            gap = now-self.last if self.last is not None else 0
            same = self.zone==server.zone and self.role==role and self.start is not None
            previous_pause = self.pacing.pause
            self.pacing = Pacing()
            if same and not panel_open and gap>=1_500_000_000:
                self.pacing.pause = max(previous_pause,gap)
            self.zone,self.role = server.zone,role
            self.start = None
            self.note = "Fluidità host · La prima misura richiede 10 secondi di gioco con F8 chiuso."
        if panel_open:
            if self.start is not None:
                self.pacing = Pacing()
            # Keep the last complete window available while reading the report.
            self.start = None
        elif self.start is not None:
            gap = now-self.last
            if gap>0:
                # Resolve weak damage observations on the game thread, after
                # validating this clock and before closing the old window.
                self.hits.advance(getattr(server,"presence",None))
                self.frames += 1
                self.window.record(gap)
                self.pacing.observe(gap)
                self.pacing.observe_loot(now,self.window.deaths!=self._seen_deaths,
                                         self.drop_ns,self.pickup_ns)
                self._seen_deaths = self.window.deaths
                self.pickup_ns = 0
                self.ai_total += self.ai_pending
                self.ai_peak = max(self.ai_peak,self.ai_pending)
                if gap>self.peak:
                    # Keep timings for this exact frame, separately from the
                    # independent maxima across the entire ten-second window.
                    self.peak = gap
                    self.peak_at = now
                    self.ai_slow = self.ai_pending
                    self.at_peak = dict(frame_mod_ms=round(self.pending_ns/1e6,2),
                                        frame_drop_ms=round(self.drop_ns/1e6,2))
                    if self.longest:
                        self.at_peak.update(section=self.longest,section_ms=round(self.longest_ns/1e6,2))
                self.longest_ns,self.longest = 0,""
                self.service_ns += self.pending_ns
                self.service_peak = max(self.service_peak, self.pending_ns)
                self.pending_ns = 0
                self.drop_peak = max(self.drop_peak,self.drop_ns)
                self.drop_ns = 0
                self.ai_pending = 0
                if gap>100_000_000:
                    self.slow += 1
            if now-self.start>=10_000_000_000:
                elapsed = (now-self.start)/1e9
                self.report = dict(end=now/1e9, seconds=round(elapsed,3), zone=self.zone, peak_at=self.peak_at/1e9,
                                   fps=round(self.frames/elapsed,1), peak_ms=round(self.peak/1e6,1),
                                   slow=self.slow, mod_ms=round(self.service_peak/1e6,2),
                                   drop_ms=round(self.drop_peak/1e6,2), **self.at_peak)
                self.pacing.schedule(self.report["peak_ms"],self.report["peak_at"])
                self.window.section("bottino",self.drop_peak)
                self.report.update(self.window.report(self.frames,self.pacing))
                self.completed_hits = self.hits
                if self.observe_ai:
                    self.report.update(ai_spawns=self.ai_total,ai_spawn_peak=self.ai_peak,
                                       ai_spawn_slow=self.ai_slow)
                if self.clock:
                    self.report["clock"] = self.clock
                tick = self.clock=="tick"
                unit = "tick/s" if tick else "FPS"
                noun = "tick" if tick else ("fotogramma" if self.slow==1 else "fotogrammi")
                self.note = (f"Fluidità host · {elapsed:.1f} s · {self.frames/elapsed:.1f} {unit} medi · "
                             f"{self.slow} {noun} oltre 100 ms · Durata massima {self.peak/1e6:.0f} ms · "
                             f"Ciclo mod per {'tick' if tick else 'fotogramma'} · Media {self.service_ns/self.frames/1e6:.1f} ms · "
                             f"Picco {self.service_peak/1e6:.1f} ms").replace(".",",")
                self.start = None
        if self.start is None and not panel_open:
            self.start = now
            self.window = Window()
            self.hits = DamageWindow()
            self.frames = self.slow = self.peak = 0
            self.ai_pending = self.ai_total = self.ai_peak = self.ai_slow = 0
            self.pending_ns = self.service_ns = self.service_peak = 0
            self.drop_ns = self.drop_peak = 0
            self.pickup_ns = self._seen_deaths = 0
            self.longest_ns,self.longest = 0,""
        self.last = now
        return self.note


class Bridge:
    def __init__(self,runtime,menu,sdk,events: Events,log):
        self.runtime,self.menu,self.sdk = runtime,menu,sdk
        self.events,self.log = events,log
        self.stopped = False
        self.panel,self.controls = Panel(sdk),PanelInput()
        self.view_size = None
        self.keep_choice = False
        self.page = self.waiting = None
        self.last_frame = self.opened_at = 0.
        self.preferred = 0
        self.pending = self.target = self.destination = None
        self.last_key = None
        self.last_quick = None
        self.use_press = None
        self.last_poll = 0.
        self.seq = 0
        self.errors = set()
        self._chat_seen = set()
        self._chat_hints = {}
        self._sharing_calls = []
        self.drop_depth = 0
        self.logged_drops = set()
        self.server = None
        self._vps = os.environ.get("BL2_MOD_VPS")=="1"
        self._rendered_at = monotonic()
        self._tick_at = self._tick_stamp = None
        self._advancing = False
        self._frames = _HostFrames()
        self._menu_report_after = self._menu_skip_after = 0.
        self._deferred_loot = False
        self.guard = ServiceGuard(log)
        self.runtime.service_paused = self.guard.paused
        self.revive = Revive()
        if hasattr(runtime,"counters"):
            self.revive.on_recovery = runtime.counters.credit
        self.voice = Voice()
        self.rank50 = Rank50()
        self.fifth_damage = FifthDamage()
        self.onslaught = Onslaught()
        self.vendors = Vendors()
        self._index_shops = False
        self.damage_available = False

    def _bind(self,name,call,*,post=False,required=True,ident=None):
        phase = Phase.POST if post else Phase.PRE
        if (name in (_DAMAGE,_DEATH,_PICKUP,_CLONE) or name in _TRAVEL_METHODS or name in _REFILL) and post:
            phase = Phase.POST_UNCONDITIONAL
        ident = "bl2_mod."+(ident or call.__name__)
        def guarded(obj,args):
            if self.stopped:
                return
            try:
                return call(obj,args)
            except Exception as exc:
                # Never echo typed text, game objects or profile data to the log.
                if name not in self.errors:
                    self.errors.add(name)
                    self.log.error(f"BL2 Mod | {name} | {type(exc).__name__} | {str(exc)[:96]}")
                if name not in (_DEATH,_DAMAGE) and not name.startswith(_TRAVEL):
                    self._dismiss()
        try:
            if self.events.listen(name,phase,ident,guarded):
                return True
        except Exception:
            if required:
                raise
        if required:
            raise RuntimeError("Evento non disponibile · "+name)
        self.log.warning("BL2 Mod | evento facoltativo assente | "+name)
        return False

    def start(self, *, monitor=True):
        self._bind(_VIEW+"PostRender",self._frame,post=True,required=not self._vps)
        self._bind(_VIEW+"InputKey",self._viewport_input,required=False)
        self._bind(_VIEW+"InputAxis",self._axis,required=False)
        self._bind("WillowGame.WillowUIInteraction:InputAxis",self._axis,required=False)
        self._bind("WillowGame.WillowUIInteraction:InputKey",self._input)
        self._bind("WillowGame.FrontendGFxMovie:SharedHandleInputKey",self._frontend,required=False)
        self._bind("WillowGame.StatusMenuExGFxMovie:HandleMapInputKey",self._map_key,required=False)
        self._bind("WillowGame.FastTravelStationGFxMovie:extActivate",self._station,required=False)
        self._bind("Engine.PlayerController:PlayerTick",self._player_tick,post=True,ident="_tick")
        for event in ("HandleBadassSkillActivation","SetBadassSkillDisabled",
                      "ServerSetBadassSkillDisabled","SetBadassRewardsEarned",
                      "ServerSetBadassRewardsEarned","ServerAwardBadassReward",
                      "ServerUnpackBadassRewardsEarned"):
            self._bind("WillowGame.WillowPlayerController:"+event,self._rank_changed,
                       post=True,required=False)
        # Do not invalidate a player's native token snapshot on an equipment swap.
        self._bind("WillowGame.WillowPlayerPawn:WeaponChanged",self._weapon_event,
                   post=True,required=False)
        for event in ("WillowGame.WillowPlayerController:ServerPerformReload",
                      "WillowGame.WillowWeapon:TimeWeaponReload"):
            self._bind(event,self._weapon_event,required=False)
        self._bind("WillowGame.WillowPlayerPawn:SetupPlayerInjuredState",
                   self._injured,post=True,required=False)
        self._bind("WillowGame.WillowPlayerPawn:SetInjuredState",
                   self._targeted,post=True,required=False)
        self._bind("WillowGame.WillowPlayerPawn:ClearPlayerInjuredState",
                   self._recovered,post=True,required=False)
        # A missing observer disables the *entire* fallback, never just one
        # of the guards against shared credit or duplicate Second Winds.
        self.wind_available = False
        self.wind_available = all((
            self._bind("WillowGame.WillowAIPawn:Died",self._enemy_dying,required=False),
            self._bind("WillowGame.WillowGameInfo:Killed",self._kill_credit,post=True,required=False),
            self._bind("WillowGame.WillowPlayerPawn:KilledEnemy",self._wind_kill,required=False),
            self._bind("WillowGame.WillowPawn:SetSecondWindReason",self._wind_started,required=False)))
        self.runtime.guest_tp.log = self.log
        for event in _MOVES:
            self._bind(event,self._guest_move,required=False)
        chat = (("Engine.PlayerController:ServerSay",self._guest_chat),
                ("Engine.PlayerController:ServerTeamSay",self._guest_chat),
                ("Engine.GameInfo:Broadcast",self._broadcast),
                ("Engine.GameInfo:BroadcastTeam",self._broadcast),
                ("Engine.BroadcastHandler:BroadcastText",self._delivering),
                ("WillowGame.WillowPlayerController:TeamMessage",self._team_chat),
                ("WillowGame.TextChatGFxMovie:AddChatMessage",self._chat_movie))
        bound = [self._bind(name,handler,required=False) for name,handler in chat]
        self.runtime.guest_tp.available = any(bound)
        # Local display hooks alone cannot stop guest-to-guest chat.
        self.runtime.chat_filter_available = all(bound[:2])
        self._frames.observe_ai = self._bind("WillowGame.WillowAIPawn:PostBeginPlay",
                                             self._ai_spawn,post=True,required=False)
        # The observers neither block damage nor change any of its parameters.
        self.damage_available = (self._bind(_DAMAGE,self._after_damage,post=True,required=False)
                                 and self._bind(_DAMAGE,self._before_damage,required=False))
        for event in _TRAVEL_EVENTS:
            self._travel_hooks(event)
        for event in _REFILL:
            self._vendor_hooks(event)
        opened = self._bind("WillowGame.WillowInteractiveObject:UseObject",self._vendor_open,required=False)
        buying = self._bind("WillowGame.WillowVendingMachine:PlayerBuyItem",self._vendor_buy,required=False)
        self._index_shops = opened and buying
        early = self._bind("WillowGame.WillowPlayerController:ServerInitClientFlags",
                           self._joined,required=False)
        late = self._bind("WillowGame.WillowCoopGameInfo:PostLogin",
                          self._login,post=True,required=False)
        self.runtime.lobby.available = early or late
        if self._bind(_DEATH,self._after_drop,post=True,required=False):
            self._bind(_DEATH,self._before_drop,required=False)
        if self._bind(_PICKUP,self._after_pickup,post=True,required=False):
            self._bind(_PICKUP,self._before_pickup,required=False)
        if self._bind(_CLONE,self._end_sharing,post=True,required=False):
            if self._bind(_CLONE,self._begin_sharing,required=False):
                self._bind("WillowGame.WillowPlayerController:GetCoopPawns",
                           self._sharing,post=True,required=False)
        self.events.command("bl2",self._command)
        if not monitor:
            return
        try:
            from .server_mode import connect
            self.server = connect(self.runtime,self._bind)
            if getattr(self.server,"scene",None) is not None:
                self.server.report = self.log.info
                self.server.scene.weak = getattr(self.sdk,"weak",None)
        except Exception as exc:
            self.log.warning("BL2 Mod | Monitor non disponibile | "+type(exc).__name__)

    def _vendor_hooks(self,event):
        paired = False
        entered = []
        def finish(vm,args):
            if paired and entered and entered.pop():
                note = self.vendors.end()
                if note:
                    log = self.log.warning if "sospeso" in note else self.log.info
                    log("BL2 Mod | "+note)
        def begin(vm,args):
            # An unrelated interactive object can be nested in a vendor event.
            # A destroyed actor must not be dereferenced just to restore a frame.
            entered.append(False)
            if event==_SHOP_STAGE and vm.Class.Name!="WillowVendingMachine":
                return
            rules = self.runtime.vendor_rules()
            note = self.vendors.begin(vm,self._pc,self.sdk,rules)
            entered[-1] = True
            if note:
                self.log.info("BL2 Mod | "+note)
        if self._bind(event,finish,post=True,required=False,ident="shop_end"):
            paired = self._bind(event,begin,required=False,ident="shop_begin")

    def _vendor_buy(self,vm,args):
        self.vendors.purchased(vm,self.sdk)

    def _vendor_open(self,vm,args):
        if vm.Class.Name=="WillowVendingMachine":
            note = self.vendors.opening(vm,args.User,self._pc,self.sdk,self.runtime.vendor_rules())
            if note:
                self.log.info("BL2 Mod | "+note)

    def _travel_hooks(self,event):
        def finish(game,args):
            count = self.runtime.end_travel_check(event,self._pc)
            if type(count) is int and count and monotonic()>=self._menu_report_after:
                self._menu_report_after = monotonic()+5.
                self.log.info(f"BL2 Mod | Viaggio con E | {event} · menu esclusi dal controllo {count}")
            elif type(count) is str and monotonic()>=self._menu_skip_after:
                self._menu_skip_after = monotonic()+5.
                self.log.info(f"BL2 Mod | Viaggio con E | {event} · menu non esclusi · {count}")
        def begin(game,args):
            self.runtime.begin_travel_check(event,self._pc,game,args)
        if (self._bind(_TRAVEL+event,finish,post=True,required=False)
                and self._bind(_TRAVEL+event,begin,required=False)
                and event=="TravelCountdown"):
            self.runtime.allow_host_menu()

    def shutdown(self,*,exiting=False):
        if self.stopped:
            return
        # The interpreter can be finalized on the loader thread. Stop workers
        # there, but never call into the game or detach native hooks from it.
        owner = self.events.is_owner()
        if not exiting:
            self.events.require_owner()
        self.stopped = True
        try:
            self._restore(exiting)
        finally:
            try:
                self.runtime.close(timeout=1.)
            finally:
                if owner:
                    try:
                        self.events.close()
                        if isinstance(self.events.driver, Driver):
                            self.events.driver.close()
                    finally:
                        if isinstance(self.sdk, GameObjects):
                            self.sdk.close()

    def _restore(self,exiting):
        def attempt(name, fn, *args):
            try:
                fn(*args)
            except Exception as exc:
                self.log.warning(f"BL2 Mod | Chiusura | {name} | {type(exc).__name__}")
        if getattr(self.server,"client",None) is not None:
            attempt("Monitor", self.server.client.close)
        if not exiting:
            attempt("Distributori", self.vendors.close)
            if getattr(self.server,"scene",None) is not None:
                attempt("Scena",self.server.scene.restore)
            attempt("Danni", self.fifth_damage.update, self._pc, self.sdk, None)
            attempt("Grado Duro", self.rank50.update, self._pc, self.sdk, False)
            attempt("Rianimazione", self.revive.update, self.sdk, False)
            attempt("Voce", self.voice.update, self._pc, False)
        if self.runtime.lobby.active is True:
            try:
                # At interpreter exit BL2 may already have torn down its world.
                if not exiting:
                    self.runtime.lobby.toggle(self._pc(),False)
            except Exception:
                self.log.warning("BL2 Mod | Verifica del quinto posto non disponibile in chiusura")
            finally:
                self.runtime.lobby.clear()

    def _pc(self):
        engine = self.sdk.find_object("WillowGame.WillowGameEngine","Transient.WillowGameEngine_0")
        return engine.GamePlayers[0].Actor

    def _rank_changed(self,obj,args):
        self.rank50.dirty(obj)

    def _weapon_event(self,obj,args):
        if self.runtime.rank50 is True:
            self.rank50.weapon_event(self._pc,obj)

    def _login(self,obj,args):
        self._joined(getattr(args,"NewPlayer",None),args)

    def _joined(self,obj,args):
        scene = getattr(self.server,"scene",None)
        if scene is not None:
            scene.joining()
        if self.runtime.lobby.active is True:
            try:
                message = self.runtime.lobby.joined(self._pc(),obj)
                if message:
                    self.log.info("BL2 Mod | "+message)
            except Exception as exc:
                self.log.warning("BL2 Mod | Quinto posto non confermato | "+type(exc).__name__)

    def _chat_hint(self,pc,owner,command):
        """Rate-limit private advice without retaining any player text or SDK objects."""
        if (owner==pc or owner.bDeleteMe or owner.WorldInfo!=pc.WorldInfo
                or owner.PlayerReplicationInfo.Owner!=owner):
            return
        key = (pc.WorldInfo._get_address(),owner._get_address())
        now = monotonic()
        if self._chat_hints.get(key,0.)>now:
            return
        self._chat_hints = {k:v for k,v in self._chat_hints.items() if v>now}
        self._chat_hints[key] = now+15.
        self.runtime.guest_tp.tell(pc,owner,"Teleport unavailable." if command else
                                   "Commands only. Type !tp for help.")

    def _route_chat(self,route,obj,args):
        # Only BL2's own controller/PRI, never a display name or a string
        # supplied in chat, can authorize a guest request. Resolve it anew
        # on the game thread. Guests throttles duplicate deliveries.
        limited = self.runtime.commands_only is True
        # Fail closed on player chat, including oversized text, invalid commands,
        # a disabled teleport and SDK failures. Never swallow unrelated events.
        block = limited and route=="rpc"
        try:
            message = getattr(args,"S" if route=="squadra" else "msg",None)
            if message is None and route!="squadra":
                message = getattr(args,"Msg",None)
            if not limited and (type(message) is not str or len(message)>32
                    or not message.strip(" \t").lower().startswith(
                      ("!tp","! tp","!back","!stuck","!ping","!ammo","!mods","!stats"))):
                return
            if route in ("server","delivery","squadra"):
                kind = getattr(args,"Type",None)
                if kind is not None and str(kind).casefold() not in ("say","teamsay"):
                    return
            pc = self._pc() if limited or route!="rpc" else None
            if limited and pc.WorldInfo.NetMode not in (0,2):
                return
            if route=="rpc":
                owner = obj
            elif route=="server":
                if obj!=pc.WorldInfo.Game:
                    return
                owner = args.Sender
                if owner is not None and owner.Class.Name=="WillowPlayerPawn":
                    owner = owner.Controller
                if owner is None or owner.Class.Name!="WillowPlayerController":
                    return
                block = limited
            else:
                if route=="delivery" and obj!=pc.WorldInfo.Game.BroadcastHandler:
                    return
                pri = args.SenderPRI if route=="delivery" else args.PRI
                if pri is None or pri.Class.Name!="WillowPlayerReplicationInfo":
                    return
                if route=="squadra" and self.runtime.guest_tp.is_reply(obj,message) is True:
                    return
                block = limited and route!="chat"
                # BroadcastText and TeamMessage may run once per recipient.
                # Only process the host's copy and suppress the remaining copies.
                if ((route=="delivery" and args.Receiver!=pc) or (route=="squadra" and obj!=pc)):
                    return BLOCK if block else None
                owner = pri.Owner
                if owner is None or owner.PlayerReplicationInfo!=pri:
                    return BLOCK if block else None
            command = not limited or self.runtime.guest_tp.is_command(message)
            if command and self.runtime.guest_command(self._pc,owner,message) is True:
                if route not in self._chat_seen:
                    self._chat_seen.add(route)
                    self.log.info("BL2 Mod | Teleport ospiti | canale "+route)
                return BLOCK
            if block:
                self._chat_hint(pc,owner,command)
        except Exception:
            self.runtime.guest_tp.note("hook")
        return BLOCK if block else None

    def _guest_move(self,owner,args):
        # Observation only. The ordinary service tick handles corrections.
        self.runtime.guest_tp.observe_move(owner,args)

    def _guest_chat(self,owner,args):
        return self._route_chat("rpc",owner,args)

    def _broadcast(self,game,args):
        return self._route_chat("server",game,args)

    def _delivering(self,handler,args):
        return self._route_chat("delivery",handler,args)

    def _team_chat(self,recipient,args):
        return self._route_chat("squadra",recipient,args)

    def _chat_movie(self,movie,args):
        return self._route_chat("chat",movie,args)

    def _ai_spawn(self,pawn,args):
        # Count AI initialization events, including friendlies. Do not inspect
        # the freshly constructed actor or retain it beyond the callback.
        if self._frames.start is not None:
            self._frames.ai_pending += 1

    def _enemy_dying(self,pawn,args):
        if self.wind_available:
            self.revive.dying_enemy(pawn,getattr(args,"Killer",None))

    def _kill_credit(self,game,args):
        if self.server is not None and hasattr(self.runtime,"counters"):
            self.runtime.counters.killed(game,args)
        if self.wind_available:
            note = self.revive.confirmed_kill(game,args)
            if isinstance(note,str) and note:
                self.log.info("BL2 Mod | "+note)

    def _wind_kill(self,pawn,args):
        self.revive.wind_started(pawn,getattr(args,"aTargetPawn",None))

    def _wind_started(self,pawn,args):
        self.revive.wind_started(pawn,reason=getattr(args,'Reason',None))

    def _injured(self,pawn,args):
        note = self.revive.on_injured(pawn)
        if isinstance(note,str) and note:
            self.log.info("BL2 Mod | "+note)

    def _recovered(self,pawn,args):
        note = self.revive.on_recovered(pawn)
        if isinstance(note,str) and note:
            self.log.info("BL2 Mod | "+note)

    def _targeted(self,pawn,args):
        note = self.revive.on_targeted(pawn)
        if isinstance(note,str) and note:
            self.log.info("BL2 Mod | "+note)

    def _before_pickup(self,player,args):
        self.runtime.begin_pickup(self._pc,player,args)

    def _after_pickup(self,player,args):
        self.runtime.end_pickup()

    def _begin_sharing(self,player,args):
        # CoopPawns in CloneAndGiveToCoopPawns is a local, still empty at entry.
        # Keep the pickup only for the duration of this synchronous call.
        self._sharing_calls.append(None)
        try:
            pickup = args.Pickup
            sample = self.runtime.before_sharing(self._pc,player,pickup)
            self._sharing_calls[-1] = (player,pickup,sample)
        except Exception:
            pass

    def _end_sharing(self,player,args):
        if self._sharing_calls:
            call = self._sharing_calls.pop()
            if call is not None and call[0]==player and call[2] is not None:
                note = self.runtime.after_sharing(self._pc,player,call[2])
                if isinstance(note,str) and note:
                    self.log.info("BL2 Mod | "+note)

    def _sharing(self,player,args):
        if not self._sharing_calls or self._sharing_calls[-1] is None:
            return
        source,pickup,_ = self._sharing_calls[-1]
        if source!=player:
            return
        # This is the array exposed by the post hook, not a receipt.
        data = SimpleNamespace(Pickup=pickup,CoopPawns=getattr(args,"CoopPawns",None))
        note = self.runtime.sharing_note(self._pc,player,data)
        if isinstance(note,str) and note:
            self.log.info("BL2 Mod | "+note)

    def _before_drop(self,pawn,args):
        self.drop_depth += 1
        if self.drop_depth==1:
            if self._frames.start is not None:
                self._frames.window.deaths += 1
            started = monotonic_ns() if self._frames.start is not None else None
            try:
                note = self.runtime.prepare_drops(pawn,self._pc,self.sdk)
                if isinstance(note,str) and note and note not in self.logged_drops:
                    self.logged_drops.add(note)
                    self.log.info("BL2 Mod | Bottino nemici | "+note)
            finally:
                self._frames.drop(started)

    def _after_drop(self,pawn,args):
        self.drop_depth = max(0,self.drop_depth-1)
        if not self.drop_depth:
            started = monotonic_ns() if self._frames.start is not None else None
            try:
                result = self.runtime.finish_drops(pawn,self._pc,self.sdk)
            finally:
                self._frames.drop(started)
            if isinstance(result,str):
                self.log.info("BL2 Mod | Bottino nemici | "+result)
            elif result:
                base,placed,target,tier = result
                category = (tier,base==0,placed<target)
                if category not in self.logged_drops:
                    self.logged_drops.add(category)
                    self.log.info(f"BL2 Mod | Bottino nemici | {_DROP_RANKS[tier]} | Risorse normali {base} | "
                                  f"Aggiunte confermate {placed}/{target}")

    def _dismiss(self):
        self.pending = self.target = self.destination = None
        self.menu.close()
        self._render(None)

    def _render(self,page):
        """Switch immutable page data. Never open or close a BL2 movie."""
        self.waiting = None
        if page is None:
            self.page = None
            self.view_size = None
            self.controls.close()
            self.preferred = 0
            return
        if not self.controls.opened:
            self.opened_at = monotonic()
            self.last_frame = 0.
            self.seq += 1
        if getattr(page,"busy",False) is True:
            # Keep rows stable while a short query or toggle runs. The bridge
            # accepts no second action until its result replaces the wait state.
            self.waiting = (page,monotonic())
            if self.page is None:
                self.controls.show(1)
            return
        # A toggle redraws its label in place. Keep the arrow at the click
        # point, but always reset focus when a new page or confirmation opens.
        keep = (self.page is not None and self.page.title==page.title and
                len(self.page.buttons)==len(page.buttons) and
                (page.title=="BL2 Mod" or any(b.endswith(("  ·  ON","  ·  OFF")) for b in page.buttons))
                and page.buttons[0]!="Annulla")
        if not keep:
            self.controls.show(len(page.buttons),self.preferred if page.title=="BL2 Mod" else 0)
        self.preferred = 0
        self.page = page
        self.keep_choice = page.buttons[0]=="Annulla"

    def _pointer(self,*,click=False):
        point = system_pointer.sample()
        if point:
            point = self.panel.point(*self.view_size,*point) if self.view_size else ()
        previous = self.controls.index
        self.controls.pointer(point,click=click)
        self.panel.shortcut = self.controls.shortcut
        if self.keep_choice and not click:
            self.controls.index = previous
        self.keep_choice = False
        return "Windows" if point else "fuori finestra" if point==() else "gioco"

    def _before_damage(self,obj,args):
        if self.damage_available and self._frames.start is not None:
            self._frames.hits.begin(obj,args,getattr(self.server,"presence",None))

    def _after_damage(self,obj,args):
        if self.damage_available and self._frames.start is not None:
            self._frames.hits.end(obj,self.sdk,args)

    def _performance(self,report):
        # Piggyback on the next ordinary heartbeat. No new file writes here.
        from .server_mode import performance_context
        start = monotonic_ns()
        presence = getattr(self.server,"presence",None)
        seats = getattr(presence,"slots",None)
        report.update(performance_context(self._pc(), self._frames.pacing, seats))
        hits = self._frames.completed_hits
        if not self.damage_available:
            report["hits"] = [0,None,None,None,None]
        elif (hits is not None and seats and "pings" in report
              and [entry[0] if entry else None for entry in self._frames.pacing.slots]==seats):
            packet = hits.packet(presence,report)
            if packet is not None:
                report["hits"] = packet
        since = report["end"]-report["seconds"]
        report["worker_ms"] = self.runtime.worker_peak(since)
        report.update(self.runtime.scan_metrics(since))
        playing = report.get("playing")
        self.runtime._active_guests = (report["end"],playing) if type(playing) is int else None
        if hasattr(type(self.runtime),"stats"):
            report.update(self.guard.snapshot())
            totals = self.runtime.stats()
            for source,target in (("active_enemies","hostiles"),("fighting","fighting")):
                value = totals.pop(source,None)
                if type(value) is int:
                    report[target] = value
            # This vector describes the scan, not cumulative equipment totals.
            # Keep it outside the compact stats_v1 fallback on large lobbies.
            dens = totals.pop("dens",None)
            if (type(dens) in (tuple,list) and len(dens)==8 and
                    all(type(n) is int and 0<=n<=65535 for n in dens) and dens[-1]<=1):
                report["dens"] = list(dens)
            report["stats"] = totals
            report["missing"] = list(getattr(self.server.last,"farm_missing",()))
        if hasattr(type(self.runtime),"diagnostics"):
            try:
                checks = [*self.runtime.diagnostics(),*self.onslaught.diagnostics()]
                if len(checks)==9 and all(type(n) is int and 0<=n<=65535 for n in checks):
                    report["checks"] = checks
            except Exception:
                pass  # Optional counters must never suppress the heartbeat.
        graphics = getattr(self.server,"graphics",None)
        if graphics is not None:
            report["muzzle"] = [graphics.guard.shots,graphics.guard.stalls]
        self.server.client.metrics = report
        # Time spent here falls inside the *next* render interval.
        self._frames.section(start,"telemetria")
        self._frames.serviced(start)

    def _player_tick(self,pc,args):
        if self._advancing:
            return
        now = monotonic()
        # Normal launches keep PostRender as their clock. A monitored host
        # can recover even if disabling its scene also silences PostRender.
        if not self._vps and (now-self._rendered_at<.25 or getattr(self.server,"started",False) is not True):
            return self._tick(pc,args)
        if not _primary(pc):
            return
        try:
            world = pc.WorldInfo
            stamp = world._get_address(),float(world.RealTimeSeconds)
        except Exception:
            stamp = None
        if self._tick_at is not None:
            age = now-self._tick_at
            if age<.001 or (stamp is not None and stamp==self._tick_stamp and age<.25):
                return
        self._tick_stamp,self._tick_at = stamp,now
        self._advance(pc,args,"tick")

    def _advance(self,obj,args,clock):
        if self._advancing:
            return
        self._advancing = True
        try:
            if self._frames.clock!=clock:
                # Discard the partial window and any pressure associated with
                # the previous cadence. Never attribute a switch to a lag spike.
                observe_ai = self._frames.observe_ai
                self._frames = _HostFrames(clock)
                self._frames.observe_ai = observe_ai
                if getattr(self.server,"client",None) is not None:
                    self.server.client.metrics = None
            self._services(obj,args)
        finally:
            self._advancing = False

    def _services(self,obj,args):
        if not self.drop_depth and self.sdk is not None and hasattr(type(self.runtime),"pump_drops"):
            start = monotonic_ns() if self._frames.start is not None else None
            try:
                pending, note = self.guard.call("bonus",self.runtime.pump_drops,
                                               self._pc,self.sdk,self._frames.pacing.loot_level) or (0,None)
                self._frames.window.pending = max(self._frames.window.pending,pending)
                if note:
                    self.log.warning("BL2 Mod | Bottino nemici | "+note)
            except Exception as exc:
                if "pump" not in self.errors:
                    self.errors.add("pump")
                    self.log.warning("BL2 Mod | Coda bonus sospesa | "+type(exc).__name__)
            finally:
                self._frames.drop(start)
        self._tick(obj,args)
        if self.server is not None or self._frames.zone is not None:
            try:
                self.menu.host_frames = self._frames.sample(self.server,self.controls.opened)
                if self._frames.start is None or (self._frames.start==self._frames.last
                                                   and self._frames.report is None):
                    self.runtime._active_guests = None
                self.runtime.pressure = self._frames.pacing.level
                self.runtime.loot_pressure = self._frames.pacing.loot_level
                self.runtime.skip_sweep_at = self._frames.pacing.avoid
                if self._frames.report and self.sdk is not None:
                    self._performance(self._frames.report)
            except Exception:
                # Missing monitor state must never close F8 or interrupt rendering.
                observe_ai = self._frames.observe_ai
                self._frames = _HostFrames(self._frames.clock)
                self.runtime._active_guests = None
                self.runtime.pressure = 0
                self.runtime.loot_pressure = 0
                self.runtime.skip_sweep_at = 0.
                self._frames.observe_ai = observe_ai
                self.menu.host_frames = ""

    def _frame(self,obj,args):
        now = self._rendered_at = monotonic()
        # Draw every real Canvas even when PlayerTick owns gameplay. A VPS
        # can still advance through title screens without a local controller.
        if self._tick_at is None or now-self._tick_at>=.25:
            self._advance(obj,args,"render" if self._vps else None)
        elif not self._vps:
            # This first returning frame follows work already done by the
            # primary controller. Give the next PostRender its normal turn.
            self._tick_at = self._tick_stamp = None
        if not self.controls.opened:
            return
        now = monotonic()
        first = not self.last_frame
        self.last_frame = now
        if self.waiting and now-self.waiting[1]>.32 and self.page is not self.waiting[0]:
            self.page = self.waiting[0]
            self.controls.show(1)
        if self.page is not None:
            self.view_size = args.Canvas.SizeX,args.Canvas.SizeY
            mode = self._pointer()
            self.panel.draw(args.Canvas,self.page,self.controls.index,self.controls.drawn_cursor)
            if first or self.opened_at:
                self.log.info(f"BL2 Mod {VERSION} | F8 | pannello {self.seq} | "
                              f"{args.Canvas.SizeX} x {args.Canvas.SizeY} | "
                              f"mouse {mode} | font {self.panel.face_name}")
                self.opened_at = 0.

    def _notice(self,msg):
        if not msg:
            return
        try:
            pc = self._pc()
            hud = pc.GetHUDMovie()
            if hud is not None:
                hud.AddTrainingText(_literal(msg[:200]),"BL2 Mod",3.5,
                                    self.sdk.make_struct("Core.Object.Color"),"",False,0,
                                    pc.PlayerReplicationInfo,True,0)
        except Exception:
            pass

    def _toggle(self):
        now = monotonic()
        if self.last_key is not None and now-self.last_key<.25:
            return
        self.last_key = now
        if self.menu.visible or self.controls.opened or self.pending or self.target:
            self._dismiss()
        else:
            self._render(self.menu.home())

    def _key(self,key,event):
        pressed = event==PRESS
        if key=="F7":
            # BL2 sends the same event through several input layers.
            if pressed and (self.last_quick is None or monotonic()-self.last_quick>1.):
                self.last_quick = monotonic()
                if (not self.pending and not self.waiting and not self.target
                        and not self.menu.suspended and not self.controls.alt_down
                        and (getattr(self.page,"shortcuts",False)
                             or not (self.controls.opened or self.menu.visible))):
                    try:
                        typing = self._pc().bIsTyping
                    except (AttributeError,ValueError,RuntimeError,IndexError,TypeError):
                        typing = True
                    if not typing:
                        self._render(self.menu.quick_travel())
            elif event==RELEASE:
                self.last_quick = None
            return BLOCK,True
        # Remote desktop clients can consume function keys. Only a monitored
        # host gets this extra shortcut, never while typing in game chat.
        if (key=="Insert" and self.server is not None and self.server.started
                and (self.controls.opened or not getattr(self._pc(),"bIsTyping",True))):
            key = "F8"
        if key=="F8":
            if pressed:
                self._toggle()
            elif event==RELEASE:
                self.last_key = None
            return BLOCK,True
        if not self.controls.opened:
            handled,_ = self.controls.key(key,int(event))
            if handled:
                return BLOCK,True
            return
        old = self.controls.index
        if pressed and key.casefold()=="leftmousebutton" and not self.waiting:
            # The user may have moved after the last PostRender.
            self._pointer(click=True)
        handled,action = self.controls.key(key,int(event))
        if not handled:
            return
        if self.waiting:
            self.controls.index = old
            if action in ("close","back") or (self.page is self.waiting[0]
                                               and action in ("number","select")):
                self._dismiss()
        elif action in ("quick","list") and not self.pending and getattr(self.page,"shortcuts",False):
            self._render(self.menu.quick_travel(direct=action=="quick"))
        elif action=="close":
            self._dismiss()
        elif action=="back":
            # A back press before the next game tick cancels an uncommitted click.
            self.pending = ("back",0)
        elif action in ("select","number") and not self.pending and self.page:
            if action=="number":
                # Shortcuts highlight confirmation choices without committing them.
                if self.page.buttons[0]=="Annulla":
                    return BLOCK,True
                action = "select"
            self.pending = (action,self.controls.index)
        return BLOCK,True

    def _viewport_input(self,obj,args):
        return self._game_key(args.Key,args.EventType)

    def _axis(self,obj,args):
        if self.controls.opened and self.controls.axis(args.Key,args.Delta):
            return BLOCK,True

    def _input(self,obj,args):
        return self._game_key(args.Key,args.Event)

    def _game_key(self,key,event):
        # The viewport and UI interaction may see the same physical key.
        if key=="E" and self.use_press is not None:
            when,claimed = self.use_press
            if event==RELEASE:
                self.use_press = None
            if event!=PRESS or monotonic()-when<.05:
                return (BLOCK,True) if claimed else None
            self.use_press = None
        result = self._key(key,event)
        if result is not None:
            return result
        if (key=="E" and event==PRESS and not self.controls.opened
                and not self.pending and not self.target and not self.menu.visible
                and self.menu.state and self.menu.state.exit_key and self.menu.state.role=="host"):
            pc = self._pc()
            pri = getattr(pc,"PlayerReplicationInfo",None)
            if getattr(pc,"bIsTyping",True) or getattr(pri,"bGFxMenuOpen",1)!=0:
                return
            claimed,reason = self.runtime.intercept_exit(pc._get_address())
            self.use_press = monotonic(),claimed
            if claimed:
                self.log.info("BL2 Mod | Viaggio con E | uscita verificata")
                return BLOCK,True
            if reason:
                self.log.warning("BL2 Mod | Viaggio con E | "+reason)

    def _station(self,movie,args):
        """Observe the host's destination confirmation. BL2 always handles the original call."""
        state = self.menu.state
        if (not state or not state.exit_key or state.role!="host" or self.controls.opened
                or self.pending or self.waiting or self.target or self.menu.visible):
            return
        prefix = "BL2 Mod | Viaggio rapido | "
        try:
            pc = self._pc()
            controller = pc._get_address()
            owner = movie.WPCOwner
            # The station itself is a native menu, so bGFxMenuOpen is expected here.
            if (not controller or owner is None or owner._get_address()!=controller
                    or pc.bIsTyping or movie.bClosing):
                self.log.warning(prefix+"menu dell’host non confermato")
                return
            index = args.LocationIndex
            stations = movie.LocationStationDefinitions
            if type(index) is not int or not 0<=index<len(stations):
                self.log.warning(prefix+"indice della destinazione non valido")
                return
            station = stations[index]
            if (station is None or station.Class.Name!="FastTravelStationDefinition"
                    or station.bSendOnly):
                self.log.warning(prefix+"destinazione non disponibile")
                return
            screen,destination = movie._get_address(),station._get_address()
            if not screen or not destination:
                self.log.warning(prefix+"menu o destinazione non validi")
                return
            prepared,reason = self.runtime.intercept_station(controller,screen,index,destination)
        except Exception as exc:
            self.log.warning(prefix+"verifica non riuscita · "+type(exc).__name__)
            return
        if prepared:
            self.log.info(prefix+"destinazione verificata, attendo il conto alla rovescia")
        else:
            self.log.warning(prefix+(reason or "assistenza non disponibile"))

    def _frontend(self,obj,args):
        return self._key(args.ukey,args.uevent)

    def _command(self,line,length):
        if self.stopped or self.pending or self.controls.opened or self.menu.visible or self.target:
            return
        if (isinstance(line,str) and line.isascii() and len(line)<=32 and line.isprintable()
                and line.lstrip().lower().startswith("bl2 ")):
            self.pending = ("command",line)

    def _map_message(self,msg):
        self.target = self.destination = None
        self._render(Page("Teletrasporto",msg,("Chiudi",)))

    def _map_key(self,movie,args):
        if (args.ukey!="T" or args.uevent!=PRESS or self.controls.opened
                or self.pending or self.target or self.menu.visible
                or getattr(self._pc(),"bIsTyping",True)):
            return
        marker = map_target.capture(movie)
        if marker is None:
            self._map_message("Evidenzia un rombo o una stazione con il riquadro del nome visibile. "
                              "Puoi anche usare F8 e Tutte le destinazioni.")
        elif self.runtime.request("travel"):
            self.target = (self.sdk.weak(movie),marker,monotonic())
        else:
            self._map_message("Attendi la fine dell’operazione in corso.")
        return BLOCK,True

    def _same_icon(self):
        movie,selection,when = self.target
        current = movie()
        return (monotonic()-when<=15 and current is not None
                and map_target.capture(current)==selection)

    def _map_preview(self,reply):
        if not self._same_icon():
            self._dismiss()
            return
        if not reply.ok or reply.travel is None:
            self._map_message(reply.message)
            return
        point = map_target.match(self.target[1],reply.travel)
        if point is None or not point.allowed:
            self._map_message("Nessuna corrispondenza sicura per questa icona. "
                              "Chiudi il messaggio e usa F8 e Tutte le destinazioni.")
            return
        self.destination = point
        title,message = travel_notice(point) or (
            "Teletrasporto",f"{point.label} · {point.distance} unità\n"
            "Sposti solo il tuo personaggio. Potresti saltare una fase della missione.")
        self._render(Page(title,message,("Annulla","Teletrasportami")))

    def _dispatch(self,action,value):
        if self.target:
            point = self.destination
            confirmed = action=="select" and value==1 and point and self._same_icon()
            self._dismiss()
            if confirmed:
                if not self.runtime.request("jump",point):
                    self._map_message("Partita occupata. Ripeti la selezione.")
            return
        if action=="command":
            self._render(self.menu.command(value))
        elif self.menu.visible:
            if action=="select" and self.page and self.page.title=="BL2 Mod":
                self.preferred = value
            self._render(self.menu.back() if action=="back" else self.menu.select(value))
        else:
            self._dismiss()

    def _tick(self,obj,args):
        now = monotonic()
        if self.controls.opened and now-(self.last_frame or self.opened_at)>1.5:
            # Lose focus if the viewport disappears, including during travel.
            self.log.warning("BL2 Mod | F8 | viewport non disponibile")
            self._dismiss()
        if now-self.last_poll<.045:
            return
        self.last_poll = now
        started = monotonic_ns() if self._frames.start is not None else None
        call = self.guard.call
        call("teleport",self.runtime.service_guests,self._pc)
        mark = self._frames.section(started,"teleport")
        if hasattr(type(self.runtime),"sample_combat"):
            self.runtime.sample_combat(self._pc)
        lobby_note = call("lobby",self.runtime.service_lobby,self._pc)
        damage_note = call("damage",self.fifth_damage.update,self._pc,self.sdk,self.runtime.lobby)
        if damage_note:
            self.log.info("BL2 Mod | "+damage_note)
        if isinstance(lobby_note,str) and lobby_note:
            self.log.info("BL2 Mod | Lobby | "+lobby_note)
            self._notice(lobby_note)
        travel_note = call("travel",self.runtime.service_travel,self._pc,
                           restore=lambda:self.runtime._fast_travel.cancel())
        if travel_note:
            self.log.info("BL2 Mod | Viaggio con E | "+str(travel_note))
        mark = self._frames.section(mark,"lobby e viaggio")
        call("quest",self.runtime.service_quest,self._pc,self.sdk)
        check = call("gate",self.runtime.service_gate,self._pc,self.sdk)
        if check:
            self.log.info("BL2 Mod | Raduno | "+str(check))
            self._notice(str(check))
        mark = self._frames.section(mark,"missioni e raduno")
        if not (self.controls.opened or self.menu.visible or self.target or self.pending):
            call("dialog",self.runtime.service_dialog_skip,self._pc)
            mark = self._frames.section(mark,"dialoghi")
            if self._index_shops:
                self.vendors.observe(getattr(self.runtime,"vendor_index",None))
            if self.vendors.pending(now):
                note = call("vendors",self.vendors.service,self._pc,self.sdk,self.runtime.vendor_rules())
                if note:
                    self.log.info("BL2 Mod | "+note)
                mark = self._frames.section(mark,"distributori")
            # Yield one service turn at most. Never defer chat, revives,
            # team changes, travel or the native pickup callbacks.
            limit = (3_500_000,2_500_000,1_500_000)[self._frames.pacing.loot_level]
            if not self._deferred_loot and started is not None and mark-started>=limit:
                self._deferred_loot = True
            else:
                self._deferred_loot = False
                note = call("loot",self.runtime.service_loot,self._pc)
                if note:
                    self.log.info("BL2 Mod | "+str(note))
            mark = self._frames.section(mark,"raccolta")
        if self.pending:
            operation,self.pending = self.pending,None
            self._dispatch(*operation)
        for reply in self.runtime.drain():
            if self.server is not None:
                self.server.reply(reply)
            if reply.action=="party_tp":
                status = ("ON" if reply.party_tp else "OFF") if reply.ok else "non confermato"
                self.log.info("BL2 Mod | Teleport per tutti | "+status)
            elif reply.action in ("commands_only","voice_muted","rank50"):
                self.log.info("BL2 Mod | "+reply.message)
            elif reply.action=="robot":
                status = "regolazione non confermata"
                if reply.ok:
                    status = reply.robot.label() if reply.robot else "in attesa di Gaige"
                self.log.info("BL2 Mod | Deathtrap | "+status)
            elif reply.action=="assist_exit":
                self.log.info("BL2 Mod | Viaggio con E | "+reply.message)
            elif reply.action=="station_exit":
                self.log.info("BL2 Mod | Viaggio rapido | "+reply.message)
            if self.target and reply.action=="travel" and self.destination is None:
                self._map_preview(reply)
                continue
            quick = reply.action=="quick_travel" and self.menu.awaiting=="quick_travel"
            page = self.menu.refresh(reply)
            if page is not None:
                self._render(page)
            elif quick:
                self._render(None)
            elif reply.action=="quick_travel":
                continue
            elif not self.menu.visible and not self.controls.opened and reply.action not in ("status","tick"):
                self._notice(reply.message)
        state = self.menu.state
        enabled = bool(state and state.hosting is True and state.role in ("solo","host"))
        note = call("revive",self.revive.update,self.sdk,enabled,
                    restore=lambda:self.revive.update(self.sdk,False))
        if note:
            self.log.info("BL2 Mod | "+note)
        note = call("voice",self.voice.update,self._pc,self.runtime.voice_muted is True,
                    restore=lambda:self.voice.update(self._pc,False))
        if note:
            self.log.info("BL2 Mod | "+note)
        mark = self._frames.section(mark,"menu e rianimazione")
        note = call("onslaught",self.onslaught.update,self._pc,self.runtime.lobby,
                    enabled and state.role=="host")
        if note:
            self.log.info("BL2 Mod | "+note)
        note = call("rank",self.rank50.update,self._pc,self.sdk,self.runtime.rank50 is True,
                    restore=lambda:self.rank50.update(self._pc,self.sdk,False))
        if note:
            self.log.info("BL2 Mod | "+note)
        mark = self._frames.section(mark,"grado duro")
        if self.server is not None:
            try:
                idle = not (self.pending or self.menu.visible or self.controls.opened
                            or self.target or self.waiting)
                if not self.server.tick(self._pc,idle):
                    self.server = None
            except Exception as exc:
                if getattr(self.server,"scene",None) is not None:
                    self.server.scene.restore()
                self.server = None
                self.log.warning("BL2 Mod | Monitor sospeso | "+type(exc).__name__)
            self._frames.section(mark,"monitor")
        self._frames.serviced(started)
