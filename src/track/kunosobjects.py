"""The Editor's object list (objectlist) of an imported Kunos layout (kunosmerge): the visible meshes that stand in one place as
one object, the ground's visible meshes as ground, and each wall with the object it stands beside, so moving or deleting a fence
takes its collision along.

AC reads a mesh's physics from its name: digits, then a key of AC's system/data/surfaces.ini (ROAD, GRASS, KERB, SAND) or of the
layout's data/surfaces.ini (01ROAD, 14GRASS7, 02KERB003, 1GRASS_x), or WALL, which neither defines. Surface meshes are the
track's physics and stay with it; AC_* subtrees stay as AC placed them (kunosmerge).

One object: Kunos files keep no groups (Barcelona: 1479 meshes straight under the FBX root). A grandstand is its steps, seats and
frame, each again as LOD A, B and C that AC shows by distance (GSTAND_{BASE,ALPHA,STRUC}_LOD{A,B,C}_004), and a bush's LODs
carry other numbers (BBGRASS_MID_17_KSLAYER4, BBGRASS_LOW_8_KSLAYER3). They stand in one place: nearly the same bounds, and the
one lies, seen from above, on the other's faces. A fence and the bush strip 3 m beside it share their bounds but not their
faces, so they stay apart.

One mesh often holds many things standing apart (Barcelona's E: 314 trees over 490 m; pole_track_HI_31: 189 fence posts). Each
is a part of its own, then grouped as above, so a tree goes with its own far LOD. objects_of gives the order of each such mesh's
triangles that makes every part a run of them; the import writes the KN5 so.

Ground: a visible mesh that faces up and lies on the physics (the asphalt, grass, sand, kerbs and lines the cars drive on), a
verge reaching past its edge, or a backdrop far beyond it (the satellite terrain). Moving one would leave a hole over physics that stays: the Editor offers it for
its material only.
"""
import re

import numpy as np

KIND, WALL_KIND, GROUND_KIND = "kunos", "kunos_wall", "kunos_ground"
AC_KEYS = ("ROAD", "GRASS", "KERB", "SAND")     # AC's system/data/surfaces.ini, read before every layout's own
WALL = re.compile(r"\d+WALL")
# Kunos walls are long runs (Vallelunga: 100–240 m) and its visible meshes often whole sectors (grass_graph004: 635 m, KERB_graph:
# 985 m), so overlapping bounds say nothing. A wall goes with an object only when it runs almost wholly along that one object:
SHARE = 0.9         # of the wall's vertices lie, seen from above, beside a vertex of the object
NEAR = 1.0          # m: a collision skin stands off a tyre wall or fence by up to about this, seen from above
REACH = 0.5         # m: bounds reached out so a skin beside the face still meets them
# and the object is no sector: at most twice the wall's length, and 5 m, across (a 20 m fence with its 20 m wall, not a
# 635 m grass sector a 150 m wall lies in). Every other wall is an object of its own, which the user moves or deletes.
SPAN_FACTOR, SPAN_SLACK = 2.0, 5.0
# Ground (Barcelona: asphalt, grass and sand lie on the physics at 0.97–1.0 of their points, walls and Jersey barriers at 0.45
# with their foot, grass tufts up to 0.93 but standing):
STEP = 0.7          # m: the physics' faces sampled this finely, so each NEAR cell they cover holds a sample (Kunos physics
                    # triangles reach 10 m: their corners alone leave most cells empty)
LIFT = 0.3          # m: a visible ground mesh lies this close over or under its physics (decals and kerbs 0.1; a tuft's top 0.5)
ON = 0.8            # of a ground mesh's points lie on the physics
VERGE = 0.5         # or at least this many, and the rest past its edge (Laguna Seca: track_hi_7_SUB2's gravel at 0.77, the
                    # rest of it where the physics ends)
UP = 0.8            # of a ground mesh's area faces up, within 45° (a grandstand's steps do too, which ON tells apart)
BACKDROP = 500.0    # m across, seen from above: a mesh that big lying beyond the physics is terrain (Barcelona's satellite
                    # planes 1.4–3 km); its largest building, the pit building, is 273 m and has walls; a grandstand over a
                    # hole in the physics faces up but is under 100 m
# One object (Barcelona: every grandstand whole, with LODs, and no fence with the bushes beside it):
SAME = 0.5          # bounds overlap at least this much of their union (a LOD's bounds are nearly its model's)
COVER = 0.9         # of one's points lie, seen from above, on the other's faces
INSIDE = 0.9        # or a piece of a mesh that fell apart lies this much inside the other's bounds, on its faces, their whole
                    # meshes alike (SAME): a far LOD's sparser tufts, a grandstand frame's separate beams. A whole mesh (an advert
                    # board on a grandstand) stays its own, and so does a tree inside the bounds of a line painted round the track
CELL = 0.5          # m: "on the faces": within a neighbouring cell this big
SAMPLED = 200_000   # faces' samples kept per mesh at most (a 3 km backdrop has millions; fewer, spread, still cover its cells)
POINTS = 4000       # a mesh's vertices tested at most, spread over it
# Things standing apart in one mesh (Barcelona: the forest mesh E holds 570 billboard trees 5–10 m apart, BBGRASS_MID_13 46
# tufts): one object each.
PIECE = 1.0         # m: what comes this close, seen from above, is one thing (Kunos gives each face of a post or a tyre its own
                    # vertices); two things touching stay one, which a user then moves together
# A tree mesh (Kunos's tree shader) is a forest whose crowns overlap from above (Barcelona's E: 314 trees 5 m wide, 4 m apart): its
# trees go by their parts' centres instead. A tree's crossed cards share a centre; its branch layers (AL: flat, 6 m across, up to
# 2 m off) go with the taller trunk whose centre lies inside them. Two trees side by side, alike in height, stay apart.
TREE_SHADERS = ("ksTree",)
# A mesh on a detail layer (the KN5's layer 1–5, named _KSLAYER1–5) is scatter that AC leaves out at a low World Detail: grass tufts
# and bushes by the thousand (Black Cat County: 95,515 of its 107,628 pieces). It stays whole, one object, as Kunos placed it.
CROSS = 0.2         # m between the centres of the cards of one crown
TALLER = 2.0        # times: a part goes with a part this much taller standing inside its footprint


def _surface(keys):
    """Pattern of a surface mesh's name for the surfaces.ini keys. Pure."""
    alternatives = "|".join(re.escape(k) for k in sorted(set(keys), key=len, reverse=True))
    return re.compile(rf"\d+(?:{alternatives})") if alternatives else None


def _span(b):
    """How far box b reaches across, seen from above (x, z). Pure."""
    return max(b["hi"][0] - b["lo"][0], b["hi"][2] - b["lo"][2])


def _keys_of(points, size):
    """Keys of the size-m cells, seen from above (x, z), of points (n, 3). Pure."""
    ix = np.floor(points[:, 0] / size).astype(np.int64)
    iz = np.floor(points[:, 2] / size).astype(np.int64)
    return (ix << 32) + iz


def _cells(points):
    return _keys_of(points, NEAR)


def _near_cells(points, taken, size):
    """Which points (n, 3) have a cell of the sorted keys taken, or a neighbouring one, seen from above. Pure."""
    near = np.zeros(len(points), bool)
    if not len(taken):
        return near
    for dx in (-1, 0, 1):
        for dz in (-1, 0, 1):
            keys = _keys_of(points + (dx * size, 0, dz * size), size)
            near |= taken[np.clip(np.searchsorted(taken, keys), 0, len(taken) - 1)] == keys
    return near


def _share(wall, points):
    """Share of the wall's vertices with a vertex of points in their cell or a neighbouring one, seen from above. Pure."""
    if not len(wall) or not len(points):
        return 0.0
    return float(_near_cells(wall, np.unique(_cells(points)), NEAR).mean())


def _spread(points, n):
    """At most n of points, spread evenly over them. Pure."""
    return points if len(points) <= n else points[np.linspace(0, len(points) - 1, n).astype(int)]


def _samples(points, triangles, step, with_triangles=False):
    """Points on the faces (triangles (t, 3) over points (n, 3)) at most step apart: the corners and a barycentric grid
    inside each face; with_triangles, also each sample's triangle number. Pure."""
    if not len(triangles):
        out = np.asarray(points, float).reshape(-1, 3)
        return (out, np.zeros(0, np.int64)) if with_triangles else out
    t = np.asarray(points, float)[np.asarray(triangles)]
    edge = np.linalg.norm(t - np.roll(t, 1, axis=1), axis=2).max(1)
    k = np.maximum(1, np.ceil(edge / step).astype(int))
    out, of = [t.reshape(-1, 3)], [np.repeat(np.arange(len(t)), 3)]
    for n in np.unique(k[k > 1]):
        a, b = np.meshgrid(np.arange(n + 1), np.arange(n + 1))
        keep = a + b <= n
        weights = np.stack([a[keep], b[keep], n - a[keep] - b[keep]], 1) / n
        chosen = np.nonzero(k == n)[0]
        out.append(np.matmul(weights, t[chosen]).reshape(-1, 3))
        of.append(np.repeat(chosen, len(weights)))
    return (np.concatenate(out), np.concatenate(of)) if with_triangles else np.concatenate(out)


def _up(points, triangles):
    """Share of the faces' area facing up or down within 45°. Pure."""
    if not len(triangles):
        return 0.0
    t = np.asarray(points, float)[np.asarray(triangles)]
    normal = np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0])
    area = np.linalg.norm(normal, axis=1)
    return float((area * (np.abs(normal[:, 1]) >= 0.7 * area)).sum() / max(area.sum(), 1e-12))


class _Physics:
    """The physics' heights seen from above: per NEAR cell the lowest and highest sample of its faces."""

    def __init__(self, samples):
        keys = _cells(samples)
        order = np.argsort(keys)
        keys, heights = keys[order], samples[order, 1]
        self.keys, start = np.unique(keys, return_index=True)
        self.low = np.minimum.reduceat(heights, start) if len(heights) else heights
        self.high = np.maximum.reduceat(heights, start) if len(heights) else heights

    def on_and_beyond(self, points):
        """Shares of points (n, 3) lying on the physics (within LIFT over or under it, in their cell or a neighbouring one)
        and lying where it has no cell near. Pure."""
        if not len(points) or not len(self.keys):
            return 0.0, 1.0
        on, met = np.zeros(len(points), bool), np.zeros(len(points), bool)
        for dx in (-1, 0, 1):
            for dz in (-1, 0, 1):
                keys = _cells(points + (dx * NEAR, 0, dz * NEAR))
                k = np.clip(np.searchsorted(self.keys, keys), 0, len(self.keys) - 1)
                hit = self.keys[k] == keys
                on |= hit & (points[:, 1] >= self.low[k] - LIFT) & (points[:, 1] <= self.high[k] + LIFT)
                met |= hit
        return float(on.mean()), float((~met).mean())


def _ground(points, triangles, box, physics):
    """Whether a visible mesh is ground: facing up, and on the physics, a verge reaching past its edge, or a backdrop beyond
    it. Pure."""
    if _up(points, triangles) < UP:
        return False
    on, beyond = physics.on_and_beyond(_spread(np.asarray(points, float), POINTS))
    return on >= ON or (on + beyond >= COVER and (on >= VERGE or _span(box) >= BACKDROP))


def _volume(lo, hi):
    """Volume of boxes (n, 3), a flat one given CELL of thickness (a sign or decal). Pure."""
    return np.prod(np.maximum(hi - lo, CELL), axis=-1)


def _connected(n, a, b):
    """Labels (n,) of the connected parts of the graph on nodes 0 .. n-1 with edges a[k]–b[k]: each node's the smallest node of
    its part. Pure."""
    label = np.arange(n)
    a, b = np.asarray(a, np.int64), np.asarray(b, np.int64)
    while True:
        low = np.minimum(label[a], label[b])
        new = label.copy()
        np.minimum.at(new, a, low)
        np.minimum.at(new, b, low)
        while not np.array_equal(new[new], new):
            new = new[new]
        if np.array_equal(new, label):
            return label
        label = new


def _crowns(points, t, joined):
    """Tree number per triangle of a tree mesh (triangles t over points, joined: the part each is joined to by its vertices):
    parts whose footprint centres lie within CROSS, and each part with the nearest TALLER one standing inside its footprint.
    Pure."""
    parts, of = np.unique(joined, return_inverse=True)
    corners = np.asarray(points, float)[t]
    lo, hi = np.full((len(parts), 3), np.inf), np.full((len(parts), 3), -np.inf)
    np.minimum.at(lo, of, corners.min(1))
    np.maximum.at(hi, of, corners.max(1))
    centre, height = (lo + hi)[:, [0, 2]] / 2, hi[:, 1] - lo[:, 1]
    by_x = np.argsort(centre[:, 0], kind="stable")
    xs = centre[by_x, 0]
    a, b = [], []
    for c in range(len(parts)):
        near = by_x[np.searchsorted(xs, lo[c, 0] - CROSS):np.searchsorted(xs, hi[c, 0] + CROSS, side="right")]
        way = np.hypot(*(centre[near] - centre[c]).T)
        crossed = near[way <= CROSS]
        a += [c] * len(crossed)
        b += crossed.tolist()
        inside = np.all((centre[near] >= lo[c, [0, 2]]) & (centre[near] <= hi[c, [0, 2]]), axis=1) & \
            (height[near] > TALLER * height[c])
        if inside.any():
            a.append(c)
            b.append(near[inside][np.argmin(way[inside])])
    return _connected(len(parts), a, b)[of]


def _pieces(points, triangles, tree=False):
    """The triangle numbers of each thing standing apart in one mesh, in the order of their first triangle: triangles joined by
    their vertices, and what comes within PIECE of each other seen from above (Kunos's split vertices at a hard edge); of a tree
    mesh (tree), its trees (_crowns). Pure."""
    t = np.asarray(triangles, np.int64)
    if len(t) < 2:
        return [np.arange(len(t))]
    joined = _connected(len(points), np.concatenate([t[:, 0], t[:, 1]]), np.concatenate([t[:, 1], t[:, 2]]))[t[:, 0]]
    if tree:
        return _runs(_crowns(points, t, joined))
    samples, of = _samples(points, t, PIECE, with_triangles=True)
    ix = np.floor(samples[:, 0] / PIECE).astype(np.int64)
    iz = np.floor(samples[:, 2] / PIECE).astype(np.int64)
    keys = (ix << 32) + iz
    taken, first = np.unique(keys, return_index=True)
    held = joined[of][first]                      # one part per cell; the rest of the cell's parts join it below
    a, b = [joined[of]], [held[np.searchsorted(taken, keys)]]
    for dx, dz in ((1, 0), (0, 1), (1, 1), (1, -1)):
        near = ((ix + dx) << 32) + (iz + dz)
        k = np.clip(np.searchsorted(taken, near), 0, len(taken) - 1)
        hit = taken[k] == near
        a.append(joined[of][hit])
        b.append(held[k[hit]])
    return _runs(_connected(len(points), np.concatenate(a), np.concatenate(b))[joined])


def _runs(part):
    """The triangle numbers of each part (part: a number per triangle), in the order of their first triangle. Pure."""
    order = np.argsort(part, kind="stable")
    cuts = np.nonzero(np.diff(part[order]))[0] + 1
    return sorted(np.split(order, cuts), key=lambda p: p[0])


class _Part:
    """A thing standing apart in mesh number mesh: its triangles first .. end once the mesh is in order (objects_of's orders),
    their vertices points, bounds lo and hi (given, else of its points), and their faces (positions of the mesh, these
    triangles)."""

    def __init__(self, mesh, first, end, positions, triangles, box, piece=False, bounds=None):
        self.mesh, self.first, self.end, self.piece = mesh, first, end, piece
        self.faces = (positions, triangles)
        self._points = None
        if bounds is not None:
            self.lo, self.hi = bounds
            return
        whole = not len(triangles) or not len(self.points)          # (no triangles to tell its parts: the merge's bounds)
        self.lo = np.asarray(box["lo"], float) if whole else self.points.min(0)
        self.hi = np.asarray(box["hi"], float) if whole else self.points.max(0)

    @property
    def points(self):
        if self._points is None:
            positions, triangles = self.faces
            self._points = positions[np.unique(triangles)] if len(triangles) else positions
        return self._points


def _parts(i, mesh, box, geometry, tree=False):
    """Mesh i's parts and the order of its triangles that makes each one run, None where that order is the file's: a mesh whose
    geometry gives no triangles to match its own is one part; tree: it is a tree mesh. Pure but for geometry."""
    positions, triangles = geometry(i)
    positions, triangles, count = np.asarray(positions, float).reshape(-1, 3), np.asarray(triangles), mesh["indices"] // 3
    if len(triangles) != count:
        return [_Part(i, 0, count, positions, triangles, box)], None
    pieces = _pieces(positions, triangles, tree)
    order = np.concatenate(pieces)
    if len(pieces) == 1:
        return [_Part(i, 0, count, positions, triangles, box)], None
    of = np.repeat(np.arange(len(pieces)), [len(p) for p in pieces])
    corners = positions[triangles[order]]
    lo, hi = np.full((len(pieces), 3), np.inf), np.full((len(pieces), 3), -np.inf)
    np.minimum.at(lo, of, corners.min(1))
    np.maximum.at(hi, of, corners.max(1))
    parts, first = [], 0
    for k, piece in enumerate(pieces):
        parts.append(_Part(i, first, first + len(piece), positions, triangles[piece], box, piece=True, bounds=(lo[k], hi[k])))
        first += len(piece)
    return parts, None if np.array_equal(order, np.arange(len(order))) else order


def _alike(lo, hi, others_lo, others_hi):
    """Each of the boxes others (n, 3) against the box lo .. hi: their shared volume and whether they are alike (SAME). Pure."""
    inner = np.minimum(hi, others_hi) - np.maximum(lo, others_lo)
    both = _volume(np.zeros_like(inner), inner) * np.all(inner >= 0, axis=1)
    return both, both / (_volume(lo, hi) + _volume(others_lo, others_hi) - both) >= SAME


def _groups(parts, boxes):
    """parts as groups standing in one place, each in the parts' order, the groups in the order of their first part. boxes:
    the bounds of each whole mesh. Pure."""
    if not parts:
        return []
    lo, hi = np.array([p.lo for p in parts]), np.array([p.hi for p in parts])
    mesh_lo = np.array([boxes[p.mesh]["lo"] for p in parts], float)
    mesh_hi = np.array([boxes[p.mesh]["hi"] for p in parts], float)
    volume = _volume(lo, hi)
    piece = np.array([p.piece for p in parts])
    owner = list(range(len(parts)))
    points, faces = {}, {}

    def root(a):
        while owner[a] != a:
            owner[a] = owner[owner[a]]
            a = owner[a]
        return a

    def spread(a):
        if a not in points:
            points[a] = _spread(parts[a].points, POINTS)
        return points[a]

    def taken(a):
        if a not in faces:
            faces[a] = np.unique(_keys_of(_spread(_samples(*parts[a].faces, CELL), SAMPLED), CELL))
        return faces[a]

    # (by their west edge: a part meets only those starting before its east edge, which spares comparing a forest's trees)
    west = np.argsort(lo[:, 0], kind="stable")
    starts = lo[west, 0]
    for n, a in enumerate(west):
        others = west[n + 1:np.searchsorted(starts, hi[a, 0], side="right")]
        if not len(others):
            continue
        both, alike = _alike(lo[a], hi[a], lo[others], hi[others])
        kin = _alike(mesh_lo[a], mesh_hi[a], mesh_lo[others], mesh_hi[others])[1]
        a_in = kin & piece[a] & (both / volume[a] >= INSIDE)          # (a, a piece, inside b)
        b_in = kin & piece[others] & (both / volume[others] >= INSIDE)
        for b, alike, inside, holds in zip(others, alike, a_in, b_in):
            if not (alike or inside or holds) or root(a) == root(b):
                continue
            on_b = inside or alike
            if (on_b and _near_cells(spread(a), taken(b), CELL).mean() >= COVER) or \
                    ((holds or alike) and _near_cells(spread(b), taken(a), CELL).mean() >= COVER):
                owner[root(b)] = root(a)
    grouped = {}
    for a in range(len(parts)):
        grouped.setdefault(root(a), []).append(parts[a])
    return sorted(grouped.values(), key=lambda g: (g[0].mesh, g[0].first))


class _Owners:
    """The objects a wall may go with: their numbers, parts and bounds lo and hi (n, 3)."""

    def __init__(self, candidates):
        self.numbers = [number for number, _ in candidates]
        self.groups = [group for _, group in candidates]
        self.lo = np.array([np.min([p.lo for p in g], 0) for g in self.groups]).reshape(-1, 3)
        self.hi = np.array([np.max([p.hi for p in g], 0) for g in self.groups]).reshape(-1, 3)


def _owner(wall, owners):
    """Number of the object of owners (_Owners) the wall (a _Part) runs along, None for none. Pure."""
    longest = SPAN_FACTOR * _span({"lo": wall.lo, "hi": wall.hi}) + SPAN_SLACK
    span = np.maximum(owners.hi[:, 0] - owners.lo[:, 0], owners.hi[:, 2] - owners.lo[:, 2])
    meets = np.all((wall.lo - REACH <= owners.hi + REACH) & (owners.lo - REACH <= wall.hi + REACH), axis=1)
    best, most = None, SHARE
    for k in np.nonzero((span <= longest) & meets)[0]:
        share = _share(wall.points, np.concatenate([p.points for p in owners.groups[k]]))
        if share >= most:
            best, most = owners.numbers[k], share
    return best


def _faces(group):
    """objectlist faces of the parts group: [mesh, first triangle, how many] each, runs of one mesh joined. Pure."""
    faces = []
    for p in sorted(group, key=lambda p: (p.mesh, p.first)):
        if faces and faces[-1][0] == p.mesh and faces[-1][1] + faces[-1][2] == p.first:
            faces[-1][2] += p.end - p.first
        else:
            faces.append([p.mesh, p.first, p.end - p.first])
    return faces


def objects_of(meshes, boxes, materials, keys, geometry, shaders=()):
    """({"kunos": objectlist entry}, orders) of a merged Kunos KN5. meshes: its scan's meshes; boxes: kunosmerge.merge's per mesh
    (same order); materials: material names by number; keys: the surface keys AC reads for the layout (AC_KEYS and its
    surfaces.ini's); geometry(i): mesh i's vertex positions (n, 3) in the world and its triangles (t, 3); shaders: shader names
    by material number (none given: no tree meshes). orders: {mesh number:
    its triangles' new order}, which the KN5 is given before the list fits it (each thing standing apart in a mesh a run of
    triangles: a forest's trees, a mesh's bushes). Pure but for geometry."""
    surface = _surface(keys)
    entry = {"kinds": [], "sorts": [], "at": [], "parents": [], "faces": [], "details": []}

    def add(kind, sort, group, parent):
        lo, hi = np.min([p.lo for p in group], 0), np.max([p.hi for p in group], 0)
        faces = _faces(group)
        entry["kinds"].append(kind)
        entry["sorts"].append(sort)
        entry["at"].append([round(float(a + b) / 2, 3) for a, b in zip(lo, hi)])
        entry["parents"].append(parent)
        entry["faces"].append(faces)
        names = list(dict.fromkeys(meshes[f[0]]["name"] for f in faces))
        entry["details"].append({"mesh": names[0], "meshes": names})
        return len(entry["kinds"]) - 1

    def whole(i):
        positions, triangles = geometry(i)
        return _Part(i, 0, meshes[i]["indices"] // 3, np.asarray(positions, float).reshape(-1, 3), np.asarray(triangles), boxes[i])

    walls, visible, physics = [], [], []
    for i, (m, b) in enumerate(zip(meshes, boxes)):
        name = m["name"]
        if b["ac"]:
            continue
        if surface and surface.match(name):
            physics.append(i)
        elif WALL.match(name):
            walls.append(i)
        elif m["renderable"]:
            visible.append(i)
    held = _Physics(np.concatenate([_samples(*geometry(i), STEP) for i in physics]) if physics else np.zeros((0, 3)))
    ground = {i for i in visible if _ground(*geometry(i), boxes[i], held)}
    parts, orders = [], {}
    for i in visible:
        if i in ground:
            continue
        if meshes[i].get("layer", 0):
            parts.append(whole(i))
        else:
            tree = meshes[i]["material"] < len(shaders) and shaders[meshes[i]["material"]] in TREE_SHADERS
            split, order = _parts(i, meshes[i], boxes[i], geometry, tree)
            parts += split
            if order is not None:
                orders[i] = order
    groups = _groups(parts, boxes) + [[whole(i)] for i in ground]
    owners = []
    for group in sorted(groups, key=lambda g: (g[0].mesh, g[0].first)):
        kind = GROUND_KIND if group[0].mesh in ground else KIND
        number = add(kind, materials[meshes[group[0].mesh]["material"]], group, -1)
        if kind == KIND:
            owners.append((number, group))
    owners = _Owners(owners)
    for i in walls:
        wall = whole(i)
        owner = _owner(wall, owners)
        add(WALL_KIND, WALL_KIND, [wall], -1 if owner is None else owner)
    return {KIND: entry}, orders
