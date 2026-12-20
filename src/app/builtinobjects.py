"""Library packages of our own generated scenery, enabled by assets/builtin-objects.json.

Source geometry and artwork stay in scenery/: a package is prepared once into cache/builtin-objects, content addressed like an
import. A tree also retains its real TreeFX .bin; the GLB is its library/placement preview, not its game representation.
"""
import functools
import hashlib
import io
import json
from pathlib import Path
import random
import struct
import tempfile
import threading

import numpy as np
from PIL import Image, ImageFilter

from app import housechimneys, modeldata, modelimport, version
from scenery import houseshopassets, informationsigns, parkedcars, propsmesh, rocks, seating, trafficsigns, treefx

SHOP_FITTINGS = {**houseshopassets.SHOPFRONTS, **houseshopassets.WALL_SIGNS, **houseshopassets.BLADES}

ROAD_MARKERS = {"at-delineator": "Austrian delineator post",
                "at-snow-delineator": "Austrian delineator with snow pole",
                "at-glockner-stone": "Grossglockner roadside stone",
                "at-glockner-stone-moss": "Grossglockner roadside stone — Weathered with moss"}
CHAMOIS = "at-tyrolean-chamois"
TOWN_SIGN = "at-town-sign"
HAY_BALES = {"at-round-hay-bale": "Round Hay Bale",
             "at-round-hay-bale-tarp": "Round Hay Bale with Tarp",
             "at-square-hay-bale": "Square Hay Bale",
             "at-square-hay-bale-stack": "Square Hay Bales – Stack of Two"}
CABLEWAYS = {"rossbach-cabin": "Four-seat Gondola Cabin", "rossbach-tower": "Gondola Support Tower",
             "rossbach-upper-terminal": "Rossbach Gondola Station"}
ROADSIDE_TITLES = {**seating.TITLES, **informationsigns.TITLES, **ROAD_MARKERS, **CABLEWAYS,
                   CHAMOIS: "Tyrolean Chamois – Wooden Statue", TOWN_SIGN: "Austrian Town Sign", **HAY_BALES}
PROP_FOLDERS = {**dict.fromkeys(ROAD_MARKERS, "road-markers"), **dict.fromkeys(HAY_BALES, "hay-bales"),
                **dict.fromkeys(CABLEWAYS, "cableways"),
                CHAMOIS: "statues", TOWN_SIGN: "traffic-signs"}
SOLID_PROPS = {"at-glockner-stone", "at-glockner-stone-moss", CHAMOIS, TOWN_SIGN, *HAY_BALES,
               "rossbach-tower", "rossbach-upper-terminal"}


def _roadside_path(name):
    """Project-relative GLB path of the named roadside Library item. Pure."""
    if name in PROP_FOLDERS:
        return f"assets/{PROP_FOLDERS[name]}/{name}.glb"
    return seating.source_path(name)

_gate = threading.RLock()
PROPS = {"streetlight": ("Street lamp", 9), "polelamp": ("Mast-mounted lamp", 3), "pole": ("Utility pole", 9),
         "bench": ("Bench", 1), "bin": ("Litter bin", .85), "hydrant": ("Fire hydrant", .8),
         "stop": ("Stop sign", 2.5), "giveway": ("Give way sign", 2.0), "signal": ("Traffic light", 4),
         **{f"speedk{n}": (f"Speed limit {n}", 2.5) for n in (50, 60, 80, 100)},
         **{g + suffix: (title + (" — Europe" if suffix else " — America"), 3)
            for g, title in (("rrcross", "Railway crossing sign"), ("rrflash", "Railway crossing lights"),
                             ("rrgate", "Railway crossing barrier")) for suffix in ("", "_eu")},
         "rrgate_l": ("Railway barrier — America, left side", 3), "rrgate_eu_l": ("Railway barrier — Europe, left side", 3),
         "door": ("Wooden door", 2.1)}


def _png(image):
    stream = io.BytesIO()
    image.save(stream, format="PNG")
    return stream.getvalue()


def _glb(parts, texture, extras=None, *, instances=None):
    """Pack painted parts and an optional repeated mesh with column-major placement matrices. Pure."""
    binary = bytearray()
    views, accessors, primitives, materials = [], [], [], []

    def view(raw):
        binary.extend(b"\0" * (-len(binary) % 4))
        index = len(views)
        views.append({"buffer": 0, "byteOffset": len(binary), "byteLength": len(raw)})
        binary.extend(raw)
        return index

    def accessor(values, kind):
        values = np.asarray(values, dtype="<u4" if kind == "SCALAR" else "<f4")
        desc = {"bufferView": view(values.tobytes()), "componentType": 5125 if kind == "SCALAR" else 5126,
                "count": len(values), "type": kind}
        if kind == "VEC3":
            desc.update(min=values.min(axis=0).tolist(), max=values.max(axis=0).tolist())
        accessors.append(desc)
        return len(accessors) - 1

    meshes = [{"primitives": primitives}]
    nodes = [{"mesh": 0}]
    groups = [(parts, primitives)]
    for repeated, matrices in instances or ():
        repeated_primitives = []
        groups.append((repeated, repeated_primitives))
        meshes.append({"primitives": repeated_primitives})
        nodes.extend({"mesh": len(meshes) - 1, "matrix": matrix} for matrix in matrices)

    def add_part(part, destination):
        positions, uv, triangles, material = part[:4]
        if not len(triangles):
            return
        # The generator's boxes and rocks have hard edges: share the artwork, keep a face's normal on its face.
        positions, uv, triangles = map(np.asarray, (positions, uv, triangles))
        p, tuv = positions[triangles].reshape(-1, 3), uv[triangles].reshape(-1, 2)
        n = np.cross(positions[triangles[:, 1]] - positions[triangles[:, 0]], positions[triangles[:, 2]] - positions[triangles[:, 0]])
        n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12)
        normals = np.asarray(part[4])[triangles].reshape(-1, 3) if len(part) > 4 else np.repeat(n, 3, axis=0)
        destination.append({"attributes": {"POSITION": accessor(p, "VEC3"), "NORMAL": accessor(normals, "VEC3"),
                                            "TEXCOORD_0": accessor(tuv, "VEC2")},
                           "indices": accessor(np.arange(len(p)), "SCALAR"), "material": len(materials)})
        materials.append({"pbrMetallicRoughness": {"baseColorTexture": {"index": 0}, "metallicFactor": 0, "roughnessFactor": 1},
                          **material})
    for group, destination in groups:
        for part in group:
            add_part(part, destination)
    images = [{"bufferView": view(_png(img)), "mimeType": "image/png"}
              for img in (texture if isinstance(texture, list) else [texture])]
    document = {"asset": {"version": "2.0", "generator": "Map2Lap", "extras": extras or {}}, "scene": 0, "scenes": [{"nodes": list(range(len(nodes)))}],
                "nodes": nodes, "meshes": meshes, "materials": materials,
                "images": images, "textures": [{"source": k, "sampler": 0} for k in range(len(images))],
                "samplers": [{"wrapS": 10497, "wrapT": 10497, "magFilter": 9729, "minFilter": 9987}],
                "buffers": [{"byteLength": len(binary)}], "bufferViews": views, "accessors": accessors}
    description = json.dumps(document, separators=(",", ":"), allow_nan=False).encode()
    description += b" " * (-len(description) % 4)
    binary.extend(b"\0" * (-len(binary) % 4))
    return (struct.pack("<4sII", b"glTF", 2, 28 + len(description) + len(binary)) + struct.pack("<I4s", len(description), b"JSON")
            + description + struct.pack("<I4s", len(binary), b"BIN\0") + binary)


def _enu(part):
    """A generator mesh from ENU to AC (x east, y up, z south), and atlas UVs from OBJ to glTF. Pure."""
    p, uv, t = part
    return np.asarray(p)[:, [0, 2, 1]] * [1, 1, -1], np.asarray(uv) * [1, -1] + [0, 1], np.asarray(t)


def _chimney(style):
    """Export a freestanding stack with the House Editor geometry, artwork and a roof-level anchor."""
    parts, images = [], []
    for role, vertices, faces in housechimneys.geometry(style, (0., 0., 0., 0.), 1.):
        paint = {"name": role, "pbrMetallicRoughness": {"baseColorTexture": {"index": len(images)},
                 "metallicFactor": 0., "roughnessFactor": .65 if role == "metal" else 1.}}
        parts.append((vertices["pos"], vertices["uv"], faces, paint, vertices["normal"]))
        with Image.open(io.BytesIO(housechimneys._image(role))) as im:
            images.append(im.convert("RGB"))
    return _glb(parts, images)


def _source(name):
    """A library entry's GLB, category and collision choice, from the same builders the generator uses. Pure."""
    if name in SHOP_FITTINGS:
        category = "shopfront" if name in houseshopassets.SHOPFRONTS else "building_sign"
        return houseshopassets.path(name).read_bytes(), category, "none"
    if name.startswith("chimney_"):
        return _chimney(name.removeprefix("chimney_")), "chimney", "none"
    if name in trafficsigns.MODELS:
        return trafficsigns.asset(name).read_bytes(), "prop", "mesh"
    if name in ROADSIDE_TITLES:
        path = Path(__file__).resolve().parents[2] / _roadside_path(name)
        return path.read_bytes(), "prop", "mesh" if name in SOLID_PROPS else "none"
    if name in treefx.LIBRARY_TREES:
        return (treefx.LIBRARY_TREE_DIR / (name + ".glb")).read_bytes(), "tree", "none"
    if name in treefx.MODELS:
        texture, lods = treefx.model(name)
        m = lods[0]
        return _glb([(m.p, m.uv, m.t, {"name": name, "alphaMode": "MASK", "alphaCutoff": .5, "doubleSided": True}, m.n)], texture,
                    {"treefx_sha256": hashlib.sha256(_tree_bin(name)).hexdigest()}), (
            "bush" if name in treefx.BUSHES else "tree"), "none"
    if name.startswith("rock_"):
        from scenery import groundcover
        shapes, triangles = rocks._variants()
        p = shapes[int(name.removeprefix("rock_"))]
        texture = groundcover._rock(random.Random(23)).filter(ImageFilter.SMOOTH)
        return _glb([(*_enu((p, p[:, :2] / rocks.UV_M, triangles)), {"name": "rock"})], texture), "rock", "mesh"
    from scenery import catalogue
    if name in catalogue.OPENINGS:
        _title, category, source = catalogue.OPENINGS[name]
        return (Path(__file__).resolve().parents[2] / source).read_bytes(), category, "none"
    if name in catalogue.names():
        _title, category, collision, _module, meshes, texture = catalogue.build(name)
        return _glb([(*_enu(m), material) for m, material in meshes], texture), category, collision
    # A pole-mounted head is authored below its attachment point; put its underside at the library's ground anchor.
    if name == "legacy_giveway":
        post, plate = propsmesh.Builder(), propsmesh.Builder()
        propsmesh.square_sign(post, plate, 0, 0, 0, 0., 2.5, propsmesh.GIVEWAY)
        solid, deco, glass = post.mesh(), plate.mesh(), None
    else:
        solid, deco, glass, _ = propsmesh.build([name], [[0, 0, 0, .3 if name == "polelamp" else 0, 0, 1, PROPS[name][1], .5]])
    parts = [(*_enu(part), {"name": label, "extras": {"map2lapCollision": collide, "map2lapLamp": label == "lamp_glass"}})
             for part, label, collide in ((solid, "props_solid", True), (deco, "props", False), (glass, "lamp_glass", False))
             if part is not None and len(part[2])]
    return _glb(parts, _props_texture()), "prop", "mesh" if solid is not None else "none"


@functools.lru_cache(maxsize=1)
def _props_texture():
    return propsmesh.atlas()


@functools.lru_cache(maxsize=32)
def _tree_bin(name):
    stream = io.BytesIO()
    treefx.write_bin(stream, name)
    return stream.getvalue()


@functools.lru_cache(maxsize=1)
def _packages():
    """Immutable descriptions and original bytes, once per process. No library or track is changed."""
    from app import objectlibrary
    from scenery import catalogue
    out = {}
    extras = set(catalogue.names())
    # The Alpine song design's trees stay with it: they are made from Poly Haven's scans, not by our generator.
    species = [name for name in treefx.OWNED_SPECIES if name not in treefx.ALPINE_TREES]
    for name in (*species, *(f"rock_{n}" for n in range(rocks.VARIANTS)), *PROPS, *catalogue.names(), *catalogue.OPENINGS,
                 *(f"chimney_{style}" for style in housechimneys.STYLES), *SHOP_FITTINGS, *ROADSIDE_TITLES, "legacy_giveway"):
        raw, category, collision = _source(name)
        model, digest = modeldata.load(raw), hashlib.sha256(raw).hexdigest()
        if name in treefx.LIBRARY_TREES:
            title, source = treefx.LIBRARY_TREES[name], f"assets/deciduous-trees/{name}.glb"
        elif name in SHOP_FITTINGS:
            title = SHOP_FITTINGS[name]
            source = houseshopassets.path(name).relative_to(Path(__file__).resolve().parents[2]).as_posix()
        elif category == "chimney":
            title, source = housechimneys.STYLES[name.removeprefix("chimney_")], "src/app/housechimneys.py"
        elif name in catalogue.OPENINGS:
            title, _, source = catalogue.OPENINGS[name]
        elif name in ROADSIDE_TITLES:
            title, source = ROADSIDE_TITLES[name], _roadside_path(name)
        else:
            title = catalogue.description(name)[0] if name in extras else PROPS[name][0] if name in PROPS else (
                f"Rock {int(name[5:]) + 1}" if name.startswith("rock_") else name.replace("_", " ").title())
            source = catalogue.description(name)[1] if name in extras else "treefx" if name in treefx.MODELS else "rocks" if name.startswith("rock_") else "propsmesh"
            source = (f"assets/traffic-signs/{trafficsigns.asset(name).name}" if name in trafficsigns.MODELS
                      else f"src/scenery/{source}.py")
        meta = {"name": PROPS["giveway"][0] if name == "legacy_giveway" else title,
                "category": category, "metres_per_unit": 1, "anchor": [0, 0, 0], "collision": collision}
        id = objectlibrary.identity(digest, meta)
        record = {"schema": objectlibrary.SCHEMA, "kind": "model", "id": id, **meta, "creator": "Map2Lap (zabooz)",
                  "license": "MIT", "source_url": version.REPO_URL, "copyright": "Copyright (c) 2026 zabooz",
                  "attribution": "Map2Lap; generator based on BeamNG.Earth by TecnaGamer (MIT).",
                  "tags": ["Map2Lap", "painted", category], "geometry": objectlibrary._summary(model), "material_lighting": "matte",
                  "builtin": {"name": name, "source": source},
                  "model": {"file": "original/model.glb", "filename": name + ".glb", "sha256": digest, "bytes": len(raw)}}
        if name in catalogue.OPENINGS:
            record[f"native_{category}"] = {"style": name}
            record["attribution"] = "Map2Lap (MIT)."
            record["tags"].extend(["house", "facade", "Fenster" if category == "window" else "Haustür"])
        if category == "chimney":
            record["tags"].extend(["house", "roof", "Schornstein", "Kamin", "Rauchfang"])
        if name in SHOP_FITTINGS:
            record["attribution"] = "Map2Lap (MIT)."
            record["tags"].extend(["house", "facade", "shop", "hotel"])
            if category == "shopfront":
                record["native_window"] = {"style": name}
                record["tags"].append("Schaufenster")
            else:
                record["tags"].extend(["Gebäudeschild", "Ausleger" if name in houseshopassets.BLADES else "Namensschild"])
        if name in ("alpine", "alpine_plank"):
            record["tags"].extend(["Alpine", "Tirol", "Österreich"])
        if name in catalogue.bridgerails.TITLES:
            record["tags"].extend(["bridge railing", "Brückengeländer", "Geländer", {"bridge_wood": "Holz", "bridge_steel": "Leitplanke", "bridge_steel_red": "Leitplanke rot", "bridge_concrete": "Beton"}[name]])
        if name in CABLEWAYS:
            record["tags"].extend(["Seilbahn", "Gondelbahn", "Heiligenblut", "Österreich",
                                   {"rossbach-cabin": "Kabine", "rossbach-tower": "Stütze",
                                    "rossbach-upper-terminal": "Bergstation"}[name]])
        if name in ROAD_MARKERS:
            record["tags"].extend(["road marker", "Straßenpfosten", "Österreich"])
        if name == TOWN_SIGN:
            record["tags"].extend(["Ortstafel", "Ortsschild", "Ortsende", "Österreich", "Heiligenblut"])
        if name == "alpenrose_shrub":
            record["tags"].extend(["Alpenrose", "Almrausch", "evergreen", "winter", "Österreich"])
        if name == CHAMOIS:
            record["tags"].extend(["Gams", "Holzstatue", "Kreisverkehr", "Kitzbühel", "Tirol", "Österreich", "Alpen", "roundabout"])
        if name in HAY_BALES:
            record["tags"].extend(["Heuballen", "Landwirtschaft", "farm"])
        if name in treefx.OWNED_SPECIES:
            native = _tree_bin(name)
            record["native_tree"] = {"file": "native/model.bin", "model": name, "sha256": hashlib.sha256(native).hexdigest(), "bytes": len(native)}
        out[id] = record, raw
    return out


@functools.lru_cache(maxsize=len(parkedcars.KEYS))
def vehicle(key, paint=None):
    """The immutable Library entry and credited original for an automatic or manually placed car."""
    from app import objectlibrary
    if key not in parkedcars.KEYS:
        raise ValueError("Unknown parked car")
    raw = (parkedcars.PACK / (key + ".glb")).read_bytes()
    title = parkedcars.title(key)
    if paint is not None:
        doc, _ = modeldata._chunks(raw)
        body = next(m for m in doc["materials"] if m["name"] == parkedcars.BODY_MATERIAL[key])
        body["pbrMetallicRoughness"]["baseColorFactor"] = [*parkedcars.PAINT[paint][1], 1.]
        doc["asset"]["extras"]["modifications"] += f" Body repainted {paint.lower()}."
        raw = modelimport._with_document(raw, doc)
        title += " - " + paint
    model = modeldata.load(raw)
    digest = hashlib.sha256(raw).hexdigest()
    credits = model.document["asset"]["extras"]
    meta = {"name": title, "category": "vehicle", "metres_per_unit": 1,
            "anchor": [0, 0, 0], "collision": "mesh"}
    return {"schema": objectlibrary.SCHEMA, "kind": "model", "id": objectlibrary.identity(digest, meta), **meta,
            "creator": credits["author"].split(" (")[0], "license": "CC BY 4.0", "source_url": credits["source"],
            "attribution": credits["author"] + " (CC BY 4.0). " + credits["modifications"],
            "tags": ["Map2Lap", "parked", "vehicle"], "geometry": objectlibrary._summary(model),
            "native_car": True, "builtin": {"name": key, "source": "assets/parked-cars/" + key + ".glb"},
            "model": {"file": "original/model.glb", "filename": key + ".glb", "sha256": digest, "bytes": len(raw)}}, raw


def catalogue(root):
    """Our shipped entries, empty for an app folder without the manifest (such as a test's isolated library)."""
    manifest = Path(root, "assets/builtin-objects.json")
    if not manifest.is_file():
        return []
    if json.loads(manifest.read_text(encoding="utf-8")).get("version") != 1:
        raise ValueError("Unknown built-in object catalogue")
    return [r for r, _ in _packages().values() if r["category"] != "vehicle" and r["builtin"]["name"] != "legacy_giveway"
            ] + [vehicle(key)[0] for key in parkedcars.KEYS]


def folder(root, id):
    """The immutable built-in package id, prepared atomically from our builders; None for another asset."""
    asset = next((a for a in catalogue(root) if a["id"] == id), None)
    if asset is None:
        # Groups can retain the immutable ids of earlier procedural models.
        if not Path(root, "assets/builtin-objects.json").is_file() or id not in _packages():
            return None
        asset = _packages()[id][0]
    target = Path(root, "cache/builtin-objects", id)
    description = target / "asset.json"
    metadata = json.dumps(asset, sort_keys=True)
    with _gate:
        if description.is_file():
            # Names and search tags can change while the model keeps its immutable id.
            if description.read_text(encoding="utf-8") != metadata:
                with tempfile.TemporaryDirectory(dir=target.parent) as temporary:
                    updated = Path(temporary, "asset.json")
                    updated.write_text(metadata, encoding="utf-8")
                    updated.replace(description)
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.TemporaryDirectory(prefix=".builtin_", dir=target.parent) as temporary:
                ready = Path(temporary, "ready")
                (ready / "original").mkdir(parents=True)
                if asset.get("native_car"):
                    (ready / "original/model.glb").write_bytes(vehicle(asset["builtin"]["name"])[1])
                    notice = (parkedcars.PACK / "LICENSE.txt").read_text(encoding="utf-8")
                else:
                    (ready / "original/model.glb").write_bytes(_packages()[id][1])
                    project = Path(__file__).resolve().parents[2]
                    notice = (project / "LICENSE").read_text(encoding="utf-8") + "\n\n" + (project / "LICENSE-BeamNG.Earth").read_text(encoding="utf-8")
                (ready / "LICENSE.txt").write_text(notice, encoding="utf-8")
                if "native_tree" in asset:
                    (ready / "native").mkdir()
                    (ready / asset["native_tree"]["file"]).write_bytes(_tree_bin(asset["native_tree"]["model"]))
                (ready / "asset.json").write_text(metadata, encoding="utf-8")
                ready.rename(target)
    return target
