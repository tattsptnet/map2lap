"""Spring, damper and anti-roll bar choices from the installed cars."""
import math
import re

from app import garagephysics as physics, garagesuspension as suspension


def _unsprung(section):
    """Unsprung mass of the complete axle from AC's hub definition. Pure."""
    hub = physics._number(section["HUB_MASS"])
    if hub < 0:
        raise ValueError("Invalid hub mass")
    if section["TYPE"] == "AXLE":
        return hub
    # AC includes one fifth of a strut hub in the sprung assembly. DWB
    # supplies the unsprung mass per corner, AXLE for the whole beam.
    return 2 * hub * {"DWB": 1, "STRUT": .8}[section["TYPE"]]


def _steps(setup, sections, *, allow_zero=False):
    """Read symmetric AC wheel-rate steps. A factory rate can fall between clicks. Pure."""
    if not all(suspension._adjustable(setup, section) for section in sections):
        return []
    ranges = {tuple(physics._number(setup[key][field]) for field in ("MIN","MAX","STEP")) for key in sections}
    if len(ranges) != 1:
        return []
    low, high, step = ranges.pop()
    # Limit catalogue size for malformed third-party setup files.
    if low < 0 or (low == 0 and not allow_zero) or (high-low)/step > 1000:
        return []
    return [low+i*step for i in range(math.floor((high-low)/step+1e-8)+1)]


DAMPERS = ("DAMP_BUMP","DAMP_REBOUND","DAMP_FAST_BUMP","DAMP_FAST_REBOUND")
THRESHOLDS = ("DAMP_FAST_BUMPTHRESHOLD","DAMP_FAST_REBOUNDTHRESHOLD")


KINDS = ("springs", "dampers", "bars", "travel", "heave")


def _control(section, field, setup, corners, factor=1):
    """Convert INI values to the units used by the AC setup controls. Pure."""
    rate = physics._number(section[field])*factor
    steps = _steps(setup,[field+"_"+c for c in corners],allow_zero=field!="SPRING_RATE")
    return dict(rate=rate,steps=steps)


def _damping(section, setup, corners):
    """Read paired damper curves and their transition speeds. Pure."""
    if not all(section.get(field) for field in DAMPERS+THRESHOLDS):
        return None
    rates = {field:_control(section,field,setup,corners) for field in DAMPERS}
    speeds = {field:physics._number(section[field]) for field in THRESHOLDS}
    if min(*speeds.values(),*(v["rate"] for v in rates.values())) >= 0:
        return rates, speeds


def _extra_rates(cfg, setup, axle, section, corners):
    """Read independent controls and optional parallel heave hardware. Pure."""
    extra = {}
    if cfg.has_option("ARB",axle):
        rate = physics._number(cfg["ARB"][axle])
        steps = _steps(setup, ["ARB_"+axle], allow_zero=True)
        if rate >= 0:
            extra["bars"] = dict(rate=rate/1000,steps=[v/1000 for v in steps])
    if damping := _damping(section,setup,corners):
        extra["dampers"], extra["thresholds"] = damping
    # Setup uses mm and N/mm. The suspension file stores metres and N/m.
    travel = {}
    for field,factor in (("PACKER_RANGE",1000),("BUMP_STOP_RATE",.001)):
        try:
            travel[field] = _control(section,field,setup,corners,factor)
        except (KeyError,ValueError):
            # Some files give a range of possible lengths instead of one measurement.
            continue
    if travel:
        extra["travel"] = travel
    if len(corners)==2 and "HEAVE_"+axle in cfg:
        centre = cfg["HEAVE_"+axle]
        middle = ["H"+axle[0]]
        if centre.get("SPRING_RATE") and (damping := _damping(centre,setup,middle)):
            extra["heave"], extra["heaveSpeeds"] = damping
            extra["heave"]["SPRING_RATE"] = _control(centre,"SPRING_RATE",setup,middle,.001)
            extra["heaveProgression"] = physics._number(centre.get("PROGRESSIVE_SPRING_RATE") or 0)
    return extra


def describe(data):
    """Extract the working spring and sprung mass per axle from one local car. Pure."""
    cfg = physics.ini(data, "suspensions")
    setup = suspension.read_setup(data)
    mass = physics._number(physics.ini(data,"car")["BASIC"]["TOTALMASS"])
    sprung = mass - sum(_unsprung(cfg[a]) for a in suspension.AXLES.values())
    front = physics._number(cfg["BASIC"]["CG_LOCATION"])
    if not 0 < front < 1 or sprung <= 0:
        raise ValueError("Invalid sprung mass")
    result = {}
    for key, axle in suspension.AXLES.items():
        central = physics._number(cfg[axle]["SPRING_RATE"]) == 0
        section = cfg["HEAVE_"+axle if central else axle]
        rate = physics._number(section["SPRING_RATE"])/1000
        progressive = physics._number(section.get("PROGRESSIVE_SPRING_RATE") or 0)
        if rate <= 0 or progressive < 0:
            raise ValueError("Invalid spring rate")
        corners = ["H"+key] if central else ["L"+key,"R"+key]
        result[key] = dict(mass=sprung*(front if key=="F" else 1-front), rate=rate,
                           progressive=progressive, steps=_steps(setup,["SPRING_RATE_"+c for c in corners]), central=central,
                           auxiliary=not central and "HEAVE_"+axle in cfg,
                           **_extra_rates(cfg,setup,axle,section,corners))
    return result


def adapt(target, source):
    """Preserve donor rate per sprung kg, including progression at equal travel. Pure."""
    ratio = target["mass"]/source["mass"]
    def scale(row):
        return dict(rate=row["rate"]*ratio, steps=[v*ratio for v in row["steps"]])

    result = dict(**scale(source), progressive=source["progressive"]*ratio,
                  central=source["central"], auxiliary=source["auxiliary"])
    if "bars" in target and "bars" in source:
        result["bars"] = scale(source["bars"])
    if "dampers" in target and "dampers" in source:
        result["dampers"] = {field:scale(row) for field,row in source["dampers"].items()}
        # Scale force at equal shaft velocity. The transition speeds are in m/s.
        result["thresholds"] = source["thresholds"]
    if "travel" in target and "travel" in source:
        # Packer clearance is a length. Only the stop rate scales with mass.
        result["travel"] = {k:scale(v) if k=="BUMP_STOP_RATE" else v
                            for k,v in source["travel"].items() if k in target["travel"]}
    if "heave" in target and "heave" in source:
        result["heave"] = {k:scale(v) for k,v in source["heave"].items()}
        result["heaveSpeeds"] = source["heaveSpeeds"]
        result["heaveProgression"] = source["heaveProgression"]*ratio
    return result


def _pin(data, section, field, value, controls):
    """Pin one chosen coefficient without letting stock setup limits override it."""
    physics._set(data, "suspensions", section, field, f"{value:.8f}")
    if controls and "setup.ini" in data:
        pattern = rf"(?ims)^[ \t]*\[{controls}\].*?(?=^[ \t]*\[|\Z)"
        data["setup.ini"] = re.sub(pattern.encode(), b"", data["setup.ini"])


def _rate(row, step):
    """Resolve a factory setting or a validated click index. Pure."""
    if step is None:
        return row["rate"]
    if type(step) is not int or not 0 <= step < len(row["steps"]):
        raise ValueError("Choose an available setup step")
    return row["steps"][step]


def _multi(data, kind, section, suffix, fitted, edit, donor):
    """Apply each adjustable control and keep the original stops and hard points."""
    steps = edit.get("steps",{})
    rows = fitted.get(kind)
    if (not rows or not isinstance(steps,dict) or steps.keys()-rows.keys()
            or None in steps.values() or (not steps and not donor)):
        raise ValueError("Invalid suspension settings")
    for field,row in rows.items():
        if donor or field in steps:
            value = _rate(row,steps.get(field))
            if field == "PACKER_RANGE":
                value /= 1000
            elif field in ("BUMP_STOP_RATE","SPRING_RATE"):
                value *= 1000
            _pin(data,section,field,value,field+"_"+suffix)
    if donor and kind in ("dampers","heave"):
        speeds = fitted["heaveSpeeds" if kind=="heave" else "thresholds"]
        for field,value in speeds.items():
            _pin(data,section,field,value,None)
        if kind == "heave":
            _pin(data,section,"PROGRESSIVE_SPRING_RATE",fitted["heaveProgression"],None)


def _write(data, kind, key, stock, fitted, edit, donor):
    """Write the selected component only, retaining the receiving suspension layout."""
    axle = suspension.AXLES[key]
    central = stock["central"] or kind=="heave"
    section = "HEAVE_"+axle if central else axle
    suffix = ("H" if central else "[LR]")+key
    if kind in ("dampers","travel","heave"):
        _multi(data,kind,section,suffix,fitted,edit,donor)
        return
    if ("step" in edit and edit["step"] is None) or ("step" not in edit and not donor):
        raise ValueError("Choose a setup step")
    if kind == "bars":
        if "bars" not in fitted:
            raise ValueError("Missing anti-roll bar data")
        rate = _rate(fitted["bars"],edit.get("step"))
        _pin(data,"ARB",axle,rate*1000,"ARB_"+axle)
        return
    rate = _rate(fitted,edit.get("step"))
    _pin(data,section,"SPRING_RATE",rate*1000,"SPRING_RATE_"+suffix)
    if "PROGRESSIVE_SPRING_RATE" in physics.ini(data,"suspensions")[section] or fitted["progressive"]:
        _pin(data,section,"PROGRESSIVE_SPRING_RATE",fitted["progressive"],None)


def apply(data, choices, model, load, kind="springs"):
    """Resolve each donor on export. Accept only source IDs and discrete step indices."""
    if (kind not in KINDS or not isinstance(choices,dict)
            or not choices or choices.keys()-suspension.AXLES.keys()):
        raise ValueError("Choose a suspension component and axle")
    target = describe(data)
    step = "step" if kind in ("springs","bars") else "steps"
    for key, edit in choices.items():
        if (not isinstance(edit,dict) or set(edit) not in ({"source"},{"source",step})
                or not isinstance(edit["source"],str) or not edit["source"]):
            raise ValueError("Invalid suspension selection")
        stock = target[key]
        donor = edit["source"] != model
        source = describe(load(edit["source"]))[key] if donor else stock
        _write(data,kind,key,stock,adapt(stock,source),edit,donor)
