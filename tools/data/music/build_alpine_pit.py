"""Build the Alpine pass's pit village, pit wall, grandstand and gates: blender -b -P tools/data/music/build_alpine_pit.py
[-- [--preview DIR] [parts ...]]

Parts (default all), each written to assets/music/<name>.glb in glTF axes, metres:

- shingles: bakes the larch shingle roof texture (assets/textures/AlpineShingles) with Cycles from modelled shingles,
  three courses deep, so every roof of the pass shows real overlaps, butt ends and grain.
- alpine_pitlane: four timber farmhouses of five boxes each along the pit lane, x along the lane (bays every 9.6 m
  around x = 0, songpit.BAY), z metres right of the race edge (fronts from 14 m, back walls at 22.6 m, as
  songpit.PitLane.width leaves room for). Rubble stone piers, larch lintels with hanging number boards, folded barn
  doors, a workshop in every box (alpine_boxes), flags, painted marks on the ground, an upper storey of larch boards with shuttered windows and geraniums, balconies on the middle houses, shingle
  roofs with snow guards, and a clock turret with an onion dome over the start line.
- alpine_pitwall: an 8 m module of the dry-stone pit wall with its larch coping, centred on the physical divider.
- alpine_pitstand: a crew's stand with screens on the pit wall (alpine_boxes.stand).
- alpine_grandstand: a covered larch grandstand of ten rows, its front at z = 0 and rising away from the road, with a
  carved valance, a title board (material banner) and a string of pennants.
- alpine_gate: the start and finish gate kit across the road (x to the left, y up, z forward along the road, so the
  frame turns into the road's without a mirror): a log crib tower, one
  2 m module of the covered truss span, the sign (material sign) and six start lamp lenses (Lens 0 .. Lens 5) in their
  housing, which songalpinepit assembles to the road's width.

Materials are named by songalpinepit.SURFACES (larch, rubble, shingle ...); UVs are metres along each face.
"""
from math import atan2, cos, pi, radians, sin, tan
from pathlib import Path
import sys

import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import alpine_boxes as boxes  # noqa: E402
import alpine_kit as kit  # noqa: E402
from alpine_kit import Mesh, frame  # noqa: E402

ROOT = Path(__file__).resolve().parents[3]
MUSIC = ROOT/"assets/music"
TEXTURES = ROOT/"assets/textures"
X, Y, Z = np.eye(3)
BAY = 9.6
# Pit village: ground floor front and back, storey heights, the upper storey's overhang and the roof.
FRONT, BACK = 14.4, 22.6
GROUND, UPPER, JUT = 4.4, 3.0, .4
PITCH, EAVE = radians(22.), 1.5


def reset():
    """An empty scene with Cycles and the Standard view transform."""
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = 24
    scene.view_settings.view_transform = "Standard"
    return scene


# ---------------------------------------------------------------- shingles

def bake_shingles(size=2048, tile=2.):
    """Bake a tileable tile metres square of larch shingles into AlpineShingles' colour and DirectX normal maps."""
    reset()
    rng = np.random.default_rng(83)
    courses, exposure, length = 16, tile/16, .40
    thick = .012
    tilt = thick/exposure
    grain = bpy.data.images.load(str(TEXTURES/"Planks023A/Planks023A_2K-JPG_Color.jpg"))
    verts, faces, uvs, tints = [], [], [], []
    # Height of the topmost shingle at each pixel (rows from the top of the image, the upslope side), in metres.
    height = np.zeros((size, size), np.float32)
    upslope = tile/2-(np.arange(size)+.5)*tile/size
    rows = []
    for c in range(courses):
        x, row = 0., []
        while x < tile-.02:
            w = min(rng.uniform(.07, .17), tile-x)
            row.append((x, w-rng.uniform(.002, .006), rng.uniform(.85*thick, 1.15*thick), rng.uniform(-.006, .006)))
            x += w
        rows.append((rng.uniform(0., tile), row))
    for c in range(-3, courses+1):
        shift, row = rows[c % courses]
        y0 = c*exposure-tile/2
        for x, w, t, slide in row:
            tint = (1.+rng.normal(0., .12))*np.array([1., .97+rng.normal(0., .03), .93+rng.normal(0., .05)])
            if rng.random() < .12:
                tint *= .7
            u0 = rng.uniform(0., 10.)
            for wrap in (-tile, 0., tile):
                x0 = (x+shift) % tile-tile/2+wrap
                if x0 > tile/2+.05 or x0+w < -tile/2-.05:
                    continue
                y_b, y_t = y0+slide, y0+slide+length
                z_b, z_t = 3*thick, 3*thick-length*tilt
                box = [(x0, y_b, z_b), (x0+w, y_b, z_b), (x0+w, y_t, z_t), (x0, y_t, z_t),
                       (x0, y_b, z_b+t), (x0+w, y_b, z_b+t), (x0+w, y_t, z_t+t), (x0, y_t, z_t+t)]
                inside = (upslope > y_b) & (upslope < y_t)
                left, right = (int(np.clip(round((e+tile/2)*size/tile), 0, size)) for e in (x0, x0+w))
                if inside.any() and right > left:
                    surface = (z_b+t-(upslope[inside]-y_b)*tilt)[:, None]
                    height[inside, left:right] = np.maximum(height[inside, left:right], surface)
                n = len(verts)
                verts.extend(box)
                for f in ((4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (3, 0, 4, 7), (0, 3, 2, 1)):
                    faces.append([n+i for i in f])
                    uvs.extend([((box[i][1]-y_b)/2.+u0, (box[i][0]-x0)/2.) for i in f])
                tints.append((n, tint))
    mesh = bpy.data.meshes.new("shingles")
    mesh.from_pydata(verts, [], faces)
    layer = mesh.uv_layers.new(name="UVMap")
    layer.data.foreach_set("uv", np.asarray(uvs, np.float32).ravel())
    colour = mesh.color_attributes.new("tint", "FLOAT_COLOR", "POINT")
    rgba = np.ones((len(verts), 4), np.float32)
    for n, tint in tints:
        rgba[n:n+8, :3] = np.clip(tint, 0., 2.)
    colour.data.foreach_set("color", rgba.ravel())
    high = bpy.data.objects.new("shingles", mesh)
    bpy.context.scene.collection.objects.link(high)
    mat = bpy.data.materials.new("shingle")
    mat.use_nodes = True
    nodes, links = mat.node_tree.nodes, mat.node_tree.links
    tex = nodes.new("ShaderNodeTexImage")
    tex.image = grain
    attr = nodes.new("ShaderNodeVertexColor")
    attr.layer_name = "tint"
    mix = nodes.new("ShaderNodeMixRGB")
    mix.blend_type = "MULTIPLY"
    mix.inputs[0].default_value = 1.
    links.new(tex.outputs["Color"], mix.inputs[1])
    links.new(attr.outputs["Color"], mix.inputs[2])
    # Weathered larch turns silver: the brown-grey photo boards lifted towards grey.
    bright = nodes.new("ShaderNodeMixRGB")
    bright.blend_type = "MULTIPLY"
    bright.inputs[0].default_value = 1.
    bright.inputs[2].default_value = (1.25, 1.2, 1.15, 1.)
    links.new(mix.outputs[0], bright.inputs[1])
    links.new(bright.outputs[0], nodes["Principled BSDF"].inputs["Base Color"])
    mesh.materials.append(mat)
    bpy.ops.mesh.primitive_plane_add(size=tile)
    low = bpy.context.active_object
    target = bpy.data.materials.new("target")
    target.use_nodes = True
    low.data.materials.append(target)
    result = {}
    for kind in ("DIFFUSE", "AO"):
        image = bpy.data.images.new(kind, size, size, float_buffer=True)
        image.colorspace_settings.name = "Non-Color"
        node = target.node_tree.nodes.new("ShaderNodeTexImage")
        node.image = image
        target.node_tree.nodes.active = node
        bpy.ops.object.select_all(action="DESELECT")
        high.select_set(True)
        low.select_set(True)
        bpy.context.view_layer.objects.active = low
        options = dict(type=kind, use_selected_to_active=True, cage_extrusion=.08, max_ray_distance=.2, margin=0)
        if kind == "DIFFUSE":
            options["pass_filter"] = {"COLOR"}
        bpy.ops.object.bake(**options)
        pixels = np.empty(size*size*4, np.float32)
        image.pixels.foreach_get(pixels)
        result[kind] = pixels.reshape(size, size, 4)[::-1, :, :3].copy()
        print(f"Shingles: {kind} baked", flush=True)
    occlusion = result["AO"].mean(axis=2, keepdims=True)
    albedo = np.clip(result["DIFFUSE"]*(.35+.65*occlusion), 0., 1.)
    rgb = np.where(albedo <= .0031308, albedo*12.92, 1.055*np.power(albedo, 1/2.4)-.055)
    # Weathered larch is silver: two fifths of the colour gives way to its grey, a little brighter.
    grey = rgb.mean(axis=2, keepdims=True)*np.array([1.02, 1., .97])
    rgb = np.clip((.6*rgb+.4*grey)*1.15, 0., 1.)
    # All shingles lie at one tilt, so a baked normal map would be flat. The relief is in their steps: normals from the
    # height (rows run down the image), plus the grain's own fine relief from its brightness.
    height = height+.0006*(grey[..., 0]/grey.mean()-1.)
    for axis in (0, 1):
        height = (np.roll(height, 1, axis)+2.*height+np.roll(height, -1, axis))/4.
    pixel = tile/size
    du = (np.roll(height, -1, 1)-np.roll(height, 1, 1))/(2.*pixel)
    dv = (np.roll(height, -1, 0)-np.roll(height, 1, 0))/(2.*pixel)
    # DirectX: green points down the image. Steps are near vertical; a slope of 1.5 keeps their shading soft.
    normal = np.stack((-np.clip(du, -1.5, 1.5), -np.clip(dv, -1.5, 1.5), np.ones_like(du)), axis=2)
    normal = normal/np.linalg.norm(normal, axis=2, keepdims=True)*.5+.5
    folder = TEXTURES/"AlpineShingles"
    folder.mkdir(parents=True, exist_ok=True)
    _save_jpeg(rgb, folder/"AlpineShingles_2K-JPG_Color.jpg")
    _save_jpeg(normal, folder/"AlpineShingles_2K-JPG_NormalDX.jpg")


def _save_jpeg(rgb, path):
    """Write rows-from-the-top RGB values 0..1 as a JPEG, unchanged by colour management."""
    h, w = rgb.shape[:2]
    image = bpy.data.images.new(path.stem, w, h)
    image.colorspace_settings.name = "Non-Color"
    rgba = np.ones((h, w, 4), np.float32)
    rgba[..., :3] = rgb
    image.pixels.foreach_set(np.ascontiguousarray(rgba[::-1]).ravel())
    image.filepath_raw = str(path)
    image.file_format = "JPEG"
    bpy.context.scene.render.image_settings.quality = 92
    image.save()


# ---------------------------------------------------------------- shared pieces

def boards(mesh, material, a, b, height, normal, rng, pitch=.24, batten=.05, depth=.03, top=None):
    """A wall of vertical boards from a to b (bottom corners), height tall (or up to top(x) along it), its battens
    standing out along normal. The wall itself is one slab with the photo boards running up it."""
    a, b, n = np.asarray(a, float), np.asarray(b, float), kit.unit(normal)
    along = kit.unit(b-a)
    width = np.linalg.norm(b-a)
    up = Y
    count = max(1, int(width/pitch))
    for k in range(count+1):
        s = min(k*pitch, width)
        h = height if top is None else top(s)
        base = a+along*s
        mesh.box(material, base+up*h/2+n*depth/2, (batten, h, depth), np.stack((along, up, n)), grain=1, rng=rng)
    corners = [a, b, b+up*(height if top is None else top(width)), a+up*(height if top is None else top(0.))]
    if top is not None:
        steps = np.linspace(0., width, 12)
        corners = [a, b]+[a+along*s+up*top(s) for s in steps[::-1]]
    mesh.quad(material, corners, offset=rng.uniform(0., 30., 2), grain=up)


def window(mesh, centre, normal, rng, width=.9, height=1.1, shutters=True, flowers=True):
    """A window in a wall facing normal: white frame and cross, dark panes, open green shutters, a flower box."""
    n = kit.unit(normal)
    along = kit.unit(np.cross(Y, n))
    c = np.asarray(centre, float)
    axes = np.stack((along, Y, n))
    # Set on the boards: the panes just in front of the battens (BOARD_DEPTH), the frame and cross before them.
    mesh.box("glass", c+n*.04, (width, height, .02), axes)
    for dx in (-1, 1):
        mesh.box("paint", c+along*dx*(width/2+.04)+n*.08, (.08, height+.16, .08), axes, grain=1)
    for dy in (-1, 1):
        mesh.box("paint", c+Y*dy*(height/2+.04)+n*.08, (width+.16, .08, .08), axes)
    mesh.box("paint", c+n*.07, (.05, height, .05), axes, grain=1)
    mesh.box("paint", c+n*.07, (width, .05, .05), axes)
    mesh.box("paint", c-Y*(height/2+.11)+n*.12, (width+.3, .06, .22), axes)
    if shutters:
        for dx in (-1, 1):
            middle = c+along*dx*(width*.75+.12)+n*.06
            mesh.box("green", middle, (width/2, height+.1, .04), axes, grain=1, rng=rng)
            for k in range(6):
                mesh.box("green", middle+Y*(k-2.5)*height/6+n*.03, (width/2-.06, .05, .03), axes)
    if flowers:
        flower_box(mesh, c-Y*(height/2+.28)+n*.24, along, n, width+.2, rng)


def flower_box(mesh, centre, along, n, length, rng):
    """A larch box of red geraniums spilling over its front."""
    c = np.asarray(centre, float)
    mesh.box("larch", c, (length, .22, .24), np.stack((along, Y, n)), rng=rng)
    for k in range(int(length*16)):
        s = rng.uniform(-length/2+.05, length/2-.05)
        out = rng.uniform(-.1, .16)
        p = c+along*s+n*out+Y*(.13+rng.uniform(0., .14)-max(0., out-.08)*1.4)
        mesh.blob("leaf", p, rng.uniform(.06, .09), (1., .6, 1.), rng)
    for k in range(int(length*14)):
        s = rng.uniform(-length/2+.05, length/2-.05)
        p = c+along*s+n*rng.uniform(-.08, .18)+Y*rng.uniform(.22, .36)
        mesh.blob("geranium", p, rng.uniform(.04, .06), (1., .9, 1.), rng)


def lantern(mesh, base, n, rng):
    """A wrought-iron wall lantern on its bracket, its glass the box light material (songpit.BOX_LIGHT)."""
    n = kit.unit(n)
    along = kit.unit(np.cross(Y, n))
    axes = np.stack((along, Y, n))
    base = np.asarray(base, float)
    mesh.box("iron", base, (.16, .24, .04), axes)
    mesh.box("iron", base+n*.22+Y*.05, (.03, .03, .44), axes, grain=2)
    body = base+n*.42-Y*.12
    mesh.box("lamp", body, (.2, .28, .2), axes)
    for dx in (-1, 1):
        for dz in (-1, 1):
            mesh.box("iron", body+along*dx*.1+n*dz*.1, (.025, .3, .025), axes, grain=1)
    mesh.box("iron", body+Y*.18, (.28, .05, .28), axes)
    mesh.box("iron", body+Y*.24, (.14, .08, .14), axes)
    mesh.box("iron", body-Y*.16, (.24, .04, .24), axes)


def gable_roof(mesh, x0, x1, z0, z1, wall_top, rng, eave=EAVE, gables=(1., 1.), guards=True):
    """A shingle roof over x0..x1, z0..z1 with its ridge along x: boarded underside, rafters with their heads under
    the eaves, fascias, purlin ends out of both gables, a ridge cap and, on the front slope, a snow guard of two logs.
    gables: overhang beyond x0 and x1; 0 where the roof meets a neighbour's of the same height."""
    mid = (z0+z1)/2
    half = (z1-z0)/2+eave
    rise = half*tan(PITCH)
    ridge = wall_top+((z1-z0)/2)*tan(PITCH)
    xa, xb = x0-gables[0], x1+gables[1]
    thick = .14
    for side in (-1, 1):
        # A slope from the ridge down to its eave.
        eave_z = mid+side*half
        eave_y = ridge-rise
        top = [(xa, ridge+thick, mid), (xb, ridge+thick, mid), (xb, eave_y+thick, eave_z), (xa, eave_y+thick, eave_z)]
        if side > 0:
            top = [top[0], top[3], top[2], top[1]]
        mesh.quad("shingle", top, offset=rng.uniform(0., 30., 2), grain=X)
        under = [(p[0], p[1]-thick, p[2]) for p in top[::-1]]
        mesh.quad("greywood", under, offset=rng.uniform(0., 30., 2), grain=X)
        # Fascia along the eave and up both verges.
        mesh.box("larch", ((xa+xb)/2, eave_y+thick/2, eave_z+side*.03), (xb-xa, thick+.1, .05), rng=rng)
        for x in [x for x, g in ((xa, gables[0]), (xb, gables[1])) if g > 0]:
            a, b = np.array((x, ridge+thick/2, mid)), np.array((x, eave_y+thick/2, eave_z))
            mesh.beam("larch", a+X*np.sign(x-(xa+xb)/2)*.03, b+X*np.sign(x-(xa+xb)/2)*.03, .05, thick+.22, rng=rng)
        # Rafters every 0.9 m below the boarding, their heads out under the eave.
        for x in np.arange(xa+.3, xb-.2, .9):
            a = np.array((x, ridge-thick-.09, mid))
            b = np.array((x, eave_y-thick-.09+.02, eave_z-side*.05))
            mesh.beam("larch", a, b, .12, .18, rng=rng)
        if guards and side < 0:
            # Snow guard: two round logs on iron brackets a metre and a half up from the eave.
            t = 1.5/half
            y = eave_y+thick+.12+t*rise
            z = eave_z-side*1.5
            for x in np.arange(xa+.4, xb, 1.8):
                mesh.box("iron", (x, y, z), (.04, .3, .04))
            for dy in (0., .15):
                mesh.log("larch", (xa+.1, y+dy, z), (xb-.1, y+dy, z), .07, 8, rng=rng)
    # Ridge cap and purlins: the ridge beam and two side purlins whose heads stand out of the gables.
    mesh.box("larch", ((xa+xb)/2, ridge+thick+.06, mid), (xb-xa, .12, .34), rng=rng)
    for dz, y in ((0., ridge-thick-.2), (-.55*half, ridge-.55*rise-thick-.2), (.55*half, ridge-.55*rise-thick-.2)):
        mesh.box("larch", ((xa+xb)/2, y, mid+dz), (xb-xa+.5, .28, .22), grain=0, rng=rng)
    return ridge


# ---------------------------------------------------------------- the pit village

PIER = 1.4
# Where the cars stop (songpit.PitLane.bays), and the thickness of the wall between two boxes.
STALL, PARTY = 12., .5


def pier(mesh, px, rng, plaster):
    """The wall between two boxes at px: rubble stone (or limed, with cut corner stones showing) the depth of the
    boxes, widened at the front into a pier that carries a wall lantern."""
    stone = "plaster" if plaster else "rubble"
    mesh.box(stone, (px, GROUND/2, (FRONT+.7+BACK)/2), (PARTY, GROUND, BACK-FRONT-.7), rng=rng)
    mesh.box(stone, (px, GROUND/2, FRONT+.35), (PIER, GROUND, .7), rng=rng)
    if plaster:
        for k in range(7):
            mesh.box("ashlar", (px, k*.62+.3, FRONT-.01), (PIER+.02 if k % 2 else PIER-.3, .5, .04), rng=rng)
    lantern(mesh, (px, 3.2, FRONT-.01), -Z, rng)


def bay(mesh, x, number, rng):
    """One garage box of 9.6 m around x between its piers: lintel, hanging number board, ceiling joists, folded barn
    doors, limewashed walls, a workshop (alpine_boxes.furnish) and its lamp."""
    half = BAY/2-PARTY/2
    opening = BAY-PIER
    back = BACK-.35
    mesh.box("larch", (x, GROUND-.24, FRONT+.1), (opening+.6, .48, .55), grain=0, rng=rng)
    boxes.number_board(mesh, x, GROUND-.99, FRONT+.1, number)
    # Ceiling of boards on joists; the joist heads carry the upper storey's overhang.
    mesh.box("greywood", (x, GROUND+.06, (FRONT+BACK)/2), (BAY, .12, BACK-FRONT), rng=rng, skip=((1, 1),))
    for jx in np.arange(x-BAY/2+.6, x+BAY/2-.3, .8):
        mesh.box("larch", (jx, GROUND-.1, (FRONT-JUT-.15+BACK)/2), (.16, .22, BACK-FRONT+JUT+.15), grain=2, rng=rng)
    boxes.walls(mesh, x, half, GROUND, FRONT+.7, back, rng)
    boxes.furnish(mesh, x, number, back, rng)
    boxes.lamps(mesh, x, GROUND, FRONT+1.6, back-1.6)
    # Barn doors folded inward against the side walls: vertical boards on ledges with a diagonal brace.
    for side in (-1, 1):
        wx = x+side*(half-.12)
        axes = np.stack((Z, Y, X))
        centre = np.array((wx, 2.0, FRONT+.75+1.95))
        mesh.box("larch", centre, (3.9, 3.9, .06), axes, grain=1, rng=rng)
        for dy in (-1.4, 0., 1.4):
            mesh.box("larch", centre+Y*dy-side*X*.06, (3.8, .16, .05), axes, rng=rng)
        for dy in (-1.4, 1.4):
            mesh.box("iron", centre+Y*dy-side*X*.09-Z*1.2, (1.4, .07, .015), axes)
        mesh.beam("larch", centre+Y*-1.4+Z*-1.7-side*X*.062, centre+Y*1.4+Z*1.7-side*X*.062, .045, .16, rng=rng)


def house(mesh, first, count, rng, plaster, balcony, raise_roof, gables):
    """Five boxes under one roof: the boxes, the boarded upper storey with windows, a balcony or not, the roof.
    The piers between the boxes are pitlane's, built once for both neighbours."""
    x0 = BAY*(first-10)
    x1 = x0+BAY*count
    for k in range(count):
        bay(mesh, x0+BAY*(k+.5), first+k+1, rng)
    front = FRONT-JUT
    top = GROUND+UPPER+raise_roof
    # Sill beam along the front, then vertical boards to the eaves, front and back.
    mesh.box("larch", ((x0+x1)/2, GROUND+.14, front+.1), (x1-x0, .28, .36), grain=0, rng=rng)
    boards(mesh, "larch", (x1, GROUND+.28, front), (x0, GROUND+.28, front), top-GROUND-.28, -Z, rng)
    boards(mesh, "larch", (x0, GROUND+.28, BACK), (x1, GROUND+.28, BACK), top-GROUND-.28, Z, rng)
    for k in range(count):
        for dx in (-2.2, 2.2):
            window(mesh, (x0+BAY*(k+.5)+dx, GROUND+1.75, front-.01), -Z, rng, flowers=not balcony)
        window(mesh, (x0+BAY*(k+.5), GROUND+1.75, BACK+.01), Z, rng, shutters=False, flowers=False)
    # Gables: boards up to the roof line, a round hay hatch.
    ridge_rise = (BACK-front)/2*tan(PITCH)
    mid = (front+BACK)/2

    def gable_top(s, depth=BACK-front):
        return top-GROUND-.28+ridge_rise*(1.-abs(s-depth/2)/(depth/2))
    boards(mesh, "larch", (x0, GROUND+.28, front), (x0, GROUND+.28, BACK), 0., -X, rng, top=gable_top)
    boards(mesh, "larch", (x1, GROUND+.28, BACK), (x1, GROUND+.28, front), 0., X,
           rng, top=lambda s: gable_top(BACK-front-s))
    for gx, nx in ((x0, -1), (x1, 1)):
        mesh.log("greywood", (gx+nx*.02, top+1.0, mid), (gx+nx*.06, top+1.0, mid), .45, 16)
    if balcony:
        # Balcony along the upper storey: plank floor on the joist heads, cut-out balusters, a rail, geraniums.
        bz = front-1.15
        mesh.box("larch", ((x0+x1)/2, GROUND+.06, bz+.55), (x1-x0-.6, .1, 1.2), rng=rng)
        for bx in np.arange(x0+.5, x1-.3, .14):
            mesh.box("larch", (bx, GROUND+.6, bz), (.11, .9, .03), grain=1, rng=rng)
            # The cut-out silhouette of each baluster: two notches.
            mesh.box("greywood", (bx+.06, GROUND+.6, bz-.005), (.02, .22, .035))
        mesh.box("larch", ((x0+x1)/2, GROUND+1.1, bz), (x1-x0-.6, .12, .16), grain=0, rng=rng)
        mesh.box("larch", ((x0+x1)/2, GROUND+.12, bz), (x1-x0-.6, .14, .12), grain=0, rng=rng)
        for fx in np.arange(x0+1.2, x1-1., 2.4):
            flower_box(mesh, (fx, GROUND+1.3, bz-.02), X, -Z, 2.0, rng)
        for px in np.arange(x0+.4, x1, BAY):
            # Up to the underside of the eave, which lies lower out here than at the wall.
            h = top-GROUND-1.1*tan(PITCH)-.1
            mesh.box("larch", (px, GROUND+h/2, bz+.05), (.18, h, .18), grain=1, rng=rng)
    ridge = gable_roof(mesh, x0, x1, front, BACK, top, rng, gables=gables)
    if not plaster:
        # A rubble chimney through the back slope with a little shingle cap.
        cx, cz = x0+BAY*1.5, BACK-1.6
        mesh.box("rubble", (cx, ridge-.2, cz), (.7, 2.6, .7), rng=rng)
        mesh.box("shingle", (cx, ridge+1.25, cz), (1.0, .08, 1.0), rng=rng)
        for dx in (-1, 1):
            mesh.box("rubble", (cx+dx*.3, ridge+1.12, cz), (.12, .2, .7))
    return ridge


def onion(mesh, centre, base, rng, material="shingle"):
    """An onion dome: a lathe of 16 sides on the profile of Alpine church turrets, its spike and golden ball."""
    profile = [(1.0, 0.), (1.18, .35), (1.25, .75), (1.12, 1.15), (.78, 1.55), (.42, 1.95), (.22, 2.3), (.16, 2.7),
               (.26, 2.95), (.12, 3.25), (.05, 3.5)]
    c = np.asarray(centre, float)
    sides = 16
    rings = [[c+np.array((r*base*cos(2*pi*k/sides), h, r*base*sin(2*pi*k/sides))) for k in range(sides+1)]
             for r, h in profile]
    for i in range(len(rings)-1):
        lower, upper = rings[i], rings[i+1]
        for k in range(sides):
            mesh.face(material, [lower[k+1], lower[k], upper[k], upper[k+1]],
                      [(k*.4, i*.4), (k*.4+.4, i*.4), (k*.4+.4, i*.4+.4), (k*.4, i*.4+.4)], smooth=True)
    mesh.blob("gold", c+Y*3.75, .2)
    mesh.box("iron", c+Y*4.3, (.04, 1.0, .04), grain=1)


def clock(mesh, centre, n, rng):
    """A clock face: white dial, gold ring and hour marks, iron hands at ten past ten."""
    n = kit.unit(n)
    along = kit.unit(np.cross(Y, n))
    c = np.asarray(centre, float)
    sides = 24
    ring = [c+.6*(cos(2*pi*k/sides)*along+sin(2*pi*k/sides)*Y)+n*.02 for k in range(sides)]
    mesh.face("paint", ring[::-1] if np.dot(np.cross(ring[1]-ring[0], ring[2]-ring[0]), n) < 0 else ring,
              [(cos(2*pi*k/sides), sin(2*pi*k/sides)) for k in range(sides)])
    for k in range(12):
        t = 2*pi*k/12
        p = c+.5*(cos(t)*along+sin(t)*Y)+n*.03
        mesh.box("gold", p, (.05, .05, .02), np.stack((along, Y, n)))
    for angle, length in ((radians(150.), .32), (radians(30.), .48)):
        d = cos(angle)*along+sin(angle)*Y
        mesh.box("iron", c+d*length/2+n*.04, (length, .04, .015), np.stack((d, np.cross(n, d), n)))
    for k in range(sides):
        a, b = ring[k], ring[(k+1) % sides]
        mesh.beam("gold", a+n*.01, b+n*.01, .05, .05, up=n)


def turret(mesh, rng, ridge):
    """The clock turret over the start line: a boarded shaft on the ridge, clock faces, an open belfry with its bell,
    an onion dome."""
    mid = (FRONT-JUT+BACK)/2
    w = 2.4
    base, shaft = ridge-1.2, 3.6
    for n, along in ((-Z, -X), (Z, X), (X, -Z), (-X, Z)):
        centre = np.array((0., 0., mid))+n*w/2
        a = centre-along*w/2+Y*base
        b = centre+along*w/2+Y*base
        boards(mesh, "larch", a, b, shaft, n, rng, pitch=.2)
        clock(mesh, centre+n*.04+Y*(base+shaft-1.0), n, rng)
    mesh.box("larch", (0., base+shaft+.08, mid), (w+.3, .16, w+.3), rng=rng)
    # Belfry: corner posts with round arches suggested by braces, the bell inside.
    for dx in (-1, 1):
        for dz in (-1, 1):
            mesh.box("larch", (dx*(w/2-.1), base+shaft+1.1, mid+dz*(w/2-.1)), (.2, 2.0, .2), grain=1, rng=rng)
    for n, along in ((Z, X), (X, Z)):
        for side in (-1, 1):
            c = np.array((0., base+shaft+2.0, mid))+n*side*(w/2-.1)
            mesh.box("larch", c, (w, .22, .2) if n is Z else (.2, .22, w), rng=rng)
            for t in (-1, 1):
                a = c+along*t*(w/2-.2)-Y*.7
                b = c+along*t*.35
                mesh.beam("larch", a, b, .12, .12, up=n, rng=rng)
    bell = [(.0, 0.), (.38, .02), (.36, .15), (.28, .4), (.24, .62), (.18, .7), (.0, .72)]
    for i in range(len(bell)-1):
        for k in range(12):
            t0, t1 = 2*pi*k/12, 2*pi*(k+1)/12
            (r0, h0), (r1, h1) = bell[i], bell[i+1]
            c = np.array((0., base+shaft+.9, mid))
            pts = [c+np.array((r0*cos(t1), h0, r0*sin(t1))), c+np.array((r0*cos(t0), h0, r0*sin(t0))),
                   c+np.array((r1*cos(t0), h1, r1*sin(t0))), c+np.array((r1*cos(t1), h1, r1*sin(t1)))]
            mesh.face("brass", pts, [(0, 0), (1, 0), (1, 1), (0, 1)], smooth=True)
    mesh.box("larch", (0., base+shaft+2.25, mid), (w+.5, .2, w+.5), rng=rng)
    onion(mesh, (0., base+shaft+2.35, mid), w*.62, rng)


def pitlane():
    """The four houses along the pit lane and the clock turret."""
    rng = np.random.default_rng(1907)
    mesh = Mesh()
    ridges = []
    # Rubble houses at both ends, limed ones with balconies in the middle. The middle two share a roof height and
    # meet under the turret without overhangs; elsewhere the higher roof overhangs the lower.
    houses = ((False, False, 0., (1.2, 1.)), (True, True, .5, (1., 0.)), (True, True, .5, (0., 1.)),
              (False, False, 0., (1., 1.2)))
    for h, (plaster, balcony, raised, gables) in enumerate(houses):
        ridges.append(house(mesh, 5*h, 5, rng, plaster, balcony, raised, gables))
    for k in range(21):
        pier(mesh, BAY*(k-10), rng, houses[min(k, 19)//5][0] and k not in (0, 20))
        boxes.pier_side(mesh, BAY*(k-10), FRONT, k, rng)
        if k % 2:
            # The crews' flags: from the balcony's rail, or from the sill of a house without one.
            balcony = houses[min(k, 19)//5][1]
            foot = (GROUND+1.15, FRONT-JUT-1.22) if balcony else (GROUND+.35, FRONT-JUT)
            boxes.flagpole(mesh, (BAY*(k-10)+.5, *foot), k, rng)
    boxes.markings(mesh, 20, BAY, STALL, FRONT)
    # The race control's name on the railing where the middle balconies meet, below the turret.
    rail = FRONT-JUT-1.15
    mesh.box("green", (0., GROUND+.6, rail-.1), (5.2, .72, .04))
    kit.text(mesh, "paint", "RENNLEITUNG", (0., GROUND+.44, rail-.125), -X, Y, .34)
    turret(mesh, rng, max(ridges))
    print(f"alpine_pitlane: {mesh.count()} corners", flush=True)
    return mesh


# ---------------------------------------------------------------- pit wall, grandstand, gate

def pitwall():
    """One 8 m module of dry-stone wall with a larch coping, x along the wall, z across, centred."""
    rng = np.random.default_rng(1911)
    mesh = Mesh()
    mesh.box("ashlar", (0., .44, 0.), (8., 1.0, .6), rng=rng, skip=((1, -1),))
    mesh.box("larch", (0., .99, 0.), (8., .1, .7), grain=0, rng=rng)
    for x in (-3.9, 0.):
        mesh.box("ashlar", (x+1.95, .48, 0.), (.5, 1.08, .64), rng=rng, skip=((1, -1),))
    return mesh


def pennants(mesh, a, b, sag, rng):
    """A string of triangular pennants in red, white, green and yellow, sagging between a and b."""
    a, b = np.asarray(a, float), np.asarray(b, float)
    count = int(np.linalg.norm(b-a)/.45)
    palette = ("red", "paint", "green", "gold")
    points = [a+(b-a)*t-Y*sag*4*t*(1-t) for t in np.linspace(0., 1., count+1)]
    for k in range(count):
        p, q = points[k], points[k+1]
        mesh.beam("iron", p, q, .01, .01)
        tip = (p+q)/2-Y*.32
        mesh.face(palette[k % 4], [p, q, tip], [(0, 0), (.4, 0), (.2, -.3)])
        mesh.face(palette[k % 4], [q, p, tip], [(0, 0), (.4, 0), (.2, -.3)])


def grandstand():
    """A covered larch grandstand 72 m long: x along, y up, z away from the road, its front at z = 0."""
    rng = np.random.default_rng(1913)
    mesh = Mesh()
    length, rows, rise, tread = 72., 10, .42, .85
    x0, x1 = -length/2, length/2
    plinth = 1.0
    # Rubble plinth along the front and both ends, deep enough for lower ground.
    mesh.box("rubble", (0., plinth/2-1.5, .25), (length, plinth+3., .5), rng=rng)
    for x in (x0, x1):
        mesh.box("rubble", (x, plinth/2-1.5, 5.), (.5, plinth+3., 10.), rng=rng)
    # Front parapet of boards with geraniums.
    mesh.box("larch", (0., plinth+.5, .3), (length, 1.0, .06), rng=rng)
    mesh.box("larch", (0., plinth+1.02, .3), (length, .08, .2), grain=0, rng=rng)
    for fx in np.arange(x0+1.5, x1-1., 3.):
        flower_box(mesh, (fx, plinth+1.2, .2), X, -Z, 2.2, rng)
    back = .8+tread*rows
    for r in range(rows):
        y = plinth+rise*(r+1)
        z = .8+tread*r
        # Treads in 4 m planks, risers of boards, a bench on each row.
        for px in np.arange(x0, x1, 4.):
            mesh.box("greywood", (px+2., y-.03, z+tread/2), (3.98, .06, tread), rng=rng)
        mesh.box("larch", (0., y-rise/2, z), (length, rise, .04), rng=rng)
        mesh.box("larch", (0., y+.42, z+.45), (length, .05, .36), grain=0, rng=rng)
        for bx in np.arange(x0+.6, x1, 2.4):
            mesh.box("larch", (bx, y+.2, z+.45), (.06, .4, .3), grain=1, rng=rng)
    # Back wall and both end walls of vertical boards up to the roof.
    front_y, back_y = 11.2, 9.2
    boards(mesh, "larch", (x0, plinth, back), (x1, plinth, back), back_y-plinth-.3, Z, rng)
    slope = (front_y-back_y)/(back+1.2)

    def roof_at(z):
        return front_y-(z+1.2)*slope
    for x, n, (za, zb) in ((x0, -X, (.2, back)), (x1, X, (back, .2))):
        boards(mesh, "larch", (x, plinth, za), (x, plinth, zb), 0., n, rng,
               top=lambda s, za=za, zb=zb: roof_at(za+(zb-za)*s/abs(zb-za))-plinth-.35)
    # Log posts along the front with knee braces under the front beam.
    for px in np.arange(x0, x1+.1, 8.):
        mesh.log("larch", (px, plinth, .3), (px, roof_at(.3)-.3, .3), .17, 10, rng=rng)
        for d in (-1, 1):
            if x0 <= px+d*1.2 <= x1:
                mesh.beam("larch", (px, roof_at(.3)-1.6, .3), (px+d*1.2, roof_at(.3)-.36, .3), .14, .14, rng=rng)
    mesh.box("larch", (0., roof_at(.3)-.18, .3), (length+.6, .36, .3), grain=0, rng=rng)
    # The roof: shingles on top, boards underneath, rafters between.
    za, zb = -1.2, back+.6
    top = [(x0-.6, roof_at(za)+.15, za), (x0-.6, roof_at(zb)+.15, zb), (x1+.6, roof_at(zb)+.15, zb),
           (x1+.6, roof_at(za)+.15, za)]
    mesh.quad("shingle", top, offset=(0., 0.), grain=X)
    mesh.quad("greywood", [(p[0], p[1]-.15, p[2]) for p in top[::-1]], grain=X)
    for x in np.arange(x0-.3, x1+.6, .9):
        mesh.beam("larch", (x, roof_at(za)-.12, za+.1), (x, roof_at(zb)-.12, zb-.1), .1, .16, rng=rng)
    # Front valance: a board with a scalloped lower edge, the title board in its middle (material banner).
    y = roof_at(za)
    mesh.box("larch", (0., y-.15, za-.03), (length+1.2, .5, .05), grain=0, rng=rng)
    for sx in np.arange(x0-.4, x1+.5, .5):
        mesh.blob("larch", (sx, y-.42, za-.03), .13, (1., .7, .25))
    # The title board faces the road (-z); its u runs to the right of someone looking at it (-x), v up.
    mesh.box("green", (0., y-.75, za-.08), (12., 1.3, .06))
    mesh.quad("banner", [(-5.7, y-.21, za-.115), (5.7, y-.21, za-.115), (5.7, y-1.29, za-.115),
                         (-5.7, y-1.29, za-.115)], grain=-X)
    pennants(mesh, (x0, y-.5, za-.05), (0., y-.5, za-.05), .5, rng)
    pennants(mesh, (0., y-.5, za-.05), (x1, y-.5, za-.05), .5, rng)
    # Stairs up both ends.
    for x, d in ((x0-.9, 1), (x1+.9, -1)):
        for s in range(rows+2):
            mesh.box("greywood", (x, plinth+rise*s-.05, .8+tread*s*.9), (1.2, .08, .4), rng=rng)
        mesh.beam("larch", (x-d*.6, plinth+1., .4), (x-d*.6, plinth+rise*(rows+1)+1., back), .08, .08, rng=rng)
    print(f"alpine_grandstand: {mesh.count()} corners", flush=True)
    return mesh


def tower(rng):
    """A log crib tower of crossed larch logs on a rubble base, under a small shingle hip: x and z across, y up."""
    mesh = Mesh()
    mesh.box("rubble", (0., -.45, 0.), (2.2, 2.1, 2.2), rng=rng)
    half, r = .8, .15
    y = .6+r
    layer = 0
    while y < 6.3:
        for side in (-1, 1):
            if layer % 2:
                mesh.log("larch", (-half-.35, y, side*half), (half+.35, y, side*half), r+rng.uniform(-.015, .015),
                         10, rng=rng)
            else:
                mesh.log("larch", (side*half, y, -half-.35), (side*half, y, half+.35), r+rng.uniform(-.015, .015),
                         10, rng=rng)
        y += r*1.05
        layer += 1
    mesh.box("larch", (0., y+.1, 0.), (2.2, .2, 2.2), rng=rng)
    for k, (n, along) in enumerate(((Z, X), (-Z, -X), (X, -Z), (-X, Z))):
        e = np.array((0., y+.2, 0.))+n*1.45
        mesh.face("shingle", [e-along*1.45, e+along*1.45, np.array((0., y+1.5, 0.))],
                  [(0, 0), (2.9, 0), (1.45, 1.6)])
    mesh.blob("gold", (0., y+1.6, 0.), .12)
    return mesh


def span(rng):
    """One 2 m module of the covered truss across the road, from x = 0 to 2: chords, posts, a diagonal, a roof."""
    mesh = Mesh()
    low, high = 5.6, 7.2
    for z in (-.45, .45):
        mesh.box("larch", (1., low, z), (2., .3, .24), grain=0, rng=rng)
        mesh.box("larch", (1., high, z), (2., .24, .22), grain=0, rng=rng)
        mesh.box("larch", (0.06, (low+high)/2, z), (.12, high-low, .2), grain=1, rng=rng)
        mesh.beam("larch", (.12, low+.15, z), (1.94, high-.12, z), .18, .16, up=Z, rng=rng)
    mesh.box("greywood", (1., low+.18, 0.), (2., .05, .9), rng=rng)
    for side in (-1, 1):
        a = [(0., high+.14, side*.75), (2., high+.14, side*.75), (2., high+.55, 0.), (0., high+.55, 0.)]
        if side < 0:
            a = a[::-1]
        mesh.quad("shingle", a, grain=X)
    mesh.box("larch", (1., high+.58, 0.), (2., .08, .2), rng=rng)
    return mesh


def sign(rng):
    """The gate's board, its face material sign (songalpinepit paints START or ZIEL and the title on it)."""
    mesh = Mesh()
    mesh.box("larch", (0., 4.95, 0.), (7.4, 1.5, .1), rng=rng)
    # The face looks at the approaching cars (-z); u runs to their right (-x: the kit's x points left), v up.
    mesh.quad("sign", [(-3.5, 5.6, -.06), (3.5, 5.6, -.06), (3.5, 4.3, -.06), (-3.5, 4.3, -.06)], grain=-X)
    for x in (-3.2, 3.2):
        mesh.box("iron", (x, 5.6+.03, 0.), (.03, .06, .03), grain=1)
    return mesh


def lamps():
    """The start lamp housing under the sign and its six lenses, each its own mesh for AC's KS_START_LIGHT_n."""
    housing, lenses = Mesh(), []
    housing.box("iron", (0., 3.75, 0.), (2.3, .42, .3))
    for k in range(6):
        lens = Mesh()
        c = np.array(((k-2.5)*.36, 3.75, -.16))
        ring = [c+.13*np.array((cos(2*pi*j/16), sin(2*pi*j/16), 0.)) for j in range(16)]
        lens.face("lens", ring[::-1], [(cos(2*pi*j/16), sin(2*pi*j/16)) for j in range(16)][::-1])
        housing.log("iron", c+Z*.02, c-Z*.08, .15, 16, ends=False)
        lenses.append(lens)
    return housing, lenses


def gate():
    """The gate kit's objects: Tower, Span, Sign, Lamps and Lens 0..5."""
    rng = np.random.default_rng(1919)
    housing, lenses = lamps()
    objs = (kit.objects(tower(rng), "Tower")+kit.objects(span(rng), "Span")+kit.objects(sign(rng), "Sign")
            + kit.objects(housing, "Lamps"))
    for k, lens in enumerate(lenses):
        objs += kit.objects(lens, f"Lens {k}")
    return objs


# ---------------------------------------------------------------- previews and main

def preview(objs, path, location, target, lens=35.):
    """Render objs from location looking at target (glTF axes) with sun and sky, for a look before AC."""
    scene = bpy.context.scene
    scene.cycles.samples = 16
    scene.cycles.use_denoising = True
    world = bpy.data.worlds.new("sky")
    scene.world = world
    world.use_nodes = True
    world.node_tree.nodes["Background"].inputs[0].default_value = (.6, .72, .9, 1.)
    sun = bpy.data.objects.new("sun", bpy.data.lights.new("sun", "SUN"))
    sun.data.energy = 4.
    sun.rotation_euler = (radians(40.), radians(10.), radians(-30.))
    scene.collection.objects.link(sun)
    cam = bpy.data.objects.new("camera", bpy.data.cameras.new("camera"))
    cam.data.lens = lens
    loc = np.asarray(location, float)
    look = np.asarray(target, float)-loc
    from mathutils import Vector
    cam.location = (loc[0], -loc[2], loc[1])
    cam.rotation_euler = Vector((look[0], -look[2], look[1])).to_track_quat("-Z", "Y").to_euler()
    cam.data.clip_end = 1000.
    scene.collection.objects.link(cam)
    scene.camera = cam
    scene.render.resolution_x, scene.render.resolution_y = 1280, 720
    scene.render.filepath = str(path)
    bpy.ops.render.render(write_still=True)
    for o in (cam, sun):
        bpy.data.objects.remove(o)


def main():
    args = sys.argv[sys.argv.index("--")+1:] if "--" in sys.argv else []
    folder = None
    if "--preview" in args:
        folder = Path(args[args.index("--preview")+1])
        args = [a for a in args if a not in ("--preview", str(folder))]
        folder.mkdir(parents=True, exist_ok=True)
    parts = args or ["shingles", "alpine_pitlane", "alpine_pitwall", "alpine_pitstand", "alpine_grandstand",
                     "alpine_gate"]
    if "shingles" in parts:
        bake_shingles()
    builders = {"alpine_pitlane": pitlane, "alpine_pitwall": pitwall, "alpine_pitstand": boxes.stand,
                "alpine_grandstand": grandstand}
    views = {"alpine_pitlane": ((-14., 9., -12.), (0., 10., 18.)), "alpine_grandstand": ((-20., 6., -22.), (0., 5., 4.)),
             "alpine_pitstand": ((-3., 2.4, 5.), (0., 1.5, 0.)), "alpine_pitwall": ((-3., 2., -4.), (0., .5, 0.)), "alpine_gate": ((-4., 3., -14.), (3., 4.5, 0.))}
    for name in parts:
        if name == "shingles":
            continue
        reset()
        objs = gate() if name == "alpine_gate" else kit.objects(builders[name](), name)
        kit.export(MUSIC/(name+".glb"), objs)
        print(f"Written {MUSIC/(name+'.glb')}", flush=True)
        if folder:
            preview(objs, folder/(name+".png"), *views[name])


if __name__ == "__main__":
    main()
