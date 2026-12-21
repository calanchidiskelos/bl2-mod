"""Re-evaluate only a missed Bandit Slaughter gathering check on explicit ON."""
from dataclasses import dataclass

import party_gate


@dataclass(frozen=True)
class Ticket:
    host: tuple
    level: int
    pawn: int
    gate: int
    region: int
    count: int


_BASE = "BanditSlaughter_Combat.TheWorld:PersistentLevel."
_SEQ = _BASE+"Main_Sequence."
_TOUCH = {"SeqEvent_Touch_0":(1,"BanditSlaughter_Gather"),"SeqEvent_Touch_4":(2,"Gather"),
          "SeqEvent_Touch_5":(3,"Gather"),"SeqEvent_Touch_6":(4,"Gatherobj"),
          "SeqEvent_Touch_1":(5,"Gather")}


def _matches(obj,address):
    return obj is not None and obj._get_address()==address


def _ready(pc,ticket):
    world,gri,player,host = ticket.host
    info = pc.WorldInfo
    if (not _matches(pc,player) or not _matches(pc.Pawn,ticket.pawn)
            or not _matches(info,world) or not _matches(info.GRI,gri)
            or not _matches(pc.PlayerReplicationInfo,host) or info.NetMode!=2
            or not _matches(info.CommittedPersistentLevel,ticket.level)
            or len(info.PreparingLevelNames) or pc.IsPaused() or pc.bDeleteMe
            or pc.Pawn.bDeleteMe or pc.Pawn.Controller!=pc or pc.Pawn.WorldInfo!=info
            or pc.Pawn.InjuredState or pc.Pawn.GetHealth()<=0):
        return False
    players = info.GRI.PRIArray
    return (2<=len(players)<=4 and all(p is not None for p in players)
            and len({p._get_address() for p in players})==len(players)
            and any(_matches(p,host) for p in players))


def _entry(pc,region,gate):
    events = [e for e in region.GeneratedEvents if e is not None and e.bEnabled]
    if len(events)!=1:
        return False
    event = events[0]
    entry = event._path_name()
    if not entry.startswith(_SEQ) or entry[len(_SEQ):] not in _TOUCH:
        return False
    if (not event.bRegistered or not event.bPlayerOnly or event.Originator!=region
            or event.bClientSideOnly or event.bAIOnly or event.bAllowDeadPawns
            or pc.Pawn not in event.TouchedList or pc.Pawn not in region.Touching
            or not region.Encompasses(pc.Pawn)):
        return False
    output = event.OutputLinks[0]
    if (output.bDisabled or output.bHasImpulse or len(output.Links)!=1
            or output.Links[0].LinkedOp!=gate or output.Links[0].InputLinkIdx!=0):
        return False
    condition = event.CustomEnableCondition
    if condition.Class.Name!="SequenceEventEnableByMission" or not condition.bIsObjectiveSpecific:
        return False
    index,suffix = _TOUCH[entry[len(_SEQ):]]
    mission,objective = condition.LinkedMission,condition.LinkedObjective
    name = "GD_Z1_BanditSlaughter.M_BanditSlaughter"+str(index)
    if mission._path_name()!=name or objective._path_name() not in (name+":"+suffix,name+"."+suffix):
        return False
    tracker = pc.WorldInfo.GRI.MissionTracker
    return (tracker.GetMissionStatus(mission)==1 and tracker.IsMissionObjectiveActive(objective)
            and not tracker.IsMissionObjectiveComplete(objective)
            and tracker.GetObjectiveCount(objective)==0)


def _idle(gate,count):
    if (not count or gate.ActivateCount!=count or gate.bAllActorsInVolumes or gate.bIsTrue
            or gate.bActive or gate.bIsActivated or len(gate.InputLinks)!=1):
        return False
    link = gate.InputLinks[0]
    return not (link.bHasImpulse or link.bDisabled or link.QueuedActivations)


def recheck(pc,sdk,ticket):
    """Game thread only. Re-run the predicate, never a success output or start switch."""
    try:
        if not _ready(pc,ticket):
            return False
        gate = sdk.find_object("SeqAct_IsInVolume",party_gate.BANDIT_GATE)
        region = sdk.find_object("TriggerVolume",_BASE+"TriggerVolume_1")
        if (not _matches(gate,ticket.gate) or not _matches(region,ticket.region)
                or region.WorldInfo!=pc.WorldInfo or region.bDeleteMe or not _idle(gate,ticket.count)
                or not _entry(pc,region,gate)):
            return False
        if not _ready(pc,ticket) or not _idle(gate,ticket.count):
            return False
        # The same input as Touched. BL2 must still run IsInVolume itself.
        gate.ForceActivateInput(0)
        return True
    except Exception:
        return False
