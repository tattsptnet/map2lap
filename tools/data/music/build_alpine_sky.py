"""Render the Alpine pass's sky: blender -b -P tools/data/music/build_alpine_sky.py -- [--width 8192] [--samples 96]
[--out FOLDER]

A view all around from the pass: a physical summer sky with volumetric cumulus clouds over a modelled range of
distant peaks, rock and snow above, forest and haze below. The result is assets/music/alpine_sky.jpg, equirectangular,
from 90 degrees above the horizon (top row) to LOW degrees below, and alpine_sky_mask.png of half its size: white on
the mountains, black on the sky, so map2lap_alpinesky.lua can let the night through. The sun stands at u = 0.5, SUN
degrees high; the sun's own disc is left to AC.
"""
from math import cos, pi, radians, sin
from pathlib import Path
import sys
import tempfile

import bpy
import numpy as np

ROOT = Path(__file__).resolve().parents[3]
OUT = ROOT/"assets/music"
LOW, SUN = 6., 58.
EYE = 1500.        # the pass's height above the sea: the range rises from the valleys around it


def noise(x, y, seed, octaves, ridged=False):
    """Fractal value noise of the arrays x, y (one feature per unit), 0..1. Pure."""
    rng = np.random.default_rng(seed)
    total, weight, amplitude = 0., 0., 1.
    carry = 1.
    for _ in range(octaves):
        table = rng.random((256, 256))
        i, j = np.floor(x).astype(int), np.floor(y).astype(int)
        a, b = x-i, y-j
        a, b = a*a*a*(a*(a*6-15)+10), b*b*b*(b*(b*6-15)+10)
        i0, i1, j0, j1 = i % 256, (i+1) % 256, j % 256, (j+1) % 256
        v = ((table[j0, i0]*(1-a)+table[j0, i1]*a)*(1-b)+(table[j1, i0]*(1-a)+table[j1, i1]*a)*b)
        if ridged:
            v = (1-abs(2*v-1))**2*carry
            carry = np.clip(v*1.6, 0., 1.)
        total, weight = total+v*amplitude, weight+amplitude
        amplitude *= .5
        c, s = cos(.65), sin(.65)
        x, y = (c*x-s*y)*2.03+11.3, (s*x+c*y)*2.03+5.7
    return total/weight


def peaks(near, far, high, seed, across=1500, around=6000):
    """A ring of mountains between near and far metres from the eye, its crests up to high metres: a mesh object."""
    angle = np.linspace(0., 2*pi, around, endpoint=False)
    radius = np.geomspace(near, far, across)
    rr, aa = np.meshgrid(radius, angle, indexing="ij")
    x, y = rr*np.cos(aa), rr*np.sin(aa)
    massif = noise(x/9000., y/9000., seed, 3)
    ridge = noise(x/5200., y/5200., seed+1, 9, ridged=True)
    rise = np.clip((rr-near)/(.45*(far-near)), 0., 1.)
    rise = rise*rise*(3-2*rise)
    z = -900.+(high+900.)*rise*(.35+.65*massif)*(.15+1.35*ridge)
    mesh = bpy.data.meshes.new("Range")
    index = np.arange(across*around).reshape(across, around)
    a, b = index[:-1], index[1:]
    faces = np.stack((a, b, np.roll(b, -1, 1), np.roll(a, -1, 1)), axis=2).reshape(-1, 4)
    mesh.from_pydata([], [], [])
    mesh.vertices.add(x.size)
    mesh.vertices.foreach_set("co", np.stack((x, y, z), axis=2).astype("f").ravel())
    mesh.loops.add(faces.size)
    mesh.loops.foreach_set("vertex_index", faces.astype("i").ravel())
    mesh.polygons.add(len(faces))
    mesh.polygons.foreach_set("loop_start", np.arange(0, faces.size, 4, dtype="i"))
    mesh.polygons.foreach_set("use_smooth", np.ones(len(faces), bool))
    mesh.update(calc_edges=True)
    obj = bpy.data.objects.new("Range", mesh)
    bpy.context.collection.objects.link(obj)
    return obj


class Nodes:
    """Short notation for a shader node tree."""

    def __init__(self, tree):
        self.tree = tree

    def add(self, kind, inputs=(), **settings):
        node = self.tree.nodes.new(kind)
        for key, value in settings.items():
            setattr(node, key, value)
        for key, value in dict(inputs).items():
            if hasattr(value, "links"):
                self.tree.links.new(value, node.inputs[key])
            else:
                node.inputs[key].default_value = value
        return node

    def math(self, operation, a, b=0., clamp=False):
        return self.add("ShaderNodeMath", {0: a, 1: b}, operation=operation, use_clamp=clamp).outputs[0]

    def ramp(self, value, low, high, a=0., b=1.):
        return self.add("ShaderNodeMapRange", {"Value": value, "From Min": low, "From Max": high, "To Min": a, "To Max": b},
                        interpolation_type="SMOOTHSTEP").outputs[0]

    def mix(self, factor, a, b):
        return self.add("ShaderNodeMixRGB", {0: factor, 1: a, 2: b}).outputs[0]


def range_material():
    """Limestone and snow above the tree line, meadow and forest below, all fading into blue haze with distance."""
    material = bpy.data.materials.new("Range")
    material.use_nodes = True
    n = Nodes(material.node_tree)
    n.tree.nodes.clear()
    geometry = n.add("ShaderNodeNewGeometry")
    position, normal = geometry.outputs["Position"], geometry.outputs["Normal"]
    split = n.add("ShaderNodeSeparateXYZ", {0: position}).outputs
    up = n.add("ShaderNodeSeparateXYZ", {0: normal}).outputs[2]
    detail = n.add("ShaderNodeTexNoise", {"Vector": position, "Scale": .0022, "Detail": 12., "Roughness": .62}).outputs[0]
    fine = n.add("ShaderNodeTexNoise", {"Vector": position, "Scale": .012, "Detail": 8., "Roughness": .6}).outputs[0]
    level = n.math("ADD", split[2], n.math("MULTIPLY", n.math("SUBTRACT", detail, .5), 1100.))
    rock = n.mix(fine, (.20, .19, .18, 1.), (.46, .44, .41, 1.))
    meadow = n.mix(detail, (.07, .12, .03, 1.), (.15, .19, .06, 1.))
    forest = n.mix(fine, (.012, .028, .014, 1.), (.03, .055, .025, 1.))
    low = n.mix(n.ramp(level, 150., 420.), forest, meadow)
    steep = n.ramp(up, .72, .56)
    ground = n.mix(n.math("MAXIMUM", steep, n.ramp(level, 650., 1000.)), low, rock)
    # Summer snow: on the ledges and in the gullies high up, gone from the faces.
    snow = n.math("MULTIPLY", n.ramp(level, 1150., 1650.), n.ramp(up, .52, .70))
    colour = n.mix(snow, ground, (.86, .89, .94, 1.))
    bump = n.add("ShaderNodeBump", {"Height": fine, "Distance": 40., "Strength": .7}).outputs[0]
    surface = n.add("ShaderNodeBsdfDiffuse", {"Color": colour, "Normal": bump}).outputs[0]
    # Haze: most in the valleys, so the far crests stand clear above them.
    distance = n.add("ShaderNodeCameraData").outputs["View Distance"]
    thick = n.ramp(split[2], 1900., -300., .45, 1.35)
    clear = n.math("POWER", 2.718, n.math("MULTIPLY", n.math("MULTIPLY", distance, -1/34000.), thick))
    haze = n.add("ShaderNodeEmission", {"Color": (.40, .57, .86, 1.), "Strength": HAZE}).outputs[0]
    mixed = n.add("ShaderNodeMixShader", {0: n.math("SUBTRACT", 1., clear), 1: surface, 2: haze}).outputs[0]
    out = n.add("ShaderNodeOutputMaterial", {"Surface": mixed})
    del out
    return material


HAZE = 5.


def clouds(seed):
    """Fair-weather cumulus: a slab of air whose density follows noise, flat below and billowing above."""
    base, top = 1500., 3300.
    bpy.ops.mesh.primitive_cube_add(size=1., location=(0., 0., (base+top)/2))
    slab = bpy.context.object
    slab.scale = (64000., 64000., top-base)
    material = bpy.data.materials.new("Cumulus")
    material.use_nodes = True
    n = Nodes(material.node_tree)
    n.tree.nodes.clear()
    position = n.add("ShaderNodeNewGeometry").outputs["Position"]
    # Turbulence bends the billows, so no cloud is a smooth lump.
    swirl = n.add("ShaderNodeTexNoise", {"Vector": position, "Scale": 1/650., "Detail": 3.}).outputs[1]
    bend = n.add("ShaderNodeVectorMath", {0: swirl, 1: (.5, .5, .5)}, operation="SUBTRACT").outputs[0]
    bend = n.add("ShaderNodeVectorMath", {0: bend, 1: (520., 520., 380.)}, operation="MULTIPLY").outputs[0]
    moved = n.add("ShaderNodeVectorMath", {0: position, 1: (seed*7919., seed*104729., 0.)}, operation="ADD").outputs[0]
    z = n.math("DIVIDE", n.math("SUBTRACT", n.add("ShaderNodeSeparateXYZ", {0: position}).outputs[2], base), top-base)
    billowed = n.add("ShaderNodeVectorMath", {0: moved, 1: bend}, operation="ADD").outputs[0]
    flat = n.add("ShaderNodeVectorMath", {0: moved, 1: (1., 1., 0.)}, operation="MULTIPLY").outputs[0]
    cover = n.add("ShaderNodeTexNoise", {"Vector": flat, "Scale": 1/3900., "Detail": 3., "Roughness": .55}).outputs[0]
    billow = n.add("ShaderNodeTexNoise", {"Vector": billowed, "Scale": 1/620., "Detail": 10., "Roughness": .62}).outputs[0]
    # How far a cloud reaches up depends on how deep inside its patch the column stands.
    tower = n.ramp(cover, .515, .75)
    shape = n.math("SUBTRACT", n.math("ADD", n.math("MULTIPLY", tower, 1.05), n.math("MULTIPLY", billow, 1.5)),
                   n.math("ADD", n.math("MULTIPLY", z, .9), 1.08))
    foot = n.ramp(z, .0, .06)
    density = n.math("MULTIPLY", n.math("MULTIPLY", n.ramp(shape, 0., .16), foot), n.ramp(tower, 0., .1))
    volume = n.add("ShaderNodeVolumeScatter", {"Color": (.9985, .9988, .9992, 1.), "Anisotropy": .3,
                                               "Density": n.math("MULTIPLY", density, .0085)}).outputs[0]
    n.add("ShaderNodeOutputMaterial", {"Volume": volume})
    slab.data.materials.append(material)
    return slab


def world():
    """The physical sky without its sun disc; the disc's light comes from a sun lamp in the same place."""
    scene = bpy.context.scene
    scene.world = bpy.data.worlds.new("Sky")
    scene.world.use_nodes = True
    n = Nodes(scene.world.node_tree)
    n.tree.nodes.clear()
    sky = n.add("ShaderNodeTexSky")
    kinds = [item.identifier for item in sky.bl_rna.properties["sky_type"].enum_items]
    sky.sky_type = next(k for k in ("MULTIPLE_SCATTERING", "NISHITA", "SINGLE_SCATTERING") if k in kinds)
    sky.sun_disc = False
    sky.sun_elevation, sky.sun_rotation = radians(SUN), 0.
    sky.altitude = EYE
    background = n.add("ShaderNodeBackground", {"Color": sky.outputs[0], "Strength": 1.}).outputs[0]
    n.add("ShaderNodeOutputWorld", {"Surface": background})
    lamp = bpy.data.lights.new("Sun", "SUN")
    lamp.energy, lamp.angle, lamp.color = SUNLIGHT, radians(.53), (1., .95, .87)
    sun = bpy.data.objects.new("Sun", lamp)
    # The sky texture's sun stands over +Y at rotation 0.
    sun.rotation_euler = (radians(90-SUN), 0., pi)
    bpy.context.collection.objects.link(sun)


SUNLIGHT = 95.


def render(width, samples, parts):
    """Render the objects visible in parts; returns the float RGBA image, top row first."""
    scene = bpy.context.scene
    with tempfile.TemporaryDirectory() as folder:
        scene.render.filepath = str(Path(folder, "sky.exr"))
        scene.render.image_settings.file_format = "OPEN_EXR"
        scene.render.image_settings.color_mode = "RGBA"
        scene.render.image_settings.color_depth = "32"
        for obj in bpy.data.objects:
            if obj.type == "MESH":
                obj.hide_render = obj.name.split(".")[0] not in parts
        bpy.ops.render.render(write_still=True)
        image = bpy.data.images.load(scene.render.filepath)
        pixels = np.empty(len(image.pixels), "f")
        image.pixels.foreach_get(pixels)
        w, h = image.size
        bpy.data.images.remove(image)
    return pixels.reshape(h, w, 4)[::-1]


def main():
    args = sys.argv[sys.argv.index("--")+1:] if "--" in sys.argv else []
    options = dict(zip(args[::2], args[1::2]))
    width, samples = int(options.get("--width", 8192)), int(options.get("--samples", 96))
    out = Path(options.get("--out", OUT))
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = samples
    scene.cycles.use_denoising = True
    scene.cycles.max_bounces = 64
    scene.cycles.volume_bounces = 64
    scene.cycles.volume_max_steps = 512
    scene.render.film_transparent = False
    scene.view_settings.view_transform = "Raw"
    camera = bpy.data.objects.new("Eye", bpy.data.cameras.new("Eye"))
    camera.data.type = "PANO"
    for holder in (camera.data, getattr(camera.data, "cycles", None)):
        if holder is not None and hasattr(holder, "panorama_type"):
            holder.panorama_type = "EQUIRECTANGULAR"
            holder.latitude_min, holder.latitude_max = radians(-LOW), radians(90.)
            holder.longitude_min, holder.longitude_max = -pi, pi
    camera.data.clip_end = 200000.
    camera.rotation_euler = (pi/2, 0., 0.)       # looks along +Y, at the sun's azimuth
    scene.collection.objects.link(camera)
    scene.camera = camera
    scene.render.resolution_x, scene.render.resolution_y = width, round(width*(90+LOW)/360)
    world()
    detail = min(1., width/8192+.15)
    material = range_material()
    for near, far, high, seed in ((4200., 11000., 1900., 41), (9000., 30000., 4700., 97)):
        ring = peaks(near, far, high, seed, int(1400*detail), int(8000*detail))
        ring.data.materials.append(material)
    slab = clouds(3)
    slab.name = "Cumulus"
    for ring in (o for o in bpy.data.objects if o.name.startswith("Range")):
        ring.visible_shadow = True
    picture = render(width, samples, {"Range", "Cumulus"})
    # The range's mask: the same view without air, few samples suffice for its edge.
    scene.render.film_transparent = True
    scene.cycles.samples, scene.cycles.use_denoising = 16, False
    mask = render(width, 16, {"Range"})[..., 3]
    colour = picture[..., :3]
    # Expose for the sunlit snow and clouds, then a soft shoulder so neither burns out.
    exposure = .78/np.percentile(colour.max(axis=2), 97.)
    colour = colour*exposure
    colour = np.where(colour > .6, .6+.4*(1-np.exp(-(colour-.6)/.4)), colour)
    srgb = np.where(colour <= .0031308, 12.92*colour, 1.055*np.maximum(colour, 1e-9)**(1/2.4)-.055)
    def save(name, rgb, kind):
        h, w = rgb.shape[:2]
        image = bpy.data.images.new(name, w, h)
        image.pixels.foreach_set(np.dstack((rgb, np.ones((h, w))))[::-1].clip(0., 1.).astype("f").ravel())
        image.filepath_raw, image.file_format = str(out/name), kind
        image.save(quality=92)
        print(f"Written {out/name}: {w} x {h}", flush=True)

    save("alpine_sky.jpg", srgb, "JPEG")
    h, w = mask.shape
    half = mask[:h//2*2, :w//2*2].reshape(h//2, 2, w//2, 2).mean(axis=(1, 3))
    save("alpine_sky_mask.png", np.repeat(half[..., None], 3, axis=2), "PNG")


if __name__ == "__main__":
    main()
