"""E30 bolt-ons. One calculation for preview and the AC copy, always relative to stock."""
import configparser
from dataclasses import dataclass
import math
import re


@dataclass(frozen=True)
class Part:
    mass: float
    span: float
    chord: float
    y: float
    z: float
    cl: float
    cd: float


# Design estimates, not measured aero. Dimensions and approximate centres in the E30 KN5's metres.
# Splitter chord is the exposed length, not the overlap under the nose. CL and CD describe
# incremental loads at neutral pitch, including mounting hardware. Only for this body and attitude.
PARTS = {
    "club": Part(2.4, 1.64, .07, .134, 2.01, .49, .09),
    "race": Part(3.2, 1.74, .14, .14, 2.05, .65, .14),
    "sport": Part(4.0, 1.38, .20, 1.12, -1.96, .52, .12),
    "gt": Part(5.8, 1.54, .26, 1.24, -2.01, .82, .18),
}
FRONT = ("stock", "club", "race")
REAR = ("stock", "sport", "gt")
# Fixed alternative crown wheel / pinion ratios. No shift-time or engine changes.
RATIOS = {"stock": None, "short": 3.73, "long": 2.93}
REFERENCE_KMH = 150
AIR_DENSITY = 1.2  # kg/m³ in still, mild air near sea level. AC's weather and altitude can differ.


def ini(data, name):
    """Read an AC ini from the supplied data mapping, including legacy byte comments. Pure."""
    cfg = configparser.ConfigParser(interpolation=None, strict=False, inline_comment_prefixes=(";",))
    cfg.read_string(data[name + ".ini"].decode("latin1").replace(";", " ;"))
    return cfg


def _set(data, name, section, key, value):
    """Patch one numeric field without reserializing unrelated keys, comments or special AC syntax."""
    filename = name + ".ini"
    raw = data[filename].decode("latin1")
    pattern = rf"(?im)(^\[{re.escape(section)}\][^\[]*?^{re.escape(key)}[ \t]*=[ \t]*)[^;\r\n]*"
    changed, count = re.subn(pattern, lambda m: m[1] + str(value), raw)
    if count != 1:
        raise ValueError(f"Expected one {section} / {key} in {filename}")
    data[filename] = changed.encode("latin1")


def _number(value):
    """Finite scalar in AC's units. Pure."""
    n = float(value)
    if not math.isfinite(n):
        raise ValueError("Non-finite car data")
    return n


def _xyz(text):
    """The three components of a car vector. Pure."""
    x, y, z = map(_number, text.split(","))
    return x, y, z


def _v(values):
    """Format a vector for AC. Pure."""
    return ",".join(f"{n:.8f}" for n in values)


def _shift(data, basic, parts, mass, total, front, wheelbase):
    """Re-centre the body around the new static CG. Return the new model origin and front fraction."""
    offset = _xyz(basic["GRAPHICS_OFFSET"])
    size = _xyz(basic["INERTIA"])
    # AC uses box dimensions. Combine each coordinate's second moment about the new
    # centre (parallel-axis theorem), approximating each bolt-on as a thin plate.
    elements = [(mass, (0, 0, 0), size)]
    for p in parts:
        elements.append((p.mass, (0, p.y + offset[1], p.z + offset[2]), (p.span, 0, p.chord)))
    delta = [sum(m * pos[i] for m, pos, _ in elements) / total for i in range(3)]
    inertia = [math.sqrt(sum(m * (dims[i]**2 + 12 * (pos[i] - delta[i])**2)
                             for m, pos, dims in elements) / total) for i in range(3)]
    origin = [base - shift for base, shift in zip(offset, delta)]
    fraction = front + delta[2] / wheelbase
    if not 0 < fraction < 1:
        raise ValueError("Centre of gravity falls outside the wheelbase")
    _set(data, "car", "BASIC", "TOTALMASS", total)
    _set(data, "car", "BASIC", "INERTIA", _v(inertia))
    _set(data, "car", "BASIC", "GRAPHICS_OFFSET", _v(origin))
    _set(data, "suspensions", "BASIC", "CG_LOCATION", f"{fraction:.8f}")
    suspension = ini(data, "suspensions")
    for axle in ("FRONT", "REAR"):
        _set(data, "suspensions", axle, "BASEY", f"{_number(suspension[axle]['BASEY']) - delta[1]:.8f}")
    aero = ini(data, "aero")
    for section in aero:
        if section.startswith("WING_"):
            pos = _xyz(aero[section]["POSITION"])
            _set(data, "aero", section, "POSITION", _v(a - b for a, b in zip(pos, delta)))
    return origin, fraction


def _aero(data, keys, origin):
    """Append incremental aero surfaces, preserving stock wing numbers, lookup tables and controls."""
    aero = ini(data, "aero")
    wings = [s for s in aero if s.startswith("WING_")]
    if aero["HEADER"]["VERSION"] != "3" or set(wings) != {f"WING_{i}" for i in range(len(wings))}:
        raise ValueError("Expected the original E30 aerodynamic model")
    for i, key in enumerate(keys, len(wings)):
        p = PARTS[key]
        pos = _v((0, p.y + origin[1], p.z + origin[2]))
        block = [f"[WING_{i}]", f"NAME=M2L_{key.upper()}", f"CHORD={p.chord}", f"SPAN={p.span}",
                 f"POSITION={pos}", "ANGLE=0"]
        # Constant coefficients isolate the kit's speed effect. No unmeasured stall curve.
        for axis, coeff in (("CL", p.cl), ("CD", p.cd)):
            path = f"m2l_{key}_{axis.lower()}.lut"
            data[path] = f"-180|{coeff}\r\n0|{coeff}\r\n180|{coeff}\r\n".encode()
            block += [f"LUT_AOA_{axis}={path}", f"LUT_GH_{axis}=", f"{axis}_GAIN=1"]
        # AC v3 reads every damage zone and yaw gain. Neutral until measured for these parts.
        block.extend(f"ZONE_{end}_{axis}=0" for end in ("FRONT", "REAR", "LEFT", "RIGHT") for axis in ("CL", "CD"))
        block.append("YAW_CL_GAIN=0")
        data["aero.ini"] += ("\r\n\r\n" + "\r\n".join(block) + "\r\n").encode()


def validate_kit(front, rear, final):
    """Check the requested parts before building meshes or tuning physics. Pure."""
    if front not in FRONT or rear not in REAR or not isinstance(final, str) or final not in RATIOS:
        raise ValueError("Choose compatible E30 parts")


def tune(source, front, rear, final):
    """Return AC file bytes and a dry, driver-included reference calculation for one kit. Pure."""
    validate_kit(front, rear, final)
    data = source.copy()
    keys = [key for key in (front, rear) if key != "stock"]
    parts = [PARTS[key] for key in keys]
    basic = ini(data, "car")["BASIC"]
    chassis = ini(data, "suspensions")["BASIC"]
    mass = _number(basic["TOTALMASS"])
    fraction = _number(chassis["CG_LOCATION"])
    wheelbase = _number(chassis["WHEELBASE"])
    drivetrain = ini(data,"drivetrain")
    gears = drivetrain["GEARS"]
    rpm = _number(ini(data, "engine")["ENGINE_DATA"]["LIMITER"])
    tyres = ini(data, "tyres")
    compound = tyres.getint("COMPOUND_DEFAULT", "INDEX", fallback=0)
    axle = "FRONT" if drivetrain.get("TRACTION","TYPE",fallback="RWD").upper()=="FWD" else "REAR"
    radius = _number(tyres[axle+"_"+str(compound) if compound else axle]["RADIUS"])
    ratio = RATIOS[final] or _number(gears["FINAL"])
    ratios = [_number(gears[f"GEAR_{i+1}"]) for i in range(int(gears["COUNT"]))]
    if not ratios or min(mass, wheelbase, rpm, radius, ratio, *ratios) <= 0 or not 0 < fraction < 1:
        raise ValueError("Check the original E30 physics files")
    total = mass + sum(p.mass for p in parts)
    if parts:
        origin, fraction = _shift(data, basic, parts, mass, total, fraction, wheelbase)
        _aero(data, keys, origin)
    if final != "stock":
        _set(data, "drivetrain", "GEARS", "FINAL", ratio)
    pressure = .5 * AIR_DENSITY * (REFERENCE_KMH / 3.6)**2
    # Speeds are gearing limits without slip or tyre compression, not achievable top speeds.
    speeds = [rpm * math.tau * radius * .06 / (gear * ratio) for gear in ratios]
    # ac.getCarMaxSpeedWithGear for the Kunos E30 reports 99.1% of the unloaded-radius
    # value in every gear with both 3.15 and 3.73. This calibration is specific to its stock tyres.
    ac_speeds = [speed * .991 for speed in speeds]
    return data, dict(acSpeeds=ac_speeds, mass=total, frontPercent=100 * fraction, final=ratio, rpm=rpm, speeds=speeds,
                      reference=REFERENCE_KMH, downforce=pressure * sum(p.span * p.chord * p.cl for p in parts),
                      drag=pressure * sum(p.span * p.chord * p.cd for p in parts))
