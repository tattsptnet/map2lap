"""Editable suspension ranges and dry suspension tuning suggestions."""
import configparser
import math

from app import garagephysics as physics


def unsprung(section):
    """Unsprung mass of the complete axle from AC's hub definition. Pure."""
    hub = physics._number(section["HUB_MASS"])
    if hub < 0:
        raise ValueError("Invalid hub mass")
    if section["TYPE"] == "AXLE":
        return hub
    # AC includes one fifth of a strut hub in the sprung assembly. DWB
    # supplies the unsprung mass per corner, AXLE for the whole beam.
    return 2 * hub * {"DWB": 1, "STRUT": .8}[section["TYPE"]]


def dynamics(data, stock, drops):
    """Read the selected tyre pair and estimate CG height with axle drops in mm. Pure."""
    try:
        cfg = physics.ini(data, "suspensions")
        tyres = physics.ini(data, "tyres")
        index = tyres.getint("COMPOUND_DEFAULT", "INDEX", fallback=0)
        mass = physics._number(physics.ini(data, "car")["BASIC"]["TOTALMASS"])
        wheelbase = physics._number(cfg["BASIC"]["WHEELBASE"])
        front = physics._number(cfg["BASIC"]["CG_LOCATION"])
        if not (0 < front < 1 and mass > 0 and wheelbase > 0):
            return {}
        result = {}
        height = 0
        for key, axle, share in (("F", "FRONT", front), ("R", "REAR", 1-front)):
            tyre = tyres[axle + ("_"+str(index) if index else "")]
            # BASEY is the wheel centre relative to the body CG at design
            # height. Loaded tyre deflection and the actual pitch are unknown.
            radius = physics._number(tyre["RADIUS"])
            if radius <= 0:
                return {}
            height += share*(radius-physics._number(cfg[axle]["BASEY"])-drops.get(key, 0)/1000)
            result[key] = dict(axle=key, wheelbase=wheelbase, totalMass=mass,
                               unsprung=unsprung(cfg[axle])/2, tyreRate=physics._number(tyre["RATE"]),
                               tyreDamp=physics._number(tyre["DAMP"]))
        return {key:dict(row, cgHeight=height) for key, row in result.items()
                if key in stock and height > 0 and row["unsprung"] > 0
                and row["tyreRate"] > 0 and row["tyreDamp"] >= 0}
    except (KeyError, ValueError, configparser.Error):
        return {}


# Tuning targets, not AC limits. Approximate lower quartile, median and upper
# quartile of the 356 original axles' linear ride frequencies (Hz) and damping
# relative to critical. A softer fast branch leaves the wheel free over bumps.
# Dry heave does not model roll, aero load, progression or damper blow-off.
_FREQUENCY = (2.0, 2.5, 3.2)
_DAMPING = {
    "DAMP_BUMP": (.45, .60, .82),
    "DAMP_REBOUND": (.75, .89, 1.07),
    "DAMP_FAST_BUMP": (.20, .28, .33),
    "DAMP_FAST_REBOUND": (.36, .47, .58),
}
_PROFILES = ("street", "sport", "race")
# Same catalogue quartiles for a fast wheel input with body held still.
# Include the tyre damper when computing the wheel's damping ratio.
_WHEEL_DAMPING = {
    "DAMP_FAST_BUMP": (.24, .30, .38),
    "DAMP_FAST_REBOUND": (.37, .48, .63),
}


def _range(row, low, high, targets):
    """Include the fitted component's factory setting and all its AC clicks. Pure."""
    values = [row["rate"], *row["steps"], *targets]
    return dict(min=min(low, *values), max=max(high, *values),
                street=targets[0], sport=targets[1], race=targets[2])


def _springs(stock, drop, rate):
    """Find total axle rates in N/mm for the available dry suspension travel. Pure."""
    mass = stock["mass"]
    force = mass*9.81
    up = stock["compression"]-drop if "compression" in stock else math.inf
    down = stock["rebound"]-drop if "rebound" in stock else 0
    # Keep manual exploration within half to twice the installed rate before
    # adding native clicks. Avoid static bottoming or extension where possible.
    # An extreme ride height can leave no feasible range. Keep the existing
    # setup available and let the load check flag the mechanical limit.
    support = force/up if up > 0 else math.inf
    low = max(rate/2, support)
    high = min(rate*2, force/down) if down > 0 else rate*2
    if low >= high:
        nearest = rate*2 if low >= rate*2 else rate/2
        return rate/2, rate*2, [nearest]*3
    # Split the difference on a ratio scale between the fitted hardware and
    # the profile's k = m (2πf)^2. Allow 1.5 to 2 static loads before hitting
    # the end of compression. The race target uses the Garage double-load check.
    per_hz = math.sqrt(rate*mass/1000)*math.tau
    targets = [max(hz*per_hz, load*support) for hz, load in zip(_FREQUENCY, (1.5, 1.75, 2))]
    # Keep the profiles apart even on short strokes. Leave 10% of the
    # available rate span before the point of static top-out for rebound.
    ceiling = high - .1*(high-low) if down > 0 and high < rate*2 else high
    start, end = min(low, targets[0]), max(ceiling, targets[-1])
    if start < low or end > ceiling:
        targets = [low+(k-start)*(ceiling-low)/(end-start) for k in targets]
    return low, high, targets


def _dampers(result, rows, prefix, mass, rate, targets, fraction):
    """Share total critical damping between wheel and heave units by stiffness. Pure."""
    critical = 2*math.sqrt(mass*rate*1000)
    for name, ratios in _DAMPING.items():
        if name not in rows:
            continue
        row = rows[name]
        # Halfway between the damper's fitted damping ratio and the profile.
        # The result already includes the profile spring change.
        values = [row["rate"]]*3
        if fraction:
            values = [(.5*row["rate"] + .5*ratio*critical*fraction)*math.sqrt(k/rate)
                      for k, ratio in zip(targets, ratios)]
        upper = max(critical*(fraction or 1), 2*row["rate"])
        result[prefix+name] = _range(row, row["rate"]/2, upper, values)


def _complete(data):
    """Check optional load and tyre inputs before modifying a profile. Pure."""
    if not data or data.get("axle") not in ("F", "R"):
        return False
    for field in ("wheelbase", "totalMass", "cgHeight", "unsprung", "tyreRate",
                  "tyreDamp", "accelG", "brakeG"):
        value = data.get(field, 1 if field in ("accelG", "brakeG") else None)
        if type(value) not in (int, float) or not math.isfinite(value) or value < 0:
            return False
        if not value and field not in ("tyreDamp", "accelG", "brakeG"):
            return False
    return True


def _transfer(stock, fitted, drop, data, low, high, targets):
    """Reserve travel for opposite longitudinal load cases, in axle N/mm. Pure."""
    up = stock.get("compression", 0)-drop
    if up <= 0 or "compression" not in stock:
        return targets
    travel = fitted.get("travel", {})
    packer = travel.get("PACKER_RANGE", {}).get("rate", 0)
    free = up
    if packer > 0 and travel.get("BUMP_STOP_RATE", {}).get("rate", 0) > 0:
        free = min(up, packer)
    # A level-road 1 g comparison in each direction unless specific load
    # cases were supplied. No claim about power, grip or achievable g.
    transfer = data["totalMass"]*9.81*data["cgHeight"]/data["wheelbase"]
    gain, loss = data.get("accelG", 1), data.get("brakeG", 1)
    if data["axle"] == "F":
        gain, loss = loss, gain
    weight = stock["mass"]*9.81
    # Aim to retain the previous bump allowance before engaging the packer.
    # Only the mechanical stroke limits the feasible range.
    desired = [max(k, (weight*load+transfer*gain)/free)
               for k, load in zip(targets, (1.5, 1.75, 2))]
    down = stock["rebound"]-drop if "rebound" in stock else 0
    if down > 0:
        high = min(high, (weight-transfer*loss)/down)
    minimum = max(low, (weight+transfer*gain)/up)
    if minimum >= high:
        # The opposing demands conflict. Move halfway towards the closer
        # limit so improving one direction cannot consume the last reserve
        # at the other end. This omits anti-dive and anti-squat geometry.
        return [(k+min(minimum, max(high, k)))/2 for k in targets]
    # As in the unloaded case, keep some room before the top-out rate.
    ceiling = high-.1*(high-minimum) if down > 0 else high
    if desired[-1] > ceiling:
        scale = (ceiling-minimum)/(desired[-1]-minimum)
        return [minimum+(k-minimum)*scale for k in desired]
    return desired


def _suggest(span, mode, value):
    """Clip the suggestion to unchanged slider limits so saved positions stay valid."""
    span[mode] = min(span["max"], max(span["min"], value))


def _wheel_control(result, prefix, fraction, data, mode, index, rate, factor):
    """Blend body motion with the fast tyre and hub response for a fitted unit."""
    # On a fast road input the tyre and the wheel spring act in parallel
    # against the unsprung mass. Remove the tyre's own damping. This omits
    # tyre pressure changes, body motion and left/right coupling.
    critical = 2*math.sqrt(data["unsprung"]*(data["tyreRate"]+rate*1000/2))
    for field in _DAMPING:
        span = result.get(prefix+field)
        if not span:
            continue
        value = span[mode]*math.sqrt(factor)
        if field in _WHEEL_DAMPING:
            wheel = max(0, _WHEEL_DAMPING[field][index]*critical-data["tyreDamp"])
            # Equal weight to both approximations. A single central unit
            # supplies both wheels, auxiliary units share by spring rate.
            value = (value+2*wheel*fraction)/2
        _suggest(span, mode, value)


def _refine(result, stock, fitted, drop, data, limits, shares):
    """Update profile values only, preserving every slider's original limits."""
    low, high, targets = limits
    tuned = _transfer(stock, fitted, drop, data, low, high, targets)
    for i, mode in enumerate(_PROFILES):
        selected = max(low, min(high, tuned[i]))
        scale = selected/targets[i]
        for prefix, share in shares.items():
            if not share:
                continue
            _suggest(result[prefix+"SPRING_RATE"], mode, selected*share)
            _wheel_control(result, prefix, share, data, mode, i, selected, scale)
        for field in ("ARB", "BUMP_STOP_RATE"):
            if field in result:
                _suggest(result[field], mode, result[field][mode]*scale)
        if packer := result.get("PACKER_RANGE"):
            sag = stock["mass"]*9.81/selected
            end = stock["compression"]-drop if "compression" in stock else 0
            if end > 0:
                _suggest(packer, mode, min(end, max(packer[mode], sag)))


def tuning(stock, fitted, drop=0, dynamics=None):
    """Return ranges and profiles per fitted field for an axle lowered by drop mm. Pure."""
    units = 1 if stock["central"] else 2
    heave = fitted.get("heave", stock.get("heave", {}))
    middle = heave.get("SPRING_RATE", {}).get("rate", 0)
    rate = units*fitted["rate"] + middle
    limits = _springs(stock, drop, rate)
    low, high, targets = limits
    result = {}
    shares = {}

    # Scale the existing distribution of stiffness, including cars with a
    # single central spring and those with a separate parallel heave assembly.
    for spring, dampers, prefix in ((fitted, fitted.get("dampers", {}), ""),
                                    (heave.get("SPRING_RATE"), heave, "HEAVE_")):
        if spring is None or (prefix and "heave" not in fitted):
            continue
        fraction = spring["rate"]/rate
        shares[prefix] = fraction
        values = [k*fraction for k in targets]
        result[prefix+"SPRING_RATE"] = _range(spring, low*fraction, high*fraction or rate, values)
        _dampers(result, dampers, prefix, stock["mass"], rate, targets, fraction)

    travel = fitted.get("travel", {})
    # Preserve the ratio of roll and on-stop support to the spring. Disabled
    # components stay off under automatic tuning but still have a manual range.
    for name, row in (("ARB", fitted.get("bars")), ("BUMP_STOP_RATE", travel.get("BUMP_STOP_RATE"))):
        if row:
            values = [row["rate"]*k/rate for k in targets]
            result[name] = _range(row, 0, max(rate/units, 2*row["rate"]), values)
    if packer := travel.get("PACKER_RANGE"):
        # Retain the fitted engagement point unless the car would rest on
        # the stop or the stop would lie outside the available stroke.
        up = stock["compression"]-drop if "compression" in stock else 0
        weight = stock["mass"]*9.81
        end = up if up > 0 else max(packer["rate"], weight/low)
        values = [min(end, max(packer["rate"], weight/k)) for k in targets]
        result["PACKER_RANGE"] = _range(packer, min(end/2, weight/high), end, values)
    if _complete(dynamics):
        _refine(result, stock, fitted, drop, dynamics, limits, shares)
    return result
