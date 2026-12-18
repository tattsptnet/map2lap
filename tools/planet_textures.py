"""Bake the planet surfaces of Space song stages into the textures that map2lap_moon.lua draws.

Run with Blender (users never need it; the PNGs are committed next to the scripts in src/track/):

    blender -b -P tools/planet_textures.py            # all textures
    blender -b -P tools/planet_textures.py -- --help

Each kind's procedural surface is baked from a unit UV sphere into an equirectangular map: longitude across, the north
pole at the top. Saturn's ring profile is written from its real
ring radii, without Blender."""
import argparse
import math
import sys
from pathlib import Path

import numpy as np

OUT = Path(__file__).resolve().parents[1] / "src" / "track"
SIZE = (1024, 512)
# Saturn's rings in planet radii: faint C ring, bright B ring, the dark Cassini division, the A ring with the Encke gap.
RING_INNER, RING_OUTER = 1.24, 2.27
RING_STOPS = [(1.24, 0.), (1.26, .18), (1.5, .3), (1.55, .85), (1.75, 1.), (1.93, .8), (1.955, .06), (2.02, .08),
              (2.04, .7), (2.2, .6), (2.208, .1), (2.218, .55), (2.25, .45), (2.27, 0.)]
RING_COLOUR = (1., .92, .76)

# The surface colour ramps: banded kinds map latitude (warped by large swirls) through their stops, the others a
# mottled noise. warp: how far the swirls push the band edges, in planet radii; ripple: the same for small eddies.
# storms: ovals that show the planets turn, as (latitude, longitude in degrees, half width and half height in radians
# of arc, colour ramp from the storm's centre (0) to its edge (1)).
KINDS = {
    # Jupiter-like, with a great red storm and two small white ovals.
    "giant": dict(bands=True, warp=.16, ripple=.05, storms=[
        (-22, 0, .42, .17, [(0, (.55, .2, .1)), (.55, (.75, .34, .17)), (.8, (.95, .82, .66)), (1, (.95, .82, .66))]),
        (-36, 75, .12, .055, [(0, (.98, .95, .9)), (.7, (.95, .9, .82)), (1, (.95, .9, .82))]),
        (-36, 125, .1, .05, [(0, (.98, .95, .9)), (.7, (.95, .9, .82)), (1, (.95, .9, .82))])], stops=[
        (0, (.42, .24, .13)), (.12, (.78, .6, .42)), (.2, (.55, .3, .16)), (.3, (.93, .84, .68)), (.38, (.7, .42, .22)),
        (.46, (.96, .9, .78)), (.55, (.62, .36, .18)), (.62, (.9, .78, .6)), (.72, (.5, .27, .14)),
        (.82, (.85, .7, .52)), (.9, (.6, .45, .32)), (1, (.4, .3, .24))]),
    "saturn": dict(bands=True, warp=.05, ripple=.02, storms=[
        (38, 0, .32, .09, [(0, (1., .99, .95)), (.6, (.97, .93, .8)), (1, (.92, .85, .66))])], stops=[
        (0, (.55, .5, .4)), (.15, (.78, .7, .52)), (.3, (.86, .78, .58)), (.42, (.8, .68, .46)), (.5, (.92, .85, .66)),
        (.58, (.82, .7, .48)), (.7, (.88, .8, .6)), (.85, (.74, .66, .5)), (1, (.6, .58, .55))]),
    # Deep blue with faint darker bands and narrow white cloud streaks, a great dark storm with white clouds beside it.
    "neptune": dict(bands=True, warp=.07, ripple=.03, storms=[
        (-20, 0, .34, .16, [(0, (.03, .06, .25)), (.6, (.06, .12, .4)), (1, (.16, .3, .7))]),
        (-31, 12, .26, .035, [(0, (.95, .97, 1.)), (.7, (.8, .88, 1.)), (1, (.2, .38, .8))]),
        (-12, 140, .18, .03, [(0, (.95, .97, 1.)), (.7, (.8, .88, 1.)), (1, (.2, .38, .8))])], stops=[
        (0, (.1, .2, .5)), (.16, (.16, .3, .7)), (.24, (.12, .24, .6)), (.33, (.2, .38, .8)), (.36, (.75, .85, 1.)),
        (.38, (.2, .38, .8)), (.5, (.18, .34, .76)), (.6, (.13, .26, .64)), (.66, (.2, .38, .8)), (.68, (.7, .82, 1.)),
        (.7, (.19, .36, .78)), (.85, (.15, .3, .7)), (1, (.1, .22, .52))]),
    # Strong coastlines and shallow shelves keep archipelagos readable at cockpit scale.
    "ocean": dict(bands=False, warp=0, stops=[
        (0, (.005, .012, .06)), (.38, (.006, .05, .28)), (.49, (.008, .22, .67)),
        (.525, (.02, .76, .84)), (.535, (.76, .83, .49)), (.55, (.18, .46, .14)),
        (.60, (.025, .16, .08)), (.68, (.48, .43, .28)), (.75, (.96, .98, 1))]),
    "dune": dict(bands=False, warp=0, stops=[
        (.22, (.09, .016, .02)), (.4, (.37, .07, .018)), (.46, (.84, .26, .04)),
        (.53, (1, .56, .19)), (.56, (.99, .78, .44)), (.59, (.60, .18, .04)),
        (.69, (.98, .5, .15)), (.82, (1, .84, .56))]),
    "jade": dict(bands=True, warp=.48, ripple=.16, stops=[
        (0, (.01, .04, .08)), (.19, (.02, .28, .23)), (.3, (.12, .91, .57)),
        (.38, (.76, 1, .84)), (.44, (.015, .42, .38)), (.55, (.005, .09, .16)),
        (.6, (.02, .5, .39)), (.72, (.4, 1, .62)), (.8, (.03, .55, .46)), (1, (.01, .1, .18))]),
    "violet": dict(bands=True, warp=.29, ripple=.11, storms=[
        (15, 20, .5, .22, [(0, (.08, .01, .21)), (.65, (.8, .14, .56)), (1, (1, .72, .76))])], stops=[
        (0, (.05, .02, .2)), (.2, (.28, .09, .69)), (.32, (.8, .49, 1)), (.41, (.27, .08, .56)),
        (.48, (.09, .02, .26)), (.54, (.67, .16, .61)), (.61, (1, .58, .77)),
        (.72, (.36, .12, .72)), (.87, (.12, .03, .38)), (1, (.57, .46, 1))]),
    "ember": dict(bands=False, warp=0, stops=[
        (.2, (.02, .008, .03)), (.43, (.08, .01, .024)), (.49, (.29, .022, .018)),
        (.505, (1, .19, .035)), (.52, (1, .63, .18)), (.54, (.76, .045, .008)),
        (.61, (.15, .009, .02)), (.8, (.03, .008, .03))]),
    "ice": dict(bands=False, warp=0, stops=[(0, (.12, .25, .55)), (.45, (.45, .62, .85)), (.6, (.9, .95, 1.)),
                                            (1, (1, 1, 1))]),
}


def ring_profile(samples=1024, seed=7):
    """RGBA rows across the rings from RING_INNER to RING_OUTER: colour and opacity with fine ringlets. Pure."""
    radius = np.linspace(RING_INNER, RING_OUTER, samples)
    density = np.interp(radius, *zip(*RING_STOPS))
    rng = np.random.default_rng(seed)
    grain = np.convolve(rng.random(samples + 8), np.ones(9) / 9, mode="valid")[:samples]
    alpha = density * (.6 + .4 * (grain - grain.min()) / np.ptp(grain))
    rgba = np.empty((2, samples, 4))
    rgba[..., :3] = RING_COLOUR
    rgba[..., 3] = alpha
    return (rgba * 255).round().astype(np.uint8)


def _node(nodes, kind, **inputs):
    n = nodes.new(kind)
    for key, value in inputs.items():
        if key in n.inputs:
            n.inputs[key].default_value = value
        else:
            setattr(n, key, value)
    return n


def _ramp(nodes, stops):
    r = nodes.new("ShaderNodeValToRGB")
    elements = r.color_ramp.elements
    while len(elements) > len(stops):
        elements.remove(elements[-1])
    while len(elements) < len(stops):
        elements.new(.5)
    for element, (position, colour) in zip(elements, stops):
        element.position = position
        element.color = (*colour, 1)
    return r


def _math(nodes, links, operation, *inputs):
    """A math node's output from sockets or numbers."""
    node = _node(nodes, "ShaderNodeMath", operation=operation)
    for i, value in enumerate(inputs):
        if isinstance(value, (int, float)):
            node.inputs[i].default_value = value
        else:
            links.new(value, node.inputs[i])
    return node.outputs[0]


def _storm(nodes, links, coord, colour, latitude, longitude, width, height, stops):
    """colour with an oval storm laid over it: a ramp by the oval's distance from its centre, frayed by noise."""
    sep = nodes.new("ShaderNodeSeparateXYZ")
    links.new(coord.outputs["Object"], sep.inputs["Vector"])
    lat = _math(nodes, links, "ARCSINE", sep.outputs["Z"])
    lon = _math(nodes, links, "ARCTAN2", sep.outputs["Y"], sep.outputs["X"])
    # The longitude difference, wrapped into -pi..pi so a storm can sit at any longitude.
    along = _math(nodes, links, "WRAP", _math(nodes, links, "SUBTRACT", lon, math.radians(longitude)), math.pi, -math.pi)
    across = _math(nodes, links, "MULTIPLY", along, _math(nodes, links, "COSINE", lat))
    up = _math(nodes, links, "SUBTRACT", lat, math.radians(latitude))
    distance = _math(nodes, links, "SQRT", _math(nodes, links, "ADD",
        _math(nodes, links, "POWER", _math(nodes, links, "DIVIDE", across, width), 2.),
        _math(nodes, links, "POWER", _math(nodes, links, "DIVIDE", up, height), 2.)))
    fray = _node(nodes, "ShaderNodeTexNoise", Scale=9., Detail=4.)
    links.new(coord.outputs["Object"], fray.inputs["Vector"])
    distance = _math(nodes, links, "MULTIPLY_ADD", _math(nodes, links, "SUBTRACT", fray.outputs["Fac"], .5), .35, distance)
    inside = _ramp(nodes, stops)
    links.new(distance, inside.inputs["Fac"])
    # Fully the storm's colours within the oval, the band's beyond its frayed edge.
    edge = _ramp(nodes, [(.85, (1, 1, 1)), (1., (0, 0, 0))])
    links.new(distance, edge.inputs["Fac"])
    mix = _node(nodes, "ShaderNodeMix", data_type="RGBA")
    links.new(edge.outputs["Color"], mix.inputs["Factor"])
    links.new(colour, mix.inputs[6])
    links.new(inside.outputs["Color"], mix.inputs[7])
    return mix.outputs[2]


def _surface(nodes, links, coord, bands, warp, stops, ripple=0., storms=()):
    """The colour output of a kind's surface, from object coordinates on a unit sphere."""
    noise = _node(nodes, "ShaderNodeTexNoise", Scale=3., Detail=8., Roughness=.6)
    links.new(coord.outputs["Object"], noise.inputs["Vector"])
    fac = noise.outputs["Fac"]
    if bands:
        sep = nodes.new("ShaderNodeSeparateXYZ")
        links.new(coord.outputs["Object"], sep.inputs["Vector"])
        swirl = _node(nodes, "ShaderNodeTexNoise", Scale=1.6, Detail=6., Roughness=.55)
        links.new(coord.outputs["Object"], swirl.inputs["Vector"])
        eddies = _node(nodes, "ShaderNodeTexNoise", Scale=6., Detail=5., Roughness=.6)
        links.new(coord.outputs["Object"], eddies.inputs["Vector"])
        latitude = _math(nodes, links, "MULTIPLY_ADD", _math(nodes, links, "SUBTRACT", swirl.outputs["Fac"], .5), warp,
                         sep.outputs["Z"])
        latitude = _math(nodes, links, "MULTIPLY_ADD", _math(nodes, links, "SUBTRACT", eddies.outputs["Fac"], .5),
                         ripple, latitude)
        to01 = nodes.new("ShaderNodeMapRange")
        to01.inputs["From Min"].default_value = -1.05
        to01.inputs["From Max"].default_value = 1.05
        links.new(latitude, to01.inputs["Value"])
        fac = to01.outputs["Result"]
    colour = _ramp(nodes, stops)
    links.new(fac, colour.inputs["Fac"])
    result = colour.outputs["Color"]
    for storm in storms:
        result = _storm(nodes, links, coord, result, *storm)
    return result


def _grey(nodes, links, socket, stops):
    """Sample a greyscale ramp with socket."""
    ramp = _ramp(nodes, [(p, (v, v, v)) for p, v in stops])
    links.new(socket, ramp.inputs["Fac"])
    return ramp.outputs["Color"]


def _clouds(nodes, links, coord):
    """Bake a seamless cloud layer so longitude can scroll independently of the continents."""
    noise = _node(nodes, "ShaderNodeTexNoise", Scale=5., Detail=7., Roughness=.55, Distortion=.65)
    links.new(coord.outputs["Object"], noise.inputs["Vector"])
    return _grey(nodes, links, noise.outputs["Fac"], [(.49, 0), (.55, .12), (.63, .92), (.72, 1)])


def _moon(nodes, links, coord):
    """Lunar highlands, basalt plains and two scales of dark crater floors with bright rims."""
    noise = _node(nodes, "ShaderNodeTexNoise", Scale=2., Detail=7., Roughness=.62)
    links.new(coord.outputs["Object"], noise.inputs["Vector"])
    surface = _grey(nodes, links, noise.outputs["Fac"], [(.25, .085), (.45, .16), (.49, .43), (.65, .8)])
    for scale, radius in ((3., .21), (11., .16)):
        cells = _node(nodes, "ShaderNodeTexVoronoi", Scale=scale)
        links.new(coord.outputs["Object"], cells.inputs["Vector"])
        crater = _grey(nodes, links, cells.outputs["Distance"],
                       [(0, .54), (.7*radius, .36), (radius, 1), (1.45*radius, .68)])
        surface = _math(nodes, links, "MULTIPLY", surface, crater)
    return _math(nodes, links, "MULTIPLY", surface, 2.)


def bake(name, build):
    """Bake the colour build(nodes, links, coord) returns from a unit UV sphere into OUT/name."""
    import bpy
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = 4
    # Many segments: object coordinates interpolate across flat faces, which would show as facets in the pattern.
    bpy.ops.mesh.primitive_uv_sphere_add(segments=512, ring_count=256, radius=1)
    sphere = bpy.context.object
    material = bpy.data.materials.new(name)
    if material.node_tree is None:
        material.use_nodes = True
    sphere.data.materials.append(material)
    tree = material.node_tree
    nodes, links = tree.nodes, tree.links
    nodes.clear()
    coord = nodes.new("ShaderNodeTexCoord")
    emission = nodes.new("ShaderNodeEmission")
    links.new(build(nodes, links, coord), emission.inputs["Color"])
    links.new(emission.outputs[0], nodes.new("ShaderNodeOutputMaterial").inputs["Surface"])
    image = bpy.data.images.new(name, *SIZE)
    target = nodes.new("ShaderNodeTexImage")
    target.image = image
    nodes.active = target
    bpy.ops.object.bake(type="EMIT", margin=4)
    image.filepath_raw = str(OUT / name)
    image.file_format = "PNG"
    image.save()
    print("wrote", OUT / name)


def main(argv):
    parser = argparse.ArgumentParser(prog="blender -b -P tools/planet_textures.py --",
                                     description=__doc__.split("\n\n")[0])
    layers = {"moon": _moon, "clouds": _clouds}
    parser.add_argument("--only", choices=[*KINDS, "rings", "moon", "clouds"],
                        nargs="+", help="write selected textures")
    args = parser.parse_args(argv)
    for kind, spec in KINDS.items():
        if not args.only or kind in args.only:
            bake(f"map2lap_planet_{kind}.png", lambda nodes, links, coord, spec=spec: _surface(nodes, links, coord, **spec))
    for layer, build in layers.items():
        if not args.only or layer in args.only:
            bake(f"map2lap_{layer}.png", build)
    if not args.only or "rings" in args.only:
        import bpy
        rows = ring_profile()
        image = bpy.data.images.new("rings", rows.shape[1], rows.shape[0], alpha=True)
        image.pixels = (rows[::-1] / 255.).ravel().tolist()
        image.filepath_raw = str(OUT / "map2lap_planet_rings.png")
        image.file_format = "PNG"
        image.save()
        print("wrote", OUT / "map2lap_planet_rings.png")


if __name__ == "__main__":
    main(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else [])
