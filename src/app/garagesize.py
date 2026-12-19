"""Axle dimensions in mm and inches, relative to each car's own tyres and rim seats."""
import configparser
import re

import numpy as np

from app import garagepaint, garagephysics, garagesidewall


AXLES = {"F": "FRONT", "R": "REAR"}
# Bound edits to a wheel conversion. Beyond these changes the original tread,
# barrel and suspension are poor templates even if the body has room.
LIMITS = dict(rim=4, width=100, diameter=100, offset=60)


def dimensions(data, index=None):
    """Nominal dimensions of AC's default compound, separately for both axles. Pure."""
    result = {}
    try:
        tyres = garagephysics.ini(data, "tyres")
        if index is None:
            index = tyres.getint("COMPOUND_DEFAULT", "INDEX", fallback=0)
        for axle, name in AXLES.items():
            section = tyres[name + ("_"+str(index) if index else "")]
            width, radius, lip = (garagephysics._number(section[k]) for k in ("WIDTH", "RADIUS", "RIM_RADIUS"))
            if not 0 < lip < radius or width <= 0:
                return {}
            # Kunos uses the flange diameter, one inch over the nominal bead diameter.
            result[axle] = dict(width=round(width*1000), diameter=round(radius*2000, 2),
                                rim=round(lip/.0127)-1)
    except (configparser.Error, KeyError, ValueError):
        return {}
    return result


def compounds(data):
    """Offer only complete front/rear pairs from the source car. Pure."""
    try:
        tyres = garagephysics.ini(data, "tyres")
        default = tyres.getint("COMPOUND_DEFAULT", "INDEX", fallback=0)
        options = []
        for i in range(len(tyres)):
            suffix = "_"+str(i) if i else ""
            if "FRONT"+suffix not in tyres or "REAR"+suffix not in tyres:
                break
            name = tyres["FRONT"+suffix]["NAME"].strip()
            options.append(dict(name=name, sizes=dimensions(data, i)))
        if 0 <= default < len(options):
            return dict(compound=default, compounds=options)
    except (configparser.Error, KeyError, ValueError):
        pass
    return {}


def choose_compound(data, index):
    """Change only the default pair in the staged tyres.ini, leaving all curves selectable."""
    options = compounds(data).get("compounds", [])
    if type(index) is not int or not 0 <= index < len(options):
        raise ValueError("Choose a tyre compound available on this car")
    if "COMPOUND_DEFAULT" not in garagephysics.ini(data, "tyres"):
        data["tyres.ini"] += b"\n[COMPOUND_DEFAULT]\nINDEX=0\n"
    garagephysics._set(data, "tyres", "COMPOUND_DEFAULT", "INDEX", index)


def import_compound(data, donor, index):
    """Append one donor pair with its own curves and the target's dimensions and wheel inertia."""
    stock, source = compounds(data), compounds(donor)
    if not stock or type(index) is not int or not 0 <= index < len(source.get("compounds", [])):
        raise ValueError("Choose a tyre compound available on the donor")
    tyres = garagephysics.ini(data, "tyres")
    other = garagephysics.ini(donor, "tyres")
    base = stock["compound"]
    number = len(stock["compounds"])
    original = "_"+str(base) if base else ""
    suffix = "_"+str(index) if index else ""
    files = {name.casefold(): raw for name, raw in donor.items()}
    existing = {name.casefold() for name in data}
    curves, blocks = {}, []
    for axle in AXLES.values():
        reference = tyres[axle+original]
        for section in (axle, "THERMAL_"+axle):
            if section+suffix not in other:
                continue
            values = dict(other[section+suffix])
            if section == axle:
                # The compound changes the contact and thermal model. Keep the
                # recipient wheel's fit, gearing and rotational mass.
                for key in ("width", "radius", "rim_radius", "angular_inertia"):
                    if key in reference:
                        values[key] = reference[key]
            for key in ("wear_curve", "performance_curve"):
                name = values.get(key, "").casefold()
                if not name or name.startswith("("):
                    continue
                if not name.endswith(".lut") or name not in files or "/" in name or "\\" in name:
                    raise ValueError("Missing donor tyre curve")
                if name not in curves:
                    dest = f"m2l_tyre_{number}_{len(curves)}.lut"
                    if dest in existing:
                        raise ValueError("Tyre curve name already in use")
                    curves[name] = dest
                    data[dest] = files[name]
                values[key] = curves[name]
            blocks.append(f"[{section}_{number}]")
            blocks.extend(key.upper()+"="+value for key, value in values.items())
            blocks.append("")
    data["tyres.ini"] += ("\r\n"+"\r\n".join(blocks)).encode("latin1")
    choose_compound(data, number)


def adjust(data, sizes):
    """Patch only edited dimensions on each compound of the selected axle in the staged AC data."""
    if not isinstance(sizes, dict) or not sizes:
        raise ValueError("Invalid wheel sizes")
    tyres = garagephysics.ini(data, "tyres")
    for axle, change in sizes.items():
        if (axle not in AXLES or not isinstance(change, dict) or change.keys() != LIMITS.keys()
                or any(type(n) is not int or abs(n) > LIMITS[k] for k, n in change.items())):
            raise ValueError("Invalid wheel size")
        sections = [s for s in tyres if re.fullmatch(AXLES[axle]+r"(_\d+)?", s)]
        if not sections:
            raise ValueError("No matching tyre data")
        for section in sections:
            delta = dict(WIDTH=change["width"]/1000, RADIUS=change["diameter"]/2000,
                         RIM_RADIUS=change["rim"]*.0127)
            values = {k: garagephysics._number(tyres[section][k])+d for k, d in delta.items()}
            if values["WIDTH"] <= 0 or not 0 < values["RIM_RADIUS"] < values["RADIUS"]:
                raise ValueError("Rim must fit inside the tyre")
            for key, amount in delta.items():
                if amount:
                    garagephysics._set(data, "tyres", section, key, f"{values[key]:.8f}")


def profiles(groups, pivots, materials, rims, walls):
    """Visible rim lip and tyre span in metres. Only offer complete axle pairs. Pure."""
    result = {}
    for corner, wall in walls.items():
        rubber, metal, hardware = [], [], []
        for (side, upright, index), group in groups.items():
            if side != corner:
                continue
            for vertices, _, _ in group:
                if id(vertices) in rims:
                    metal.append(vertices[:, 1:3])
                elif not upright and garagepaint.material_kind(materials[index]) == "tyres":
                    rubber.append(vertices[:, 0])
                else:
                    hardware.append(vertices[:, :3])
        if not rubber or not metal:
            continue
        lip = float(np.linalg.norm(np.vstack(metal)-pivots[corner][1:], axis=1).max())
        span = float(np.ptp(np.concatenate(rubber)))
        if span > 0 and 0 < lip < wall["radius"]:
            # Keep the bolt circle and the face in front of the brake stationary.
            # Only include hardware inside the barrel, excluding long suspension arms.
            guard = .5*lip
            for points in hardware:
                r = np.linalg.norm(points[:, 1:]-pivots[corner][1:], axis=1)
                inside = (abs(points[:, 0]-wall["centre"]) <= span/2) & (r < lip)
                guard = max(guard, float(r[inside].max(initial=0)))
            # Reserve at least the outer tenth for the spoke-to-barrel transition,
            # even on cars with very large calipers.
            result[corner] = dict(lip=lip, span=span, radius=wall["radius"], centre=wall["centre"],
                                  guard=min(guard, .85*lip))
    return {k: v for k, v in result.items() if ("R" if k[0] == "L" else "L")+k[1] in result}


def _resize(node, frame, pivot, profile, change, rubber):
    """Move a rigid mesh in showroom axes, preserving local animation frames and texture coordinates."""
    lip, span, centre = (profile[k] for k in ("lip", "span", "centre"))
    width = 1 + change["width"]/(1000*span)
    radial = 1 + change["rim"]*.0127/lip
    vertices = node.vertices.copy()
    basis = frame[:3, :3]
    inverse = np.linalg.inv(basis)
    pos = vertices["pos"] @ basis + frame[3, :3]
    yz = pos[:, 1:]-pivot[1:]
    radius = np.linalg.norm(yz, axis=1, keepdims=True)
    unit = yz/np.maximum(radius, 1e-12)
    # Change the dish while the hub stays against its mounting face. The last
    # 5% includes the bevel and must follow the tyre at full displacement.
    band = .95*lip-profile["guard"]
    t = 1. if rubber else np.clip((radius-profile["guard"])/band, 0, 1)
    weight = t*t*(3-2*t)
    shift = (pos[:, :1]-centre)*(width-1) - np.sign(centre)*change["offset"]*.001
    pos[:, :1] += weight*shift
    axial = 1 + weight*(width-1)
    shear = shift*6*t*(1-t)/band
    # From the lip to the tread, stretch only the sidewall height. The tyre
    # follows the rim below the lip, including the back of a closed sidewall.
    slope = radial
    if rubber:
        height = profile["radius"]-lip
        stretch = 1 + (change["diameter"]*.0005-change["rim"]*.0127)/height
        slope = np.where(radius > lip, stretch, radial)
    scale = radial + (slope-radial)*np.maximum(0, radius-lip)/np.maximum(radius, 1e-12)
    pos[:, 1:] = pivot[1:]+yz*scale
    vertices["pos"] = (pos-frame[3, :3]) @ inverse
    for field in ("normal", "tangent"):
        normal = field == "normal"
        vec = vertices[field] @ (inverse.T if normal else basis)
        # Transform tangents by the local derivative and normals by its inverse transpose.
        along = (unit*vec[:, 1:]).sum(axis=1, keepdims=True)
        around = vec[:, 1:]-unit*along
        if normal:
            vec[:, :1] /= axial
            vec[:, 1:] = around/scale + unit*(along-shear*vec[:, :1])/slope
        else:
            vec[:, :1] = axial*vec[:, :1] + shear*along
            vec[:, 1:] = around*scale + unit*along*slope
        vec = vec @ (basis.T if normal else inverse)
        vertices[field] = vec/np.maximum(np.linalg.norm(vec, axis=1, keepdims=True), 1e-12)
    node.vertices = vertices
    local = vertices["pos"]
    node.bs_center = (local.max(0)+local.min(0))/2
    node.bs_radius = np.linalg.norm(local-node.bs_center, axis=1).max()


def apply(model, groups, nodes, pivots, rims, splits, sizes, main):
    """Resize the staged sharp and blurred wheels, including split paint, prints and new caps."""
    materials = model["materials"]
    walls = garagesidewall.profiles(groups, pivots, materials, rims)
    seats = profiles(groups, pivots, materials, rims, walls)
    selected = {}
    for corner, seat in seats.items():
        change = sizes.get(corner[1])
        if not change:
            continue
        if (seat["span"]+change["width"]*.001 <= 0 or
                not 0 < seat["lip"]+change["rim"]*.0127 < seat["radius"]+change["diameter"]*.0005):
            if main:
                raise ValueError("No room for a tyre around this rim")
            continue
        selected[corner] = change
    if main and len(selected) != 2*len(sizes):
        raise ValueError("No separate rims and tyres on this axle")
    kinds = {}
    for key, group in groups.items():
        if key[0] not in selected or key[1]:
            continue
        for (vertices, _, _), node in zip(group, nodes[key], strict=True):
            if id(vertices) in rims:
                kinds[id(node)] = False
            elif garagepaint.material_kind(materials[key[2]]) == "tyres":
                kinds[id(node)] = True

    def visit(node, frame, corner=None, rim=False):
        name = node.name.upper()
        if node.cls == 1:
            frame = np.asarray(node.matrix).reshape(4, 4) @ frame
            if name.startswith("WHEEL_") and name[6:] in selected:
                corner = name[6:]
            if corner and name in ("RIM_"+corner, "RIM_BLUR_"+corner):
                rim = True
        elif corner and node.cls == 2 and (rim or id(node) in kinds or name == "M2L_CAP_"+corner):
            for part in splits.get(id(node), [node]):
                _resize(part, frame, pivots[corner], seats[corner], selected[corner], kinds.get(id(node), False))
        for child in node.children:
            visit(child, frame, corner, rim)

    visit(model["root"], np.diag([-1., 1., -1., 1.]))
