"""Light sources for wet music roads, in the same world coordinates as the rendered meshes."""
from io import BytesIO
import json
from pathlib import Path

import numpy as np
from PIL import Image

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
    for name, data in glints(values).items():
        (extension/name).write_bytes(data)
    shader = Path(__file__).with_name("map2lap_wet.hlsl")
    (extension/shader.name).write_bytes(shader.read_bytes())


def _overlap(xz, step, reach):
    """Grid cells touched by each lamp's circular footprint, including across a cell seam. Pure."""
    radius = int(np.ceil(reach/step))
    offsets = np.mgrid[-radius:radius+1, -radius:radius+1].reshape(2, -1).T
    cells = np.floor(xz/step).astype(int)[:, None]+offsets
    # Distance to the closest point of the square. A lamp leaves a list only beyond its zero weight.
    delta = np.maximum(0., np.abs(xz[:, None]-(cells+.5)*step)-step/2)
    index, neighbour = np.nonzero(np.sum(delta**2, axis=2) <= reach**2)
    return index, cells[index, neighbour]


def glints(values):
    """Pack world-space lights into an RGB8 table for map2lap_wet.hlsl. Pure."""
    lights = np.asarray(values, dtype=float).reshape(-1, 6)
    xz = lights[:, (0, 2)]
    # A lamp at 25 m has half the glint's peak intensity. Query about that far along
    # the reflected ray, with room for both pavements, bends and the fade to zero.
    reach = 38
    # About one lamp spacing per bin. Coarsen on very long tracks to bound the empty grid.
    step = max(24, int(np.ceil(np.ptp(xz, axis=0).max()/2048))) if len(lights) else 24
    ids, cells = _overlap(xz, step, reach)
    start = cells.min(axis=0) if len(cells) else np.zeros(2, dtype=int)
    width, height = np.ptp(cells, axis=0)+1 if len(cells) else (1, 1)
    keys = (cells-start) @ [1, width]
    order = np.argsort(keys, kind="stable")
    # Two consecutive offsets delimit a cell's list. Every entry is three texels:
    # low and high XYZ bytes relative to this cell, then the linear RGB tint.
    count = np.bincount(keys, minlength=width*height)
    offsets = len(count)+1+3*np.r_[0, count.cumsum()]
    if offsets[-1] >= 1 << 24:
        raise ValueError("Wet road light table exceeds RGB24 addressing")
    table = np.zeros(((int(offsets[-1])+2047)//2048, 2048, 3), dtype=np.uint8)
    pixels = table.reshape(-1, 3)
    pixels[:len(offsets)] = offsets[:, None] >> [0, 8, 16]
    entries = pixels[len(offsets):offsets[-1]].reshape(-1, 3, 3)
    low = float(lights[:, 1].min()) if len(lights) else 0.
    span = max(1., float(np.ptp(lights[:, 1]))) if len(lights) else 1.
    local = lights[ids[order], :3].copy()
    local[:, (0, 2)] -= cells[order]*step-reach
    local[:, 1] -= low
    xyz = np.rint(local/[step+2*reach, span, step+2*reach]*65535).astype(np.uint16)
    entries[:, 0], entries[:, 1] = xyz, xyz >> 8
    entries[:, 2] = np.rint(np.clip(lights[ids[order], 3:], 0., 1.)*255)
    spec = dict(grid=[*map(int, start*step), int(width), int(height)], size=[step, reach, low, span])
    png = BytesIO()
    Image.fromarray(table).save(png, "PNG")
    return {"map2lap_glints.json": json.dumps(spec).encode(), "map2lap_glints.png": png.getvalue()}
