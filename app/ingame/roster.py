"""Synchronous, anonymous host changes from the standalone read-only check."""
from dataclasses import dataclass
from threading import get_ident

from .events import Events, Phase


_EVENT = "host.roster"
_INVALID = "Dati del gruppo non validi."


@dataclass(frozen=True, slots=True)
class Roster:
    players: int
    host_team: int
    guest_teams: tuple[int, ...]
    max_players: int | None
    max_players_allowed: int | None
    damage_ok: bool
    teams_ok: bool
    capacity_ok: bool | None
    ok: bool


def _snapshot(report):
    # Copy only the bounded counters and flags. Never keep the report, its
    # original slot order, or any unrecognised fields supplied by the reader.
    if type(report) is not dict or type(report.get("lobby")) is not dict:
        raise ValueError(_INVALID)
    lobby = report["lobby"]
    players, host, guests = report.get("players"), lobby.get("host_team"), lobby.get("guest_teams")
    if (type(players) is not int or not 1 <= players <= 6
            or type(guests) not in (list, tuple) or len(guests) != players-1
            or any(type(team) is not int or not 0 <= team <= 2 for team in (host, *guests))
            or any(type(report.get(key)) is not bool for key in ("damage_ok", "teams_ok", "ok"))):
        raise ValueError(_INVALID)
    maximum, allowed, capacity = lobby["max_players"], lobby["max_players_allowed"], lobby["capacity_ok"]
    # Older reports explicitly mark all three capacity fields as unknown.
    if maximum is not None or allowed is not None or capacity is not None:
        if (type(capacity) is not bool or
                any(type(n) is not int or not 0 <= n <= 0x7fffffff for n in (maximum, allowed))):
            raise ValueError(_INVALID)
    return Roster(players, host, tuple(sorted(guests)), maximum, allowed,
                  report["damage_ok"], report["teams_ok"], capacity, report["ok"])


class HostFeed:
    """Read once per explicit poll on the owner thread, without a game driver."""

    def __init__(self, read, *, driver=None):
        if not callable(read):
            raise ValueError("Lettore del gruppo non valido.")
        self._thread = get_ident()
        self._events = Events(driver)
        self._driver = driver
        self._last_words = None
        self.mask = 0
        self._read = read
        self._previous = None
        self._polling = False

    def on_change(self, ident, callback):
        if not callable(callback):
            raise ValueError("Destinatario del gruppo non valido.")

        def notify(previous, current):
            # Observers cannot suppress subsequent handlers by returning BLOCK.
            callback(previous, current)

        return self._events.listen(_EVENT, Phase.POST, ident, notify)

    def poll(self):
        if self._events.closed or self._polling or get_ident() != self._thread:
            raise RuntimeError("Lettura del gruppo non disponibile.")
        self._polling = True
        # Only commit a fully delivered reading. After a failed read or handler
        # the next successful observation starts a new series.
        previous, self._previous = self._previous, None
        try:
            report = self._read()
            current = _snapshot(report)
            if not self._events.handlers:
                return False
            changed = current != previous
            if self._driver is None:
                if changed:
                    self._events.replay(_EVENT, Phase.POST, previous, current)
            else:
                # Canonical public values only. Never pass an engine address,
                # network name, chat message or guest identifier to the DLL.
                teams = (current.host_team, *current.guest_teams)
                words = (current.players, 0, report["effective_players"], current.max_players,
                         current.max_players_allowed, *teams, *([0]*(6-len(teams))),
                         *report["damage_operators"], 0)
                self.mask = self._driver.changes(None if previous is None else self._last_words, words)
                changed = changed or bool(self.mask)
                if changed:
                    self._driver.emit(_EVENT, Phase.POST, previous, current)
                if not self._events.closed:
                    self._last_words = words
            if not self._events.closed:
                self._previous = current if changed else previous
            return changed
        finally:
            self._polling = False

    def close(self):
        self._events.close()
        self._previous = self._read = self._last_words = None
        if self._driver is not None:
            self._driver.close()
