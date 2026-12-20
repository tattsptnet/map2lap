"""Fit rigid wheel inserts to the two lips of each original rim, in car coordinates."""
from dataclasses import dataclass, field, replace
import hashlib
from pathlib import Path
import re

import numpy as np

from app import garageassemblies, garagecoats, garagepaint, racecarassets
from track import kn5


@dataclass
class Mount:
    parent: kn5.Node
    frame: np.ndarray
    pivot: np.ndarray
    meshes: list = field(default_factory=list)
    separate: list = field(default_factory=list)
    tyre_width: float = 0.
    hardware: list = field(default_factory=list)

    def seat(self):
        """Radius and axial limits where the stock rim meets the rubber. Pure."""
        points = np.vstack([mesh.vertices["pos"] @ frame[:3, :3] + frame[3, :3]
                            for mesh, frame in self.meshes])
        radial = np.linalg.norm((points-self.pivot)[:, 1:], axis=1)
        radius = radial.max()
        # The outer band includes both flanges despite a bevel on the visible lip.
        # Exclude protruding centre locks and spokes. A flat disc has no measurable barrel.
        edge = points[radial >= .9*radius, 0]
        # A stepped rear flange may be smaller than the outer lip. Include its wall
        # when only the front lip falls inside the outer band. Below half the tyre
        # width even that wall is missing, e.g. a face with the barrel on a brake mesh.
        if np.ptp(edge) < .7*max(self.tyre_width, np.ptp(points[:, 0])):
            edge = points[radial >= .7*radius, 0]
        if radius <= 0 or np.ptp(edge) < max(.1*radius, .5*self.tyre_width):
            raise ValueError("No measurable rim barrel")
        return radius, np.ptp(edge), (edge.max()+edge.min())/2


def _shape(mesh, frame, pivot):
    """Axial location, radial distance and side projection relative to the hub. Pure."""
    p = mesh.vertices["pos"] @ frame[:3, :3] + frame[3, :3] - pivot
    return p[:, 0], np.linalg.norm(p[:, 1:], axis=1), p[:, 1:]


def _barrel(shape, lip, tread):
    """A concentric sleeve that reaches the tyre bead and spans the wheel. Pure."""
    if tread is None or not lip:
        return False
    x, radius, yz = shape
    tyre_x, tyre_r, _ = tread
    width = np.ptp(tyre_x)
    # A flat rotor cannot span half the tread. The rear lip is often stepped
    # down by a few percent. Keep the tread, hub and solid discs out of the ring.
    if not (.5*width <= np.ptp(x) <= 1.25*width and .90*lip <= radius.max() <= 1.08*lip
            and radius.min() >= .65*lip and radius.max() < tyre_r.max()
            and min(abs(x.min()-tyre_x.min()), abs(x.max()-tyre_x.max())) <= .15*width):
        return False
    # No missing quadrant, allowing a coarsely tessellated circle. A caliper or
    # a group of isolated details cannot meet both the axial and angular tests.
    angles = np.sort(np.arctan2(yz[:, 0], yz[:, 1]))
    return np.diff(angles, append=angles[0]+2*np.pi).max() < np.pi/2


def _hardware(shape, lip):
    """Small local fittings on the outer ring can share the brake texture. Pure."""
    x, radius, yz = shape
    # Valves and balance weights occupy a short arc near the lip. A rotor
    # surrounds the hub, even when it is narrower than one of these fittings.
    return (lip > 0 and radius.min() > .6*lip and radius.max() < 1.08*lip
            and np.ptp(x) < .25*lip and np.linalg.norm(np.ptp(yz, axis=0)) < .4*lip)


def _classify(mount, outside, materials):
    """Use the independent tread and rim face to resolve ambiguous material labels. Pure."""
    shapes = [(parent, mesh, frame, _shape(mesh, frame, mount.pivot)) for parent, mesh, frame in outside]
    tread = max((shape for _, mesh, _, shape in shapes if materials[mesh.material].shader == "ksTyres"),
                key=lambda shape: shape[1].max(), default=None)
    if tread is not None:
        mount.tyre_width = np.ptp(tread[0])
    known, ambiguous = [], []
    for mesh, frame in mount.meshes:
        mat = materials[mesh.material]
        shape = _shape(mesh, frame, mount.pivot)
        if mesh.cls != 2 or re.search(r"caliper|suspension", mat.name, re.I):
            raise ValueError("Rim shares its group with another part")
        if mat.shader == "ksTyres" or re.search(r"tyre|tire|rubber|brake|disc", mat.name, re.I):
            ambiguous.append((mat, shape))
        else:
            known.append(shape[1].max())
    # On a wire wheel the complete rim rotates continuously, with only
    # the spokes and spinner under the speed-dependent parent.
    known.extend(shape[1].max() for _, mesh, _, shape in shapes
                 if garagepaint.material_kind(materials[mesh.material]) == "rims")
    lip = max(known, default=0.)
    for mat, shape in ambiguous:
        if _barrel(shape, lip, tread):
            continue
        if mat.shader != "ksTyres" and re.search(r"brake|disc", mat.name, re.I) and _hardware(shape, lip):
            continue
        raise ValueError("Rim shares its group with another part")
    for parent, mesh, frame, shape in shapes:
        if shape is tread:
            continue
        if garagepaint.material_kind(materials[mesh.material]) == "rims" or _barrel(shape, lip, tread):
            mount.meshes.append((mesh, frame))
            mount.separate.append((parent, mesh))


def _mounts(model):
    """Find both rim states and the meshes that rotate continuously beside them. Pure."""
    mounts, outside, discs, hardware = {}, {}, {}, {}

    def visit(node, frame, wheel=None, mount=None, parent=None, hub=None):
        name = node.name.upper()
        if node.cls == 1:
            frame = np.asarray(node.matrix).reshape(4, 4) @ frame
            if name in ("WHEEL_LF", "WHEEL_RF", "WHEEL_LR", "WHEEL_RR"):
                wheel = name[-2:], frame[3, :3]
            if match := racecarassets.HUB.fullmatch(name):
                hub = match.groups()
            if wheel and name in ("RIM_"+wheel[0], "RIM_BLUR_"+wheel[0]):
                mount = Mount(node, frame, wheel[1])
                mounts[wheel[0], "BLUR" in name] = mount
        elif hub and node.visible and node.renderable and len(node.indices):
            if mount:
                mount.meshes.append((node, frame))
            elif node.cls == 2 and node.active and not node.children and "BLUR" not in name:
                if wheel:
                    outside.setdefault(wheel[0], []).append((parent, node, frame))
                # DISC can be a sibling of WHEEL and may use a blended rotor texture.
                kind, corner = hub
                shader = model["materials"][node.material].shader.lower()
                if kind=="DISC" or shader=="ksbrakedisc" or re.search(r"(^|_)DIS[CK](_|$)",name):
                    discs.setdefault(corner, []).append((node, frame))
                elif shader!="kstyres":
                    hardware.setdefault(corner, []).append((node, frame))
        for child in node.children:
            visit(child, frame, wheel, mount, node, hub)

    visit(model["root"], np.eye(4))
    mounts = {key: mount for key, mount in mounts.items() if mount.meshes}
    for (corner, blur), mount in sorted(mounts.items()):
        sharp = mounts.get((corner, False))
        if blur and sharp:
            # The continuous barrel belongs to both speed states. The blurred
            # face can be a small translucent disc with a different radius.
            _classify(mount, (), model["materials"])
            if sharp.separate:
                mount.meshes.extend(sharp.meshes[-len(sharp.separate):])
        else:
            _classify(mount, outside.get(corner, ()), model["materials"])
            # Drums and inboard brakes can leave just the hub on the upright.
            # Exclude every mesh that will disappear with the original rim.
            removed = {id(mesh) for mesh, _ in mount.meshes}
            mount.hardware = [(mesh, frame) for mesh, frame in discs.get(corner) or hardware.get(corner, ())
                              if id(mesh) not in removed]
    return mounts


def rim_vertices(model, groups, nodes):
    """Recognised sharp rim meshes in the showroom's original batch order. Pure."""
    try:
        mounts = _mounts(model)
    except ValueError:
        # An unsupported swap must leave inspection and paint available.
        return set()
    ids = {id(mesh) for (_, blur), mount in mounts.items() if not blur for mesh, _ in mount.meshes}
    return {id(vertices) for key, group in groups.items()
            for (vertices, _, _), node in zip(group, nodes[key], strict=True) if id(node) in ids}


def _mapping(source, target):
    """Independent barrel width and uniform radial scale, centred on the stock hub. Pure."""
    radius, width, x = source.seat()
    new_radius, new_width, new_x = target.seat()
    scale = np.diag([new_width/width, new_radius/radius, new_radius/radius, 1.])
    scale[3, :3] = np.r_[new_x, target.pivot[1:]] - np.r_[x, source.pivot[1:]] @ scale[:3, :3]
    return scale


def _hub_fit(source, target, mapping):
    """Seat the donor centre in front of the recipient rotor, in car coordinates. Pure."""
    if not target.hardware or source is target:
        return None
    sign = np.sign(target.pivot[0])
    lip, width, centre = target.seat()

    def depths(meshes, transform=None):
        batches = []
        for mesh, frame in meshes:
            matrix = frame if transform is None else frame @ transform
            batches.append(mesh.vertices["pos"] @ matrix[:3,:3]+matrix[3,:3])
        points = np.vstack(batches)
        # Match the protected bolt area in garagesize. Exclude the barrel and rotor edge.
        inner = np.linalg.norm(points[:,1:]-target.pivot[1:], axis=1) <= .5*lip
        return sign*points[inner,0]

    rotor = depths(target.hardware)
    donor = depths(source.meshes, mapping)
    if not rotor.size or not donor.size or not sign:
        return None
    # A half millimetre separates coplanar faces at showroom depth precision.
    face = rotor.max()+.0005
    back = donor.min()
    if back >= face:
        return None
    # Keep a deep centre lock within the original rim's envelope. Moving it as
    # a rigid unit can push the whole boss several centimetres past the tyre.
    tip = donor.max()
    outer = max(sign*centre+width/2, depths(target.meshes).max(initial=-np.inf), tip)
    if outer <= face:
        return None
    scale = min(1., (outer-face)/(tip-back)) if tip>back else 1.
    return target.pivot, lip, scale, sign*(face-scale*back)


def _seated(mesh, frame, fit):
    """Blend the fitted centre into the spokes, retaining both tyre beads. Pure."""
    if fit is None:
        return mesh
    pivot, lip, scale, offset = fit
    basis = frame[:3,:3]
    points = mesh.vertices["pos"] @ basis+frame[3,:3]
    yz = points[:,1:]-pivot[1:]
    radius = np.linalg.norm(yz,axis=1,keepdims=True)
    # The outer tenth is the measured flange in Mount.seat. The inner half
    # includes the bolt circle and cap and gets a single axial transform.
    t = np.clip((.9*lip-radius)/(.4*lip),0,1)
    if not t.any():
        return mesh
    weight = t*t*(3-2*t)
    shift = (scale-1)*points[:,:1]+offset
    points[:,:1] += weight*shift
    inverse = np.linalg.inv(basis)
    vertices = mesh.vertices.copy()
    vertices["pos"] = (points-frame[3,:3]) @ inverse
    slope = 1+weight*(scale-1)
    shear = -6*t*(1-t)*shift/(.4*lip)*yz/np.maximum(radius,1e-12)
    # Transform tangents by the deformation gradient and normals by its inverse transpose.
    normal = vertices["normal"] @ inverse.T
    normal[:,:1] /= slope
    normal[:,1:] -= shear*normal[:,:1]
    tangent = vertices["tangent"] @ basis
    tangent[:,:1] = tangent[:,:1]*slope+(tangent[:,1:]*shear).sum(axis=1,keepdims=True)
    for key, vec in (("normal",normal @ basis.T),("tangent",tangent @ inverse)):
        vertices[key] = vec/np.maximum(np.linalg.norm(vec,axis=1,keepdims=True),1e-12)
    return replace(mesh, vertices=vertices)


def _mesh(node, transform, material, name):
    """Bake the new rigid parent frame, including reflections and nonuniform normal scaling. Pure."""
    vertices = node.vertices.copy()
    basis = transform[:3, :3]
    pos = vertices["pos"] @ basis + transform[3, :3]
    vertices["pos"] = pos
    for field, matrix in (("normal", np.linalg.inv(basis).T), ("tangent", basis)):
        vectors = vertices[field] @ matrix
        vertices[field] = vectors / np.maximum(np.linalg.norm(vectors, axis=1, keepdims=True), 1e-12)
    indices = node.indices
    if np.linalg.det(basis) < 0:
        indices = indices.reshape(-1, 3)[:, ::-1].ravel()
    centre = (pos.min(0) + pos.max(0))/2
    return replace(node, name=name, vertices=vertices, indices=indices, material=material,
                   bs_center=centre, bs_radius=np.linalg.norm(pos-centre, axis=1).max(), children=[])


def source_images(path, model, names):
    """Read only the referenced donor textures and shared overrides."""
    images = {name.casefold(): raw for name, _, raw in model["textures"] if name.casefold() in names}
    for name, file in racecarassets._images(path.parent/"texture").items():
        if name in names and not file.is_symlink():
            images[name] = file.read_bytes()
    return images


def sources(paths):
    """Read each distinct local donor once, keeping only the rim meshes and referenced materials."""
    result = {}
    for path in set(paths.values()):
        model = kn5.read(path, bind_pose=True)
        mounts = _mounts(model)
        materials = model["materials"]
        names = {name.casefold() for m in mounts.values() for mesh, _ in m.meshes
                 for _, _, name in materials[mesh.material].maps}
        result[path] = (mounts, materials, source_images(path, model, names))
    return {corner: result[path] for corner, path in paths.items()}


def validate_paint(value, revisions, rims):
    """Check each wheel against its own installed donor revision. Pure."""
    if not isinstance(value, dict):
        raise ValueError("Invalid rim paint")
    result = {}
    for corner, item in value.items():
        if (corner not in rims or not isinstance(item, dict)
                or item.get("revision") != revisions[rims[corner]]["model"]):
            raise ValueError("Rim changed. Reload the Garage.")
        result[corner] = dict(revision=item["revision"], layers=garagepaint.validate_layers(item.get("layers")))
    return result


def _partition(mesh):
    """Stable connected islands before fitting, independent of the target wheel and its LOD. Pure."""
    faces = mesh.indices.reshape(-1, 3)
    order, starts = garageassemblies.connected(mesh.vertices["pos"], faces)
    return faces[order].ravel(), (3*np.diff(np.r_[starts, len(faces)])).tolist()


def fit(model, donors, build, *, main):
    """Replace only the contents of matching animated parents. Return the changed corners."""
    try:
        targets = _mounts(model)
    except ValueError:
        # Distant models can merge a disc and a rim into a single rotating
        # draw. Preserve that LOD rather than removing any of its brakes.
        if main:
            raise
        return set()
    changed = set()
    for corner, (mounts, materials, images) in donors.items():
        sharp = targets.get((corner, False))
        source = mounts.get((corner, False))
        if not source or not sharp:
            if main:
                raise ValueError("No separate rim on this wheel")
            continue
        try:
            mapping = _mapping(source, sharp)
            hub = _hub_fit(source, sharp, mapping)
        except ValueError:
            if main:
                raise
            continue
        for parent, mesh in sharp.separate:
            parent.children = [node for node in parent.children if node is not mesh]
        cursor = 0
        for blur in (False, True):
            target = targets.get((corner, blur))
            if not target:
                continue
            donor = mounts.get((corner, blur), source)
            transform = mapping @ np.linalg.inv(target.frame)
            children = []
            for i, (mesh, frame) in enumerate(donor.meshes):
                mesh = _seated(mesh, frame @ mapping, hub)
                source_mat = materials[mesh.material]
                counts = []
                if not blur and garagepaint.material_kind(source_mat) in ("rims", "tyres"):
                    indices, counts = _partition(mesh)
                    mesh = replace(mesh, indices=indices)
                node = _mesh(mesh, frame @ transform, mesh.material, f"M2L_{target.parent.name}_{i}")
                children.extend(build(corner, source_mat, images, node, cursor, counts, blur))
                cursor += len(counts)
            target.parent.children = children
        changed.add(corner)
    return changed


def import_material(table, added, prefix, paint=garagecoats.material):
    """Copy donor maps under content-based names, keeping each paint finish distinct."""
    cache, textures = {}, {}

    def material(source, images, coat):
        key = (id(source), tuple(sorted(coat.items())) if coat else None)
        if key in cache:
            return cache[key]
        maps = []
        for slot, pos, filename in source.maps:
            raw = images.get(filename.casefold())
            if raw:
                suffix = Path(filename).suffix
                filename = prefix.lower()+"_"+hashlib.sha256(raw).hexdigest()[:20]+suffix
                if filename not in textures:
                    textures[filename] = raw
                    added.append((filename, raw))
            maps.append((slot, pos, filename))
        finish = replace(source, name=f"{prefix}_{len(table)}_{source.name}", maps=maps)
        if coat:
            finish, extra = paint(finish, len(table), coat, textures.get)
            added.extend(extra)
        cache[key] = len(table)
        table.append(finish)
        return cache[key]

    return material


def install(model, donors, coats, added, main, rim_paint):
    """Keep donor textures isolated and split only the painted connected pieces."""
    material = import_material(model["materials"], added, "M2LR")
    selections = {corner: {idx: i+1 for i, layer in enumerate(item["layers"]) for idx in layer["ids"]}
                  for corner, item in rim_paint.items()}

    def build(corner, source, images, node, start, counts, blur):
        paintable = garagepaint.material_kind(source) in ("rims", "tyres")
        coat = coats.get(corner) if paintable else None
        if corner in selections and paintable:
            layers = rim_paint[corner]["layers"]
            if blur:
                # The blurred disc has different topology. Only a uniform
                # finish can be transferred without painting unrelated spokes.
                coat = layers[0]["coat"] if len(layers) == 1 and len(layers[0]["ids"]) == start else None
            elif counts:
                ids = [selections[corner].pop(start+i, 0) for i in range(len(counts))]
                if len(set(ids)) > 1:
                    labels = np.repeat(ids, np.asarray(counts)//3)
                    node.material = material(source, images, None)
                    return garagepaint.split(node, labels, lambda _, i: material(source, images, layers[i-1]["coat"]))
                coat = layers[ids[0]-1]["coat"] if ids[0] else None
        node.material = material(source, images, coat)
        return [node]

    changed = fit(model, donors, build, main=main)
    if main and any(selections.values()):
        raise ValueError("Unknown rim piece")
    return changed


def preview(path, paths, describe):
    """Stream fitted inserts only, keeping the original car and its paint indices in the scene."""
    model = kn5.read(path, bind_pose=True)
    specs = []
    first = len(model["materials"])

    def build(corner, source, _images, node, start, counts, blur):
        specs.append((paths[corner], source, start, counts))
        node.material = first + len(specs)-1
        return [node]

    fit(model, sources(paths), build, main=True)
    groups, pivots = {}, {}
    racecarassets._parts(model["root"], np.diag([-1., 1., -1., 1.]), groups, pivots, showroom=True)
    manifest, buffers = [], []
    for (corner, _, index), group in groups.items():
        if index < first:
            continue
        donor, source, start, counts = specs[index-first]
        for vertices, faces, _ in group:
            manifest.append(dict(wheel=dict(corner=corner, pivot=pivots[corner].tolist()),
                                 vertices=len(vertices), indices=faces.size, finish=describe(donor, source),
                                 start=start, counts=counts, revision=racecarassets._stamp(donor)))
            buffers.extend([vertices.astype("<f4").tobytes(), faces.astype("<u4").tobytes()])
    if set(paths) != {part["wheel"]["corner"] for part in manifest}:
        raise ValueError("Missing fitted rim")
    return racecarassets.pack_batches(manifest, buffers)


def draws(part, vertices, indices, group, rims):
    """Split only shared batches at mesh boundaries. Preserve piece and paint IDs. Pure."""
    flags = [id(v) in rims for v, _, _ in group]
    if all(flags) or not any(flags):
        yield (part | {"rim": True} if flags[0] else part), vertices, indices
        return
    # The render batches group by material. A tread and the metal sleeve can
    # share one shader, so hiding that whole draw would also remove the tyre.
    starts = np.cumsum([0]+[piece[0] for piece in part["pieces"]])
    vertex = face = paint = 0
    for (v, f, _), rim in zip(group, flags, strict=True):
        a, b = np.searchsorted(starts, [face*3, (face+len(f))*3])
        desc = dict(material=part["material"], vertices=len(v), indices=f.size,
                    pieces=part["pieces"][a:b], rim=rim, wheel=part["wheel"])
        entries = []
        for piece, zone, runs in part.get("paint", ()):
            if a <= piece < b:
                runs = runs.copy()
                runs[::2] = [start-face*3 for start in runs[::2]]
                entries.append([int(piece-a), zone, runs])
        if entries:
            desc.update(paint=entries, paintStart=part["paintStart"]+paint)
            paint += len(entries)
        yield desc, vertices[vertex:vertex+len(v)], indices[face:face+len(f)]-vertex
        vertex += len(v)
        face += len(f)
