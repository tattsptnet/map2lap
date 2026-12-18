"""Generate the Garage's E30 kit in metres. Run with blender -b -t 4 --python tools/garage_parts.py."""
import math
from pathlib import Path

import bmesh
import bpy
from mathutils import Vector

OUT = Path(__file__).resolve().parents[1] / "assets/garage"


def finish(name, rgb, roughness, metallic):
    """Add a Blender material. Exported linear colours also drive the KN5 textures."""
    mat = bpy.data.materials.new(name)
    mat.diffuse_color = (*rgb, 1)
    mat.metallic = metallic
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = (*rgb, 1)
    bsdf.inputs["Roughness"].default_value = roughness
    bsdf.inputs["Metallic"].default_value = metallic
    mat.roughness = roughness
    return mat


def xyz(x, y, z):
    """Convert E30 model coordinates to Blender Z-up. Pure."""
    return Vector((x, -z, y))


def solid(name, material, a, b, edge=.001):
    """Join two ordered polygon outlines into a closed, bevelled part."""
    n = len(a)
    faces = [list(range(n)), list(range(n, 2*n))]
    faces += [(i, (i+1) % n, (i+1) % n + n, i+n) for i in range(n)]
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(a+b, [], faces)
    bm = bmesh.new()
    bm.from_mesh(mesh)
    bmesh.ops.recalc_face_normals(bm, faces=list(bm.faces))
    bm.to_mesh(mesh)
    bm.free()
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(obj)
    obj.data.materials.append(material)
    if edge:
        bevel = obj.modifiers.new("Edge radius", "BEVEL")
        bevel.width = edge
        bevel.segments = 2
        bevel.limit_method = "ANGLE"
    return obj


def plate(name, material, x, thickness, yz):
    """A vertical plate between the given x limits."""
    solid(name, material, *[[xyz(s, y, z) for y, z in yz] for s in (x-thickness/2, x+thickness/2)])


def rod(name, material, a, b, radius, sides=10):
    """A stay or fastener extending from a to b."""
    axis = (b-a).normalized()
    u = axis.orthogonal().normalized() * radius
    v = axis.cross(u)
    angles = [i*math.tau/sides for i in range(sides)]
    solid(name, material, *[[p + u*math.cos(t) + v*math.sin(t) for t in angles] for p in (a, b)], edge=0)


def splitter(race):
    """Wrap the E30 nose. The plate's rear overlaps the underside of the stock carbon lip."""
    half = .87 if race else .82
    lip = .14 if race else .07
    # Trace the change in depth across the stock lower bumper, then round the outside corners.
    profile = [(0, 2.091), (.26, 2.068), (.54, 2.017), (.70, 1.98),
               (half-.055, 1.925), (half-.012, 1.879), (half, 1.83)]
    right = [(x, z + lip) for x, z in profile] + [(half, 1.72), (.77, 1.707), (.61, 1.838), (.28, 1.933)]
    outline = right + [(-x, z) for x, z in reversed(right[1:])]
    def level(y):
        return [xyz(x, y, z) for x, z in outline]
    solid("Composite splitter", carbon, level(.121 if race else .128), level(.145), .002)
    for side in (-1, 1):
        for x, z in profile[1:4]:
            p = xyz(side*x, .145, z + lip*.5)
            rod("Countersunk bolt", metal, p, p+xyz(0, .002, 0), .006, 6)
        if race:
            plate("Air fence", carbon, side*.861, .008,
                  [(.125, 1.74), (.125, 1.976), (.155, 1.976), (.245, 1.862), (.255, 1.745)])
            plate("Fence stripe", accent, side*.865, .002,
                  [(.143, 1.75), (.143, 1.94), (.153, 1.94), (.16, 1.75)])
            a, b = xyz(side*.51, .142, 2.135), xyz(side*.44, .343, 2.002)
            rod("Adjustable stay", metal, a, b, .0045)
            for p, q in ((a, b), (b, a)):
                rod("Stay sleeve", alloy, p, p.lerp(q, .17), .009, 8)


def wing(gt):
    """An inverted cambered foil with rounded leading edge and twin swept pylons on the boot."""
    half, chord, height, centre = (.77, .26, 1.24, -2.01) if gt else (.69, .20, 1.12, -1.96)
    def section(x):
        profile = [(0, 0), (.04, .023), (.16, .025), (.42, .015), (.75, .02), (1, .06),
                   (1, .04), (.74, -.024), (.48, -.063), (.26, -.085), (.11, -.077), (.035, -.05)]
        return [xyz(x, height + chord*(y+(t-.5)*(.13 if gt else .06)), centre+(.5-t)*chord) for t, y in profile]
    solid("Inverted foil", carbon, section(-half), section(half), .0015)
    for side in (-1, 1):
        x = .415*side
        plate("Boot foot", alloy, x, .060, [(.88, -1.81), (.914, -1.81), (.912, -1.94), (.88, -1.94)])
        plate("Swept upright", alloy, x, .012,
              [(.91, -1.83), (.91, -1.916), (height-.067, centre-.038),
               (height-.008, centre-.06), (height-.01, centre+.053)])
        plate("Saddle", carbon, x, .033,
              [(height-.036, centre+.033), (height-.036, centre-.045),
               (height-.008, centre-.06), (height-.012, centre+.049)])
        for z in (-1.924, -1.827):
            for dx in (-.019, .019):
                rod("Hex bolt", metal, xyz(x+dx, .91, z), xyz(x+dx, .917, z), .005, 6)
        for z in (centre+.013, centre-.028):
            rod("Pivot", metal, xyz(x-.019, height-.025, z), xyz(x+.019, height-.025, z), .006)
        tip = half * side
        def fin(points):
            return [(height + y*chord, centre + z*chord) for z, y in points]
        plate("Endplate", carbon, tip, .007, fin([(.55, -.13), (.53, .10), (-.46, .32), (-.6, .31),
             (-.59, -.22 if gt else -.10), (-.36, -.22 if gt else -.10), (.43, -.20)]))
        plate("Apex stripe", accent, tip+side*.004, .0015, fin([(.48, .016), (.48, .058), (-.55, .28), (-.43, .2)]))
        for z in (-.3, .32):
            y = height + chord*(-z*.1-.012)
            rod("Foil pin", metal, xyz(tip-.006, y, centre+z*chord), xyz(tip+.006, y, centre+z*chord), .0045)


bpy.ops.wm.read_factory_settings(use_empty=True)
carbon = finish("Graphite", (.035, .043, .057), .34, .18)
alloy = finish("Anodized", (.09, .11, .13), .38, .68)
metal = finish("Stainless", (.55, .59, .66), .2, .82)
accent = finish("Vermilion", (.85, .045, .008), .32, .18)
OUT.mkdir(parents=True, exist_ok=True)
for key, draw, racing in (("club", splitter, False), ("race", splitter, True), ("sport", wing, False), ("gt", wing, True)):
    bpy.ops.object.select_all(action="DESELECT")
    before = set(bpy.data.objects)
    draw(racing)
    objects = set(bpy.data.objects)-before
    group = bpy.data.collections.new(key.title())
    bpy.context.scene.collection.children.link(group)
    for obj in objects:
        obj.select_set(True)
        group.objects.link(obj)
        bpy.context.scene.collection.objects.unlink(obj)
    bpy.ops.export_scene.gltf(filepath=str(OUT / (key+".glb")), export_format="GLB",
                              export_apply=True, use_selection=True, export_cameras=False)
    # Display all four assemblies side by side in the source file, after AC-space export.
    for obj in objects:
        obj.location = (-1 if racing else 1, (1.51 if draw == splitter else -1.55), -.86 if draw == wing else 0)

bpy.ops.object.select_all(action="DESELECT")
for area in bpy.context.screen.areas:
    if area.type == "VIEW_3D":
        view = area.spaces.active
        view.overlay.show_overlays = False
        view.shading.color_type = "MATERIAL"
        view.shading.show_cavity = True
        view.shading.cavity_type = "BOTH"
        view.region_3d.view_distance = 4.1
        view.region_3d.view_location = (0, 0, .18)
        view.region_3d.view_rotation = Vector((-.46, 1, -.62)).to_track_quat("-Z", "Y")
bpy.ops.wm.save_as_mainfile(filepath=str(OUT / "E30.blend"), compress=True)
