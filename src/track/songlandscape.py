"""Shared terrain sampling and placement of visual Blender assemblies in Circuit basins."""
import numpy as np
from PIL import Image

from track import kn5, obj_to_kn5, songscenery, songstructures


def resize(values, shape):
    """Bicubic field from values at the requested row and column count. Pure."""
    return np.asarray(Image.fromarray(values.astype("f", copy=False)).resize(shape[::-1], Image.Resampling.BICUBIC))


def embed(points, foot, x, z, y, depth=.25):
    """Extend every foot ring in float32 points beneath its local terrain cell by depth metres."""
    i = np.searchsorted(x, points[:, foot, 0])
    j = np.searchsorted(z, points[:, foot, 2])
    floor = np.minimum.reduce([y[j+dz, i+dx] for dz in (-1, 0) for dx in (-1, 0)])
    points[:, foot, 1] = np.minimum(points[:, foot, 1], floor-depth)


def instances(name, material, points, uv, faces):
    """KN5 nodes for transformed copies of one mesh with its glTF UVs. Pure."""
    count, size, _ = points.shape
    triangles = faces+(np.arange(count)*size)[:, None, None]
    coords = np.broadcast_to(uv, (count, size, 2)).reshape(-1, 2)*[1., -1.]
    nodes = obj_to_kn5.mesh_nodes("nocol_"+name, material, True, points.reshape(-1, 3),
                                  coords, triangles.reshape(-1, 3))
    for node in nodes:
        node.cast_shadows = 0
    return nodes


def write_library(ext, world, asset, prefix):
    """Write one copy of each world model from asset for CSP's prefix filters, with a shared atlas."""
    root = kn5.Node(1, asset, 1, matrix=tuple(np.eye(4).ravel()))
    name = "music_"+asset
    sheet = name+".png"
    paint = [songscenery._light_material(name, (.68, .69, .74), sheet, lit=True)]
    parts = songstructures._parts(asset)
    roles = [role for role in parts if role.startswith(world+"_")]
    for role in roles:
        verts, faces = parts[role]
        glow = role.endswith("_glow")
        if glow and len(paint) == 1:
            paint.append(songscenery._light_material(name+"_glow", (3.5, 3.5, 3.5), sheet, lit=True))
        mesh = prefix+"_"+role+("" if glow else "_body")
        root.children.extend(instances(mesh, int(glow), verts["pos"][None], verts["uv"], faces))
    texture = songstructures.diffuse_texture(asset, roles[0], sheet)
    kn5.write(ext/("map2lap_"+asset+".kn5"), [texture], paint, root)


def _spread(x, z, cells, count, rng):
    """Cover both banks without leaving long empty stretches in one song's random draw."""
    # Thin the candidate pool first. Eight candidates per placement keep it irregular
    # without letting dense patches claim all the plants or ice on a long lap.
    pool = rng.choice(cells, min(len(cells), 8*count), replace=False)
    j, i = np.unravel_index(pool, (len(z), len(x)))
    distance = np.full(len(pool), np.inf)
    chosen = []
    for _ in range(min(count, len(pool))):
        k = np.argmax(distance)
        chosen.append(k)
        distance = np.minimum(distance, (x[i]-x[i[k]])**2+(z[j]-z[j[k]])**2)
    return j[chosen], i[chosen]


def scatter(x, z, y, clearance, rng, asset, role, material, count, low, high, size, *,
            world=None, face_road=False, foot=None, variants=1):
    """Scatter one Blender role within a band of road distances and the terrain bounds."""
    verts, faces = songstructures._parts(asset)[role]
    a, b, c = verts["pos"].T
    radius = np.hypot(a, c).max()*size
    border = np.minimum(np.minimum(x-x[0], x[-1]-x), np.minimum(z-z[0], z[-1]-z)[:, None])
    # _corridor samples radial distances at least 90 m beyond the pit envelope.
    # Only larger pieces need the diagonal allowance for the axis-aligned distant grid.
    # Leave the widest garage wall and a sample interval inside the 50 m reserve.
    safe = radius+50.
    if safe > 130.:
        safe *= np.sqrt(2.)
    cells = np.flatnonzero((clearance > max(low, safe)) &
                           (clearance < high) & (border > radius))
    if not len(cells):
        return []
    j, i = _spread(x, z, cells, count, rng)
    angle = rng.uniform(-np.pi, np.pi, len(i))
    if face_road:
        # Keep a little variation while showing the driver the broad face of the module.
        dz, dx = np.gradient(clearance, z, x)
        angle = np.arctan2(-dx[j, i], dz[j, i])+.1*angle
    scale = rng.uniform(.5, 1., (len(i), 1))*size
    cos, sin = np.cos(angle[:, None])*scale, np.sin(angle[:, None])*scale
    height = rng.uniform(.74, 1.24, scale.shape)*scale
    if variants > 1:
        # Split the silhouettes of adjacent outcrops without enlarging their reserved footprints.
        a = a*rng.uniform(.55, 1., scale.shape)
        c = c*rng.uniform(.58, 1., scale.shape)
        b = b*(1.+rng.uniform(-.31, .31, scale.shape)*np.sin(a/5.+c/7.))
    points = np.stack((x[i, None]+cos*a-sin*c, y[j, i, None]+height*b,
                       z[j, None]+sin*a+cos*c), axis=2).astype("f")
    # Most assemblies reserve the lowest 1% of the sheet for the buried ring.
    embed(points, verts["uv"][:, 1] > .99 if foot is None else foot, x, z, y)
    name = (world or asset)+"_"+role
    if variants == 1:
        return instances(name, material, points, verts["uv"], faces)
    nodes = []
    for k in range(min(variants, len(i))):
        nodes += instances(f"{name}_{k}", material+k, points[k::variants], verts["uv"], faces)
    return nodes
