"""Read BL2's own hovered map icon on the game thread. No cursor projection.

Field references: StatusMenuMapGFxObject.MapObjectData and the two
WillowGameReplicationInfo waypoint structs in WillowGame_structs.h,
https://github.com/RobChiocchio/BL2-SDK/tree/master/bl2-sdk
"""
from dataclasses import dataclass
from math import dist, isfinite


_STATIONS = {"LevelTravelStation": "exit", "FastTravelStation": "fast",
             "VehicleSpawnStationTerminal": "ride"}
_ERRORS = (AttributeError, LookupError, TypeError, ValueError, OverflowError,
           ReferenceError, RuntimeError, OSError)


@dataclass(frozen=True)
class Selection:
    category: str
    position: tuple
    radius: int
    # Keep only scalar identities for the second check, never Unreal objects.
    identity: tuple
    station_actor: int = 0
    objective: int = 0
    turnin_actor: int = 0


def _xyz(v):
    return v.X, v.Y, v.Z


def _valid(pos):
    return (len(pos) == 3 and any(pos)
            and all(isfinite(x) and abs(x) < 1_000_000 for x in pos))


def _actor_waypoint(icon, slot, world, identity):
    """Some mission diamonds sit above a terminal or a turn-in character."""
    transition = slot.bCanTransition
    objective = slot.WaypointObjective
    if transition is True:
        kinds = ("FastTravelStation", "LevelTravelStation")
    elif transition is False and objective is None:
        kinds = ("WillowAIPawn", "WillowInteractiveObject")
    else:
        return None
    actor = slot.WaypointActor
    if (icon.bWaypoint is not True or actor is None or actor.Class.Name not in kinds
            or actor.WorldInfo != world or actor.bDeleteMe or actor.bHidden):
        return None
    address = actor._get_address()
    bound = icon.ClientInteractiveObject
    if (type(address) is not int or not 0 < address < 2**32
            or bound is not None and bound._get_address() != address):
        return None
    location = _xyz(actor.Location)
    pos = _xyz(slot.WaypointLocation)
    if not any(pos):
        pos = location
    custom = _xyz(icon.CustomObjectLoc)
    if (not _valid(location) or not _valid(pos) or dist(location, pos) > 650
            or (any(custom) and custom not in (pos, location))):
        return None
    source = identity + (icon.WaypointIndex,)
    if not transition:
        return Selection("objective", pos, 0, source, turnin_actor=address)
    ref = objective._get_address() if objective is not None else 0
    if objective is not None and (type(ref) is not int or not 0 < ref < 2**32):
        return None
    return Selection("objective", pos, 0, source, station_actor=address, objective=ref)


def _waypoint(icon, world, identity):
    area = icon.bAreaWaypoint
    gri = world.GRI
    slots = gri.ActiveAreaWaypoints if area else gri.ActiveWaypoints
    index = icon.WaypointIndex
    if not 0 <= index < len(slots) or len(slots) != (4 if area else 6):
        return None
    slot = slots[index]
    objective = slot.WaypointObjective
    if objective is not None and objective.Class.Name != "MissionObjectiveDefinition":
        return None
    if not area and (objective is None or getattr(slot, "bCanTransition", False) is True):
        return _actor_waypoint(icon, slot, world, identity)
    if objective is None or icon.ClientInteractiveObject is not None:
        return None
    pos = _xyz(slot.WaypointLocation)
    radius = slot.WaypointRadius if area else 0
    if area and not 1 <= radius <= 100_000:
        return None
    actor = None if area else slot.WaypointActor
    if actor is not None:
        kind = getattr(getattr(actor, "Class", None), "Name", "")
        if actor.WorldInfo != world or actor.bDeleteMe or "Travel" in kind or "Transition" in kind:
            return None
        # Match teleport._mission, which uses the actor only for an empty slot location.
        if not any(pos):
            pos = _xyz(actor.Location)
    custom = _xyz(icon.CustomObjectLoc)
    if not _valid(pos) or (any(custom) and custom != pos):
        return None
    return Selection("objective", pos, radius, identity + (
        index, objective._get_address(), actor._get_address() if actor is not None else 0))


def capture(movie):
    """Snapshot the info card selected by HandleMapInputKey, or fail closed."""
    try:
        # WillowPlayerController.EBackButtonScreen.CS_Map
        if (movie.CurrentScreen != 2 or not movie.bFullyOpened or movie.bContextMenuUp
                or movie.bDraggingMouse):
            return None
        panel = movie.StatusMenuMap
        if not panel.bSizesInitialized or panel.bMapFrameDirty or panel.InfoBoxClip is None:
            return None
        index = panel.InfoBoxIconIndex
        icons = panel.MapObjects
        if not 0 <= index < len(icons):
            return None
        icon = icons[index]
        if (not icon.bShowInfoBox or icon.bIsDirty or icon.Player is not None
                or icon.Vehicle is not None or icon.WPRI is not None):
            return None
        owner = panel.PlayerOwner
        world = owner.WorldInfo
        if len(world.PreparingLevelNames):
            return None
        identity = (owner._get_address(), world.CommittedPersistentLevel._get_address(), index)
        actor = icon.ClientInteractiveObject
        landmark = icon.Landmark
        if icon.bWaypoint or icon.bAreaWaypoint:
            if landmark is not None:
                return None
            return _waypoint(icon, world, identity)
        if actor is not None and landmark is None:
            category = _STATIONS.get(actor.Class.Name)
        elif actor is None and landmark is not None and landmark.LandmarkType == 1:
            # ELandmarkType.LANDMARK_Transition. Require an actual exit at that exact site.
            actor, category = landmark, "exit"
        else:
            return None
        if not category or actor.WorldInfo != world or actor.bDeleteMe:
            return None
        pos = _xyz(actor.Location)
        if _valid(pos):
            return Selection(category, pos, 0, identity + (actor._get_address(),))
    except _ERRORS:
        # A map can close or lose a streamed actor between the two key events.
        return None
    return None


def match(selection, view):
    """Return one verified Point. Reject duplicates even when only one is usable."""
    if selection is None or view is None or view.origin is None:
        return None
    found = [p for p in view.points if p.category == selection.category
             and p.position == selection.position and p.radius == selection.radius
             and getattr(p, "station_actor", 0) == selection.station_actor
             and getattr(p, "turnin_actor", 0) == selection.turnin_actor
             and (not selection.turnin_actor or p.objective == 0)
             and (not selection.station_actor or p.objective == selection.objective)]
    if len(found) != 1:
        return None
    point = found[0]
    if point.allowed and point.key and _valid(point.position) and _valid(point.landing):
        return point
    return None
