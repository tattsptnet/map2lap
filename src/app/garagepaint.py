"""Paintable regions in the same triangle order as the Garage, independent of livery or exploded offsets."""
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
    if not isinstance(layers, list) or (not layers and not paint.get("sidewalls")):
        raise ValueError("Choose a paint surface")
    seen, result = set(), []
    for layer in layers:
        if not isinstance(layer, dict):
            raise ValueError("Invalid paint layer")
        coat, ids = layer.get("coat"), layer.get("ids")
        if not (isinstance(coat, dict) and coat.get("finish") in FINISHES
                and isinstance(coat.get("color"), str) and re.fullmatch(r"#[a-fA-F0-9]{6}", coat["color"])
                and isinstance(coat.get("cover", False), bool)
                and all(type(coat.get(k)) is int and 0 <= coat[k] <= 100 for k in CONTROLS)
                and isinstance(ids, list) and ids):
            raise ValueError("Invalid paint recipe")
        for idx in ids:
            if type(idx) is not int or idx < 0 or idx in seen:
                raise ValueError("Invalid paint surface")
            seen.add(idx)
        normalized = {k: coat[k] for k in CONTROLS}
        if coat.get("cover"):
            normalized["cover"] = True
        normalized.update(color=coat["color"].upper(), finish=coat["finish"])
        result.append(dict(ids=sorted(ids), coat=normalized))
    return sorted(result, key=lambda row: row["ids"][0])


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


def regions(groups, layout, materials):
    """Paintable parts and subregions as [local piece, role, index runs] for each visible batch. Pure."""
    xyz = np.vstack([v[:, :3] for group in groups.values() for v, _, _ in group])
    base, top = np.quantile(xyz, [.002, .998], axis=0, method="nearest")
    size = np.maximum(top-base, .001)
    result, tyres = {}, {}
    for key, group in groups.items():
        kind = material_kind(materials[key[2]])
        if not kind:
            continue
        if kind == "tyres":
            # Keep each piece addressable in the same partition as the Parts inspector.
            entries, offset = [], 0
            for i, (count, _, _) in enumerate(layout[key][1]):
                entries.append([i, kind, [offset, count]])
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
                if roof is None:
                    entries.append([i, zone, [3*start, n]])
                else:
                    if not roof.all():
                        entries.append([i, zone, _runs(start, ~roof)])
                    entries.append([i, "roof", _runs(start, roof)])
            start += n//3
        if entries:
            result[key] = entries
    # Existing drafts index body and rim regions in batch order. Append rubber
    # even when its mesh is the very first one in the car.
    return result | tyres
