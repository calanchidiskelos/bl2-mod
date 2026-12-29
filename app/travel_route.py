"""Read-only checks for mission touches a jump would cross in a loaded sector."""
from dataclasses import replace
from hashlib import sha256
from math import dist
import struct

from deathtrap import PatchError
import bl2_objects
import party_gate
import solo_bl2 as live
import travel_floor
import travel_stations as stations


_ERRORS = live._ERRORS + (LookupError, TypeError, RuntimeError)
_STALE = "La missione o la zona è cambiata. Aggiorna le destinazioni."
_STEP = "Passaggio di missione"
_WARN = "Verifica il percorso"
_VOLUMES = {"TriggerVolume","WillowTrigger","Trigger","WillowWaypoint"}


def _is(s,ref,kind):
    return ref and s._object(s._uint(ref+0x20))==ref and s._class(ref)==kind


def journal_state(s,tracker,mission):
    """Keep turn-in (3) distinct from an active stage (1), even with a stale stage pointer."""
    header = s._unpack("III",tracker+0x194)
    ptr,n,cap = header
    if not ptr or not 1<=n<=cap<=8192:
        raise PatchError(_STALE)
    matches = [(status,stage) for ref,status,stage in struct.iter_unpack(
        "<IB15xI16x",s._read(ptr,n*40)) if ref==mission]
    if len(matches)!=1 or s._unpack("III",tracker+0x194)!=header:
        raise PatchError(_STALE)
    status,stage = matches[0]
    if status==3:
        return status,0
    if (status!=1 or not _is(s,stage,"MissionObjectiveSetDefinition")
            or s._uint(stage+0x28)!=mission):
        raise PatchError(_STALE)
    return status,stage


def current_stage(s,tracker,mission):
    status,stage = journal_state(s,tracker,mission)
    if status!=1:
        raise PatchError(_STALE)
    return stage


def _outputs(s,op):
    # Follow Touched / Out only. Never inspect the Untouched or failure branch.
    first,n,cap = s._unpack("III",op+0x58)
    if not n:
        return
    if not first or not n<=cap<=32:
        raise PatchError(_STALE)
    if s._uint(first+24)&2:
        return
    ptr,n,cap = s._unpack("III",first)
    if not n:
        return
    if not ptr or not n<=cap<=32:
        raise PatchError(_STALE)
    outer = s._uint(op+0x28)
    for i in range(n):
        target,port = s._unpack("II",ptr+i*8)
        if (outer and target and port==0 and s._uint(target+0x28)==outer
                and s._object(s._uint(target+0x20))==target):
            yield target


def _effect(s,event,mission,objective,conditional,uncertain):
    """2 for a linked mission action, 1 for a matching dialog alone, 0 otherwise."""
    todo = [(event,0)]
    seen = set()
    dialog = False
    while todo and len(seen)<16:
        op,depth = todo.pop()
        if op in seen:
            continue
        seen.add(op)
        try:
            actions = tuple(_outputs(s,op))
        except _ERRORS:
            if conditional:
                uncertain.add(objective)
            continue
        for action in actions:
            kind = s._class(action)
            if kind=="SeqAct_ApplyBehavior":
                for effect in stations._pointers(s,action+0xA4,32):
                    if (_is(s,effect,"Behavior_UpdateMissionObjective")
                            and s._uint(effect+0x4C)==objective):
                        return 2
                    if (conditional and _is(s,effect,"Behavior_MissionCustomEvent")
                            and s._uint(effect+0x4C)==mission):
                        return 2
            elif conditional:
                if kind=="WillowSeqAct_MissionCustomEvent" and s._uint(action+0xA4)==mission:
                    return 2
                if op==event and kind in ("SeqAct_IsInVolume","SeqAct_AllPlayersInVolume"):
                    gate = party_gate._GATES.get(bl2_objects.path(s,action))
                    if gate and gate[0]==kind and gate[3]==bl2_objects.path(s,s._uint(event+0x98)):
                        return 2
                if kind in ("GearboxSeqAct_TriggerDialog","SeqAct_Delay"):
                    dialog |= kind=="GearboxSeqAct_TriggerDialog"
                    if depth<2:
                        todo.append((action,depth+1))
    return int(dialog)


def _pending(s,region,event,mission,stage,objectives,uncertain):
    if (not _is(s,event,"SeqEvent_Touch") or s._uint(event+0x98)!=region
            or s._uint(event+0xB0)&31!=11 or s._uint(event+0xA4)
            or s._uint(event+0xE8)&4):
        return
    condition = s._uint(event+0xC0)
    if condition:
        if (not _is(s,condition,"SequenceEventEnableByMission")
                or s._uint(condition+0x40)!=mission or not s._uint(condition+0x44)&2
                or not s._uint(condition+0x48)&1 or not s._uint(condition+0x50)&2):
            return
        allowed = s._uint(condition+0x4C)
        if allowed not in objectives:
            return
        try:
            ptr,n,cap = s._unpack("III",condition+0x54)
            if n>cap or cap>512 or (n and not ptr):
                raise PatchError(_STALE)
            if n and stage and stage not in s._unpack(f"{n}I",ptr):
                return
        except _ERRORS:
            uncertain.add(allowed)
            return
        objectives = (allowed,)
    for objective in objectives:
        try:
            rank = _effect(s,event,mission,objective,bool(condition),uncertain)
        except _ERRORS:
            # A damaged link is evidence only for a specifically bound objective.
            if condition:
                uncertain.add(objective)
            continue
        if rank:
            yield objective,rank


def _bounds(s,region):
    shape = s._uint(region+0x158)
    if not shape or s._uint(shape+0x28)!=region:
        return
    if _is(s,shape,"BrushComponent"):
        center = stations._position(s,shape)
        extent = s._unpack("fff",shape+0x6C)
    elif _is(s,shape,"CylinderComponent"):
        center = stations._position(s,region)
        height,radius = s._unpack("ff",shape+0x210)
        extent = radius,radius,height
    else:
        return
    if center and all(0<x<=8192 for x in extent) and extent[2]<=4096:
        return center,extent


def _sectors(s,world,level,path):
    root = path.partition(".")[0].removesuffix("_P")+"_"
    for sector in stations._levels(s,world,level):
        try:
            name = s._path(sector)
            if sector==level or (_is(s,sector,"Level") and name.startswith(root)
                                 and name.endswith(".TheWorld.PersistentLevel")):
                yield sector
        except _ERRORS:
            continue


def _crossings(s,world,sectors,triggers,mission,stage,objectives,uncertain):
    for sector,region in dict.fromkeys(triggers):
        try:
            if (sector not in sectors or s._class(region) not in _VOLUMES
                    or not stations._actor(s,region,world,{sector})):
                continue
            for event in stations._pointers(s,region+0x16C,32):
                for objective,rank in _pending(s,region,event,mission,stage,objectives,uncertain):
                    try:
                        bounds = _bounds(s,region)
                    except _ERRORS:
                        bounds = None
                    if bounds:
                        yield objective,region,event,rank,bounds
                    else:
                        uncertain.add(objective)
        except _ERRORS:
            continue


def _approaches(s,world,level,sectors,targets,size,pawn,*,guest=False):
    best = [() for _ in targets]
    if not targets:
        return best
    height,radius = size(s,pawn)
    search = travel_floor.guest_approaches if guest else travel_floor.approaches
    for sector in sorted(sectors,key=lambda v:(v!=level,v))[:32]:
        try:
            landings = search(s,world,sector,height,radius,targets)
            for idx,landing in enumerate(landings):
                if landing:
                    entry = travel_floor._entry(*targets[idx][:4])
                    if entry and (not best[idx] or dist(landing,entry)<dist(best[idx],entry)):
                        best[idx] = landing
        except _ERRORS:
            continue
    return best


def review(s,identity,origin,points,triggers,size,*,alternates=False,guest=False):
    """Keep the original diamond for T. Only a confirmed jump can use an approach."""
    (_,level,_,path),_,pawn,world,gri = identity
    candidates = {p.objective for p in points if p.allowed and p.category=="objective"
                  and p.objective and not p.station_actor and p.kind!="Passaggio di Tannis"}
    probes = {p.objective for p in points if p.probe}
    # A transition diamond may have no objective reference and sit hundreds
    # of units away from the actual terminal. Keep its own pedestrian exit.
    transitions = {p.key for p in points if alternates and p.allowed and not p.notice
                   and p.station_actor and p.station_position and p.kind!="Passaggio di Tannis"}
    if not triggers:
        if alternates:
            return tuple(replace(p,alternate=True) if p.allowed and not p.notice
                         and p.kind!="Passaggio di Tannis" and (not p.station_actor or p.key in transitions)
                         else p for p in points)
        return points
    # The ordinary map rows have neither a waypoint objective nor the
    # station_actor carried by a transition diamond. They still need the
    # whole stage's barriers before a guest can try a lateral landing.
    local,turnins = set(),set()
    if alternates and len(triggers)<1024:
        for p in points:
            if (not p.allowed or not p.landing or p.notice or p.probe or p.station_actor
                    or p.objective or p.kind=="Passaggio di Tannis"):
                continue
            if p.category in ("fast","exit","ride","echo","side","hidden") and not p.turnin_actor:
                local.add(p.key)
            elif p.category=="objective" and p.turnin_actor and p.kind=="Consegna":
                turnins.add(p.key)
    if not (candidates or probes or transitions or local or turnins):
        return points
    try:
        tracker = s._uint(gri+0x354)
        if not _is(s,tracker,"MissionTracker"):
            raise PatchError(_STALE)
        mission = s._uint(tracker+0x1DC)
        if type(mission) is not int or (mission and not _is(s,mission,"MissionDefinition")):
            raise PatchError(_STALE)
    except _ERRORS:
        return tuple(replace(p,probe=False) if p.probe else p for p in points)
    try:
        status,stage = journal_state(s,tracker,mission) if mission else (0,0)
        if not stage:
            # As in the local return route, only a verified empty tracker
            # or a confirmed turn-in has no pending active stage. Never
            # treat an unreadable journal as either condition.
            eligible = local | turnins if status==3 else local
            return tuple(replace(p,probe=False) if p.probe else
                         replace(p,alternate=True) if p.key in eligible else p for p in points)
        active = set(stations._pointers(s,stage+0x3C,512))
    except _ERRORS:
        stage,active = None,set()
    candidates.intersection_update(active)
    # Check the whole active stage once, without changing how a
    # normal objective's approach is selected or scanning the triggers twice.
    guarded = set()
    if (transitions or local or guest and (candidates or probes)) and len(triggers)<1024 and 0<len(active)<=32:
        try:
            if (active<=set(stations._pointers(s,mission+0xE0,512))
                    and all(_is(s,obj,"MissionObjectiveDefinition") for obj in active)):
                guarded = active
        except _ERRORS:
            pass
    if not (candidates or probes or guarded):
        return points
    sectors = set(_sectors(s,world,level,path))
    uncertain = set()
    events = tuple(_crossings(s,world,sectors,triggers,mission,stage,candidates|probes|guarded,uncertain))
    stage_bounds = ()
    if guarded and not uncertain.intersection(guarded):
        bounds = tuple(sorted({bounds for ref,_,_,_,bounds in events if ref in guarded}))
        if len(bounds)<=64:
            stage_bounds = bounds
            eligible = transitions | local
            points = tuple(replace(p,alternate=True,barriers=bounds) if p.key in eligible else p
                           for p in points)
    if alternates and len(triggers)<1024:
        # An ordinary landing may later be occupied. A sideways alternative
        # must respect the same mission events as the original objective.
        guard = {obj:tuple(sorted({bounds for ref,_,_,_,bounds in events if ref==obj}))
                 for obj in candidates-uncertain}
        points = tuple(replace(p,alternate=True,barriers=guard[p.objective])
                       if p.allowed and not p.notice and not p.station_actor
                       and p.objective in guard and len(guard[p.objective])<=64
                       and p.kind!="Passaggio di Tannis" else p for p in points)
    if probes:
        # There is no landing yet. Preserve all relevant bounds, even for a
        # dialogue alone or a volume off the line to the marker itself. Only
        # the game thread can check the line to the proposed live landing.
        barriers = {obj:tuple(sorted({bounds for ref,_,_,_,bounds in events if ref==obj}))
                    for obj in probes}
        uncertain.update(obj for obj in probes-active if barriers[obj])
        points = tuple(replace(p,probe=False) if p.objective in uncertain else
                       replace(p,barriers=barriers[p.objective]) if p.probe else p
                       for p in points)
    changes,targets = {},[]
    for i,p in enumerate(points):
        direct = p.allowed and p.objective in candidates
        probing = guest and p.probe and p.objective in active
        if (not (direct or probing) or p.notice or p.station_actor or p.turnin_actor
                or p.kind=="Passaggio di Tannis"):
            continue
        hits = {}
        for objective,region,event,rank,(center,extent) in events:
            if objective!=p.objective:
                continue
            end = p.landing if direct else p.position
            target = center,extent,origin,end
            entry = travel_floor._entry(*target)
            if entry and abs(entry[2]-center[2])<=extent[2] and dist(entry,end)>400:
                hits[region,event] = rank,target
        if not hits:
            continue
        key = sha256(repr((p.key,mission,stage,sorted(hits))).encode()).hexdigest()
        idx = None
        if guest and stage_bounds and len(sectors)<=32:
            # Stop before the first crossing, including a dialogue-only trigger.
            # A step is useful only if the walk from there to the actual marker
            # crosses that same event. Keep all active stage volumes as barriers.
            _,target = min(hits.values(),key=lambda v:dist(origin,travel_floor._entry(*v[1])))
            idx = len(targets)
            targets.append((*target[:3],p.position,stage_bounds))
        elif not guest and len(hits)==1:
            rank,target = next(iter(hits.values()))
            if rank==2:
                idx = len(targets)
                targets.append(target)
        changes[i] = key,idx
    if not changes:
        return points
    landings = _approaches(s,world,level,sectors,targets,size,pawn,guest=guest)
    if (s._uint(gri+0x354)!=tracker or s._uint(tracker+0x1DC)!=mission
            or current_stage(s,tracker,mission)!=stage
            or set(_sectors(s,world,level,path))!=sectors):
        raise PatchError(_STALE)
    if guest and targets:
        # A touch or dialog can be consumed while we read the navigation surface.
        # Re-read mission links, never advance an objective from the worker.
        pending = set()
        if (active!=set(stations._pointers(s,stage+0x3C,512))
                or events!=tuple(_crossings(s,world,sectors,triggers,mission,stage,
                                            candidates|probes|guarded,pending))
                or pending!=uncertain):
            raise PatchError(_STALE)
    result = list(points)
    for i,(key,idx) in changes.items():
        landing = landings[idx] if idx is not None else ()
        if guest and landing and dist(origin,landing)>350:
            result[i] = replace(points[i],key=key+"-walk",step=True,probe=False,allowed=True,
                landing=landing,alternate=False,barriers=stage_bounds,distance=round(dist(origin,landing)),
                reason="Prosegui a piedi verso il rombo per attivare il passaggio di missione.")
        elif landing and dist(origin,landing)>350:
            result[i] = replace(points[i],key=key+"-step",notice=_STEP,landing=landing,
                distance=round(dist(origin,landing)),
                reason="Da questa tappa prosegui a piedi verso il rombo. Attendi il dialogo o il nuovo obiettivo.")
        else:
            result[i] = replace(points[i],key=key+"-warn",notice=_WARN,probe=False,
                reason="Potresti superare un evento senza attivarlo. Annulla per proseguire a piedi.")
    return tuple(result)
