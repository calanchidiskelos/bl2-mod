"""One local-host recheck of an already attempted gathering predicate per toggle."""
from dataclasses import dataclass

import party_gate
from .coop import guest_pawn, valid_size


@dataclass(frozen=True)
class Ticket:
    host: tuple
    level: int
    pawn: int
    gate: int
    region: int
    count: int
    path: str = party_gate.BANDIT_GATE
    enabled: bool = True
    guest: tuple = ()  # PRI, controller and pawn addresses at the host's toggle


_BASE = "BanditSlaughter_Combat.TheWorld:PersistentLevel."
_SEQ = _BASE+"Main_Sequence."
_TOUCH = {"SeqEvent_Touch_0":(1,"BanditSlaughter_Gather"),"SeqEvent_Touch_4":(2,"Gather"),
          "SeqEvent_Touch_5":(3,"Gather"),"SeqEvent_Touch_6":(4,"Gatherobj"),
          "SeqEvent_Touch_1":(5,"Gather")}


def _matches(obj,address):
    return obj is not None and obj._get_address()==address


def _ready(pc,ticket,*,paused=False):
    world,gri,player,host = ticket.host
    info = pc.WorldInfo
    if (not _matches(pc,player) or not _matches(pc.Pawn,ticket.pawn)
            or not _matches(info,world) or not _matches(info.GRI,gri)
            or not _matches(pc.PlayerReplicationInfo,host) or info.NetMode!=2
            or not _matches(info.CommittedPersistentLevel,ticket.level)
            or len(info.PreparingLevelNames) or bool(pc.IsPaused())!=paused or pc.bDeleteMe
            or pc.Pawn.bDeleteMe or pc.Pawn.Controller!=pc or pc.Pawn.WorldInfo!=info
            or pc.Pawn.InjuredState or pc.Pawn.GetHealth()<=0):
        return False
    players = info.GRI.PRIArray
    return (valid_size(pc,len(players)) and all(p is not None for p in players)
            and len({p._get_address() for p in players})==len(players)
            and any(_matches(p,host) for p in players))


def waiting(pc,ticket):
    """Keep scalar data only during a genuine pause on the original host."""
    return bool(getattr(pc,"IsPaused",lambda:False)()) and _ready(pc,ticket,paused=True)


def _linked(gate,region,player,variable):
    if len(gate.VariableLinks)!=2:
        return False
    refs = {}
    for link in gate.VariableLinks:
        if len(link.LinkedVariables)!=1:
            return False
        ref = link.LinkedVariables[0]
        refs[ref._path_name()] = ref
    return (set(refs)=={player,variable} and refs[player].Class.Name=="SeqVar_Player"
            and refs[player].bAllPlayers and refs[variable].Class.Name=="SeqVar_Object"
            and refs[variable].ObjValue==region)


def _direct(output,gate):
    return (not output.bDisabled and not output.bHasImpulse and len(output.Links)==1
            and output.Links[0].LinkedOp==gate and output.Links[0].InputLinkIdx==0)


def _inside(pc,region,event,ticket):
    pawn = guest_pawn(pc,ticket.guest) if ticket.guest else pc.Pawn
    return (pawn is not None and pawn in event.TouchedList and pawn in region.Touching
            and region in pawn.Touching and region.Encompasses(pawn))


def _outside(pc,region,ticket):
    # A legitimate full group should keep access without repeating a success.
    inside = ticket.guest[0] if ticket.guest else ticket.host[3]
    actor = ticket.guest[2] if ticket.guest else ticket.pawn
    for pri in pc.WorldInfo.GRI.PRIArray:
        if _matches(pri,inside):
            continue
        controller = pri.Owner
        pawn = controller.Pawn if controller is not None else None
        if (pawn is not None and not _matches(pawn,actor) and pawn.PlayerReplicationInfo==pri
                and pawn.Class.Name=="WillowPlayerPawn" and not pawn.bDeleteMe
                and pawn.WorldInfo==pc.WorldInfo and pawn.Controller==controller
                and pawn not in region.Touching and region not in pawn.Touching
                and not region.Encompasses(pawn)):
            return True
    return False


def _entry(pc,region,gate,ticket):
    path = ticket.path
    events = [e for e in region.GeneratedEvents if e is not None and e.bEnabled]
    if len(events)!=1:
        return False
    event = events[0]
    entry = event._path_name()
    if (event.Class.Name!="SeqEvent_Touch"
            or entry.rpartition(".")[0]!=path.rpartition(".")[0]
            or not entry.rpartition(".")[2].startswith("SeqEvent_Touch_")):
        return False
    if (not event.bRegistered or not event.bPlayerOnly or event.Originator!=region
            or event.bClientSideOnly or event.bAIOnly or event.bAllowDeadPawns
            or not _inside(pc,region,event,ticket)):
        return False
    if not _direct(event.OutputLinks[0],gate):
        return False
    # Only reversible checks have Untouched wired back to the same input.
    if not ticket.enabled and (len(event.OutputLinks)<2 or not _direct(event.OutputLinks[1],gate)):
        return False
    condition = event.CustomEnableCondition
    if condition.Class.Name!="SequenceEventEnableByMission" or not condition.bIsObjectiveSpecific:
        return False
    mission,objective = condition.LinkedMission,condition.LinkedObjective
    name = mission._path_name()
    if (mission.Class.Name!="MissionDefinition" or objective.Class.Name!="MissionObjectiveDefinition"
            or not objective._path_name().startswith((name+":",name+"."))):
        return False
    if path==party_gate.BANDIT_GATE:
        if entry[len(_SEQ):] not in _TOUCH:
            return False
        index,suffix = _TOUCH[entry[len(_SEQ):]]
        if (name!="GD_Z1_BanditSlaughter.M_BanditSlaughter"+str(index)
                or objective._path_name() not in (name+":"+suffix,name+"."+suffix)):
            return False
    tracker = pc.WorldInfo.GRI.MissionTracker
    return (tracker.GetMissionStatus(mission)==1 and tracker.IsMissionObjectiveActive(objective)
            and not tracker.IsMissionObjectiveComplete(objective)
            and tracker.GetObjectiveCount(objective)==0
            and (not ticket.guest or _inside(pc,region,event,ticket)))


def _idle(gate,ticket):
    if (ticket.count<=0 or gate.ActivateCount!=ticket.count or bool(gate.bIsTrue)==ticket.enabled
            or bool(gate.bAllActorsInVolumes)==ticket.enabled
            or gate.bActive or gate.bIsActivated or len(gate.InputLinks)!=1):
        return False
    link = gate.InputLinks[0]
    return not (link.bHasImpulse or link.bDisabled or link.QueuedActivations)


def recheck(pc,sdk,ticket):
    """Game thread only. Re-run the predicate, never a success output or start switch."""
    try:
        if not _ready(pc,ticket):
            return False
        kind,player,variable,volume = party_gate._GATES[ticket.path]
        if kind!=party_gate._IN or ".TriggerVolume_" not in volume:
            return False
        gate = sdk.find_object(kind,ticket.path)
        region = sdk.find_object("TriggerVolume",volume)
        if (not _matches(gate,ticket.gate) or not _matches(region,ticket.region)
                or gate._path_name()!=ticket.path or region._path_name()!=volume
                or region.WorldInfo!=pc.WorldInfo or region.bDeleteMe or not _idle(gate,ticket)
                or not _linked(gate,region,player,variable) or not _entry(pc,region,gate,ticket)):
            return False
        if not ticket.enabled and not _outside(pc,region,ticket):
            return False
        if not _ready(pc,ticket) or not _idle(gate,ticket):
            return False
        # The same input as Touched. BL2 must still run IsInVolume itself.
        gate.ForceActivateInput(0)
        return True
    except Exception:
        return False
