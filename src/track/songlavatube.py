"""Basalt lava tubes for built Lava Circuits: the vault replaced by a rough tube from song-lavatube.blend.

Every mesh is named nocol_lava_tube_<role>, so map2lap_magma.lua lets the glow of its baked cracks
flow like the rest of the Lava landscape. The ceiling lamp slabs keep the shared tunnel lamp name for
the CSP light series.
"""
from dataclasses import replace

import numpy as np

from track import obj_to_kn5, songstructures

# The Blender liner foot stands 1.4 m behind the barrier line at X = ±20 m.
RADIUS = 20.
BAY = ("liner", "cliff", "drip", "socket", "glass")
MOUTH = ("face", "lip")
# The lamp slab and the column above it stay rigid over the road, like the glacier's lamps.
RIGID = 3.6
# Liner and cliff textures span four bays (build_lavatube.REPEAT); each bay takes its quarter.
REPEAT = 4
# The ridge rises from each portal over 72 m: 1.5 m lower at the mouth, 2 m higher inside.
RISE = 72.


def _section(x, y, at, deck, edges):
    """Warp the nominal tube section to the two barrier lines at each vertex. Pure.

    The middle (|x| < RIGID) keeps its shape, so the lamps hang straight over the lanes; the
    walls stretch to each side's barrier line independently. On a narrow apron the outer rock
    beyond the liner is pressed in, keeping the cliff off a neighbouring leg of a hairpin."""
    left, right = (np.interp(at, deck.distance, side) for side in edges)
    edge = np.where(x < 0, left, right)
    lateral = x+np.sign(x)*(edge-RADIUS)*np.clip((abs(x)-RIGID)/(RADIUS-RIGID), 0., 1.)
    room = edge-np.interp(at, deck.distance, deck.rim)
    lateral -= np.sign(x)*np.maximum(0., abs(x)-22.)*np.clip(1.-room/12., 0., 1.)
    return lateral, y


def _ridge(at, height, weight, portals):
    """Raise the rock over the tube along the road: low at both mouths, higher inside. Pure.

    at: distance along the deck; height: metres above it; weight: how much of the vertex is
    outer rock (1 on the cliff, 0 on the rim where the portal meets the liner)."""
    inside = np.zeros_like(at)
    for first, last in portals:
        inside = np.maximum(inside, np.clip(np.minimum(at-first, last-at), 0., None))
    ramp = np.clip(inside/RISE, 0., 1.)
    ramp = ramp*ramp*(3-2*ramp)
    # Long folds follow the road, so neighbouring bays never repeat their silhouette.
    folds = .7*np.sin(at/29.)+.45*np.cos(at/11.3+1.)
    shape = np.clip((height+4.)/23., 0., 1.)
    return height+(2.*ramp-1.5*(1-ramp)+folds)*shape*weight


def _fit(deck, edges, stations, scale, roles, materials, suffix="", portals=()):
    """Bend one set of tube shells or fittings along the supplied deck stations."""
    nodes = []
    for role in roles:
        verts, faces = songstructures._parts("lavatube")[role]
        x, y, z = verts["pos"].astype(float).T
        name = "nocol_music_tunnel_lit_lamps" if role == "glass" else "nocol_lava_tube_"+role+suffix
        # Limit each culling volume to eight 18 m bays.
        for start in range(0, len(stations), 8):
            at = stations[start:start+8, None]-z*scale
            mid, right, up = deck.frame(at)
            lateral, height = _section(x, y, at, deck, edges)
            if role in ("cliff", "face"):
                # The portal face keeps its inner rim on the liner: its glTF V runs 1 there, .5 at the cliff.
                weight = 1. if role == "cliff" else np.clip((1.-verts["uv"][:, 1])/.5, 0., 1.)
                height = _ridge(at, height, weight, portals)
            points = mid+lateral[..., None]*right+height[..., None]*up
            uv = np.tile(verts["uv"], (len(mid), 1, 1))
            if role in ("liner", "cliff"):
                # glTF V falls along +Y, so the next bay continues a quarter lower.
                uv[..., 1] -= (np.arange(start, start+len(mid)) % REPEAT/REPEAT)[:, None]
            uv = (uv*[1., -1.]).reshape(-1, 2)
            winding = faces if scale > 0 else faces[:, ::-1]
            indices = winding+(np.arange(len(mid))*len(x))[:, None, None]
            label = name if not start else f"{name}_at_{start}"
            batch = obj_to_kn5.mesh_nodes(label, materials[role], True, points.reshape(-1, 3), uv,
                                           indices.reshape(-1, 3))
            for node in batch:
                node.cast_shadows = 0
            nodes.extend(batch)
            if role == "liner":
                # The tube replaces the vault and its collision panel. The two-sided rock skin
                # catches airborne cars beyond the existing perimeter WALL, as on Ice.
                for node in batch:
                    triangles = node.indices.reshape(-1, 3)
                    both = np.concatenate((triangles, triangles[:, ::-1])).ravel()
                    nodes.append(replace(node, name=node.name.replace(name, "1WALL_music_tunnel"),
                                         renderable=0, indices=both))
    return nodes


def _ceiling(x):
    """Height of the liner over the road at lateral x, from its row at the mouth (Y = 0). Pure."""
    verts, _ = songstructures._parts("lavatube")["liner"]
    row = verts["pos"][np.isclose(verts["pos"][:, 2], 0., atol=.01)]
    top = row[row[:, 1] > 8.]
    order = np.argsort(top[:, 0])
    return np.interp(x, top[order, 0], top[order, 1])


def _box(lo, hi):
    """A closed box between corner offsets lo and hi in (lateral, along, up). Pure."""
    corners = np.array([[(lo, hi)[i >> k & 1][k] for k in range(3)] for i in range(8)], float)
    quads = [(0, 2, 6, 4), (1, 5, 7, 3), (0, 4, 5, 1), (2, 3, 7, 6), (0, 1, 3, 2), (4, 6, 7, 5)]
    faces = np.array([t for a, b, c, d in quads for t in ((a, b, c), (a, c, d))])
    # Wind every face away from the box centre, whatever the axis order.
    centre = corners.mean(0)
    for f in faces:
        n = np.cross(corners[f[1]]-corners[f[0]], corners[f[2]]-corners[f[0]])
        if n @ (corners[f].mean(0)-centre) < 0:
            f[[1, 2]] = f[[2, 1]]
    return corners, faces


def mounts(deck, portals, material):
    """Basalt backing slabs and two hangers holding each portal screen from the tube roof. Pure.

    The screens (songportal.signs) hang 1.25 m before each rib, 6.07 to 7.19 m up; without a mount
    they float under the 15 m roof. The slab sits behind the screen (further along the deck) and
    each hanger runs 1 m into the liner or portal rock above it."""
    parts = [_box((-3.15, -1.22, 5.86), (3.15, -.92, 7.42))]
    for x in (-2.2, 2.2):
        parts.append(_box((x-.09, -1.14, 7.3), (x+.09, -.98, _ceiling(x)+1.)))
    corners = np.concatenate([c for c, _ in parts])
    faces = np.concatenate([f+8*i for i, (_, f) in enumerate(parts)])
    at = np.ravel(portals)[:, None]+corners[:, 1]
    mid, right, up = deck.frame(at)
    points = mid+corners[:, 0, None]*right+corners[:, 2, None]*up
    uv = np.tile(np.stack((corners[:, 0]/6.3+corners[:, 1]/4., corners[:, 2]/6.3), -1), (len(at), 1))
    indices = faces+(np.arange(len(at))*len(corners))[:, None, None]
    return obj_to_kn5.mesh_nodes("nocol_lava_tube_sign_mount", material, False, points.reshape(-1, 3),
                                 uv*[1., -1.], indices.reshape(-1, 3))


def build(deck, layout, materials, field):
    """Place the continuous tube and the mirrored mouths along the banked deck."""
    stations, spans = layout
    if not spans:
        return []
    edges = deck.rim+np.broadcast_to(field, (len(deck.width), 2)).T
    start, end = stations[np.asarray(spans)].T
    bays = stations[np.concatenate([np.arange(a, b) for a, b in spans])]
    pitch = stations[1]-stations[0]
    portals = list(zip(start, end))
    nodes = _fit(deck, edges, bays, pitch/18., BAY, materials, portals=portals)
    nodes += _fit(deck, edges, start, 1., MOUTH, materials, "_entry", portals)
    nodes += _fit(deck, edges, end, -1., MOUTH, materials, "_exit", portals)
    nodes += mounts(deck, portals, materials["cliff"])
    return nodes
