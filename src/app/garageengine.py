"""Engine curves, donor files and bounded edits for the Garage physics copy."""
import configparser
import json
import math
import re

from app import garagephysics as physics


FILES = {"engine.ini", "power.lut", "throttle.lut", "throttle_max.lut", "coast.lut"}
CONTROLLER = re.compile(r"ctrl_turbo\d+\.ini")
# Editor ranges in percent of the source map. The data cannot establish a motor's
# tuning potential. Each turbo's MAX_BOOST can further limit its wastegate setting.
LOW, MAX_TORQUE_PERCENT, MAX_BOOST_PERCENT = 50, 300, 150


def _rows(raw):
    """Read ordered integer RPM and base torque, retaining the original line numbers. Pure."""
    rows = []
    for i, line in enumerate(raw.splitlines()):
        line = line.partition(b";")[0].strip()
        if not line:
            continue
        rpm, torque = map(physics._number, line.split(b"|"))
        if not rpm.is_integer() or rows and rpm <= rows[-1][1]:
            raise ValueError("Invalid engine curve")
        rows.append((i, int(rpm), torque))
    return rows


def _factory(root):
    """Read optional display curves independently of the unboosted physics map."""
    try:
        card = json.loads((root/"ui/ui_car.json").read_text(encoding="utf-8-sig"), strict=False)
        out = {}
        for key in ("power","torque"):
            points = [[physics._number(x),physics._number(y)] for x,y in card[key+"Curve"]]
            if len(points)<2 or max(y for _,y in points)<=0 or any(a[0]>=b[0] for a,b in zip(points,points[1:])):
                return None
            out[key] = points
        return out
    except (OSError,ValueError,TypeError,KeyError):
        return None


def describe(data):
    """Derive editable ranges and the positive-speed curve from one engine. Pure."""
    cfg = physics.ini(data,"engine")
    if cfg["HEADER"]["POWER_CURVE"].lower() != "power.lut":
        raise ValueError("Unsupported power curve")
    engine = cfg["ENGINE_DATA"]
    idle, limit = (int(physics._number(engine[k])) for k in ("MINIMUM","LIMITER"))
    curve = [[rpm,t] for _,rpm,t in _rows(data["power.lut"]) if rpm>=0]
    if not 0 <= idle < limit or len(curve)<2 or not any(0<x<=limit and t>0 for x,t in curve):
        raise ValueError("Invalid RPM range")
    # Keep factory limiters even where a supplied curve ends just short of the limiter.
    damage = cfg.getfloat("DAMAGE","RPM_THRESHOLD",fallback=limit)
    ceiling = min(curve[-1][0],math.floor(damage))
    turbos = [s for s in cfg.sections() if re.fullmatch("TURBO_[0-9]+",s)]
    gates = [physics._number(cfg[s]["WASTEGATE"]) for s in turbos]
    maximum = MAX_BOOST_PERCENT
    for s, gate in zip(turbos,gates):
        if gate <= 0:
            raise ValueError("Invalid wastegate pressure")
        maximum = min(maximum, math.floor(100*physics._number(cfg[s]["MAX_BOOST"])/gate + 1e-8))
    return dict(curve=curve, idle=idle, limiter=limit, minRpm=max(idle+1,math.ceil(limit/2)),
                maxRpm=max(ceiling,limit), gates=gates, maxBoost=max(100,maximum),
                controlled=any(CONTROLLER.fullmatch(k) for k in data),
                hybrid="ers.ini" in data or "kers.ini" in data)


def available(data):
    """Whether the installed car can open the engine editor. Pure."""
    try:
        describe(data)
        return True
    except (ValueError,KeyError,configparser.Error,OverflowError):
        return False


def _clutch(data):
    """Read the installed clutch capacity in Nm when present. Pure."""
    if "drivetrain.ini" in data:
        raw = physics.ini(data,"drivetrain").get("CLUTCH","MAX_TORQUE",fallback=None)
        if raw and (limit := physics._number(raw)) > 0:
            return limit


def catalogue_entry(root, data):
    """Pair a valid local engine with optional display curves."""
    return dict(**describe(data),factory=_factory(root),clutch=_clutch(data))


def _integer(value, low, high):
    """Validate an explicit integer control against the selected motor. Pure."""
    if type(value) is not int or not low <= value <= high:
        raise ValueError("Engine setting out of range")
    return value


def _torque(raw, scale, points):
    """Apply absolute source percentages at positive RPM only. Pure."""
    rows = _rows(raw)
    if not isinstance(points,dict) or points.keys()-{str(x) for _,x,t in rows if x>0 and t>0}:
        raise ValueError("Choose an existing torque point")
    lines = raw.splitlines(keepends=True)
    for i,x,y in rows:
        if x<=0 or y<=0:
            continue
        percent = _integer(points.get(str(x),scale), LOW,MAX_TORQUE_PERCENT)
        if percent != 100:
            value = f"{y*percent/100:.10g}".encode()
            lines[i] = re.sub(rb"(?<=\|)([ \t]*)[^;\s]+",lambda m:m[1]+value,lines[i],count=1)
    return b"".join(lines)


def _shift(data, old, limit):
    """Keep automatic shift thresholds at the same share of the rev limit."""
    if limit==old or "drivetrain.ini" not in data:
        return
    drive = physics.ini(data,"drivetrain")
    if "AUTO_SHIFTER" not in drive:
        return
    for key in ("UP","DOWN"):
        if drive.has_option("AUTO_SHIFTER",key):
            rpm = drive.getfloat("AUTO_SHIFTER",key)
            if rpm>0:
                physics._set(data,"drivetrain","AUTO_SHIFTER",key,min(limit-1,round(rpm*limit/old)))


def apply(data, edit, model, load):
    """Write the selected combustion engine to the copy and leave ERS and gearing with the car."""
    if not isinstance(edit,dict) or edit.keys()-{"source","torque","points","limiter","boost","clutch"}:
        raise ValueError("Invalid engine selection")
    source = edit.get("source")
    if not isinstance(source,str) or not source:
        raise ValueError("Choose a local engine")
    old = describe(data)
    swap = source!=model
    donor = load(source) if swap else data
    motor = describe(donor) if swap else old
    scale = _integer(edit.get("torque",100),LOW,MAX_TORQUE_PERCENT)
    limit = _integer(edit.get("limiter",motor["limiter"]),motor["minRpm"],motor["maxRpm"])
    boost = _integer(edit.get("boost",100),LOW,motor["maxBoost"])
    if "boost" in edit and not motor["gates"]:
        raise ValueError("This engine has no wastegate")
    curve = _torque(donor["power.lut"],scale,edit.get("points",{}))
    if "clutch" in edit:
        if edit["clutch"] is not True or not swap or not _clutch(data) or not (capacity := _clutch(donor)):
            raise ValueError("Choose a donor with clutch data")
        physics._set(data,"drivetrain","CLUTCH","MAX_TORQUE",f"{capacity:g}")
    if swap:
        # Only known AC files transfer. A naturally aspirated donor also removes
        # any stale turbo controllers on the recipient.
        for key in list(data):
            if key in FILES or CONTROLLER.fullmatch(key):
                del data[key]
        data.update((k,v) for k,v in donor.items() if k in FILES or CONTROLLER.fullmatch(k))
    data["power.lut"] = curve
    if limit!=motor["limiter"]:
        physics._set(data,"engine","ENGINE_DATA","LIMITER",limit)
    if swap or limit!=old["limiter"]:
        _shift(data,old["limiter"],limit)
        if "setup.ini" in data:
            data["setup.ini"] = re.sub(rb"(?ims)^[ \t]*\[ENGINE_LIMITER\].*?(?=^[ \t]*\[|\Z)",b"",data["setup.ini"])
    if boost!=100:
        cfg = physics.ini(data,"engine")
        for section in cfg.sections():
            if re.fullmatch("TURBO_[0-9]+",section):
                value = cfg.getfloat(section,"WASTEGATE")*boost/100
                physics._set(data,"engine",section,"WASTEGATE",f"{value:.10g}")
