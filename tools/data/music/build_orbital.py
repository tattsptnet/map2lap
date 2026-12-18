"""Rebuild the packed Space library with blender -b -P tools/data/music/build_orbital.py.

X crosses the road, Y follows it, Z is height. Each assembly is local to its bearing.
The layout offsets in the Blender gallery disappear on export.
"""
from math import cos, sin, pi, tau
from pathlib import Path

import bpy
import bmesh
import numpy as np
from mathutils import Vector

PEARL, STEEL, DARK, BRASS, RUST, GLASS, CELL, VENT, BLUE, HOT, ICE, GOLD, ROCK, ORE, LENS, NIGHT = range(16)
RNG = np.random.default_rng(815)


def atlas():
    """Paint hull courses, louvers, optics and two continuous mineral wraps."""
    n = 512
    y, x = np.mgrid[:n, :n]/n
    tiles = []

    def noise(h, w):
        grid = RNG.standard_normal((h+1, w))
        j, i = (y*h).astype(int), (x*w).astype(int)
        a, b = x*w-i, y*h-j
        a, b = a*a*(3-2*a), b*b*(3-2*b)
        return sum(grid[j+v, (i+u)%w]*p*q for u, p in enumerate((1-a, a)) for v, q in enumerate((1-b, b)))

    grain = noise(512, 512)*.035+noise(500, 7)*.024
    sheen = .58+.25*y+.29*np.exp(-180*(y-.74)**2)+.18*np.exp(-380*(y-.18)**2)

    def paint(base, factor, tint=(0, 0, 0), light=0.):
        colour = np.array(base)*factor[:, :, None]+np.array(tint)*np.asarray(light)[..., None]
        tiles.append(np.pad(colour[6:-6, 6:-6], ((6, 6), (6, 6), (0, 0)), mode="edge"))

    a, b = (x*8+.5*(y*6//1))%1, y*6%1
    edge = np.minimum.reduce([a, b, 1-a, 1-b])
    panels = .92+.08*noise(6, 8)-.55*(edge<.025)+.2*((edge>.025)&(edge<.048))
    panels -= .36*((a>.16)&(a<.83)&(b>.11)&(b<.145))
    panels -= .52*(np.hypot(abs(a-.5)-.38, abs(b-.5)-.38)<.022)
    for metal in [(207, 220, 244), (95, 119, 158), (35, 44, 71), (245, 139, 57), (211, 59, 27)]:
        paint(metal, sheen*panels+grain, (86, 155, 255), .32*(1-y)**6)
    window = ((x*27)%1>.22)&((y*7)%1>.44)
    paint((22, 38, 63), sheen+grain, (235, 193, 128), window*np.clip(.7+.4*noise(7, 27), 0, 1))
    paint((47, 67, 151), sheen+grain+.22*np.cos(18*x+6*y), (154, 193, 255),
          .6*(((x*12)%1<.045)|((y*29)%1<.08)))
    paint((75, 96, 123), sheen*(.23+.72*((y*23)%1)**4)+grain, (153, 165, 201), .48*((x*6)%1<.07))
    for base in [(14, 176, 255), (255, 68, 23), (118, 236, 255)]:
        paint(base, .65+.45*np.sin(pi*y), (151, 185, 225), .82*np.sin(pi*y)**9)
    glint = np.exp(-110*(x+.72*y-.83)**2)+.36*np.exp(-840*(x+.72*y-.99)**2)
    paint((245, 125, 22), .45+.55*y+.22*np.sin(6*x-4*y)+grain, (255, 222, 129), glint)
    for base, tint in [((82, 77, 114), (56, 205, 255)), ((103, 61, 88), (255, 107, 28))]:
        field = sum(noise(5*2**i, 7*2**i)*.61**i for i in range(7))
        relief = np.clip(.63+.14*field+2.7*np.gradient(field, axis=0)+grain, .12, 1.36)
        fissure = abs(field+.32*np.sin(tau*x*3))
        light = (np.exp(-fissure*12)+.25*np.exp(-fissure*2))*np.sin(pi*y)*np.clip(.6+noise(5, 6), 0., 1.)
        paint(base, relief, tint, light)
    # Keep both the core and its annular discharge on one mipmapped surface.
    # A dark gap about a sixth of the radius still reads at 12 pixels across.
    r = np.hypot(x-.5, y-.5)/.484
    halo = np.exp(-((r-.865)/.091)**4)
    core = np.exp(-(r/.52)**4)
    paint((7, 126, 212), .045+.90*halo+.68*core, (198, 102, 79), np.exp(-5*r*r)*core)
    paint((16, 23, 40), sheen+grain, (255, 87, 17), .85*((x*16)%1>.35)*((y*3)%1>.8))
    rgba = np.ones((n*4, n*4, 4), dtype='f')
    rgba[:, :, :3] = np.clip(np.vstack([np.hstack(tiles[i:i+4]) for i in range(0, 16, 4)])/255., 0, 1)
    # Older KN5s share this UV layout. Only the carrier's red and cyan running
    # lights and the plasma need a replacement at Play, at half resolution.
    patch = np.zeros_like(rgba)
    patch[2*n:3*n, n:3*n] = rgba[2*n:3*n, n:3*n]
    patch[3*n:, 2*n:3*n] = rgba[3*n:, 2*n:3*n]
    small = bpy.data.images.new("Carrier lights", n*2, n*2, alpha=False)
    small.pixels.foreach_set(patch.reshape(n*2, 2, n*2, 2, 4).mean(axis=(1,3)).ravel())
    small.file_format = "PNG"
    small.save(filepath=str(Path(__file__).resolve().parents[3]/"src/track/map2lap_plasma.png"))
    bpy.data.images.remove(small)
    image = bpy.data.images.new("Orbital coatings, optics and minerals", n*4, n*4, alpha=False)
    image.pixels.foreach_set(rgba.ravel())
    image.pack()
    return image


class Mesh:
    """A set of connected profiles in one finish, with UV seams independent of normals."""

    def __init__(self):
        self.points, self.faces, self.uv, self.smooth = [], [], [], []

    def face(self, ids, tile, coords, smooth=False):
        self.faces.append(ids)
        self.smooth.append(smooth)
        self.uv.extend(((tile%4+.016+.968*u)/4, (tile//4+.016+.968*v)/4) for u, v in coords)

    def skin(self, rows, tile, smooth=True, caps=False):
        """Join closed contours wound about their direction of travel."""
        start = len(self.points)
        n = len(rows[0])
        for j, row in enumerate(rows):
            k = len(self.points)
            self.points.extend(row)
            if not j:
                continue
            for i in range(n):
                b = (i+1)%n
                self.face((k-n+i, k-n+b, k+b, k+i), tile,
                          [(u/n, v/(len(rows)-1)) for u, v in ((i, j-1), (i+1, j-1), (i+1, j), (i, j))], smooth)
        if caps:
            uv = [(.5+.5*cos(tau*i/n), .5+.5*sin(tau*i/n)) for i in range(n)]
            self.face(range(start, start+n)[::-1], tile, uv[::-1])
            self.face(range(k, k+n), tile, uv)

    def shaft(self, a, b, radius, tile, n=20, profile=None):
        """Turn a cylinder, actuator, or nozzle on the axis a to b."""
        axis = Vector(b)-Vector(a)
        u = axis.orthogonal().normalized()
        v = axis.normalized().cross(u)
        ring = [radius*(u*cos(tau*i/n)+v*sin(tau*i/n)) for i in range(n)]
        profile = profile or [(0, 1), (1, 1)]
        self.skin([[Vector(a)+t*axis+p*r for p in ring] for t, r in profile], tile, n>6, True)

    def pod(self, xyz, size, tile, angle=0., bevel=.14):
        """Chamfered equipment cases with rolled longitudinal corners."""
        w, d, h = np.array(size)*.5
        r = min(w, d, h)*bevel
        path = []
        for i in range(4):
            a = i*pi/2
            for b in np.linspace(a, a+pi/2, 4):
                x = np.sign(cos(a+.7))*(w-r)+r*cos(b)
                z = np.sign(sin(a+.7))*(h-r)+r*sin(b)
                path.append((x*cos(angle)-z*sin(angle), z*cos(angle)+x*sin(angle)))
        self.skin([[(xyz[0]+x*s, xyz[1]+y, xyz[2]+z*s) for x, z in path]
                   for y, s in ((d, .96), (d-r, 1), (-d+r, 1), (-d, .96))], tile, True, True)

    def orbit(self, radius, y, width, depth, tile, start=0., end=tau, steps=144):
        """Machine a bevelled annular race, complete or split into arcs."""
        profile = [(-1, -.7), (-.8, -1), (.8, -1), (1, -.7), (1, .7), (.8, 1), (-.8, 1), (-1, .7)]
        self.skin([[((radius+r*width)*cos(a), y+z*depth, (radius+r*width)*sin(a)) for r,z in profile]
                   for a in np.linspace(start, end, steps+1)], tile, True, end-start<tau)

    def save(self, role, location, label):
        """Keep functional parts editable and group them by material in the game."""
        mesh = bpy.data.meshes.new(label)
        mesh.from_pydata(self.points, [], self.faces)
        mesh.polygons.foreach_set('use_smooth', self.smooth)
        uv = mesh.uv_layers.new(name="UVMap")
        uv.data.foreach_set("uv", np.asarray(self.uv, dtype='f').ravel())
        edit = bmesh.new()
        edit.from_mesh(mesh)
        bmesh.ops.remove_doubles(edit, verts=list(edit.verts), dist=.00001)
        edit.to_mesh(mesh)
        edit.free()
        obj = bpy.data.objects.new(label, mesh)
        obj["module"] = True
        obj.location = location
        bpy.context.scene.collection.objects.link(obj)
        mat = bpy.data.materials.get(role)
        if not mat:
            mat = bpy.data.materials.new(role)
            mat.use_nodes = True
            tex = mat.node_tree.nodes.new("ShaderNodeTexImage")
            tex.image = IMAGE
            bsdf = mat.node_tree.nodes.get("Principled BSDF")
            mat.node_tree.links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
        mesh.materials.append(mat)


def nozzle(engines, light, x, z, radius):
    """Turn an open exhaust shell and close it with a single luminous lens."""
    angles = [tau*i/48 for i in range(48)]

    def ring(depth, scale):
        r = scale*radius
        return [(x+r*cos(a), -depth, z+r*sin(a)) for a in angles]

    # Each course ends on the next one. Solid cylinder caps behind the plasma
    # otherwise break through it as depth precision drops on a long approach.
    row = ring(20, 1.12)
    start = len(engines.points)
    for depth, width, finish in [(23, 1.12, DARK), (23.15, 1.16, BRASS), (23.6, 1.16, BRASS),
                                 (23.85, 1.08, DARK), (26, 1.05, VENT), (26.25, 1., STEEL),
                                 (27, .98, STEEL), (27.15, .84, DARK)]:
        outer = ring(depth, width)
        engines.skin([row, outer], finish)
        row = outer
    uv = [(.5+.5*cos(a), .5+.5*sin(a)) for a in angles]
    engines.face(range(start, start+48)[::-1], DARK, uv[::-1])
    start = len(light.points)
    light.points.extend(row)
    light.face(range(start, start+48), LENS, uv)
    for i in range(18):
        a = tau*i/18
        engines.pod((x+1.10*radius*cos(a), -25, z+1.10*radius*sin(a)), (.43, 3., .29), PEARL, a)


def ship():
    """A partially outfitted freighter with a cutaway cargo spine and nested ion bells."""
    hull, engines, light = Mesh(), Mesh(), Mesh()
    origin = (0, 24, 16)
    # The spine ends inside the cargo block, clear of the exhaust apertures.
    hull.pod((0, 2, 1), (10, 46, 5), DARK)
    hull.pod((0, -16, 0), (19, 12, 8), STEEL, bevel=.62)
    hull.pod((0, 19, .5), (14, 14, 7), PEARL, bevel=.8)
    hull.pod((0, 19, 4), (9, 8, 4), GLASS, bevel=.8)
    hull.pod((0, 19, 6), (10, 9, 1), STEEL)
    hull.pod((0, 21, -2.6), (6, 14, 1.6), RUST)
    for sign in (-1, 1):
        for i in range(5):
            y = -9+i*4.6
            hull.pod((sign*4.8, y, 0), (6, 4.25, 6.4), (PEARL, RUST, VENT, BRASS, STEEL)[i])
            hull.pod((sign*5, y, -3.2), (4.8, 3.2, .4), VENT)
            light.pod((sign*7.9, y, 0), (.3, 3.2, .19), HOT)
        for z in (-2.5, 2.5):
            hull.shaft((sign*8, -16, z), (sign*8, 16, z), .42, BRASS)
        hull.pod((sign*10, -14, 1), (3, 17, 7), PEARL, sign*.28, .65)
        hull.pod((sign*11, -16, -2), (2, 13, 2), RUST)
        hull.shaft((sign*4, 19, 4), (sign*4, 32, 4), .11, PEARL)
        for x in (2., 2.6):
            light.shaft((sign*x, -18, -2.), (sign*x, 17, -2.), .13, ICE, 12)
    for x, z, r in [(-6, 0, 3), (6, 0, 3), (0, 1.9, 2.5), (0, -2.8, 1.7)]:
        nozzle(engines, light, x, z, r)
    hull.save("carrier", origin, "Freighter • cargo and command")
    engines.save("carrier", origin, "Freighter • exhaust manifolds")
    light.save("carrier_lit", origin, "Freighter • plasma")


def cradle():
    """Two articulated repair jibs, with amber couplings and illuminated fingertips."""
    for side in (-1, 1):
        m, light = Mesh(), Mesh()
        joints = [(side*x, 0, z) for x,z in [(26,-5), (23,4), (24,13), (17,20), (12,18)]]
        for x,y,z in joints:
            for a,b,r,t in [(-2,2,1.8,DARK), (-2.2,2.2,1.41,BRASS), (-2.3,2.3,.84,VENT)]:
                m.shaft((x,a,z), (x,b,z), r, t, 32)
            light.shaft((x,-2.36,z), (x,-2.3,z), .58, ICE, 28)
        for a,b in zip(joints, joints[1:]):
            for dy in (-1., 1.):
                m.shaft((a[0],dy,a[2]), (b[0],dy,b[2]), .69, PEARL, 16)
            m.shaft(a, b, .85, RUST)
        m.pod((side*25, 0, -1), (5, 6, 7), STEEL)
        m.pod((side*25, 0, -.5), (5.3, 6.2, 2), GLASS)
        for z in (14, 18):
            m.pod((side*12, 0, z), (3, 5, 2), DARK)
            light.pod((side*12, -2.55, z), (2.5, .2, .44), HOT)
        m.shaft((side*12, 0, 14), (side*12, 0, 18), .52, BRASS)
        m.save("cradle", (0, -10, 0), "Dock • servos")
        light.save("cradle_lit", (0, -10, 0), "Dock • beacons")


def wheel():
    """Outer residential drums, separation gaps and twin illuminated inner rails."""
    m, light = Mesh(), Mesh()
    m.orbit(27, 0, 1.4, 2., STEEL)
    m.orbit(24, 0, .56, .9, DARK)
    light.orbit(24, -1, .28, .12, BLUE)
    light.orbit(27, -2.1, .15, .12, HOT)
    for i in range(12):
        a = i*tau/12
        m.orbit(30.5, 0, 2.5, 2.9, RUST if i%3==0 else PEARL, a-.215, a+.215, 14)
        m.orbit(31, -3, .7, .14, GLASS, a-.2, a+.2, 12)
        light.orbit(29.4, -3, .13, .14, ICE, a-.17, a+.17, 12)
        m.pod((26*cos(a), 0, 26*sin(a)), (5, 3, 1.7), BRASS, a)
        for sign in (-1, 1):
            m.shaft((24*cos(a), -1, 24*sin(a)), (27*cos(a+sign*.16), -1, 27*sin(a+sign*.16)), .24, PEARL, 12)
        if i%3==0:
            m.pod((34*cos(a), 0, 34*sin(a)), (4, 1.2, 1.2), STEEL, a)
            m.pod((36*cos(a), 0, 36*sin(a)), (2, 1, 10), CELL, a)
    m.save("wheel", (0, 68, 0), "Orbital habitat • bearings")
    light.save("wheel_lit", (0, 68, 0), "Orbital habitat • race lights")


def facet(frame, optic, x, z):
    """Fit the bevel directly to the glass. Full front caps fight it in the distant depth buffer."""
    angles = [pi/6-tau*k/6 for k in range(6)]

    def ring(r, y):
        return [(x+r*cos(a), y, z+r*sin(a)) for a in angles]

    # The 4.48 m pitch leaves a narrow joint between 2.56 m circumradius hexagons.
    glass, lip, base = ring(2.42, 0), ring(2.56, .12), ring(2.56, 1.18)
    frame.skin([glass, lip], BRASS, smooth=False)
    frame.skin([lip, base], DARK, smooth=False)
    end = len(frame.points)
    frame.face(range(end-6, end), DARK, [(.5+.5*cos(a), .5+.5*sin(a)) for a in angles])
    # One continuous optical plane. The rear cover faces away from the glass.
    start = len(optic.points)
    optic.points.extend(glass[::-1])
    optic.face(range(start, start+6), GOLD, [(.5+u/24, .5+v/24) for u, _, v in glass[::-1]])


def mirror():
    """Coplanar gold facets on a radial instrument frame. The optical plane is local Y=0."""
    frame, optic, light = Mesh(), Mesh(), Mesh()
    for i in range(-2, 3):
        for j in range(-2, 3):
            if abs(i+j)>2:
                continue
            x, z = (i+j*.5)*4.48, j*3.88
            facet(frame, optic, x, z)
            frame.shaft((x, 1., z), (0, 3.8, 0), .21, STEEL, 10)
    for r, y, w, t in [(11.9, .8, .26, PEARL), (12.55, .8, .14, BRASS), (12.6, .48, .09, HOT)]:
        (light if t==HOT else frame).orbit(r,y,w,.25,t)
    for i in range(6):
        a = i*tau/6
        frame.pod((12.15*cos(a), 1, 12.15*sin(a)), (1.7, 2.6, 2.2), STEEL, a)
        light.pod((12.15*cos(a), -.34, 12.15*sin(a)), (.42, .1, 1.6), ICE, a)
    frame.shaft((0,2,0), (0,5,0), 2.8, VENT, 40)
    for s in (-1, 1):
        frame.shaft((0, 4, 0), (s*23, 4, 0), .42, PEARL)
        for k in range(4):
            frame.pod((s*(14.6+2.4*k), 3.45, 0), (2.32, .4, 12), CELL)
            frame.shaft((s*(13.4+2.4*k), 3.4, -6.1), (s*(13.4+2.4*k), 3.4, 6.1), .09, BRASS, 10)
    for part, key, label in [(frame, "mirror", "Observatory • power and truss"),
                             (optic, "mirror_face", "Observatory • primary mirror"),
                             (light, "mirror_lit", "Observatory • alignment")]:
        part.save(key, (72, 0, 19), label)


def rock(mesh, centre, radii, tile, steps):
    """Sample fractured stone with ridges and eroded craters on a seamless sphere."""
    lon, lat = np.meshgrid(np.arange(steps)*tau/steps, np.linspace(-pi/2, pi/2, steps//2+1))
    unit = np.stack((np.cos(lon)*np.cos(lat), np.sin(lon)*np.cos(lat), np.sin(lat)), axis=2)
    height = np.ones_like(lat)
    for i in range(6):
        v = RNG.normal(size=(3, 4))
        wave = np.sin(unit@v*(1.9*2**i)+RNG.uniform(0,tau,4))
        height += .11*.54**i*(wave.mean(axis=2)-abs(wave[..., 1])+.55)
    for _ in range(9):
        axis = RNG.normal(size=3)
        r = np.linalg.norm(unit-axis/np.linalg.norm(axis), axis=2)/RNG.uniform(.07, .42)
        height += .045*np.exp(-30*(r-1)**2)-.14*np.exp(-2*r*r)
    mesh.skin(unit*height[..., None]*radii+centre, tile)


def belt():
    """A split lode with satellite fragments and independent drifting rubble."""
    for role, location in [("geode", (-74, 0, 0)), ("debris", (-74, -25, 0))]:
        stone = Mesh()
        if role=="geode":
            rock(stone, (0, 0, 0), (12, 9, 15), ORE, 96)
            rock(stone, (-9, 1, 7), (6, 7, 8), ROCK, 56)
        for i in range(13):
            size = RNG.uniform(.44, 2.6)
            t = i*tau/13
            r = RNG.uniform(15, 20) if role=="geode" else RNG.uniform(3, 9)
            rock(stone, (r*cos(t), RNG.uniform(-6, 6), r*sin(t)),
                 size*RNG.uniform(.68, 1.38, 3), ROCK if i%3 else ORE, 20 if size>1.3 else 14)
        stone.save(role, location, "Belt • "+role)


bpy.ops.wm.read_factory_settings(use_empty=True)
IMAGE = atlas()
ship()
cradle()
wheel()
mirror()
belt()
for area in bpy.context.screen.areas:
    if area.type == "VIEW_3D":
        view = area.spaces.active
        view.shading.color_type = "TEXTURE"
        view.shading.light = "STUDIO"
        view.overlay.show_overlays = False
        view.region_3d.view_location = (0, 15, 8)
        view.region_3d.view_rotation = Vector((-.25, 1, -.21)).to_track_quat('-Z', 'Y')
        view.region_3d.view_distance = 164
# The factory Shading workspace records the local home directory even with all images packed.
for screen in bpy.data.screens:
    for area in screen.areas:
        for space in area.spaces:
            if space.type == "FILE_BROWSER" and space.params:
                space.params.directory = b"//"
bpy.ops.wm.save_as_mainfile(filepath=str(Path(__file__).with_name("song-orbital.blend")), compress=True)
