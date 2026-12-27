"""Audit one host snapshot. Local seat limits cannot confirm online publication."""
from deathtrap import PatchError


_INVALID = "Dati della lobby non riconosciuti."
_ROWS = (3, 7, 11, 15)


def _number(value, low=0, high=6):
    if type(value) is not int or not low <= value <= high:
        raise PatchError(_INVALID)
    return value


def _limits(maximum, allowed):
    return dict(max_players=_number(maximum, 0, 0x7fffffff),
                max_players_allowed=_number(allowed, 0, 0x7fffffff))


def read_limits(read, game):
    """Use the host reader's reflected fields, with no separate session or writes."""
    return _limits(read(game, "MaxPlayers", "IntProperty"),
                   read(game, "MaxPlayersAllowed", "IntProperty"))


def _values(data, key, length):
    values = data.get(key)
    if type(values) not in (tuple, list) or len(values) != length:
        raise PatchError(_INVALID)
    return values


def _damage_rows(data):
    operators = _values(data, "damage_operators", 16)
    values = _values(data, "damage_rules", 16)
    rows = []
    for index, (operator, value) in enumerate(zip(operators, values)):
        if (type(value) not in (int, float) or not 0 < value < 10
                or type(operator) is not int or not (operator == 0 or index in _ROWS and operator == 5)):
            raise PatchError(_INVALID)
        if index in _ROWS:
            rows.append(dict(index=index, playthrough=index//8+1, champion=bool(index//4%2),
                             operator=operator, covers_extra=operator == 5, value=value))
    return rows


def inspect(snapshot):
    """Validate actual team sizes, local capacity and all four damage branches.

    A snapshot does not identify the join order or who left. A guest can stay
    on team 2 when a primary seat empties. The CLI separately compares the
    current roster with its ideal plan for a fresh lobby.
    """
    if type(snapshot) is not dict:
        raise PatchError(_INVALID)
    count = _number(snapshot.get("players"), 1)
    effective = _number(snapshot.get("effective_players"))
    host = _number(snapshot.get("host_slot"), 0, count-1)
    teams = [_number(team, 0, 2) for team in _values(snapshot, "team_indices", count)]
    guests = teams[:host] + teams[host+1:]
    maximum = allowed = capacity_ok = None
    if "max_players" in snapshot or "max_players_allowed" in snapshot:
        limits = _limits(snapshot.get("max_players"), snapshot.get("max_players_allowed"))
        maximum, allowed = limits["max_players"], limits["max_players_allowed"]
        # BL2 can report zero for a stock limit. Never infer extra seats from
        # that default, or from a high ceiling on a four-player game.
        capacity_ok = (count <= (maximum or 4) <= 6 and effective <= max(4, maximum)
                       and (not maximum or maximum <= (allowed or 4))
                       and (not allowed or count <= allowed))
    # No limits in older snapshots. Report unknown and check only the roster.
    teams_ok = 1 not in teams and teams.count(0) <= 4 and teams.count(2) <= 2
    if maximum is not None:
        teams_ok = teams_ok and teams.count(2) <= max(0, maximum - 4)
    rows = _damage_rows(snapshot)
    covered = sum(row["covers_extra"] for row in rows)
    damage_ok = covered == 4 or (covered == 0 and max(count, effective, maximum or 0) <= 4)
    return dict(max_players=maximum, max_players_allowed=allowed, capacity_ok=capacity_ok,
                host_team=teams[host], guest_teams=guests, teams_ok=teams_ok,
                damage_rows=rows, damage_ok=damage_ok,
                ok=capacity_ok is not False and teams_ok and damage_ok)


def summary(lobby):
    """Display local limits only. Do not infer published or free online slots."""
    maximum = lobby["max_players"]
    if maximum is None:
        seats = "Limiti locali non rilevati"
    else:
        allowed = lobby["max_players_allowed"]
        seats = f"Posti locali {maximum or 'predefiniti'} · limite {allowed or 'predefinito'}"
        if not lobby["capacity_ok"]:
            seats += " (da verificare)"
    guests = ", ".join(map(str, lobby["guest_teams"])) or "nessuno"
    missing = [str(row["index"]) for row in lobby["damage_rows"] if not row["covers_extra"]]
    warning = " · righe danni da verificare " + ", ".join(missing) if not lobby["damage_ok"] else ""
    return f"{seats} · squadra host {lobby['host_team']} · squadre ospiti {guests}{warning}"
