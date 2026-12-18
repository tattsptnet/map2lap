"""One CSP model bank for every visible parked-car variant, shared by generated and edited placements."""
from dataclasses import replace
import hashlib
import json
from pathlib import Path
import shutil
from tempfile import NamedTemporaryFile

import numpy as np

from app.seasons import snowy_spot
from app import builtinobjects, modeldata, modelmesh, trackmodels
from scenery import parkedcars
from track import kn5, objectlist, obj_to_kn5, textures

FOLDER = Path("extension/map2lap_cars")
CONFIG = "\n; Map2Lap parked cars\n[SCRIPT_...]\nSCRIPT = map2lap_parked_cars.lua\n"
SCRIPT = "map2lap_parked_cars.lua"
IDENTITY = tuple(np.eye(4).ravel())
BANK_VERSION = 1
# One data string avoids LuaJIT's per-function constant limit on city-sized tracks.
LOADER = """
local holders, models = {}, {}
local started = false
function script.update(dt)
  if started then return end
  started = true
  local root = ac.findNodes('luaRoot:yes')
  for row in placements:gmatch('[^\\n]+') do
    local v = {}
    for value in row:gmatch('%S+') do v[#v+1] = tonumber(value) end
    local i = #holders+1
    local holder = root:createNode('M2L_PARKED_' .. i, false)
    local m = holder:getTransformationRaw()
    m.side:set(v[2], v[3], v[4])
    m.up:set(v[5], v[6], v[7])
    m.look:set(v[8], v[9], v[10])
    m.position:set(v[11], v[12], v[13])
    holders[i] = holder
    models[i] = holder:loadKN5({filename='map2lap_cars/models.kn5', filter='nocol_m2lcar_' .. v[1] .. '_?'})
    if not models[i] then error('Could not load parked car ' .. v[1]) end
  end
  placements = nil
  ac.log('Map2Lap parked cars loaded: ' .. #models)
end
"""


def _winter_bank(bank, target):
    """Partition existing car faces between the original finishes and one shared matte snow material."""
    source = kn5.read(bank)
    root = source["root"]
    materials = source["materials"]
    texture = "m2l_parked_snow.dds"
    snow = len(materials)
    light = trackmodels.light("vehicle")
    props = [(key, value, (0., 0.), (0., 0., 0.), (0., 0., 0., 0.)) for key, value in light.items()]
    materials.append(kn5.Material("m2l_parked_snow", "ksPerPixel", 0, 0, 0, props, [("txDiffuse", 0, texture)]))
    images = [(name, raw) for name, _, raw in source["textures"]]
    pixels = np.full((4, 4, 4), (222, 231, 236, 255), dtype=np.uint8)
    images.append((texture, textures.dds_colour(pixels, "OPAQUE")))
    meshes = []
    caps = {}
    for mesh in root.children:
        faces = mesh.indices.reshape(-1, 3)
        # Snow rests on bonnets and roofs. Lower wheel and bumper faces stay clear below hub height.
        mask = ((mesh.vertices["normal"][faces, 1].mean(axis=1) > .60) &
                (mesh.vertices["pos"][faces, 1].mean(axis=1) > .45))
        if not mask.all():
            used, inverse = np.unique(faces[~mask].ravel(), return_inverse=True)
            meshes.append(replace(mesh, vertices=mesh.vertices[used], indices=inverse.ravel()))
        if mask.any():
            prefix = mesh.name.rsplit("_", 1)[0]
            used, inverse = np.unique(faces[mask].ravel(), return_inverse=True)
            caps.setdefault(prefix, []).append((mesh, mesh.vertices[used], inverse.reshape(-1, 3)))
    for prefix, parts in caps.items():
        vertices = np.concatenate([v for _, v, _ in parts])
        offsets = np.cumsum([0, *[len(v) for _, v, _ in parts[:-1]]])
        faces = np.concatenate([f + offset for (_, _, f), offset in zip(parts, offsets)])
        for i, (v, f) in enumerate(modelmesh.pieces(vertices, faces)):
            pos = v["pos"]
            center = (pos.min(0) + pos.max(0)) / 2
            radius = float(np.linalg.norm(pos - center, axis=1).max())
            meshes.append(replace(parts[0][0], name=f"{prefix}_snow{i}", vertices=v, indices=f.ravel(),
                                  material=snow, bs_center=tuple(center), bs_radius=radius,
                                  lod_out=obj_to_kn5.view("1WALL_cars")[0] + radius))
    root.children = meshes
    with NamedTemporaryFile(dir=target.parent, delete=False) as out:
        temporary = Path(out.name)
    try:
        kn5.write(temporary, images, materials, root)
        temporary.replace(target)
    finally:
        temporary.unlink(missing_ok=True)


def placement_rows(script, columns=(13, 14)):
    """The numeric fields in a generated CSP placement block, or None for an unknown format. Pure."""
    prefix = "local placements = [[\n"
    body, separator, _loader = script.removeprefix(prefix).partition("\n]]\n")
    if not script.startswith(prefix) or not separator:
        return None
    rows = [line.split() for line in body.splitlines()]
    return rows if all(len(row) in columns for row in rows) else None


def _script_bytes(rows, loader):
    """Encode placement rows and their Lua loader identically on build and after a season change. Pure."""
    return ("local placements = [[\n" + "\n".join(rows) + "\n]]\n" + loader).encode()


def seasonal_script(track, winter):
    """Resolve the generated parking list for this session, including previously saved 13-column lists."""
    folder = Path(track) / FOLDER
    script = folder.parent / SCRIPT
    bank = folder / "models.kn5"
    if not bank.is_file() or not script.is_file():
        return None
    original = script.read_text(encoding="utf-8")
    if not winter and "v[14]" not in original:
        return None
    fields_by_car = placement_rows(original)
    if fields_by_car is None or "nocol_m2lcar_" not in original:
        return None
    rows, flags = [], []
    for fields in fields_by_car:
        rows.append(" ".join(fields[:13]))
        if winter:
            flags.append(snowy_spot(float(fields[10]), float(fields[12])))
    loader = LOADER
    if any(flags):
        digest = trackmodels._file_hash(bank)
        target = folder / f"winter1-{digest}.kn5"
        if not target.is_file():
            _winter_bank(bank, target)
        rows = [f"{row} {int(flag)}" for row, flag in zip(rows, flags)]
        loader = LOADER.replace("'map2lap_cars/models.kn5'",
                                f"(v[14] == 1 and 'map2lap_cars/{target.name}' or 'map2lap_cars/models.kn5')")
    return _script_bytes(rows, loader)


def write_bank(folder, assets):
    """Write used snapshots in asset order, sharing content-named textures across all paint variants."""
    bank = folder / FOLDER
    bank.mkdir(parents=True, exist_ok=True)
    file, receipt = bank / "models.kn5", bank / "models.json"
    signature = [BANK_VERSION, modelmesh.ENCODER, assets]
    if file.exists() and receipt.exists():
        try:
            saved = json.loads(receipt.read_bytes())
        except (ValueError, UnicodeError):
            saved = {}
        if isinstance(saved, dict) and saved.get("inputs") == signature and saved.get("sha256") == trackmodels._file_hash(file):
            return
    root = kn5.Node(1, "parked_models", 1, matrix=IDENTITY)
    materials, images = [], {}
    for i, asset in enumerate(assets):
        source = folder / trackmodels.BUNDLE / "assets" / asset
        meta = trackmodels._verified(source, asset)
        model = modeldata.load((source / "original/model.glb").read_bytes())
        native, recipes = modelmesh.materials(model, asset, trackmodels.light("vehicle"))
        offset = len(materials)
        materials.extend(native)
        for name, recipe in recipes.items():
            if name not in images:
                images[name] = modelmesh.dds(model, recipe)
        for part in modelmesh.geometry(model, meta):
            for vertices, faces in modelmesh.pieces(part["vertices"], part["faces"]):
                pos = vertices["pos"]
                center = (pos.min(0) + pos.max(0)) / 2
                radius = float(np.linalg.norm(pos - center, axis=1).max())
                distance, shadows = obj_to_kn5.view("1WALL_cars")
                root.children.append(kn5.Node(2, f"nocol_m2lcar_{i}_{len(root.children)}", 1, visible=1,
                    cast_shadows=shadows, vertices=vertices, indices=faces.ravel(), bs_center=tuple(center),
                    bs_radius=radius, lod_out=distance + radius, material=offset + part["material"]))
    kn5.write(file.with_suffix(".tmp"), images.items(), materials, root)
    file.with_suffix(".tmp").replace(file)
    digest = trackmodels._file_hash(file)
    receipt.write_text(json.dumps({"inputs": signature, "sha256": digest}), encoding="utf-8")
    for previous in bank.glob("winter1-*.kn5"):
        if previous.name != f"winter1-{digest}.kn5":
            previous.unlink()


def export(target, scan, edits):
    """Write AC transforms from the Editor's exact model matrices, omitting deleted and density-hidden bindings."""
    target = Path(target)
    meta = scan.get("model_assets", {})
    hidden = {d["id"] for d in edits.get("deleted", [])}
    sorts = set(edits.get("object_sorts", []))
    visible = [m for m in scan.get("models", []) if meta[m["asset"]].get("native_car")
               and m["id"] + "#0" not in hidden and meta[m["asset"]]["name"] not in sorts]
    ext = target / "extension"
    script = ext / SCRIPT
    if not visible and not script.exists() and not (target / FOLDER).exists():
        return
    ext.mkdir(parents=True, exist_ok=True)
    config = ext / "ext_config.ini"
    original = config.read_bytes() if config.exists() else b""
    block = CONFIG.encode()
    kept = original.replace(block, b"").replace(block.replace(b"\n", b"\r\n"), b"")
    if visible:
        assets = sorted({m["asset"] for m in visible})
        write_bank(target, assets)
        indices = {asset: i for i, asset in enumerate(assets)}
        matrices = trackmodels.view_matrices({**scan, "models": visible}, edits.get("placed", []), edits.get("heights", []))
        rows = []
        for m in visible:
            values = np.reshape(matrices[m["id"]], (4, 4))[:, :3].ravel()
            rows.append(str(indices[m["asset"]]) + " " + " ".join(format(v, ".12g") for v in values))
        script.write_bytes(_script_bytes(rows, LOADER))
        kept += block
    else:
        script.unlink(missing_ok=True)
        for covered in (target / FOLDER).glob("winter1-*.kn5"):
            covered.unlink()
        for filename in ("models.kn5", "models.json"):
            (target / FOLDER / filename).unlink(missing_ok=True)
    if kept != original:
        config.write_bytes(kept)


def finish_build(kn5_path, parts):
    """Freeze generated parking rows as ordinary portable Editor bindings on the finished KN5."""
    track = Path(kn5_path)
    root = track.parent / trackmodels.BUNDLE
    manifest_path = root / "compiled.json"
    previous = json.loads(manifest_path.read_bytes()) if manifest_path.exists() else {}
    previous_assets = {m["asset"] for m in previous.get("models", [])} if previous.get("generated_parked") else set()
    assets, models = {}, []
    for part in parts:
        for i, spot in enumerate(objectlist.load_side(part).get("parked", [])):
            key = (spot["key"], spot.get("paint"))
            if key not in assets:
                meta, raw = builtinobjects.vehicle(*key)
                asset, record = trackmodels.snapshot_description(meta)
                package = root / "assets" / asset
                (package / "original").mkdir(parents=True, exist_ok=True)
                (package / "original/model.glb").write_bytes(raw)
                (package / "asset.json").write_bytes(trackmodels._json({**record, "id": asset}))
                shutil.copyfile(parkedcars.PACK / "LICENSE.txt", package / "LICENSE.txt")
                assets[key] = asset, meta
            identifier = hashlib.sha256(f"{Path(part).stem}#{i}".encode()).hexdigest()[:24]
            models.append({"id": "instance_" + identifier, "asset": assets[key][0], "at": spot["at"],
                           "basis": spot["basis"], "collision": "mesh", "replaces": None})
    if models:
        scan = kn5.scan(track)
        manifest = {"schema": trackmodels.SCHEMA, "generated_parked": True, "kn5": trackmodels._file_hash(track),
                    "models": models, "placed": [], "model_deleted": [], "model_heights": {},
                    "meshes": [m["name"] for m in scan["meshes"] if m["name"].startswith("1WALL_carcol_")]}
        trackmodels.write_compiled(root, manifest)
    elif previous.get("generated_parked"):
        manifest_path.unlink()
    for asset in previous_assets - {asset for asset, _ in assets.values()}:
        package = root / "assets" / asset
        if trackmodels.KEY.fullmatch(asset) and package.is_dir():
            shutil.rmtree(package)
    export(track.parent, {"models": models, "model_assets": dict(assets.values())}, {})
