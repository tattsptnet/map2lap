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
    return dict(type=suspension[axle].get("TYPE", ""), values=values, setup=controls,
                controls=_controls(suspension, axle, values))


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


# Deltas about stock, shared with the Garage controls. Beyond a large spring
# drop or several degrees of alignment the rigid upright preview loses meaning.
LIMITS = {"height":80, "camber":6, "toe":1.5}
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


def validate(data, stance):
    """Check all submitted axle deltas against the receiving car. Pure."""
    specs = describe(data).get("suspension", {})
    if not isinstance(stance, dict) or not stance or not specs:
        raise ValueError("Missing suspension settings")
    for key, edit in stance.items():
        if key not in AXLES or not isinstance(edit, dict) or edit.keys() != LIMITS.keys():
            raise ValueError("Invalid stance settings")
        controls = specs[AXLES[key].lower()]["controls"]
        for field, value in edit.items():
            if (type(value) not in (int,float) or not -LIMITS[field] <= value <= LIMITS[field]
                    or (value and field not in controls)):
                raise ValueError("Unsupported suspension adjustment")
    return stance


def apply_physics(data, stance):
    """Apply validated deltas to the copy's suspension data, retaining the car's setup definitions."""
    cfg = garagephysics.ini(data, "suspensions")

    def add(section, key, delta):
        value = garagephysics._number(cfg[section][key])+delta
        garagephysics._set(data, "suspensions", section, key, f"{value:.10f}")

    for key, edit in stance.items():
        axle = AXLES[key]
        if edit["height"]:
            # When a central spring carries the entire axle its two wheel
            # rates are zero. With parallel springs move both rest lengths.
            central = "HEAVE_"+axle
            has_central = cfg.has_option(central, "ROD_LENGTH")
            if not has_central or (cfg.has_option(axle,"ROD_LENGTH") and cfg.getfloat(axle,"SPRING_RATE", fallback=0)):
                add(axle, "ROD_LENGTH", edit["height"]/1000)
            if has_central:
                add(central, "ROD_LENGTH", edit["height"]/1000)
        if edit["camber"]:
            add(axle, "STATIC_CAMBER", edit["camber"])
        if edit["toe"]:
            add(axle, "TOE_OUT", _toe_change(cfg[axle], edit["toe"]))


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
