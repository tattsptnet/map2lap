"""Build the Alpine pass's trees from Poly Haven's scans: blender -b --disable-autoexec -P tools/data/music/build_alpine_trees.py -- SCANS [names]

SCANS: a folder with a folder per scan (TREES): its 2K .blend and textures/ from polyhaven.com.
A scan has up to two million triangles. Each tree becomes assets/alpine-trees/<name>.glb with two detail levels (finest
first) that share one atlas, which scenery.treefx turns into a TreeFX model:

- Foliage of many small leaves or twigs is gathered into clusters (k-means over whole leaves), small ones for the first
  level and larger ones for the second. Every cluster becomes two crossed cards that lie in its own main plane and along
  its own main axis, so the crown keeps the scan's outline and gaps. A card shows one of two real clusters of that tree,
  rendered face on and from its side.
- A scan whose twigs are cards already (cards=True) keeps them; its second level has every other one, larger.
- Branches are tubes along the scan's own, a trunk that forks is the scan's mesh thinned out; both wear its bark.
- Beyond the second level CSP shows its own picture of the tree. Crossed quads with a photo of the scan looked half black,
  half bright there.

Atlas quadrants (rows from the top): A clusters of the first level or the scan's twigs, C clusters of the second, right half bark (D trunk above, bark below) between transparent gutters. glTF axes: +Y up, metres, the foot at the origin.
"""
from math import radians
from pathlib import Path
import sys
import tempfile

import bpy
import numpy as np

ROOT = Path(__file__).resolve().parents[3]
TARGET = ROOT/"assets/alpine-trees"
ATLAS, QUAD, CARD = 2048, 1024, 512
DEPTH = 1.25
BARK = (116, 102, 88)       # mean sRGB of every bark: the scans' raw ones turn black under the crown's shade in AC
# Each tree: the scan's folder, the object whose shape counts and the one whose foliage is photographed, the scan's texture
# names by what a material's name contains, height in m it is brought to, clusters of both levels, branches of both levels,
# triangles of a forked trunk, the mean colour of its foliage (sRGB; the scans' raw leaves are far darker than AC's light
# expects) and its atlas in px: the forest wears dozens of atlases and stands 34 m from the road, the few pasture trees
# fill the view.
FIR = {"twig": "fir_tree_01_twig", "bark": "fir_tree_01_bark", "dead": "fir_tree_01_bark"}
YOUNG = {"twigs": "fir_sapling_medium_twigs", "branches": "fir_sapling_medium_branches", "dead": "fir_sapling_medium_branches"}
GREEN = (56, 72, 35)
TREES = {
    "alpine_fir": dict(scan="fir_tree_01", shape="fir_tree_01_a_LOD2", photo="fir_tree_01_a_LOD0", height=26., clusters=(1700, 300),
                       branches=(90, 24), trunk=(400, 80), textures=dict(FIR, trunk="fir_tree_01_trunk_a"), colour=GREEN,
                       atlas=1024, seed=31),
    "alpine_firb": dict(scan="fir_tree_01", shape="fir_tree_01_b_LOD2", photo="fir_tree_01_b_LOD0", height=21., clusters=(1300, 240),
                        branches=(90, 24), trunk=(400, 80), textures=dict(FIR, trunk="fir_tree_01_trunk_b"), colour=GREEN,
                        atlas=1024, seed=47),
    "alpine_spruce": dict(scan="fir_sapling_medium", shape="fir_sapling_medium_a_LOD2", cards=True, height=13., branches=(79, 20),
                          trunk=(0, 0), textures=YOUNG, colour=GREEN, atlas=1024, seed=59),
    "alpine_spruceb": dict(scan="fir_sapling_medium", shape="fir_sapling_medium_b_LOD2", cards=True, height=11., branches=(49, 20),
                           trunk=(0, 0), textures=YOUNG, colour=GREEN, atlas=1024, seed=61),
    # The old pasture trees: a broad crown on several trunks, and a smaller one with round leaves.
    "alpine_maple": dict(scan="jacaranda_tree", shape="jacaranda_tree_LOD1", photo="jacaranda_tree_LOD1", height=17., clusters=(3900, 1500),
                         branches=(50, 18), forked=(2400, 420), trunk=(3000, 500), textures={"leaves": "jacaranda_tree_leaves",
                         "branches": "jacaranda_tree_branches", "trunk": "jacaranda_tree_trunk"}, colour=(62, 81, 33),
                         atlas=2048, cover=.74, seed=83),
    "alpine_ash": dict(scan="tree_small_02", shape="tree_small_02_LOD1", photo="tree_small_02_LOD1", height=13., clusters=(3000, 1100),
                       branches=(260, 40), trunk=(2000, 400), textures={"leaves": "tree_small_02_leaves",
                       "branches": "tree_small_02_branch", "trunk": "tree_small_02"}, colour=(66, 85, 38), atlas=2048, cover=.8, seed=97),
}
FOLIAGE = ("twig", "leaves")


# ---------------------------------------------------------------- the scan

def read(name):
    """An object of the open scan as arrays: (points, triangles, uv per triangle corner, material name per triangle, object)."""
    mesh = bpy.data.objects[name].data
    mesh.calc_loop_triangles()
    count = len(mesh.loop_triangles)
    points = np.empty(len(mesh.vertices)*3, "f")
    mesh.vertices.foreach_get("co", points)
    triangles, loops, slot = np.empty(count*3, "i"), np.empty(count*3, "i"), np.empty(count, "i")
    mesh.loop_triangles.foreach_get("vertices", triangles)
    mesh.loop_triangles.foreach_get("loops", loops)
    mesh.loop_triangles.foreach_get("material_index", slot)
    # Newer scans keep their UVs in plain attributes; of several, each material uses the one that varies on its faces.
    layers = []
    for attribute in mesh.attributes:
        if attribute.domain == "CORNER" and attribute.data_type in ("FLOAT2", "FLOAT_VECTOR"):
            size, key = (2, "vector") if attribute.data_type == "FLOAT2" else (3, "vector")
            values = np.empty(len(mesh.loops)*size, "f")
            attribute.data.foreach_get(key, values)
            layers.append(values.reshape(-1, size)[loops, :2].reshape(-1, 3, 2))
    names = [m.name for m in mesh.materials]
    uv = np.zeros((count, 3, 2), "f")
    for k in np.unique(slot):
        here = slot == k
        best = max(layers, key=lambda layer: min(1., np.ptp(layer[here], axis=(0, 1)).min()))
        uv[here] = best[here]
    return points.reshape(-1, 3), triangles.reshape(-1, 3), uv, np.array(names)[slot]


def kind_of(spec, material):
    """The key of spec's textures that a scan material's name belongs to: the longest one it contains. Pure."""
    tail = material.removeprefix(spec["scan"])
    return max((key for key in spec["textures"] if key in tail), key=len)


def islands(triangles, count):
    """The connected piece each triangle belongs to (the lowest vertex index in it). Pure."""
    label = np.arange(count)
    while True:
        low = label[triangles].min(axis=1)
        new = label.copy()
        for k in range(3):
            np.minimum.at(new, triangles[:, k], low)
        new = new[new]
        if (new == label).all():
            return label[triangles[:, 0]]
        label = new


def gather(points, count, rng):
    """k-means: (centres, the centre of each point). Pure given rng."""
    points = points.astype("f")
    centres = points[rng.choice(len(points), count, replace=False)]

    def nearest(p):
        square = (centres**2).sum(axis=1)
        return np.concatenate([(square-2.*(part@centres.T)).argmin(axis=1)
                               for part in np.array_split(p, max(1, len(p)*count//50_000_000))])
    sample = points[rng.choice(len(points), min(len(points), 40*count), replace=False)]
    for _ in range(9):
        own = nearest(sample)
        total = np.bincount(own, minlength=count)
        for k in range(3):
            centres[:, k] = np.where(total > 0, np.bincount(own, sample[:, k], count)/np.maximum(total, 1), centres[:, k])
    return centres, nearest(points)


def frame(points, stem):
    """A cluster's middle, axes (rows: along, across, normal) and half extents along them. The first axis points away
    from stem and the normal up, so that cards of all clusters show their photo the same way round. Pure."""
    middle = points.mean(axis=0)
    _, _, axes = np.linalg.svd(points-middle, full_matrices=False)
    if axes[0]@(middle-stem) < 0:
        axes[0] *= -1.
    if axes[2][2] < 0:
        axes[2] *= -1.
    axes[1] = np.cross(axes[2], axes[0])
    local = (points-middle)@axes.T
    low, high = np.percentile(local, 2, axis=0), np.percentile(local, 98, axis=0)
    return middle+((low+high)/2.)@axes, axes, np.maximum((high-low)/2., .02)


# ---------------------------------------------------------------- pictures

def stage():
    """An empty scene that shows colours evenly: an overcast sky for the folds' own shade, transparent film."""
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj)
    scene = bpy.data.scenes.new("stage")
    bpy.context.window.scene = scene
    scene.render.engine = "CYCLES"
    scene.cycles.samples = 48
    scene.cycles.transparent_max_bounces = 48
    scene.cycles.use_denoising = True
    scene.render.film_transparent = True
    scene.render.resolution_percentage = 100
    scene.view_settings.view_transform = "Standard"
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGBA"
    world = bpy.data.worlds.new("sky")
    world.use_nodes = True
    world.node_tree.nodes["Background"].inputs[0].default_value = (1., 1., 1., 1.)
    scene.world = world
    sun = bpy.data.objects.new("sun", bpy.data.lights.new("sun", "SUN"))
    sun.data.energy, sun.data.angle = 1.2, radians(40.)
    sun.rotation_euler = (radians(25.), radians(-15.), 0.)
    scene.collection.objects.link(sun)
    return scene


def picture_file(folder, name, suffix):
    """The path of a scan's 2K texture: PNG, or JPG where the scan has that."""
    return str(next(folder.glob(f"textures/{name}_{suffix}_2k.[pj][np]g")))


def material(folder, texture, foliage):
    """A matt material that shows a scan texture, with its alpha for foliage."""
    mat = bpy.data.materials.new(texture)
    mat.use_nodes = True
    nodes, links = mat.node_tree.nodes, mat.node_tree.links
    bsdf = nodes["Principled BSDF"]
    bsdf.inputs["Roughness"].default_value = .9
    for suffix, socket in (("diff", "Base Color"), *([("alpha", "Alpha")] if foliage else [])):
        node = nodes.new("ShaderNodeTexImage")
        node.image = bpy.data.images.load(picture_file(folder, texture, suffix), check_existing=True)
        if suffix == "alpha":
            node.image.colorspace_settings.name = "Non-Color"
        links.new(node.outputs["Color"], bsdf.inputs[socket])
    return mat


def show(scene, points, triangles, uv, kinds, mats):
    """An object of separate triangles in the stage."""
    mesh = bpy.data.meshes.new("part")
    corners = points[triangles].reshape(-1, 3).astype("f")
    count = len(triangles)
    mesh.vertices.add(count*3)
    mesh.vertices.foreach_set("co", corners.ravel())
    mesh.loops.add(count*3)
    mesh.loops.foreach_set("vertex_index", np.arange(count*3, dtype="i"))
    mesh.polygons.add(count)
    mesh.polygons.foreach_set("loop_start", np.arange(count, dtype="i")*3)
    names = list(mats)
    for name in names:
        mesh.materials.append(mats[name])
    slot = np.zeros(count, "i")
    for k, name in enumerate(names):
        slot[kinds == name] = k
    mesh.polygons.foreach_set("material_index", slot)
    mesh.uv_layers.new(name="UVMap").data.foreach_set("uv", uv.reshape(-1, 2).astype("f").ravel())
    mesh.update(calc_edges=True)
    obj = bpy.data.objects.new("part", mesh)
    scene.collection.objects.link(obj)
    return obj


def picture(scene, path, middle, right, up, half, size):
    """Render what lies half metres around middle, right and up being the picture's axes: RGBA rows from the top."""
    from mathutils import Matrix
    back = np.cross(right, up)
    cam = bpy.data.objects.new("camera", bpy.data.cameras.new("camera"))
    cam.data.type, cam.data.ortho_scale, cam.data.clip_end = "ORTHO", 2.*half, 400.
    place = np.eye(4)
    place[:3, 0], place[:3, 1], place[:3, 2], place[:3, 3] = right, up, back, np.asarray(middle)+back*100.
    cam.matrix_world = Matrix(place.tolist())
    scene.collection.objects.link(cam)
    scene.camera = cam
    scene.render.resolution_x = scene.render.resolution_y = size
    scene.render.filepath = str(path)
    bpy.ops.render.render(write_still=True)
    image = bpy.data.images.load(str(path), check_existing=False)
    pixels = np.empty(size*size*4, "f")
    image.pixels.foreach_get(pixels)
    bpy.data.images.remove(image)
    bpy.data.objects.remove(cam)
    return pixels.reshape(size, size, 4)[::-1].copy()


def halved(rgba):
    """Half size with premultiplied alpha, so edges keep their colour. Pure."""
    h, w = rgba.shape[:2]
    alpha = rgba[..., 3:]
    colour = (rgba[..., :3]*alpha).reshape(h//2, 2, w//2, 2, 3).mean(axis=(1, 3))
    alpha = alpha.reshape(h//2, 2, w//2, 2, 1).mean(axis=(1, 3))
    return np.concatenate((colour/np.maximum(alpha, 1e-6), alpha), axis=-1)


def solid(rgba):
    """The colour runs on into transparent pixels from the nearest ones, so no dark rim shows in smaller mips. Pure."""
    colour, weight = rgba[..., :3]*rgba[..., 3:], rgba[..., 3:].copy()
    levels = [(colour, weight)]
    while len(levels[-1][0]) > 1:
        c, w = levels[-1]
        n = len(c)//2
        levels.append((c.reshape(n, 2, n, 2, 3).sum(axis=(1, 3)), w.reshape(n, 2, n, 2, 1).sum(axis=(1, 3))))
    filled = levels[-1][0]/np.maximum(levels[-1][1], 1e-6)
    for c, w in levels[-2::-1]:
        filled = filled.repeat(2, axis=0).repeat(2, axis=1)
        filled = np.where(w > .05, c/np.maximum(w, 1e-6), filled)
    return np.concatenate((filled, rgba[..., 3:]), axis=-1)


def toned(rgba, target):
    """rgba with the mean colour of its green pixels brought to target (sRGB bytes) and their light and shade deepened by
    DEPTH: the stage is lit evenly, so a card would read as one flat leaf. Pure."""
    green = (rgba[..., 3] > .5) & (rgba[..., 1] > rgba[..., 0])
    mean = rgba[green][:, :3].mean(axis=0)
    # Wood keeps its own colour; the bark quadrant is not toned either.
    leaf = np.clip((rgba[..., 1:2]-rgba[..., :1])*25.+.5, 0., 1.)
    out = rgba.copy()
    out[..., :3] = np.clip(rgba[..., :3]*(1.+leaf*(np.array(target)/255./np.maximum(mean, 1e-3)-1.)), 0., 1.)
    light = out[..., :3].mean(axis=-1, keepdims=True)/max(np.mean(target)/255., 1e-3)
    out[..., :3] = np.clip(out[..., :3]*(1.+leaf*(np.clip(light, .35, 2.2)**(DEPTH-1.)-1.)), 0., 1.)
    return out


# ---------------------------------------------------------------- the model

CORNERS = {"A": (0., 0.), "C": (0., .5)}


def cards(frames, quadrant, shown, rng):
    """Two crossed cards per cluster: (points, faces, uv in the atlas). frames: gathered clusters; shown: the frames of the
    two photographed ones with the half size of their pictures. Pure given rng."""
    points, faces, uvs = [], [], []
    ou, ov = CORNERS[quadrant]
    for middle, axes, extent in frames:
        k = rng.integers(2)
        (_, _, photo_extent), half = shown[k]
        # The photo keeps its own proportions along the branch and across it; its scale is this cluster's.
        for row, (second, other) in enumerate(((1, 2), (2, 1))):
            along = half*extent[0]/photo_extent[0]
            across = half*np.clip(extent[second]/photo_extent[second], .7*extent[0]/photo_extent[0], 1.5*extent[0]/photo_extent[0])
            base = len(points)
            for a, b in ((-1., -1.), (1., -1.), (1., 1.), (-1., 1.)):
                # Slightly roofed, so a card never vanishes when seen along its plane.
                bend = -.10*extent[0]*a*a if row == 0 else 0.
                points.append(middle+axes[0]*a*along+axes[second]*b*across+axes[other]*bend)
                inset = 3./ATLAS
                uvs.append((ou+k*.25+inset+(.25-2*inset)*(a+1.)/2., ov+row*.25+inset+(.25-2*inset)*(1.-b)/2.))
            faces.append((base, base+1, base+2, base+3))
    return points, faces, uvs


def tube(cloud, sections, sides, stem=0., ground=0.):
    """A branch's points as a tapering tube along its main axis, thick end first: (triangle corners, uv in 0..1). stem: the
    tree's height if this is its trunk, which then reaches down to ground. Pure."""
    middle = cloud.mean(axis=0)
    _, _, axes = np.linalg.svd(cloud-middle, full_matrices=False)
    axes[2] = np.cross(axes[0], axes[1])
    along = (cloud-middle)@axes[0]
    edges = np.linspace(along.min(), along.max()+1e-6, sections+1)
    place = np.searchsorted(edges, along, side="right")-1
    centres, widths = [], []
    for k in range(sections):
        here = cloud[place == k]
        if len(here) > 2:
            centre = here.mean(axis=0)
            off = here-centre
            centres.append(centre)
            widths.append(np.linalg.norm(off-np.outer(off@axes[0], axes[0]), axis=1).mean())
    if len(centres) < 2:
        return np.zeros((0, 3, 3)), np.zeros((0, 3, 2))
    centres, widths = np.array(centres), np.array(widths)
    # The slices' middles stop half a slice short of both ends.
    centres[0] += axes[0]*(along.min()-(centres[0]-middle)@axes[0])
    centres[-1] += axes[0]*(along.max()-(centres[-1]-middle)@axes[0])
    if widths[-1] > widths[0]:
        centres, widths = centres[::-1], widths[::-1]
        axes[1] *= -1.                  # the faces keep looking outward
    if stem:
        # The scans of young trees have a stem of 1/100 of their height, which is under a pixel from the road. It also
        # starts at the needles' ground, not at the foot.
        widths = np.maximum(widths, np.linspace(stem/90., stem/400., len(widths)))
        centres[0, 2] = min(centres[0, 2], ground)
    widths = np.minimum.accumulate(widths)
    widths[-1] *= .4
    turn = np.linspace(0., 2.*np.pi, sides+1)
    ring = np.outer(np.cos(turn), axes[1])+np.outer(np.sin(turn), axes[2])
    rings = centres[:, None]+ring[None]*widths[:, None, None]
    corners, uv = [], []
    for k in range(len(rings)-1):
        for n in range(sides):
            # The bark is mirrored from section to section, so it never leaves its place in the atlas.
            v0, v1 = float(k % 2), float((k+1) % 2)
            square = ((k, n, v0), (k, n+1, v0), (k+1, n+1, v1), (k+1, n, v1))
            for pick in ((0, 1, 2), (0, 2, 3)):
                corners.append([rings[square[c][0], square[c][1]] for c in pick])
                uv.append([(square[c][1]/sides, square[c][2]) for c in pick])
    return np.array(corners), np.array(uv)


def thinned(points, triangles, uv, target):
    """A forked trunk's mesh with about target triangles: (triangle corners, uv in 0..1)."""
    used, index = np.unique(np.round(points[triangles].reshape(-1, 3), 4), axis=0, return_inverse=True)
    mesh = bpy.data.meshes.new("trunk")
    mesh.from_pydata(used.tolist(), [], index.reshape(-1, 3).tolist())
    mesh.uv_layers.new(name="UVMap")
    if len(mesh.polygons) == len(triangles):
        mesh.uv_layers[0].data.foreach_set("uv", uv.reshape(-1, 2).astype("f").ravel())
    obj = bpy.data.objects.new("trunk", mesh)
    bpy.context.scene.collection.objects.link(obj)
    modifier = obj.modifiers.new("thin", "DECIMATE")
    modifier.ratio = min(1., target/len(mesh.polygons))
    thin = obj.evaluated_get(bpy.context.evaluated_depsgraph_get()).to_mesh()
    thin.calc_loop_triangles()
    corners = np.array([[thin.vertices[k].co[:] for k in t.vertices] for t in thin.loop_triangles])
    w = np.array([[thin.uv_layers[0].data[k].uv[:] for k in t.loops] for t in thin.loop_triangles])
    bpy.data.objects.remove(obj)
    return corners, w-np.floor(w.min(axis=1, keepdims=True)+1e-4)


def limbs(points, triangles, stem, step, count):
    """Limbs with all their forks as tubes: (triangle corners, uv in 0..1). stem: points of the trunk they grow from.

    Every vertex gets its way along the mesh from the trunk. Bands of step metres of that way are cut out; a band that
    falls into several connected parts has forked. Each part is joined to the one it grows out of, the count thickest
    are kept. Pure."""
    used, index = np.unique(triangles, return_inverse=True)
    index, p = index.reshape(-1, 3), points[used]
    edges = np.unique(np.sort(np.concatenate((index[:, :2], index[:, 1:], index[:, ::2])), axis=1), axis=0)
    a, b = edges.T
    length = np.linalg.norm(p[a]-p[b], axis=1)
    piece = np.zeros(len(p), "i")
    piece[index.ravel()] = np.repeat(islands(index, len(p)), 3)
    near = np.full(len(p), np.inf)
    for part in np.array_split(stem, max(1, len(stem)//50)):
        near = np.minimum(near, np.sqrt(((p[:, None]-part[None])**2).sum(axis=2)).min(axis=1))
    way = np.full(len(p), np.inf)
    first = np.lexsort((near, piece))
    way[first[np.unique(piece[first], return_index=True)[1]]] = 0.
    while True:
        new = way.copy()
        np.minimum.at(new, a, way[b]+length)
        np.minimum.at(new, b, way[a]+length)
        if np.array_equal(new, way):
            break
        way = new
    band = (way/step).astype(int)
    same = band[a] == band[b]
    label = np.arange(len(p))
    while True:
        new = label.copy()
        np.minimum.at(new, a[same], label[b[same]])
        np.minimum.at(new, b[same], label[a[same]])
        new = new[new]
        if np.array_equal(new, label):
            break
        label = new
    parts, own = np.unique(label, return_inverse=True)
    total = np.bincount(own)
    centre = np.column_stack([np.bincount(own, p[:, k])/total for k in range(3)])
    parent = np.full(len(parts), -1)
    for m, n in ((a[~same], b[~same]), (b[~same], a[~same])):
        up = band[m] < band[n]
        parent[own[n[up]]] = own[m[up]]
    child = np.flatnonzero(parent >= 0)
    along = np.zeros_like(centre)
    along[child] = centre[child]-centre[parent[child]]
    along /= np.maximum(np.linalg.norm(along, axis=1, keepdims=True), 1e-6)
    off = p-centre[own]
    off -= (off*along[own]).sum(axis=1, keepdims=True)*along[own]
    radius = np.bincount(own, np.linalg.norm(off, axis=1))/total
    root = parent < 0
    radius[root] = 0.
    for c in child[root[parent[child]]]:
        radius[parent[c]] = max(radius[parent[c]], radius[c])
    corners, uv = [], []
    for c in child[np.argsort(-radius[child])[:count]]:
        m, axis = parent[c], along[c]
        side = np.cross(axis, [0., 0., 1.] if abs(axis[2]) < .9 else [1., 0., 0.])
        side /= np.linalg.norm(side)
        sides = 5 if radius[c] > .05 else 3
        turn = np.linspace(0., 2.*np.pi, sides+1)
        ring = np.outer(np.cos(turn), side)+np.outer(np.sin(turn), np.cross(axis, side))
        low, high = centre[m]+ring*max(radius[m], radius[c]), centre[c]+ring*radius[c]
        for n in range(sides):
            for pick in (((low, n, 0.), (low, n+1, 0.), (high, n+1, 1.)), ((low, n, 0.), (high, n+1, 1.), (high, n, 1.))):
                corners.append([r[k] for r, k, _ in pick])
                uv.append([(k/sides, v) for _, k, v in pick])
    return np.array(corners), np.array(uv)


def wood(points, triangles, uv, kinds, branches, trunk, forked=0):
    """The trunk and the largest branches: (points, triangles, uv in the atlas). branches: how many; trunk: triangles of a
    trunk that is its own mesh, 0 for a scan whose trunk is one of the branches; forked: how many half-metre sections of them
    where one piece of the scan holds a limb with all its forks, which no tube can follow."""
    result = []
    own = kinds == "trunk"
    if own.any():
        result.append((*thinned(points, triangles[own], uv[own], trunk), 0))
    rest = triangles[~own]
    piece = islands(rest, len(points))
    order = np.argsort(piece, kind="stable")
    groups = np.split(order, np.flatnonzero(np.diff(piece[order]))+1)
    clouds = [points[np.unique(rest[g])] for g in groups]
    # By the surface that shows: long and thick ones first; twigs are in the photos of the foliage.
    spread = [np.sort(np.ptp(c, axis=0)) for c in clouds]
    size = [s[2]*(s[0]+.02) for s in spread]
    tallest = max(s[2] for s in spread)
    largest = np.argsort(size)[::-1][:branches]
    if forked:
        stem = points[np.unique(triangles[own])]
        together = np.concatenate([groups[k] for k in largest])
        result.append((*limbs(points, rest[together], stem[::max(1, len(stem)//600)], .5, forked), 1))
        largest = []
    for k in largest:
        stem = not own.any() and spread[k][2] == tallest
        result.append((*tube(clouds[k], 14 if stem else 6 if branches > 30 else 4, 7 if stem else 3,
                             np.ptp(points[:, 2]) if stem else 0., points[:, 2].min()), 1))
    p = np.concatenate([a.reshape(-1, 3) for a, _, _ in result])
    w = [np.clip(v.reshape(-1, 2), .01, .99) for _, v, _ in result]
    # Away from the transparent parts of the atlas, also around its edge: small mips would cut holes into thin trunks.
    w = np.concatenate([np.column_stack((.62+.26*v[:, 0], .5+.25*band+.25*(1.-v[:, 1]))) for v, (_, _, band) in zip(w, result)])
    # Corners that share place and bark are one vertex: a mesh holds at most 65,535.
    rows, index = np.unique(np.round(np.column_stack((p, w)), 5), axis=0, return_inverse=True)
    return rows[:, :3], index.reshape(-1, 3), rows[:, 3:]


def twigs(points, triangles, uv, level, rng):
    """The scan's own twig cards; on the second level every other one, larger: (points, faces, uv in quadrant A). Pure
    given rng."""
    corners, w = points[triangles].copy(), uv
    if level:
        _, own = np.unique(islands(triangles, len(points)), return_inverse=True)
        total = np.bincount(own)
        middle = np.column_stack([np.bincount(own, corners[..., k].mean(axis=1))/total for k in range(3)])
        keep = (rng.random(len(total)) < .5)[own]
        corners, w = (middle[own][:, None]+(corners-middle[own][:, None])*1.35)[keep], uv[keep]
    w = w.reshape(-1, 2)
    p = corners.reshape(-1, 3)
    return p, [tuple(t) for t in np.arange(len(p)).reshape(-1, 3)], np.column_stack((.5*w[:, 0], .5*(1.-w[:, 1])))


def texture(folder, name, size, suffix="diff"):
    """A scan's texture at size = (rows, columns): RGB rows from the top."""
    image = bpy.data.images.load(picture_file(folder, name, suffix), check_existing=False)
    image.scale(size[1], size[0])
    pixels = np.empty(size[0]*size[1]*4, "f")
    image.pixels.foreach_get(pixels)
    bpy.data.images.remove(image)
    return pixels.reshape(*size, 4)[::-1, :, :3].copy()


def build(name, scans, scratch):
    """Turn one scan into its three detail levels and write its GLB."""
    spec, rng = TREES[name], np.random.default_rng(TREES[name]["seed"])
    folder = scans/spec["scan"]
    bpy.ops.wm.open_mainfile(filepath=str(folder/(spec["scan"]+".blend")), use_scripts=False)
    shape = read(spec["shape"])
    photo = read(spec["photo"]) if spec.get("photo", spec["shape"]) != spec["shape"] else shape
    parts = []
    for points, triangles, uv, names in (shape, photo):
        kinds = np.empty(len(names), "U12")
        for one in np.unique(names):
            kinds[names == one] = kind_of(spec, one)
        parts.append((points, triangles, uv, kinds))
    (points, triangles, uv, kinds), (near, near_triangles, near_uv, near_kinds) = parts
    scene = stage()
    foliage = [key for key in spec["textures"] if key.startswith(FOLIAGE)]
    mats = {key: material(folder, value, key in foliage) for key, value in spec["textures"].items()}
    leaf, near_leaf = np.isin(kinds, foliage), np.isin(near_kinds, foliage)
    ground = points[:, 2].min()
    size = spec["height"]/(points[:, 2].max()-ground)
    atlas = np.zeros((ATLAS, ATLAS, 4), "f")
    levels = []
    if spec.get("cards"):
        twig = spec["textures"][foliage[0]]
        leafage = np.concatenate((texture(folder, twig, (QUAD, QUAD)), texture(folder, twig, (QUAD, QUAD), "alpha")[..., :1]), axis=-1)
        atlas[:QUAD, :QUAD] = solid(toned(leafage, spec["colour"]))
        levels = [twigs(points, triangles[leaf], uv[leaf], level, rng) for level in range(2)]
    else:
        near_leaves = near[near_triangles].mean(axis=1)
        piece = islands(triangles[leaf], len(points))
        _, piece = np.unique(piece, return_inverse=True)
        total = np.bincount(piece)
        corners = points[triangles[leaf]]
        leaves = np.column_stack([np.bincount(piece, corners[..., k].mean(axis=1))/total for k in range(3)])
    for level, quadrant in enumerate(() if spec.get("cards") else "AC"):
        centres, own = gather(leaves, spec["clusters"][level], rng)
        own = own[piece]
        order = np.argsort(own, kind="stable")
        frames, ids = [], []
        for group in np.split(order, np.flatnonzero(np.diff(own[order]))+1):
            if len(group) < 3:
                continue
            cloud = corners[group].reshape(-1, 3)
            frames.append(frame(cloud, np.array([0., 0., cloud[:, 2].mean()-.5])))
            ids.append(own[group[0]])
        # Photograph two clusters of ordinary size with plenty of leaves.
        extent = np.array([f[2] for f in frames])
        filled = np.bincount(own, minlength=len(centres))[ids]/np.maximum(extent[:, 0]*extent[:, 1], 1e-4)
        odd = np.abs(np.log(extent/np.median(extent, axis=0))).sum(axis=1)
        choice = np.argsort(odd-.35*np.log(filled))[:2]
        shown = []
        ou, ov = (int(v*ATLAS) for v in CORNERS[quadrant])
        for k, c in enumerate(choice):
            middle, axes, half = frames[c]
            reach = 1.3*half.max()*1.8
            close = np.flatnonzero((np.abs(near_leaves-middle) < reach).all(axis=1))
            mine = close[((near_leaves[close][:, None]-centres[None])**2).sum(axis=2).argmin(axis=1) == ids[c]]
            part = show(scene, near, near_triangles[mine], near_uv[mine], near_kinds[mine], mats)
            room = 1.12*half.max()
            for row, (right, up) in enumerate(((axes[0], axes[1]), (axes[0], axes[2]))):
                view = halved(picture(scene, scratch/f"{name}_{level}{k}{row}.png", middle, right, up, room, 2*CARD))
                atlas[ov+row*CARD:ov+(row+1)*CARD, ou+k*CARD:ou+(k+1)*CARD] = view
            bpy.data.objects.remove(part)
            shown.append((frames[c], room))
        block = atlas[ov:ov+QUAD, ou:ou+QUAD]
        atlas[ov:ov+QUAD, ou:ou+QUAD] = solid(toned(block, spec["colour"]))
        # Seen from the road a card is 20-60 px: its smaller mips average the gaps between leaves away and cut a solid
        # blob at half alpha. Thinner alpha keeps only the dense cores there.
        atlas[ov:ov+QUAD, ou:ou+QUAD, 3] *= spec.get("cover", .88)
        levels.append(cards(frames, quadrant, shown, rng))
    trunk = spec["textures"].get("trunk") or spec["textures"]["branches"]
    bark = spec["textures"].get("branches") or spec["textures"].get("bark")
    atlas[QUAD:QUAD+CARD, QUAD:, :3] = texture(folder, trunk, (CARD, QUAD))
    atlas[QUAD+CARD:, QUAD:, :3] = texture(folder, bark, (CARD, QUAD))
    for rows in (slice(QUAD, QUAD+CARD), slice(QUAD+CARD, None)):
        block = atlas[rows, QUAD:, :3]
        atlas[rows, QUAD:, :3] = np.clip(block*(np.array(BARK)/255./block.mean(axis=(0, 1))), 0., 1.)
    atlas[:QUAD, QUAD:] = atlas[QUAD:, QUAD:]
    gutter = QUAD//16
    atlas[:, QUAD+gutter:-gutter, 3] = 1.
    atlas[:, QUAD:QUAD+gutter, 3] = atlas[:, -gutter:, 3] = 0.
    meshes = []
    for level, (p, faces, w) in enumerate(levels):
        q, t, v = wood(points, triangles[~leaf], uv[~leaf], kinds[~leaf], spec["branches"][level], spec["trunk"][level],
                       spec.get("forked", (0, 0))[level])
        p = np.array(p)
        meshes.append((np.concatenate((p, q)), [*faces, *(tuple(f) for f in t+len(p))], np.concatenate((np.array(w), v))))
    export(name, [((p-np.array([0., 0., ground]))*size, faces, w) for p, faces, w in meshes],
           halved(atlas) if spec["atlas"] < ATLAS else atlas)


def export(name, meshes, atlas):
    """Write the detail levels (points in Blender axes, faces, uv with rows from the top) and their atlas as a GLB."""
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj)
    image = bpy.data.images.new(name+"_atlas", len(atlas), len(atlas), alpha=True)
    image.pixels.foreach_set(np.ascontiguousarray(atlas[::-1]).ravel())
    image.pack()
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    node = mat.node_tree.nodes.new("ShaderNodeTexImage")
    node.image = image
    bsdf = mat.node_tree.nodes["Principled BSDF"]
    mat.node_tree.links.new(node.outputs["Color"], bsdf.inputs["Base Color"])
    mat.node_tree.links.new(node.outputs["Alpha"], bsdf.inputs["Alpha"])
    for k, (points, faces, uv) in enumerate(meshes):
        mesh = bpy.data.meshes.new(f"lod{k}")
        mesh.from_pydata(points.tolist(), [], [tuple(map(int, f)) for f in faces])
        loops = np.empty(len(mesh.loops), "i")
        mesh.loops.foreach_get("vertex_index", loops)
        mesh.uv_layers.new(name="UVMap").data.foreach_set("uv", np.column_stack((uv[:, 0], 1.-uv[:, 1]))[loops].astype("f").ravel())
        mesh.materials.append(mat)
        obj = bpy.data.objects.new(f"lod{k}", mesh)
        bpy.context.scene.collection.objects.link(obj)
        obj.select_set(True)
        print(f"{name} lod{k}: {len(points)} vertices, {sum(len(f)-2 for f in faces)} triangles", flush=True)
    TARGET.mkdir(parents=True, exist_ok=True)
    bpy.ops.export_scene.gltf(filepath=str(TARGET/(name+".glb")), use_selection=True, export_format="GLB", export_animations=False)


def main():
    scans, *names = sys.argv[sys.argv.index("--")+1:]
    with tempfile.TemporaryDirectory() as scratch:
        for name in names or TREES:
            build(name, Path(scans).resolve(), Path(scratch))
    print(f"Written to {TARGET}", flush=True)


if __name__ == "__main__":
    main()
