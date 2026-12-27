"""Explicit, foreground sessions for the existing external BL2 modules."""
from contextlib import contextmanager
from pathlib import Path
import signal
from threading import Event, current_thread, main_thread

import deathtrap
from deathtrap import PatchError
import engine
import host_snapshot
import loader_files
import party_exit
import save_backup
import server_watch
import solo_bl2 as live
import steam_bl2


_FARM = ("loot", "collect", "enemies")
MODULES = (*_FARM, "gate", "missions", "deathtrap")
ACTIONS = ("teleport", "exit")
_HOST = "Serve una partita caricata in rete da host, con al massimo quattro giocatori."
_SDK = "Runtime incompatibile presente. Avvia BL2 senza loader e senza sdk_mods."
_GAME = "Serve una sola istanza di BL2 Steam, build 9218157."
_RESTORE = "Ripristino non confermato. Riavvia BL2 prima di continuare."


def _check_files(folder):
    # Reject even dangling links or an incomplete runtime. Never remove anything.
    game = Path(folder)
    save_backup._directory(game/"Binaries/Win32")
    for relative in ("sdk_mods", "Binaries/Win32/Mods", *loader_files.FILES):
        try:
            (game/relative).lstat()
        except FileNotFoundError:
            continue
        raise PatchError(_SDK)


def _verify(win, handle, steam, core, gate):
    live._require(win.exit_code(handle) is None and win.processes()[0] == [steam["pid"]], _GAME)
    _check_files(steam["folder"])
    with live._session(steam["folder"], change=False) as s:
        live._require(s.pid == steam["pid"], _GAME)
        identity, players, slot, _, _ = host_snapshot._roster(s, host_snapshot._reader(s))
        pc, world, _, _, pawn, mode, _ = identity
        n = len(players)
        live._require(mode == 2 and 1 <= n <= 4, _HOST)
        live._require(not gate or n >= 2, "Questa funzione richiede almeno un ospite.")
        actor = live.authority(s)
        live._require(actor == (pc, pawn, world) and live.party_size(s, actor) == n, _HOST)
        zone = engine.Engine._loaded_zone(s, actor)
        live._require(zone and not zone[2].startswith("MenuMap."), _HOST)
        stamp = engine.Engine._session_stamp(s, actor)
    plan = core.plan(n, slot)
    live._require(isinstance(plan, dict) and type(plan.get("loot_factor")) is int
                  and type(plan.get("enemy_factor")) is int
                  and plan["enemy_factor"] == plan["loot_factor"] == live.group_multiplier(2, n, fixed=True) == 2,
                  "Moltiplicatore del gruppo non confermato.")
    return stamp, pawn, zone


def _check_active(runtime, farm, gate, report, missions=False):
    if missions and not runtime.missions.active:
        raise PatchError(runtime.missions.note or "Accettazione delle secondarie disattivata.")
    if (farm and (not runtime.farm_active or runtime.farm_missing)) or (gate and not runtime.gate_active):
        raise PatchError(runtime.farm_warning or report.message or report.gate or "Mod non attive.")


@contextmanager
def _interrupt():
    stop = Event()
    # Never interrupt a checked write or its rollback halfway through a module.
    previous = None
    if current_thread() is main_thread():
        previous = signal.signal(signal.SIGINT, lambda *_: stop.set())
    try:
        yield stop
    finally:
        if previous is not None:
            signal.signal(signal.SIGINT, previous)


@contextmanager
def _attached(game_dir):
    """Hold the Monitor lock and the original game handle through cleanup."""
    try:
        win = server_watch._Windows()
        with win.lock():
            steam = steam_bl2.probe(game_dir)
            live._require(steam.get("status") == "running" and steam.get("build") == "9218157"
                          and steam.get("pid") and steam.get("folder") and steam.get("exe"), _GAME)
            with win.process(steam["pid"], Path(steam["exe"])) as handle:
                yield win, handle, dict(steam, role="host", console_f6=True)
    except server_watch._Refused as exc:
        raise PatchError(str(exc)) from None


def _cleanup(runtime, win, handle, steam, grant):
    """Attempt both restores and report every failure before releasing the lock."""
    failures = []
    try:
        report = runtime.stop()
        live._require(not runtime.active and not any(
            "Ripristino" in msg for msg in (*report.farm.values(), report.gate, report.message)), _RESTORE)
    except Exception:
        failures.append("Ripristino dei moduli non confermato.")
    finally:
        if grant is not None:
            original, digest = grant
            try:
                live._require(win.exit_code(handle) is None and win.processes()[0] == [steam["pid"]], _GAME)
                # Both digests bind the player, Gaige, definition and exact values.
                restored = live.apply_robot(steam["folder"], original.tuning, digest)
                live._require(restored.tuning == original.tuning and restored.digest == original.digest, _RESTORE)
            except Exception:
                failures.append("Ripristino di Deathtrap non confermato.")
    if failures:
        raise PatchError(" ".join(failures) + " Riavvia BL2 prima di continuare.")


def _run(win, handle, steam, modules, core, emit, robot, stop):
    gate = "gate" in modules
    missions = "missions" in modules
    farm = any(key in modules for key in _FARM)
    initial = _verify(win, handle, steam, core, gate)
    runtime = engine.Engine(remember_farm=False,fixed_farm=True)
    grant = None
    try:
        if robot is not None:
            state = live.inspect(steam, deathtrap.inspect_game(steam))[0]
            live._require(state.compatible and state.digest, state.detail)
        if stop.is_set():
            return
        if farm:
            # Engine.farm verifies an all-character backup before starting any
            # module. GearPools owns the mission exclusions and the group scaling.
            loot, enemies = "loot" in modules, "enemies" in modules
            choice = engine.FarmSettings(loot=2 if loot else 1, randomize=loot,
                                         enemies=2 if enemies else 1, variants=enemies,
                                         collect="collect" in modules)
            report = runtime.farm(steam, choice)
            _check_active(runtime, True, False, report)
        elif not missions:
            live._require(engine._backup(), "Backup dei salvataggi non confermato.")
        if missions and not stop.is_set():
            live._require(_verify(win, handle, steam, core, gate) == initial, _HOST)
            if stop.is_set():
                return
            # SideQuests verifies its own backup and only handles visible offers.
            report = runtime.set_missions(steam, True)
            _check_active(runtime, farm, False, report, True)
            emit("Secondarie · porta BL2 in primo piano e apri una proposta. Le missioni accettate restano nel diario.")
        if gate and not stop.is_set():
            live._require(_verify(win, handle, steam, core, gate) == initial, _HOST)
            if stop.is_set():
                return
            report = runtime.gate(steam, True)
            _check_active(runtime, farm, gate, report, missions)
        if robot is not None and not stop.is_set():
            live._require(_verify(win, handle, steam, core, gate) == initial, _HOST)
            if stop.is_set():
                return
            if robot != state.tuning:
                applied = live.apply_robot(steam["folder"], robot, state.digest)
                live._require(applied.tuning == robot and applied.digest and applied.digest != state.digest, _RESTORE)
                grant = state, applied.digest
            emit("Deathtrap dalla prossima evocazione · " + robot.label())
        if not stop.is_set():
            emit("Mod attive · " + ", ".join(modules) + " · Ctrl+C per fermare e ripristinare.")
        last = ""
        while not stop.wait(.6 if missions else 1.0):
            # The Engine may refresh farm objects across a map change. A robot
            # grant and offers belong only to the original pawn and map.
            current = _verify(win, handle, steam, core, gate)
            live._require(current[0] == initial[0], _HOST)
            if robot is not None or missions:
                live._require(current == initial, _HOST)
            if not stop.is_set():
                _check_active(runtime, farm, gate, runtime.poll(steam), missions)
                if missions and runtime.missions.last and runtime.missions.last != last:
                    last = runtime.missions.last
                    emit(last)
    finally:
        _cleanup(runtime, win, handle, steam, grant)
    emit("Sessione terminata. Mod disattivate.")


def run_session(game_dir, modules, core, *, emit=print, robot=None):
    """Only explicit modules can start. Never apply a default robot preset."""
    if (type(modules) is not tuple or not modules or any(type(m) is not str or m not in MODULES for m in modules)
            or len(modules) != len(set(modules))):
        raise PatchError("Scegli moduli distinti fra " + ", ".join(MODULES) + ".")
    if (("deathtrap" in modules and type(robot) is not deathtrap.Tuning)
            or ("deathtrap" not in modules and robot is not None)):
        raise PatchError("Indica salute, danno e volo solo con il modulo deathtrap.")
    with _attached(game_dir) as (win, handle, steam), _interrupt() as stop:
        _run(win, handle, steam, modules, core, emit, robot, stop)


def _ask(ask, prompt):
    try:
        return ask(prompt).strip()
    except (KeyboardInterrupt, EOFError):
        return ""


def _teleport(steam, verify, emit, ask):
    runtime = engine.Engine(remember_farm=False, fixed_farm=True)
    try:
        view = runtime.travel.inspect(steam)
        points = [point for point in view.points if point.allowed]
        if not points:
            emit("Nessuna destinazione raggiungibile." if view.points else view.status)
            return
        for i,point in enumerate(points,1):
            emit(f"{i} · {point.label} · {point.kind} · distanza {point.distance}")
            if point.notice:
                emit("   " + point.notice)
        answer = _ask(ask, "Scegli il numero per spostare l’host o premi Invio per annullare. ")
        if not answer:
            return
        live._require(answer.isascii() and answer.isdecimal() and len(answer)<=6
                      and 1<=int(answer)<=len(points), "Destinazione non valida.")
        with _interrupt() as stop:
            verify()
            if stop.is_set():
                return
            # Engine.jump backs up and revalidates the named point and landing.
            result = runtime.jump(steam, points[int(answer)-1])
            emit(result.message)
        if not stop.is_set() and result.travel and result.travel.can_return:
            if _ask(ask, "Scrivi back per tornare al punto di partenza o premi Invio per restare. ") == "back":
                with _interrupt() as stop:
                    verify()
                    if not stop.is_set():
                        emit(runtime.jump(steam, None).message)
    finally:
        runtime.stop()


def run_action(game_dir, action, core, *, emit=print, ask=input):
    """One interactive local action, separate from automatic sessions."""
    if type(action) is not str or action not in ACTIONS:
        raise PatchError("Scegli teleport o exit.")
    with _attached(game_dir) as (win, handle, steam):
        initial = _verify(win, handle, steam, core, action == "exit")

        def verify():
            live._require(_verify(win, handle, steam, core, action == "exit") == initial, _HOST)

        if action == "teleport":
            return _teleport(steam, verify, emit, ask)
        note, ticket = party_exit.inspect(steam)
        live._require(ticket is not None, note)
        emit(note)
        if _ask(ask, "Scrivi exit per avviare il viaggio di tutto il gruppo o premi Invio per annullare. ") != "exit":
            return
        with _interrupt() as stop:
            verify()
            if stop.is_set():
                return
            live._require(engine._backup(), "Backup dei salvataggi non confermato.")
            verify()
            if not stop.is_set():
                emit("Riporta BL2 in primo piano entro 15 secondi senza cambiare la mira.")
                emit(party_exit.attempt(steam, ticket, stop))
