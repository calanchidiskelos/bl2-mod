"""Console BL2 indipendente. Il controllo non avvia né modifica il gioco."""
import argparse
import ctypes
from hashlib import sha256
import json
import importlib
from pathlib import Path
import sys
from functools import lru_cache
from time import sleep

from deathtrap import PatchError, Tuning
import host_snapshot
import independent_lobby
import independent_session
import mod_features
import steam_bl2


_GAMEPLAY = "__GAMEPLAY_SHA__"
_GAMEPLAY_ERROR = "Archivio delle mod assente o non verificato. Estrai di nuovo il pacchetto completo."
NATIVE = Path(__file__).resolve().parents[1] / "native"
DLLS = {
    "x64": "256b15e504e34249db816147bbddcb97237cd69d1e892402506cea2826249e9d",
    "x86": "ba8239cd4a45b81819d23aee3c28adb4fbaff9e74e73e5d324e6bae1a2329628",
}
_ENABLED = 7  # co-op, loot, extra damage rows
_DLL_ERROR = "Libreria di regole assente o non valida. Estrai di nuovo il pacchetto completo."
_HOST_ERROR = "Avvia BL2 Steam, build 9218157, e attendi una partita stabile sul PC host."
_INVALID = "Valori della partita non riconosciuti."


def _library():
    arch = {4: "x86", 8: "x64"}.get(ctypes.sizeof(ctypes.c_void_p))
    if not arch or sys.platform != "win32":
        raise PatchError("Serve Windows con Python x64 o x86.")
    path = NATIVE / arch / "bl2_core.dll"
    try:
        if (path.resolve(strict=True) != path or path.stat().st_size > 65536
                or sha256(path.read_bytes()).hexdigest() != DLLS[arch]):
            raise PatchError(_DLL_ERROR)
        # Absolute DLL path. Only System32 is eligible for dependencies.
        lib = ctypes.CDLL(str(path), winmode=0x800)
        lib.bl2_core_abi.argtypes = []
        lib.bl2_core_abi.restype = ctypes.c_uint32
        if lib.bl2_core_abi() != 1:
            raise PatchError(_DLL_ERROR)
        for name, count in (("bl2_module_set", 1), ("bl2_loot_factor", 2),
                            ("bl2_team_slot", 3), ("bl2_enemy_damage_slot", 4),
                            ("bl2_health_tier", 3)):
            func = getattr(lib, name)
            func.argtypes = [ctypes.c_uint32] * count
            func.restype = ctypes.c_int32
        if lib.bl2_module_set(_ENABLED) != _ENABLED:
            raise PatchError(_DLL_ERROR)
        return lib
    except (OSError, AttributeError):
        raise PatchError(_DLL_ERROR) from None


def _number(value, low, high):
    # ctypes silently wraps out-of-range unsigned integers.
    if type(value) is not int or not low <= value <= high:
        raise PatchError(_INVALID)
    return value


class Core:
    def __init__(self):
        self.lib = _library()

    def health_tier(self, health, baseline):
        hp, base = (_number(v, 1, 0xffffffff) for v in (health, baseline))
        return _number(self.lib.bl2_health_tier(_ENABLED, hp, base), 0, 2)

    def plan(self, n, host_slot):
        """Retain six-slot observations only to inspect previous server versions."""
        _number(n, 1, 6)
        _number(host_slot, 0, n-1)
        factor = _number(self.lib.bl2_loot_factor(_ENABLED, n), 2, 2)
        guests = [i for i in range(n) if i != host_slot]
        teams = []
        for i in range(n):
            role = 1 if i == host_slot else 2 if n == 6 and i == guests[-1] else 0
            team = self.lib.bl2_team_slot(_ENABLED, n, role)
            if team not in (0, 2):
                raise PatchError(_INVALID)
            teams.append(team)
        slots = [_number(self.lib.bl2_enemy_damage_slot(_ENABLED, n, play, elite), 0, 15)
                 for play in (1, 2) for elite in (0, 1)]
        return dict(players=n, loot_factor=factor, enemy_factor=factor, team_indices=teams,
                    damage_slots=slots, health_tiers=[self.health_tier(v, 1) for v in (1, 2, 3)])


def compare(core, snapshot):
    """Include only validated numerical observations and the projected rules."""
    lobby = independent_lobby.inspect(snapshot)
    n, host = snapshot["players"], snapshot["host_slot"]
    teams = list(snapshot["team_indices"])
    pings = snapshot.get("ping_ms")
    if type(pings) not in (tuple, list) or len(pings) != n:
        raise PatchError(_INVALID)
    pings = [_number(ms, 0, 1020) for ms in pings]
    plan = core.plan(n, host)

    # The replication array can change order. Compare guest counts per team,
    # but always require the host itself to be assigned to the dedicated team.
    expected = plan["team_indices"]
    teams_ok = lobby["host_team"] == expected[host] and sorted(teams) == sorted(expected)
    operators = [row["operator"] for row in lobby["damage_rows"]]
    return dict(mode="check", ok=teams_ok and lobby["ok"], lobby=lobby,
                players=n, effective_players=snapshot["effective_players"],
                team_indices=teams, teams_ok=teams_ok, ping_ms=pings, damage_operators=operators,
                extra_damage_enabled=all(row["covers_extra"] for row in lobby["damage_rows"]),
                damage_ok=lobby["damage_ok"],
                damage_values=[snapshot["damage_rules"][i] for i in plan["damage_slots"]], plan=plan)


def check(core, game):
    info = steam_bl2.probe(game)
    if (info.get("status") != "running" or info.get("build") != "9218157"
            or not info.get("folder") or not info.get("pid") or not info.get("exe")):
        raise PatchError(_HOST_ERROR)
    return compare(core, host_snapshot.read_host(info["folder"]))


@lru_cache(maxsize=1)
def sdk():
    """Load the pinned portable API once. Never discover external mods."""
    path = Path(__file__).resolve().parents[1] / "sdk" / "bl2_mod.zip"
    try:
        if (path.resolve(strict=True) != path or path.stat().st_size > 4 << 20
                or sha256(path.read_bytes()).hexdigest() != _GAMEPLAY
                or any(m == "bl2_mod" or m.startswith("bl2_mod.") for m in sys.modules)):
            raise PatchError(_GAMEPLAY_ERROR)
        sys.path.insert(0, str(path))
        try:
            api = importlib.import_module("bl2_mod")
            if api.API_VERSION != 1:
                raise PatchError(_GAMEPLAY_ERROR)
            return api
        finally:
            sys.path.remove(str(path))
    except (OSError, ImportError, SyntaxError):
        raise PatchError(_GAMEPLAY_ERROR) from None

def _driver(*, offline=False):
    sdk()
    try:
        return importlib.import_module("bl2_mod.driver").Driver(NATIVE, offline=offline)
    except (OSError, ImportError, AttributeError, ValueError, RuntimeError):
        raise PatchError("Driver nativo non verificato. Estrai il pacchetto completo.") from None


def host_feed(game=None):
    """Public SDK entry point. The consumer decides when to sample."""
    core = Core()
    return sdk().HostFeed(lambda: check(core, game), driver=_driver())


def native_check(core, game):
    """A loaded function does not imply we can intercept a call inside BL2."""
    info = steam_bl2.probe(game)
    if (info.get("status") != "running" or info.get("build") != "9218157"
            or not info.get("folder") or not info.get("pid") or not info.get("exe")):
        raise PatchError(_HOST_ERROR)
    sdk()
    diag = importlib.import_module("bl2_mod.diagnostic")
    contract = diag.inventory()
    names = tuple(dict.fromkeys(item[0] for item in contract))
    loaded = host_snapshot.inspect_events(info["folder"], names)
    feed = sdk().HostFeed(lambda: check(core, game), driver=_driver())
    samples = []
    try:
        feed.on_change("verify", lambda before, now: samples.append(now))
        if not feed.poll() or len(samples)!=1 or feed.mask != 1:
            raise PatchError("Prima osservazione nativa non confermata.")
        state = samples[0]
    finally:
        feed.close()
    after = steam_bl2.probe(game)
    if after.get("status") != "running" or any(after.get(key)!=info[key] for key in ("pid","build","folder","exe")):
        raise PatchError(_HOST_ERROR)
    preset_ok = (state.ok and state.max_players == 5 and state.host_team == 2
                 and state.players <= 5 and all(team == 0 for team in state.guest_teams))
    return dict(mode="native-check", ok=preset_ok, players=state.players, max_players=state.max_players,
                host_team=state.host_team, damage_ok=state.damage_ok, native_source="host.roster",
                registrations=len(contract), functions=len(names), declared=len(loaded),
                unconfirmed=[name for name in names if name not in loaded],
                requires_game_provider=True)


def watch(game):
    feed = host_feed(game)
    def changed(previous, current):
        teams = ", ".join(map(str, current.guest_teams)) or "nessuno"
        print(f"Giocatori {current.players} · posti locali {current.max_players or 'predefiniti'} · "
              f"squadra host {current.host_team} · squadre ospiti {teams} · "
              f"regole danni {'OK' if current.damage_ok else 'da verificare'} · "
              f"gruppo {'OK' if current.ok else 'da verificare'}", flush=True)
    try:
        feed.on_change("console", changed)
        print("Controllo in sola lettura ogni 5 secondi · Ctrl+C per terminare.", flush=True)
        while True:
            feed.poll()
            sleep(5)
    except KeyboardInterrupt:
        return
    finally:
        feed.close()


def self_test(core):
    """Run the portable handlers on synthetic objects only, never call probe()."""
    sdk()
    try:
        diagnostic = importlib.import_module("bl2_mod.diagnostic")
        report = diagnostic.self_test()
        driver = _driver(offline=True)
        try:
            report["native"] = diagnostic.driver_test(driver)
            if driver.count:
                raise RuntimeError("Registrazioni residue")
        finally:
            driver.close()
    except (ImportError, SyntaxError, RuntimeError, AttributeError):
        raise PatchError("Prova offline degli eventi non superata. Controlla il pacchetto.") from None
    for players in range(1, 6):
        for host in range(players):
            plan = core.plan(players, host)
            if (plan["team_indices"][host] != 2 or plan["team_indices"].count(2) != 1
                    or plan["health_tiers"] != [0, 1, 2]
                    or plan["damage_slots"] != [min(players, 4)-1+i*4 for i in range(4)]):
                raise PatchError(_DLL_ERROR)
    return dict(mode="self-test", ok=True, **report, rosters=15)


def _show(result, as_json):
    if as_json:
        print(json.dumps(result, ensure_ascii=False, allow_nan=False))
        return
    if "error" in result:
        print(result["error"])
        return
    if result["mode"] in ("run", "action"):
        return  # The interactive runner prints its own status.
    if result["mode"] == "features":
        labels = {"module": "--run", "action": "--action",
                  "check": "Solo verifica", "bridge": "Richiede collegamento"}
        for f in result["features"]:
            print(f"{labels[f['standalone']]} {f['id']} · {f['label']} · {f['description']}")
        return
    if result["mode"] == "native-check":
        print(f"Lettura nativa riuscita · giocatori {result['players']} · posti {result['max_players']} "
              f"· squadra host {result['host_team']} · gruppo {'OK' if result['ok'] else 'da verificare'}")
        print(f"Funzioni dichiarate da BL2 {result['declared']} su {result['functions']} · "
              f"registrazioni previste {result['registrations']}")
        for name in result["unconfirmed"]:
            print("Dichiarazione non confermata ·", name)
        print("La ricezione sincrona degli eventi e gli oggetti in gioco richiedono ancora UnrealSDK.")
        return
    if result["mode"] == "self-test":
        print(f"Prova offline superata · BL2 Mod {result['version']} · {result['handlers']} eventi "
              f"registrati · {result['rosters']} gruppi simulati")
        print("Prova driver · registrazioni simulate", result["native"]["handlers"])
        print("Eventi simulati · " + ", ".join(result["simulated"]))
        return
    plan = result["plan"]
    if result["mode"] == "check":
        print(f"Controllo in sola lettura · giocatori {result['players']} · "
              f"effettivi {result['effective_players']}")
        print(independent_lobby.summary(result["lobby"]))
        print("Squadre", result["team_indices"], "·",
              "conformi" if result["teams_ok"] else "diverse dal piano")
        print("Ping in ms", result["ping_ms"])
        print("Regole per i posti extra", result["damage_operators"].count(5), "su 4 ·",
              "compatibili" if result["damage_ok"] else "danni da verificare")
    print(f"Piano per {plan['players']} giocatori · bottino ×{plan['loot_factor']} "
          f"· nemici ×{plan['enemy_factor']}")
    if result["mode"] == "replay":
        print("Squadre simulate", plan["team_indices"], "· righe danni", plan["damage_slots"])
        print("Bonus salute a 1×, 2× e 3×", plan["health_tiers"])


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--watch", action="store_true", help="Segui le variazioni del gruppo senza scrivere.")
    mode.add_argument("--features", action="store_true", help="Elenca funzioni e requisiti.")
    mode.add_argument("--self-test", action="store_true", help="Verifica eventi e regole senza BL2.")
    mode.add_argument("--native-check", action="store_true", help="Controlla il gruppo e i nomi degli eventi di BL2 in sola lettura.")
    mode.add_argument("--check", action="store_true", help="Leggi lo stato dell'host.")
    mode.add_argument("--replay", type=int, choices=range(1, 6), help="Simula il profilo a cinque posti.")
    mode.add_argument("--run", nargs="+", action="extend", choices=independent_session.MODULES,
                      help="Attiva solo i moduli indicati. Termina con Ctrl+C.")
    mode.add_argument("--action", choices=independent_session.ACTIONS, action="append",
                      help="Scegli un teletrasporto locale o conferma l’uscita mirata dal gruppo.")
    parser.add_argument("--robot", type=int, nargs=3, action="append", metavar=("HEALTH", "DAMAGE", "SPEED"),
                        help="Solo con --run deathtrap. Salute e danno da 1 a 100, volo da 5 a 30 in decimi.")
    parser.add_argument("--game", metavar="CARTELLA", help="Cartella Steam di Borderlands 2.")
    parser.add_argument("--json", action="store_true", help="Risultato in formato JSON.")
    args = parser.parse_args(argv)
    if (args.features or args.self_test or args.replay) and args.game:
        parser.error("La prova offline non usa la cartella di gioco.")
    if args.watch and args.json:
        parser.error("--watch richiede una console interattiva senza --json.")
    if args.run and len(set(args.run)) != len(args.run):
        parser.error("Indica ogni modulo una sola volta.")
    if args.action and (args.json or len(args.action) != 1):
        parser.error("--action richiede una sola azione interattiva senza --json.")
    if "deathtrap" in (args.run or ()):
        if not args.robot or len(args.robot) != 1:
            parser.error("Con deathtrap specifica una volta --robot HEALTH DAMAGE SPEED.")
        try:
            robot = Tuning(*args.robot[0])
        except PatchError as exc:
            parser.error(str(exc))
    elif args.robot:
        parser.error("--robot richiede --run deathtrap.")
    if args.features:
        _show(dict(mode="features", ok=True, features=mod_features.features()), args.json)
        return 0
    action = next(name.replace("_", "-") for name in
                  ("native_check", "watch", "self_test", "check", "replay", "action", "run")
                  if getattr(args, name))
    try:
        if args.watch:
            watch(args.game)
            return 0
        core = Core()
        if args.self_test:
            result = self_test(core)
        elif args.native_check:
            result = native_check(core, args.game)
        elif args.check:
            result = check(core, args.game)
        elif args.replay:
            result = dict(mode=action, ok=True, plan=core.plan(args.replay, 0))
        elif args.action:
            independent_session.run_action(args.game, args.action[0], core)
            result = dict(mode=action, ok=True)
        else:
            options = {"emit": lambda line: print(line, file=sys.stderr)} if args.json else {}
            if args.robot:
                options["robot"] = robot
            independent_session.run_session(args.game, tuple(args.run), core, **options)
            result = dict(mode=action, ok=True, modules=args.run)
    except PatchError as exc:
        result = dict(mode=action, ok=False, error=str(exc))
    except (OSError, ValueError, KeyError, TypeError, IndexError, RuntimeError, ImportError):
        result = dict(mode=action, ok=False, error=_HOST_ERROR if args.check or args.watch or args.native_check else _INVALID)
    _show(result, args.json)
    return 2 if "error" in result else int(not result["ok"])


if __name__ == "__main__":
    raise SystemExit(main())
