"""Paintable regions in the same triangle order as the Garage, independent of livery or exploded offsets."""
from dataclasses import replace
import re

import numpy as np

FINISHES = ("solid", "gloss", "satin", "matte", "metallic")
CONTROLS = ("gloss", "metal", "flakes", "clear")
PANELS = {"body", "hood", "trunk", "door_l", "door_r", "front_bumper", "rear_bumper", "fenders", "skirts",
          "front_wing", "rear_wing", "splitter", "diffuser", "mirrors"}


def validate(paint, geometry):
    """Validate a paint recipe against the selected revision. Pure."""
    if not isinstance(paint, dict) or paint.get("geometry") != geometry:
        raise ValueError("Car geometry changed. Reload the Garage.")
    layers = paint.get("layers")
    if not isinstance(layers, list) or not (layers or "compound" in paint or any(
            paint.get(k) for k in ("decals", "sidewalls", "rims", "caps", "sizes", "treads", "brakes", "tyreSetup"))):
        raise ValueError("Choose a paint surface")
    return validate_layers(layers)


def validate_layers(layers):
    """Normalise disjoint paint layers for a car or a fitted rim. Pure."""
    if not isinstance(layers, list):
        raise ValueError("Invalid paint layers")
    seen, result = set(), []
    for layer in layers:
        if not isinstance(layer, dict):
            raise ValueError("Invalid paint layer")
        ids = layer.get("ids")
        if not isinstance(ids, list) or not ids:
            raise ValueError("Invalid paint recipe")
        coat = validate_coat(layer.get("coat"))
        for idx in ids:
            if type(idx) is not int or idx < 0 or idx in seen:
                raise ValueError("Invalid paint surface")
            seen.add(idx)
        result.append(dict(ids=sorted(ids), coat=coat))
    return sorted(result, key=lambda row: row["ids"][0])


def validate_coat(coat):
    """Normalise one paint finish for a surface or a centre cap. Pure."""
    if not (isinstance(coat, dict) and coat.get("finish") in FINISHES
            and isinstance(coat.get("color"), str) and re.fullmatch(r"#[a-fA-F0-9]{6}", coat["color"])
            and isinstance(coat.get("cover", False), bool)
            and all(type(coat.get(k)) is int and 0 <= coat[k] <= 100 for k in CONTROLS)):
        raise ValueError("Invalid paint recipe")
    normalized = {k: coat[k] for k in CONTROLS}
    if coat.get("cover"):
        normalized["cover"] = True
    normalized.update(color=coat["color"].upper(), finish=coat["finish"])
    return normalized


def _additional_rim(name):
    """Italian labels and joined names such as AlloyRims. Pure."""
    return (re.search(r"(?:^|[_ .])cerchion[ei](?:$|[0-9_ .])", name, re.I)
            or re.search(r"[a-z]Rims?$", name))


def material_kind(material):
    """Use the shader and texture bindings to separate paint from glass and decorative trim. Pure."""
    name = material.name.casefold()
    if material.blend or material.alpha_tested or name.startswith(("int_", "m2lp_")):
        return None
    # The tyre shader also drives tread blur. Material names can be as broad as
    # "Wheel" or "Gomma", which can also describe rims or interior rubber trim.
    if material.shader == "ksTyres":
        return "tyres"
    if re.search(r"glass|tyre|tire|rubber|badge|sticker|decal|logo|brake|disc|caliper|light|chrome|suspension", name):
        return None
    if re.search(r"(?:^|[_ .])(?:rim|rims|cerchio|alloy)(?:$|[0-9_ .])", name):
        return "rims"
    if _additional_rim(material.name):
        return "rims"
    maps = {k: f.casefold() for k, _, f in material.maps}
    detail = maps.get("txDetail", "")
    # Some single-seaters and exposed carbon shells use the skin as the base
    # colour with carbon underneath. Keep ordinary trim on a shared atlas out.
    if "damage_dirt" in material.shader and ("metal_detail" in detail or
            re.search("skin|paint|chassis|body", name+" "+maps.get("txDiffuse", ""))
            and not re.search("carbon|plastic|fuel|interior", name)):
        return "body"
    if "carbon" in name:
        return None
    if any(key in detail for key in ("carbon", "fabric", "leather", "plastic")):
        return None
    if ("paint" in name or "carrozzeria" in name or "bodywork" in name or
            ("damage_dirt" in material.shader and re.search("metal_detail|carpaint|paint_detail", detail))):
        return "body"
    return None


def _runs(start, mask):
    """Alternating index offsets and counts for true triangles of mask, in the original batch. Pure."""
    ends = np.flatnonzero(np.diff(np.r_[False, mask, False])).reshape(-1, 2)
    ends[:, 1] -= ends[:, 0]
    ends[:, 0] += start
    return (3 * ends.ravel()).tolist()


def _roof(points, normals, base, size):
    """Top of a closed body shell. Keep sloping pillars and rear wings out. Pure."""
    # A roof panel needs headroom across the centre of the cabin. Small antennas and
    # edge trim at the same height should stay attached to their own pieces.
    centre = (points.mean(axis=1)-base) / size
    candidates = ((centre[:, 1] > .89) & (np.abs(centre[:, 2]-.5) < .24)
                  & (np.abs(centre[:, 0]-.5) < .39) & (normals[:, :, 1].mean(axis=1) > .72))
    if candidates.any():
        span = np.ptp(points[candidates].reshape(-1, 3), axis=0)
        if span[0] > .28 * size[0] and span[2] > .075 * size[2]:
            return candidates
    return None


def _panel(role, coords, base, size):
    """Outside mirror shells often share both the door hierarchy and its paint. Pure."""
    if role in ("door_l", "door_r", "body", "mirrors"):
        low, high = (coords.min(axis=(0, 1))-base)/size, (coords.max(axis=(0, 1))-base)/size
        x, y, z = (low+high)/2
        # A mirror pod projects beyond the window line, spans less than a quarter
        # of the car width and sits ahead of the driver, never at the rear wheel.
        if (abs(x-.5) > .38 and .42 < y < .85 and .21 < z < .52
                and np.all(high-low < [.21, .19, .13]) and np.max(high-low) > .04):
            return "mirrors"
    return role


def hardware(key, group, material, nodes, *, infer=True):
    """Match rigid suspension meshes individually, even when they share an atlas. Pure."""
    from app import garagebrakes
    corner,upright,_ = key
    if (not nodes or corner and not upright or material.blend or material.name.startswith("M2LP_")
            or garagebrakes.kind(key,group,material)):
        return []
    def label(path, node, vertices=None):
        if node.cls != 2:
            return None
        name = path[-1].upper()
        text = name+"_"+material.name.upper()
        if re.search(r"DOOR|HOOD|BONNET|TRUNK|BOOT|BRAKE|CAL+IP|PINZ[AE]|BREMBO|DIS[CK]_|TYRE|TIRE|STEER_HR|WIPER|GLASS|DECAL|LOGO",text):
            return None
        if re.search(r"SPRING|MOLLA|MOLLE|FEDER",text):
            return "Springs"
        if re.search(r"DAMPER|AMM?ORT|SHOCK|COILOVER|STRUT|SUSP.*DUMP",text):
            return "Dampers"
        if re.search(r"ANTI_?ROLL|SWAY_?BAR|STABILIZ|(?:^|_)ARB(?:_|$)",text):
            return "Anti-roll bars"
        if re.search(r"WISHBONE|LEVER|CONTROL_?ARM|SUSP.*ARM",text):
            return "Arms"
        if upright or re.search(r"(?:^|_)SUSP(?:ENSION)?(?:_|$)",name):
            return "Hubs & links"
        if vertices is not None:
            # Unnamed wishbones on dedicated suspension atlases extend laterally
            # from one side of the chassis. Exclude central trim sharing the map.
            x, y, z = vertices[:, :3].T
            if ((x.min() > 0 or x.max() < 0) and (z.min() > 0 or z.max() < 0)
                    and np.ptp(x) > np.ptp(y)):
                return "Arms"
        return None

    named = [label(path,node) for (_,_,path),node in zip(group,nodes[key],strict=True)]
    if (infer and not any(named) and not corner
            and re.search(r"(?:^|[_ .])(?:sospension[ei]|suspensions?|susp)(?:$|[_ .0-9])", material.name, re.I)):
        return [label(path,node,v) for (v,_,path),node in zip(group,nodes[key],strict=True)]
    return named


def carbon_slot(material):
    """Texture carrying the weave of a dedicated exterior carbon material. Pure."""
    if (material.blend or material.alpha_tested or material_kind(material)
            or re.search(r"(?:^|_)INT(?:_|$)|interior|cockpit|steer|seat|brake|disc|sospension|susp|"
                         r"glass|light|decal|logo|plastic|mechanic|engine|motore|^M2LP_", material.name, re.I)):
        return None
    slots = {k: fn.casefold() for k, _, fn in material.maps}
    if not slots.get("txDiffuse"):
        return None
    if "txDetail" in slots and any(k == "useDetail" and v for k, v, *_ in material.props):
        return "txDetail" if "carbon" in slots["txDetail"] else None
    return "txDiffuse" if "carbon" in slots["txDiffuse"] else None


def _grille(vertices, path, material):
    """Identify solid grille inserts without exposing the rest of a shared trim atlas. Pure."""
    label = "_".join((*path[1:], material.name)).upper()
    if (material.blend or material.alpha_tested or material.name.startswith("M2LP_")
            or re.search("GLASS|LOGO|BADGE|LIGHT|DECAL|COCKPIT|INTERIOR|REAR|RADIATOR", label)):
        return False
    if re.search(r"GRILL|GRIGLIA|KIDNEY|NIEREN", label):
        return vertices[:, 2].max() < 0
    if not (re.search("BUMPER|PARAURTI", label) and re.search("PLASTIC|CHROM", material.name, re.I)):
        return False
    # An unnamed insert spans the centre of the nose. A bumper shell wraps
    # around the sides; a chrome pinstripe is much thinner than a grille.
    low, high = vertices[:, :3].min(axis=0), vertices[:, :3].max(axis=0)
    width, height, depth = high-low
    return (high[2] < 0 and low[0] < 0 < high[0] and width > 3*depth and 2*height < width < 10*height)


def components(key, group, material, nodes):
    """Classify rigid components per source node, with existing hardware taking precedence. Pure."""
    parts = hardware(key, group, material, nodes)
    if not nodes or key[0] or any(parts):
        return parts
    if carbon_slot(material):
        return ["carbon" if node.cls == 2 and not re.search("COCKPIT|STEER_|INTERIOR|SEAT", "_".join(path[1:]), re.I)
                else None for (_, _, path), node in zip(group, nodes[key], strict=True)]
    return ["grille" if node.cls == 2 and _grille(v,path,material) else None
            for (v,_,path),node in zip(group,nodes[key],strict=True)]


def _component_regions(key, group, parts, layout):
    """Map separate trim and suspension components to the inspector islands. Pure."""
    if not any(parts):
        return []
    ends = np.cumsum([faces.size for _,faces,_ in group])
    indices,pieces = layout[key]
    vertices = np.vstack([v for v,_,_ in group])
    rows = []
    offset = 0
    for i,(count,role,_) in enumerate(pieces):
        name = parts[np.searchsorted(ends,offset,side="right")]
        if name in ("carbon", "grille"):
            if role in PANELS:
                rows.append([i, name, [offset,count]])
        elif name:
            # Showroom coordinates point backwards along Z. Split combined spring
            # meshes by connected island, retaining single spanning components.
            z = vertices[indices[offset//3:(offset+count)//3],2]
            axle = key[0][1] if key[0] else "F" if z.max()<0 else "R" if z.min()>0 else "both"
            rows.append([i,"suspension",[offset,count],name,axle])
        offset += count
    return rows


def _panels(entries, additions, i, start, zone, verts, faces, seed):
    """Keep the original body and roof slots and queue additional paint patches."""
    from app import garagepanels
    patches, roof = garagepanels.divide(verts, faces, seed)
    if seed is None or seed.all():
        masks = [("roof" if seed is not None else zone, np.ones(len(faces),bool))]
    elif roof.any() and not roof.all():
        masks = [(zone, ~roof), ("roof", roof)]
    else:
        # A shallow insert may lie wholly on one side of the improved border.
        # Keep both old IDs addressable, preferring a complete authored patch.
        label = "roof" if roof.all() else zone
        if patches.min() == patches.max():
            entries.append([i, label, _runs(start, ~seed)])
            entries.append([i, label, _runs(start, seed), None, None, dict(paired=True)])
            return
        overlap = np.bincount(patches[seed])
        seed = patches == np.argmax(overlap)
        masks = [(label, ~seed), (label, seed)]
    for name, mask in masks:
        ids, counts = np.unique(patches[mask],return_counts=True)
        parent = len(entries)
        for j, k in enumerate(np.argsort(-counts,kind="stable")):
            row = [i,name,_runs(start,mask & (patches == ids[k]))]
            if j:
                additions.append((parent,row))
            else:
                entries.append(row)


def partition(groups, layout, materials, rims, nodes, pivots):
    """Paint ranges and IDs shared by the preview and exporter, including older draft IDs. Pure."""
    additions = {}
    paint = _regions(groups, layout, materials, rims, nodes, additions)
    remaining = details(groups, layout, materials, paint, pivots)
    cursor = sum(map(len,paint.values())) + sum(len(rows) for _,rows in remaining.values())
    starts, offset = {}, 0
    for key, entries in paint.items():
        starts[key] = offset
        offset += len(entries)
        for parent,row in additions.get(key,()):
            entries.append([*row,None,None,dict(id=cursor,parent=starts[key]+parent)])
            cursor += 1
    return paint, remaining, starts


def _regions(groups, layout, materials, rims, nodes, additions):
    """Collect extra patches separately so existing body, wheel and trim IDs stay stable."""
    xyz = np.vstack([v[:, :3] for group in groups.values() for v, _, _ in group])
    base, top = np.quantile(xyz, [.002, .998], axis=0, method="nearest")
    size = np.maximum(top-base, .001)
    result, tyres, extra, suspension, links, carbon, grille = {}, {}, {}, {}, {}, {}, {}
    for key, group in groups.items():
        kind = material_kind(materials[key[2]])
        if not kind:
            parts = components(key,group,materials[key[2]],nodes)
            if entries := _component_regions(key,group,parts,layout):
                if entries[0][1] == "carbon":
                    carbon[key] = entries
                    continue
                if entries[0][1] == "grille":
                    grille[key] = entries
                    continue
                # Append newly discovered batches after every saved suspension ID.
                named = hardware(key,group,materials[key[2]],nodes,infer=False)
                target = suspension if any(named) else links
                target[key] = entries
            continue
        if kind == "tyres":
            # Keep each piece addressable in the same partition as the Parts inspector.
            entries, offset = [], 0
            ends = np.cumsum([faces.size for _, faces, _ in group])
            for i, (count, _, _) in enumerate(layout[key][1]):
                vertices = group[np.searchsorted(ends, offset, side="right")][0]
                entries.append([i, "rims" if id(vertices) in rims else kind, [offset, count]])
                offset += count
            tyres[key] = entries
            continue
        verts = np.vstack([v for v, _, _ in group])
        indices, pieces = layout[key]
        start, entries = 0, []
        for i, (n, role, _) in enumerate(pieces):
            faces = indices[start:start+n//3]
            if kind == "rims" and role not in ("tyres", "brakes", "cockpit", "steering"):
                entries.append([i, "rims", [3*start, n]])
            elif kind == "body" and role in PANELS:
                xyz = verts[faces, :3]
                zone = _panel(role, xyz, base, size)
                roof = _roof(xyz, verts[faces, 3:6], base, size) if zone == "body" else None
                # A pair of panels needs at least two quads. Wheel batches
                # have their own split into rotating and stationary parts.
                if zone == "body" and not key[0] and (roof is not None or len(faces) >= 4):
                    _panels(entries, additions.setdefault(key,[]), i, start, zone, verts, faces, roof)
                else:
                    entries.append([i, zone, [3*start, n]])
            start += n//3
        if entries:
            if kind == "rims" and _additional_rim(materials[key[2]].name):
                extra[key] = entries
            else:
                result[key] = entries
    # Preserve the previous paint IDs. Rubber follows the original body and rim
    # regions. Newly recognised rim materials follow rubber even if drawn first.
    return result | tyres | extra | suspension | links | carbon | grille


def _detail_zone(material, role, points):
    """Use shape and assembly to label an editable island. Material names only refine the label. Pure."""
    if role in ("front_bumper", "rear_bumper", "diffuser", "splitter") and re.search(
            "GRID|GRILL|GRIGLI|GITTER|HONEYCOMB", material.name, re.I):
        # Front and rear inserts sometimes share a material called front_grid.
        return ["rear_mesh" if role in ("rear_bumper", "diffuser") else "front_mesh"]
    if re.search(r"(?:^|[_ .])(?:sospension[ei]|suspensions?|susp)(?:$|[_ .0-9])", material.name, re.I):
        low, high = points.min(axis=0), points.max(axis=0)
        if low[0]*high[0] > 0 and low[2]*high[2] > 0:
            # One suspension atlas can contain all four upright spring sleeves
            # and their lateral arms. A short mounting bracket is neither.
            width, height, depth = high-low
            part = "Springs" if height > 2*max(width, depth) else "Arms" if width > height else "Hubs & links"
            return ["suspension", part, "F" if high[2] < 0 else "R"]
    return ["trim:"+role]


def details(groups, layout, materials, zones, pivots):
    """Append the remaining inspector islands after every existing paint ID. Pure."""
    from app import garagebrakes
    cursor = sum(map(len, zones.values()))
    result = {}
    for key, group in groups.items():
        indices, pieces = layout[key]
        covered = {row[0] for row in zones.get(key, ())}
        if len(covered) == len(pieces):
            continue
        material = materials[key[2]]
        vertices = np.vstack([v for v,_,_ in group])
        brake = garagebrakes.kind(key, group, material) if key[0] in pivots else None
        if brake:
            flags = garagebrakes.piece_flags(brake, vertices, indices, pieces, pivots[key[0]])
            covered.update(i for i, flag in enumerate(flags) if flag)
        offset, rows = 0, []
        for i,(count,role,_) in enumerate(pieces):
            if i not in covered:
                faces = indices[offset//3:(offset+count)//3]
                zone, *labels = _detail_zone(material, role, vertices[faces.ravel(), :3])
                rows.append([i,zone,[offset,count],*labels])
            offset += count
        if rows:
            result[key] = cursor, rows
            cursor += len(rows)
    return result


def split(node, labels, material, skin=None):
    """Subdivide a mesh in place in its hierarchy and register any new weighted vertex payloads."""
    if node.cls == 3 and skin is None:
        raise ValueError("Missing animated mesh data")
    parts = []
    for layer in np.unique(labels):
        faces = node.indices.reshape(-1, 3)[labels == layer]
        used, local = np.unique(faces.ravel(), return_inverse=True)
        index = material(node.material, int(layer)) if layer else node.material
        parts.append(replace(node, vertices=node.vertices[used], indices=local, material=index,
                             name=node.name if not parts else f"{node.name}_M2LP_{layer}",
                             children=[] if parts else node.children))
        if node.cls == 3:
            from track import kn5
            skin[id(parts[-1])] = kn5.skinned_part(skin[id(node)],node,parts[-1],used)
    return parts
