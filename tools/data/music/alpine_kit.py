"""The Alpine pass's Blender building kit: geometry gathered by material, in metres, for the pit village, the
grandstand, the gates and the farms (build_alpine_pit.py and the farm script import it).

Coordinates are glTF's: x along the building, y up, z across it. UVs are metres along each face; songalpinepit
divides them by the repeat of each material's photo texture (larch boards, rubble stone, shingles ...), so a board's
grain runs along the board and no texture stretches. Each material's name is the key songalpinepit.SURFACES maps to
its photo, tint and light. Mesh is pure numpy; only objects(), text() and export() use Blender.
"""
from math import cos, pi, sin

import numpy as np


def unit(v):
    """v scaled to length 1. Pure."""
    v = np.asarray(v, float)
    return v/np.linalg.norm(v)


def frame(along, up=(0., 1., 0.)):
    """Rows (along, up, across) of a right-handed frame whose first axis runs along and whose second is as near up as
    possible. Pure."""
    a = unit(along)
    c = unit(np.cross(a, up))
    return np.stack((a, np.cross(c, a), c))


class Mesh:
    """Faces by material: each a polygon of 3D points with a UV in metres at each corner and a smooth flag."""

    def __init__(self):
        self.parts = {}

    def face(self, material, points, uv, smooth=False):
        """Add one polygon, counter-clockwise seen from outside."""
        part = self.parts.setdefault(material, [])
        part.append((np.asarray(points, float), np.asarray(uv, float), smooth))

    def quad(self, material, corners, offset=(0., 0.), grain=None, smooth=False):
        """A flat polygon mapped along its first edge (or along grain), its v across it, in metres."""
        p = np.asarray(corners, float)
        u = unit(p[1]-p[0] if grain is None else grain)
        n = np.cross(p[1]-p[0], p[-1]-p[0])
        v = unit(np.cross(n, u))
        uv = np.column_stack(((p-p[0]) @ u, (p-p[0]) @ v))+offset
        self.face(material, p, uv, smooth)

    def box(self, material, centre, size, axes=np.eye(3), grain=None, offset=None, rng=None, skip=()):
        """A box of full size (along its three axes, rows of axes) around centre. Each face maps u along its longer
        side, or along axis grain when the face holds it; offset (metres) shifts the texture, random with rng.
        skip: faces left out, as (axis, sign) pairs such as (1, -1) for the bottom."""
        c, s, a = np.asarray(centre, float), np.asarray(size, float)/2., np.asarray(axes, float)
        if offset is None:
            offset = rng.uniform(0., 40., 2) if rng is not None else (0., 0.)
        for k in range(3):
            i, j = [m for m in range(3) if m != k]
            for sign in (-1., 1.):
                if (k, int(sign)) in skip:
                    continue
                centre_face = c+sign*s[k]*a[k]
                corners = [centre_face+di*s[i]*a[i]+dj*s[j]*a[j] for di, dj in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
                if np.dot(np.cross(corners[1]-corners[0], corners[2]-corners[0]), sign*a[k]) < 0:
                    corners = corners[::-1]
                ku = grain if grain in (i, j) else (i if s[i] >= s[j] else j)
                kv = j if ku == i else i
                p = np.asarray(corners)
                uv = np.column_stack(((p-c) @ a[ku], (p-c) @ a[kv]))+offset
                self.face(material, p, uv)

    def beam(self, material, a, b, width, height, up=(0., 1., 0.), rng=None):
        """A squared timber from a to b, width across and height up, grain along it."""
        a, b = np.asarray(a, float), np.asarray(b, float)
        axes = frame(b-a, up)
        self.box(material, (a+b)/2., (np.linalg.norm(b-a), height, width), axes, grain=0, rng=rng)

    def log(self, material, a, b, radius, sides=10, rng=None, ends=True):
        """A round log or post from a to b: smooth sides mapped around (u) and along (v), flat end grain."""
        a, b = np.asarray(a, float), np.asarray(b, float)
        axis = unit(b-a)
        side = unit(np.cross(axis, (0., 1., 0.) if abs(axis[1]) < .9 else (1., 0., 0.)))
        other = np.cross(axis, side)
        length = np.linalg.norm(b-a)
        offset = rng.uniform(0., 40., 2) if rng is not None else (0., 0.)
        angles = [2.*pi*k/sides for k in range(sides+1)]
        ring = [cos(t)*side+sin(t)*other for t in angles]
        arc = 2.*pi*radius/sides
        for k in range(sides):
            corners = [a+radius*ring[k], a+radius*ring[k+1], b+radius*ring[k+1], b+radius*ring[k]]
            uv = [(0., k*arc), (0., (k+1)*arc), (length, (k+1)*arc), (length, k*arc)]
            self.face(material, corners, np.asarray(uv)+offset, smooth=True)
        if ends:
            for centre, sign in ((a, -1.), (b, 1.)):
                cap = [centre+radius*r for r in ring[:-1]]
                if sign < 0:
                    cap = cap[::-1]
                self.face(material, cap, [(radius*cos(t), radius*sin(t)) for t in angles[:-1]][::int(sign)])

    def blob(self, material, centre, radius, squash=(1., 1., 1.), rng=None, jitter=.25):
        """A lumpy low ball (12 corners): a leaf cluster or a flower head."""
        t = (1.+5.**.5)/2.
        v = np.array([(-1, t, 0), (1, t, 0), (-1, -t, 0), (1, -t, 0), (0, -1, t), (0, 1, t), (0, -1, -t), (0, 1, -t),
                      (t, 0, -1), (t, 0, 1), (-t, 0, -1), (-t, 0, 1)], float)
        v = v/np.linalg.norm(v, axis=1, keepdims=True)
        if rng is not None:
            v *= 1.+rng.uniform(-jitter, jitter, (12, 1))
        p = np.asarray(centre)+v*radius*np.asarray(squash)
        for f in ((0, 11, 5), (0, 5, 1), (0, 1, 7), (0, 7, 10), (0, 10, 11), (1, 5, 9), (5, 11, 4), (11, 10, 2),
                  (10, 7, 6), (7, 1, 8), (3, 9, 4), (3, 4, 2), (3, 2, 6), (3, 6, 8), (3, 8, 9), (4, 9, 5), (2, 4, 11),
                  (6, 2, 10), (8, 6, 7), (9, 8, 1)):
            self.face(material, p[list(f)], v[list(f), :2]*radius, smooth=True)

    def extend(self, other, offset=(0., 0., 0.), axes=np.eye(3)):
        """Add every face of other, turned by axes (rows: where other's x, y, z go) and moved by offset."""
        a = np.asarray(axes, float)
        for material, faces in other.parts.items():
            for points, uv, smooth in faces:
                self.face(material, points @ a+offset, uv, smooth)

    def count(self):
        """Corners in all faces: about the vertices the export writes. Pure."""
        return sum(len(p) for faces in self.parts.values() for p, _, _ in faces)


def text(mesh, material, label, origin, right, up, height, depth=.012):
    """Raise label in Blender's built-in font onto mesh: its baseline at origin, along right, letters height tall."""
    import bpy
    curve = bpy.data.curves.new("label", "FONT")
    curve.body = label
    curve.align_x = "CENTER"
    curve.extrude = depth/2.
    holder = bpy.data.objects.new("label", curve)
    bpy.context.scene.collection.objects.link(holder)
    depsgraph = bpy.context.evaluated_depsgraph_get()
    data = holder.evaluated_get(depsgraph).to_mesh()
    v = np.array([vertex.co[:] for vertex in data.vertices])
    # Blender's font: capital height about 0.72 of the size.
    scale = height/.72
    right, up = unit(right), unit(up)
    out = np.cross(right, up)
    world = np.asarray(origin)+v[:, :1]*scale*right+v[:, 1:2]*scale*up+(v[:, 2:3]+depth/2.)*out
    for polygon in data.polygons:
        index = list(polygon.vertices)
        mesh.face(material, world[index], v[index, :2]*scale)
    holder.to_mesh_clear()
    bpy.data.objects.remove(holder)
    bpy.data.curves.remove(curve)


def colours():
    """Viewport colours of the kit's materials, so Blender previews read; the KN5 takes photos instead."""
    return {"larch": (.32, .19, .10), "greywood": (.36, .34, .31), "shingle": (.30, .29, .27), "rubble": (.45, .42, .35),
            "ashlar": (.55, .50, .43), "plaster": (.85, .84, .80), "green": (.08, .22, .12), "red": (.55, .05, .04),
            "geranium": (.75, .04, .05), "leaf": (.08, .22, .05), "iron": (.05, .05, .05), "glass": (.06, .08, .10),
            "lamp": (1., .85, .6), "paint": (.92, .90, .84), "banner": (.40, .06, .05), "rubber": (.03, .03, .03),
            "steel": (.45, .47, .5), "blue": (.05, .12, .32),
            "canvas": (.55, .5, .4), "screen": (.1, .3, .5), "yellow": (.8, .55, .05), "brass": (.6, .45, .2), "sign": (.06, .18, .10), "lens": (.3, .02, .02), "gold": (.7, .55, .2)}


def objects(mesh, prefix, collection=None):
    """Blender objects of mesh, one per material, named '<prefix> <material>', glTF axes turned into Blender's."""
    import bpy
    palette = colours()
    result = []
    for material, faces in mesh.parts.items():
        verts, polys, uvs, smooth = [], [], [], []
        for points, uv, flag in faces:
            polys.append(list(range(len(verts), len(verts)+len(points))))
            verts.extend(points)
            uvs.extend(uv)
            smooth.append(flag)
        v = np.asarray(verts)
        blender = np.column_stack((v[:, 0], -v[:, 2], v[:, 1]))
        data = bpy.data.meshes.new(f"{prefix} {material}")
        data.from_pydata(blender.tolist(), [], polys)
        layer = data.uv_layers.new(name="UVMap")
        layer.data.foreach_set("uv", np.asarray(uvs, np.float32).ravel())
        data.polygons.foreach_set("use_smooth", smooth)
        # One vertex per corner position: a geranium head keeps 12 vertices instead of 60. Flat faces still get their
        # own normals in the export, which splits a vertex where its faces' normals or UVs differ.
        import bmesh
        welded = bmesh.new()
        welded.from_mesh(data)
        bmesh.ops.remove_doubles(welded, verts=welded.verts, dist=1e-4)
        welded.to_mesh(data)
        welded.free()
        data.validate()
        mat = bpy.data.materials.get(material) or bpy.data.materials.new(material)
        mat.diffuse_color = (*palette.get(material, (.5, .5, .5)), 1.)
        if not mat.node_tree:
            mat.use_nodes = True
        mat.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = mat.diffuse_color
        data.materials.append(mat)
        obj = bpy.data.objects.new(f"{prefix} {material}", data)
        (collection or bpy.context.scene.collection).objects.link(obj)
        result.append(obj)
    return result


def export(path, objs):
    """Write objs as a GLB at path (glTF axes, no images: songalpinepit takes the photos by material name)."""
    import bpy
    bpy.ops.object.select_all(action="DESELECT")
    for obj in objs:
        obj.select_set(True)
    path.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.export_scene.gltf(filepath=str(path), use_selection=True, export_format="GLB", export_animations=False,
                              export_image_format="NONE", export_yup=True, export_apply=True)
