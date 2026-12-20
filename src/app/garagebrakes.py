"""Complete brake sets. Rotors follow the rotating wheel, calipers stay on the upright."""
import configparser
from dataclasses import dataclass, replace
import functools
import math
import re

import numpy as np

from app import garageassemblies, garagecoats, garagepaint, garagephysics, garagerims, racecarassets
from track import kn5

CORNERS = ("LF", "RF", "LR", "RR")
KINDS = ("calipers", "discs")
THERMAL = ("TEMPS_FRONT", "TEMPS_REAR")


def validate(value):
    """Check selected source and colours. Physical values always come from local files. Pure."""
    if not isinstance(value, dict) or set(value)-{"source", *KINDS}:
        raise ValueError("Invalid brake set")
    result = {}
    if "source" in value:
        if not isinstance(value["source"], str) or not value["source"]:
            raise ValueError("Invalid brake source")
        result["source"] = value["source"]
    for kind in KINDS:
        colors = value.get(kind, {})
        if not isinstance(colors, dict) or any(c not in CORNERS or not isinstance(colour, str)
                or not re.fullmatch("#[0-9a-fA-F]{6}", colour) for c, colour in colors.items()):
            raise ValueError("Invalid brake colour")
        if colors:
            result[kind] = colors
    if not result:
        raise ValueError("Choose a brake set or colour")
    return result


def _physics(data):
    """Read the service brake values, including cars with a bare VERSION before [DATA]. Pure."""
    b = garagephysics.ini({"brakes.ini": b"[PREAMBLE]\n"+data["brakes.ini"]}, "brakes")
    torque, share = (garagephysics._number(b["DATA"][key]) for key in ("MAX_TORQUE", "FRONT_SHARE"))
    if torque <= 0 or not 0 <= share <= 1:
        raise ValueError("Invalid brake torque or balance")
    # External LUT filenames belong to the source car. Only transfer self-contained pairs.
    thermal = all(b.get(section, "PERF_CURVE", fallback="").startswith("(|") for section in THERMAL)
    return b, dict(torque=torque, frontShare=share, thermal=thermal)


def apply_physics(data, donor):
    """Transfer the donor service brake system into the copy. Keep the receiver's handbrake and glow links."""
    _physics(data)
    config, spec = _physics(donor)
    for key in ("MAX_TORQUE", "FRONT_SHARE"):
        garagephysics._set(data, "brakes", "DATA", key, config["DATA"][key])
    if spec["thermal"]:
        raw = data["brakes.ini"].decode("latin1")
        for section in THERMAL:
            raw = re.sub(rf"(?ims)^\[{section}\].*?(?=^\[|\Z)", "", raw)
            raw = raw.rstrip()+"\n\n["+section+"]\n"
            for key, value in config[section].items():
                raw += key.upper()+"="+value+"\n"
        data["brakes.ini"] = raw.encode("latin1")


def kind(key, group, material):
    """Identify only dedicated brake draws, never a shared suspension or rim batch. Pure."""
    corner, upright, _ = key
    if not corner or garagepaint.material_kind(material):
        return None
    if upright:
        # A caliper parent can also contain the hub, axle and damper, each on a mechanics atlas.
        if re.search(r"mechanic|undercarriage", material.name, re.I):
            return None
        pattern = r"CAL+IP|PINZ[AE]|BREMBO|BRAKE_?PAD|(?:^|_)BRAKES?$|(?:^|_)CLAW$"
        if re.search(pattern, material.name, re.I) or all(re.search(pattern, path[-1], re.I)
                                                       for _, _, path in group):
            return "calipers"
    elif material.shader.casefold() == "ksbrakedisc" or all(
            re.search(r"(?:^|_)(?:BRAKE_?)?DIS[CK](?:_|$)", "_".join(path[1:]), re.I)
            and not any(name.startswith("RIM_") for name in path) for _, _, path in group):
        return "discs"


def _caliper(points, pivot):
    """Test one connected island against the wheel axis in the side plane. Pure."""
    low, high = points.min(0), points.max(0)
    centre = (low[1:]+high[1:])/2-pivot[1:]
    radius = np.linalg.norm(points[:,1:]-pivot[1:], axis=1).max()
    # A caliper grips one edge. Even long opposed pistons leave its centre well
    # outside the inner third. Reject concentric hubs and arms longer than their reach.
    return np.linalg.norm(centre) > radius/3 and high[0]-low[0] < 2*radius


def _calipers(islands, pivot):
    """Reject mixed assemblies after removing the concentric hub islands. Pure."""
    selected = [_caliper(points, pivot) for points in islands]
    if any(selected):
        # A caliper straddles the disc. A casting deeper than its radial reach
        # can include an inboard suspension arm welded to the caliper.
        points = np.vstack([v for v, keep in zip(islands, selected) if keep])
        if np.ptp(points[:, 0]) > np.linalg.norm(points[:, 1:] - pivot[1:], axis=1).max():
            return [False]*len(selected)
    return selected


def piece_flags(role, vertices, indices, pieces, pivot):
    """Identify the islands already owned by the brake editor. Pure."""
    if role != "calipers":
        return [True]*len(pieces)
    starts = np.cumsum([count//3 for count, _, _ in pieces])
    return _calipers([vertices[f.ravel(), :3] for f in np.split(indices, starts[:-1])], pivot)


def draws(part, vertices, indices, pivot, hints):
    """Split consecutive brake and hub islands without shifting the original inspector IDs. Pure."""
    part = part.copy()
    role = part.pop("brake")
    flags = piece_flags(role, vertices, indices, part["pieces"], pivot)
    start = first = 0
    pieces = []
    for (count, label, evidence), brake in zip(part["pieces"], flags, strict=True):
        end = start+count//3
        if pieces and brake != previous:
            yield _draw(part, vertices, indices[first:start], pieces, role if previous else None)
            pieces, first = [], start
        previous = brake
        if hints and brake:
            label, evidence = "brakes", "name"
        elif hints and label == "brakes":
            label, evidence = "suspension", "name"
        pieces.append([count, label, evidence])
        start = end
    if pieces:
        yield _draw(part, vertices, indices[first:], pieces, role if previous else None)


def _draw(part, vertices, faces, pieces, role):
    """Reindex each draw locally so a hidden hub cannot affect bounds. Pure."""
    desc = dict(part, pieces=pieces, indices=faces.size)
    if role:
        desc["brake"] = role
    if faces.size == part["indices"]:
        return desc, vertices, faces
    used, remapped = np.unique(faces.ravel(), return_inverse=True)
    desc["vertices"] = len(used)
    return desc, vertices[used], remapped.reshape(-1,3)


def _separate(node, vertices, faces, pivot):
    """Keep the original hub under its existing parent, even on a shared caliper material. Pure."""
    order, starts = garageassemblies.connected(vertices, faces)
    labels = np.zeros(len(faces), dtype=np.int32)
    islands = np.split(order, starts[1:])
    flags = _calipers([vertices[faces[ids].ravel()] for ids in islands], pivot)
    for ids, selected in zip(islands, flags, strict=True):
        labels[ids] = selected
    if not labels.any():
        return None, None
    if labels.all():
        return node, None
    hub, caliper = garagepaint.split(node, labels, lambda index, _: index)
    return caliper, hub


def _frames(node, matrix):
    """Yield the rigid parent frame of each mesh in showroom coordinates. Pure."""
    if node.cls == 1:
        matrix = np.asarray(node.matrix).reshape(4,4) @ matrix
    else:
        yield id(node), matrix
    for child in node.children:
        yield from _frames(child, matrix)


@dataclass
class Part:
    node: kn5.Node
    frame: np.ndarray
    points: np.ndarray
    material: kn5.Material
    original: int
    hub: kn5.Node | None

    @property
    def solid(self):
        return not (self.material.blend or self.material.alpha_tested)


def _parts(model, batches=None):
    """Separate rigid brake groups by wheel using the same classification as the live view. Pure."""
    basis = np.diag([-1., 1., -1., 1.])
    if batches is None:
        groups, pivots, nodes = {}, {}, {}
        racecarassets._parts(model["root"], basis, groups, pivots, showroom=True, mesh_nodes=nodes)
    else:
        groups, pivots, nodes = batches
    frames = dict(_frames(model["root"], basis))
    parts = {}
    for key, group in groups.items():
        corner = key[0]
        material = model["materials"][key[2]]
        if corner not in pivots:
            continue
        role = kind(key, group, material)
        if not role:
            continue
        for (v, faces, _), node in zip(group, nodes[key], strict=True):
            if node.cls != 2 or node.children:
                continue
            identity = id(node)
            frame = frames[identity]
            hub = None
            if role == "calipers":
                node, hub = _separate(node, v[:, :3], faces, pivots[corner])
                if node is None:
                    continue
            points = node.vertices["pos"] @ frame[:3,:3] + frame[3,:3]
            parts.setdefault((corner, role), []).append(Part(node, frame, points, material, identity, hub))
    return parts, pivots


def _seat(parts, pivots, corner):
    """Measure rotor axis, size, outer caliper reach and clock position. Pure."""
    def points(role):
        return np.vstack([p.points for p in parts.get((corner, role), ()) if p.solid])
    disc, caliper = points("discs"), points("calipers")
    axis = pivots[corner].copy()
    axis[0] = (disc[:,0].min()+disc[:,0].max())/2
    radius = np.linalg.norm(disc[:,1:]-axis[1:], axis=1).max()
    reach = np.linalg.norm(caliper[:,1:]-axis[1:], axis=1).max()
    centre = (caliper[:,1:].min(0)+caliper[:,1:].max(0))/2-axis[1:]
    width = np.abs(caliper[:,0]-axis[0]).max()
    if not min(radius, reach, width) > 0:
        raise ValueError("No measurable brake assembly")
    return axis, radius, reach, width, math.atan2(centre[1], centre[0])


def _mapping(source, target):
    """Align the set as a unit, bounded by the receiving disc and caliper envelope. Pure."""
    origin, radius, reach, width, clock = source
    axis, r, outer, half, angle = target
    c, s = math.cos(angle-clock), math.sin(angle-clock)
    scale = min(r/radius, outer/reach)
    matrix = np.eye(4)
    matrix[0,0] = min(scale, half/width)
    matrix[1:3,1:3] = np.array([[c,s],[-s,c]])*scale
    matrix[3,:3] = axis-origin @ matrix[:3,:3]
    return matrix


@functools.lru_cache(maxsize=512)
def mounts(path, revision):
    """Cache only the corner catalogue, keyed by KN5 revision."""
    parts, pivots = _parts(kn5.read(path, bind_pose=True))
    result = {k:[c for c in CORNERS if any(p.solid for p in parts.get((c,k),()))] for k in KINDS}
    try:
        for c in CORNERS:
            _seat(parts, pivots, c)
        result["complete"] = True
    except (ValueError, KeyError):
        result["complete"] = False
    return result


def describe(path, data):
    """List visible surfaces even when a mod has no usable brake physics."""
    result = mounts(path, racecarassets._stamp(path))
    try:
        return result | _physics(data)[1]
    except (KeyError, ValueError, configparser.Error):
        return result


def donor(path):
    """Retain the donor's brake meshes and only their referenced textures."""
    model = kn5.read(path, bind_pose=True)
    parts, pivots = _parts(model)
    names = {name.casefold() for group in parts.values() for part in group for _,_,name in part.material.maps}
    return parts, pivots, garagerims.source_images(path, model, names)


def _fitted(targets, pivots, source, main):
    """Yield replacement meshes in showroom coordinates and the original nodes they replace. Pure."""
    parts, hubs, _ = source
    for corner in CORNERS:
        try:
            mapping = _mapping(_seat(parts, hubs, corner), _seat(targets, pivots, corner))
        except (ValueError, KeyError):
            if main:
                raise ValueError("A full set needs separate discs and calipers on all four wheels") from None
            continue
        for role in KINDS:
            old = sorted(targets[corner,role], key=lambda part: not part.solid)
            inserts = sorted(parts[corner,role], key=lambda part: not part.solid)
            yield corner, role, old, inserts, mapping


def preview(path, source, describe_material):
    """Stream just the donor set at its fitted size, with original donor texture URLs."""
    targets, pivots = _parts(kn5.read(path, bind_pose=True))
    manifest, buffers = [], []
    for c, role, _, parts, transform in _fitted(targets, pivots, donor(source), True):
        for part in parts:
            node = garagerims._mesh(part.node, part.frame @ transform, 0, part.node.name)
            vertices = np.column_stack([node.vertices[k] for k in ("pos","normal","uv")])
            key = "wheel" if role == "discs" else "upright"
            manifest.append(dict(brake=role, vertices=len(vertices), indices=node.indices.size,
                                 finish=describe_material(source, part.material),
                                 **{key:dict(corner=c, pivot=pivots[c].tolist())}))
            buffers.extend([vertices.astype("<f4").tobytes(), node.indices.astype("<u4").tobytes()])
    return racecarassets.pack_batches(manifest, buffers)


def install(model, batches, design, source, splits, images, read, main):
    """Install a kit or just recolour stock brakes under the existing AC animation and glow names."""
    targets, pivots = _parts(model, batches)
    table = model["materials"]
    imported = garagerims.import_material(table, images, "M2LB", garagecoats.detail_material)
    cache = {}

    def hubs(part, corner):
        if part.hub is None:
            return []
        if part.original not in splits:
            return [part.hub]
        # A painted hub can already have several materials. Keep those
        # islands and strip only the caliper from the unpainted remainder.
        keep = []
        for node in splits[part.original]:
            points = node.vertices["pos"] @ part.frame[:3,:3] + part.frame[3,:3]
            caliper, hub = _separate(node, points, node.indices.reshape(-1,3), pivots[corner])
            if caliper is None:
                keep.append(node)
            elif hub:
                keep.append(hub)
        return keep

    def material(part, c, role):
        colour = design.get(role, {}).get(c) if part.solid else None
        coat = dict(color=colour.upper()) if colour else None
        if source:
            return imported(part.material, source[2], coat)
        if not coat:
            return part.node.material
        key = part.node.material, colour
        if key not in cache:
            finish, extra = garagecoats.detail_material(part.material, len(table), coat, read)
            cache[key] = len(table)
            table.append(finish)
            images.extend(extra)
        return cache[key]

    if source:
        for c, role, old, inserts, transform in _fitted(targets, pivots, source, main):
            for part in old:
                splits[part.original] = hubs(part, c)
            frame = transform @ np.linalg.inv(old[0].frame)
            for i, part in enumerate(inserts):
                name = old[0].node.name if not i else f"M2LB_{role}_{c}_{i}"
                node = garagerims._mesh(part.node, part.frame @ frame, material(part,c,role), name)
                splits[old[0].original].append(node)
    else:
        for role in KINDS:
            for c in design.get(role, {}):
                group = targets.get((c,role), [])
                if main and not any(p.solid for p in group):
                    raise ValueError("No separate brake surface on this wheel")
                for part in group:
                    if part.solid:
                        painted = replace(part.node, material=material(part,c,role))
                        splits[part.original] = [*hubs(part, c), painted]
