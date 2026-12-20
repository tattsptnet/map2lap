"""Driver aids, pedal response and optional CSP torque scaling for the staged Garage car."""
import configparser
import math
import re

from app import csp, garagephysics as physics, garagetransmission

AIDS = {"tc": "TRACTION_CONTROL", "abs": "ABS"}
# Most common complete single-threshold configurations in the stock AC cars.
# These initial settings work without installing a particular source or LUT.
RETROFIT = {"tc": dict(slip=.10,hz=180,minimum=30), "abs": dict(slip=.11,hz=250)}


def _aid(data, key):
    """Read one factory assist and its optional slip LUT. Pure."""
    electronics = physics.ini(data, "electronics")
    section = electronics["ABS_V2" if key == "abs" and "ABS_V2" in electronics else AIDS[key]]
    if section.getint("PRESENT", 0) <= 0:
        raise ValueError("Driver aid unavailable")
    curve = section.get("CURVE", "").lower()
    if curve and (not re.fullmatch(r"[a-z0-9_-]+\.lut", curve) or not data.get(curve)):
        raise ValueError("Missing driver aid curve")
    values = dict(hz=int(section["RATE_HZ"]), slip=physics._number(section["SLIP_RATIO_LIMIT"]),
                  minimum=int(section["MIN_SPEED_KMH"]) if key == "tc" else None, levels=bool(curve))
    if section.name == "ABS_V2":
        values["channels"] = int(section["CHANNELS"])
    return values, curve


def describe(data):
    """Expose only installed aids with complete data and the base pedal curve. Pure."""
    result = {}
    for key in AIDS:
        try:
            result[key] = _aid(data, key)[0]
        except (ValueError, KeyError, configparser.Error, OverflowError):
            result[key] = None
    try:
        lines = (line.partition(b";")[0].strip() for line in data.get("throttle.lut", b"").splitlines())
        points = [list(map(physics._number, line.split(b"|"))) for line in lines if line]
        if points and all(len(point) == 2 for point in points):
            result["pedal"] = points
    except ValueError:
        pass
    return result


# Editor limits cover the installed cars' rates and slip tables. Zero allows TC from launch.
RANGES = {"tc": {"hz": (55,667), "minimum": (0,50), "slip": (.04,.35)},
          "abs": {"hz": (150,333), "slip": (.06,.22)}}


def _fit(data, donor, key, setup, off):
    """Apply one assist, keeping multi-level AC curves unless fixed slip was explicitly selected."""
    if not isinstance(setup,dict) or setup.keys()-RANGES[key].keys() or type(off) is not bool:
        raise ValueError("Invalid driver aid settings")
    for field,value in setup.items():
        low,high = RANGES[key][field]
        if type(value) not in (int,float) or not low <= value <= high or (field != "slip" and type(value) is not int):
            raise ValueError("Driver aid setting out of range")
    try:
        values, curve = (RETROFIT[key].copy(), "") if donor is None else _aid(donor, key)
    except (ValueError, KeyError, configparser.Error, OverflowError) as exc:
        raise ValueError("Select an available "+AIDS[key]+" source") from exc
    values.update(setup)
    section = "ABS_V2" if "channels" in values else AIDS[key]
    if "slip" in setup:
        curve = ""
    if curve and donor is not data:
        name = "m2l_"+key+".lut"
        if name in data:
            raise ValueError("Existing assist curve uses "+name)
        data[name] = donor[curve]
        curve = name
    sections = ["ABS","ABS_V2"] if key == "abs" else [section]
    raw = garagetransmission._remove(data.get("electronics.ini", b""), sections)
    enabled = int(not off)
    fields = f"\n[{section}]\nPRESENT={enabled}\nACTIVE={enabled}\nCURVE={curve}\n"
    fields += f"SLIP_RATIO_LIMIT={values['slip']}\nRATE_HZ={values['hz']}\n"
    if key == "tc":
        fields += f"MIN_SPEED_KMH={values['minimum']}\n"
    if "channels" in values:
        fields += f"CHANNELS={values['channels']}\n"
    data["electronics.ini"] = raw + fields.encode("ascii")


def _pedal(data, midpoint):
    """Map 0–100% pedal to throttle with a power curve pinned at idle, half and full input."""
    if type(midpoint) is not int or not 10 <= midpoint <= 90:
        raise ValueError("Invalid pedal response")
    exponent = math.log(midpoint/100, .5)
    lut = "".join(f"{x}|{100*(x/100)**exponent:.6g}\n" for x in range(0, 101, 10)).encode()
    engine = physics.ini(data, "engine")
    if "THROTTLE_RESPONSE" in engine:
        if engine.get("THROTTLE_RESPONSE", "LUT", fallback="").lower() != "throttle_max.lut":
            raise ValueError("Unsupported variable throttle map")
        data["throttle_max.lut"] = lut
    data["throttle.lut"] = lut


def gear_support(ac, data):
    """Return a reason when the car cannot safely use the CSP physics script."""
    if any(name.lower() == "script.lua" for name in data):
        return "This car already has a physics script."
    try:
        if physics.ini(data, "car")["HEADER"]["VERSION"] not in ("1", "2"):
            return "Unsupported car physics version."
    except (KeyError, configparser.Error, ValueError):
        return "Missing car physics version."
    patch = csp.inspect(ac)
    if not patch.get("enabled") or tuple(map(int, re.findall(r"\d+", patch.get("version") or "")[:3])) < (0,1,77):
        return "Gear limits require active CSP 0.1.77 or newer."


def _limits(ac, data, gears):
    """Scale the fitted base torque map per forward gear, after the engine and gearbox edits."""
    count = physics.ini(data, "drivetrain").getint("GEARS", "COUNT")
    if (not isinstance(gears, list) or len(gears) != count or
            any(type(n) is not int or not 1 <= n <= 100 for n in gears)):
        raise ValueError("Choose a torque percentage for each forward gear")
    if min(gears) == 100:
        return
    if reason := gear_support(ac, data):
        raise ValueError(reason)
    version = physics.ini(data, "car")["HEADER"]["VERSION"]
    physics._set(data, "car", "HEADER", "VERSION", "extended-"+version)
    # CSP's physics gear index starts with reverse at 0 and neutral at 1.
    # NaN releases the override so stock gears retain AC's own interpolation.
    scales = ", ".join(str(n/100) for n in gears)
    data["script.lua"] = f"""local state = ac.accessCarPhysics()
local base = ac.DataLUT11.carData(car.index, 'power.lut')
local scale = {{{scales}}}
local stock = 0/0
function script.update(dt)
  local factor = scale[state.gear - 1]
  if factor and factor < 1 and state.rpm > 0 then
    ac.overrideEngineTorque(base:get(state.rpm) * factor)
  else
    ac.overrideEngineTorque(stock)
  end
end
""".encode()


def apply(ac, data, edit, load):
    """Apply selected controls independently of engine and gearbox sources."""
    fields = {key+suffix for key in AIDS for suffix in ("","Setup","Off")}
    if not isinstance(edit, dict) or not edit or edit.keys()-fields-{"pedal", "gears"}:
        raise ValueError("Invalid driver controls")
    for key in AIDS:
        if key in edit or key+"Setup" in edit or key+"Off" in edit:
            # True stores a standalone retrofit, a string identifies a local car.
            donor = data
            if key in edit:
                donor = None if edit[key] is True else load(edit[key])
            _fit(data, donor, key, edit.get(key+"Setup",{}), edit.get(key+"Off",False))
    if "pedal" in edit:
        _pedal(data, edit["pedal"])
    if "gears" in edit:
        _limits(ac, data, edit["gears"])
