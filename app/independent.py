"""Console BL2 indipendente. Il controllo non avvia né modifica il gioco."""
import argparse
import ctypes
from hashlib import sha256
import json
from pathlib import Path
import sys

from deathtrap import PatchError
import host_snapshot
import steam_bl2


NATIVE = Path(__file__).resolve().parents[1] / "native"
DLLS = {
    "x64": "256b15e504e34249db816147bbddcb97237cd69d1e892402506cea2826249e9d",
    "x86": "ba8239cd4a45b81819d23aee3c28adb4fbaff9e74e73e5d324e6bae1a2329628",
}
_ENABLED = 7  # co-op, loot, extra damage rows
_DLL_ERROR = "Libreria di regole assente o non valida. Estrai di nuovo il pacchetto completo."
_HOST_ERROR = "Avvia BL2 Steam, build 9218157, e attendi una partita stabile sul PC host."
_INVALID = "Valori della partita non riconosciuti."
_ROWS = (3, 7, 11, 15)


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
        """Slots are zero-based. A replay uses the last guest as the fifth guest."""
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
    n = _number(snapshot["players"], 1, 6)
    host = _number(snapshot["host_slot"], 0, n-1)
    effective = _number(snapshot["effective_players"], 0, 6)
    plan = core.plan(n, host)
    teams = [_number(i, 0, 2) for i in snapshot["team_indices"]]
    pings = [_number(ms, 0, 1020) for ms in snapshot["ping_ms"]]
    ops, rules = snapshot["damage_operators"], snapshot["damage_rules"]
    if len(teams) != n or len(pings) != n or len(ops) != 16 or len(rules) != 16:
        raise PatchError(_INVALID)
    if any(type(v) not in (int, float) or not 0 < v < 10 for v in rules):
        raise PatchError(_INVALID)
    if any(type(op) is not int or not (op == 0 or i in _ROWS and op == 5)
           for i, op in enumerate(ops)):
        raise PatchError(_INVALID)

    # The replication array can change order. Compare guest counts per team,
    # but always require the host itself to be assigned to the dedicated team.
    expected = plan["team_indices"]
    teams_ok = teams[host] == expected[host] and sorted(teams) == sorted(expected)
    operators = [ops[i] for i in _ROWS]
    extended = operators == [5]*4
    damage_ok = extended or (max(n, effective) <= 4 and operators == [0]*4)
    return dict(mode="check", ok=teams_ok and damage_ok, players=n, effective_players=effective,
                team_indices=teams, teams_ok=teams_ok, ping_ms=pings, damage_operators=operators,
                extra_damage_enabled=extended, damage_ok=damage_ok,
                damage_values=[rules[i] for i in plan["damage_slots"]], plan=plan)


def check(core, game):
    info = steam_bl2.probe(game)
    if (info.get("status") != "running" or info.get("build") != "9218157"
            or not info.get("folder") or not info.get("pid") or not info.get("exe")):
        raise PatchError(_HOST_ERROR)
    return compare(core, host_snapshot.read_host(info["folder"]))


def _show(result, as_json):
    if as_json:
        print(json.dumps(result, ensure_ascii=False, allow_nan=False))
        return
    if "error" in result:
        print(result["error"])
        return
    if result["mode"] == "run":
        return  # run_session has already printed the session status.
    plan = result["plan"]
    if result["mode"] == "check":
        print("Controllo in sola lettura ·", result["players"], "giocatori ·",
              result["effective_players"], "effettivi")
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
    mode.add_argument("--check", action="store_true", help="Leggi lo stato dell'host.")
    mode.add_argument("--replay", type=int, choices=range(1, 7), help="Simula un gruppo offline.")
    mode.add_argument("--run", nargs="+", choices=("loot", "collect", "enemies", "gate"),
                      help="Attiva solo i moduli indicati. Termina con Ctrl+C.")
    parser.add_argument("--game", metavar="CARTELLA", help="Cartella Steam di Borderlands 2.")
    parser.add_argument("--json", action="store_true", help="Risultato in formato JSON.")
    args = parser.parse_args(argv)
    if args.replay and args.game:
        parser.error("--replay non usa la cartella di gioco.")
    if args.run and len(set(args.run)) != len(args.run):
        parser.error("Indica ogni modulo una sola volta.")
    action = "check" if args.check else "replay" if args.replay else "run"
    try:
        core = Core()
        if args.check:
            result = check(core, args.game)
        elif args.replay:
            result = dict(mode=action, ok=True, plan=core.plan(args.replay, 0))
        else:
            from independent_session import run_session
            options = {"emit": lambda line: print(line, file=sys.stderr)} if args.json else {}
            run_session(args.game, tuple(args.run), core, **options)
            result = dict(mode=action, ok=True, modules=args.run)
    except PatchError as exc:
        result = dict(mode=action, ok=False, error=str(exc))
    except (OSError, ValueError, KeyError, TypeError, IndexError, RuntimeError):
        result = dict(mode=action, ok=False, error=_HOST_ERROR if args.check else _INVALID)
    _show(result, args.json)
    return 2 if "error" in result else int(not result["ok"])


if __name__ == "__main__":
    raise SystemExit(main())
