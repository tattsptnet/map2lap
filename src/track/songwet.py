"""Light sources for wet music roads, in the same world coordinates as the rendered meshes."""
import json
from pathlib import Path

import numpy as np

from track import songstructures


def sign(model, instance, sheet):
    """Centre and linear tint of the largest street-facing lightbox in the GLB. Pure."""
    best, result = 0., None
    for i in instance.primitives:
        part = model.primitives[i]
        if model.materials[part.material]["name"] != "neon":
            continue
        triangles = part.positions[part.indices]
        a, b, c = triangles.transpose(1, 0, 2)
        # Shops face local -Z. A bridge spans the road and carries its ad on both faces.
        area = -np.cross(b-a, c-a)[:, 2]
        index = area.argmax()
        if area[index] <= best:
            continue
        best = area[index]
        tri = triangles[index]
        uv = part.uvs[part.indices[index]]*sheet.shape[1::-1]
        x, y = np.floor(uv.min(axis=0)).astype(int)
        u, v = np.ceil(uv.max(axis=0)).astype(int)
        # Bright letters contribute more than the dark paint behind them.
        pixels = sheet[y:v, x:u].reshape(-1, 3)
        if len(pixels):
            colour = np.mean((pixels/255.)**2.2, axis=0)
            result = (tri.max(axis=0)+tri.min(axis=0))*.5, colour/max(.01, colour.max())
    return result


def _lamps(scenery):
    """Recover the centres of the actual bulb meshes, including tunnel pairs. Pure after model loading."""
    for node in scenery:
        if node.name.startswith("nocol_music_sodium_glass_"):
            asset, colour = "sodium", (1., .51, .18)
        elif node.name.startswith("nocol_music_tunnel_lit_lamps"):
            asset, colour = "tunnel_lit", (.7, .84, 1.)
        else:
            continue
        glass = songstructures._parts(asset)["glass"][0]["pos"]
        # songstructures._place repeats the same glass vertices at each station.
        places = node.vertices["pos"].reshape(-1, len(glass), 3)
        if asset == "tunnel_lit":
            places = np.concatenate((places[:, glass[:,0]<0], places[:, glass[:,0]>0]))
        for point in places.mean(axis=1):
            yield point, colour


def _signs(blocks, signs):
    """Place a neon reflection at each street sign and footbridge, using the renderer's axes. Pure."""
    for block in blocks:
        source = signs.get(block["variant"])
        if source is None:
            continue
        (x, y, z), colour = source
        axis = np.asarray(block["forward"])
        back = np.asarray(block["outward"])
        if back[2]*axis[0] < back[0]*axis[2]:
            axis = -axis
        point = block["pos"] + x*axis + [0., y, 0.] + z*back
        yield point, colour


def write(extension, scenery, blocks, signs):
    """Write City light positions and colours plus their road shader."""
    write_lights(extension, [*_lamps(scenery), *_signs(blocks, signs)])


def glacier(extension, scenery):
    """Reflect the two embedded light cores in each Ice bay on the polished road."""
    glass = songstructures._parts("glacier")["glass"][0]["pos"]
    lights = []
    for node in scenery:
        if node.name.startswith("nocol_music_tunnel_lit_lamps"):
            points = node.vertices["pos"].reshape(-1, len(glass), 3)
            for sign in (-1, 1):
                for centre in points[:, sign*glass[:, 0]>0].mean(axis=1):
                    lights.append((centre, (.41, .81, 1.)))
    write_lights(extension, lights)


def write_lights(extension, lights):
    """Export world positions and tints to the wet deck's local reflection pass."""
    values = [np.round([*pos, *colour], 3).tolist() for pos,colour in lights]
    (extension/"map2lap_wet.json").write_text(json.dumps(values, separators=(",", ":"), allow_nan=False))
    shader = Path(__file__).with_name("map2lap_wet.hlsl")
    (extension/shader.name).write_bytes(shader.read_bytes())
