"""Shared Blender helpers for the scripted music scenery libraries (run inside Blender).

An Atlas paints tileable surfaces into one packed image. A Module collects closed shells for one
material role; sweep, bud, lathe and loft add shapes to it. use() names the atlas, the module
collection and the gallery collection that Module.save and the gallery helpers link into.
"""
from math import cos, sin, pi, tau, radians

import bpy
import bmesh
import numpy as np
from mathutils import Matrix, Vector

STATE = {}


class Atlas:
    """A square grid of tileable surfaces with wrapped gutters, painted in order with add()."""

    def __init__(self, cols=4, size=512, gutter=16, seed=0):
        self.cols, self.N, self.G = cols, size, gutter
        self.M = size-2*gutter
        self.rng = np.random.default_rng(seed)
        self.tiles, self.image = [], None

    def noise(self, h, w):
        """Smooth value noise over one tile with h by w cells, wrapping in both directions."""
        grid = self.rng.standard_normal((h, w))
        y, x = np.mgrid[0:self.M, 0:self.M]/self.M
        fy, fx = y*h, x*w
        j, i = fy.astype(int), fx.astype(int)
        a, b = fx-i, fy-j
        a, b = a*a*(3-2*a), b*b*(3-2*b)

        def g(jj, ii):
            return grid[jj % h, ii % w]
        return g(j, i)*(1-a)*(1-b)+g(j, i+1)*a*(1-b)+g(j+1, i)*(1-a)*b+g(j+1, i+1)*a*b

    def add(self, rgb):
        """Wrap the periodic artwork into the gutter, so repeats and mip levels stay seamless."""
        self.tiles.append(np.pad(np.clip(rgb, 0, 255), ((self.G, self.G), (self.G, self.G), (0, 0)), mode="wrap"))

    def pack(self, name):
        """Pack the painted tiles, bottom row first, into one image. Return it."""
        c, n = self.cols, self.N
        rgba = np.ones((c*n, c*n, 4), dtype="f")
        rows = [np.hstack(self.tiles[i:i+c]) for i in range(0, c*c, c)]
        rgba[:, :, :3] = np.clip(np.vstack(rows)/255., 0, 1)
        self.image = bpy.data.images.new(name, c*n, c*n, alpha=False)
        self.image.pixels.foreach_set(rgba.ravel())
        self.image.pack()
        return self.image

    def uv(self, tile, f, g):
        """Atlas coordinates of (f, g) in 0..1 inside a tile's periodic region. Pure."""
        c, n = self.cols, self.N
        return (tile % c+(self.G+f*self.M)/n)/c, (tile//c+(self.G+g*self.M)/n)/c


def use(atlas, modules, gallery, detail=1):
    """Name the atlas and the collections that following saves and gallery copies use.

    detail multiplies the segments around sweeps, buds and lathes and along curved sweeps, and adds
    fine relief to rough buds. Props seen alone up close use 2; endless barriers keep 1."""
    STATE.update(atlas=atlas, modules=modules, gallery=gallery, detail=detail)


def _detail():
    return STATE.get("detail", 1)


def _densify(path, factor):
    """Catmull-Rom points between the samples of a curved path, radius interpolated linearly. Pure."""
    if factor <= 1 or len(path) < 3:
        return path
    p = np.asarray([q[:3] for q in path], float)
    r = np.asarray([q[3] for q in path], float)
    ends = np.vstack((2*p[0]-p[1], p, 2*p[-1]-p[-2]))
    out = []
    for i in range(len(p)-1):
        a, b, c, d = ends[i:i+4]
        for t in np.linspace(0., 1., factor, endpoint=False):
            point = .5*((2*b)+(-a+c)*t+(2*a-5*b+4*c-d)*t*t+(-a+3*b-3*c+d)*t**3)
            out.append((*point, r[i]+(r[i+1]-r[i])*t))
    return out+[tuple(path[-1])]


def ramp(value, colours):
    """Map value in 0..1 onto a list of RGB stops. Pure."""
    colours = np.asarray(colours, float)
    value = np.clip(value, 0., 1.)
    stops = np.linspace(0., 1., len(colours))
    return np.stack([np.interp(value, stops, c) for c in colours.T], axis=-1)


def mix(a, b, t):
    """Blend two RGB images by a mask. Pure."""
    t = np.clip(t, 0., 1.)[..., None]
    return a*(1-t)+b*t


def fade(x, length=6.):
    """1 inside a bay of length metres, easing to 0 over the last 0.8 m before either joint. Pure."""
    e = np.clip(np.minimum(x, length-x)/.8, 0., 1.)
    return e*e*(3-2*e)


def wave(rng, amplitude, ks=(1, 2, 3), length=6.):
    """A smooth bump along the bay that is zero at both joints, so variations meet each other. Pure."""
    a = rng.normal(0., 1., len(ks))/np.sqrt(len(ks))
    phase = rng.uniform(0., tau, len(ks))

    def f(x):
        x = np.asarray(x, float)
        return amplitude*fade(x, length)*sum(ai*np.sin(tau*k*x/length+p) for ai, k, p in zip(a, ks, phase))
    return f


class Module:
    """One editable Blender mesh with a material role: closed shells only, so normals face outwards."""

    def __init__(self):
        self.vertices, self.faces, self.uv = [], [], []

    def grid(self, rows, tile, ulen=None, vlen=None, rect=(0., 1., 0., 1.), caps=True):
        """Join closed rings. U follows the rows, V the ring; one tile repeat per ulen and vlen metres."""
        uv_of = STATE["atlas"].uv
        rows = [np.asarray(r, float) for r in rows]
        n = len(rows[0])
        k0 = len(self.vertices)
        for r in rows:
            self.vertices.extend(map(tuple, r))
        centres = np.array([r.mean(axis=0) for r in rows])
        along = np.r_[0., np.cumsum(np.linalg.norm(np.diff(centres, axis=0), axis=1))]
        if ulen is None or along[-1] == 0.:
            u = np.linspace(0., 1., len(rows))
        else:
            u = along/ulen
        # Every variation of a bay starts from the same joint profile, so V matches across joints.
        ring = rows[0]
        loop = np.vstack((ring, ring[:1]))
        around = np.r_[0., np.cumsum(np.linalg.norm(np.diff(loop, axis=0), axis=1))]
        v = around/max(around[-1], 1e-9)
        if vlen is not None:
            v = v*max(1, round(around[-1]/vlen))
        u0, u1, v0, v1 = rect
        for j in range(len(rows)-1):
            for i in range(n):
                b = (i+1) % n
                self.faces.append((k0+j*n+i, k0+j*n+b, k0+(j+1)*n+b, k0+(j+1)*n+i))
                fu, fv = np.floor((u[j]+u[j+1])/2), np.floor((v[i]+v[i+1])/2)
                for uu, vv in ((u[j], v[i]), (u[j], v[i+1]), (u[j+1], v[i+1]), (u[j+1], v[i])):
                    f, g = np.clip(uu-fu, 0., 1.), np.clip(vv-fv, 0., 1.)
                    self.uv.append(uv_of(tile, u0+f*(u1-u0), v0+g*(v1-v0)))
        if caps:
            for j in (0, len(rows)-1):
                self.faces.append(tuple(k0+j*n+i for i in range(n)))
                for i in range(n):
                    t = tau*i/n
                    self.uv.append(uv_of(tile, u0+(.5+.45*cos(t))*(u1-u0), v0+(.5+.45*sin(t))*(v1-v0)))

    def behind(self, start, face=-.005):
        """Move the vertices added since start back from the road face as one piece, if they cross it."""
        if len(self.vertices) > start:
            shift = min(0., face-max(v[1] for v in self.vertices[start:]))
            self.vertices[start:] = [(x, y+shift, z) for x, y, z in self.vertices[start:]]

    def save(self, role, location, glow=False):
        """Link the mesh as a module at its layout position. Return it."""
        mesh = bpy.data.meshes.new(role)
        mesh.from_pydata(self.vertices, [], self.faces)
        uv = mesh.uv_layers.new(name="UVMap")
        uv.data.foreach_set("uv", np.asarray(self.uv, dtype="f").ravel())
        edit = bmesh.new()
        edit.from_mesh(mesh)
        bmesh.ops.remove_doubles(edit, verts=list(edit.verts), dist=1e-5)
        bmesh.ops.recalc_face_normals(edit, faces=list(edit.faces))
        edit.to_mesh(mesh)
        edit.free()
        mesh.shade_smooth()
        mesh.set_sharp_from_angle(angle=radians(44))
        obj = bpy.data.objects.new(role, mesh)
        obj["module"] = True
        obj.location = location
        STATE["modules"].objects.link(obj)
        mesh.materials.append(material(role, glow))
        return obj


def material(role, glow):
    """The shared atlas as base colour; glow roles also emit it."""
    mat = bpy.data.materials.new(role)
    mat.use_nodes = True
    tex = mat.node_tree.nodes.new("ShaderNodeTexImage")
    tex.image = STATE["atlas"].image
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    mat.node_tree.links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
    bsdf.inputs["Roughness"].default_value = .82
    if glow:
        mat.node_tree.links.new(tex.outputs["Color"], bsdf.inputs["Emission Color"])
        bsdf.inputs["Emission Strength"].default_value = 3.5
    return mat


def sweep(m, path, tile, sides=8, flat=1., ulen=None, vlen=None, rect=(0., 1., 0., 1.), wobble=0., rng=None):
    """Sweep a ring along (x, y, z, radius) samples with parallel transport; flat squashes the first axis."""
    sides = round(sides*_detail())
    path = _densify(path, _detail())
    points = [Vector(p[:3]) for p in path]
    w = (points[1]-points[0]).normalized()
    u = Vector((0, 0, 1)) if abs(w.z) < .9 else Vector((1, 0, 0))
    jitter = rng.normal(0., wobble, (len(path), sides)) if wobble else np.zeros((len(path), sides))
    rows = []
    for i, centre in enumerate(points):
        w = (points[min(i+1, len(points)-1)]-points[max(i-1, 0)]).normalized()
        v = w.cross(u).normalized()
        u = v.cross(w)
        row = []
        for j in range(sides):
            t = tau*j/sides+pi/sides
            r = float(path[i][3]*(1.+jitter[i, j]))
            row.append(tuple(centre+r*(u*flat*cos(t)+v*sin(t))))
        rows.append(row)
    m.grid(rows, tile, ulen, vlen, rect)


def bud(m, centre, radii, tile, rotation=None, sides=8, rows=5, power=1., rough=0., rng=None, rect=(0., 1., 0., 1.)):
    """A closed superellipsoid: power 1 is an ellipsoid, small powers give rounded blocks."""
    rotation = np.eye(3) if rotation is None else np.asarray(rotation)
    a, b, c = radii
    fine = _detail() > 1
    sides, rows = round(sides*_detail()), round(rows*_detail())

    def p(w):
        return np.sign(w)*abs(w)**power
    phase = rng.uniform(0., tau, 3) if rng is not None else np.zeros(3)
    grit = rng.uniform(0., tau, 3) if rng is not None and rough and fine else np.zeros(3)
    out = []
    for t in np.linspace(-pi/2+.08, pi/2-.08, rows):
        row = []
        for j in range(sides):
            lon = tau*j/sides
            local = np.array((a*p(cos(t))*p(cos(lon)), b*p(cos(t))*p(sin(lon)), c*p(sin(t))))
            if rough:
                bump = sin(3*lon+phase[0])*cos(2*t+phase[1])+.5*sin(5*lon+3*t+phase[2])
                if fine:
                    # Small knobs and dents that only the denser surface can carry.
                    bump += .3*sin(9*lon+grit[0])*cos(7*t+grit[1])+.18*sin(14*lon-11*t+grit[2])
                local *= 1.+rough*bump
            row.append(tuple(np.asarray(centre)+rotation @ local))
        out.append(row)
    m.grid(out, tile, None, None, rect)


def lathe(m, centre, profile, tile, rotation=None, sides=12, rect=(0., 1., 0., 1.), shape=None):
    """Turn a (radius, height) profile about the local Z axis; shape(angle) scales each spoke."""
    rotation = np.eye(3) if rotation is None else np.asarray(rotation)
    sides = round(sides*_detail())
    rows = []
    for r, z in profile:
        row = []
        for j in range(sides):
            a = tau*j/sides
            s = shape(a) if shape else 1.
            row.append(tuple(np.asarray(centre)+rotation @ np.array((r*s*cos(a), r*s*sin(a), z))))
        rows.append(row)
    m.grid(rows, tile, None, None, rect)


def turn(yaw=0., pitch=0., roll=0.):
    """Rotation about Z, then Y, then X. Pure."""
    return np.array(Matrix.Rotation(yaw, 3, "Z") @ Matrix.Rotation(pitch, 3, "Y") @ Matrix.Rotation(roll, 3, "X"))


def loft(m, xs, profile, tile, ulen=None, vlen=None, rect=(0., 1., 0., 1.)):
    """Loft a closed (y, z) profile along X."""
    m.grid([[(x, y, z) for y, z in profile(x)] for x in xs], tile, ulen, vlen, rect)


# Gallery: preview objects that no exporter picks up -----------------------------------------------

def instance(obj, location, mirror=False, rotation=None):
    """A linked gallery copy of a module without its module mark."""
    copy = obj.copy()
    if "module" in copy:
        del copy["module"]
    copy.location = location
    if mirror:
        copy.scale.x = -1
    if rotation is not None:
        copy.rotation_euler = rotation
    STATE["gallery"].objects.link(copy)
    return copy


def gallery_material(name, colour):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = (*colour, 1.)
    bsdf.inputs["Roughness"].default_value = .95
    return mat


def ground(name, y0, y1, x1, colour, z=-.02, x0=-3.):
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata([(x0, y0, z), (x1, y0, z), (x1, y1, z), (x0, y1, z)], [], [(0, 1, 2, 3)])
    mesh.materials.append(gallery_material(name, colour))
    obj = bpy.data.objects.new(name, mesh)
    STATE["gallery"].objects.link(obj)
    return obj


def label(text, location, size=.8):
    """Upright text behind a row, readable from the road side: it runs along +X from location."""
    curve = bpy.data.curves.new("label", "FONT")
    curve.body = text
    curve.size = size
    curve.align_x = "RIGHT"
    obj = bpy.data.objects.new("label", curve)
    obj.location = location
    obj.rotation_euler = (radians(90), 0, radians(180))
    curve.materials.append(gallery_material("label", (.9, .9, .85)))
    STATE["gallery"].objects.link(obj)
    return obj


def lighting(collection, camera_location, camera_rotation, view_location, view_direction, view_distance):
    """Sun, sky, a camera and a Material Preview viewport for the gallery."""
    sun = bpy.data.objects.new("Sun", bpy.data.lights.new("Sun", "SUN"))
    sun.data.energy = 3.5
    sun.rotation_euler = (radians(50), radians(10), radians(150))
    collection.objects.link(sun)
    world = bpy.data.worlds.new("Sky")
    world.use_nodes = True
    world.node_tree.nodes["Background"].inputs["Color"].default_value = (.32, .38, .48, 1.)
    world.node_tree.nodes["Background"].inputs["Strength"].default_value = .8
    bpy.context.scene.world = world
    camera = bpy.data.objects.new("Camera", bpy.data.cameras.new("Camera"))
    camera.location = camera_location
    camera.rotation_euler = camera_rotation
    camera.data.lens = 24
    collection.objects.link(camera)
    bpy.context.scene.camera = camera
    for area in bpy.context.screen.areas:
        if area.type == "VIEW_3D":
            view = area.spaces.active
            view.shading.type = "MATERIAL"
            view.overlay.show_overlays = False
            view.region_3d.view_location = view_location
            view.region_3d.view_rotation = Vector(view_direction).to_track_quat("-Z", "Y")
            view.region_3d.view_distance = view_distance
