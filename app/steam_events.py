"""Summarise the local Steam connection history without exporting log text."""
from dataclasses import dataclass
from datetime import datetime
import os
import re

import steam_bl2


@dataclass(frozen=True)
class Event:
    title: str
    detail: str


_UNKNOWN = Event("Cronologia Steam non disponibile", "Nessun evento di connessione leggibile.")
_LIMIT = 128 * 1024
_STAMP = re.compile(rb"^\[(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d)\] ")


def _summary(data):
    lost = None
    event = _UNKNOWN
    for line in data.splitlines():
        down = b"ConnectionDisconnected(" in line or b"Sending SteamServersDisconnected_t" in line
        up = (b"[Logged On," in line and b"RecvMsgClientLogOnResponse()" in line
              and b"processing complete" in line)
        if not (down or up):
            continue
        stamp = _STAMP.match(line)
        if not stamp:
            continue
        try:
            moment = datetime.fromisoformat(stamp[1].decode("ascii"))
        except ValueError:
            continue
        when = moment.strftime("%d/%m/%Y %H:%M:%S")
        if down:
            lost = moment
            event = Event("Disconnessione Steam registrata", f"{when} · Nessun rientro successivo nel registro.")
        elif lost is not None and lost <= moment:
            if moment.date() == lost.date():
                when = moment.strftime("%H:%M:%S")
            event = Event("Riconnessione Steam registrata",
                          f"Disconnessione {lost:%d/%m/%Y %H:%M:%S} · Rientro {when}")
            lost = None
        else:
            lost = None
            event = Event("Accesso a Steam registrato", when)
    return event


def recent() -> Event:
    """Return historical evidence only. A Steam login cannot confirm a BL2 session."""
    for root in dict.fromkeys(steam_bl2._roots()):
        if not root.is_absolute() or root.drive.startswith("\\\\"):
            continue
        log = root / "logs" / "connection_log.txt"
        try:
            if not log.is_file() or log.is_symlink():
                continue
            with log.open("rb") as stream:
                start = max(0, stream.seek(0, os.SEEK_END) - _LIMIT)
                stream.seek(start)
                data = stream.read(_LIMIT)
        except (OSError, ValueError):
            continue
        # A partial line at the beginning of a bounded read lacks its timestamp.
        return _summary(data.removeprefix(b"\xef\xbb\xbf"))
    return _UNKNOWN
