"""Explicit, foreground sessions for the existing external BL2 modules."""
from pathlib import Path
import signal
from threading import Event, current_thread, main_thread

from deathtrap import PatchError
import engine
import host_snapshot
import loader_files
import save_backup
import server_watch
import solo_bl2 as live
import steam_bl2


MODULES = ("loot", "collect", "enemies", "gate")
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
        live._require(not gate or n >= 2, "Raduno richiede almeno un ospite.")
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
    return stamp


def _check_active(runtime, farm, gate, report):
    if (farm and (not runtime.farm_active or runtime.farm_missing)) or (gate and not runtime.gate_active):
        raise PatchError(runtime.farm_warning or report.message or report.gate or "Mod non attive.")


def _run(win, handle, steam, modules, core, emit):
    gate = "gate" in modules
    farm = bool(set(modules) - {"gate"})
    initial = _verify(win, handle, steam, core, gate)
    runtime = engine.Engine(remember_farm=False,fixed_farm=True)
    stop = Event()
    # Never interrupt a checked write or its rollback halfway through a module.
    previous = None
    if current_thread() is main_thread():
        previous = signal.signal(signal.SIGINT, lambda *_: stop.set())
    try:
        if farm:
            # Engine.farm verifies an all-character backup before starting any
            # module. GearPools owns the mission exclusions and the group scaling.
            loot, enemies = "loot" in modules, "enemies" in modules
            choice = engine.FarmSettings(loot=2 if loot else 1, randomize=loot,
                                         enemies=2 if enemies else 1, variants=enemies,
                                         collect="collect" in modules)
            report = runtime.farm(steam, choice)
            _check_active(runtime, True, False, report)
        else:
            live._require(engine._backup(), "Backup dei salvataggi non confermato.")
        if gate and not stop.is_set():
            live._require(_verify(win, handle, steam, core, gate) == initial, _HOST)
            report = runtime.gate(steam, True)
            _check_active(runtime, farm, gate, report)
        if not stop.is_set():
            emit("Mod attive · " + ", ".join(modules) + " · Ctrl+C per fermare e ripristinare.")
        while not stop.wait(1.0):
            live._require(_verify(win, handle, steam, core, gate) == initial, _HOST)
            if not stop.is_set():
                _check_active(runtime, farm, gate, runtime.poll(steam))
    finally:
        try:
            report = runtime.stop()
            live._require(not runtime.active and not any(
                "Ripristino" in msg for msg in (*report.farm.values(), report.gate)), _RESTORE)
        finally:
            if previous is not None:
                signal.signal(signal.SIGINT, previous)
    emit("Sessione terminata. Mod disattivate.")


def run_session(game_dir, modules, core, *, emit=print):
    """Hold the same exclusive lock as the Monitor until all modules have stopped."""
    if (type(modules) is not tuple or not modules or any(type(m) is not str or m not in MODULES for m in modules)
            or len(modules) != len(set(modules))):
        raise PatchError("Scegli uno o più moduli diversi fra loot, collect, enemies e gate.")
    try:
        win = server_watch._Windows()
        with win.lock():
            steam = steam_bl2.probe(game_dir)
            live._require(steam.get("status") == "running" and steam.get("build") == "9218157"
                          and steam.get("pid") and steam.get("folder") and steam.get("exe"), _GAME)
            with win.process(steam["pid"], Path(steam["exe"])) as handle:
                _run(win, handle, dict(steam, role="host"), modules, core, emit)
    except server_watch._Refused as exc:
        raise PatchError(str(exc)) from None
