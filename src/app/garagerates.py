"""Spring, damper and anti-roll bar choices from the installed cars."""
import math

from app import garagephysics as physics, garagesuspension as suspension, garagetuning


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
    for key, field, sign in (("compression","BUMPSTOP_UP",1), ("rebound","BUMPSTOP_DN",-1)):
        try:
            extra[key] = 1000*(physics._number(section["ROD_LENGTH"])+sign*physics._number(cfg[axle][field]))
        except (ValueError, KeyError):
            pass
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
    sprung = mass - sum(garagetuning.unsprung(cfg[a]) for a in suspension.AXLES.values())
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


def _scaled(row, factor):
    """Scale factory and all setup clicks together to retain their indices. Pure."""
    return dict(rate=row["rate"]*factor, steps=[v*factor for v in row["steps"]])


def _support(target, source, ratio):
    """Keep the softest donor click within the recipient's native support range. Pure."""
    low = min([source["rate"], *source["steps"]])
    floor = min([target["rate"], *target["steps"]])
    return max(ratio, floor/low) if low > 0 else ratio


def _spring_floor(target, requested, drop):
    """Allow softer fixed wheel springs within the dry double-load stroke. Pure."""
    stock = target["rate"]
    if target["steps"] or target["central"] or target["auxiliary"] or requested >= stock:
        return min([stock, *target["steps"]])
    stroke = target.get("compression", 0)-drop
    packer = target.get("travel", {}).get("PACKER_RANGE", {}).get("rate", 0)
    # The load check uses twice the static load per side, i.e. the
    # sprung axle weight. Retain the native floor if travel is unknown.
    load = target["mass"]*9.81
    reserve = min(stroke, packer)-load/stock
    if reserve <= 0:
        return stock
    # Compress excess deflection smoothly into the available stroke.
    # This preserves the ordering of soft donors without a shared hard cutoff.
    extra = load/requested-load/stock
    return load/(load/stock+reserve*extra/(reserve+extra))


def _wheel_spring(target, source, ratio, drop):
    """Fit the donor click range between available support and the on-stop rate. Pure."""
    low = min([source["rate"], *source["steps"]])
    floor = _spring_floor(target, low*ratio, drop)
    factor = max(ratio, floor/low)
    stop = target.get("travel", {}).get("BUMP_STOP_RATE", {}).get("rate", 0)
    if stop > 0:
        # Conservative tuning policy: the main spring alone should not be
        # stiffer than the car's own spring and stop working in parallel.
        ceiling = max([target["rate"]+stop, *target["steps"]])
        high = max([source["rate"], *source["steps"]])
        if high*factor > ceiling:
            factor = ceiling/high
            if low*factor < floor and high > low:
                # A wider donor range needs compression to keep distinct clicks.
                def fit(rate):
                    return floor+(rate-low)*(ceiling-floor)/(high-low)
                return dict(rate=fit(source["rate"]), steps=[fit(v) for v in source["steps"]]), True
    return _scaled(source, factor), factor != ratio


def _travel(target, source, ratio):
    """Fit the donor packer scale to the receiving axle's usable length in mm. Pure."""
    result = {}
    for key, row in source["travel"].items():
        stock = target["travel"].get(key)
        if not stock:
            continue
        if key == "PACKER_RANGE":
            # Use the same fraction of this car's packer range. A long donor
            # rod can put the stop beyond the recipient's compression limit.
            end = max([stock["rate"], *stock["steps"]])
            span = max([row["rate"], *row["steps"]])
            if target.get("compression", 0) > 0:
                end = min(end, target["compression"])
            if span <= 0 or end <= 0:
                continue
            factor = end/span
        else:
            factor = _support(stock, row, ratio)
        result[key] = _scaled(row, factor)
    return result


def _damping_factor(mass_ratio, fitted, reference):
    """Keep the donor damping ratio c / (2 sqrt(k m)) for the fitted spring. Pure."""
    return math.sqrt(mass_ratio*fitted/reference) if reference > 0 else mass_ratio


def adapt(target, source, drop=0):
    """Fit a donor kit to the receiver's sprung mass, spring range and stops. Pure."""
    ratio = target["mass"]/source["mass"]
    result, limited = _wheel_spring(target, source, ratio, drop)
    result.update(progressive=source["progressive"]*result["rate"]/source["rate"],
                  central=target["central"], auxiliary=target["auxiliary"], supportLimited=limited)
    if "bars" in target and "bars" in source:
        result["bars"] = _scaled(source["bars"], ratio)
    if "dampers" in target and "dampers" in source:
        damping = _damping_factor(ratio, result["rate"], source["rate"])
        result["dampers"] = {field:_scaled(row, damping) for field,row in source["dampers"].items()}
        result["thresholds"] = source["thresholds"]
    if "travel" in target and "travel" in source:
        travel = _travel(target, source, ratio)
        if travel:
            result["travel"] = travel
    if "heave" in target and "heave" in source:
        centre = source["heave"]["SPRING_RATE"]
        spring = _support(target["heave"]["SPRING_RATE"], centre, ratio)
        damping = _damping_factor(ratio, centre["rate"]*spring, centre["rate"])
        result["heave"] = {k:_scaled(v, spring if k=="SPRING_RATE" else damping)
                           for k,v in source["heave"].items()}
        result["heaveSpeeds"] = source["heaveSpeeds"]
        result["heaveProgression"] = source["heaveProgression"]*spring
    return result


def options(stock, source, drop, dynamics=None):
    """Fit one axle and attach the same adjustment ranges used on export. Pure."""
    fitted = stock
    if source is not None:
        target = stock
        if stock.get("compression", 0) > drop > 0:
            target = dict(stock, compression=stock["compression"]-drop)
        fitted = adapt(stock, source, max(0, drop))
        if target is not stock and "travel" in fitted:
            fitted["travel"] = _travel(target, source, stock["mass"]/source["mass"])
    return dict(fitted, tuning=garagetuning.tuning(stock, fitted, drop, dynamics))


def _position(fitted, kind, field, fraction):
    """Resolve a saved slider position against local axle data. Pure."""
    key = "HEAVE_"+field if kind=="heave" else field
    span = fitted["tuning"].get(key)
    if not span or type(fraction) not in (int,float) or not 0 <= fraction <= 1:
        raise ValueError("Invalid suspension tuning position")
    return span["min"] + fraction*(span["max"]-span["min"])


def _pin(data, section, field, value, controls):
    """Pin one chosen coefficient without letting stock setup limits override it."""
    physics._set(data, "suspensions", section, field, f"{value:.8f}")
    suspension.remove_setup(data, controls)


def _rate(row, step):
    """Resolve a factory setting or a validated click index. Pure."""
    if step is None:
        return row["rate"]
    if type(step) is not int or not 0 <= step < len(row["steps"]):
        raise ValueError("Choose an available setup step")
    return row["steps"][step]


def _multi(data, kind, section, suffix, fitted, edit, donor, wheel_rate):
    """Apply each adjustable control and keep the original stops and hard points."""
    steps = edit.get("steps",{})
    rows = fitted.get(kind)
    tune = edit.get("tune", {})
    if (not rows or not isinstance(steps,dict) or steps.keys()-rows.keys()
            or tune.keys()-rows.keys() or tune.keys() & steps.keys()
            or None in steps.values() or (not steps and not tune and not donor)):
        raise ValueError("Invalid suspension settings")
    def selected(field):
        if field in tune:
            return _position(fitted, kind, field, tune[field])
        return _rate(rows[field],steps.get(field))

    # The catalogue pairs each damper with its own factory spring. In a
    # mixed kit use the wheel rate already written by the spring pass.
    damping = 1
    if donor and kind == "dampers":
        damping = _damping_factor(1, wheel_rate, fitted["rate"])
    if donor and kind == "heave":
        spring = rows["SPRING_RATE"]
        damping = _damping_factor(1, selected("SPRING_RATE"), spring["rate"])
    for field in rows:
        if donor or field in steps or field in tune:
            value = selected(field)
            if field in DAMPERS:
                value *= damping
            elif field == "PACKER_RANGE":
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


def _write(data, kind, key, stock, fitted, edit, donor, wheel_rate):
    """Write the selected component only, retaining the receiving suspension layout."""
    axle = suspension.AXLES[key]
    central = stock["central"] or kind=="heave"
    section = "HEAVE_"+axle if central else axle
    suffix = ("H" if central else "[LR]")+key
    if kind in ("dampers","travel","heave"):
        _multi(data,kind,section,suffix,fitted,edit,donor,wheel_rate)
        return
    field = "ARB" if kind=="bars" else "SPRING_RATE"
    if "tune" in edit:
        if set(edit["tune"]) != {field} or "step" in edit:
            raise ValueError("Invalid suspension adjustment")
        rate = _position(fitted,kind,field,edit["tune"][field])
    elif ("step" in edit and edit["step"] is None) or ("step" not in edit and not donor):
        raise ValueError("Choose a setup step")
    elif kind == "bars":
        if "bars" not in fitted:
            raise ValueError("Missing anti-roll bar data")
        rate = _rate(fitted["bars"],edit.get("step"))
    else:
        rate = _rate(fitted,edit.get("step"))
    if kind == "bars":
        _pin(data,"ARB",axle,rate*1000,"ARB_"+axle)
        return
    _pin(data,section,"SPRING_RATE",rate*1000,"SPRING_RATE_"+suffix)
    if "PROGRESSIVE_SPRING_RATE" in physics.ini(data,"suspensions")[section] or fitted["progressive"]:
        _pin(data,section,"PROGRESSIVE_SPRING_RATE",fitted["progressive"],None)


def apply(data, choices, model, load, kind="springs", stance=None, original=None):
    """Resolve local clicks and normalised controls before writing one component."""
    if (kind not in KINDS or not isinstance(choices,dict)
            or not choices or choices.keys()-suspension.AXLES.keys()):
        raise ValueError("Choose a suspension component and axle")
    target = original or describe(data)
    current = describe(data) if kind=="dampers" else target
    step = "step" if kind in ("springs","bars") else "steps"
    for key, edit in choices.items():
        if (not isinstance(edit,dict) or edit.keys()-{"source",step,"tune"}
                or not isinstance(edit.get("source"),str) or not edit["source"]
                or "tune" in edit and (not isinstance(edit["tune"],dict) or not edit["tune"])):
            raise ValueError("Invalid suspension selection")
        stock = target[key]
        donor = edit["source"] != model
        source = describe(load(edit["source"]))[key] if donor else None
        drop = -(stance or {}).get(key, {}).get("height", 0)
        fitted = options(stock, source, drop)
        _write(data,kind,key,stock,fitted,edit,donor,current[key]["rate"])
