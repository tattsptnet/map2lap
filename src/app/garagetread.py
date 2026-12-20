"""Reproject installed tyre textures onto a different wheel without moving the sidewall."""
from dataclasses import replace
from functools import lru_cache
from io import BytesIO
import math
import threading

import numpy as np
from PIL import Image

from app import garagecoats, garagepaint, garagerims, garagesidewall, racecarassets
from track import kn5


# A tread strip is roughly eight widths long. A full turn retains irregular
# blocks and wear marks without trying to infer a repeat count from the atlas.
WIDTH, HEIGHT = 256, 2048
_decode = threading.Lock()


def _mapping(vertices, faces, pivot, profile):
    """Rasterise the donor's original UVs in cylindrical tread coordinates. Pure."""
    y, z = (vertices[:, 1:3]-pivot[1:]).T
    phase = np.arctan2(z, y)/math.tau
    turns = phase[faces]
    turns += (np.ptp(turns, axis=1, keepdims=True) > .5) & (turns < 0)
    across = (vertices[faces, 0]-profile["start"])/profile["width"]
    xy = np.stack((across*WIDTH, turns*HEIGHT), axis=2)-.5
    uv = vertices[faces, 6:8]
    maps = np.full((HEIGHT, WIDTH, 2), np.nan, dtype=np.float32)
    # Derivatives also rotate the normal map when a donor atlas runs sideways.
    basis = np.zeros_like(maps)
    lo, hi = np.ceil(xy.min(1)).astype(int), np.floor(xy.max(1)).astype(int)
    ab, ac = xy[:,1]-xy[:,0], xy[:,2]-xy[:,0]
    det = ab[:,0]*ac[:,1]-ab[:,1]*ac[:,0]
    for i in np.flatnonzero((abs(det)>1e-8) & (hi >= lo).all(axis=1)):
        x0, y0 = lo[i]
        x1, y1 = hi[i]+1
        dx = np.arange(x0,x1)-xy[i,0,0]
        dy = np.arange(y0,y1)[:,None]-xy[i,0,1]
        b = (dx*ac[i,1]-dy*ac[i,0])/det[i]
        c = (dy*ab[i,0]-dx*ab[i,1])/det[i]
        row, col = np.nonzero((b>=-1e-6) & (c>=-1e-6) & (b+c<=1.000001))
        u, v, w = uv[i]
        at = ((row+y0) % HEIGHT, col+x0)
        maps[at] = u+b[row,col,None]*(v-u)+c[row,col,None]*(w-u)
        basis[at] = ((v-u)*ac[i,1]-(w-u)*ab[i,1])/det[i]
    # Asymmetric shoulders and gaps between UV islands leave some pixels
    # uncovered. Always copy from a valid texel, including inside the strip.
    valid = np.isfinite(maps).all(axis=2)
    rows = np.flatnonzero(valid.any(1))
    if not len(rows):
        raise ValueError("The donor has no readable tread")
    for row in np.flatnonzero(~valid.all(1)):
        source = row if valid[row].any() else rows[np.argmin(abs(rows-row))]
        cols = np.flatnonzero(valid[source])
        x = np.arange(WIDTH)
        right = np.searchsorted(cols, x)
        left = cols[np.maximum(right-1, 0)]
        right = cols[np.minimum(right, len(cols)-1)]
        nearest = np.where(x-left < right-x, left, right)
        maps[row], basis[row] = maps[source,nearest], basis[source,nearest]
    return maps, basis


def _sample(raw, coords, basis, normal):
    """Sample the original wrapping texture, including UVs outside the unit square. Pure."""
    with Image.open(BytesIO(raw)) as image:
        pixels = np.asarray(image.convert("RGBA"))
    h, w = pixels.shape[:2]
    u, v = np.moveaxis(coords, -1, 0)
    sampled = pixels[np.floor(v*h).astype(int) % h, np.floor(u*w).astype(int) % w]
    if normal:
        axis = basis * np.array([w,h],dtype=np.float32)
        axis /= np.maximum(1e-9, np.linalg.norm(axis,axis=2,keepdims=True))
        x, y = np.moveaxis(sampled[:,:,:2].astype(np.float32)-127.5, -1, 0)
        a, b = np.moveaxis(axis,-1,0)
        sampled[:,:,:2] = np.clip(np.stack((x*a+y*b,y*a-x*b),axis=2)+128,0,255)
    return Image.fromarray(sampled)


@lru_cache(maxsize=3)
def _donor(path, revision, overrides):
    """Keep the original rubber meshes and images only, shared by all four corners."""
    model = kn5.read(path, bind_pose=True)
    groups, pivots, nodes = {}, {}, {}
    racecarassets._parts(model["root"], np.diag([-1.,1.,-1.,1.]), groups, pivots, showroom=True, mesh_nodes=nodes)
    rims = garagerims.rim_vertices(model, groups, nodes)
    sizes = garagesidewall.profiles(groups, pivots, model["materials"], rims)
    result = {}
    for (corner, upright, index), parts in groups.items():
        mat = model["materials"][index]
        if upright or corner not in sizes or garagepaint.material_kind(mat) != "tyres":
            continue
        slots = {key: name.casefold() for key, _, name in mat.maps}
        for vertices, faces, _ in parts:
            if id(vertices) in rims:
                continue
            profile = band(vertices, faces, pivots[corner], sizes[corner]["radius"])
            if profile and (corner not in result or result[corner][3]["width"] < profile["width"]):
                result[corner] = vertices, faces[_mask(profile, len(faces))], pivots[corner], profile, slots
    names = {name for *_, slots in result.values() for name in slots.values()}
    images = {name.casefold(): raw for name, _, raw in model["textures"] if name.casefold() in names}
    for file, _ in overrides:
        if file.name.casefold() in names:
            images[file.name.casefold()] = file.read_bytes()
    return result, images


def _mask(profile, count):
    """Expand manifest runs into a triangle mask. Pure."""
    mask = np.zeros(count, dtype=bool)
    runs = profile["runs"]
    for start, length in zip(runs[::2], runs[1::2]):
        mask[start//3:(start+length)//3] = True
    return mask


@lru_cache(maxsize=8)
def _strip(path, revision, overrides, corner):
    """Unwrap a specific wheel, preserving handedness and different front/rear designs."""
    donor, images = _donor(path, revision, overrides)
    if corner not in donor:
        raise ValueError("The donor has no tread on this wheel")
    vertices, faces, pivot, profile, slots = donor[corner]
    coords, basis = _mapping(vertices, faces, pivot, profile)
    result = {}
    for key in ("txDiffuse","txNormal","txBlur","txNormalBlur"):
        raw = images.get(slots.get(key))
        if raw:
            # Blur maps are only used while spinning and need less angular detail.
            step = 8 if "Blur" in key else 1
            result[key] = _sample(raw, coords[::step], basis[::step], "Normal" in key)
    if "txDiffuse" not in result:
        raise ValueError("The donor has no tyre texture")
    return result


def strip(path, corner):
    """Decode one local tyre at a time to bound memory when four wheels load concurrently."""
    if corner not in garagesidewall.CORNERS:
        raise ValueError("Invalid tyre corner")
    files = racecarassets._images(path.parent/"texture")
    overrides = tuple((f, racecarassets._stamp(f)) for f in files.values() if not f.is_symlink())
    with _decode:
        return _strip(path, racecarassets._stamp(path), overrides, corner)


def preview(path, corner):
    """Show the same donor pixels used for the copy, with no sidewall art."""
    out = BytesIO()
    strip(path, corner)["txDiffuse"].convert("RGB").save(out, "PNG", compress_level=1)
    return out.getvalue()


def _material(source, maps, index):
    """Use the recipient's rubber colour on the donor's stationary and spinning tread. Pure."""
    coat = garagecoats.read_coat(source.name)
    name = f"M2LP_Tread_{index}"
    diffuse = maps["txDiffuse"]
    smooth = Image.new("RGB", (4, 4), (128, 128, 255))
    slots = {key: (slot, file) for key, slot, file in source.maps}
    images = []
    for key, slot in (("txDiffuse", 0), ("txNormal", 1), ("txBlur", 3), ("txNormalBlur", 4)):
        image = maps.get(key)
        if image is None:
            image = diffuse.resize((diffuse.width, 1), Image.Resampling.BOX) if key == "txBlur" else smooth
        if coat and key in ("txDiffuse", "txBlur"):
            image = garagecoats.tint(coat, image, tyre=True)
        filename = name+"_"+key+".dds"
        slots[key] = (slots.get(key, (slot,))[0], filename)
        images.append((filename, garagecoats._dds(image.convert("RGBA"))))
    return replace(source, name=name, maps=[(key, *pair) for key, pair in slots.items()]), images


def band(vertices, indices, pivot, radius):
    """Crown faces, width and whole pattern turns, measured in showroom axes. Pure."""
    faces = indices.reshape(-1, 3)
    r = np.linalg.norm(vertices[:, 1:3]-pivot[1:], axis=1)[faces]
    x = vertices[faces, 0]
    # Start on the crown. Follow its indexed triangles round the shoulder until
    # the original UV seam. The bevel can be steeper than 45° on narrow tyres.
    span, drop = np.ptp(x, axis=1), np.ptp(r, axis=1)
    mask = (r.min(axis=1) >= .94*radius) & (span > drop)
    if not mask.any():
        return None
    # On a continuous mesh stop before the upright wall. The outside tenth of
    # the radius covers rounded race shoulders but excludes the bead and hub.
    shoulder = (r.min(axis=1) >= .90*radius) & (span*2 > drop)
    reached = np.zeros(len(vertices), dtype=bool)
    while True:
        reached[faces[mask]] = True
        more = shoulder & ~mask & (reached[faces].sum(axis=1) >= 2)
        if not more.any():
            break
        mask |= more
    across = x[mask]
    width = float(np.ptp(across))
    # A narrow strip alone is a shoulder seam, not a full tread.
    if width < .1*radius:
        return None
    return dict(runs=garagepaint._runs(0, mask), start=float(across.min()), width=width,
                turns=1)


def _wrap(node, vertices, pivot, band, faces, material):
    """Split only the angular seam so triangles there interpolate across one turn. Pure."""
    y, z = (vertices[:, 1:3]-pivot[1:]).T
    phase = np.arctan2(z, y)/math.tau
    turns = phase[faces]
    seam = (np.ptp(turns, axis=1, keepdims=True) > .5) & (turns < 0)
    n = len(vertices)
    ids, indices = np.unique((faces+seam*n).ravel(), return_inverse=True)
    if len(ids) > 65535:
        raise ValueError("Too many vertices in the tyre tread")
    used = ids % n
    v = node.vertices[used].copy()
    v["uv"] = np.column_stack(((vertices[used, 0]-band["start"])/band["width"],
                               (phase[used]+ids//n)*band["turns"]))
    # The new U direction is the axle, expressed in the mesh's local frame.
    axis = np.linalg.lstsq(np.column_stack((vertices[:, :3], np.ones(n))), node.vertices["pos"], rcond=None)[0][0]
    tangent = axis - (v["normal"] @ axis)[:, None]*v["normal"]
    v["tangent"] = tangent / np.maximum(np.linalg.norm(tangent, axis=1, keepdims=True), 1e-8)
    return replace(node, name="M2L_Tread_"+node.name, material=material, vertices=v, indices=indices, children=[])


def apply(groups, nodes, pivots, materials, images, splits, designs, main, rims, labels, material):
    """Replace the rolling triangles while retaining painted sidewalls and the wheel hierarchy."""
    sizes = garagesidewall.profiles(groups, pivots, materials, rims)
    cache, fitted = {}, set()
    for key, group in groups.items():
        corner, upright, index = key
        if corner not in designs or corner not in sizes or upright or garagepaint.material_kind(materials[index]) != "tyres":
            continue
        for i, ((vertices, _, _), node) in enumerate(zip(group, nodes[key], strict=True)):
            if node.cls != 2 or id(vertices) in rims:
                continue
            profile = band(vertices, node.indices, pivots[corner], sizes[corner]["radius"])
            if not profile:
                continue
            faces = node.indices.reshape(-1, 3)
            mask = _mask(profile, len(faces))
            ids = labels[key][i] if key in labels else np.zeros(len(faces), dtype=int)
            layer = int(ids[mask][0])
            source = material(index, layer) if layer else index
            stamp = (source, corner)
            if stamp not in cache:
                cache[stamp] = len(materials)
                mat, textures = _material(materials[source], strip(designs[corner], corner), len(materials))
                materials.append(mat)
                images.extend(textures)
            tread = _wrap(node, vertices, pivots[corner], profile, faces[mask], cache[stamp])
            rest = garagepaint.split(replace(node, indices=faces[~mask].ravel()), ids[~mask], material)
            if not rest:
                tread.name, tread.children = node.name, node.children
            splits[id(node)] = [*rest, tread]
            fitted.add(corner)
    if main and fitted != set(designs):
        raise ValueError("No matching tyre tread")
