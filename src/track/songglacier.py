"""Glacier cave mouths and meltwater passages for built and streamed Ice tracks."""
from dataclasses import replace

import numpy as np

from track import obj_to_kn5, songstructures

# The Blender cross section includes both snow aprons. X ±20 m is the barrier line.
RADIUS = 20.
BAY = ("liner", "cliff", "icicle", "glass", "socket", "trim")
MOUTH = ("face", "teeth", "collar")
MARKER = ("gate", "beacon")


def _section(x, y, at, deck, edges):
    """Warp a nominal cave section to the two barrier lines at each vertex. Pure."""
    if edges is None:
        return x, y
    left, right = (np.interp(at, deck.distance, side) for side in edges)
    # Keep the sign and the recessed lights rigid over the road. Stretch the wings
    # independently so a narrower apron on one side never shifts the centre.
    change = np.where(x < 0, left, right)-RADIUS
    lateral = x + np.sign(x)*change*np.clip((abs(x)-3.2)/(RADIUS-3.2), 0., 1.)
    # On a narrow apron, compress the outer cliff beyond the liner, keeping
    # the hanging ice away from a neighbouring return leg on a hairpin.
    room = np.where(x < 0, left, right)-np.interp(at, deck.distance, deck.rim)
    lateral -= np.sign(x)*np.maximum(0., abs(x)-22.)*np.clip(1.-room/12., 0., 1.)
    # Long folds across the entire passage keep both ends of a bay welded to its neighbours.
    crest = .22*np.sin(at/29.)+.15*np.cos(at/11.)
    return lateral, y+np.maximum(0., y-14.)*crest


def _fit(deck, edges, stations, scale, roles, materials, suffix=""):
    """Bend one set of cave shells or fittings along the supplied deck stations."""
    nodes = []
    for role in roles:
        verts, faces = songstructures._parts("glacier")[role]
        x, y, z = verts["pos"].astype(float).T
        name = "nocol_live_" if edges is None else "nocol_glacier_"
        name += role+suffix
        if role == "glass":
            name = "nocol_music_tunnel_lit_lamps"
        # Limit the size of the culling volume to eight 18 m bays.
        for start in range(0, len(stations), 8):
            at = stations[start:start+8, None]-z*scale
            mid, right, up = deck.frame(at)
            lateral, height = _section(x, y, at, deck, edges)
            points = mid+lateral[..., None]*right+height[..., None]*up
            uv = np.tile(verts["uv"]*[1., -1.], (len(mid), 1))
            if edges is not None and role in ("liner", "cliff"):
                # The veins run through several bays instead of repeating at every joint.
                uv[:, 0] += (at/31.+z/18.).ravel()
            winding = faces if scale>0 else faces[:, ::-1]
            indices = winding+(np.arange(len(mid))*len(x))[:, None, None]
            label = name if not start else f"{name}_at_{start}"
            batch = obj_to_kn5.mesh_nodes(label, materials[role], True, points.reshape(-1, 3), uv,
                                           indices.reshape(-1, 3))
            for node in batch:
                node.cast_shadows = 0
            nodes.extend(batch)
            if role == "liner" and edges is not None:
                # The stock collision panel would block the snow apron. The two-sided
                # cave skin catches airborne cars beyond the existing perimeter WALL.
                for node in batch:
                    triangles = node.indices.reshape(-1, 3)
                    both = np.concatenate((triangles, triangles[:, ::-1])).ravel()
                    nodes.append(replace(node, name=node.name.replace(name, "1WALL_music_tunnel"),
                                         renderable=0, indices=both))
    return nodes


def fan_offset(half):
    """Shaft offset from the deck centre for a road half-width in metres. Pure."""
    # Keep a metre between the 1.9 m duct and lamp, even at the narrow end
    # of a taper. On wide roads follow the inner lanes until the roof drops.
    return np.minimum(7.7, 4.+.25*half)


def fans(deck, at, materials, *, single=False):
    """Pair rigid jets outside the lamp rows, or centre one reusable live assembly."""
    # The source contains the complete 18 m bay. The impeller is recessed
    # 41 cm inside the forward end of the duct.
    roles = {tag: tag for tag in ("cowl", "baffle", "grille", "signal", "fan_rotor", "fan_tip")}
    mid, right, up = deck.frame(at)
    if not single:
        offset = fan_offset(np.interp(at, deck.distance, deck.width))[:, None]*right
        mid = np.stack((mid-offset, mid+offset), axis=1).reshape(-1, 3)
        right, up = np.repeat(right, 2, axis=0), np.repeat(up, 2, axis=0)
    sites = zip(mid, right, up)
    return songstructures.fan_assemblies(sites, "glacier", materials, roles,
                                         np.array([5.45, 7.53, -7.46]), np.array([5.45, 0., -9.]))


def build(deck, layout, materials, field):
    """Place the continuous cave and mirrored mouths along the banked deck."""
    stations, spans = layout
    edges = deck.rim + np.broadcast_to(field, (len(deck.width), 2)).T
    if not spans:
        return []
    start, end = stations[np.asarray(spans)].T
    bays = stations[np.concatenate([np.arange(a, b) for a, b in spans])]
    pitch = stations[1]-stations[0]
    mounts = np.concatenate([stations[a+1:b-1:4] for a, b in spans])
    nodes = fans(deck, mounts+pitch/2, materials)
    nodes += _fit(deck, edges, bays, pitch/18., BAY, materials)
    nodes += _fit(deck, edges, start, 1., MOUTH, materials, "_entry")
    nodes += _fit(deck, edges, end, -1., MOUTH, materials, "_exit")
    nodes += _fit(deck, edges, np.column_stack((start, end)).ravel(), 1., MARKER, materials)
    return nodes


def kit(deck, materials):
    """One reusable 18 m passage and both mouth orientations for the live road."""
    at = np.array([9.])
    marker = _fit(deck, None, at, 1., MARKER, materials)
    return (_fit(deck, None, np.array([0.]), 1., BAY, materials),
            _fit(deck, None, at, 1., MOUTH, materials)+marker,
            _fit(deck, None, at, -1., MOUTH, materials)+marker)
