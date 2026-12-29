"""Read the static, world-space BL2 navigation surface for the current level.

Used only when there is no suitable navigation actor. A navmesh can describe
walkable ground but cannot guarantee that a moving obstacle is absent.
"""
from math import dist, hypot, isfinite
import struct

from deathtrap import PatchError


_VERTEX = struct.Struct("<3f")
# Steam 9218157 stores the three vertex indices, three neighbour indices and
# one poly data index packed as seven shorts (14 bytes, without tail padding).
_FACE = struct.Struct("<7H")
_SIZE = struct.Struct("<ff8xI")
_NONE = 0xffff
_MAX_EDGE = 1600
_MAX_RANGE = 1600
_IDENTITY = tuple(float(i % 5 == 0) for i in range(16))


def _require(ok):
    if not ok:
        raise PatchError("Superficie di navigazione non verificata.")


def _array(s, addr, minimum, limit):
    ptr, n, cap = s._unpack("III",addr)
    _require(0x10000 <= ptr and ptr % 4 == 0 and minimum <= n <= cap <= limit)
    return ptr,n


def _static(s, world, level):
    """BL2 can split one level into multiple meshes with local 16-bit indices."""
    mesh = s._uint(world+0x3C4)
    seen = set()
    result = []
    while mesh:
        _require(mesh not in seen and len(seen) < 64)
        slot = s._uint(mesh+0x20)
        _require(s._object(slot) == mesh
                 and s._class(mesh) == "GBXNavMesh" and s._uint(mesh+0xE0) == world
                 and not s._uint(mesh+0xB8) & 0x10)
        seen.add(mesh)
        if (s._uint(mesh+0x28) == level and not s._uint(mesh+0x1F4)
                and s._uint(mesh+0x188) == 4 and s._unpack("16f",mesh+0x230) == _IDENTITY):
            result.append((mesh,slot))
        mesh = s._uint(mesh+0x2C8)
    return tuple(result)


def _layout(s, m):
    return (_array(s,m+0x1AC,3,_NONE), _array(s,m+0x1B8,2,_NONE),
            _array(s,m+0x1D0,1,16), s._read(m+0x18C,16))


def _snapshot(s, m, header):
    (pv,nv),(pf,nf),(ps,ns),guid = header
    _require(any(guid))
    sizes = tuple(_SIZE.iter_unpack(s._read(ps,ns*_SIZE.size)))
    _require(sizes[0][2] == 0 and all(0 < r <= 512 and 0 < h <= 1024 and k < nf for r,h,k in sizes)
             and all(a[2] <= b[2] for a,b in zip(sizes,sizes[1:])))
    vertices = s._read(pv,nv*_VERTEX.size)
    faces = s._read(pf,nf*_FACE.size)
    _require(_layout(s,m) == header)
    return vertices,faces,sizes


def _ground(a,b,c,radius):
    # The incenter maximizes the distance from the three edges in the XY plane.
    ux,uy,uz = (b[i]-a[i] for i in range(3))
    vx,vy,vz = (c[i]-a[i] for i in range(3))
    nz = ux*vy-uy*vx
    if nz <= 0 or hypot(uy*vz-uz*vy,uz*vx-ux*vz) > nz*.5:
        return ()
    sides = hypot(ux-vx,uy-vy),hypot(vx,vy),hypot(ux,uy)
    perimeter = sum(sides)
    if not perimeter or max(sides) > _MAX_EDGE or nz < radius*perimeter:
        return ()
    return tuple((x*sides[0]+y*sides[1]+z*sides[2])/perimeter for x,y,z in zip(a,b,c))


def _connected(faces, i, face, count):
    for other in face[3:6]:
        if other != _NONE and other != i and other < len(faces)//_FACE.size:
            neighbor = _FACE.unpack_from(faces,other*_FACE.size)
            if (i in neighbor[3:6] and neighbor[6] == _NONE
                    and max(neighbor[:3]) < count and len(set(neighbor[:3])) == 3
                    and len(set(neighbor[:3]).intersection(face[:3])) == 2):
                return True
    return False


def _candidates(data, height, radius, inset=False, targets=()):
    vertices, faces, sizes = data
    count = len(vertices)//_VERTEX.size
    last = len(faces)//_FACE.size
    # A usable triangle's first vertex is at most one edge beyond the search
    # radius. Skip distant cells before doing geometry on a 65,535-face mesh.
    near = None
    if targets and last > 1024:
        cell = _MAX_EDGE + _MAX_RANGE + 1
        cells = {(x//cell+dx,y//cell+dy) for (x,y,_),_limit in targets
                 for dx in (-1,0,1) for dy in (-1,0,1)}
        near = bytes((x//cell,y//cell) in cells for x,y,_ in _VERTEX.iter_unpack(vertices))
    for j,(r,h,first) in enumerate(sizes):
        # A smaller agent layer is usable only inside a broad face, with
        # additional clearance on all three sides and enough headroom.
        margin = max(0.,radius-r)
        if (margin and (not inset or r < radius/2 or h < 2*height+40)) or h < 2*height+15:
            continue
        end = sizes[j+1][2] if j+1 < len(sizes) else last
        for i in range(first,end):
            face = _FACE.unpack_from(faces,i*_FACE.size)
            # Special movement, obstacles and cross-level links have metadata.
            if face[6] != _NONE or max(face[:3]) >= count:
                continue
            if near is not None and not near[face[0]]:
                continue
            vs = tuple(_VERTEX.unpack_from(vertices,k*_VERTEX.size) for k in face[:3])
            if not all(isfinite(x) and abs(x) < 1_000_000 for p in vs for x in p):
                continue
            ground = _ground(*vs,radius+4+margin)
            if ground and _connected(faces,i,face,count):
                yield (ground[0],ground[1],ground[2]+height+15)


def _landings(s, world, level, height, radius, targets, inset):
    """Always exhaust this iterator to recheck the complete mesh snapshot."""
    _require(35 <= height <= 140 and 20 <= radius <= 70)
    meshes = _static(s,world,level)
    headers = [_layout(s,m) for m,_ in meshes]
    for (m,_),header in zip(meshes,headers):
        data = _snapshot(s,m,header)
        yield from _candidates(data,height,radius,inset,targets)
    # Streaming can replace an earlier mesh while a later part is scanned.
    _require(_static(s,world,level) == meshes and [_layout(s,m) for m,_ in meshes] == headers)


def arrivals(s, world, level, height, radius, targets, *, inset=False):
    """Return one nearby candidate per (marker, max distance), or an empty tuple."""
    result = [()] * len(targets)
    best = [float("inf")] * len(targets)
    for landing in _landings(s,world,level,height,radius,targets,inset):
        for i,(goal,limit) in enumerate(targets):
            dz = abs(landing[2]-goal[2])
            if dz > 300 or abs(landing[0]-goal[0]) > limit:
                continue
            # Keep away from the NPC or interactive device at the marker.
            gap = hypot(landing[0]-goal[0],landing[1]-goal[1])
            length = dist(goal,landing)
            cost = length + dz
            if (gap >= 3*radius and length <= min(limit,_MAX_RANGE)
                    and (cost,landing) < (best[i],result[i])):
                result[i],best[i] = landing,cost
    return result


def _entry(center, extent, start, goal):
    """First crossing of the XY bounds on the segment, excluding tangents."""
    near, far = 0., 1.
    for axis in (0,1):
        offset = center[axis]-start[axis]
        delta = goal[axis]-start[axis]
        if not delta:
            if abs(offset) >= extent[axis]:
                return None
            continue
        a,b = (offset-extent[axis])/delta, (offset+extent[axis])/delta
        near, far = max(near,min(a,b)), min(far,max(a,b))
    if 0 < near < far:
        return tuple(x+near*(y-x) for x,y in zip(start,goal))


_WALK = 650.


def approaches(s, world, level, height, radius, targets):
    """Find a walking start for each (center, half extents, player, goal).

    The goal may be inside the trigger or beyond it. Check the near boundary
    because the volume's pivot can be on the other side of a building.
    This tests static ground and bounding boxes only, never activates events.
    """
    _require(len(targets) <= 32 and 35 <= height <= 140 and 20 <= radius <= 70)
    result = [()] * len(targets)
    routes = []
    for i,(center,extent,origin,goal) in enumerate(targets):
        if (not all(len(v)==3 and all(isfinite(x) and abs(x)<1_000_000 for x in v)
                    for v in (center,extent,origin,goal))
                or not all(0 < x <= 8192 for x in extent) or extent[2]>4096):
            continue
        entry = _entry(center,extent,origin,goal)
        if not entry:
            continue
        dx,dy = entry[0]-origin[0],entry[1]-origin[1]
        length = hypot(dx,dy)
        if length > radius+30:
            routes.append((i,entry,dx/length,dy/length,length))
    if not routes:
        return result
    nearby = [(route[1],_WALK) for route in routes]
    best = [float("inf")] * len(targets)
    for landing in _landings(s,world,level,height,radius,nearby,True):
        x,y,z = landing
        for i,entry,ux,uy,length in routes:
            dx,dy = entry[0]-x,entry[1]-y
            if abs(dx)>_WALK or abs(dy)>_WALK:
                continue
            back = dx*ux+dy*uy
            side = abs(dx*uy-dy*ux)
            dz = abs(z-entry[2])
            center,extent,_,goal = targets[i]
            # Before the first crossing, ahead of the player, with room for
            # the full collision cylinder to settle without touching the event.
            if (not radius+30 <= back < length or side>min(back,300) or dz>300
                    or abs(z-center[2])+height>extent[2]
                    or max(abs(x-center[0])-extent[0],abs(y-center[1])-extent[1]) < radius+30):
                continue
            # A lateral offset near a corner can turn a crossing into a miss.
            walk = hypot(dx,dy)
            if walk>_WALK:
                continue
            crossing = _entry(center,extent,landing,goal)
            if not crossing or dist(landing,crossing)>_WALK:
                continue
            cost = walk+side+dz
            if (cost,landing) < (best[i],result[i]):
                result[i],best[i] = landing,cost
    return result


def _touches(start, end, center, expanded):
    """Intersect the full segment with a volume expanded by the player's cylinder."""
    near,far = 0.,1.
    for a,b,c,half in zip(start,end,center,expanded):
        delta = b-a
        if not delta:
            if abs(a-c)>half:
                return False
            continue
        left,right = (c-half-a)/delta,(c+half-a)/delta
        near,far = max(near,min(left,right)),min(far,max(left,right))
        if near>far:
            return False
    return True  # Starting inside or touching the boundary also counts.


def _dialog_route(center,extent,origin,goal,barriers,height,radius):
    def valid(v):
        return (isinstance(v,tuple) and len(v)==3
                and all(type(x) in (int,float) and isfinite(x) and abs(x)<1_000_000 for x in v))

    if (not valid(origin) or not valid(goal) or not isinstance(barriers,(tuple,list))
            or not 1<=len(barriers)<=64 or (center,extent) not in barriers):
        return
    expanded = []
    for bounds in barriers:
        if not isinstance(bounds,tuple) or len(bounds)!=2:
            return
        pivot,half = bounds
        if (not valid(pivot) or not valid(half) or not all(0<x<=8192 for x in half)
                or half[2]>4096):
            return
        expanded.append((pivot,(half[0]+radius,half[1]+radius,half[2]+height),bounds==(center,extent)))
    entry = _entry(center,extent,origin,goal)
    if not entry or abs(entry[2]-center[2])>extent[2]:
        return
    length = dist(entry[:2],origin[:2])
    if length<=radius+30:
        return
    # A distant walking step is only useful for an event *on the way*,
    # never for a marker deep inside a large volume.
    distant = dist(entry,goal)>_MAX_RANGE and any(abs(goal[i]-center[i])>extent[i] for i in (0,1))
    faces = tuple(i for i in (0,1) if abs(abs(entry[i]-center[i])-extent[i])<1e-6)
    return entry,faces,length,distant,expanded


def guest_approaches(s,world,level,height,radius,targets):
    """Pick a pre-event walking start, using one verified mesh scan for the whole sector."""
    _require(len(targets)<=32 and 35<=height<=140 and 20<=radius<=70)
    result = [()] * len(targets)
    routes,nearby = [],[]
    for i,(center,extent,origin,goal,barriers) in enumerate(targets):
        route = _dialog_route(center,extent,origin,goal,barriers,height,radius)
        if route:
            entry,faces,length,distant,expanded = route
            routes.append((i,entry,faces,length,distant,expanded))
            nearby.append((entry,_WALK) if distant else (goal,_MAX_RANGE))
    if not routes:
        return result
    best = [float("inf")] * len(targets)
    for landing in _landings(s,world,level,height,radius,nearby,True):
        x,y,z = landing
        if not (abs(x)<1_000_000 and abs(y)<1_000_000 and abs(z)<1_000_000):
            continue
        for i,entry,faces,length,distant,expanded in routes:
            center,extent,origin,goal,_ = targets[i]
            if abs(z-center[2])+height>extent[2]:
                continue
            if distant:
                # Retain the stricter alignment of approaches for a marker
                # beyond the event, where there is no nearby diamond to aim at.
                dx,dy = entry[0]-x,entry[1]-y
                if abs(dx)>_WALK or abs(dy)>_WALK:
                    continue
                ux,uy = (entry[0]-origin[0])/length,(entry[1]-origin[1])/length
                back,side = dx*ux+dy*uy,abs(dx*uy-dy*ux)
                walk,dz = hypot(dx,dy),abs(z-entry[2])
                if not radius+30<=back<length or side>min(back,300) or walk>_WALK or dz>300:
                    continue
                cost = walk+side+dz
            else:
                dz = abs(z-goal[2])
                if dz>300 or abs(x-goal[0])>_MAX_RANGE:
                    continue
                gap = dist(landing,goal)
                if gap>_MAX_RANGE:
                    continue
                cost = gap+dz
            # A wide trigger admits several valid paths to the same face.
            # Use the player's side, then measure the actual walk to the event.
            if (dist(origin,landing)<=350 or dist(origin,goal)<=dist(landing,goal)
                    or not any((entry[k]-center[k])*(landing[k]-center[k])>0
                               and extent[k]+radius+30<=abs(landing[k]-center[k])<abs(origin[k]-center[k])
                               for k in faces)):
                continue
            crossing = _entry(center,extent,landing,goal)
            if (not crossing or dist(landing,crossing)>_WALK
                    or abs(crossing[2]-center[2])+height>extent[2]):
                continue
            if (cost,landing)>=(best[i],result[i]):
                continue
            if any(_touches(origin,landing,c,e) or (not primary and _touches(landing,crossing,c,e))
                   for c,e,primary in expanded):
                continue
            result[i],best[i] = landing,cost
    return result
