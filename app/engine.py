"""One external BL2 session. Actions are opt-in and never loaded from settings."""
from dataclasses import dataclass
from queue import Queue, Empty
from threading import RLock, Thread
from time import monotonic

import auto_collect
import bl2_sdk
import single_quest
import den_scale
import drop_chance
import gear_pools
import mission_auto
import mob_observer
import mod_config
import party_gate
import save_backup
import solo_bl2 as live
from deathtrap import PatchError


@dataclass(frozen=True)
class FarmSettings:
    enemies: int = 3
    loot: int = 3
    randomize: bool = True
    variants: bool = True
    collect: bool = True

    def __post_init__(self):
        if any(type(x) is not int or x not in (1, 2, 3) for x in (self.enemies, self.loot)):
            raise ValueError("Scegli un moltiplicatore da ×1 a ×3.")
        if any(type(x) is not bool for x in (self.randomize, self.variants, self.collect)):
            raise ValueError("Selezione non valida.")


def read_farm():
    return mod_config.read("farm", FarmSettings)


def _farm_requests(choice):
    requests = {}
    if choice.enemies > 1:
        requests["enemies"] = (choice.enemies, choice.variants)
    if choice.loot > 1 or choice.randomize:
        requests["loot"] = (choice.loot, choice.randomize)
    if choice.loot > 1:
        requests["chance"] = ()
    if choice.collect:
        requests["collect"] = ()
    return requests


def _backup():
    try:
        # File times cannot identify the active character across slots or Steam profiles.
        return save_backup.snapshot(all_characters=True)
    except OSError as exc:
        raise OSError("Backup non disponibile. Controlla la cartella dei salvataggi e lo spazio libero.") from exc


@dataclass(frozen=True)
class Report:
    farm: dict
    gate: str
    info: str = ""
    travel: object = None
    message: str = ""
    quests: object = None


class Engine:
    """Keep local tools separate from rules controlled by the verified host."""
    def __init__(self, *, remember_farm=True, fixed_farm=False):
        self._fixed_farm = fixed_farm
        from teleport import Navigator
        self._remember_farm = remember_farm
        self.travel = Navigator()
        self.missions = mission_auto.SideQuests()
        self.single = single_quest.SingleQuest()
        self.mission_status = self.missions
        self._lock = RLock()
        self._mods = self._new_modules()
        self._farm_session = None
        self._signature = self._load_until = None
        self._zone = self._choice = None
        self._settling = None
        self._gate = party_gate.PartyGate()
        self._notes = {}
        self._gate_note = ""
        self._stats = ""

    def _new_modules(self):
        return {"enemies":den_scale.DenScale(fixed=self._fixed_farm),
                "loot":gear_pools.GearPools(fixed=self._fixed_farm),
                "chance":drop_chance.DropChance(), "collect":auto_collect.AutoCollect()}

    @property
    def gate_active(self):
        return self._gate.active

    @property
    def arena_entry(self):
        return self._gate.arena_entry

    @property
    def farm_active(self):
        return any(m.active for m in self._mods.values())

    @property
    def farm_missing(self):
        if not self._choice or not self.farm_active or self._load_until is not None:
            return ()
        return tuple(key for key,mod in self._mods.items() if key in self._notes and not mod.active)

    @property
    def farm_warning(self):
        if not self._choice or not self.farm_active:
            return ""
        if self._load_until is not None:
            return "Caricamento della mappa. Controlli in attesa."
        labels = {"loot":"bottino e filtro Blu+ (armi escluse dal filtro)", "chance":"rilascio standard",
                  "enemies":"nemici", "collect":"raccolta"}
        missing = [labels[key] for key in self.farm_missing]
        if missing:
            return "Funzioni inattive — "+", ".join(missing)+". Consulta il resoconto prima di riattivare."
        return ""

    @property
    def collection_identity(self):
        """Publish only a verified collector's character and committed zone."""
        session,zone,choice = self._farm_session,self._zone,self._choice
        collect = self._mods["collect"]
        if (session and zone and self._load_until is None and choice and choice.collect and collect.active
                and collect._player==session[2]):
            return (*session[2],zone[0])
        return None

    def _loot_context(self):
        """Only expose loot data for the verified character and committed map."""
        session,zone,choice = self._farm_session,self._zone,self._choice
        loot = self._mods["loot"]
        if (session and zone and self._load_until is None and choice and choice.randomize
                and loot.active and loot._player==session[2] and loot._guard
                and loot._guard.level==zone[0]):
            return (*session[2],zone[0]),loot
        return None

    def _loot_rules(self, *, vendor):
        context = self._loot_context()
        if not context:
            return None
        identity,loot = context
        if vendor or loot._money:
            guard = loot._guard
            blocked = guard.blocked.union(row[0] for row in guard.sources)
            names = (frozenset() if vendor else
                     frozenset(source.name for source in loot._money if source.table not in blocked))
            if vendor or names:
                return identity,loot._quantity,names,blocked
        return None

    @property
    def enemy_drop_rules(self):
        """Enemy draws require at least one verified ordinary resource list."""
        return self._loot_rules(vendor=False)

    @property
    def vendor_rules(self):
        """Shop stock is independent of the map's enemy resource lists."""
        return self._loot_rules(vendor=True)

    @property
    def vendor_candidates(self):
        """Address and path hints only. Each actor still needs live validation."""
        context = self._loot_context()
        return getattr(context[1],"_vendor_candidates",()) if context else ()

    @property
    def active(self):
        return self.gate_active or self.farm_active or self.missions_active

    @property
    def missions_active(self):
        return self.missions.active or self.single_active

    @property
    def single_active(self):
        return self.single.active

    def choose_one(self, steam, quest):
        with self._lock:
            if self.missions_active:
                raise PatchError("Concludi le altre operazioni prima di scegliere una missione.")
            if self.gate_active:
                self._require_host(steam)
            message = self.single.start(steam,quest,_backup)
            self.mission_status = self.single
            return self.report(message)

    def set_missions(self, steam, enabled):
        with self._lock:
            if enabled and self.single_active:
                raise PatchError("Concludi la selezione in corso.")
            if enabled and self.gate_active:
                self._require_host(steam)
            msg = self.missions.start(steam,_backup) if enabled else self.missions.stop()
            self.mission_status = self.missions
            return self.report(msg)

    def report(self, message="", travel=None, quests=None):
        info = self._stats
        if self._notes.get("loot")==gear_pools._RESTART:
            # Keep the public status fixed. Only F8 needs the local diagnosis.
            detail = getattr(self._mods["loot"],"restore_detail","")
            if isinstance(detail,str) and detail:
                info = " ".join(filter(None,(info,detail)))
        return Report(self._notes.copy(), self._gate_note, info, travel, message, quests)

    @staticmethod
    def _stop(mod,**options):
        try:
            return mod.stop(**options)
        except Exception:
            return "Ripristino non confermato. Riavvia BL2 prima della cooperativa."

    def _end_farm(self):
        self._farm_session = None
        self._signature = self._load_until = None
        self._zone = self._choice = None
        self._settling = None
        self._stats = ""
        for key, mod in reversed(tuple(self._mods.items())):
            if mod.active:
                self._notes[key] = self._stop(mod)
        return next((note for note in self._notes.values() if "Ripristino" in note),
                    "Nemici e bottino disattivata.")

    @staticmethod
    def _session_stamp(s,player):
        # A map can replace the pawn. The local controller, network mode,
        # replication info and persistent world must still be the same.
        pc,_,world = player
        mode = s._uint(world+0x370)&255
        live._require(mode in (0,2) and not s._uint(world+0x284)&0x80000)
        return (pc,world,s._uint(world+0x36C),s._uint(pc+0x194),mode,
                s._uint(pc+0x20),s._uint(world+0x20))

    @staticmethod
    def _loaded_zone(session,player):
        world = player[2]
        level = session._uint(world+0x420)
        if not level or session._uint(world+0x418):
            return None
        name = session._path(level)
        if (session._class(level) != "Level" or not name.endswith(".TheWorld.PersistentLevel")
                or name.startswith("Loader.")):
            return None
        return level,session._uint(level+0x20),name

    @staticmethod
    def _require_host(steam):
        try:
            with live._session(steam["folder"]) as s:
                live._require(s.pid == steam.get("pid"))
                party_gate._host(s)
        except live._ERRORS + (LookupError,TypeError):
            raise PatchError("Solo l’host con almeno un compagno può usare Raduno con un giocatore.") from None

    def farm(self, steam, choice):
        with self._lock:
            if choice is None:
                return self.report(self._end_farm())
            if self._fixed_farm and "Ripristino" in self._notes.get("loot",""):
                # A new F8 request in this process must not adopt an unverified
                # previous multiplier as the game's original value.
                raise PatchError(self._notes["loot"])
            if type(choice) is not FarmSettings or self.farm_active:
                raise PatchError("Disattiva prima la mod già in uso.")
            if self.gate_active:
                self._require_host(steam)
            requests = _farm_requests(choice)
            if not requests:
                raise PatchError("Scegli un aumento o attiva il filtro o la raccolta.")
            with live._session(steam.get("folder")) as session:
                if session.pid != steam.get("pid"):
                    raise PatchError("Partita cambiata. Riapri il menu con F8.")
                player = live.authority(session)
                zone = self._loaded_zone(session,player)
                signature = self._session_stamp(session,player)
                stamp = auto_collect._process(session)
            backup = _backup()
            if self._remember_farm:
                mod_config.write("farm", choice)
            self._notes = {}
            self._farm_session = steam.get("pid"),steam.get("folder"),player,stamp
            self._signature,self._load_until = signature,None
            self._zone,self._choice = zone,choice
            self._settling = None
            try:
                for key, args in requests.items():
                    if key == "chance" and not self._mods["loot"].active:
                        self._notes[key] = "Rilascio invariato"
                        continue
                    mod = self._mods[key]
                    self._notes[key] = mod.start(steam, *args)
                    if "Ripristino" in self._notes[key]:
                        warning = self._notes[key]
                        self._end_farm()
                        return self.report(warning)
            except Exception:
                warning = self._end_farm()
                if "Ripristino" in warning:
                    raise PatchError(warning) from None
                raise
            if not self.farm_active:
                return self.report("Nessuna opzione attiva. Controlla i dettagli e riprova.")
            if any(not self._mods[key].active for key in requests):
                return self.report("Solo alcune opzioni sono attive. Controlla le singole righe.")
            return self.report(backup)

    def repair_farm(self, steam, choice):
        """Recover missing parts of an existing server grant, never enable a new one."""
        with self._lock:
            if (type(choice) is not FarmSettings or choice != self._choice
                    or not self._farm_session or not self._signature or not all(self._signature[:4])
                    or self._load_until is not None or not self._zone or self._zone[2].startswith("MenuMap.")):
                return self.report()
            requests = _farm_requests(choice)
            active = {key for key,mod in self._mods.items() if mod.active}
            if (not active or not (active < requests.keys()) or requests.keys() != self._notes.keys()
                    or "Ripristino" in self._gate_note
                    or any(not isinstance(note,str) or not note or "Ripristino" in note
                           for note in self._notes.values())):
                return self.report(self.farm_warning)

            pid,folder,player,stamp = self._farm_session
            role = steam.get("role")

            def verify():
                # Do not call _check_zone here. A changed map belongs to poll,
                # which can retire old grants and rebind a replacement pawn.
                live._require(pid and folder and stamp and steam.get("pid")==pid
                              and steam.get("folder")==folder and steam.get("status")=="running"
                              and steam.get("build")=="9218157" and role in ("host","solo")
                              and steam.get("role")==role and (role=="host" or not self.gate_active))
                with live._session(folder) as s:
                    live._require(s.pid==pid and auto_collect._process(s)==stamp
                                  and self._session_stamp(s,player)==self._signature
                                  and self._loaded_zone(s,player)==self._zone)
                    roster = party_gate._roster(s) if role=="host" else None
                    live._require(live.authority_driver(s) is None and live.authority(s)==player
                                  and live.party_size(s,player)==(len(roster[1]) if roster else 1)
                                  and self._session_stamp(s,player)==self._signature
                                  and self._loaded_zone(s,player)==self._zone)
                    return roster

            try:
                # Compare the actual players too. A replacement can keep the same count.
                party = verify()
                for key,args in requests.items():
                    mod = self._mods[key]
                    if mod.active or (key=="chance" and not self._mods["loot"].active):
                        continue
                    live._require(verify()==party)
                    try:
                        note = mod.start(steam,*args)
                        live._require(isinstance(note,str) and note)
                    except Exception:
                        # Only this module could have acquired a partial grant.
                        if mod.active:
                            self._stop(mod)
                        note = "Ripristino non confermato. Riavvia BL2 prima di continuare."
                    self._notes[key] = note
                    if "Ripristino" in note:
                        return self.report(note)
                    if key=="loot" and mod.active:
                        self._stats = ""
            except party_gate._ERRORS:
                return self.report("Verifica della partita non riuscita. Recupero sospeso.")
            return self.report(self.farm_warning or "Nemici e bottino di nuovo attivi.")

    def gate(self, steam, enable):
        with self._lock:
            if enable and (self.farm_active or self.missions_active):
                self._require_host(steam)
            # Only the internal host can deliver a game-thread recheck for a teammate.
            options = {"allow_guest": True} if steam.get("recheck_team") is True else {}
            self._gate_note = (self._gate.start(steam,**options) if enable else
                               self._stop(self._gate,manual=True,**options))
            return self.report(self._gate_note)

    def _pause_farm(self, candidate=None):
        if self._load_until is None:
            self._load_until = monotonic()+60.
        self._settling = candidate
        self._stats = "Caricamento della mappa · Controlli in attesa."
        return True

    @staticmethod
    def _travelling(s,world):
        # Same two countdown fields as party_exit._travel_state. BL2 can
        # start to unload the pools before PreparingLevelNames changes.
        game = s._uint(world+0x398)
        if not game or s._class(game)!="WillowCoopGameInfo" or s._uint(game+0xE0)!=world:
            return True
        return bool(s._uint(game+0x48C) or s._uint(game+0x490))

    def _check_zone(self, steam):
        if not self.farm_active or not self._farm_session:
            return False
        pid, folder, player, stamp = self._farm_session
        def verify(session):
            if session.pid!=pid or auto_collect._process(session)!=stamp:
                # The original process no longer exists. Never ask a restorer
                # to open the replacement, even if Windows recycled its PID.
                self._mods = self._new_modules()
                raise PatchError("Borderlands 2 è stato riavviato.")
            live._require(self._session_stamp(session,player)==self._signature)
        try:
            live._require(pid and steam.get("pid")==pid and steam.get("folder")==folder
                          and steam.get("build")=="9218157" and steam.get("status")=="running"
                          and steam.get("role")!="guest")
            live._require(self._load_until is None or monotonic()<self._load_until)
            with live._session(folder) as s:
                verify(s)
                # Read the streaming state *before* asking for an on-foot pawn.
                # The pawn can be temporarily missing while committing a map.
                zone = self._loaded_zone(s,player)
                if not zone or (self._fixed_farm and self._travelling(s,player[2])):
                    return self._pause_farm()
                driver = live.authority_driver(s)
                if driver:
                    live._require(driver==player)
                    self._load_until = self._settling = None
                    self._stats = "In veicolo · Nuove modifiche sospese fino al ritorno a piedi."
                    return True
                current = live.authority(s)
                live._require(current[0]==player[0] and current[2]==player[2])
                live._require(self._session_stamp(s,current)==self._signature)
                live._require(current==player or (self._zone and self._zone!=zone))
                # Only the server polls in the background during travel. Wait
                # for a second observation of this exact level and pawn before
                # restoring the old tables and binding to the new map.
                if self._fixed_farm and self._zone and zone!=self._zone:
                    if self._settling!=(zone,current):
                        return self._pause_farm((zone,current))
                    live._require(self._loaded_zone(s,current)==zone and not self._travelling(s,current[2]))
            self._load_until = self._settling = None
            self._stats = ""
            if self._zone==zone:
                return False
            if not self._zone:
                self._zone = zone
                return False
            # Rebuild only modules that were running. A completed rollback is
            # required before renewing the grant, including when a pawn changed.
            choice = self._choice
            args = {"enemies":(choice.enemies,choice.variants),
                    "loot":(choice.loot,choice.randomize),"chance":(),"collect":()}
            refresh = [key for key,mod in self._mods.items() if mod.active and (
                current!=player or key=="enemies" or (key=="loot" and choice.randomize))]
            for key in reversed(refresh):
                mod = self._mods[key]
                note = self._notes[key] = self._stop(mod)
                live._require(not mod.active and "Ripristino" not in note
                              and (key!="loot" or note==gear_pools._STOP))
            self._farm_session = pid,folder,current,stamp
            self._zone = zone
            for key in refresh:
                if key=="chance" and not self._mods["loot"].active:
                    self._notes[key] = "Rilascio invariato"
                    continue
                with live._session(folder) as s:
                    verify(s)
                    live._require(live.authority(s)==current and self._loaded_zone(s,current)==zone)
                    live._require(not self._fixed_farm or not self._travelling(s,current[2]))
                note = self._notes[key] = self._mods[key].start(steam,*args[key])
                live._require("Ripristino" not in note)
            return False
        except Exception:
            self._end_farm()
            self._stats = "Nemici e bottino disattivati. Verifica la sessione e il resoconto prima di riattivare."
            return True

    def _travel_view(self, steam, mode):
        if mode == "watch":
            return self.travel.watch(steam)
        return self.travel.inspect(steam) if mode else None

    def poll(self, steam, observe=False, travel=False, quests=False):
        with self._lock:
            if self.single_active:
                self.single.tick(steam)
            elif self.missions.active:
                try:
                    self.missions.tick(steam)
                except Exception:
                    # An interrupted acceptance may already have reached BL2.
                    # Never send it again, or stop unrelated host services.
                    self.missions.stop("Secondarie sospese. Controlla il diario prima di riattivarle.")
            menu = bl2_sdk.menu(steam) if quests and not self.missions_active else None
            notes = self._notes
            if self.gate_active:
                try:
                    self._gate_note = self._gate.tick(steam)
                except Exception:
                    self._gate_note = self._stop(self._gate)
            if self._check_zone(steam):
                return self.report(travel=self._travel_view(steam,travel),quests=menu)
            for key, mod in self._mods.items():
                if mod.active:
                    if key == "chance" and not self._mods["loot"].active:
                        notes[key] = self._stop(mod)
                        continue
                    try:
                        notes[key] = mod.tick(steam)
                    except Exception:
                        notes[key] = self._stop(mod)
            if not steam.get("pid"):
                self._stats = ""
            elif observe:
                try:
                    with live._session(steam["folder"]) as s:
                        live._require(s.pid == steam["pid"])
                        _, _, world = live.authority(s)
                        stats = mob_observer.observe(s, world)
                        mode = "Host" if steam.get("role")=="host" else "In singolo"
                        self._stats = (f"{mode}    ·    Personaggi IA caricati {stats.total}"
                                       f"    ·    Varianti comuni riconosciute {stats.common}")
                except live._ERRORS:
                    self._stats = ("Ospite · Solo l’host può modificare nemici e bottino."
                                   if steam.get("role")=="guest" else "Entra a piedi in singolo o da host.")
            if self._farm_session and "loot" in notes and not self._mods["loot"].active:
                self._stats = "Filtro del bottino spento. Controlla il registro e riapplica la mod."
            return self.report(travel=self._travel_view(steam,travel),quests=menu)

    def jump(self, steam, point):
        with self._lock:
            if self.single_active:
                raise PatchError("Interrompi prima la selezione in Missioni.")
            if self.gate_active:
                self._require_host(steam)
            if steam.get("role","solo") not in ("solo","host"):
                raise PatchError("Teletrasporto disponibile in singolo o da host.")
            if point is not None:
                _backup()
            msg = self.travel.move(steam, point)
            return self.report(msg, self.travel.inspect(steam))

    def stop(self):
        self.single.stop()
        self.missions.stop()
        with self._lock:
            self._end_farm()
            if self.gate_active:
                self._gate_note = self._stop(self._gate)
            return self.report()


class EnginePanel:
    def init_engine(self):
        self.engine = Engine()
        self.action_pending = False
        self._actions = Queue()
        self.missions_note = self.missions_offer = self.missions_last = ""

    def engine_report(self, report):
        missions = getattr(self.engine,"mission_status",None)
        if missions is not None:
            last = missions.last
            if missions is self.engine.single and not missions.active:
                last = " · ".join(filter(None,(missions.last,missions.note)))
            if last and last != self.missions_last:
                self.add(last)
            self.missions_note = missions.note
            self.missions_offer = missions.title
            self.missions_last = last
        for key, note in report.farm.items():
            if note and self.farm_notes.get(key) != note:
                self.add(note)
        if report.gate and report.gate != self.gate_note:
            self.add(report.gate)
        self.farm_notes = report.farm
        self.farm_stats = report.info
        self.gate_note = report.gate
        if report.message and report.message != report.gate:
            self.add(report.message)

    def exit_app(self):
        self.engine.single.stop()
        self.engine.missions.stop()
        if self.action_pending:
            self.closing = True
            if hasattr(self,"stop_ghost"):
                self.stop_ghost.set()
            return
        super().exit_app()

    def _action(self, title, prompt, func, argument, *, complete=None):
        from tkinter import messagebox

        watching = (self.page == 8 and getattr(self,"travel_checking",False)) or self.page == 9
        if self.action_pending or (self.busy and not watching and complete is None) or self.escaping or self.confirming or self.closing:
            return
        self.confirming = True
        try:
            accepted = not prompt or messagebox.askokcancel(title, prompt, parent=self.root, default="cancel")
        finally:
            self.confirming = False
        if not accepted:
            if watching and hasattr(self,"draw"):
                self.draw()
            return
        self.action_pending = True
        self._completed_action = complete
        self._return_pid = (self.steam.get("pid") if self.page==9 and
                            func in (self.engine.choose_one,self.engine.set_missions) else None)
        self.keyboard = None
        self.revision += 1
        context = self.steam.copy()
        self.draw()

        def run():
            try:
                report = func(context, argument)
                self._actions.put((report, ""))
            except Exception as exc:
                known = isinstance(exc, (ValueError, PatchError)) or (
                    isinstance(exc, OSError) and str(exc).startswith("Backup non disponibile."))
                error = str(exc) if known else "Operazione non confermata. Premi F5 e riprova."
                self._actions.put((self.engine.report(), error))

        Thread(target=run, daemon=False).start()
        self.after(90, self._receive_action)

    def _receive_action(self):
        from tkinter import messagebox

        try:
            report, error = self._actions.get_nowait()
        except Empty:
            self.after(90, self._receive_action)
            return
        self.action_pending = False
        complete,self._completed_action = getattr(self,"_completed_action",None),None
        pid,self._return_pid = getattr(self,"_return_pid",None),None
        self.engine_report(report)
        self.travel = report.travel
        if self.page == 8 and not self.travel:
            self._travel_refresh()
        if self.closing:
            getattr(self,"_close_after_workers",self.root.destroy)()
            return
        if complete:
            complete(report,error)
        elif error:
            self.add(error)
            messagebox.showwarning("BL2 Mod", error, parent=self.root)
        elif report.message.startswith("Ripristino"):
            messagebox.showwarning("BL2 Mod", report.message, parent=self.root)
        elif report.message:
            if report.message.startswith("Backup") and self.page != 9:
                self.farm_error = ""
                msg = "Backup verificato. Controlla l’esito di ogni opzione."
            else:
                msg = report.message
            self.tell(msg)
        if pid and not error and self.engine.missions_active:
            handoff = getattr(self,"return_to_game",None)
            if not handoff or not handoff(pid):
                self.tell("Premi F8 per tornare al gioco e continuare.")
        self.draw()
        self.poll()

    def cancel_single(self):
        if self.page == 9 and self.engine.single_active:
            single = self.engine.single
            self.missions_note = single.stop()
            self.missions_last = " · ".join(filter(None,(single.last,self.missions_note)))
            self.add(self.missions_note)
            self.tell(self.missions_note)
            self.refresh_now()

    def request_single(self,quest):
        if (self.page != 9 or self.quest_mode != "map" or self.engine.missions_active
                or quest not in self.quest_list or not self.steam.get("pid")):
            return
        if self.steam.get("role","solo") not in ("solo","host"):
            self.tell("Solo l’host può accettare missioni per la squadra.")
            return
        matches = [q for q in self.quest_list if q.key==quest.key]
        if not quest.dialog or len(matches)!=1 or not matches[0].dialog or matches[0]!=quest:
            self.tell("Apri la proposta in BL2 e premi Aggiorna. Il personaggio resta fermo.")
            return
        detail = ("Lascia la proposta aperta e rilascia tasti e mouse. Il pannello torna a BL2 "
                  "e usa le frecce e Invio solo se riconosce la missione. "
                  "Il personaggio resta fermo e la visuale rimane invariata.")
        prompt = (f"Accettare solo «{quest.title}»?\n\n"+detail+
                  "\n\nPrima di procedere il pannello verifica una copia dei salvataggi locali.")
        if self.steam.get("role")=="host":
            prompt = ("La missione può cambiare i progressi del gruppo.\n\n"+prompt)
        self._action("Missione singola",prompt,self.engine.choose_one,quest)

    def request_missions(self):
        if self.page != 9:
            return
        if self.engine.missions_active:
            self.missions_note = self.engine.missions.stop()
            self.add(self.missions_note)
            self.tell(self.missions_note)
            return
        prompt = ("Parla con un personaggio o apri una bacheca, poi lascia BL2 in primo piano. "
                  "Il pannello userà le frecce e Invio per accettare le secondarie disponibili, "
                  "una alla volta, anche se la proposta è già aperta.\n\n"
                  "Verrà creata una copia dei salvataggi locali su disco. Le missioni accettate "
                  "entreranno nel diario e possono avviare eventi o timer. Spegnere l’opzione "
                  "non annulla le missioni. In cooperativa solo l’host può attivarla e le scelte "
                  "possono coinvolgere la squadra.\n\nAttivare per questa partita?")
        self._action("Missioni secondarie",prompt,self.engine.set_missions,True)

    def request_farm(self, choice):
        prompt = ""
        if choice is not None:
            flag = lambda x: "sì" if x else "no"
            prompt = (f"Nemici comuni ×{choice.enemies}  ·  Varianti con Badass {flag(choice.variants and choice.enemies > 1)}\n"
                      f"Equipaggiamento ×{choice.loot}  ·  Bottino casuale {flag(choice.randomize)}\n"
                      "Le armi possono essere bianche o verdi anche nelle casse e nei bonus. "
                      "Con il bottino casuale, il filtro Blu+ vale per gli altri tipi di equipaggiamento.\n"
                      f"Equipaggiamento standard al 15% {flag(choice.loot > 1)}\n"
                      f"Raccolta al contatto {flag(choice.collect)}\n\n"
                        "A ×2 e ×3 ogni compagno aggiunge 1 al valore di base, fino a ×6. "
                        "Le opzioni a ×1 restano invariate. Sono escluse le tabelle di missione riconosciute. "
                        "Viene salvata una copia dei salvataggi locali su disco.\n\n"
                      "I gruppi vengono ricontrollati al cambio di zona. Se ospiti la partita, "
                      "i nuovi nemici e il bottino condiviso possono cambiare per tutta la squadra. "
                      "La raccolta dei compagni è da verificare. Applicare ora?")
        self._action("Nemici e bottino", prompt, self.engine.farm, choice)

    def request_gate(self):
        enable = not self.engine.gate_active
        prompt = ("Se ospiti la partita, basterà un giocatore nei punti di raduno riconosciuti. "
                  "I compagni rimasti indietro potrebbero trovare una porta chiusa. Attivare Raduno con un giocatore?"
                  if enable else "")
        self._action("Raduno con un giocatore", prompt, self.engine.gate, enable)

    def request_travel(self, point):
        if self.page != 8 or not self.travel:
            return
        role = getattr(self,"steam",{}).get("role","solo")
        if role not in ("solo","host"):
            return
        if point is None:
            if not self.travel.can_return:
                return
            prompt = "Tornare alla posizione iniziale in questa mappa?"
        else:
            if point not in self.travel.points or not point.allowed:
                return
            prompt = (f"{point.label} · {point.kind} · {point.distance} unità\n{point.reason}\n\n"
                      "Il terreno potrebbe essere ostruito e "
                      "saltare un passaggio può interrompere la missione. Il pannello salva una copia "
                      "dei salvataggi locali su disco.\n\nSpostare il personaggio ora?")
        if role == "host":
            prompt = ("Si sposterà solo il tuo personaggio. I compagni resteranno dove sono. "
                      "Potresti attivare eventi per tutto il gruppo.\n\n"+prompt)
        self._action("Teletrasporto sperimentale", prompt, self.engine.jump, point)
