"""Rebuild Alien's packed Blender modules with blender -b -P tools/data/music/build_mycelium.py.

X crosses the road, Y follows it, Z is height. The wall sockets are at X ±20 m.
Export removes only the layout translations, keeping the add-ons on the same sockets.
"""
from math import cos, sin, pi, tau
from pathlib import Path

import bpy
import bmesh
import numpy as np
from mathutils import Vector

ROOT, BARK, IVORY, BASALT, GILLS, CORAL, CAP, GOLD, JADE, ROSE, EYE, GLASS, RUNE, COPPER, LIME, MARROW = range(16)
RNG = np.random.default_rng(7461)


def atlas():
    """Paint the continuous wraps for the lathed caps, carved metal and swept bones."""
    n = 512
    y, x = np.mgrid[0:n, 0:n]/n

    def noise(h, w):
        grid = RNG.standard_normal((h+1, w))
        j, i = (y*h).astype(int), (x*w).astype(int)
        a, b = x*w-i, y*h-j
        return sum(grid[j+v, (i+u)%w]*p*q for u, p in enumerate((1-a, a)) for v, q in enumerate((1-b, b)))

    warp = noise(5, 6)+.28*noise(17, 15)
    pith = noise(6, 79)
    grit = noise(112, 121)*.06+noise(n, n)*.047
    phase = tau*(x*13+.18*warp+.023*pith)
    fibre = .14*np.sin(phase)+.1*np.cos(phase*3)+.09*pith
    cells = abs(noise(8, 14)+.13*noise(33, 54))
    thread = np.exp(-13*cells)
    seam = np.exp(-26*np.sin(phase/2)**2)
    # Pores are rings with a luminous lip and a darker core. Stagger the rows.
    a = (x*17+.48*np.floor(y*10)+.14*warp)%1-.5
    b = (y*10+.08*warp)%1-.5
    r = np.hypot(a, b)
    pores = np.exp(-220*(r-.19)**2)*np.clip(.6+noise(8, 14), 0, 1)
    tiles = []

    def paint(base, relief, light=(0, 0, 0), mask=0.):
        colour = np.array(base)*(relief+grit)[..., None]+np.array(light)*np.asarray(mask)[..., None]
        # Extend the wrap into a gutter for filtered mip levels.
        tiles.append(np.pad(colour[8:-8, 8:-8], ((8, 8), (8, 8), (0, 0)), mode="edge"))

    paint((59, 34, 86), .52+y*.68+fibre, (55, 205, 182), seam*y**2)
    paint((45, 28, 79), 1.+fibre+.18*warp, (72, 196, 190), .54*seam+thread*.42)
    paint((205, 158, 130), .84+.42*fibre+.08*warp-.26*thread, (46, 61, 58), np.sin(pi*y)**3)
    paint((35, 29, 66), 1.+.21*warp+.16*pith, (81, 41, 90), thread)
    for base, light in [((36, 90, 127), (79, 212, 151)), ((135, 32, 87), (149, 142, 64))]:
        folds = (.5+.5*np.cos(tau*68*x+.64*warp))**2
        paint(base, .65+.53*y+.17*warp, light, (.18+.76*folds)*np.sin(pi*y)+.83*y**8)
    for base, light in [((66, 26, 116), (56, 246, 238)), ((142, 43, 82), (255, 171, 75))]:
        paint(base, .78+.21*warp+fibre+.24*y, light, .21*thread+pores+.89*(1-y)**9)
    for base, light in [((33, 207, 204), (104, 57, 48)), ((221, 55, 129), (77, 129, 42)),
                        ((251, 134, 43), (71, 123, 123)), ((17, 10, 39), (46, 18, 75))]:
        paint(base, .62+.46*np.sin(y*pi)+fibre*.35, light, seam+.61*y)
    # Offset angular sigils, cut into dark ceramic with a bright inner channel.
    u, v = (x*8)%1-.5, (y*5)%1-.5
    glyph = np.minimum(abs(abs(u)+abs(v)-.31), np.where(abs(v) > .21, abs(u), 1.))
    paint((33, 22, 59), .92+.12*warp, (255, 154, 43), np.exp(-670*glyph**2))
    paint((141, 71, 54), .99+.16*warp+fibre, (96, 95, 55), seam+.33*thread)
    paint((126, 223, 91), .81+.17*warp, (130, 85, 100), pores+seam)
    paint((108, 48, 62), .84+fibre+.18*warp, (237, 118, 47), thread+pores)
    rgba = np.ones((4*n, 4*n, 4), dtype='f')
    rgba[:, :, :3] = np.clip(np.vstack([np.hstack(tiles[i:i+4]) for i in range(0, 16, 4)])/255., 0, 1)
    image = bpy.data.images.new("Mycelium • nacre, phosphor, bone and bronze", 4*n, 4*n, alpha=False)
    image.pixels.foreach_set(rgba.ravel())
    image.pack()
    return image


class Module:
    """One smooth, editable Blender mesh with a material role and local sockets."""

    def __init__(self):
        self.vertices, self.faces, self.uv = [], [], []
        self.group = 0

    def skin(self, rows, tile):
        """Join closed rings. Split UVs only on the seam, keeping its normals continuous."""
        n = len(rows[0])
        for j, row in enumerate(rows):
            k = len(self.vertices)
            self.vertices.extend(row)
            if not j:
                continue
            for i in range(n):
                b = (i+1)%n
                self.faces.append((k-n+i, k-n+b, k+b, k+i))
                for u, v in ((i, j-1), (i+1, j-1), (i+1, j), (i, j)):
                    self.uv.append((self.group+(tile%4+.02+.96*u/n)/4, (tile//4+.02+.96*v/(len(rows)-1))/4))

    def sweep(self, path, tile, sides=12, depth=1.):
        """Sweep a fluted stem along (x, y, z, radius) samples with parallel transport."""
        axes = [Vector(p[:3]) for p in path]
        rows = []
        u = Vector((0, 1, 0))
        for i, centre in enumerate(axes):
            w = (axes[min(i+1, len(axes)-1)]-axes[max(i-1, 0)]).normalized()
            v = w.cross(u).normalized()
            u = v.cross(w)
            row = []
            for j in range(sides):
                t = tau*j/sides
                radius = path[i][3]*(1+.055*cos(5*t+i*.29))
                row.append(centre+float(radius)*(u*depth*cos(t)+v*sin(t)))
            rows.append(row)
        self.skin(rows, tile)

    def bud(self, centre, radii, tile, sides=16, steps=10, tilt=0.):
        """Ellipsoid with polar fans and a tilted major axis."""
        x, y, z = centre
        a, b, c = radii
        rows = []
        for t in np.linspace(-pi/2, pi/2, steps+1):
            row = []
            for j in range(sides):
                h = a*cos(t)*cos(tau*j/sides)
                k = c*sin(t)
                row.append((x+h*cos(tilt)-k*sin(tilt), y+b*cos(t)*sin(tau*j/sides), z+h*sin(tilt)+k*cos(tilt)))
            rows.append(row)
        self.skin(rows, tile)

    def save(self, role, location):
        mesh = bpy.data.meshes.new(role)
        mesh.from_pydata(self.vertices, [], self.faces)
        mesh.update()
        mesh.polygons.foreach_set('use_smooth', np.ones(len(self.faces), dtype=bool))
        uv = mesh.uv_layers.new(name="UVMap")
        uv.data.foreach_set("uv", np.asarray(self.uv, dtype='f').ravel())
        # Weld polar rings to a single vertex while preserving each fan's UVs.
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
        tex.image = IMAGE
        bsdf = mat.node_tree.nodes.get("Principled BSDF")
        mat.node_tree.links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
        mesh.materials.append(mat)
        return obj


def crown(m, x, y, z, width, height, warm=False, sides=40):
    """Undulating radial gills beneath a spotted bell, with a rolled luminous lip."""
    def ring(r, h):
        row = []
        for i in range(sides):
            a = tau*i/sides
            radius = width*r*(1+.048*cos(5*a)+.026*sin(3*a+.7))
            ripple = width*(.054*sin(5*a)+.025*cos(9*a))*r*r
            row.append((x+radius*cos(a), y+radius*sin(a), z+h*height+ripple))
        return row

    edge = ring(1., 0.)
    m.skin([ring(r, .35*(1-r*r)) for r in np.linspace(0., .9, 6)]+[edge], CORAL if warm else GILLS)
    lip = ring(.995, .075)
    m.skin([edge, ring(1.015, .034), lip], EYE if warm else JADE)
    m.skin([lip]+[ring(cos(t), sin(t)) for t in np.linspace(.19, pi/2, 10)], GOLD if warm else CAP)


def flora():
    """Three sizes of fruiting body, a branching rosette, pitcher cups and curled fiddleheads."""
    for role, h, r, rise, n, loc in (("canopy", 34, 21, 10, 52, (-64, 46, 0)),
                                     ("bell", 14, 9, 12, 32, (-27, 38, 0))):
        m = Module()
        m.sweep([(r*.16*sin(t*5), r*.07*cos(t*4), t*h, r*(.10+.15*(2*t-1)**4))
                 for t in np.linspace(-.11, 1.12, 13)], ROOT, 20)
        crown(m, -.16*r, 0, h, r, rise, role == "bell", n)
        for i in range(7):
            a = tau*i/7
            m.bud((r*(.72*cos(a)-.16), r*.72*sin(a), h-.13*r*(1+sin(a))),
                  (.027*r,)*3, JADE if i%2 else ROSE, 8, 5)
        m.save(role, loc)
    m = Module()
    for i in range(4):
        a = i*2.4
        h = 10-i*1.6
        x, y = (i+1)*cos(a), (i+1)*sin(a)
        m.sweep([(x*t, y*t, t*h, .27-.14*t) for t in np.linspace(-.19, 1., 7)], ROOT, 8)
        m.bud((x, y, h), (1., 1., 1.8), (ROSE, EYE, JADE, ROSE)[i], 12, 8)
    m.save("lantern", (-10, 34, 0))
    m = Module()
    for i in range(7):
        a = 2.4*i
        path = []
        for t in np.linspace(-.2, 1., 10):
            r = (.8+t**2)*(2.+i*.25)
            path.append((r*cos(a), r*sin(a), t*(11.-i), .08+1.12*sin(pi*max(t, 0))**2))
        m.sweep(path, (ROOT, BARK, JADE)[i%3], 10, .36)
    m.save("frond", (4, 33, 0))
    m = Module()
    for x, h in ((0., 16.), (-5., 8.), (4., 10.)):
        m.sweep([(x*t, .8*sin(t*4), h*t, h*(.047+.24*max(t, 0)**4))
                 for t in np.linspace(-.16, 1., 10)], ROOT, 16)
        m.sweep([(x, -.6, h*t, h*r) for t, r in ((.98, .26), (1.01, .30), (1.04, .29),
                (1.05, .26), (.99, .22), (.86, .13), (.8, .001))], CORAL, 16)
        m.bud((x, -.6, h*1.01), (h*.11,)*3, EYE, 12, 7)
    m.save("chalice", (20, 33, 0))
    m = Module()
    for side, h in ((-1, 21), (1, 14)):
        path = [(side*3, 0, t*h, 1.6-.82*t) for t in np.linspace(-.18, 1., 9)]
        for t in np.linspace(.1, 5.3, 26):
            r = h*(.32-.042*t)
            path.append((side*(3+r*(1-cos(t))), .9*t, h+r*sin(t), .78-.085*t))
        m.sweep(path, ROOT, 12)
        m.bud(path[-1][:3], (1.4,)*3, LIME, 12, 8)
    m.save("crook", (43, 34, 0))


def arch(m, tile, height, radius, lean=0.):
    """Continuous arch with feet behind the barrier and a high crown."""
    path = []
    for t in np.linspace(-pi/2, pi/2, 55):
        x = 23*sin(t)
        path.append((x, lean*cos(t), 8+height*cos(t), radius*(.82+.18*cos(6*t))))
    for side in (-1, 1):
        leg = [(23*side, 0., h, radius*(1+.18*((8-h)/12)**2)) for h in (6., 4., 1., -4.)]
        if side < 0:
            path = leg[::-1]+path
        else:
            path.extend(leg)
    m.sweep(path, tile, 22)


def swim(obj):
    """Key a three-second Blender preview. CSP deforms the same resting pose in track coordinates."""
    mesh = obj.data
    groups = np.empty(len(mesh.vertices), dtype=int)
    for loop in mesh.loops:
        groups[loop.vertex_index] = int(mesh.uv_layers.active.data[loop.index].uv.x)
    base = obj.shape_key_add(name="Rest")
    pos = np.array([v.co[:] for v in base.data])
    # Two quadrature keys carry a travelling wave from the lip down each filament.
    for quarter in range(2):
        key = obj.shape_key_add(name=("Pulse", "Glide")[quarter])
        key.slider_min = -1.
        pose = pos.copy()
        for i in range(3):
            mask = groups == i
            points = pos[mask]
            centre = (points.max(0)+points.min(0))*.5
            height = np.ptp(points[:, 2])
            centre[2] += .15*height
            tail = np.clip((centre[2]-points[:, 2])/(.65*height), 0., 1.)
            phase = i*2.1+quarter*pi/2
            beat = np.sin(phase-tail*2.8)
            offset = points-centre
            offset[:, :2] *= (1.-.14*beat[:, None])
            offset[:, 0] += .10*height*tail**2*np.cos(phase-tail*3.4)
            offset[:, 2] += .055*height*cos(phase)+.10*np.maximum(0., offset[:, 2])*beat
            pose[mask] = centre+offset
        key.data.foreach_set("co", pose.astype('f').ravel())
        for frame in range(0, 73, 6):
            key.value = sin(tau*frame/72+quarter*pi/2)
            key.keyframe_insert(data_path="value", frame=frame+1)
    bpy.context.scene.frame_end = 72
    bpy.context.scene.frame_set(1)


def reef():
    """Braided fruiting arch, free swimming bells and trailing luminous filaments."""
    m, fringe, shoal = Module(), Module(), Module()
    arch(m, BARK, 12, 1.65)
    for side in (-1, 1):
        for j in range(2):
            h = 16+5*j+side*2
            path = [(side*(23+1.5*sin(7*t+j*pi)), 1.45*cos(7*t+j*pi), t*h, 1.16-.46*t)
                    for t in np.linspace(-.19, 1.1, 24)]
            m.sweep(path, ROOT, 12)
            x, y = path[-2][:2]
            crown(m, x, y, h, 5.+j, 4.+j, j == 0)
    for i in range(-9, 10):
        x = i*1.94
        h = 8+12*np.sqrt(1-(x/23)**2)
        length = RNG.uniform(2., 6.)
        path = [(x+.58*sin(t*4+i), .6*cos(t*5+i), h-t*length, .17-.095*t)
                for t in np.linspace(0., 1., 10)]
        fringe.sweep(path, BARK, 7)
        fringe.bud(path[-1][:3], (.32, .32, .64), JADE if i%3 else ROSE, 10, 7)
    for i, (x, y, z, r) in enumerate(((-9, 0, 17, 4.7), (8, 3, 23, 6), (0, -2, 14, 2.8))):
        # An integer texture repeat survives GLB and CSP vertex reordering.
        shoal.group = i
        crown(shoal, x, y, z, r, r*.86, i == 1, 36)
        for j in range(11):
            a = tau*j/11
            length = r*(1.15+.46*sin(a*3))
            path = [(x+r*(.67*cos(a)+.21*sin(4*t+a)*t+.5*t*t), y+r*(.67*sin(a)+.18*t*cos(7*t+a)),
                     z+.29*r*(1-t)-t*length, r*(.034-.031*t)) for t in np.linspace(0., 1., 14)]
            shoal.sweep(path, (JADE, ROSE, CORAL)[(i+j)%3], 7)
    m.save("reef", (-68, 0, 0))
    fringe.save("tendrils", (-68, 0, 0))
    swim(shoal.save("medusa", (-68, -24, 0)))


def fossil():
    """The eye sockets, swept cheek bones and hanging upper jaw face the approaching car."""
    head, ribs, horns = Module(), Module(), Module()
    arch(head, IVORY, 11., 2.15, 2)
    head.bud((0, 1, 23), (12, 6, 10), IVORY, 48, 30)
    head.bud((0, -3.1, 17.6), (7.4, 3.6, 4.4), IVORY, 36, 20)
    for s in (-1, 1):
        head.bud((5.95*s, -4.1, 22.2), (4.9, 1.98, 3.06), GLASS, 32, 18, s*.42)
        head.bud((5.6*s, -6., 22), (1.66, .32, 1.16), EYE, 26, 15, s*.42)
        head.bud((5.6*s, -6.31, 22), (.19, .12, 1.04), GLASS, 16, 10)
        head.bud((6.1*s, -4.8, 25.3), (6.4, 1.53, 1.27), IVORY, 28, 14, s*.46)
        head.bud((s*1.05, -6.36, 18.1), (.75, .63, 1.58), GLASS, 18, 12, s*.32)
        head.sweep([(s*(6+15*t), -3+3*t, 17+1.4*sin(t*5)-4*t, 1.55-t*.46)
                    for t in np.linspace(0., 1., 19)], IVORY, 16)
        for j in range(5):
            length = (3.3, 2.6, 2.85, 6.7, 3.8)[j]
            head.sweep([(s*(.83+j*1.46+.76*sin(t*pi)), -4.8-t*.55, 15.4+.22*j-t*length,
                         .92*(1-t**1.6)+.012) for t in np.linspace(0., 1., 10)], IVORY, 13)
        for i in range(3):
            horns.sweep([(s*(7+(13-2*i)*t), 3*t+i, 26-3*i+(11-i)*t**2,
                          (2.18-.26*i)*(1-t)**1.25+.012) for t in np.linspace(0., 1., 24)], IVORY, 16)
        for i in range(2):
            h = 20.-6*i
            path = [(s*(23.5+1.36*sin(t*pi)-t**3*(20-9*i)), 3*i+2*sin(4*t),
                     -4+h*sin(t*1.76)+5*t, 1.55*(1.-t**4)+.04) for t in np.linspace(0., 1., 33)]
            ribs.sweep(path, IVORY, 18)
            ribs.bud((s*24., 1.2, 3.), (2.15, 3., 2.63), MARROW, 20, 12)
    head.save("skull", (0, 0, 0))
    horns.save("horns", (0, 0, 0))
    ribs.save("ribs", (0, -24, 0))


def ruins():
    """Separated basalt keystones, copper races and levitating inscribed shards."""
    gate, posts, halo = Module(), Module(), Module()
    for m, height in ((gate, 26.), (posts, 15.)):
        for side in (-1, 1):
            h = height+side*2.
            for lo, hi, r, tile in ((-4, .58*h, 2.24, BASALT), (.58*h, .62*h, 2.25, EYE),
                                    (.62*h, .74*h, 2.32, RUNE), (.74*h, .8*h, 2.39, COPPER),
                                    (.86*h, 1.2*h, 2.12, BASALT)):
                shape = [(0., .001), (.008, .87), (.035, 1.), (.12, 1.), (.85, .96), (.98, .87), (1., .001)]
                m.sweep([(side*23.4, 0., lo+(hi-lo)*t, r*w*(1.-t*.92 if lo > .8*h else 1.))
                         for t, w in shape], tile, 24)
            for i in range(3):
                x = side*(19.-2.4*i)
                m.bud((x, .4, 12+i*2.8), (.58, .63, 2.34), RUNE, 15, 10, side*.52)
    for i in range(13):
        t = -pi/2+pi*i/12
        path = [(19*sin(a), 0., 10.2+16*cos(a), r)
                for a, r in zip(np.linspace(t-.117, t+.117, 9), (.01, 1.6, 1.85, 1.92, 1.94, 1.92, 1.85, 1.6, .01))]
        gate.sweep(path, RUNE if i%2 else BASALT, 20, 1.28)
    for radius, y, tile in ((18., -1.7, EYE), (17.45, -1.6, COPPER), (21.5, 0., EYE)):
        gate.sweep([(radius*sin(a), y, 10.2+(radius-3)*cos(a), .19)
                    for a in np.linspace(-pi/2, pi/2, 80)], tile, 10)
    for i, (radius, thick, tile) in enumerate(((5, .61, RUNE), (4, .15, JADE), (3.5, .36, COPPER))):
        halo.sweep([(radius*cos(a), sin(a*2+i), 15+radius*sin(a), thick)
                    for a in np.linspace(0, tau, 72)], tile, 12)
    halo.bud((0., 0., 15.), (1.28, 1.28, 2.8), JADE, 24, 18)
    gate.save("relic", (68, 0, 0))
    posts.save("obelisk", (68, -24, 0))
    halo.save("halo", (68, 0, 0))


bpy.ops.wm.read_factory_settings(use_empty=True)
IMAGE = atlas()
flora()
reef()
fossil()
ruins()
for area in bpy.context.screen.areas:
    if area.type == "VIEW_3D":
        view = area.spaces.active
        view.shading.color_type = "TEXTURE"
        view.shading.light = "FLAT"
        view.overlay.show_overlays = False
        view.region_3d.view_location = (0, 5, 13)
        view.region_3d.view_rotation = Vector((0, 1, -.4)).to_track_quat('-Z', 'Y')
        view.region_3d.view_distance = 178
bpy.ops.wm.save_as_mainfile(filepath=str(Path(__file__).with_name("song-alien.blend")), compress=True)
