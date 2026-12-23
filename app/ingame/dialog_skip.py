"""Request the end of individual gameplay lines on BL2's game thread."""
from collections import deque
from time import monotonic


_INTERVAL = .09
_BATCH = 24
_MOVIE = ("cinematic", "cutscene", "matinee", "bink")
_ACTIONS = ("WillowDialogAct_Talk", "GearboxDialogAct_Talk")
_TAGS = ("WillowDialogEventTag", "WillowDialogEventTagSpecialized", "GearboxDialogEventTag")
_STALE = (AttributeError, LookupError, OverflowError, ReferenceError, RuntimeError, TypeError, ValueError)


def _matinee(actor):
    # These flags belong to WillowPawn. Pure ECHO actors are ordinary Actors.
    return (getattr(actor, "bUnderMatineeControl", False)
            or getattr(actor, "bUnderMatineeAnimControl", False))


def _game(pc):
    """Return no context when authority, the camera or a movie is uncertain."""
    world, pawn = pc.WorldInfo, pc.Pawn
    if (pc.Class.Name != "WillowPlayerController" or pc.bDeleteMe or pc.bReturningToMenu
            or isinstance(world.NetMode, bool) or world.NetMode not in (0, 2)
            or world.Game.Class.Name != "WillowCoopGameInfo"
            or world.Game.TravelCountdownTime or world.Game.TravelPostCountdownTime
            or world.CommittedPersistentLevel is None or len(world.PreparingLevelNames)
            or pawn is None or pawn.bDeleteMe or pawn.WorldInfo != world
            or pc.IsLocalPlayerController() is not True or pc.IsPaused()
            or pc.bCinematicMode is not False or pc.bKismetEnabledCinematicMode is not False
            or pc.bClientSimulatingViewTarget or _matinee(pawn)
            or pc.IsLoadingMoviePlaying() is not False or pc.IsAnyBinkMoviePlaying() is not False
            or pc.IsMissionMoviePlaying() is not False or pc.GetViewTarget() not in (pc, pawn)):
        return None
    manager = pc.GetWillowGlobals().GetDialogManager()
    if manager.Class.Name == "WillowDialogManager" and manager.bEnabled is True:
        return world, world.CommittedPersistentLevel, manager


def _batch(items, start):
    size = len(items)
    for i in range(min(size, _BATCH)):
        yield items[(start + i) % size]


def _speakers(manager, start):
    # Some ECHOs have no visible pawn. The pool can contain unused entries,
    # so every candidate still has to own an active talking component.
    yield manager.EchoActor
    yield from _batch(manager.PureEchoActors, start)
    for event in _batch(manager.EventDataPool, start):
        try:
            if event is not None and event.LiveTalkAction is not None:
                yield event.LastTalker
        except _STALE:
            continue
    yield from _batch(manager.Talkers, start)


def _key(component, event, action):
    # BL2 reuses both event slots and talk actions. Keep only scalar identities,
    # never SDK objects across ticks, and distinguish sequential lines in a chain.
    return (component._get_address(), event._get_address(), event.UseCount,
            action._get_address(), event.LiveTalkActionDataID)


def _line(actor, world, manager):
    if actor.bDeleteMe or actor.WorldInfo != world or _matinee(actor):
        return None
    component = actor.DialogComponent
    if (component is None or component.EventData is None or component.Owner != actor
            or component.Class.Name != "GearboxDialogComponent" or component.bIsReattaching
            or component.IsTalking() is not True):
        return None
    event = component.EventData
    if event is None or event.LastTalker != actor or event.IsActive() is not True:
        return None
    action = event.LiveTalkAction
    if action is None or action.Class.Name not in _ACTIONS or action.bPreviewing:
        return None
    key = _key(component, event, action)
    tag = manager.GetEventTagForEventInfo(event.EventInfo)
    if (tag is None or tag.Class.Name not in _TAGS or tag.bSoundEffect is not False
            or tag.bIsDeathScream is not False):
        return None
    # Protect scene-specific lines even just before the camera takes over.
    paths = (tag._path_name() + " " + action._path_name()).casefold()
    if any(word in paths for word in _MOVIE):
        return None
    return key, component, tag


class DialogSkip:
    def __init__(self):
        self.cancel()

    def cancel(self):
        self._next = 0.
        self._offset = 0
        self.requests = 0
        self._recent = deque(maxlen=64)

    def tick(self, pc):
        """Call only while enabled. Return the number of native stop requests."""
        now = monotonic()
        if now < self._next:
            return 0
        self._next = now + _INTERVAL
        recent = self._recent
        try:
            game = _game(pc)
            if not game:
                return 0
            world, level, manager = game
            start = self._offset
            self._offset += _BATCH
            for actor in _speakers(manager, start):
                if actor is None:
                    continue
                try:
                    line = _line(actor, world, manager)
                except _STALE:
                    continue
                if not line:
                    continue
                key, component, tag = line
                stamp = (level._get_address(), key, tag._get_address())
                if stamp in recent:
                    continue
                # Resolving the tag and checking the camera can call back into
                # the game. A changed event or scene must wait for a fresh scan.
                if _game(pc) != game or actor.bDeleteMe or _matinee(actor) or actor.DialogComponent != component:
                    return 0
                current = component.EventData
                if (current is None or current.LastTalker != actor
                        or _key(component, current, current.LiveTalkAction) != key
                        or recent is not self._recent):
                    return 0
                recent.append(stamp)
                # Let BL2 decide if this particular tagged line can end. A stop
                # can trigger another event or a cutscene, so do not keep scanning.
                component.StopTalking(tag, False)
                if recent is self._recent:
                    self.requests += 1
                return 1
        except _STALE:
            pass
        return 0
