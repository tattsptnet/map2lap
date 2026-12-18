"""A built track as the generator page's Editor tab shows it in 3D: what its kn5 holds, each mesh's and texture's bytes
read from the file on demand (a long track's kn5 does not fit into memory). Map2Lap's tracks only (mytracks.FILE).
"""
import functools
import io
import json
import math
import os
import re
import struct
import threading

import numpy as np

from app import mytracks, tracksource
from track import editorinfo, groundmaterial, kn5, objectlist, surfaceindex

VERTEX_BYTES = kn5.VERTEX.itemsize
START = "AC_START_0"


class NotOurs(Exception):
    """No kn5 of a Map2Lap track there."""


class Unreadable(Exception):
    """The kn5 can't be read now, or is no more the one asked about: a build is writing it, or has replaced it."""


class CopiesChanged(Unreadable):
    """The generated mesh layout is obsolete; the view needs the current copy index."""


class ModelsChanged(Unreadable):
    """The requested draft's generated mesh numbers no longer describe the current models."""


def _revision(stat):
    """Which state of a file a stat result is of. Pure."""
    return f"{stat.st_mtime_ns}-{stat.st_size}"


def kn5_path(ac, name):
    """The kn5 of the track name in the AC folder ac: its own, the one AC drives. An official track (app/official.py)
    is finished as published and ships without the Editor's files, so the Editor treats it as not ours."""
    root = os.path.join(ac, "content", "tracks", name)
    path = os.path.join(root, name + ".kn5")
    if not os.path.exists(path):
        raise NotOurs(name)
    try:
        info = track_info(root)
    except OSError:
        raise NotOurs(name) from None
    if info.get("official"):
        raise NotOurs(name)
    return path


_info_lock = threading.Lock()


@functools.lru_cache(maxsize=8)
def _read_info(root, stamp):
    info = mytracks.load(root)
    if not isinstance(info, dict):
        raise ValueError("Unreadable track metadata")
    return info


def track_info(root):
    """Read-only Editor metadata for the installed track directory, shared across requests until its file changes."""
    root = os.fspath(root)
    with _info_lock:  # Concurrent mesh and image requests can all arrive before the first parse finishes.
        st = os.stat(os.path.join(root, mytracks.FILE))
        try:
            return _read_info(root, (st.st_dev, st.st_ino, st.st_mtime_ns, st.st_ctime_ns, st.st_size))
        except ValueError:
            return {}  # A partial write can be retried on the next request.


def recipe(ac, name):
    """What the Editor's last Save of the track name was made of ("edits" in its map2lap.json: trackcopy.save), if it counts: its
    source is there and the track's kn5 is still the one that Save wrote. Built again since (whole, or failed halfway), or the
    source lost: None, and what the Save left out stays out of the track's own kn5 for good."""
    path = kn5_path(ac, name)
    try:
        edits = track_info(os.path.dirname(path)).get("edits") or {}
    except OSError:
        return None
    if not (isinstance(edits, dict) and tracksource.exists(edits.get("source"))):
        from app import trackmodels
        cold = trackmodels.cold_recipe(ac, name)
        ai = {key: edits[key] for key in ("aiCorrections", "aiMargins", "aiLine") if edits.get(key)} if isinstance(edits, dict) else {}
        if ai:
            if not cold:
                revision = objectlist.state_of(path)
                cold = {"base": revision, "kn5": revision, "source": None, "saved": 0,
                        "deleted": [], "object_sorts": []}
            return {**cold, **ai}
        return cold
    return edits if edits.get("kn5") == objectlist.state_of(path) else None


def served(ac, name):
    """(the kn5 the Editor shows of the track name and its draft's ids are of, the source's id or None): its source while its recipe
    counts, else its own kn5."""
    own, saved = kn5_path(ac, name), recipe(ac, name)
    return (tracksource.kn5_of(saved["source"]), saved["source"]) if saved and saved.get("source") else (own, None)


# The spectator streams the track and its shared CSP parking bank concurrently.
@functools.lru_cache(maxsize=2)
def _scan(path, _revision_of_file, rigid_frames=False):
    return kn5.scan(path, rigid_frames=rigid_frames)


def _scanned(ac, name):
    """(the served kn5's path, its scan, its revision). Rigid frames: our builds hold every mesh in the world's frame, where
    they change nothing; an imported Kunos layout (kunosmerge) keeps its AC_* nodes (start places, crew, cones) as subtrees
    with their own frames, which the view carries to their meshes and AC_START_0."""
    return scan_file(served(ac, name)[0], rigid_frames=True)


def scan_file(path, *, rigid_frames=False):
    """The KN5 at path, its scan and its revision."""
    try:
        revision = _revision(os.stat(path))
        scan = _scan(path, revision, True) if rigid_frames else _scan(path, revision)
        return path, scan, revision
    except (AssertionError, struct.error, ValueError, OSError) as e:      # (cut off: a build is writing it)
        raise Unreadable(str(e)) from e


def _prop(material, name, default):
    """A material's value by name. Pure."""
    return next((p[1] for p in material.props if p[0] == name), default)


def _mask_extent(material):
    """Native mask UV compression, independent of physical photograph repetition. Pure."""
    return next((list(p[2]) for p in material.props if p[0] == 'm2lMaskExtent'), [1., 1.])


def tile_uv(u, v, scale, global_uv, tx, ty):
    """A ground mesh's UV (kn5's: v negated) as its tile's own, u 0..1 and v -1..0 over the whole 256 m, which the
    Editor's masks cover: divided by its scale (a build's: world tiles times groundmaterial.UV_SCALE), less a global UV's
    tile origin. Pure."""
    u, v = u / scale, v / scale
    if global_uv:
        u, v = u - tx, v + ty
    return u, v


def uv_scale(material):
    """What a ground material's mesh UVs are scaled by (groundmaterial.uv_props; 1 without). A track built while its tile
    textures had their guard at the texture's edge (m2lUVGuard) is built again: its tile images don't lie at the world's
    phase, a Save would need a copy of each. Pure."""
    if _prop(material, "m2lUVGuard", 0.):
        raise ValueError("This track was built before Map2Lap 0.6: its ground is painted once it is built again")
    return _prop(material, "m2lUVScale", 1.)


def base_scale(material):
    """The scale its tile image lies at (groundmaterial.UV_SCALE): a Save's m2lBaseScale, whose mesh UVs are its mask's
    canvas, else its mesh UVs'. Pure."""
    return _prop(material, "m2lBaseScale", 0.) or uv_scale(material)


def material_uv(material, tx, ty, u, v):
    """tile_uv by what the ground material of tile (tx, ty) says of its UVs. Pure."""
    return tile_uv(u, v, uv_scale(material), _prop(material, "m2lUVGlobal", 0) == 1, tx, ty)


def _material(material):
    """Names, colour-layer inputs/scales, ksAmbient and ksDiffuse (their sum and apart), ksSpecular and ksSpecularEXP and
    alpha flags for the view. Pure."""
    texture = next((tex for slot, _n, tex in material.maps if slot == "txDiffuse"), None)
    ambient, diffuse = _prop(material, "ksAmbient", 0.5), _prop(material, "ksDiffuse", 0.5)
    result = {"name": material.name, "shader": material.shader, "texture": texture,
              "bright": ambient + diffuse, "ambient": ambient, "diffuse": diffuse,
              "specular": _prop(material, "ksSpecular", 0.), "specular_exp": _prop(material, "ksSpecularEXP", 1.),
              "alpha_ref": _prop(material, "ksAlphaRef", 0.5) if material.alpha_tested else 0.0,
              "blend": bool(material.blend)}
    if material.shader == "ksPerPixelMultiMap":
        # Edited facade paint is the small, alpha-zero diffuse chip. Its neutral metres-wide albedo is txDetail.
        tint = next((p[3] for p in material.props if p[0] == "m2lFacadeTint"), None)
        albedo = next((tex for slot, _, tex in material.maps if slot == "txDetail"), None)
        if tint is not None and albedo:
            result.update(texture=albedo, facade_tint=list(tint))
    if (material.shader == "ksPerPixelNM" or "facade_tint" in result) and not _prop(material, "nmObjectSpace", 0.):
        normal = next((tex for slot, _, tex in material.maps if slot == "txNormal"), None)
        if normal:
            result["normal_texture"] = normal
    if material.shader == "ksPerPixel_dual_layer":
        maps = {slot: tex for slot, _n, tex in material.maps}
        scale = _prop(material, "uvMult", 1.)
        if texture and maps.get("txLayer1") and maps.get("txLayer1_Mask") and math.isfinite(scale) and scale > 0:
            result["dual_layer"] = {"base": maps["txLayer1"], "mask": maps["txLayer1_Mask"], "scale": scale}
    elif material.shader == "ksMultilayer":
        maps = {slot: tex for slot, _n, tex in material.maps}
        scale = _prop(material, "multR", 1.)
        if (texture == groundmaterial.WHITE and maps.get("txMask") == groundmaterial.MASK and maps.get("txDetailR")
                and _prop(material, "magicMult", 1.) == 1 and math.isfinite(scale) and scale > 0):
            result.update(texture=maps["txDetailR"], world_scale=[scale, scale])
    elif material.shader in (groundmaterial.NM4, "ksMultilayer_objsp"):
        maps = {slot: tex for slot, _n, tex in material.maps}
        extent = _mask_extent(material)
        # (painted: its tile image in A at the mask canvas's UVs; generated classic ground has a white A, drawn as its image)
        # Saved regional copies store their own RGBA palette. A three-colour region leaves A white.
        region = _prop(material, "m2lGroundPass", 0) == 3
        if maps.get("txMask") and maps.get("txDetailA") and (region or maps["txDetailA"] != groundmaterial.WHITE):
            images = []
            for channel in "RGB":
                filename = maps.get("txDetail" + channel)
                if filename and filename != groundmaterial.WHITE:
                    scale = next((list(p[2]) for p in material.props if p[0] == "mult" + channel), [1., 1.])
                    images.append({"name": filename, "scale": [v/e for v,e in zip(scale,extent)], "channel": "RGB".index(channel),
                                   "variation": _prop(material, "m2lVariation" + channel, 0) == 1})
            result.update(texture=maps["txDetailA"], splat={"base": {"name": maps["txDetailA"]},
                          "mask": {"name": maps["txMask"], "linear": True}, "images": images, "origin": [0, 0],
                          "mask_extent": extent, "mask_origin": [0,0], "base_scale": [base_scale(material)] * 2})
            if region:
                # The mesh carries the mask UV. Each photo, including A, repeats at its own float2 multiplier.
                mult_a = next((p[2] for p in material.props if p[0] == "multA"), (1., 1.))
                result["splat"].update(base_scale=[v / e for v, e in zip(mult_a, extent)],
                                       base_variation=_prop(material, "m2lVariationA", 0) == 1)
    return result


def _start(matrix):
    """The start's place and the way the car faces (AC drives along its +Z, the matrix's third row), or None. Pure."""
    return {"pos": matrix[12:15], "forward": matrix[8:11]} if matrix else None


def _route(root):
    """The route as the build wrote it (generator: data/map2lap_route.txt): (anchor [lat, lon] or None, [[AC x, AC z], ...])."""
    try:
        with open(os.path.join(root, "data", "map2lap_route.txt"), encoding="utf-8") as f:
            rows = [line.split() for line in f]
    except OSError:
        return None, []
    anchor = [float(v) for v in rows[0][1:3]] if rows and rows[0] and rows[0][0] == "anchor" else None
    return anchor, [[float(a), float(b)] for a, b, *_rest in (r for r in rows if len(r) >= 2 and r[0] != "anchor")]


def _mesh_info(i, m):
    """Common display metadata for mesh i in the full index and Insert replies. Pure."""
    return {"i": i, "name": m["name"], "material": m["material"], "vertices": m["vertices"], "indices": m["indices"],
            "lod_in": m["lod_in"], "lod_out": m["lod_out"], "center": m["center"], "radius": m["radius"],
            "copy": bool(m.get("copy")), **({"model": m["model"]} if m.get("model") else {})}


def model_append(scan, objects, before, after, revision, from_draft):
    """New bindings for already loaded assets when appending preserves the rest of the index. Pure."""
    from app import trackmodels
    previous, models = before["models"], after["models"]
    if len(models) <= len(previous) or not previous or models[:len(previous)] != previous:
        return None
    if any(before[k] != after[k] for k in ("houses", "walls", "kerbs", "stitches", "copies", "surfaces", "heights")):
        return None
    added = models[len(previous):]
    known = {m["asset"] for m in previous}
    if any(m["asset"] not in known or m.get("replaces") for m in added):
        return None
    listed = {m["id"]: objects[m["id"]] for m in added}
    poses = [p for p in after["placed"] if p["id"].rsplit("#", 1)[0] in listed]
    if [p for p in after["placed"] if p["id"].rsplit("#", 1)[0] not in listed] != before["placed"]:
        return None
    numbers = [i for entry in listed.values() for faces in entry["faces"] for i, _, _ in faces]
    return {"revision": revision, "from_draft": from_draft, "draft": scan["draft"], "models": added,
            "model_matrices": trackmodels.view_matrices({**scan, "models": added}, poses, after["heights"]),
            "objects": _view_objects(listed), "meshes": [_mesh_info(i, scan["meshes"][i]) for i in numbers if scan["meshes"][i]["renderable"]]}


def index(ac, name):
    """The track's meshes (the invisible collision ones left out), materials, textures, start, anchor and route, as JSON for
    the page. A mesh's "i" asks for its bytes (mesh_bytes), with "revision": the numbers hold for this
    state of the file only. Our kn5 hold all meshes in the world's frame: the one parent's matrix is the identity
    (obj_to_kn5)."""
    path, _s, revision = _scanned(ac, name)
    from app import trackedits
    _path, s, listed = trackedits.context(ac, name, revision)
    from app import roadfinishes, tracksurfaces, tracknative
    native_sources=tracknative.inherited(ac,name,path).get('render_sources',{})
    collision = _free_walls(listed)
    meshes = [{**_mesh_info(i, m),
               **({"approach_strip": True} if m.get("approach_strip") or tracksurfaces.is_strip(s, m) else {}),
               **({"stitch_surface": m["stitch_id"]} if m.get("stitch_id") and m["name"].startswith("1ROAD_stitch_") else {}),
               **({"verge_source": m["verge_source"]} if m.get("verge_source") else {}),
               **({"kerb_id": m["kerb_id"]} if m.get("kerb_id") else {}),
               **({"collision": True} if i in collision and not m["renderable"] else {})}
              for i, m in enumerate(s["meshes"]) if (m["renderable"] or native_sources.get(m['name']) or i in collision) and not m["name"].startswith(tracknative.PREFIX)]
    anchor, route = _route(os.path.dirname(kn5_path(ac, name)))      # (the track's own: a source holds only the kn5 and its list)
    facts = editorinfo.manifest(path)
    from app import trackpaint
    paint_errors = []
    try:
        painted = {t["i"]: t for t in trackpaint.descriptors(ac, name, revision, s.get("paints", []), errors=paint_errors)}
    except (ValueError, OSError) as error:
        paint_errors.append(str(error))
        painted = {}
    materials = [_material(m) for m in s["materials"]]
    from app import trackdetail
    try:
        context = trackdetail.retained_context(ac, name, path) if any("splat" in m for m in materials) else None
        for material in materials:
            if "splat" in material:
                material["splat"] = trackdetail.retained_layers(ac, name, path, material["name"], material["splat"], context)
    except (ValueError, OSError) as error:
        paint_errors.append(str(error))
    linear_images = _linear_images(s["materials"])
    for descriptor in painted.values():
        if "layers" in descriptor:
            for i in descriptor["materials"]:
                materials[i] = {**materials[i], "splat": descriptor["layers"], "source": materials[i]}
    from app import trackmodels
    edits = trackedits.load(ac, name) if s.get("models") else {}
    return {"revision": revision, "meshes": meshes, "materials": materials,
            "textures": [{"name": t[0], "size": t[2], "source_size": t[2], **({"linear": True} if t[0] in linear_images else {}),
                          **{k: v for k, v in painted.get(i, {}).items() if k != "i"}}
                         for i, t in enumerate(s["textures"])], "paints": s.get("paints", []), "paint_errors": list(dict.fromkeys(paint_errors)), "start": _start(s["points"].get(START)),
            "anchor": anchor, "route": route, "objects": _view_objects(listed), "draft": s.get("draft", 0),
            "wall_hidden": s.get("wall_hidden", []), "house_windows": s.get("house_windows", {}),
            "copy_revision": s.get("copy_key", ""), "surface_tiles": facts["tiles"] if facts else [],
            "road_joints": roadfinishes.groups(path, s),
            "source_ownership": editorinfo.source_ownership(path, facts["tiles"]) if facts else {},
            "surface_unprepared": surfaceindex.unprepared(path) if facts else 0,
            "models": s.get("models", []), "model_assets": s.get("model_assets", {}),
            "model_replacements": s.get("model_replacements", []),
            "treefx": len((treefx_of(path) or {}).get("trees", {})) + sum(bool(s.get("model_assets", {}).get(m["asset"], {}).get("native_tree")) for m in s.get("models", [])),
            "model_matrices": trackmodels.view_matrices(s, edits.get("placed", []), edits.get("heights", []))}


def _free_walls(objects):
    """Numbers of the meshes of an imported Kunos layout's walls that go with no object (kunosobjects): the Editor draws them
    see-through so they can be picked, moved and deleted, though AC never draws them. Pure."""
    from track import kunosobjects
    entry = (objects or {}).get(kunosobjects.KIND) or {}
    return {mesh for kind, parent, faces in zip(entry.get("kinds", ()), entry.get("parents", ()), entry.get("faces", ()))
            if kind == kunosobjects.WALL_KIND and parent < 0 for mesh, _first, _end in faces}


def _view_objects(objects):
    """The picking index omits original model parameters: they stay on disk until an editing tool needs them. Pure."""
    return {key: {k: value for k, value in entry.items() if k != "details"} for key, entry in objects.items()}


def _surface_tile(scan, mesh):
    if not 0 <= mesh < len(scan["meshes"]):
        raise ValueError("No ground mesh at this point")
    match = re.fullmatch(r"1(?:ROAD|GRASS|GRAVEL)_ground_(-?\d+)_(-?\d+)(?:_\d+)?", scan["meshes"][mesh]["name"])
    if not match:
        raise ValueError("Select a painted ground surface")
    return int(match[1]), int(match[2])


def prepare_surface(ac, name, mesh, revision):
    """Prepare loaded ground tiles' material regions, of mesh: a ground mesh's number or a list of them (the page sends those
    loaded since its last request: several are made on several processes, surfaceindex.prepare); files survive restarts and
    saved-source copies."""
    path, scan, current = _scanned(ac, name)
    if current != revision:
        raise Unreadable("The track changed")
    tiles = dict.fromkeys("{}_{}".format(*_surface_tile(scan, m)) for m in (mesh if isinstance(mesh, list) else [mesh]))
    result = surfaceindex.prepare(path, list(tiles))
    if _revision(os.stat(path)) != revision:
        raise Unreadable("The track changed while selection was being prepared")
    return result


def surface(ac, name, mesh, u, v, revision, whole=False):
    """A connected ground region or all matching prepared regions, from the source's lossless build facts."""
    path, _scan, _current = _scanned(ac, name)
    result = surfaceindex._with_masks(path, surface_region(ac, name, mesh, u, v, revision, whole))
    if _revision(os.stat(path)) != revision:
        raise Unreadable("The track changed while the surface was being selected")
    return result


def surface_region(ac, name, mesh, u, v, revision, whole=False):
    """What surface selects, without its masks (surfaceindex.regions): their tiles, read a portion at a time by Apply."""
    path, scan, current = _scanned(ac, name)
    if current != revision:
        raise Unreadable("The track changed")
    tx, ty = _surface_tile(scan, mesh)
    u, v = material_uv(scan["materials"][scan["meshes"][mesh]["material"]], tx, ty, float(u), float(v))
    # kn5 UV v is negated by the writer; the masks use ordinary north-pointing v.
    result = surfaceindex.regions(path, tx, ty, float(u), -float(v), whole)
    if _revision(os.stat(path)) != revision:
        raise Unreadable("The track changed while the surface was being selected")
    return result


def surfaces(ac, name, points, revision):
    """An additive selection of prepared ground regions, all belonging to the same served source."""
    if not isinstance(points, list) or not 1 <= len(points) <= 64 or not all(isinstance(p, dict) for p in points):
        raise ValueError("Select at most 64 ground regions")
    results = [surface(ac, name, int(p["mesh"]), float(p["u"]), float(p["v"]), revision, bool(p.get("whole"))) for p in points]
    return surfaceindex.merge(results)


def objects(ac, name):
    """The build's list of the track's single objects (track.objectlist): {a tile: {"kinds", "sorts" (not in older builds'), "at",
    "parents", "faces"}}; empty for a track built before it, or when the list isn't of this state of the kn5. Of the served kn5."""
    from app import trackedits
    _path, _s, revision = _scanned(ac, name)
    return trackedits.context(ac, name, revision)[2]


def copy_index(ac, name):
    """Only generated mesh metadata and copied object lists: a copy change need not resend a long track's source index."""
    from app import trackedits
    _path, source, revision = _scanned(ac, name)
    _path, scan, listed = trackedits.context(ac, name, revision)
    meshes = [{"i": i, "name": m["name"], "material": m["material"], "vertices": m["vertices"], "indices": m["indices"],
               "lod_in": m["lod_in"], "lod_out": m["lod_out"], "center": m["center"], "radius": m["radius"],
               "first_face": None, "base": None, "copy": True,
               **({"approach_strip": True} if m.get("approach_strip") else {}),
               **({"stitch_surface": m["stitch_id"]} if m.get("stitch_id") and m["name"].startswith("1ROAD_stitch_") else {}),
               **({"verge_source": m["verge_source"]} if m.get("verge_source") else {}),
               **({"kerb_id": m["kerb_id"]} if m.get("kerb_id") else {})}
              for i, m in enumerate(scan["meshes"]) if m.get("copy") and m["renderable"]]
    wall_materials = {}
    if len(scan["materials"]) > len(source["materials"]) or scan.get("wall_images") or scan.get("painted_stitch_tops") or any(m.get("verge_source") for m in meshes) or scan.get("kerb_images") or any(kind in ("retaining wall", "parapet") for entry in listed.values() for kind in entry["kinds"]):
        # The current painted-ground descriptors must survive a wall layout change too, including their mask versions.
        complete = index(ac, name)
        wall_materials = {key: complete[key] for key in ("materials", "textures")}
    return {"revision": revision, "draft": scan.get("draft", 0), "copy_revision": scan.get("copy_key", ""), "meshes": meshes,
            "wall_hidden": scan.get("wall_hidden", []), "house_windows": scan.get("house_windows", {}), **wall_materials,
            "objects": _view_objects({key: value for key, value in listed.items() if key.startswith("copy_") or
                                     key in scan.get("house_tiles", ()) or any(kind in ("retaining wall", "parapet") for kind in value["kinds"])})}


@functools.lru_cache(maxsize=2)
def _list_read(list_path, kn5_state, _list_state):
    """(the object list in the file, its TreeFX section or None), if it is of that state of its kn5; else ({}, None). Not to be
    changed: the next one asking gets the same."""
    try:
        with open(list_path, encoding="utf-8") as f:
            d = json.load(f)
        fits = d["schema"] == objectlist.SCHEMA and d["kn5"] == kn5_state and objectlist.well_formed(d["objects"])
        trees = d.get("treefx")
        return (d["objects"], trees if objectlist.treefx_well_formed(trees) else None) if fits else ({}, None)
    except (OSError, ValueError, KeyError, TypeError):
        return {}, None


def _listed(path):
    """_list_read of the list beside the kn5 at path."""
    list_path = os.path.join(os.path.dirname(path), objectlist.FILE)
    try:
        return _list_read(list_path, objectlist.state_of(path), objectlist.state_of(list_path))
    except OSError:
        return {}, None


def list_of(path):
    """The object list beside the kn5 at path, if it is of that state of the file; else {}. Read once per state: each stroke of the brush
    asks, and a long track's list is large."""
    return _listed(path)[0]


def treefx_of(path):
    """The TreeFX section of the object list beside the kn5 at path ({"next", "trees"}, track.objectlist), None for none: a track
    built without TreeFX, a list of another state of the file, or a section not well formed."""
    return _listed(path)[1]


def treefx(ac, name):
    """The TreeFX trees of the track name, the served list's and those its draft adds (app.tracktrees), as the page draws them:
    "ids" in the order of their numbers, "models" (names, sorted) and per tree its "model" among them, "pos" where the draft puts
    it, "base" where the list has it, flat x, y, z, and "angle", "size", "width" as the draft leaves them; "next" the first number
    never given. What the draft deletes is in it: the page leaves it out, as it does other objects."""
    from app import trackedits, tracktrees, modeltrees
    path, _s, revision = _scanned(ac, name)
    draft = trackedits.load(ac, name)
    base = tracktrees.trees_of(treefx_of(path), draft["trees"])
    now = tracktrees.now(base, draft["placed"], draft["heights"])
    _path, scan, _objects = trackedits.context(ac, name, revision)
    native = modeltrees.trees(scan, draft["placed"], draft["heights"])
    base.update(native)
    now.update(native)
    return tree_positions(base, now, revision, draft["revision"], draft["trees_next"])


def tree_positions(base, now, revision, draft, next_id):
    """Tree placements in base and now as parallel arrays for the view. Pure."""
    models = sorted({t["model"] for t in base.values()})
    return {"revision": revision, "draft": draft, "next": next_id, "ids": list(base), "models": models,
            "model": [models.index(t["model"]) for t in base.values()], "pos": [v for t in now.values() for v in t["pos"]],
            "base": [v for t in base.values() for v in t["pos"]], **{k: [t[k] for t in now.values()] for k in ("angle", "size", "width")}}


MODEL_NAME = re.compile(r"[a-z0-9_]+")


@functools.lru_cache(maxsize=8)
def _tree_read(path, _revision_of_file):
    from scenery import treefx      # (only here: needs the engine's path from generator)
    return treefx.canonical_model(path)


def _tree_model(ac, name, model):
    """A TreeFX model of the track name as its own folder holds it (extension/trees/<model>.bin: scenery.treefx.read_bin), not as
    this Map2Lap would make it now: the trees AC shows are the file's. NotOurs for no such file."""
    if not (isinstance(model, str) and MODEL_NAME.fullmatch(model)):
        raise NotOurs(model)
    path = os.path.join(os.path.dirname(kn5_path(ac, name)), "extension", "trees", model + ".bin")
    try:
        return _tree_read(path, _revision(os.stat(path)))
    except FileNotFoundError:
        from app import modeltrees
        try:
            tree = modeltrees.read(ac, name, model)
            if tree is not None:
                return tree
        except (OSError, ValueError) as e:
            raise NotOurs(model) from e
        raise NotOurs(model)
    except (OSError, ValueError) as e:
        raise NotOurs(model) from e


def treefx_model(ac, name, model):
    """A TreeFX model of the track for the page: its "height" and "width" in m, its "lods" finest first, each its "distance" and
    "parts": texture names ("diffuse", "normal_map"), "indices", flat "pos" (m from its foot at size 1), "normals" and "uv"."""
    return tree_geometry(_tree_model(ac, name, model))


def tree_geometry(tree):
    """The model tree as JSON for the renderer. Pure."""
    return {"height": tree["height"], "width": tree["width"], **({'seasonal': tree['seasonal']} if 'seasonal' in tree else {}),
            "lods": [{"distance": lod["distance"], "parts": [
                {"diffuse": p["diffuse"], "normal_map": p["normal_map"], "indices": p["indices"].tolist(),
                 "pos": np.round(p["pos"], 4).ravel().tolist(), "normals": np.round(p["normals"], 3).ravel().tolist(),
                 "uv": np.round(p["uv"], 5).ravel().tolist()} for p in lod["parts"]]} for lod in tree["lods"]]}


def treefx_texture(ac, name, model, texture):
    """The bytes of a texture of a TreeFX model of the track (PNG, as the .bin holds it). NotOurs for one it doesn't use."""
    textures = _tree_model(ac, name, model)["textures"]
    if texture not in textures:
        raise NotOurs(texture)
    return textures[texture]


def deletable(ac, name):
    """(the kn5's revision, {what an id starts with: (how many single objects it holds, each one's kind)}, the sorts that can go all
    at once): the build's list (its TreeFX trees' ids app.tracktrees checks)."""
    from app import trackedits
    _path, _s, revision = _scanned(ac, name)
    path, s, listed = trackedits.context(ac, name, revision)
    counts, sorts = counts_of(s, listed, treefx_of(path))
    return revision, counts, sorts


def counts_of(s, listed, trees=None):
    """The objects of a scan's list by what their ids start with; the sorts include the models of the TreeFX trees (trees: the
    list's section, None for none), whose ids app.tracktrees checks. Pure."""
    return {base: (len(o["at"]), o["kinds"]) for base, o in listed.items()}, objectlist.all_sorts(listed, trees)


def _read(path, offset, size, revision):
    """size bytes at offset of the file in the given revision: checked after reading too, a build can start any time."""
    try:
        with open(path, "rb") as f:
            f.seek(offset)
            data = f.read(size)
            same = _revision(os.fstat(f.fileno())) == revision
    except OSError as e:
        raise Unreadable(str(e)) from e
    if not same or len(data) != size:
        raise Unreadable("the track file changed")
    return data


def _scan_of(ac, name, revision):
    """(the kn5's path, its scan) if it still is in the revision asked about."""
    path, s, now = _scanned(ac, name)
    if now != revision:
        raise Unreadable("the track file changed")
    return path, s


def mesh_bytes(ac, name, i, revision, moved=None, draft=None, copy_revision=None):
    """Mesh i of the scan as in the file: its vertices (kn5.VERTEX), the index count (int32), its indices (uint16). moved: a kn5.Moved
    its vertices are as it says."""
    from app import trackedits
    path, s, _objects = trackedits.context(ac, name, revision)
    if copy_revision is not None and copy_revision != s.get("copy_key", ""):
        raise CopiesChanged("The copied objects changed")
    # Generated model numbers can disappear or be reused after an edit; check before indexing the new layout.
    if copy_revision is None and draft is not None and draft != s.get("draft"):
        raise ModelsChanged("The model objects changed")
    return scanned_mesh_bytes(path, s, i, revision, moved)


# Bound one response while several local transfers run. Larger individual meshes use the single-mesh endpoint.
BATCH_PARTS = 16
BATCH_BYTES = 2 * 1024 * 1024


def mesh_batch(ac, name, indices, revision):
    """Read bounded source mesh buffers in request order, with the same draft transforms as individual reads."""
    from app import trackedits
    path, scan, _objects = trackedits.context(ac, name, revision)
    moved = trackedits.moved_now(ac, name, revision)
    return scanned_mesh_batch(path, scan, indices, revision, moved)


class InvalidMeshBatch(ValueError):
    """The requested group exceeds a transfer limit or contains unsupported meshes."""


def check_mesh_batch(parts, indices):
    """Check requested indices against the size and source constraints of a mesh batch. Pure."""
    if not 2 <= len(indices) <= BATCH_PARTS or len(indices) != len(set(indices)):
        raise InvalidMeshBatch("Invalid mesh batch")
    meshes = [parts[i] for i in indices]
    if any(m.get("copy") or m.get("model") for m in meshes):
        raise InvalidMeshBatch("Generated copies and models need their own revision")
    if sum(m["vertices"] * VERTEX_BYTES + 4 + m["indices"] * 2 for m in meshes) > BATCH_BYTES:
        raise InvalidMeshBatch("Mesh batch is too large")


def scanned_mesh_batch(path, scan, indices, revision, moved=None):
    """Join checked mesh buffers from one scan in requested order, applying optional Editor transforms."""
    check_mesh_batch(scan["meshes"], indices)
    return b"".join(scanned_mesh_bytes(path, scan, i, revision, moved) for i in indices)


def scanned_mesh_bytes(path, s, i, revision, moved=None):
    """Mesh i from scanned KN5 path in revision, with its display UV extent and optional moved vertices."""
    m = s["meshes"][i]
    from track import groundnormals
    patch=groundnormals.patches(path).get(i) if groundnormals.GROUND.fullmatch(m['name']) else None
    if "data" in m:
        vertices, faces = m["data"]
        data = vertices.tobytes() + struct.pack("<i", faces.size) + faces.tobytes()
    else:
        data = _read(path, m["offset"], m["vertices"] * VERTEX_BYTES + 4 + m["indices"] * 2, revision)
    extent = _mask_extent(s['materials'][m['material']])
    if moved and i in moved.vertices or extent != [1.,1.] or patch is not None or "frame" in m:
        import numpy as np
        vertices = moved.vertices[i] if moved and i in moved.vertices else np.frombuffer(data,kn5.VERTEX,m['vertices'])
        if not (moved and i in moved.vertices):vertices=groundnormals.apply(vertices,patch)
        if "frame" in m:
            frame = m["frame"]
            vertices = vertices.copy()
            for field in ("pos", "normal", "tangent"):
                vertices[field] = vertices[field] @ frame[:3, :3]
            vertices["pos"] += frame[3, :3]
        if extent != [1.,1.]:
            vertices=vertices.copy(); vertices['uv'] *= extent
        return vertices.tobytes() + data[m["vertices"] * VERTEX_BYTES:]
    return data


GLOW_FILE = re.compile(r"glow_(?:fac|shp|off)_[0-2]\.png")


def glow_bytes(ac, name, file):
    """A window mask of a track (scenery.facades.write_glow) as a PNG at half its size, enough for the Editor's view; None for a
    track built before them."""
    if not GLOW_FILE.fullmatch(file):
        raise ValueError(f"Not a window mask: {file}")
    path = os.path.join(ac, "content", "tracks", name, "extension", file)
    if not os.path.exists(path):
        return None
    from PIL import Image
    with Image.open(path) as image:
        small = image.resize((image.width // 2, image.height // 2), Image.BOX)
    out = io.BytesIO()
    small.save(out, "PNG")
    return out.getvalue()


def texture_bytes(ac, name, i, revision, version="", side=None):
    """Texture i as in the file: (its name, the image file's bytes: .dds, .png or .jpg). A draft model's is made now, at most side
    pixels when given."""
    from app import trackedits
    path, s, _objects = trackedits.context(ac, name, revision)
    tex = s["textures"][i][0]
    if tex in s.get("wall_images", {}):
        return tex, s["wall_images"][tex]
    if tex in s.get("kerb_images", {}):
        return tex, s["kerb_images"][tex]
    if tex in s.get("model_textures", {}):
        from app import trackmodels
        return tex, trackmodels.image(ac, name, s["model_textures"][tex], side)
    if version:
        from app import trackpaint
        return tex, trackpaint.texture(ac, name, i, revision, version)
    return tex, scanned_texture_bytes(path, s, i, revision)


def scanned_texture_bytes(path, s, i, revision):
    """Texture i of the scanned KN5 path, decoding weight masks for the renderer."""
    tex, offset, size = s["textures"][i]
    raw = _read(path, offset, size, revision)
    if tex not in _masks(s["materials"]):
        return raw              # (a BC7 tile image too: the page draws it as BPTC, as AC does)
    from track.textures import browser_weights
    return browser_weights(raw)     # (a saved BC7 mask: the page takes masks as lossless RGBA8 weights)


def _masks(materials):
    """The names of the textures the materials use as weight masks. Pure."""
    return {tex for m in materials for slot, _n, tex in m.maps if slot in ("txMask", "txLayer1_Mask")}


def _linear_images(materials):
    """Image names carrying linear mask weights or tangent-space normals. Pure."""
    return _masks(materials) | {tex for m in materials for slot, _, tex in m.maps if slot == "txNormal"}
