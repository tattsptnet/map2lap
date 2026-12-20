"""Original gearbox data and independent transmission edits for a staged AC car."""
import configparser
import re

from app import garageengine, garagephysics as physics


# Manual editor ranges include the factory values. They are not strength ratings.
CONTROLS = {
    "upMs": ("GEARBOX", "CHANGE_UP_TIME", 1, 1000),
    "downMs": ("GEARBOX", "CHANGE_DN_TIME", 1, 1000),
    "cutMs": ("GEARBOX", "AUTO_CUTOFF_TIME", 0, 1000),
    "clutch": ("CLUTCH", "MAX_TORQUE", 1, 5000),
    "blip": ("AUTOBLIP", "LEVEL", 0, 1),
    "upRpm": ("AUTO_SHIFTER", "UP", 1, None),
    "downRpm": ("AUTO_SHIFTER", "DOWN", 1, None),
    "final": ("GEARS", "FINAL", .5, 10),
}
# Keep the receiving car's driven wheels, differential and clutch capacity.
TRANSFER = ("GEARS", "GEARBOX", "AUTOCLUTCH", "UPSHIFT_PROFILE", "DOWNSHIFT_PROFILE",
            "AUTOBLIP", "DOWNSHIFT_PROTECTION", "AUTO_SHIFTER")
LOCKS = ("POWER", "COAST", "PRELOAD")


def _differential(drive):
    """Select the active differential section and its supported fields. Pure."""
    kind = drive["TRACTION"]["TYPE"].upper()
    if kind in ("FWD", "RWD"):
        return "DIFFERENTIAL", LOCKS
    if kind not in ("AWD", "AWD2"):
        raise ValueError("Unsupported driveline")
    axles = ["FRONT", "REAR"]
    if kind == "AWD":
        axles.append("CENTRE")
        keys = ["FRONT_SHARE"]
    else:
        keys = ["CENTRE_RAMP_TORQUE", "CENTRE_MAX_TORQUE"]
    return kind, keys + [a+"_DIFF_"+k for a in axles for k in LOCKS]


CONTROLLERS = ("ctrl_single_lock.ini", "ctrl_awd2.ini", "ctrl_awd_center_lock.ini")


def _controllers(donor):
    """Collect differential controllers and isolate their external LUTs. Pure."""
    files = {}

    def reference(match):
        name = match[2].strip().lower()
        if name.startswith(b"(") and name.endswith(b")"):
            return match[0]
        if not re.fullmatch(rb"[a-z0-9_-]+\.lut",name):
            raise ValueError("Invalid differential table")
        source = name.decode("ascii")
        if not donor.get(source):
            raise ValueError("Missing differential table")
        files["m2l_drive_"+source] = donor[source]
        return match[1]+b"m2l_drive_"+name

    for filename in CONTROLLERS:
        if filename in donor:
            files[filename] = re.sub(rb"(?im)^([ \t]*LUT[ \t]*=[ \t]*)([^;\r\n]+)",reference,donor[filename])
    return files


def _drive_available(data, diff, keys):
    """Incomplete differential data still allows a gearbox-only swap. Pure."""
    try:
        _controllers(data)
        return len(diff) == len(keys)
    except ValueError:
        return False


def _gearing_inputs(data, drive):
    """Optional catalogue inputs for comparing gear sets. Pure."""
    result = {}
    for name,file,section,key in (("mass","car","BASIC","TOTALMASS"),
                                  ("frontShare","suspensions","BASIC","CG_LOCATION"),
                                  ("motorInertia","engine","ENGINE_DATA","INERTIA")):
        try:
            result[name] = physics._number(physics.ini(data,file)[section][key])
        except (ValueError, KeyError, configparser.Error):
            continue
    try:
        result["launch"] = [physics._number(drive["AUTOCLUTCH"][k]) for k in ("MIN_RPM","MAX_RPM")]
    except (ValueError, KeyError):
        pass
    try:
        tyres = physics.ini(data,"tyres")
    except (KeyError,configparser.Error):
        return result
    grip = []
    for i in range(len(tyres)):
        suffix = "_"+str(i) if i else ""
        if "FRONT"+suffix not in tyres or "REAR"+suffix not in tyres:
            break
        try:
            grip.append([physics._number(tyres[a+suffix]["DX_REF"]) for a in ("FRONT","REAR")])
        except (ValueError, KeyError):
            # Keep indices aligned with the selected compound even on incomplete mod cars.
            grip.append(None)
    return dict(result, grip=grip)


def describe(data, *, gearing=False):
    """Return original ratios, shift controls and the active differential if supported. Pure."""
    try:
        drive = physics.ini(data, "drivetrain")
        count = drive.getint("GEARS", "COUNT")
        if not 1 <= count <= len(drive["GEARS"]):
            return None
        ratios = [physics._number(drive["GEARS"][f"GEAR_{i+1}"]) for i in range(count)]
        section, keys = _differential(drive)
        diff = {k: physics._number(drive[section][k]) for k in keys if k in drive[section]}
        values = {k: physics._number(drive[s][field]) for k,(s,field,_,_) in CONTROLS.items()
                  if drive.has_option(s, field)}
        if min(*ratios, values["final"]) <= 0 or "upMs" not in values or "downMs" not in values:
            return None
        return dict(ratios=ratios, diff=diff, driveAvailable=_drive_available(data,diff,keys),
                    drive=drive["TRACTION"]["TYPE"].upper(),
                    shifter=drive.getboolean("GEARBOX","SUPPORTS_SHIFTER",fallback=False),
                    inertia=physics._number(drive["GEARBOX"]["INERTIA"]), **values,
                    **(_gearing_inputs(data,drive) if gearing else {}))
    except (ValueError, KeyError, configparser.Error, OverflowError):
        return None


def _remove(raw, names):
    """Remove only complete named sections, preserving nonstandard AC comments. Pure."""
    pattern = rb"(?ims)^[ \t]*\[(?:" + "|".join(names).encode() + rb")\].*?(?=^[ \t]*\[|\Z)"
    return re.sub(pattern, b"", raw)


def _swap(data, donor, limit):
    """Install matching gear and assist profiles. Keep recipient auto shifting if absent on the donor."""
    src = physics.ini(donor, "drivetrain")
    sections = [s for s in TRANSFER if s != "AUTO_SHIFTER" or s in src]
    raw = _remove(data["drivetrain.ini"], sections)
    # Copy only whitelisted sections, including reverse and the complete new
    # gear count. A shorter donor must leave no recipient higher gears.
    for section in sections:
        if section in src:
            values = "".join(f"{key.upper()}={value}\n" for key,value in src[section].items())
            raw += f"\n[{section}]\n{values}".encode("latin1")
    data["drivetrain.ini"] = raw
    if "AUTO_SHIFTER" in src:
        old = physics.ini(donor,"engine").getint("ENGINE_DATA","LIMITER")
        garageengine._shift(data,old,limit)


def _fit_drive(data, donor):
    """Replace only the driven axles, differentials and their controllers."""
    box = describe(donor)
    if not box or not box["driveAvailable"]:
        raise ValueError("Incomplete drive source")
    drive = physics.ini(donor,"drivetrain")
    section, _ = _differential(drive)
    raw = _remove(data["drivetrain.ini"],["TRACTION","DIFFERENTIAL","AWD","AWD2"])
    fields = f"\n[TRACTION]\nTYPE={box['drive']}\n"
    # AC cars also carry the single-axle defaults alongside the active AWD section.
    if section != "DIFFERENTIAL" and "DIFFERENTIAL" in drive:
        fields += "[DIFFERENTIAL]\n"+"".join(f"{k}={physics._number(drive['DIFFERENTIAL'][k])}\n" for k in LOCKS)
    fields += f"[{section}]\n"+"".join(f"{k}={v}\n" for k,v in box["diff"].items())
    controllers = _controllers(donor)
    if (controllers.keys() & data.keys()) - set(CONTROLLERS):
        raise ValueError("Existing differential table name conflict")
    for filename in CONTROLLERS:
        data.pop(filename,None)
    data.update(controllers)
    data["drivetrain.ini"] = raw + fields.encode("ascii")


def _number(value, low, high):
    """Validate a numeric override in the receiving car's units. Pure."""
    if type(value) not in (int,float) or not low <= value <= high:
        raise ValueError("Transmission setting out of range")
    return value


def _tune_diff(data, changes, supported):
    """Write supported differential fields and clear only their individual setup overrides."""
    if not isinstance(changes,dict) or changes.keys()-supported.keys():
        raise ValueError("Unsupported differential control")
    section, _ = _differential(physics.ini(data,"drivetrain"))
    for key,value in changes.items():
        maximum = 100 if key == "FRONT_SHARE" else 1 if key.endswith(("POWER","COAST")) else 5000
        physics._set(data,"drivetrain",section,key,_number(value,0,maximum))
    return ["DIFF_"+k if section=="DIFFERENTIAL" else k.replace("CENTRE","CENTER") for k in changes]


def apply(data, edit, model, load):
    """Apply the gearbox after engine selection so automatic shift RPM scales exactly once."""
    if not isinstance(edit,dict) or edit.keys()-{"source","driveSource","clutchSource","diff","ratios",*CONTROLS}:
        raise ValueError("Invalid transmission selection")
    source = edit.get("source")
    if not isinstance(source,str) or not source or not describe(data):
        raise ValueError("Select an available gearbox")
    limit = physics.ini(data,"engine").getint("ENGINE_DATA","LIMITER")
    if source != model:
        donor = load(source)
        if not describe(donor):
            raise ValueError("Gearbox unavailable")
        _swap(data,donor,limit)
    if "clutchSource" in edit:
        clutch = edit["clutchSource"]
        if not isinstance(clutch,str) or not clutch or not garageengine._clutch(data):
            raise ValueError("Select an available clutch")
        capacity = garageengine._clutch(load(clutch))
        if not capacity:
            raise ValueError("Clutch unavailable")
        physics._set(data,"drivetrain","CLUTCH","MAX_TORQUE",f"{capacity:g}")
    setup = []
    drive = edit.get("driveSource",model)
    if not isinstance(drive,str) or not drive:
        raise ValueError("Select an available drive source")
    if drive != model:
        _fit_drive(data,load(drive))
        setup.extend(("(?:FRONT_|REAR_|CENTRE_|CENTER_)?DIFF_(?:POWER|COAST|PRELOAD)", "FRONT_SHARE",
                      "CENT(?:RE|ER)_(?:RAMP|MAX)_TORQUE"))
    box = describe(data)
    if not box:
        raise ValueError("Unsupported gearbox")
    if source != model or "ratios" in edit:
        setup.extend(("GEARS", "GEAR_[0-9]+", "GEAR_SET_[0-9]+"))
    if source != model or "final" in edit:
        setup.append("FINAL_GEAR_RATIO")
    if "ratios" in edit:
        ratios = edit["ratios"]
        if not isinstance(ratios,list) or len(ratios) != len(box["ratios"]):
            raise ValueError("Choose one ratio per forward gear")
        for i,value in enumerate(ratios):
            _number(value,.1,10)
            if i and value >= ratios[i-1]:
                raise ValueError("Gear ratios must decrease from first to last")
            physics._set(data,"drivetrain","GEARS",f"GEAR_{i+1}",value)
    for k in edit.keys() & CONTROLS.keys():
        section,field,low,high = CONTROLS[k]
        if k not in box:
            raise ValueError("Unsupported transmission control")
        value = _number(edit[k],low,high if high is not None else limit-1)
        if k.endswith(("Ms","Rpm")) and type(value) is not int:
            raise ValueError("Use whole milliseconds and RPM")
        physics._set(data,"drivetrain",section,field,value)
    if edit.keys() & {"upRpm","downRpm"}:
        if edit.get("upRpm",box.get("upRpm",limit)) <= edit.get("downRpm",box.get("downRpm",0)):
            raise ValueError("Downshift RPM must be lower than upshift RPM")
    setup.extend(_tune_diff(data,edit.get("diff",{}),box["diff"]))
    if setup and "setup.ini" in data:
        data["setup.ini"] = _remove(data["setup.ini"],setup)
