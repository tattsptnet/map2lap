"""Suspension specifications, setup controls and stance adjustments from an installed car."""
import configparser
import math
import re

import numpy as np

from app import garagephysics, racecarassets


FIELDS = ("TRACK", "STATIC_CAMBER", "TOE_OUT", "ROD_LENGTH", "SPRING_RATE", "ARB",
          "DAMP_BUMP", "DAMP_REBOUND", "DAMP_FAST_BUMP", "DAMP_FAST_REBOUND",
          "BUMP_STOP_RATE", "PACKER_RANGE")


def _adjustable(setup, name):
    """Check a named AC setup range without converting clicks to geometry. Pure."""
    try:
        section = setup[name]
        low, high, step = (garagephysics._number(section[k]) for k in ("MIN", "MAX", "STEP"))
        return high > low and step > 0
    except (KeyError, ValueError):
        return False


def _geometry(section):
    """Get the independent axle's linkage points in AC metres for the static preview. Pure."""
    kind = section.get("TYPE")
    if kind not in ("DWB", "STRUT"):
        return None
    fields = dict(bottomFront="WBCAR_BOTTOM_FRONT", bottomRear="WBCAR_BOTTOM_REAR",
                  bottom="WBTYRE_BOTTOM", rack="WBCAR_STEER", steer="WBTYRE_STEER")
    if kind == "DWB":
        fields.update(topFront="WBCAR_TOP_FRONT", topRear="WBCAR_TOP_REAR", top="WBTYRE_TOP")
    else:
        fields.update(strutCar="STRUT_CAR", strutTyre="STRUT_TYRE")
    try:
        points = {key: garagephysics._xyz(section[field]) for key, field in fields.items()}
        return dict(type=kind, camber=garagephysics._number(section["STATIC_CAMBER"]),
                    toe=garagephysics._number(section["TOE_OUT"]), **points)
    except (KeyError, ValueError):
        return None


def _axle(suspension, setup, axle):
    """Read the stock axle and identify controls defined for either or both sides. Pure."""
    values, controls = {}, {}
    for key in FIELDS:
        # A central spring can have its own adjustment even when both corner
        # adjusters are absent, as on the Tatuus FA01 front axle.
        if "HEAVE_"+axle in suspension and key in suspension["HEAVE_"+axle]:
            try:
                values["HEAVE_"+key] = garagephysics._number(suspension["HEAVE_"+axle][key])
                if _adjustable(setup, key+"_H"+axle[0]):
                    controls["HEAVE_"+key] = "both"
            except ValueError:
                pass
        try:
            raw = suspension["ARB"][axle] if key == "ARB" else suspension[axle][key]
            values[key] = garagephysics._number(raw)
        except (KeyError, ValueError):
            continue
        if key == "ARB":
            if _adjustable(setup, "ARB_"+axle):
                controls[key] = "both"
            continue
        prefix = "CAMBER" if key == "STATIC_CAMBER" else key
        left, right = (_adjustable(setup, prefix+"_"+side+axle[0]) for side in "LR")
        if left or right:
            controls[key] = "both" if left and right else "left" if left else "right"
    result = dict(type=suspension[axle].get("TYPE", ""), values=values, setup=controls,
                  controls=_controls(suspension, axle, values))
    if geometry := _geometry(suspension[axle]):
        result["geometry"] = geometry
    return result


def read_setup(data):
    """Read the setup controls independently of the suspension data. Pure."""
    try:
        # AC setup files use runs of slashes as section dividers.
        return garagephysics.ini({"setup.ini": re.sub(rb"//[^\r\n]*", b"", data["setup.ini"])}, "setup")
    except (configparser.Error, KeyError):
        return {}


def describe(data):
    """Keep the original car values even if setup.ini is absent or unreadable. Pure."""
    try:
        suspension = garagephysics.ini(data, "suspensions")
    except (configparser.Error, KeyError):
        return {}
    if not {"FRONT", "REAR"}.issubset(suspension):
        return {}
    setup = read_setup(data)
    axles = {a.lower(): _axle(suspension, setup, a) for a in ("FRONT", "REAR")}
    return dict(suspension=axles) if any(a["values"] for a in axles.values()) else {}


# Physical corrections can exceed the requested angle. Returning a wheel with
# +12° of bump camber to -30° needs -42°. Reject folded or extreme corrections.
LIMITS = {"height":80, "camber":60, "toe":15}
TARGETS = {"camber":30, "toe":5}
AXLES = {"F":"FRONT", "R":"REAR"}


def _toe_change(section, degrees):
    """Project the steering axis to the outer tie rod joint and return the change in link length. Pure."""
    lower = garagephysics._xyz(section["WBTYRE_BOTTOM"])
    upper = garagephysics._xyz(section["STRUT_CAR" if section["TYPE"] == "STRUT" else "WBTYRE_TOP"])
    x, y, z = garagephysics._xyz(section["WBTYRE_STEER"])
    anchor = garagephysics._xyz(section["WBCAR_STEER"])
    if upper[1] == lower[1]:
        raise ValueError("No steering axis")
    fraction = (y-lower[1])/(upper[1]-lower[1])
    cx, cz = (lower[i]+fraction*(upper[i]-lower[i]) for i in (0,2))
    angle = math.radians(degrees)
    c, s = math.cos(angle), math.sin(angle)
    # Local X points inboard and Z forward. The same toe-out rotation
    # lengthens a leading link and shortens a trailing one.
    tip = (cx+c*(x-cx)-s*(z-cz), y, cz+s*(x-cx)+c*(z-cz))
    change = math.dist(tip, anchor)-math.dist((x,y,z), anchor)
    if not math.isfinite(change) or change == 0:
        raise ValueError("Missing steering lever")
    return change


def _controls(suspension, axle, values):
    """Offer alignment on independent uprights and height on sprung axles. Pure."""
    section = suspension[axle]
    result = []
    if "ROD_LENGTH" in values or "HEAVE_ROD_LENGTH" in values:
        result.append("height")
    if section.get("TYPE") in ("DWB","STRUT"):
        if "STATIC_CAMBER" in values:
            result.append("camber")
        if "TOE_OUT" in values:
            try:
                _toe_change(section, 1)
                result.append("toe")
            except (KeyError, ValueError):
                pass
    return result


def validate(data, stance, *, visual=False):
    """Check axle corrections and optional resting targets against the receiving car. Pure."""
    specs = describe(data).get("suspension", {})
    if not isinstance(stance, dict) or not stance or not specs:
        raise ValueError("Missing suspension settings")
    for key, edit in stance.items():
        if key not in AXLES or not isinstance(edit, dict) or edit.keys()-{"target"} != LIMITS.keys():
            raise ValueError("Invalid stance settings")
        controls = specs[AXLES[key].lower()]["controls"]
        for field, limit in LIMITS.items():
            value = edit[field]
            if (type(value) not in (int,float) or not -limit <= value <= limit
                    or (value and field not in controls)):
                raise ValueError("Unsupported suspension adjustment")
        if "target" in edit:
            target = edit["target"]
            if (visual or not isinstance(target,dict) or not target or any(
                    field not in controls or field not in TARGETS or type(value) not in (int,float)
                    or not -TARGETS[field] <= value <= TARGETS[field] for field,value in target.items())):
                raise ValueError("Invalid wheel alignment target")
    return stance


def remove_setup(data, controls):
    """Remove only matching AC setup sections so their click ranges cannot clamp a chosen setting."""
    if controls and "setup.ini" in data:
        pattern = rf"(?ims)^[ \t]*\[{controls}\].*?(?=^[ \t]*\[|\Z)"
        data["setup.ini"] = re.sub(pattern.encode(), b"", data["setup.ini"])


def apply_physics(data, stance):
    """Apply validated corrections to the copy, leaving unedited AC adjusters available."""
    cfg = garagephysics.ini(data, "suspensions")

    def add(section, key, delta):
        value = garagephysics._number(cfg[section][key])+delta
        garagephysics._set(data, "suspensions", section, key, f"{value:.10f}")

    for key, edit in stance.items():
        axle = AXLES[key]
        target = edit.get("target", {})
        if edit["height"]:
            # When a central spring carries the entire axle its two wheel
            # rates are zero. With parallel springs move both rest lengths.
            central = "HEAVE_"+axle
            has_central = cfg.has_option(central, "ROD_LENGTH")
            if not has_central or (cfg.has_option(axle,"ROD_LENGTH") and cfg.getfloat(axle,"SPRING_RATE", fallback=0)):
                add(axle, "ROD_LENGTH", edit["height"]/1000)
                remove_setup(data, "ROD_LENGTH_[LR]"+key)
            if has_central:
                add(central, "ROD_LENGTH", edit["height"]/1000)
                remove_setup(data, "ROD_LENGTH_H"+key)
        if edit["camber"]:
            add(axle, "STATIC_CAMBER", edit["camber"])
        if edit["toe"]:
            add(axle, "TOE_OUT", _toe_change(cfg[axle], edit["toe"]))
        if edit["camber"] or "camber" in target:
            remove_setup(data, "CAMBER_[LR]"+key)
        if edit["toe"] or "toe" in target:
            remove_setup(data, "TOE_OUT_[LR]"+key)


def pose(root, pivots, stance, main):
    """Move each KN5 wheel and upright once about the original wheel pivot, including nested hubs."""
    basis = np.diag([-1.,1.,-1.,1.])
    transforms = {}
    for key, edit in stance.items():
        for side, sign in (("L",1),("R",-1)):
            corner = side+key
            if corner not in pivots:
                if main:
                    raise ValueError("No separate wheel pair for this axle")
                continue
            # Row-vector form of the showroom rotation, in AC coordinates.
            toe = sign*math.radians(edit["toe"])
            camber = sign*math.radians(edit["camber"])
            c, s = math.cos(camber), math.sin(camber)
            t, u = math.cos(toe), math.sin(toe)
            transform = np.eye(4)
            transform[:3,:3] = [[c*t,-s,-c*u],[s*t,c,-s*u],[u,0,t]]
            pivot = pivots[corner] @ basis[:3,:3]
            transform[3,:3] = pivot - pivot @ transform[:3,:3]
            transform[3,1] -= edit["height"]/1000
            transforms[corner] = transform

    def visit(node, parent):
        if node.cls != 1:
            return
        local = np.asarray(node.matrix).reshape(4,4)
        world = local @ parent
        hub = racecarassets.HUB.fullmatch(node.name.upper())
        if hub and hub[2] in transforms:
            node.matrix = (world @ transforms[hub[2]] @ np.linalg.inv(parent)).flatten()
            return
        for child in node.children:
            visit(child, world)

    visit(root, np.eye(4))
