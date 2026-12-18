"""Build the packed Ocean passage library with blender -b -P tools/data/music/build_ocean.py.

X crosses the road, Y follows it and Z is height. The glass rises vertically
at ±21 m to the 6 m spring line. Keep even the undersides outside its ellipse.
"""
from math import cos, sin, pi, tau
from pathlib import Path

import bmesh
import bpy
import numpy as np
from mathutils import Vector

RUST, IRON, OCHRE, WOOD, ROCK, ROSE, GOLD, JADE, CERAMIC, GLASS, LIGHT, BAND, LAVA, BASALT, FOAM, COPPER = range(16)
rng = np.random.default_rng(375)


def atlas():
    """Paint mineral seams, hull plating, polyps and porthole glass with mip gutters."""
    palette = [(154, 69, 39), (46, 67, 82), (245, 152, 46), (115, 64, 42),
               (47, 127, 124), (252, 92, 102), (254, 185, 74), (62, 220, 182),
               (179, 218, 210), (16, 95, 133), (127, 250, 252), (26, 64, 91),
               (240, 99, 35), (43, 53, 65), (148, 225, 238), (181, 111, 73)]
    n = 384
    y, x = np.mgrid[0:n, 0:n]/n
    warp = np.sin(21*x+np.sin(47*y))+np.sin(29*y+np.cos(16*x))
    grain = rng.normal(0, .036, x.shape)
    seam = np.exp(-110*np.sin(pi*4*x)**2)
    rivets = np.exp(-850*((x*4%1-.1)**2+(y*8%1-.5)**2))
    tiles = []
    for i, base in enumerate(palette):
        f = .93+grain+.04*warp
        if i in (ROCK, ROSE, GOLD, JADE, LAVA, BASALT):
            f = f+.14*np.sin(56*x+warp*3)+.19*np.sin(39*y+warp)
        elif i in (LIGHT, GLASS, FOAM):
            f = .65+.52*np.sin(pi*y)+.29*np.exp(-180*(x-y*.4-.18)**2)
        else:
            f = f-.24*seam-.19*np.exp(-80*np.sin(2*pi*y)**2)+.55*rivets
        col = np.array(base)*f[..., None]
        if i in (RUST, WOOD, COPPER):
            col += np.clip(np.sin(90*x+warp)+warp-1, 0, 1)[..., None]*[-46, 33, 38]
        tiles.append(np.pad(col[7:-7, 7:-7], ((7, 7), (7, 7), (0, 0)), mode="edge"))
    rgba = np.ones((4*n, 4*n, 4), dtype="f")
    rgba[:, :, :3] = np.clip(np.vstack([np.hstack(tiles[i:i+4]) for i in range(0, 16, 4)])/255., 0, 1)
    image = bpy.data.images.new("Ocean • salvage and living stone", 4*n, 4*n, alpha=False)
    image.pixels.foreach_set(rgba.ravel())
    image.pack()
    return image


class Module:
    """One local assembly, sharing the colour atlas with every other role."""

    def __init__(self):
        self.vertices, self.faces, self.uv = [], [], []

    def skin(self, rows, tile):
        """Join closed sections with one continuous wrap."""
        n = len(rows[0])
        for j, row in enumerate(rows):
            k = len(self.vertices)
            self.vertices.extend(row)
            if j:
                for i in range(n):
                    b = (i+1)%n
                    self.faces.append((k-n+i, k-n+b, k+b, k+i))
                    for u, v in ((i, j-1), (i+1, j-1), (i+1, j), (i, j)):
                        self.uv.append(((tile%4+.03+.94*u/n)/4, (tile//4+.03+.94*v/(len(rows)-1))/4))

    def pipe(self, path, r, tile, sides=8):
        """Parallel-transport a round or tapered section along path."""
        points = list(map(Vector, path))
        rows = []
        u = (points[1]-points[0]).orthogonal().normalized()
        for i, p in enumerate(points):
            w = (points[min(i+1, len(points)-1)]-points[max(0, i-1)]).normalized()
            v = w.cross(u).normalized()
            u = v.cross(w)
            radius = r[i] if isinstance(r, list) else r
            rows.append([p+radius*(u*cos(tau*j/sides)+v*sin(tau*j/sides)) for j in range(sides)])
        self.skin(rows, tile)

    def oval(self, centre, radii, tile, sides=10, steps=6):
        """Faceted ellipsoid with a continuous equator."""
        x, y, z = centre
        a, b, c = radii
        self.skin([[(x+a*cos(t)*cos(tau*i/sides), y+b*cos(t)*sin(tau*i/sides), z+c*sin(t))
                    for i in range(sides)] for t in np.linspace(-pi/2, pi/2, steps+1)], tile)

    def hoop(self, x, y, z, a, b, r, tile):
        """Vertical ring parallel to the cross section."""
        self.pipe([(x+a*cos(t), y, z+b*sin(t)) for t in np.linspace(0, tau, 25)], r, tile)

    def save(self, role, location, image):
        """Keep socket coordinates in the mesh, layout translation on the object."""
        mesh = bpy.data.meshes.new(role)
        mesh.from_pydata(self.vertices, [], self.faces)
        mesh.update()
        mesh.uv_layers.new().data.foreach_set("uv", np.asarray(self.uv, dtype="f").ravel())
        # Weld collapsed polar edges and closing hoops but keep the UV seams.
        edit = bmesh.new()
        edit.from_mesh(mesh)
        bmesh.ops.remove_doubles(edit, verts=list(edit.verts), dist=.00001)
        edit.to_mesh(mesh)
        edit.free()
        obj = bpy.data.objects.new(role, mesh)
        obj["module"] = True
        obj.location = location
        bpy.context.scene.collection.objects.link(obj)
        mat = bpy.data.materials.new(role)
        mat.use_nodes = True
        tex = mat.node_tree.nodes.new("ShaderNodeTexImage")
        tex.image = image
        mat.node_tree.links.new(tex.outputs["Color"], mat.node_tree.nodes.get("Principled BSDF").inputs["Base Color"])
        mesh.materials.append(mat)
        return obj


def arch(y, width=26., height=21.):
    """Reference arch with feet extending below the seabed. Pure."""
    curve = [(width*cos(t), y, 6+height*sin(t)) for t in np.linspace(0, pi, 29)]
    return [(width, y, -9), *curve, (-width, y, -9)]


def wreck():
    """A split prow with oxidised strakes, deck rail, exposed frames and hanging ground tackle."""
    bow, rib, anchor = Module(), Module(), Module()
    for side in (-1, 1):
        for j in range(7):
            z = -7+j*5
            bow.pipe([(side*30, 7, z), (side*28, 0, z+1), (side*(26-j*.28), -7, z+3)], 2.85, RUST if j<5 else WOOD, 5)
        for j in range(6):
            bow.hoop(side*26, -9.4, 4+j*3.5, .82, .82, .24, COPPER)
        rib.pipe([(side*25, 0, 7), (side*27, 0, 15), (side*24, 0, 23)], .65, WOOD)
        rib.pipe([(side*25, 0, 11), (side*26, 0, 18)], .42, OCHRE)
    for y in (-6, -2, 2, 6):
        bow.pipe(arch(y, 26+y*.19, 22+y*.28), 2.3, RUST, 6)
    bow.pipe(arch(-8, 26, 25), .35, OCHRE)
    for y in (-1, 1):
        rib.pipe(arch(y), 1.15, WOOD, 6)
    for x, _, z in arch(0)[::2]:
        rib.pipe([(x, -1.6, z), (x, 1.6, z)], .44, COPPER)
    for j in range(10):
        anchor.hoop(24+j*.16, -11, 26-j*1.35, .29 if j%2 else .54, .92, .17, IRON)
    anchor.pipe([(25.5, -11, 14), (26, -11, 4)], .51, IRON)
    anchor.pipe([(22.7, -11, 11), (29, -11, 11)], .42, OCHRE)
    anchor.pipe([(22.9, -11, 7), (24, -11, 5), (26, -11, 4), (29, -11, 5), (30, -11, 7)],
                [.84, .57, .5, .57, .84], IRON)
    return bow, rib, anchor


def garden():
    """Reef limestone overgrown with fluted sponges and anemone crowns."""
    gate, reef, polyps = Module(), Module(), Module()
    for m, r in ((gate, 4.2), (reef, 2.25)):
        # The spring line is 15 m above the buried foot. Carry the arch over
        # that whole interval even where the glass is high above the seabed.
        for side in (-1, 1):
            x = side*29
            m.pipe([(x, 0, -9), (x+side, 0, -4), (x, .4, 1), (x, 0, 6)],
                   [r, r*1.35, r*.94, r], ROCK, 11)
            for i in range(3):
                m.oval((x+side*.4, -.35, -5+i*4), (r*1.15, r*1.18, r*1.35), JADE if i==1 else ROCK)
        for i, (x, y, z) in enumerate(arch(0, 29, 24)):
            m.oval((x, rng.uniform(-1, 1), z), (r*1.24, r, r*1.2), ROCK if i%4 else JADE)
    for side in (-1, 1):
        for i in range(5):
            x, z = side*(27+2*sin(i)), 3+i*4
            polyps.pipe([(x, -3, z), (x, -6, z+2), (x, -6, z+4), (x, -6, z+3.1)],
                        [1., 1.6, 1.25, .65], GOLD, 12)
            for t in np.arange(0, tau, pi/6):
                a, b = cos(t), sin(t)
                polyps.pipe([(x, -6, z+3), (x+a, -7+b, z+5), (x+2*a, -7+b, z+6+sin(t*3))],
                            [.19, .29, .08], ROSE, 5)
    return gate, reef, polyps


def habitat():
    """Double-lock pressure door, observation modules and radio masts."""
    lock, pod, mast = Module(), Module(), Module()
    for m, depth in ((lock, 4), (pod, 2)):
        for y in range(-depth, depth+1, 2):
            m.pipe(arch(y, 27, 22), 3., CERAMIC if y else BAND, 12)
        m.pipe(arch(-depth-1, 25, 20), .42, LIGHT)
        for x, y, z in arch(-depth-2.95, 27, 22)[1::3]:
            m.oval((x, y, z), (1.34, .41, 1.34), GLASS)
            m.hoop(x, y, z, 1.48, 1.48, .24, OCHRE if m==lock else IRON)
    for x in (-19, 19):
        mast.pipe([(x, 0, 23), (x, 0, 42)], [.7, .14], IRON)
        for z in range(31, 42, 3):
            mast.pipe([(x-2, 0, z), (x+2, 0, z)], .2, CERAMIC)
        mast.oval((x, 0, 42), (.7, .7, 1.2), GOLD)
        mast.oval((x, -6, 22), (1.2, 1., 1.3), LIGHT)
    return lock, pod, mast


def vents():
    """Terraced sulphide stacks with hot throats and diverging bubble columns."""
    field, stacks, plume = Module(), Module(), Module()
    for side in (-1, 1):
        for j in range(6):
            x, y, h = side*(28+3*(j%3)), 6*(j//3), 34-4*j
            for m in ([field, stacks] if j in (0, 2) else [field]):
                for k in range(5):
                    z = -9+k*(h+9)/5
                    r = 4-k*.55
                    m.pipe([(x, y, z), (x+.5, y, z+2), (x, y, z+(h+9)/5)],
                           [r, r*1.16, r-.46], BASALT, 11)
                m.hoop(x, y-1.6, h-1, 1.4, .45, .29, LAVA)
                m.oval((x, y, h), (1.6, 1.6, .48), COPPER)
            if j in (0, 2):
                for i in range(40):
                    radius = rng.uniform(.14, .72)
                    plume.oval((x+rng.normal()+i*.06, y+rng.normal(), h+1+i*.7), (radius,)*3, FOAM, 6, 4)
    return field, stacks, plume


def build():
    """Create the editable, packed four-passage scene."""
    bpy.ops.wm.read_factory_settings(use_empty=True)
    sheet = atlas()
    kits = [(wreck, ("bow", "frames", "anchor")), (garden, ("rockgate", "reefarch", "anemones")),
            (habitat, ("lock", "pod", "antenna")), (vents, ("ventfield", "chimney", "plume"))]
    for i, (make, names) in enumerate(kits):
        for j, (m, role) in enumerate(zip(make(), names)):
            m.save(role, ((i-1.5)*78, 42 if j==1 else 0, 0), sheet)
    for area in bpy.context.screen.areas:
        if area.type == "VIEW_3D":
            view = area.spaces.active
            view.shading.color_type = "TEXTURE"
            view.overlay.show_overlays = False
            view.region_3d.view_location = (0, 16, 15)
            view.region_3d.view_rotation = Vector((0, 1, -.28)).to_track_quat('-Z', 'Y')
            view.region_3d.view_distance = 245
    bpy.ops.wm.save_as_mainfile(filepath=str(Path(__file__).with_name("song-oceanpass.blend")), compress=True)


if __name__ == "__main__":
    build()
