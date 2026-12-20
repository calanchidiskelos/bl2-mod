"""Identify party gates from live, map-local Kismet links, without activating them."""
from dataclasses import dataclass
import re


@dataclass(frozen=True)
class Settings:
    enabled: bool = False

    def __post_init__(self):
        if type(self.enabled) is not bool:
            raise ValueError("Impostazione Basta Uno non valida.")


FIELDS = {
    "SeqAct_AllPlayersInVolume": "bCheckForAllPlayers",
    "SeqAct_IsInVolume": "bAllActorsInVolumes",
}
_LEVEL = ".TheWorld:PersistentLevel."
_DANGER = re.compile(
    r"default__|testingzone|reset|out[\W_]*of[\W_]*bounds|kill|death|dead|wipe|"
    r"fail|respawn|removeplayers|modifyhealth|togglegodmode|destroy", re.I,
)
_GATHER = {
    "stage_gathered", "pregathered", "playersgathered", "playersgatheredmama",
    "playerready", "playersready", *(f"stage{i}_startround" for i in range(1, 6)),
}
_RELAY = {"WillowSeqCond_MultiplePlayersInGame", "SeqAct_Log"}
STALE = (AttributeError, LookupError, ReferenceError, RuntimeError, TypeError, ValueError)


def _kind(obj):
    return str(obj.Class.Name)


def _variables(node, name):
    return [var for link in node.VariableLinks
            if name in (str(link.PropertyName).casefold(), str(link.LinkDesc).casefold())
            for var in link.LinkedVariables]


def _outputs(node):
    return [link.LinkedOp for output in node.OutputLinks for link in output.Links]


def _party_signal(op):
    kind = _kind(op)
    if kind == "SeqAct_DisplayTrainingMessage":
        return any(str(getattr(op, attr, "")).casefold().startswith("partytocontinue")
                   for attr in ("Key", "TitleKey"))
    if kind == "SeqAct_DisplayWillowHUDMessage":
        return "partytocontinue" in str(op.MarkupString).casefold()
    if kind == "WillowSeqAct_MissionCustomEvent":
        return str(op.EventName).casefold() in _GATHER
    return False


def _candidate(node, world):
    kind, path = _kind(node), node._path_name()
    zone, sep, local = path.partition(_LEVEL)
    if (kind not in FIELDS or not sep or not zone or not local.startswith("Main_Sequence.")
            or not local.rsplit(".", 1)[-1].startswith(kind + "_") or _DANGER.search(path)):
        return None
    actors = _variables(node, "actors")
    if kind == "SeqAct_IsInVolume":
        # A player variable can also feed rewards, dialogue and other actions.
        # Only the comparison on the action itself is eligible for editing.
        if len(actors) != 1 or _kind(actors[0]) != "SeqVar_Player" or not actors[0].bAllPlayers:
            return None
    elif actors:
        return None

    variables = _variables(node, "volumes")
    if len(variables) != 1 or _kind(variables[0]) != "SeqVar_Object":
        return None
    volume = variables[0].ObjValue
    if (_kind(volume) not in {"SimpleVolume", "TriggerVolume"} or volume.bDeleteMe
            or volume.WorldInfo != world or not volume._path_name().startswith(zone + _LEVEL)
            or _DANGER.search(volume._path_name())):
        return None

    direct = _outputs(node)
    # Follow the multiplayer branch or diagnostic log used as a pass-through.
    # Do not traverse arbitrary graphs, which may contain unrelated gates.
    branch = direct + [target for op in direct if _kind(op) in _RELAY for target in _outputs(op)]
    for op in branch:
        if _DANGER.search(_kind(op)) or any(
                _DANGER.search(str(getattr(op, field, "")))
                for field in ("EventName", "CustomEventName", "LogMessage")):
            return None
    confirmed = any(_party_signal(op) for op in branch)
    if not confirmed and not (kind == "SeqAct_IsInVolume" and len(direct) == 1
                              and _kind(direct[0]) == "SeqCond_CompareBool"):
        return None
    return confirmed, (path.rsplit(".", 1)[0], volume._path_name())


def targets(nodes, world):
    """Include a companion boolean check only for the same confirmed gate and volume."""
    volumes, companions, selected = set(), [], {}
    for node in nodes:
        try:
            candidate = _candidate(node, world)
            if candidate is None:
                continue
            confirmed, key = candidate
            name, kind = node._path_name(), _kind(node)
            if confirmed:
                selected[name] = node
                if kind == "SeqAct_AllPlayersInVolume":
                    volumes.add(key)
            else:
                companions.append((key, name, node))
        except STALE:
            # Missing or partially streamed links are not proof of a party gate.
            continue
    selected.update((name, node) for key, name, node in companions if key in volumes)
    return selected
