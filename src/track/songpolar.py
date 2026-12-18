"""Snowbound landmarks shared by installed and streamed Ice drives."""
from functools import lru_cache

import numpy as np

from track import kn5, obj_to_kn5, songlandscape, songorbit, songscenery, songstructures


MODELS = ("station", "geyser", "freighter", "lake")
# Match the Blender material slots. The moving parts share the base's local origin.
EXTRAS = {"station": ("dish",), "geyser": ("geyser_water", "spray"),
          "freighter": ("freighter_water",), "lake": ("lake_water",)}


@lru_cache(maxsize=4)
def radius(name):
    """Horizontal clearance including the snow skirt, in Blender metres."""
    parts = songstructures._parts("polar")
    p = np.concatenate([parts[tag][0]["pos"] for tag in (name, *EXTRAS[name])])
    return float(np.hypot(p[:, 0], p[:, 2]).max())


def paint():
    """Shared paint, feathered shoreline and transparent ice spray for the polar collection."""
    alloy = "music_polar.png"
    mist = "music_plume.png"
    lake = "music_firn.png"
    materials = [songscenery._light_material("polar_hull", (.62, .68, .78), alloy, lit=True),
                 songscenery._light_material("polar_windows", (2.31, 2.45, 2.64), alloy),
                 songscenery._light_material("polar_lake", (.4, 1.03, 1.79), lake, lit=True),
                 songscenery._light_material("polar_steam", (.53, .78, 1.03), mist)]
    materials[2].blend = materials[3].blend = 1
    return materials, [songstructures.diffuse_texture("polar", "station", alloy),
                       songstructures.diffuse_texture("polar", "lake_water", lake),
                       songstructures.diffuse_texture("polar", "spray", mist)]


def assembly(name, first, number=0):
    """Build the local meshes and shafts from the named Blender collection."""
    nodes = []
    slots = {name+"_lit": 1, name+"_water": 2, "spray": 3}
    for tag in (name, name+"_lit", *EXTRAS[name]):
        v, f = songstructures._parts("polar")[tag]
        slot = slots.get(tag, 0)
        parts = obj_to_kn5.mesh_nodes("nocol_"+tag, first+slot, True, v["pos"], v["uv"]*[1., -1.], f,
                                       normals=v["normal"])
        for part in parts:
            part.cast_shadows = 0
            part.transparent = int(slot >= 2)
        if tag in ("dish", "spray"):
            label = "RADAR" if tag == "dish" else "PLUME"
            nodes.append(kn5.Node(1, f"M2L_{label}_{number}", 1, matrix=tuple(np.eye(4).ravel()), children=parts))
        else:
            nodes.extend(parts)
    return nodes


def basin(x, z, y, clearance, seed, first):
    """Level isolated pads in y beyond the road, facing each facade towards the nearest road."""
    rng = songorbit._random(seed, "outposts")
    cell = np.hypot(x[1]-x[0], z[1]-z[0])
    # Reserve one cell diagonal beyond the skirt and keep the original 60 m road corridor.
    safe = max(map(radius, MODELS))+cell
    cells = np.flatnonzero((clearance > 60.+safe) & (clearance < 121.+safe))
    if not len(cells):
        return [], []
    # Spread one example of each landmark across the basin. Long roads can
    # carry a second station and vent without repeating the wreck.
    row, col = songlandscape._spread(x, z, cells, 6, rng)
    dz, dx = np.gradient(clearance, z, x)
    nodes, sites = [], []
    for j, i in zip(row, col):
        key = MODELS[len(nodes)%len(MODELS)]
        a, b = x[i], z[j]
        if any(np.hypot(a-p, b-q) < 280. for p, q, _ in sites):
            continue
        r = radius(key)
        sites.append((a, b, r))
        distance = np.hypot(x-a, z[:, None]-b)
        weight = np.clip((r+cell+28.-distance)/28., 0., 1.)
        level = y[j, i]
        y += (level-y)*weight**2*(3.-2.*weight)*(clearance > 60.)
        # Blender front is local +Z in the exported model.
        angle = np.arctan2(-dx[j, i], -dz[j, i])
        c, s = np.cos(angle), np.sin(angle)
        matrix = (c, 0., -s, 0., 0., 1., 0., 0., s, 0., c, 0., a, level, b, 1.)
        number = len(nodes)
        nodes.append(kn5.Node(1, f"M2L_POLAR_{key}_{number}", 1, matrix=matrix,
                              children=assembly(key, first, number)))
    return nodes, sites


def live_sites(stations, free, covered, rng):
    """Reserve level sections between tunnels before scattering the smaller ice formations."""
    # A strip on a bend can be narrower at the bow than at the centre.
    # Require the entire circle, plus a ledge behind the wall, along the full hull.
    cursor = 115.
    for number in range(12):
        name = MODELS[number%len(MODELS)]
        r = radius(name)
        offset = r+7.
        valid = (~covered[:, None]) & (free > offset+r)
        count = np.cumsum(~valid, axis=0)
        lo, hi = np.searchsorted(stations, [stations-r-12., stations+r+12.])
        fits = count[lo] == count[np.minimum(len(stations)-1, hi)]
        choices = np.flatnonzero(fits.any(axis=1) & (stations >= cursor) & (stations < stations[-1]-r-36.))
        if not len(choices):
            break
        i = choices[0]
        side = int(rng.choice(np.flatnonzero(fits[i])))
        sign = 2*side-1
        covered[lo[i]:hi[i]] = True
        yield i, name, sign, offset, 0., 1., 1., 1., -sign*np.pi/2, r
        cursor = stations[i]+rng.uniform(310., 615.)
