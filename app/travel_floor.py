"""Read the static, world-space BL2 navigation surface for the current level.

Used only when there is no suitable navigation actor. A navmesh can describe
walkable ground but cannot guarantee that a moving obstacle is absent.
"""
from math import dist, hypot, isfinite, sqrt
import struct

from deathtrap import PatchError


_VERTEX = struct.Struct("<3f")
# Steam 9218157 stores the three vertex indices, three neighbour indices and
# one poly data index packed as seven shorts (14 bytes, without tail padding).
_FACE = struct.Struct("<7H")
_SIZE = struct.Struct("<ff8xI")
_NONE = 0xffff
_IDENTITY = tuple(float(i % 5 == 0) for i in range(16))


def _require(ok):
    if not ok:
        raise PatchError("Superficie di navigazione non verificata.")


def _array(s, addr, minimum, limit):
    ptr, n, cap = s._unpack("III",addr)
    _require(0x10000 <= ptr and ptr % 4 == 0 and minimum <= n <= cap <= limit)
    return ptr,n


def _static(s, world, level):
    mesh = s._uint(world+0x3C4)
    seen = set()
    while mesh and len(seen) < 64:
        _require(mesh not in seen and s._object(s._uint(mesh+0x20)) == mesh
                 and s._class(mesh) == "GBXNavMesh" and s._uint(mesh+0xE0) == world
                 and not s._uint(mesh+0xB8) & 0x10)
        seen.add(mesh)
        if (s._uint(mesh+0x28) == level and not s._uint(mesh+0x1F4)
                and s._uint(mesh+0x188) == 4 and s._unpack("16f",mesh+0x230) == _IDENTITY):
            return mesh
        mesh = s._uint(mesh+0x2C8)
    return 0


def _snapshot(s, world, level):
    m = _static(s,world,level)
    if not m:
        return ()
    def layout():
        return (_array(s,m+0x1AC,3,_NONE), _array(s,m+0x1B8,2,_NONE),
                _array(s,m+0x1D0,1,16), s._read(m+0x18C,16))
    header = layout()
    (pv,nv),(pf,nf),(ps,ns),guid = header
    _require(any(guid))
    sizes = tuple(_SIZE.iter_unpack(s._read(ps,ns*_SIZE.size)))
    _require(sizes[0][2] == 0 and all(0 < r <= 512 and 0 < h <= 1024 and k < nf for r,h,k in sizes)
             and all(a[2] <= b[2] for a,b in zip(sizes,sizes[1:])))
    vertices = s._read(pv,nv*_VERTEX.size)
    faces = s._read(pf,nf*_FACE.size)
    _require(_static(s,world,level) == m and layout() == header)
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
    if not perimeter or max(sides) > 1600 or nz < radius*perimeter:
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


def _walkable(data, height, radius, inset):
    vertices, faces, sizes = data
    count = len(vertices)//_VERTEX.size
    last = len(faces)//_FACE.size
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
            vs = tuple(_VERTEX.unpack_from(vertices,k*_VERTEX.size) for k in face[:3])
            if not all(isfinite(x) and abs(x) < 1_000_000 for p in vs for x in p):
                continue
            clearance = radius+4+margin
            ground = _ground(*vs,clearance)
            if ground and _connected(faces,i,face,count):
                yield ground,vs,clearance


def _candidates(data, height, radius, inset=False):
    for (x,y,z),_,_ in _walkable(data,height,radius,inset):
        yield (x,y,z+height+15)


def offer_points(data, height, radius, goal):
    """Extra landings on faces whose incenter is too close to the quest giver."""
    _require(35 <= height <= 140 and 20 <= radius <= 70)
    minimum = 3*radius
    for (x,y,z),vs,clearance in _walkable(data,height,radius,inset=True):
        gx,gy = x-goal[0],y-goal[1]
        gap = hypot(gx,gy)
        if not gap < minimum:
            continue
        # Shrink about the incenter so every point keeps the required distance
        # from all three edges, with a small buffer for float32 coordinates.
        a,b,_ = vs
        ux,uy = b[0]-a[0],b[1]-a[1]
        inradius = (ux*(y-a[1])-uy*(x-a[0]))/hypot(ux,uy)
        limit = 1-(clearance+.125)/inradius
        if limit <= 0:
            continue
        for vx,vy,vz in vs:
            dx,dy = vx-x,vy-y
            dot = gx*dx+gy*dy
            if dot < 0:
                continue
            # Intersect the outward segment with the desired XY distance.
            # The same fraction along Z follows the slope of this exact face.
            length2 = dx*dx+dy*dy
            for target in (minimum+.125,180.):
                step = min(limit,(sqrt(dot*dot+length2*(target*target-gap*gap))-dot)/length2)
                if hypot(gx+step*dx,gy+step*dy) >= minimum:
                    yield x+step*dx,y+step*dy,z+step*(vz-z)+height+15
                if step == limit or minimum+.125 >= 180:
                    break


def arrivals(s, world, level, height, radius, targets, *, inset=False):
    """Return one nearby candidate per (marker, max distance), or an empty tuple."""
    result = [()] * len(targets)
    _require(35 <= height <= 140 and 20 <= radius <= 70)
    data = _snapshot(s,world,level)
    if not data:
        return result
    best = [float("inf")] * len(targets)
    for landing in _candidates(data,height,radius,inset):
        for i,(goal,limit) in enumerate(targets):
            dz = abs(landing[2]-goal[2])
            if dz > 300 or abs(landing[0]-goal[0]) > limit:
                continue
            # Keep away from the NPC or interactive device at the marker.
            gap = hypot(landing[0]-goal[0],landing[1]-goal[1])
            length = dist(goal,landing)
            cost = length + dz
            if gap >= 3*radius and length <= min(limit,1600) and cost < best[i]:
                result[i],best[i] = landing,cost
    return result
