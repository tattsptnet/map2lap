"""Build song-lavatube.blend: the Lava Circuit tunnel as a basalt lava tube with baked textures.

Run from the project root:
    blender -b -P tools/data/music/build_lavatube.py
then export with
    blender -b tools/data/music/song-lavatube.blend -P tools/data/music/export_mars.py

Blender axes: X across the road (barrier lines at X = ±20 m), Y along the road, Z up. One bay
runs from Y = 0 to 18 m; songlavatube bends it along the deck. Everything that meets the next
bay is periodic in Y with an 18 m period, so the bays weld without a seam. The mouth sits in
front of the first bay, at Y < 0. The material name of each mesh is its role in songlavatube.
"""
from pathlib import Path
import math

import bpy
import numpy as np

BAY = 18.
HALF = 21.4         # liner foot, 1.4 m behind the barrier line
CROWN = 15.3        # liner crown above the deck
OUT = Path(__file__).with_name("song-lavatube.blend")
# Liner and cliff textures repeat every four bays (72 m); songlavatube offsets each bay's V.
REPEAT = 4
RNG = np.random.default_rng(73)


def waves(count, scale, seed):
    """Random smooth waves periodic over one bay along Y. Pure apart from the seeded draw."""
    rng = np.random.default_rng(seed)
    return [(rng.integers(1, 5), rng.uniform(.6, 3.2)*scale, rng.uniform(0, 2*np.pi), rng.uniform(.4, 1.))
            for _ in range(count)]


def relief(s, y, field, length):
    """Sum of the waves at arc position s (metres) and Y. Pure."""
    total = np.zeros(np.broadcast(s, y).shape)
    for m, k, phase, amp in field:
        total += amp*np.sin(2*np.pi*m*y/BAY + k*s/length*2*np.pi + phase)
    return total/len(field)**.5


def profile(count, half, crown, foot, power=2.6):
    """A boxy arch from the left foot over the crown to the right foot. Pure."""
    theta = np.linspace(np.pi, 0., count)
    c, s = np.cos(theta), np.sin(theta)
    x = half*np.sign(c)*np.abs(c)**(2/power)
    z = crown*np.abs(s)**(2/power)
    x = np.concatenate(([x[0]], x, [x[-1]]))
    z = np.concatenate(([foot], z, [foot]))
    return x, z


def arc(x, z):
    """Cumulative arc length along a profile. Pure."""
    return np.concatenate(([0.], np.cumsum(np.hypot(np.diff(x), np.diff(z)))))


def grid_mesh(name, role, points, uv, flip=False):
    """A quad grid mesh from rows × columns of points and their UVs. AC culls back faces:
    rows along +Y and columns across +X face +Z; flip turns them the other way."""
    rows, cols = points.shape[:2]
    verts = points.reshape(-1, 3).tolist()
    faces = [(r*cols+c, r*cols+c+1, (r+1)*cols+c+1, (r+1)*cols+c)
             for r in range(rows-1) for c in range(cols-1)]
    if flip:
        faces = [face[::-1] for face in faces]
    return mesh_object(name, role, verts, faces, uv.reshape(-1, 2))


def mesh_object(name, role, verts, faces, uv):
    """Link a mesh object with per-vertex UVs, flat material slot `role` and the module flag."""
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(verts, [], faces)
    mesh.update()
    layer = mesh.uv_layers.new(name="UVMap")
    for loop in mesh.loops:
        layer.data[loop.index].uv = uv[loop.vertex_index]
    for poly in mesh.polygons:
        poly.use_smooth = True
    obj = bpy.data.objects.new(name, mesh)
    obj["module"] = True
    bpy.context.scene.collection.objects.link(obj)
    obj.data.materials.append(MATERIALS[role])
    return obj


def liner():
    """The inner tube wall with two flow benches, rough on the crown, outward only at the road."""
    x, z = profile(58, HALF, CROWN, -2.2)
    s = arc(x, z)
    y = np.linspace(0., BAY, 37)
    S, Y = np.meshgrid(s, y)
    nx, nz = -np.gradient(z), np.gradient(x)
    norm = np.hypot(nx, nz)
    nx, nz = nx/norm, nz/norm           # points out of the tube: up at the crown
    bump = 1.1*relief(S, Y, waves(9, 4., 1), s[-1]) + .35*relief(S, Y, waves(14, 14., 2), s[-1])
    Z = np.broadcast_to(z, S.shape)
    # Below 5 m the wall only recedes: the rock never comes inside the barrier line.
    bump = np.where(Z < 5., np.maximum(bump, 0.)*.6, bump)
    # Lava high-water marks: two benches the flow left along each wall.
    for level, width in ((3.1, .55), (5.9, .45)):
        bump -= .55*np.exp(-((Z-level)/width)**2)*(np.abs(np.broadcast_to(x, S.shape)) > 14)
    px = x + nx*bump
    pz = z + nz*bump
    points = np.stack((px, Y, pz), axis=-1)
    uv = np.stack((S/s[-1], Y/BAY/REPEAT), axis=-1)
    grid_mesh("Lava tube liner", "liner", points, uv, flip=True)  # faces the road
    return (x, z), points[0]


def cliff():
    """The outer basalt mass over the tube, with deep periodic folds."""
    # About 4 m of rock over the 15.3 m crown, with broad sloping flanks: a low ridge.
    x, z = profile(48, 42., 19., -4., power=1.7)
    s = arc(x, z)
    y = np.linspace(0., BAY, 25)
    S, Y = np.meshgrid(s, y)
    nx, nz = -np.gradient(z), np.gradient(x)
    norm = np.hypot(nx, nz)
    bump = 1.5*relief(S, Y, waves(8, 3., 3), s[-1]) + .5*relief(S, Y, waves(12, 11., 4), s[-1])
    # The crest stands higher and more broken than the shoulders.
    bump *= .6+.4*np.sin(np.pi*S/s[-1])
    px = x + nx/norm*bump
    pz = z + nz/norm*bump
    points = np.stack((px, Y, pz), axis=-1)
    uv = np.stack((S/s[-1], Y/BAY/REPEAT), axis=-1)
    grid_mesh("Lava tube cliff", "cliff", points, uv)
    return points[0], S[0]/s[-1]


def drips(section):
    """Short lava stalactites under the crown, kept within the bay so no joint cuts one."""
    x, z = section
    verts, faces, uv = [], [], []
    for _ in range(34):
        cx = RNG.uniform(-13.5, 13.5)
        cy = RNG.uniform(1.2, BAY-1.2)
        top = np.interp(cx, x[1:-1], z[1:-1]) + .3
        length = RNG.uniform(.5, 2.4)*(1-abs(cx)/20)
        radius = RNG.uniform(.14, .38)
        base = len(verts)
        sides = 6
        for k in range(sides):
            a = 2*np.pi*k/sides + RNG.uniform(-.2, .2)
            verts.append((cx+radius*np.cos(a), cy+radius*np.sin(a), top))
            uv.append((k/sides, .02))
        mid = top-.55*length
        for k in range(sides):
            a = 2*np.pi*(k+.5)/sides
            verts.append((cx+.45*radius*np.cos(a), cy+.45*radius*np.sin(a), mid))
            uv.append((k/sides, .6))
        verts.append((cx+RNG.uniform(-.05, .05), cy, top-length))
        uv.append((.5, .98))
        tip = len(verts)-1
        for k in range(sides):
            j = (k+1) % sides
            faces.append((base+sides+k, base+sides+j, base+j, base+k))
            faces.append((tip, base+sides+j, base+sides+k))
    return mesh_object("Lava tube drips", "drip", verts, faces, np.array(uv))


def lanterns(section):
    """Basalt drop columns ending in a glowing slab, two per bay above the lamp line."""
    x, z = section
    objects = []
    for side in (-1, 1):
        cx, top = 3.*side, np.interp(3.*side, x[1:-1], z[1:-1])+.4
        # A hexagonal column from the crown to the lamp at 8.7 m, 3 m long along the road.
        verts, faces, uv = [], [], []
        for level, (h, r) in enumerate(((top, .9), (9.4, .75), (8.75, .62))):
            for k in range(6):
                a = 2*np.pi*k/6
                verts.append((cx+r*np.cos(a), 9.+1.6*np.sin(a), h))
                uv.append((k/6, level/2))
        for level in range(2):
            for k in range(6):
                j = (k+1) % 6
                faces.append((6*(level+1)+k, 6*(level+1)+j, 6*level+j, 6*level+k))
        objects.append(mesh_object(f"Lava tube socket {side}", "socket", verts, faces, np.array(uv)))
        glass = [(cx+.55*np.cos(2*np.pi*k/6), 9.+1.45*np.sin(2*np.pi*k/6), 8.7) for k in range(6)]
        objects.append(mesh_object(f"Lava tube lamp {side}", "glass", glass, [tuple(range(5, -1, -1))],
                                   np.array([(.5, .5)]*6)))
    return objects


def mouth(section, inner, outer, outer_u):
    """The portal: a rock bulge joining the displaced liner row to the displaced cliff row at Y = 0,
    pushed out toward the approaching car, most on the low shoulders; and a jagged lip."""
    x, z = section
    s = arc(x, z)
    u = s/s[-1]
    # The cliff row resampled at the liner's arc positions: both rims meet their shells exactly.
    rim = np.stack([np.interp(u, outer_u, outer[:, k]) for k in range(3)], axis=-1)
    rings = 9
    t = np.linspace(0., 1., rings)[:, None, None]
    points = inner[None]*(1-t)+rim[None]*t
    height = points[..., 2]
    low = np.clip(1.-height/20., 0., 1.)
    bulge = np.sin(np.pi*t[..., 0])
    rough = relief(np.broadcast_to(s, height.shape)+t[..., 0]*40., t[..., 0]*BAY, waves(10, 6., 5), 60.)
    # Both rims stay at Y = 0; between them the face reaches 3 m out at the top, 8 m at the shoulders.
    points[..., 1] = -(3.+5.*low+1.2*rough)*bulge
    uv = np.stack((np.broadcast_to(u, height.shape), np.broadcast_to(t[..., 0]*.5, height.shape)), axis=-1)
    face = grid_mesh("Lava tube face", "face", points, uv)  # faces the approaching car (-Y)
    # Basalt teeth hang from the lip of the opening; lava runs down their fronts.
    verts, faces, tuv = [], [], []
    for _ in range(26):
        cx = RNG.uniform(-16., 16.)
        top = np.interp(cx, x[1:-1], z[1:-1])+.2
        length = RNG.uniform(.8, 3.2)*(1-abs(cx)/22)
        w = RNG.uniform(.5, 1.3)
        cy = RNG.uniform(-.9, -.1)
        b = len(verts)
        verts += [(cx-w, cy-.3, top), (cx+w, cy-.3, top), (cx+w*.4, cy+.35, top),
                  (cx+RNG.uniform(-.2, .2), cy-.1, top-length)]
        tuv += [(.1, .0), (.9, .0), (.5, .1), (.5, .95)]
        faces += [(b+3, b+1, b), (b+3, b+2, b+1), (b+3, b, b+2)]
    lip = mesh_object("Lava tube lip", "lip", verts, faces, np.array(tuv))
    return [face, lip]


def material(name, image=None, colour=(.05, .045, .05, 1.)):
    """A Principled material whose base colour is the baked image, as the glTF export reads it."""
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes["Principled BSDF"]
    bsdf.inputs["Base Color"].default_value = colour
    bsdf.inputs["Roughness"].default_value = .85
    if image is not None:
        tex = mat.node_tree.nodes.new("ShaderNodeTexImage")
        tex.image = image
        mat.node_tree.links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
    return mat


# --- Baked textures -------------------------------------------------------------------------

def bake(name, size, build):
    """Bake a procedural emission shader on a unit plane into a packed sRGB image."""
    image = bpy.data.images.new(name, size[0], size[1])
    bpy.ops.mesh.primitive_plane_add(size=1.)
    plane = bpy.context.active_object
    mat = bpy.data.materials.new("bake_"+name)
    mat.use_nodes = True
    nodes, links = mat.node_tree.nodes, mat.node_tree.links
    nodes.clear()
    out = nodes.new("ShaderNodeOutputMaterial")
    emit = nodes.new("ShaderNodeEmission")
    links.new(emit.outputs[0], out.inputs[0])
    links.new(build(nodes, links), emit.inputs["Color"])
    target = nodes.new("ShaderNodeTexImage")
    target.image = image
    nodes.active = target
    plane.data.materials.append(mat)
    bpy.context.view_layer.objects.active = plane
    plane.select_set(True)
    bpy.ops.object.bake(type="EMIT", margin=0)
    image.pack()
    bpy.data.objects.remove(plane)
    return image


class Graph:
    """Small helpers over a node tree for the procedural bakes."""

    def __init__(self, nodes, links):
        self.n, self.l = nodes, links

    def node(self, kind, **inputs):
        node = self.n.new(kind)
        # Set the node's modes first: they decide which inputs exist (W in 4D noise).
        for key, value in inputs.items():
            if key.startswith("_"):
                setattr(node, key[1:], value)
        for key, value in inputs.items():
            if key.startswith("_"):
                continue
            elif hasattr(value, "is_linked") or hasattr(value, "links"):
                self.l.new(value, node.inputs[key])
            else:
                node.inputs[key].default_value = value
        return node

    def math(self, op, a, b=None, clamp=False):
        node = self.n.new("ShaderNodeMath")
        node.operation = op
        node.use_clamp = clamp
        for i, value in enumerate((a, b)):
            if value is None:
                continue
            if isinstance(value, (int, float)):
                node.inputs[i].default_value = value
            else:
                self.l.new(value, node.inputs[i])
        return node.outputs[0]

    def coords(self, metres_u):
        """(u metres, periodic v circle) as a 3D vector: Y and Z trace one bay round a circle."""
        uv = self.node("ShaderNodeTexCoord").outputs["UV"]
        sep = self.node("ShaderNodeSeparateXYZ", Vector=uv)
        unit = BAY/(2*math.pi)
        u = self.math("MULTIPLY", sep.outputs["X"], metres_u/unit)
        angle = self.math("MULTIPLY", sep.outputs["Y"], 2*math.pi)
        # Radius REPEAT: one turn of V spans four bays at the same metre scale as U.
        vec = self.node("ShaderNodeCombineXYZ", X=u, Y=self.math("MULTIPLY", self.math("COSINE", angle), REPEAT),
                        Z=self.math("MULTIPLY", self.math("SINE", angle), REPEAT))
        return vec.outputs[0], sep.outputs["X"]

    def noise(self, vector, scale, detail=6., rough=.55, w=0.):
        return self.node("ShaderNodeTexNoise", Vector=vector, Scale=scale, Detail=detail, Roughness=rough,
                         W=w, _noise_dimensions="4D").outputs["Fac"]

    def cracks(self, vector, scale, w=0.):
        node = self.node("ShaderNodeTexVoronoi", Vector=vector, Scale=scale, W=w,
                         _voronoi_dimensions="4D", _feature="DISTANCE_TO_EDGE")
        return node.outputs["Distance"]

    def ramp(self, fac, stops):
        node = self.n.new("ShaderNodeValToRGB")
        self.l.new(fac, node.inputs[0])
        elems = node.color_ramp.elements
        while len(elems) > len(stops):
            elems.remove(elems[-1])
        while len(elems) < len(stops):
            elems.new(0.)
        for elem, (at, colour) in zip(elems, stops):
            elem.position, elem.color = at, (*colour, 1.)
        return node.outputs[0]

    def mix(self, fac, a, b):
        node = self.n.new("ShaderNodeMix")
        node.data_type = "RGBA"
        self.l.new(fac, node.inputs["Factor"])
        # The colour pair are inputs 6 and 7; "A"/"B" by name would pick the float pair.
        self.l.new(a, node.inputs[6])
        self.l.new(b, node.inputs[7])
        return node.outputs[2]


STONE = [(0., (.008, .006, .01)), (.45, (.03, .026, .036)), (.7, (.07, .066, .085)), (1., (.16, .15, .18))]
MELT = [(0., (.12, .006, .001)), (.4, (.6, .045, .004)), (.75, (1., .22, .015)), (1., (1., .6, .12))]


def basalt(g, vector, warp_scale, crack_scale, heat):
    """Stone with glowing crack lines whose heat mask is `heat` (0..1 socket). Pure graph."""
    warp = g.noise(vector, warp_scale, 3.)
    shifted = g.node("ShaderNodeVectorMath", _operation="ADD", Vector=vector,
                     ).outputs[0]
    g.l.new(g.node("ShaderNodeCombineXYZ", X=warp, Y=warp, Z=warp).outputs[0], shifted.node.inputs[1])
    stone = g.ramp(g.noise(vector, 1.6, 9., .62, 3.), STONE)
    edge = g.cracks(shifted, crack_scale, 1.)
    fine = g.cracks(shifted, crack_scale*3.1, 7.)
    line = g.math("MAXIMUM", g.math("SUBTRACT", 1., g.math("MULTIPLY", edge, 26.), clamp=True),
                  g.math("MULTIPLY", g.math("SUBTRACT", 1., g.math("MULTIPLY", fine, 40.), clamp=True), .55))
    glow = g.math("MULTIPLY", line, heat, clamp=True)
    # A cooler halo around each crack lights the stone beside it.
    halo = g.math("MULTIPLY", g.math("SUBTRACT", 1., g.math("MULTIPLY", edge, 7.), clamp=True), heat)
    stone = g.mix(g.math("MULTIPLY", halo, .35), stone, g.ramp(halo, [(0., (.02, .01, .012)), (1., (.25, .03, .006))]))
    return g.mix(glow, stone, g.ramp(glow, MELT))


def tube_texture(nodes, links):
    """Liner and lanterns: flow strata on the walls, glowing feet where the melt still runs."""
    g = Graph(nodes, links)
    vector, u = g.coords(62.)
    # Distance from the nearer foot, 0 at the lava channel, 0.5 at the crown.
    foot = g.math("MINIMUM", u, g.math("SUBTRACT", 1., u))
    wall = g.math("SUBTRACT", 1., g.math("MULTIPLY", foot, 3.2), clamp=True)
    blotch = g.math("SUBTRACT", g.math("MULTIPLY", g.noise(vector, .55, 2.), 2.4), .85, clamp=True)
    heat = g.math("MAXIMUM", g.math("MULTIPLY", wall, .9), g.math("MULTIPLY", blotch, .6))
    colour = basalt(g, vector, .9, 1.25, heat)
    channel = g.math("SUBTRACT", 1., g.math("MULTIPLY", foot, 22.), clamp=True)
    pool = g.ramp(g.noise(vector, 2.2, 4., .5, 11.), MELT[1:])
    return g.mix(channel, colour, pool)


def rock_texture(nodes, links):
    """Cliff, face and lip: broken basalt with lava falls running from the crest down the flanks."""
    g = Graph(nodes, links)
    vector, u = g.coords(110.)
    # Streams follow the arc (u) at a few positions along the bay (v): a periodic band in Y.
    # Each stream meanders as it runs down: X carries a slow share of the arc.
    meander = g.math("MULTIPLY", g.node("ShaderNodeSeparateXYZ", Vector=vector).outputs["X"], .09)
    band = g.noise(g.node("ShaderNodeCombineXYZ", X=meander, Y=g.node("ShaderNodeSeparateXYZ", Vector=vector).outputs["Y"],
                          Z=g.node("ShaderNodeSeparateXYZ", Vector=vector).outputs["Z"]).outputs[0], .8, 2., .5, 5.)
    stream = g.math("SUBTRACT", 1., g.math("MULTIPLY", g.math("ABSOLUTE", g.math("SUBTRACT", band, .5)), 30.), clamp=True)
    spots = g.math("SUBTRACT", g.math("MULTIPLY", g.noise(vector, .7, 2.), 2.4), 1.12, clamp=True)
    heat = g.math("MAXIMUM", g.math("MULTIPLY", spots, .65), g.math("MULTIPLY", stream, .3))
    colour = basalt(g, vector, .6, .8, heat)
    fall = g.math("MULTIPLY", stream, g.math("SUBTRACT", g.math("MULTIPLY", g.noise(vector, 3., 3., .5, 9.), 1.8), .35,
                                              clamp=True), clamp=True)
    return g.mix(fall, colour, g.ramp(fall, MELT))


def drip_texture(nodes, links):
    """Stalactites and teeth: cooling from the root, glowing toward the tip (V)."""
    g = Graph(nodes, links)
    uv = g.node("ShaderNodeTexCoord").outputs["UV"]
    sep = g.node("ShaderNodeSeparateXYZ", Vector=uv)
    grain = g.noise(uv, 9., 6., .6)
    heat = g.math("POWER", sep.outputs["Y"], 2.2)
    heat = g.math("ADD", heat, g.math("MULTIPLY", g.math("SUBTRACT", grain, .5), .5), clamp=True)
    return g.mix(heat, g.ramp(grain, STONE), g.ramp(heat, MELT))


def main():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.samples = 4
    scene.cycles.device = "CPU"
    tube = bake("lavatube_tube", (2048, 2048), tube_texture)
    rock = bake("lavatube_rock", (2048, 2048), rock_texture)
    drip = bake("lavatube_drip", (256, 512), drip_texture)
    global MATERIALS
    MATERIALS = {"liner": material("liner", tube), "socket": material("socket", tube),
                 "cliff": material("cliff", rock), "face": material("face", rock),
                 "drip": material("drip", drip), "lip": material("lip", drip),
                 "glass": material("glass", colour=(1., .45, .12, 1.))}
    section, inner = liner()
    outer, outer_u = cliff()
    drips(section)
    lanterns(section)
    mouth(section, inner, outer, outer_u)
    bpy.ops.wm.save_as_mainfile(filepath=str(OUT), compress=True)
    print("saved", OUT)


MATERIALS = {}
if __name__ == "__main__":
    main()
