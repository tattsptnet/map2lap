"""Intersections between collision geometry and the car-height space above both lanes."""
import numpy as np

from track import aicorridor


def blocker(name):
    """Collision objects which can enter the car body, including kerbs, walls, tunnel roofs and deck sides. Pure."""
    return name.startswith("1") and "_ground_" not in name


def marker(name):
    """Pavement surface or verge/line defining an edge in the exported geometry. Pure."""
    return name.startswith(("nocol_road_paint_", "nocol_road_edge_", "1WALL_deck_con", "1KERB_walkcol_", *aicorridor.BUILT))


def _buckets(lo, hi, cell=12.):
    """Horizontal grid cells touched by each closed XYZ box, including long diagonals. Pure."""
    first = np.floor(lo[:, [0, 2]] / cell).astype(int)
    last = np.floor(hi[:, [0, 2]] / cell).astype(int)
    size = last - first + 1
    count = size.prod(axis=1)
    ids = np.repeat(np.arange(len(lo)), count)
    offset = np.arange(len(ids)) - np.repeat(count.cumsum() - count, count)
    ij = first[ids] + np.column_stack(divmod(offset, size[ids, 1]))
    order = np.lexsort((ij[:, 1], ij[:, 0]))
    ij = ij[order]
    groups = np.r_[0, np.flatnonzero((np.diff(ij, axis=0) != 0).any(axis=1)) + 1, len(ids)]
    return {tuple(ij[a]): ids[order[a:b]] for a, b in zip(groups, groups[1:]) if b > a}


def painted_limits(path, side, lo, hi, terrain, paint, search):
    """Refine the two terrain road edges or recover a missing mapped width from the built pavement raster. Pure given paint."""
    if paint is None or not terrain.any():
        return lo, hi
    # A quarter-metre sample resolves the 12.5-cm ground texture pixels. Use the
    # middle of the first on/off bracket on each side of the connected centre.
    distances = np.arange(0., max(search, np.max(np.abs([lo, hi]))) + .25, .25)
    rows = np.flatnonzero(terrain)
    offsets = np.r_[-distances[:0:-1], distances]
    xy = path[rows, None, :] + side[rows, None, :]*offsets[None, :, None]
    # Keep each sampler call local: it loads only the tiles touched by the current stations.
    pixels = np.concatenate([paint(chunk.reshape(-1, 2)) for chunk in np.array_split(xy, (len(rows)+127)//128)])
    pixels = pixels.reshape(len(rows), len(offsets))
    mid = len(distances)-1
    bounds = np.column_stack([-lo, hi])
    known = hi[rows] > lo[rows]
    for j, sign in enumerate((-1, 1)):
        strip = pixels[:, mid+sign*np.arange(mid+1)]
        outside = (strip != 1)
        first = outside.argmax(axis=1)
        edge = (first-.5)*.25
        # A missing archive or pavement continuing past the probe supplies no edge.
        seen = (strip[:, 0] == 1) & outside.any(axis=1) & (strip[np.arange(len(rows)), first] == 0)
        use = rows[seen]
        bounds[use, j] = np.where(known[seen], np.minimum(bounds[use, j], edge[seen]), edge[seen])
    bounds[~(bounds > 0).all(axis=1)] = 0.
    return -bounds[:, 0], bounds[:, 1]


def cap_ground_limits(lo, hi, mapped_lo, mapped_hi, terrain):
    """Keep side-road markings from widening a checked ground carriageway."""
    known = terrain & (mapped_lo < 0.) & (mapped_hi > 0.) & np.isfinite(mapped_lo) & np.isfinite(mapped_hi)
    return np.where(known, np.maximum(lo, mapped_lo), lo), np.where(known, np.minimum(hi, mapped_hi), hi)


def _aligned_stripes(path, lines, draped, stripe_width):
    """Restore a draped edge stripe where its projection joins both same-level ends. Updates lines in place."""
    # Where a cut bank pulls part of an edge stripe down the slope, confirm the
    # projected stripe from its same-level continuation on both sides of the gap.
    # Require paint within one stripe width at every intervening station, and a
    # matching opposite edge at road level, so a separate road below cannot supply an edge.
    stations = np.r_[0., np.linalg.norm(np.diff(path, axis=0), axis=1).cumsum()]
    for j in (0, 1):
        good = np.flatnonzero(np.isfinite(lines[:, j]))
        for a, b in zip(good[:-1], good[1:]):
            if b <= a+1:
                continue
            visible = []
            for n in range(a+1, b):
                if (n, j) not in draped or not np.isfinite(lines[n, 1-j]):
                    break
                estimate = np.interp(stations[n], stations[[a, b]], lines[[a, b], j])
                candidates = np.asarray(draped[n, j])
                closest = candidates[np.argmin(abs(candidates-estimate))]
                if abs(closest-estimate) > stripe_width:
                    break
                visible.append(closest)
            else:
                lines[a+1:b, j] = visible


def lane_limits(path, side, height, lo, hi, markers):
    """Carriageway edges from same-level built road surfaces, verge strips and painted edge lines.
    Mapped bounds lo/hi fill gaps in the baked geometry. Pure."""
    from roadmesh import PARAPET_W
    from roads.style import EDGE_DECAL, EDGE_DECAL_AT, EDGE_LINE
    from track import obj_to_kn5
    centre = np.column_stack([path[:, 0], height, path[:, 1]])
    bounds = np.column_stack([-lo, hi])
    # A full verge strip can straddle the nominal edge when the build uses a different
    # fallback width than its archived map data. Tangent cuts use the actual geometry.
    reach = EDGE_DECAL["w"] + EDGE_LINE["inset"]
    ends = np.stack([path+side*(lo-reach)[:, None], path+side*(hi+reach)[:, None]], axis=1)
    low = np.column_stack([ends[:, :, 0].min(axis=1), height, ends[:, :, 1].min(axis=1)])
    high = np.column_stack([ends[:, :, 0].max(axis=1), height, ends[:, :, 1].max(axis=1)])
    grid = _buckets(low, high)
    verges = np.full_like(bounds, np.inf)
    lines = np.full_like(bounds, np.inf)
    deck = np.full_like(bounds, np.inf)
    parapet = np.zeros_like(bounds)
    sidewalk = np.full_like(bounds, np.inf)
    draped = {}
    for name, tri in markers:
        buckets = _buckets(tri.min(axis=1), tri.max(axis=1))
        near = {}
        for key in grid.keys() & buckets.keys():
            for n in grid[key]:
                near.setdefault(n, []).append(buckets[key])
        for n, ids in near.items():
            if not np.isfinite(height[n]):
                continue
            sections = aicorridor._cuts(tri[np.unique(np.concatenate(ids))], centre[n], side[n])
            if not len(sections):
                continue
            across, dz = sections.transpose(2, 0, 1)
            # Ignore another level above a bend; allow grade and bank across this road.
            keep = (abs(dz) <= .15 + .2*abs(across)).any(axis=1)
            if name.startswith("nocol_road_paint") and not keep.all():
                for j, sign in enumerate((-1, 1)):
                    distance = (across[~keep]*sign).min(axis=1)
                    possible = (distance > 0) & (abs(distance-bounds[n, j]) <= reach)
                    if possible.any():
                        draped.setdefault((n, j), []).extend(distance[possible])
            across = across[keep]
            if not len(across):
                continue
            if name.startswith("1KERB_walkcol_"):
                for j, sign in enumerate((-1, 1)):
                    distance = sign * across - bounds[n, j]
                    span = obj_to_kn5._containing_span(zip(distance.min(axis=1), distance.max(axis=1)),
                                                       join_tol=aicorridor.ROAD_SEAM)
                    if span and span[1] > 0 and -reach < span[0] <= 0:
                        sidewalk[n, j] = min(sidewalk[n, j], bounds[n, j]+span[0])
                continue
            if name.startswith("1WALL_deck_con"):
                raised = dz[keep].max(axis=1) > aicorridor.BRIDGE_LIP_M
                for j, sign in enumerate((-1, 1)):
                    distance = (across[raised]*sign).max(axis=1)
                    near_rim = distance[(distance > 0) & (abs(distance-bounds[n, j]) <= reach)]
                    parapet[n, j] = max(parapet[n, j], near_rim.max(initial=0.))
                continue
            if name.startswith(aicorridor.BUILT):
                span = obj_to_kn5._containing_span(zip(across.min(axis=1), across.max(axis=1)),
                                                   join_tol=aicorridor.ROAD_SEAM)
                if span:
                    deck[n] = np.minimum(deck[n], [-span[0], span[1]])
                continue
            for j, sign in enumerate((-1, 1)):
                inner = (sign*across).min(axis=1)
                possible = (inner > 0) & (abs(inner-bounds[n, j]) <= reach)
                if possible.any():
                    target = verges if name.startswith("nocol_road_edge_") else lines
                    target[n, j] = min(target[n, j], inner[possible].min())
    _aligned_stripes(path, lines, draped, EDGE_LINE["w"])
    # The verge texture reaches slightly inside the paved area. In the absence of an
    # edge line its opaque outer band locates the end of the asphalt.
    brink = np.where(np.isfinite(verges), verges + (1.-EDGE_DECAL_AT)*EDGE_DECAL["w"], bounds)
    # The bridge slab extends PARAPET_W past the carriageway to carry its roadside
    # barrier. Clip that shelf only where the physical parapet meets the outer rim.
    shelf = (parapet > 0) & (abs(parapet-deck) <= PARAPET_W)
    physical = deck - np.where(shelf, PARAPET_W, 0.)
    brink = np.where((brink <= 0) & np.isfinite(physical), physical, np.minimum(brink, physical))
    # A longitudinal edge stripe lies just inside the verge. Centre and lane dividers
    # are further in; require a normal road-edge inset rather than using any white paint.
    # On a steep bank the verge decal can drape down the slope. Two outer
    # edge stripes at the driving level still enclose the marked carriageway.
    paired = np.isfinite(lines).all(axis=1)
    marked = np.isfinite(lines) & ((abs(brink-lines) <= EDGE_LINE["inset"] + .5) | paired[:, None])
    # Along an unlined city street the elevated sidewalk can cover the asphalt
    # raster. Its inner kerb bounds the street only if the sidewalk extends through
    # the outer edge. An isolated island or a kerb inside an edge stripe is a blocker.
    brink = np.where(marked, np.minimum(lines, brink), np.minimum(brink, sidewalk))
    return -brink[:, 0], brink[:, 1]


def on_deck_shelf(walls, lanes, deck, centre, side):
    """Are all touching concrete faces on the verified shelf outside this road's actual bridge deck? Pure."""
    from roadmesh import PARAPET_W
    from track import obj_to_kn5
    if not len(deck) or not len(walls):
        return False
    # The approach can widen exactly at a skew abutment between metre stations.
    # Check each complete face in the built bridge's own frame, including its
    # end cap. The actual slab edge must agree with the archived traffic width.
    seam = aicorridor.ROAD_SEAM
    exterior = np.zeros(len(walls), bool)
    for line, width in lanes:
        half = width / 2
        for a, b in zip(line[:-1], line[1:]):
            delta = b-a
            length = np.linalg.norm(delta[[0, 2]])
            if length <= seam:
                continue
            axis = delta[[0, 2]] / length
            normal = axis[::-1]*[1, -1]
            own = centre[[0, 2]] - a[[0, 2]]
            if abs(normal @ side) < np.sqrt(.5) or abs(own @ normal) > half:
                continue
            t = np.clip((own @ axis)/length, 0., 1.)
            if abs(centre[1] - (a[1]+t*delta[1])) > aicorridor.BRIDGE_LIP_M + seam:
                continue
            relative = walls[:, :, [0, 2]] - a[[0, 2]]
            along, cross = relative @ axis, relative @ normal
            for sign in (-1, 1):
                offset = sign*cross
                candidate = ((along >= -seam) & (along <= length+seam) & (offset >= half)
                             & (offset <= half+PARAPET_W+seam)).all(axis=1)
                for index in np.flatnonzero(candidate & ~exterior):
                    # Just inside the end avoids a rounding slit between two OBJ tiles.
                    u = np.clip(along[index].mean()/length, min(.5,seam/length), max(.5,1-seam/length))
                    pos = a + u*delta
                    cuts = aicorridor._cuts(deck, pos, normal)
                    on = (abs(cuts[:, :, 1]) <= .15 + .2*abs(cuts[:, :, 0])).any(axis=1)
                    across = cuts[on, :, 0]
                    span = obj_to_kn5._containing_span(zip(across.min(axis=1), across.max(axis=1)), join_tol=seam)
                    if span and abs((span[1] if sign > 0 else -span[0])-half-PARAPET_W) <= 2*seam:
                        exterior[index] = True
        if exterior.all():
            return True
    return False


def in_curb_bay(car, spot, centre, side, lo, hi, kerbs):
    """Does the entire AC collision body fit this ENU curbside spot outside the driving lanes? Pure."""
    import parking
    from roads import PARKING_M
    if len(spot) != 4 or not len(kerbs):
        return False
    x, y, z, angle = spot
    at = np.array([x, z, -y])
    road_offset = (at[[0, 2]] - centre[[0, 2]]) @ side
    a = np.radians(angle)
    axis = np.array([np.cos(a), -np.sin(a)])
    outward = axis[::-1]*[1, -1]
    outward *= np.sign((outward @ side)*road_offset)
    delta = car[:, [0, 2]] - at[[0, 2]]
    # Ground facts retain the accepted spot in its own coordinate system. A car
    # shifted in the editor or suspended over the street needs its own collision report.
    # The route and the parked body's floor must both be on this road level.
    if (abs(outward @ side) < np.sqrt(.5) or not abs(centre[1]-z) <= .6 or abs(car[:, 1].min()-z) > .6
            or max(abs(delta @ axis)) > parking.SPOT_LEN_M/2
            or max(abs(delta @ outward)) > parking.SPOT_W_M/2):
        return False
    sections = aicorridor._cuts(kerbs, at, outward)
    across, above = sections.transpose(2, 0, 1)
    near = across[(across.min(axis=1) > 0) & (abs(above).min(axis=1) <= .6)]
    if not len(near):
        return False
    rim = near.min()
    edge = hi if road_offset > 0 else lo
    # A curbside spot reaches the street's built sidewalk, not an edge stripe
    # in the driving lane. Allow half of a 25-cm road-paint sampling interval.
    curb = at[[0, 2]] + rim*outward
    return (abs(rim-parking.CURB_OFF_M) <= .125 and abs((curb-centre[[0, 2]]) @ side - edge) <= .125
            and min(delta @ outward) >= rim-PARKING_M)


def cars_in_bays(triangles, hit_ids, spots, centre, side, lo, hi, kerbs):
    """Whether every touching connected vehicle fits a confirmed roadside bay. Pure."""
    from app import roadsurfaces
    if not len(spots):
        return False
    points = triangles.reshape(-1, 3)
    faces = np.arange(len(points)).reshape(-1, 3)
    touched = np.zeros(len(points), bool)
    touched[faces[hit_ids].ravel()] = True
    for component in roadsurfaces._components(points, faces):
        if not touched[component].any():
            continue
        car = points[component]
        xy = car[:, [0, 2]].mean(axis=0) * [1, -1]
        spot = spots[((spots[:, :2]-xy)**2).sum(axis=1).argmin()]
        if not in_curb_bay(car, spot, centre, side, lo, hi, kerbs):
            return False
    return True


def _ribbon(stations, road, offsets):
    """Triangle surface and interpolation fields (metres, distance from either edge). Pure."""
    m = np.broadcast_to(stations[:, None], offsets.shape)
    fields = np.stack([m, offsets-offsets[:, :1], offsets[:, -1:]-offsets], axis=2)
    vertices = np.concatenate([road, fields], axis=2)
    a, b = vertices[:-1, :-1], vertices[1:, :-1]
    c, d = vertices[1:, 1:], vertices[:-1, 1:]
    faces = np.stack([a, b, d, d, b, c], axis=2).reshape(-1, 3, 6)
    return faces[np.isfinite(faces).all(axis=(1, 2))]


def _at(faces, positions):
    """Interpolate floor Y, route station and the two edge distances at contacts. Pure."""
    a, b, c = faces.transpose(1, 0, 2)
    u, v, p = b-a, c-a, positions-a[:, :3]
    det = u[:, 0]*v[:, 2] - u[:, 2]*v[:, 0]
    s = (p[:, 0]*v[:, 2]-p[:, 2]*v[:, 0]) / det
    t = (u[:, 0]*p[:, 2]-u[:, 2]*p[:, 0]) / det
    return (a+s[:, None]*u+t[:, None]*v)[:, [1, 3, 4, 5]]


def _contacts(faces, lower, upper, grid, triangles):
    """Measured contact heights, route metres and inward distances for this mesh. Pure."""
    low, high = triangles.min(axis=1), triangles.max(axis=1)
    # A collapsed face is how the editor and Auto-Stitch remove original collision triangles.
    normal = np.cross(triangles[:, 1]-triangles[:, 0], triangles[:, 2]-triangles[:, 0])
    active = np.flatnonzero((normal*normal).sum(axis=1) > 1e-16)
    buckets = _buckets(low[active], high[active])
    found = []
    for key in grid.keys() & buckets.keys():
        sections = grid[key]
        local = active[buckets[key]]
        for k in range(0, len(local), 128):
            objects = local[k:k+128]
            overlap = ((low[objects, None] <= upper[sections]) & (high[objects, None] >= lower[sections])).all(axis=2)
            obj, section = np.nonzero(overlap)
            if not len(obj):
                continue
            obj, section = objects[obj], sections[section]
            ids, polygons = aicorridor.prism_contacts(faces[section, :, :3], triangles[obj],
                                                    aicorridor.BRIDGE_LIP_M, aicorridor.CAR_HEIGHT, polygons=True)
            if len(ids):
                samples = np.concatenate([polygons, polygons.mean(axis=1, keepdims=True)], axis=1)
                count = samples.shape[1]
                values = _at(np.repeat(faces[section[ids]], count, axis=0), samples.reshape(-1, 3))
                floor, m, left, right = values.reshape(len(ids), count, 4).transpose(2, 0, 1)
                depth = np.minimum(left, right)
                tallest = (samples[:, :, 1]-floor).max(axis=1)
                best = np.lexsort((samples[:, :, 1]-floor, np.round(depth, 4)), axis=1)[:, -1]
                rows = np.arange(len(ids))
                inside = depth[rows, best]
                interior = inside > aicorridor.ROAD_SEAM
                found.extend(zip(m[rows, best][interior], tallest[interior], inside[interior], obj[ids][interior]))
    return found


def coverage(stations, heights):
    """Metres with full, partial and missing checked width and contiguous incomplete intervals. Pure."""
    valid = np.isfinite(heights)
    a, b = valid[:-1, :-1], valid[1:, :-1]
    c, d = valid[1:, 1:], valid[:-1, 1:]
    any_face = ((a & b & d) | (d & b & c)).any(axis=1)
    full = valid[:-1].all(axis=1) & valid[1:].all(axis=1)
    status = np.where(full, 'full', np.where(any_face, 'partial', 'missing'))
    metres = np.diff(stations)
    cuts = np.r_[0, np.flatnonzero(status[1:] != status[:-1]) + 1, len(status)]
    gaps = [(float(stations[a]), float(stations[b]), str(status[a])) for a, b in zip(cuts[:-1], cuts[1:])
            if b > a and status[a] != 'full']
    return {**{k: float(metres[status == k].sum()) for k in ('full', 'partial', 'missing')}, 'gaps': gaps}


def obstructions(stations, road, offsets, meshes, classify=None):
    """Continuous car-body clearance above a sampled route ribbon: one report per mesh and contact run.
    The ribbon has XYZ points from one edge to the other at each station. Offsets are signed metres
    from the route at these points. Sloping floor and roof follow each triangle of the ribbon. Pure."""
    faces = _ribbon(stations, road, offsets)
    if not len(faces):
        return []
    lower, upper = faces[:, :, :3].min(axis=1), faces[:, :, :3].max(axis=1)
    lower[:, 1] += aicorridor.BRIDGE_LIP_M
    upper[:, 1] += aicorridor.CAR_HEIGHT
    grid = _buckets(lower, upper)
    out = []
    for name, triangles in meshes:
        contacts = _contacts(faces, lower, upper, grid, triangles)
        if not contacts:
            continue
        data = np.asarray(sorted(contacts))
        for group in np.split(data, np.flatnonzero(np.diff(data[:, 0]) > 1.) + 1):
            # Report the deepest incursion and the maximum height reached in the vehicle envelope.
            i = np.lexsort((group[:, 1], np.round(group[:, 2], 4)))[-1]
            m, _, inside, _ = group[i]
            hit = dict(mesh=name, m=float(m), height=float(group[:, 1].max()), inside=float(inside))
            if classify and name.startswith(('1WALL_carcol_', '1WALL_deck_con')):
                ids = np.unique(group[:, 3].astype(int))
                region = classify(name, triangles, ids, m)
                if region == 'shelf':
                    continue
                if region == 'parking':
                    hit['parking'] = True
            out.append(hit)
    return sorted(out, key=lambda row: row['m'])
