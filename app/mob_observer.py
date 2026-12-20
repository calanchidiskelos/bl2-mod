"""Read a bounded BL2 Steam 9218157 pawn list through a solo or host session.

Counts describe loaded actors. A matching balance does not establish health,
hostility, proximity or whether a particular encounter can accept reinforcements.
"""
from dataclasses import dataclass

from deathtrap import PatchError
import solo_bl2 as live


@dataclass(frozen=True)
class Stats:
    total: int
    common: int
    families: tuple[str, ...]


_FAMILIES = {
    "Marauder": ("MarauderGrunt", "MarauderRegular"),
    "Psycho": ("Psycho", "PsychoSnow", "PsychoBurning"),
    "Nomad": ("Nomad", "NomadPyro", "NomadShock"),
    "Loader": ("LoaderGUN", "LoaderBUL", "LoaderPWR"),
    "Engineer": ("Engineer", "EngineerArms"),
    "Skag": ("SkagPup", "SkagAdult", "SkagSpitter"),
    "PrimalBeast": ("PrimalBeast", "PrimalBeastAdult", "PrimalBeast_Slinger"),
    "SpiderAnt": ("SpiderantWorker", "SpiderantSoldier"),
    "Stalker": ("StalkerNeedle", "StalkerAmbush"),
    "Rakk": ("Rakk",),
}
_COMMON = {
    f"GD_Population_{family}.Balance.PawnBalance_{name}".casefold(): family
    for family, members in _FAMILIES.items() for name in members
}
_OTHER_PAWNS = {
    "Pawn", "Scout", "MatineePawn", "GamePawn", "GearboxPawn", "WillowPawn",
    "WillowPlayerPawn", "WillowAICranePawn", "DeployableTurretActor", "WillowWeaponPawn",
    "Vehicle", "SVehicle", "WillowVehicleBase", "WillowVehicle", "WillowVehicle_Turret",
    "WillowVehicle_ChopperVehicle", "WillowVehicle_FlyingVehicle", "WillowVehicle_Tank",
    "WillowVehicle_WheeledVehicle",
}
_LIMIT = 512
_INVALID = "Elenco dei personaggi non stabile. Riprova dopo il caricamento."


def _check(condition):
    if not condition:
        raise PatchError(_INVALID)


def _kind(session, obj):
    _check(type(obj) is int and 0x10000 <= obj < 2**32 - 0x684 and obj % 4 == 0)
    _check(session._object(session._uint(obj + 0x20)) == obj)
    return session._class(obj)


def _family(session, balance):
    if not balance:
        return None  # Summons and scripted pawns may have no population balance.
    _check(_kind(session, balance) == "AIPawnBalanceDefinition")
    # _path omits the numeric FName suffix. Ignore numbered runtime copies.
    if session._uint(balance + 0x30) or session._uint(balance + 0x54) & 1:
        return None
    return _COMMON.get(session._path(balance).casefold())


def observe(session, world) -> Stats:
    """Return one verified snapshot, never a partial list from a map change."""
    try:
        _check(_kind(session, world) == "WorldInfo")
        first = pawn = session._uint(world + 0x3B8)
        links, families = {}, []
        total = 0
        while pawn:
            _check(len(links) < _LIMIT and pawn not in links)
            kind = _kind(session, pawn)
            _check(kind == "WillowAIPawn" or kind in _OTHER_PAWNS)
            _check(session._uint(pawn + 0xE0) == world)
            following = session._uint(pawn + 0x1B4)
            if kind == "WillowAIPawn":
                total += 1
                balance = session._uint(pawn + 0x680)
                family = _family(session, balance)
                if family:
                    families.append(family)
                _check(session._uint(pawn + 0x680) == balance)
            links[pawn] = following
            pawn = following
        for actor, following in links.items():
            _check(session._uint(actor + 0x1B4) == following and session._uint(actor + 0xE0) == world)
        _check(session._uint(world + 0x3B8) == first and live.authority(session)[2] == world)
        return Stats(total, len(families), tuple(sorted(set(families))))
    except PatchError:
        raise
    except (OSError, LookupError, TypeError, ValueError, AttributeError, OverflowError) as exc:
        raise PatchError(_INVALID) from exc
