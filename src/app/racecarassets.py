"""Spectator cars from the local AC installation. Geometry is shared by every skin."""
import configparser
import functools
import io
import json
from pathlib import Path
import re
import struct
import threading
from urllib.parse import parse_qs, quote, unquote, urlencode, urlsplit

import numpy as np
from PIL import Image

from track import kn5

PREFIX = "/api/multiplayer/car/"
IMAGE_SUFFIXES = {".dds", ".png", ".jpg", ".jpeg", ".tga", ".bmp"}
LOD_B = re.compile(r"(?:lod.?b|grb|_b|lod_?0*1)\.kn5$", re.I)
OTHER_LOD = re.compile(r"(?:lod.?[b-d]|gr[b-d]|_[b-d]|lod_?0*[1-3])\.kn5$", re.I)
HUB = re.compile(r"(WHEEL|DISC|SUSP)_(LF|RF|LR|RR)\d*$")
GEOMETRY_VERSION = "wheels-1-"
# Several full-size DDS decodes at once compete with the track for memory during grid preload.
_decode_slots = threading.BoundedSemaphore(2)


def _child(folder, name):
    """One named entry immediately below folder, including on Windows."""
    if not name or name in (".", "..") or re.search(r'[\x00-\x1f/\\:*?"<>|]', name) or name.endswith((".", " ")):
        raise ValueError("Invalid car asset name")
    path = folder / name
    if path.resolve().parent != folder.resolve():
        raise ValueError("Car asset outside its directory")
    return path


def _stamp(path):
    stat = path.stat()
    return f"1-{stat.st_mtime_ns:x}-{stat.st_size:x}"


def _lods(folder):
    """The main texture donor and B model named by lods.ini or the installed AC filename conventions."""
    ini = folder / "data/lods.ini"
    files = {f.name.casefold(): f for f in folder.iterdir() if f.suffix.lower() == ".kn5"}
    if ini.is_file():
        cfg = configparser.ConfigParser(interpolation=None, strict=False, inline_comment_prefixes=(";",))
        cfg.read(ini, encoding="utf-8-sig")
        return tuple(_child(folder, files[cfg[s]["FILE"].strip().casefold()].name) for s in ("LOD_0", "LOD_1"))
    named = files.get(folder.name.casefold() + ".kn5")
    medium = [f for f in files.values() if f != named and LOD_B.search(f.name)]
    main = [named] if named else [f for f in files.values() if f.name.lower() != "collider.kn5" and not OTHER_LOD.search(f.name)]
    if len(medium) != 1 or not main:
        raise FileNotFoundError("No identifiable LOD B")
    # Some cars also ship small auxiliary KN5s. The main model carries the shared textures.
    return _child(folder, max(main, key=lambda f: f.stat().st_size).name), _child(folder, medium[0].name)


@functools.lru_cache(maxsize=64)
def _header(path, revision):
    """Embedded image offsets and materials. The high-detail mesh stays on disk."""
    with path.open("rb") as stream:
        r = kn5.FileReader(stream)
        if stream.read(6) != b"sc6969":
            raise ValueError("Unreadable car model")
        if r.take("<i") > 5:
            r.skip(4)
        images = {}
        for _ in range(r.take("<i")):
            r.take("<i")
            name, size = r.string(), r.take("<i")
            images[name.casefold()] = (stream.tell(), size)
            r.skip(size)
        return images, kn5._materials(r)


def _parts(node, parent, groups, pivots, corner=None, upright=False, *, showroom=False, path=(), mesh_nodes=None):
    """Collect exterior meshes by material and moving assembly in preview coordinates."""
    name = node.name.upper()
    # KN5 can start with the blurred rim active. The spectator animates the sharp rim itself.
    sharp_rim = corner and name == f"RIM_{corner}"
    hidden = ("COCKPIT_LR", "STEER_LR") if showroom else ("COCKPIT_HR", "STEER_HR")
    if (not node.active and not sharp_rim) or "BLUR" in name or name in hidden or name.startswith("LIGHT_BEAM"):
        return
    if node.cls == 1:
        parent = np.asarray(node.matrix).reshape(4, 4) @ parent
        hub = HUB.fullmatch(name)
        if hub and (corner is None or hub[1] == "SUSP" or upright and hub[1] == "WHEEL"):
            kind, corner = hub.groups()
            upright = kind == "SUSP"
            # Some LODs append an empty WHEEL_LF1 at the car origin after the real hub.
            if kind == "WHEEL" and node.children:
                pivots[corner] = parent[3, :3].copy()
    elif node.visible and node.renderable and len(node.indices):
        linear = parent[:3, :3]
        pos = node.vertices["pos"] @ linear + parent[3, :3]
        normal = node.vertices["normal"] @ np.linalg.pinv(linear).T
        normal /= np.maximum(np.linalg.norm(normal, axis=1, keepdims=True), 1e-12)
        indices = node.indices.reshape(-1, 3)
        if np.linalg.det(linear) < 0:
            indices = indices[:, ::-1]
        groups.setdefault((corner, upright, node.material), []).append(
            (np.column_stack((pos, normal, node.vertices["uv"])), indices, path + (name,)))
        if mesh_nodes is not None:
            mesh_nodes.setdefault((corner, upright, node.material), []).append(node)
    for child in node.children:
        _parts(child, parent, groups, pivots, corner, upright, showroom=showroom,
               path=path + (name,) if showroom else (), mesh_nodes=mesh_nodes)


@functools.lru_cache(maxsize=24)
def _geometry(path, revision):
    """Indexed interleaved B-model batches with the tyre plane at local y=0."""
    return geometry(path, showroom=False)


def geometry(path, *, showroom, hints=True, sizes=None):
    """Read a local KN5 into preview batches. Keep the model origin for fitted Garage parts."""
    model = kn5.read(path, bind_pose=True)
    groups, pivots, nodes = {}, {}, {}
    _parts(model["root"], np.diag([-1., 1., -1., 1.]), groups, pivots, showroom=showroom,
           mesh_nodes=nodes if showroom else None)
    if not groups:
        raise ValueError("Empty car exterior")
    if showroom:
        from app import garageassemblies, garagebrakes, garagecoats, garagepaint, garagerims, garagesidewall, garagesize, garagetread
        rims = garagerims.rim_vertices(model, groups, nodes)
        layout = garageassemblies.analyse(groups, model["materials"], hints=hints)
        paint = garagepaint.regions(groups, layout, model["materials"], rims, nodes)
        details = garagepaint.details(groups, layout, model["materials"], paint, pivots)
        sidewalls = garagesidewall.profiles(groups, pivots, model["materials"], rims)
        seats = garagesize.profiles(groups, pivots, model["materials"], rims, sidewalls) if sizes else {}
        textures = {name.casefold(): raw for name, _, raw in model["textures"]}
        starts, cursor = {}, 0
        for key, entries in paint.items():
            starts[key] = cursor
            cursor += len(entries)
    ground = 0. if showroom else min(v[:, 1].min() for group in groups.values() for v, _, _ in group)
    wheels = {}
    for corner, pivot in pivots.items():
        # The outer tyre sets the rolling radius about the hub's lateral axle.
        radius = max((np.hypot(v[:, 1] - pivot[1], v[:, 2] - pivot[2]).max()
                      for (side, upright, _), group in groups.items() if side == corner and not upright
                      for v, _, _ in group), default=0.)
        if radius > 0:
            wheels[corner] = dict(corner=corner, pivot=(pivot - [0., ground, 0.]).tolist(), radius=float(radius))
            if showroom and corner in sidewalls:
                wheels[corner]["sidewall"] = sidewalls[corner]
                if corner in seats and corner[1] in sizes:
                    wheels[corner]["size"] = seats[corner] | sizes[corner[1]]
    description, body = [], []
    for (corner, upright, material), group in groups.items():
        vertices = np.concatenate([v for v, _, _ in group]).astype("<f4")
        vertices[:, 1] -= ground
        if showroom:
            indices, pieces = layout[corner, upright, material]
        else:
            offsets = np.cumsum([0] + [len(v) for v, _, _ in group[:-1]])
            indices = np.concatenate([ix.astype("<u4") + int(off) for (_, ix, _), off in zip(group, offsets)])
        part = dict(material=material, vertices=len(vertices), indices=indices.size)
        if showroom:
            part["pieces"] = pieces
            detail_start, remaining = details.get((corner,upright,material), (0, ()))
            if hints:
                for piece, zone, *_ in remaining:
                    if zone == "suspension":
                        pieces[piece][1:] = ["suspension","shape"]
            if corner in wheels:
                brake = garagebrakes.kind((corner, upright, material), group, model["materials"][material])
                if brake:
                    part["brake"] = brake
            if zones := paint.get((corner, upright, material)):
                # The inspector and paint layout must spread the same rigid links,
                # including unnamed meshes identified by their suspension atlas.
                if hints:
                    for piece, zone, *_ in zones:
                        if zone == "suspension":
                            pieces[piece][1:] = ["suspension", "name"]
                if solid := garagecoats.solid_panels(model["materials"][material], textures, vertices, indices, zones):
                    part["solidPanels"] = solid
                part["paint"] = zones
                part["paintStart"] = starts[corner, upright, material]
        if corner in wheels and (showroom or not upright or corner.endswith("F")):
            part["upright" if upright else "wheel"] = wheels[corner]
        if "brake" in part:
            draws = garagebrakes.draws(part, vertices, indices, pivots[corner], hints)
        elif showroom and "wheel" in part:
            draws = garagerims.draws(part, vertices, indices, group, rims)
        else:
            draws = [(part, vertices, indices)]
        first = offset = cursor = 0
        for desc, v, f in draws:
            if showroom and remaining:
                # A shared hub/rotor or rim/tyre draw can be split after indexing.
                end = first + len(desc["pieces"])
                rows = []
                while cursor < len(remaining) and remaining[cursor][0] < end:
                    piece, zone, (start, count), *labels = remaining[cursor]
                    rows.append([piece-first, zone, [start-offset,count], *labels])
                    cursor += 1
                if rows:
                    desc.update(details=rows, detailStart=detail_start+cursor-len(rows))
                first, offset = end, offset+f.size
            if (showroom and "wheel" in desc and not desc.get("rim") and corner in sidewalls
                    and garagepaint.material_kind(model["materials"][material]) == "tyres"):
                if band := garagetread.band(v, f, pivots[corner], sidewalls[corner]["radius"]):
                    desc["tread"] = band
            description.append(desc)
            body.extend([v.tobytes(), f.astype("<u4").tobytes()])
    return pack_batches(description, body)


def pack_batches(description, body):
    """Length-prefixed manifest followed by aligned vertex and index arrays. Pure."""
    header = json.dumps(description, separators=(",", ":")).encode()
    header += b" " * (-len(header) % 4)
    return b"".join([struct.pack("<I", len(header)), header, *body])


def _images(folder):
    """Image files by AC's case-insensitive texture name."""
    if not folder.is_dir():
        return {}
    return {f.name.casefold(): f for f in folder.iterdir() if f.suffix.lower() in IMAGE_SUFFIXES
            and f.is_file()}


def _url(model, path, **params):
    """A local model resource URL. Pure."""
    return PREFIX + quote(model, safe="") + "/" + path + "?" + urlencode(params)


def manifest(ac, model, skin):
    """Shared geometry and diffuse maps for this installed model wearing the grid slot's skin."""
    root = _child(Path(ac, "content/cars"), model)
    main, medium = _lods(root)
    base_rev, lod_rev = _stamp(main), _stamp(medium)
    embedded, _ = _header(main, base_rev)
    local, materials = _header(medium, lod_rev)
    skins = root / "skins"
    if not skin and skins.is_dir():
        skin = next(iter(sorted(f.name for f in skins.iterdir() if f.is_dir())), "")
    override = _images(_child(skins, skin)) if skin else {}
    common = _images(root / "texture")
    descriptors = []
    for mat in materials:
        tex = next((name.casefold() for slot, _, name in mat.maps if slot == "txDiffuse"), "")
        alpha = bool(mat.blend or mat.alpha_tested)
        url = None
        if tex in override or tex in common:
            own = tex in override
            file = (override if own else common)[tex]
            url = _url(model, "image", source="skin" if own else "common", skin=skin if own else "",
                       file=file.name, alpha=int(alpha), r=_stamp(file))
        elif tex in local or tex in embedded:
            url = _url(model, "image", source="medium" if tex in local else "main", file=tex, alpha=int(alpha),
                       r=lod_rev if tex in local else base_rev)
        cutoff = next((a for k, a, *_ in mat.props if k == "ksAlphaRef"), .5) if mat.alpha_tested else 0
        descriptors.append(dict(map=url, blend=bool(mat.blend), cutoff=cutoff))
    return dict(geometry=_url(model, "geometry", r=GEOMETRY_VERSION + lod_rev), materials=descriptors)


@functools.lru_cache(maxsize=192)
def _image(path, revision, offset, size, alpha):
    """Bounded preview texture; opaque AC paint can store unrelated shader masks in its alpha."""
    with _decode_slots, path.open("rb") as src:
        src.seek(offset)
        with Image.open(io.BytesIO(src.read(size))) as original:
            image = original.convert("RGBA" if alpha else "RGB")
        # At ordinary follow distance a car occupies at most about 1024 screen pixels across.
        image.thumbnail((1024, 1024), Image.Resampling.LANCZOS)
        out = io.BytesIO()
        image.save(out, "WEBP", quality=90, method=2)
        return out.getvalue()


def serve(ac, url):
    """Read a local spectator asset. Versioned resource URLs are safe to reuse between races."""
    parsed = urlsplit(url)
    model, action = map(unquote, parsed.path.removeprefix(PREFIX).split("/", 1))
    params = {k: v[0] for k, v in parse_qs(parsed.query).items()}
    root = _child(Path(ac, "content/cars"), model)
    if action == "appearance":
        return manifest(ac, model, params.get("skin", "")), "application/json"
    main, medium = _lods(root)
    if action == "geometry" and GEOMETRY_VERSION + _stamp(medium) == params["r"]:
        return _geometry(medium, params["r"]), "application/octet-stream"
    if action != "image":
        raise FileNotFoundError(action)
    name, source = params["file"], params["source"]
    if source in ("skin", "common"):
        folder = _child(root / "skins", params["skin"]) if source == "skin" else root / "texture"
        path = _child(folder, name)
        if path.suffix.lower() not in IMAGE_SUFFIXES:
            raise ValueError("Unknown image format")
        offset, size = 0, path.stat().st_size
    elif source in ("main", "medium"):
        path = main if source == "main" else medium
        images, _ = _header(path, _stamp(path))
        offset, size = images[name.casefold()]
    else:
        raise ValueError("Unknown image source")
    revision = _stamp(path)
    if revision != params["r"]:
        raise FileNotFoundError("Car image changed")
    return _image(path, revision, offset, size, params["alpha"] == "1"), "image/webp"
