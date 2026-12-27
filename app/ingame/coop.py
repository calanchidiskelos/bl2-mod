"""Game-thread roster checks shared by the host's team effects."""
import party_size


def valid_size(pc,count):
    if type(count) is not int or count not in (5,6):
        return type(count) is int and 2<=count<=4
    world = pc.WorldInfo
    return party_size.valid_host_size(pc._get_address(),world._get_address(),
                                      world.GRI._get_address(),count)


def _matches(obj,address):
    return obj is not None and obj._get_address()==address


def respawning(owner,pawn):
    """Use the actual character state, not the camera flag left over after a revive."""
    pri = owner.PlayerReplicationInfo
    return (pri.InjuredState or pri.InjuredDeadState or getattr(owner,"bIsInHolding",False)
            or getattr(pawn,"bAwaitingInjuredRespawn",False)
            or getattr(pawn,"bAwaitingRespawn",False) or getattr(pawn,"bIsAwaitingRespawn",False)
            or getattr(pawn,"bBeingRevived",False) or getattr(pawn,"InjuredDeadState",0))


def guest_pawn(pc,identity):
    """Resolve a live teammate by (PRI, controller, pawn) on a verified host."""
    pri = next((p for p in pc.WorldInfo.GRI.PRIArray if _matches(p,identity[0])),None)
    return member_pawn(pc,identity,pri)


def member_pawn(pc,identity,pri):
    """Validate a member from the current synchronous roster pass only."""
    player,owner,actor = identity
    world = pc.WorldInfo
    if (not _matches(pri,player) or pri==pc.PlayerReplicationInfo or pri.Class.Name!="WillowPlayerReplicationInfo"
            or pri.WorldInfo!=world or pri.bDeleteMe or pri.bIsSpectator or pri.bOnlySpectator
            or pri.bBot or pri.bIsInactive or pri.bFromPreviousLevel):
        return None
    controller = pri.Owner
    if (not _matches(controller,owner) or controller==pc or controller.bDeleteMe
            or controller.Class.Name!="WillowPlayerController" or controller.WorldInfo!=world
            or controller.PlayerReplicationInfo!=pri):
        return None
    pawn = controller.Pawn
    if (not _matches(pawn,actor) or pawn==pc.Pawn or pawn.bDeleteMe or pawn.WorldInfo!=world
            or pawn.Class.Name!="WillowPlayerPawn" or pawn.PlayerReplicationInfo!=pri
            or pawn.Controller!=controller or pawn.InjuredState or not pawn.GetHealth()>0):
        return None
    return pawn
