"""The Alpine cliffs as carved rock: the steep triangles of the terrain grid split finely and moved out of the wall.

The terrain is a height field on a 5 m grid. Where it stands at 80 degrees its points lie 30 m apart up the wall and it can
hold neither crack nor ledge: lit by the sun, such a wall is one smooth curtain. Here its triangles are split to a few
metres near the road and every point moves horizontally, out of the wall or into it, by the rock at its place. Meadow and
cliff stay closed: edges they share are neither split nor moved."""
import zlib

import numpy as np

# Longest edge in metres: NEAR up to NEAR_TO metres from the road, then FAR_GAIN metres more per metre, so a triangle keeps
# about its size on the screen. Rock further than CARVED metres from the road shows its painted structure only.
NEAR, NEAR_TO, FAR_GAIN, CARVED = 4., 220., 1/40., 1000.
# How much of the carved shape the light follows.
LIT = .6
# Each layer of rock: (metres out of the wall, size along the wall, size up it).
RIBS = ((1.9, 26., 110.), (.9, 10., 42.))                      # buttresses and joints run up the wall
BLOCKS = ((.9, 13., 9.), (.45, 6.5, 5.))                       # broken faces
BEDS = (1.5, 8.5)                                              # metres out, thickness


def split(points, triangles, longest):
    """triangles over points split until no edge inside them is longer than longest (metres, per point). Pure.

    Edges on the border of the triangles stay whole. Whether an edge is split depends on the edge alone, so both its
    triangles agree and no gap opens. Returns triangles (their corners), parent (the triangle each came from), share
    (its corners' shares of the parent's corners), and point_parent, point_share, the same for each point."""
    t, n = np.asarray(triangles), len(points)
    position, limit = np.asarray(points, float), np.asarray(longest, float)
    parent, share = np.arange(len(t)), np.tile(np.eye(3), (len(t), 1, 1))
    point_parent, point_share = np.zeros(n, int), np.zeros((n, 3))
    point_parent[t.ravel()] = np.repeat(np.arange(len(t)), 3)
    point_share[t.ravel()] = np.tile(np.eye(3), (len(t), 1))
    for _ in range(8):
        n = len(position)
        ends = np.sort(np.stack((t, np.roll(t, -1, axis=1)), axis=-1), axis=-1)            # edge k: corner k to k+1
        keys, edge, count = np.unique(ends[..., 0]*n+ends[..., 1], return_inverse=True, return_counts=True)
        edge, a, b = edge.reshape(-1, 3), keys//n, keys % n
        cut = (count == 2) & (np.linalg.norm(position[a]-position[b], axis=1) > np.minimum(limit[a], limit[b]))
        if not cut.any():
            break
        middle = np.cumsum(cut)-1+n
        position = np.vstack((position, (position[a]+position[b])[cut]/2.))
        limit = np.r_[limit, (limit[a]+limit[b])[cut]/2.]
        half = (share+np.roll(share, -1, axis=1))/2.
        first = np.zeros(len(keys), int)
        first[edge.ravel()] = np.arange(edge.size)
        row, side = np.divmod(first[cut], 3)
        point_parent, point_share = np.r_[point_parent, parent[row]], np.vstack((point_share, half[row, side]))
        corner, corner_share = np.hstack((t, middle[edge])), np.concatenate((share, half), axis=1)
        kind = cut[edge]@np.array([1, 2, 4])
        pieces = []
        for k in range(8):
            here = np.flatnonzero(kind == k)
            if not len(here):
                continue
            for pattern in _PATTERNS[k]:
                pieces.append((here, corner[here][:, pattern], parent[here], corner_share[here][:, pattern]))
        t, parent, share = (np.concatenate([p[k] for p in pieces]) for k in (1, 2, 3))
    # Neighbours together: a mesh of 65,535 vertices then shares nearly all its points.
    order = np.argsort(parent, kind="stable")
    t, parent, share = t[order], parent[order], share[order]
    return {"triangles": t, "parent": parent, "share": share, "point_parent": point_parent, "point_share": point_share}


def _patterns():
    """How a triangle splits for each set of cut edges (bit k: the edge from corner k to k+1, whose middle is 3+k). Pure."""
    result = {0: [[0, 1, 2]], 7: [[0, 3, 5], [3, 1, 4], [5, 4, 2], [3, 4, 5]]}
    for k in range(3):
        a, b, c = k, (k+1) % 3, (k+2) % 3
        result[1 << k] = [[a, 3+k, c], [3+k, b, c]]
        # Edges k and k+1: the corner between them, then the quad a, middle, middle, c.
        second = (k+1) % 3
        result[(1 << k) | (1 << second)] = [[3+k, b, 3+second], [a, 3+k, 3+second], [a, 3+second, c]]
    return result


_PATTERNS = _patterns()


def _hash(i, j, k, salt):
    """A repeatable random number in -1..1 for each integer cell. Pure."""
    with np.errstate(over="ignore"):
        h = (np.uint64(salt)*np.uint64(0x9E3779B97F4A7C15)) ^ (i.astype(np.int64).astype(np.uint64)*np.uint64(0xD6E8FEB86659FD93))
        h = (h ^ (h >> np.uint64(29)))+j.astype(np.int64).astype(np.uint64)*np.uint64(0xA0761D6478BD642F)
        h = (h ^ (h >> np.uint64(32)))*np.uint64(0xE7037ED1A0B428DB)+k.astype(np.int64).astype(np.uint64)*np.uint64(0x8EBC6AF09C88C6E3)
        h = (h ^ (h >> np.uint64(29)))*np.uint64(0x589965CC75374CC3)
        h ^= h >> np.uint64(32)
    return (h >> np.uint64(11)).astype(float)/2**52-1.


def _noise(p, size, salt, sharp=0.):
    """Value noise in -1..1 at the points p, a lattice cell of size = (x, y, z) metres. sharp 0..1: how much of each cell
    is flat before it turns into the next, which breaks the surface into blocks. Pure."""
    q = p/np.asarray(size, float)
    cell = np.floor(q)
    f = np.clip((q-cell-sharp/2.)/(1.-sharp), 0., 1.)
    f = f*f*(3.-2.*f)
    total = np.zeros(len(p))
    for c in range(8):
        o = np.array([c & 1, c >> 1 & 1, c >> 2 & 1])
        total += np.prod(np.where(o, f, 1.-f), axis=1)*_hash(*(cell+o).T, salt)
    return total


def rock(p, seed):
    """Metres the rock stands out of the wall at each point p: ribs and joints up the wall, blocks, and beds that stand
    out as ledges or weather back under them. Depends on place and seed alone. Pure."""
    salt = zlib.crc32(f"alpine/rock/{seed}".encode())
    total = np.zeros(len(p))
    for k, (metres, along, up) in enumerate(RIBS):
        # Creased where the noise changes sign: a rib is broad, the joint between two ribs a narrow cut.
        ridge = np.abs(_noise(p, (along, up, along), salt+k))
        total += metres*(1.-2.5*np.exp(-ridge/.12)*.6+.8*(ridge-.4))
    for k, (metres, along, up) in enumerate(BLOCKS):
        total += metres*_noise(p, (along, up, along), salt+10+k, .55)
    metres, thick = BEDS
    level = p[:, 1]+7.*_noise(p, (90., 400., 90.), salt+20)+1.2*_noise(p, (17., 60., 17.), salt+21)
    layer = np.floor(level/thick)
    zero = np.zeros(len(p))
    f = np.clip((level/thick-layer-.7)/.3, 0., 1.)
    f = f*f*(3.-2.*f)
    bed = _hash(layer, zero, zero, salt+22)*(1.-f)+_hash(layer+1., zero, zero, salt+22)*f
    # Beds show in stretches of the wall and drown in broken rock between them.
    shown = np.clip(.65+1.1*_noise(p, (75., 60., 75.), salt+23), 0., 1.)
    return total+metres*bed*shown


def carve(points, triangles, normal, depth, clearance, seed):
    """The steep triangles of the terrain grid as carved rock. Pure.

    normal: the terrain's unit normals; depth: how far inside a cliff each point lies, 0 on its border to 1
    (songalpine.inside); clearance: metres to the road. Returns split's fields with points, flat (where each point lay
    before it moved) and normal."""
    longest = np.clip(NEAR+(clearance-NEAR_TO)*FAR_GAIN, NEAR, None)
    mesh = split(points, triangles, np.where(clearance < CARVED, longest, np.inf))

    def at(values):
        return np.einsum("nk,nkd->nd", mesh["point_share"], values[triangles[mesh["point_parent"]]])
    flat, smooth = at(points), at(normal)
    # Points outside the triangles keep their place; nothing refers to them.
    unused = np.ones(len(flat), bool)
    unused[mesh["triangles"].ravel()] = False
    flat[:len(points)] = points
    smooth[:len(points)] = normal
    inside, away = at(np.column_stack((depth, clearance))).T
    inside[:len(points)], away[:len(points)] = depth, clearance
    border = _border(mesh["triangles"], len(flat))
    strength = np.clip(inside, 0., 1.)*np.clip((CARVED-away)/400., 0., 1.)
    strength[border | unused] = 0.
    out = smooth*[1., 0., 1.]
    out /= np.maximum(np.linalg.norm(out, axis=1, keepdims=True), 1e-6)
    moving = strength > 0.
    moved = flat.copy()
    moved[moving] += out[moving]*(strength[moving]*rock(flat[moving], seed))[:, None]
    t = mesh["triangles"]
    face = np.cross(moved[t[:, 1]]-moved[t[:, 0]], moved[t[:, 2]]-moved[t[:, 0]])
    carved = np.stack([np.bincount(t.ravel(), np.repeat(face[:, k], 3), len(moved)) for k in range(3)], axis=-1)
    carved /= np.maximum(np.linalg.norm(carved, axis=1, keepdims=True), 1e-9)
    # The light runs on across the border into the meadow's own normals. Nor does a joint turn its light all the way:
    # on a wall in the mountain's own shade, single facets that face the low sun glowed orange.
    share = np.clip(2.*strength, 0., 1.)[:, None]*LIT
    result = smooth*(1.-share)+carved*share
    result /= np.maximum(np.linalg.norm(result, axis=1, keepdims=True), 1e-9)
    return {**mesh, "points": moved, "flat": flat, "normal": result}


def _border(triangles, count):
    """Which of count points lie on an edge that only one triangle has. Pure."""
    ends = np.sort(np.stack((triangles, np.roll(triangles, -1, axis=1)), axis=-1).reshape(-1, 2), axis=1)
    keys, times = np.unique(ends[:, 0]*count+ends[:, 1], return_counts=True)
    open_edges = keys[times == 1]
    result = np.zeros(count, bool)
    result[np.r_[open_edges//count, open_edges % count]] = True
    return result
