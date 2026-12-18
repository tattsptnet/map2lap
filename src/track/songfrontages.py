"""Bangkok shopfronts and apartment blocks outside the concrete walls of the City design."""
from functools import lru_cache
import io
import json
from pathlib import Path
import random
import tempfile

import numpy as np
from PIL import Image

from track import kn5, songcity, songoverhead, songstructures, songwet, textures


LIBRARIES = ("shophouses", "tenements", "towers", "overhead")


def _template(model, instance, asset, top, height):
    """One local curb mesh with the lighting class packed above U. Pure."""
    name = model.document["nodes"][instance.node]["name"]
    vertices, faces, offset = [], [], 0
    for index in instance.primitives:
        part = model.primitives[index]
        surface = model.materials[part.material]["name"]
        v = np.zeros(len(part.positions), dtype=kn5.VERTEX)
        v["pos"], v["normal"] = part.positions, part.normals
        # Flat normals are split at the corners in Blender. Shade side walls and soffits
        # separately from street-facing concrete, while keeping each building one draw.
        light = {"windows": 3, "neon": 4}.get(surface)
        if light is None:
            light = np.where(part.normals[:, 1] > .6, 2, np.where(part.normals[:, 2] < -.6, 0, 1))
        v["uv"][:, 0] = part.uvs[:, 0]+light
        v["uv"][:, 1] = top+part.uvs[:, 1]*height
        vertices.append(v)
        faces.append(part.indices+offset)
        offset += len(v)
    if offset > 65535:
        raise ValueError(f"Oversized City building {name}")
    v = np.concatenate(vertices)
    low, high = v["pos"].min(axis=0), v["pos"].max(axis=0)
    centre = (low+high)/2
    node = kn5.Node(2, "nocol_soi_"+name, 1, visible=1, renderable=1, vertices=v,
                    indices=np.concatenate(faces).astype("<u2").ravel(), material=0,
                    bs_center=tuple(centre), bs_radius=float(np.linalg.norm(high-centre)))
    return node, dict(name=node.name, width=float(high[0]-low[0]), depth=float(high[2]),
                      height=float(high[1]), tower=asset=="towers", residential=name.startswith("flats"))


@lru_cache(maxsize=1)
def _library():
    """Pack the GLBs into one shared mesh library and one mipmapped sheet for CSP."""
    root = kn5.Node(1, "M2L_SOI", 1, matrix=tuple(np.eye(4).ravel()))
    variants, sheets, signs = [], [], {}
    models = [songstructures._model(asset) for asset in LIBRARIES]
    for model in models:
        sheet, = model.images
        sheets.append(np.asarray(Image.open(io.BytesIO(sheet)).convert("RGB")))
    # The signs and cables need only a short strip below the three building sheets.
    total = sum(map(len, sheets))
    top = 0
    for asset, model, sheet in zip(LIBRARIES, models, sheets):
        for instance in model.instances:
            node, variant = _template(model, instance, asset, top/total, len(sheet)/total)
            root.children.append(node)
            if not variant["tower"]:
                sign = songwet.sign(model, instance, sheet)
                if sign is not None:
                    signs[node.name] = sign
            if asset != "overhead":
                variants.append(variant)
        top += len(sheet)
    mat = kn5.Material("MusicHighway", "ksPerPixel", 0, 0, 0, [], [])
    with tempfile.TemporaryDirectory() as temp:
        path = Path(temp, "shops.kn5")
        kn5.write(path, [], [mat], root)
        return variants, path.read_bytes(), textures.dds_mipmaps(Image.fromarray(np.vstack(sheets))), signs


def streets(left, right, pit, models, seed, analysis, *, overhead=False):
    """Choose shop-heavy loud sections and residential quiet sections along both walls. Pure."""
    distance = pit.deck.distance
    # Match the road wear and orbit scripts: song time spans the whole lap at every length.
    time = distance/distance[-1]*analysis["duration"]
    energy = analysis["energy"]
    intensity = np.interp(time, np.arange(len(energy))*analysis["window_dt"], energy)
    towers = sorted((m for m in models if m.get("tower")), key=lambda m: m["height"])
    shops = [m for m in models if not m.get("residential") and not m.get("tower")]
    flats = [m for m in models if m.get("residential")]
    layout = songstructures.tunnel_layout(pit.deck, pit.circuit, pit, None)
    stations, spans = layout
    # The gantry projects 1.56 m past the rib. Allow another metre for the back
    # corner of a shop turning towards it on a curved approach.
    spans = [(stations[a]-2.6, stations[b]+2.6) for a,b in spans]

    def choose(rng, at, previous):
        """Draw the next frontage at a deck station, avoiding identical neighbours."""
        power = np.clip(np.interp(at, distance, intensity), 0., 1.)
        # A flat block occupies about three shop bays. Leave a few shops open even
        # in a quiet verse, with occasional residential breaks in a loud chorus.
        group = flats if rng.random() < .58-.52*power else shops
        return rng.choice([m for m in group if m != previous] or group)

    def clear(at, radius):
        """Keep the entire frontage off the pit straight and tunnel approaches. Pure."""
        return (abs(pit.offset(at)) > pit.access_end+radius and
                not any(a-radius <= at <= b+radius for a,b in spans))

    space = songcity.Footprints()
    sites = ([], []) if overhead else None
    blocks = songcity.frontages(left, right, pit, shops+flats, seed, choose=choose, clear=clear,
                                setback=.85, space=space, sites=sites)
    if towers:
        # Keep the shop sequence independent of the towers, even when adding a new model.
        blocks.extend(_towers(left, right, pit, towers, seed, intensity, space))
    if overhead:
        blocks.extend(songoverhead.place(left, right, distance, sites, layout, seed, intensity))
    return blocks


def _towers(left, right, pit, towers, seed, intensity, space):
    """Fill the second row behind the shopfronts and the occupied tunnel wings."""
    rng = random.Random(f"towers/{seed}")
    # Reserve the full tunnel wings (12 m past the wall), the gantry and a little
    # clearance on the inside of a bend. Protect nearby return legs as well.
    across = songstructures._unit((right-left)*[1., 0., 1.])
    outer_left, outer_right = left-16*across, right+16*across
    for a,b,c,d in zip(outer_left[:-1], outer_right[:-1], outer_right[1:], outer_left[1:]):
        space.add(np.array([a,b,c,d])[:, [0,2]])
    for wall, sign in ((left, -1), (right, 1)):
        distance = np.r_[0., np.cumsum(np.linalg.norm(np.diff(wall, axis=0), axis=1))]
        start = 0.
        previous = None
        while start < distance[-1]:
            at = np.interp(start, distance, pit.deck.distance)
            power = float(np.clip(np.interp(at, pit.deck.distance, intensity), 0., 1.))
            # Bias the draw towards the shorter or taller pair, with some overlap.
            pair = towers[-2:] if rng.random() < .1+.8*power else towers[:2]
            model = rng.choice([m for m in pair if m != previous] or pair)
            end = start+model["width"]
            if end > distance[-1]:
                break
            # Leave roughly one empty lot between towers during quiet passages.
            gap = rng.uniform(.7, 1.3)*(1.-power)*model["width"] + 3.
            mid = (start+end)*.5
            station = np.interp(mid, distance, pit.deck.distance)
            if abs(pit.offset(station)) > pit.access_end+model["width"]:
                hint = sign*songcity._at(distance, across, mid)
                # The deepest shop is 15 m deep. Leave a service lane behind it.
                fit = songcity._front(wall, distance, start, end, hint, model, rng.uniform(19., 23.))
                if fit and not space.overlaps(fit[1]):
                    block, footprint = fit
                    space.add(footprint)
                    # Bound even the upper rear corner from the curb pivot on a grade.
                    rise = abs(block["forward"][1])*model["width"]/2
                    block["radius"] = int(np.ceil(np.linalg.norm([model["width"]/2, model["depth"],
                                                                   model["height"]+rise])))
                    previous = model
                    yield block
            start = end+gap


def write(extension, song, left, right, pit, analysis, scenery):
    """Place seeded frontages and export the shared library for the City design."""
    models, library, atlas, signs = _library()
    blocks = streets(left, right, pit, models, song, analysis, overhead=True)
    songwet.write(extension, scenery, blocks, signs)
    # The installed City shader uses this flag to distinguish shopfronts from the neon skyline.
    layout = dict(highway=True, blocks=blocks)
    (extension/"map2lap_neoncity.json").write_text(json.dumps(layout, separators=(",", ":"), allow_nan=False),
                                                   encoding="utf-8")
    (extension/"map2lap_neoncity.kn5").write_bytes(library)
    (extension/"map2lap_shops.dds").write_bytes(atlas)
    shader = Path(__file__).with_name("map2lap_shops.hlsl")
    (extension/shader.name).write_bytes(shader.read_bytes())
    count = sum("radius" in b for b in blocks)
    spans = sum("overhead" in b for b in blocks)
    return f"City: {len(blocks)-count-spans} street frontages, {count} towers and {spans} overhead spans"
