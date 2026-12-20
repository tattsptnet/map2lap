"""Local showroom and separate painted or tuned cars. Only server-owned paths can be written."""
import configparser
import functools
import hashlib
import json
from pathlib import Path
import re
import shutil
import tempfile
import threading
import uuid
from urllib.parse import parse_qs, quote, unquote, urlencode, urlsplit

from app import (garagebodydecals, garagebrakes, garagecaps, garagecoats, garagecontrols, garagedecals, garageengine, garagepaint, garagepaintwrite, garageparts,
                 garagephysics as physics, garagerims, garagesidewall, garagesize, garagerates, garagesuspension, garagetransmission, garagetread, garagetuning, racecarassets as assets)
from app.racecarassets import _child, _header, _images, _stamp

PREFIX = "/api/garage/"
E30 = "bmw_m3_e30"
BENCH_ID = re.compile(r"m2l_bench_[a-f0-9]{16}")
_install_lock = threading.Lock()


class InstallConflict(ValueError):
    """A local car already occupies the destination. Safe to display without exposing paths."""


def read_data(root):
    """Read the car's local AC data without unpacking into the original folder."""
    if (root / "data.acd").is_file():
        import acd
        return acd.read_file(root / "data.acd")
    return {p.name: p.read_bytes() for p in (root / "data").iterdir() if p.is_file()}


def _skins(root):
    """Names of installed, local skin folders."""
    return sorted(p.name for p in (root / "skins").iterdir() if p.is_dir() and not p.is_symlink())


def _main(root):
    """The highest detail KN5. Older original cars have numeric LOD names or no B suffix."""
    if (root / "data/lods.ini").is_file():
        lods = physics.ini({"lods.ini": (root / "data/lods.ini").read_bytes()}, "lods")
        name = lods["LOD_0"]["FILE"]
        if not name.lower().endswith(".kn5"):
            raise ValueError("Invalid LOD 0")
        return _child(root, name)
    candidates = [p for p in root.glob("*.kn5") if p.name.lower() != "collider.kn5" and not p.is_symlink()]
    if not candidates:
        raise ValueError("No readable car model")
    return max(candidates, key=lambda p: p.stat().st_size)


def _url(model, action, **params):
    """Local car asset URL. Pure."""
    return PREFIX + quote(model, safe="") + "/" + action + "?" + urlencode(params)


def _finish(root, skin, textures, material):
    """Describe AC's livery mask, underlying detail paint, and transparency. Pure."""
    maps = {name: file.casefold() for name, _, file in material.maps}
    params = {name: value for name, value, *_ in material.props}

    def url(slot):
        name = maps.get(slot)
        if name not in textures:
            return None
        source, revision = textures[name]
        return _url(root.name, "image", source=source, skin=skin if source == "skin" else "", file=name, r=revision)

    # Alpha-tested shaders can store a zero reference. Three.js would disable
    # the test entirely and draw the transparent rectangle behind the emblem.
    # Opaque MultiMap shaders use alpha to mix the detail texture. A zero
    # reference on the Alfieri's leather must keep the entire seat visible.
    detail_mask = (params.get("useDetail") and "txDetail" in maps and not material.blend
                   and material.shader in ("ksPerPixelMultiMap", "ksPerPixelMultiMap_NMDetail"))
    cutoff = params.get("ksAlphaRef", 0) or (0 if detail_mask else .5)
    finish = dict(name=material.name, shader=material.shader, map=url("txDiffuse"), blend=bool(material.blend),
                  cutoff=cutoff if material.alpha_tested else 0,
                  detail=url("txDetail") if params.get("useDetail") else None, repeat=params.get("detailUVMultiplier", 1))
    # A skin replacement invalidates the solid colours sampled on the original geometry.
    if finish["map"] and textures[maps["txDiffuse"]][0] == "main":
        finish["embeddedMask"] = True
        # NULL.dds is a white placeholder. Approximate the stock shade under
        # full studio light with AC's ambient and diffuse contributions.
        if (maps["txDiffuse"] == "null.dds" and not material.blend and not material.alpha_tested
                and not finish["detail"] and "ksAmbient" in params and "ksDiffuse" in params):
            shade = min(255, max(0, round(255 * (params["ksAmbient"] + params["ksDiffuse"]))))
            finish["stockTint"] = "#" + f"{shade:02x}" * 3
            if params.get("ksSpecular") == 0 and not params.get("fresnelMaxLevel"):
                finish["mattePlaceholder"] = True
    if coat := garagecoats.read_coat(material.name):
        finish["coat"] = coat
    elif material.name.startswith("M2L_") and "ksSpecularEXP" in params:
        # Invert the kit's KN5 finish. Use the installed material even if a later release changes the GLB.
        finish["kit"] = dict(metalness=params.get("ksSpecular", 0), roughness=(2 / (2 + max(0, params["ksSpecularEXP"])))**.25)
    return finish


@functools.lru_cache(maxsize=256)
def _base_colour(ac, url, *, pigment=False):
    """Sample a revisioned skin texture once, including when several panels share it."""
    try:
        raw = serve(ac, url)[0]
        return garagecoats.skin_pigment(raw) if pigment else garagecoats.base_colour(raw)
    except (OSError, KeyError, ValueError, NotImplementedError):
        # An unsupported image format need not prevent inspecting this model.
        return None


def _paint_finish(ac, root, skin, textures, material):
    """Include the original swatch for paint controls on both stock and fitted pieces."""
    desc = _finish(root, skin, textures, material)
    image = desc["detail"] or desc["map"]
    if desc["detail"] and (colour := _base_colour(ac, desc["detail"])):
        desc["detailMid"] = garagecoats.grain_mid(colour)
    if image and (garagepaint.material_kind(material) or garagepaint.carbon_slot(material)):
        if desc["detail"] and desc["map"] and garagecoats.carbon_skin(material):
            desc["pigment"] = _base_colour(ac, desc["map"], pigment=True)
        desc["baseColor"] = desc.get("pigment") or _base_colour(ac, image)
    if desc["detail"] and desc["repeat"] > 1:
        # A seat can repeat its 512px leather 70 times. Using the full texture
        # at every distance makes individual pores sparkle as the camera moves.
        desc["detail"] += "&mips=1"
    return desc


def _showroom_changes(marker):
    """Group installed choices by system, omitting per-wheel settings and embedded images."""
    if marker.is_symlink() or not marker.is_file():
        return {}
    try:
        recipe = json.loads(marker.read_bytes())["recipe"]
    except (OSError, ValueError, KeyError, TypeError):
        return {}
    if not isinstance(recipe, dict):
        return {}
    changes = {}

    def fields(key):
        value = recipe.get(key)
        return value if isinstance(value, dict) else {}

    def add(label, changed, *sources):
        if changed:
            changes[label] = list(dict.fromkeys(s for s in sources
                                                if isinstance(s, str) and s and s != recipe.get("source")))

    engine, gearbox = fields("engine"), fields("transmission")
    add("Engine", engine, engine.get("source"))
    add("Transmission", gearbox or recipe.get("final", "stock") != "stock",
        gearbox.get("source"), gearbox.get("clutchSource"), gearbox.get("driveSource"))
    rates = [part for kind in garagerates.KINDS for part in fields(kind).values() if isinstance(part, dict)]
    add("Suspension", rates or recipe.get("stance"), *(part.get("source") for part in rates))
    add("Decals", recipe.get("decals"))
    add("Tyres", "compound" in recipe or fields("tyreSetup") or fields("treads") or fields("sizes") or fields("sidewalls"),
        fields("compound").get("model"), *fields("treads").values())
    add("Rims", fields("rims") or recipe.get("rimPaint") or fields("caps"), *fields("rims").values())
    add("Brakes", fields("brakes"), fields("brakes").get("source"))
    controls = fields("controls")
    add("Controls", controls, controls.get("tc"), controls.get("abs"))
    add("Aero", recipe.get("parts"))
    add("Paint", recipe.get("paint"))
    return dict(changes=changes, tyreCompoundChanged="compound" in recipe)


def appearance(ac, model, skin):
    """The selected main car, colour maps and available skins for the garage."""
    root = _child(Path(ac, "content/cars"), model)
    skins = _skins(root)
    if not skins:
        raise ValueError("No installed skins")
    skin = skin or ("Brilliant_red" if "Brilliant_red" in skins else skins[0])
    if skin not in skins:
        raise ValueError("Unknown skin")
    main = _main(root)
    revision = _stamp(main)
    embedded, materials = _header(main, revision)
    textures = {name: ("main", revision) for name in embedded}
    for source, folder in (("common", root / "texture"), ("skin", _child(root / "skins", skin))):
        textures.update({name: (source, _stamp(path)) for name, path in _images(folder).items()})
    paints = [_paint_finish(ac, root, skin, textures, m) for m in materials]
    try:
        data = read_data(root)
    except (OSError, ValueError):
        data = {}
    engine = garageengine.available(data)
    transmission = engine and bool(garagetransmission.describe(data))
    return dict(**_showroom_changes(root/"map2lap_garage.json"),
                **garagesize.compounds(data), **garagesuspension.describe(data), engine=engine,
                retrofit=garagecontrols.RETROFIT if engine else None,
                transmission=transmission, gearWarning=garagecontrols.gear_support(ac, data) if transmission else None,
                geometry=_url(model, "geometry", r=revision), materials=paints, skins=skins, skin=skin, tuning=model == E30,
                paintable=not (root / "map2lap_garage.json").exists())


def _original(folder, name):
    """Resolve an installed source car without following links to another data directory."""
    if not isinstance(name, str):
        raise ValueError("Invalid source car")
    root = _child(folder, name)
    if (not root.is_dir() or root.is_symlink() or root.is_junction() or (root/"map2lap_garage.json").exists()
            or any(p.is_symlink() or p.is_junction() for p in (root/"data.acd", root/"data"))):
        raise ValueError("Select an original source car")
    return root


@functools.lru_cache(maxsize=256)
def _engine(root, revision):
    """Cache only curve data, invalidated on local car or display card changes."""
    data = read_data(root)
    return dict(garageengine.catalogue_entry(root, data), gearbox=garagetransmission.describe(data, gearing=True), **garagecontrols.describe(data))


def _engines(ac):
    """Collect original motors, skipping cars with missing or unsupported maps."""
    folder = Path(ac, "content/cars")
    result = {}
    for entry in folder.iterdir():
        try:
            root = _original(folder, entry.name)
            archive = root/"data.acd"
            files = [archive] if archive.is_file() else sorted((root/"data").glob("*"))
            files.append(root/"ui/ui_car.json")
            result[root.name] = _engine(root,tuple((f.name,_stamp(f)) for f in files if f.is_file()))
        except (OSError,ValueError,KeyError,OverflowError,configparser.Error):
            continue
    return result


@functools.lru_cache(maxsize=512)
def _tyre_names(root, revision):
    """Tiny catalogue entry keyed by the local car physics revision."""
    tyres = garagesize.compounds(read_data(root))
    if tyres:
        return dict(names=[row["name"] for row in tyres["compounds"]], default=tyres["compound"],
                    widths=[{k:v["width"] for k,v in row["sizes"].items()} for row in tyres["compounds"]],
                    widthLimits=[row["widthLimits"] for row in tyres["compounds"]])


def _tyres(ac):
    """Collect all original compound choices, skipping incomplete installations."""
    folder = Path(ac, "content/cars")
    result = {}
    for entry in folder.iterdir():
        try:
            root = _original(folder, entry.name)
            source = root/"data.acd" if (root/"data.acd").is_file() else root/"data/tyres.ini"
            if not source.is_symlink() and (options := _tyre_names(root, _stamp(source))):
                result[root.name] = options
        except (OSError, ValueError, KeyError):
            continue
    return result


@functools.lru_cache(maxsize=512)
def _rate_set(root, revision):
    """Cache only the suspension parameters of one revision of an installed car."""
    return garagerates.describe(read_data(root))


def _fit_chassis(root, data, paint, kit):
    """Fit the selected tyres and optional E30 kit in the same order for suggestions and export."""
    donor_data = None
    if isinstance(paint, dict) and "compound" in paint:
        choice = paint["compound"]
        if isinstance(choice, dict):
            if set(choice) != {"model", "index"} or choice["model"] == root.name:
                raise ValueError("Choose another car for the compound")
            donor = _original(root.parent, choice["model"])
            donor_data = read_data(donor)
        else:
            garagesize.choose_compound(data, choice)
    if isinstance(paint, dict) and "sizes" in paint:
        garagesize.adjust(data, paint["sizes"])
    if donor_data is not None:
        # A donor curve already describes its own width. Fit it directly to the
        # final tyre, without scaling through the stock recipient dimensions.
        garagesize.import_compound(data, donor_data, choice["index"])
    info = None
    if kit is not None:
        data, info = physics.tune(data, *kit)
    if donor_data is not None:
        garagesize.match_load(data, donor_data)
    if isinstance(paint, dict) and "tyreSetup" in paint:
        garagesize.apply_tyre_setup(data, paint["tyreSetup"])
    return data, info


def _preview_chassis(ac, model, params):
    """Apply the draft tyres and mass changes in memory using the physics export path."""
    root = _original(Path(ac,"content/cars"), model)
    paint = {key:json.loads(params[key]) for key in ("compound","sizes") if key in params}
    kit = None
    if model == E30 and any(params.get(k,"stock") != "stock" for k in ("front","rear")):
        kit = (params.get("front","stock"),params.get("rear","stock"),"stock")
    return _fit_chassis(root, read_data(root), paint, kit)[0]


def _rate_sets(ac, model, params):
    """List the fitted rates for the current car, accounting for installed body parts."""
    folder = Path(ac,"content/cars")
    data = _preview_chassis(ac, model, params)
    target = garagerates.describe(data)
    drop = {k:physics._number(params.get(axle.lower()+"Drop", 0)) for k,axle in garagesuspension.AXLES.items()}
    if any(abs(v) > garagesuspension.LIMITS["height"] for v in drop.values()):
        raise ValueError("Invalid suspension drop")
    dynamics = garagetuning.dynamics(data, target, drop)
    result = {model:{k:garagerates.options(row, None, drop[k], dynamics.get(k)) for k,row in target.items()}}
    for entry in folder.iterdir():
        if entry.name == model:
            continue
        try:
            root = _original(folder,entry.name)
            archive = root/"data.acd"
            files = [archive] if archive.is_file() else [root/"data"/name for name in ("car.ini","suspensions.ini","setup.ini")]
            source = _rate_set(root,tuple(_stamp(path) if path.exists() else None for path in files))
            result[root.name] = {k:garagerates.options(target[k],source[k],drop[k],dynamics.get(k)) for k in target}
        except (OSError,ValueError,KeyError,configparser.Error):
            continue
    return result


def _brake_source(root, name):
    """Resolve the original car for a complete brake set."""
    donor = _original(root.parent, name)
    if donor == root:
        raise ValueError("Choose another car for its brakes")
    return donor


def _brakes(ac):
    """Read the local mount catalogue only when the brake editor opens."""
    folder = Path(ac, "content/cars")
    result = {}
    for entry in folder.iterdir():
        try:
            root = _original(folder, entry.name)
            main = _main(root)
            if not main.is_symlink():
                result[root.name] = garagebrakes.describe(main, read_data(root))
        except (OSError, ValueError, KeyError, configparser.Error, AssertionError):
            continue
    return result


def _tread_paths(root, choices):
    """One real source car per selected tyre."""
    if not isinstance(choices, dict) or not choices:
        raise ValueError("Choose a tread source")
    paths = {}
    for corner, name in choices.items():
        if corner not in garagesidewall.CORNERS or name == root.name:
            raise ValueError("Invalid tread source")
        paths[corner] = _main(_original(root.parent, name))
    return paths


def _rim_paths(root, choices):
    """Resolve named donor cars within this installation only."""
    if not isinstance(choices, dict) or not choices:
        raise ValueError("Choose a rim design")
    paths = {}
    for corner, name in choices.items():
        if corner not in garagesidewall.CORNERS or not isinstance(name, str):
            raise ValueError("Invalid wheel or rim source")
        donor = _child(root.parent, name)
        if (donor == root or donor.is_symlink() or donor.is_junction() or not donor.is_dir()
                or (donor/"map2lap_garage.json").exists()):
            raise ValueError("Select another original car for its rims")
        paths[corner] = _main(donor)
    return paths


def _rim_revision(path):
    """Include shared texture overrides in the identity of the fitted car."""
    return dict(model=_stamp(path), textures={k: _stamp(v) for k, v in _images(path.parent/"texture").items()
                                              if not v.is_symlink()})


def _rim_finish(ac, path, material):
    """Use the embedded and shared maps without importing a donor livery."""
    revision = _stamp(path)
    textures = {name: ("main", revision) for name in _header(path, revision)[0]}
    textures.update({name: ("common", stamp) for name, stamp in _rim_revision(path)["textures"].items()})
    return _paint_finish(ac, path.parent, "", textures, material)


def cap_preview(ac, request):
    """Render cap previews for the same selected rims as the paint draft."""
    root = _child(Path(ac, "content/cars"), request["model"])
    paint = request["paint"]
    caps = garagecaps.validate(paint["caps"])
    paths = _rim_paths(root, paint["rims"]) if paint.get("rims") else {}
    return garagecaps.preview(_main(root), paths, caps)


def serve(ac, url):
    """Serve installed car resources and the bundled kits and decals."""
    path = urlsplit(url)
    model, action = map(unquote, path.path[len(PREFIX):].split("/", 1))
    params = {k: v[0] for k, v in parse_qs(path.query).items()}
    if model == "engines" and action == "sets":
        return _engines(ac), "application/json"
    if model == "brakes" and action == "sets":
        return _brakes(ac), "application/json"
    if model == "tyres" and action == "compounds":
        return _tyres(ac), "application/json"
    if action in ("tyre-values", "tyre-loads"):
        values = garagesize.tyre_values(_preview_chassis(ac, model, params))
        if action == "tyre-loads":
            return {k:v["FZ0"] for k,v in values.items() if v.get("FZ0",0) > 0}, "application/json"
        return values, "application/json"
    if action == "rates":
        return _rate_sets(ac, model, params), "application/json"
    if action == "tread":
        main = _main(_original(Path(ac, "content/cars"), model))
        return garagetread.preview(main, params.get("corner")), "image/png"
    if model == "decals" and action == "brands":
        return garagecaps.brands(ac), "application/json"
    if model == "decals":
        return garagedecals.serve(action)
    if model == "parts" and action in physics.PARTS:
        return (garageparts.ASSETS / (action + ".glb")).read_bytes(), "model/gltf-binary"
    skin = params.get("skin", "")
    if action == "appearance":
        return appearance(ac, model, skin), "application/json"
    root = _child(Path(ac, "content/cars"), model)
    if action == "draft":
        return _draft(root), "application/json"
    if action == "brakes":
        donor = _brake_source(root, params.get("source"))
        return garagebrakes.preview(_main(root), _main(donor), functools.partial(_rim_finish, ac)), "application/octet-stream"
    if action == "rims":
        paths = _rim_paths(root, params)
        return garagerims.preview(_main(root), paths, functools.partial(_rim_finish, ac)), "application/octet-stream"
    if action == "geometry":
        main = _main(root)
        if _stamp(main) != params["r"]:
            raise ValueError("Car changed")
        try:
            sizes = garagesize.wheel_sizes(read_data(root))
        except (OSError, ValueError):
            sizes = {}
        return assets.geometry(main, showroom=True, sizes=sizes), "application/octet-stream"
    if action != "image":
        raise ValueError("Unknown Garage asset")
    name = params["file"]
    if params["source"] == "main":
        main = _main(root)
        if _stamp(main) != params["r"]:
            raise ValueError("Car changed")
        offset, size = _header(main, params["r"])[0][name]
        with main.open("rb") as f:
            f.seek(offset)
            raw = f.read(size)
    else:
        folder = _child(root / "skins", skin) if params["source"] == "skin" else root / "texture"
        image = _images(folder)[name]
        if image.is_symlink() or _stamp(image) != params["r"]:
            raise ValueError("Image changed")
        raw = image.read_bytes()
    if params.get("mips") == "1":
        raw = garagecoats.preview_detail(raw)
    return raw, "application/octet-stream"


def _selection(ac, request, *, visual_only=False, bench=False):
    """Check the vehicle and recalculate every value from local source files."""
    if not isinstance(request, dict) or not isinstance(request.get("model"), str):
        raise ValueError("Choose an installed car")
    model = request["model"]
    if not bench and model != E30 and not any(request.get(k) for k in ("paint","stance","engine","transmission","controls",*garagerates.KINDS)):
        raise ValueError("Choose the original BMW M3 E30")
    root = _child(Path(ac, "content/cars"), model)
    if root.is_symlink() or root.is_junction() or (root / "map2lap_garage.json").exists():
        raise ValueError("Choose an original car")
    skin = request.get("skin")
    if skin not in _skins(root):
        raise ValueError("Select an installed skin")
    front, rear, final = (request.get(key) for key in ("front", "rear", "final"))
    if model != E30 and (front, rear, final) != ("stock", "stock", "stock"):
        raise ValueError("This car supports paint only")
    data = read_data(root)
    paint = request.get("paint")
    if visual_only:
        physics.validate_kit(front, rear, final)
        if isinstance(paint, dict) and "sizes" in paint:
            choice = paint.get("compound")
            garagesize.validate(data, paint["sizes"], choice if type(choice) is int else None)
        return root, skin, data, None
    if "engine" in request and request.get("exportMode") == "physics":
        garageengine.apply(data, request["engine"], model, lambda name: read_data(_original(root.parent,name)))
    if "transmission" in request and request.get("exportMode") == "physics":
        garagetransmission.apply(data,request["transmission"],model,lambda name: read_data(_original(root.parent,name)))
    if "controls" in request and request.get("exportMode") == "physics":
        garagecontrols.apply(ac, data, request["controls"], lambda name: read_data(_original(root.parent, name)))
    data, info = _fit_chassis(root, data, paint, (front, rear, final) if model == E30 else None)
    return root, skin, data, info


def preview(ac, request):
    """Reference figures for the selected E30 kit."""
    return _selection(ac, request)[3]


def _sound(ac, stage, model):
    """Bind the stock FMOD bank's event identifiers to the new car ID."""
    sfx = stage / "sfx"
    guids = sfx / "GUIDs.txt"
    source = guids if guids.exists() else Path(ac, "content/sfx/GUIDs.txt")
    # Kunos uses different case in some bank filenames, event paths and car IDs.
    event = re.compile(rf"(event:/cars/|bank:/){re.escape(model)}(?=/|$)", re.I)
    lines = [event.sub(lambda m: m[1]+stage.name, line) for line in source.read_text(encoding="utf-8-sig").splitlines()
             if event.search(line)]
    if not any("event:/cars/" in line for line in lines):
        raise ValueError("Missing car sound events")
    guids.write_text("\n".join(lines)+"\n", encoding="utf-8")
    bank = next((p for p in sfx.iterdir() if p.name.casefold() == model.casefold()+".bank"), None)
    if not bank or not bank.is_file():
        raise FileNotFoundError("Missing car sound bank")
    bank.rename(sfx / (stage.name + ".bank"))


def _contents(root, skin):
    """Fingerprint playable files for one livery. With no skin, check the entire temporary copy."""
    digest = hashlib.sha256()
    for path in sorted(root.rglob("*")):
        relative = path.relative_to(root)
        if path.is_symlink() or path.is_junction():
            raise ValueError("Use an original car folder without redirected files")
        if skin is not None and relative.parts[0] == "skins" and relative.parts[1:2] != (skin,):
            continue
        if not path.is_file() or relative == Path("map2lap_garage.json"):
            continue
        if skin is not None and path.name in ("map2lap_garage.json", "preview.jpg", "preview.png"):
            continue
        digest.update(relative.as_posix().encode("utf-8"))
        with path.open("rb") as stream:
            digest.update(hashlib.file_digest(stream, "sha256").digest())
    return digest.hexdigest()


def _draft(folder):
    """Reopen only the saved choices against the stock car, never a previously modified KN5."""
    marker = folder / "map2lap_garage.json"
    if folder.is_symlink() or folder.is_junction() or marker.is_symlink() or not marker.is_file():
        return {"error":"This car has no Garage export settings."}
    raw = marker.read_bytes()
    receipt = json.loads(raw)
    recipe = receipt.get("recipe") if isinstance(receipt,dict) else None
    if not isinstance(recipe,dict) or recipe.get("version") != 1:
        return {"error":"Cannot read this Garage export's settings."}
    try:
        root = _original(folder.parent,recipe["source"])
        skin = recipe["skin"]
        if skin not in _skins(root):
            return {"error":"Restore the original livery to continue editing this car."}
        geometry = _url(root.name,"geometry",r=_stamp(_main(root)))
    except (OSError,ValueError,KeyError):
        return {"error":"Restore the original car to continue editing this export."}
    # Paint IDs describe the original triangle order. Never apply them blindly
    # to a different source model or to the already split meshes of the copy.
    if recipe.get("sourceHash") and recipe["sourceHash"] != _contents(root,skin):
        return {"error":"The original car or skin has changed since this export. Restore it to reopen the build."}
    return _saved_build(recipe, geometry, hashlib.sha256(raw).hexdigest())


def _saved_build(recipe, geometry, revision):
    """Project the installed recipe onto editable choices for the source geometry. Pure."""
    skin = recipe["skin"]
    parts = recipe.get("parts",[])
    front = next((p for p in parts if p in physics.FRONT),"stock")
    rear = next((p for p in parts if p in physics.REAR),"stock")
    final = recipe.get("final","stock")
    physics.validate_kit(front,rear,final)
    result = dict(source=recipe["source"],skin=skin,front=front,rear=rear,final=final,revision=revision)
    result.update({k:recipe[k] for k in ("engine","transmission","controls","stance",*garagerates.KINDS) if k in recipe})
    paint = {k:recipe[k] for k in ("decals","rims","rimPaint","caps","sizes","brakes","sidewalls","compound","tyreSetup","panelVersion") if k in recipe}
    if "treads" in recipe:
        # The receipt's treadSources holds file stamps. The browser stores car IDs there.
        paint["treadSources"] = recipe["treads"]
    if paint or recipe.get("paint"):
        result["paint"] = dict(paint,version=1,geometry=geometry,skin=skin,active=True,
                               layers=garagepaint.validate_layers(recipe.get("paint",[])))
    return result


def _free_number(group):
    """First free version number among one model's installed copies. Pure."""
    number = 1
    while number in group:
        number += 1
    return number


def is_bench_copy(folder, receipt=None):
    """Hide a temporary Garage car only when its session receipt matches the folder."""
    if not BENCH_ID.fullmatch(folder.name):
        return False
    if receipt is None:
        try:
            receipt = json.loads((folder/"map2lap_garage.json").read_bytes())
        except (OSError, ValueError):
            return False
    return isinstance(receipt, dict) and receipt.get("bench") == folder.name


def _build_numbers(cars):
    """Group Garage copies by source, reserving saved numbers before assigning older copies."""
    groups = {}
    legacy = []
    for path in cars.glob("m2l_*/map2lap_garage.json"):
        if path.is_symlink() or path.parent.is_symlink() or path.parent.is_junction():
            continue
        try:
            raw = path.read_bytes()
            receipt = json.loads(raw)
            if is_bench_copy(path.parent, receipt):
                continue
            recipe = receipt["recipe"]
            model = recipe["source"]
            if not isinstance(model, str):
                continue
            number = receipt.get("number")
            entry = (path.parent.name, bool(recipe.get("visualOnly")), hashlib.sha256(raw).hexdigest())
            group = groups.setdefault(model, {})
            if type(number) is int and number > 0 and number not in group:
                group[number] = entry
            else:
                legacy.append((path.stat().st_mtime_ns, model, entry))
        except (OSError, ValueError, KeyError, TypeError):
            continue
    for _, model, entry in sorted(legacy):
        group = groups[model]
        group[_free_number(group)] = entry
    return groups


def _model_title(root):
    """Read the base name once per model."""
    card = json.loads((root/"ui/ui_car.json").read_text(encoding="utf-8-sig"), strict=False)
    return card.get("name") or root.name


def _build_title(model, number, visual_only):
    """Name a numbered variant independently of the list of modifications. Pure."""
    label = "Visuals only" if visual_only else "Custom"
    return f"{model} · {label} {number:02d}"


def build_entries(cars):
    """Return display and comparison identities together from the same receipt bytes as /draft."""
    entries = {}
    for model, group in _build_numbers(cars).items():
        try:
            base = _model_title(_child(cars, model))
            for number, (name, visual, revision) in group.items():
                entries[name] = dict(name=_build_title(base, number, visual), source=model, revision=revision)
        except (OSError, ValueError, AttributeError):
            continue
    return entries


def build_titles(cars):
    """Give older exports the same short Garage names without rewriting their installed files."""
    return {key: entry["name"] for key, entry in build_entries(cars).items()}


def _write_copy(ac, root, stage, skin, keys, data, title, info, number):
    """Populate and verify a new staging folder only. No hard links back to stock files."""
    def skip(folder, names):
        if Path(folder) == root:
            return {"data", "data.acd"}
        if Path(folder) == root / "skins":
            return set(names) - {skin}
        return set()

    shutil.copytree(root, stage, ignore=skip)
    layers = info.get("paint", [])
    decals = info.get("decals")
    sidewalls = info.get("sidewalls")
    caps = info.get("caps")
    rims = _rim_paths(root, info["rims"]) if info.get("rims") else {}
    sizes = info.get("sizes")
    treads = _tread_paths(root, info["treads"]) if info.get("treads") else {}
    brakes = info.get("brakes")
    brake_source = _main(_brake_source(root, brakes["source"])) if brakes and "source" in brakes else None
    stance = info.get("visualStance", info.get("stance"))
    custom = layers or decals or sidewalls or rims or caps or sizes or treads or brakes or stance
    if keys or custom:
        lods = physics.ini(data, "lods")
        models = [_main(root)]
        for section in lods.sections():
            if not section.startswith("LOD_"):
                continue
            name = lods[section]["FILE"]
            if not name.lower().endswith(".kn5") or name.lower() == "collider.kn5":
                raise ValueError("Invalid car level of detail")
            source = _child(root, name)
            if source not in models:
                models.append(source)
        if custom:
            aliases = garagepaintwrite.apply(root, stage, skin, models, layers, sidewalls, rims, info.get("rimPaint"),
                                             caps, sizes, treads, brakes, brake_source, stance, decals)
            garagepaintwrite.bind_lights(data, aliases)
            if any(garagedecals.contains(d["symbol"]) for group in (sidewalls, caps, decals) if group
                   for d in (group.values() if isinstance(group,dict) else group)):
                shutil.copyfile(garagedecals.ASSETS / "decals.txt", stage / "map2lap_decals.txt")
        if keys:
            for source in models:
                target = _child(stage, source.name)
                if custom:
                    painted = target.with_suffix(".painted.kn5")
                    garageparts.append(target, painted, keys)
                    painted.replace(target)
                else:
                    garageparts.append(source, target, keys)
    if (root / "data.acd").is_file():
        import acd
        acd.write_file(data, stage / "data.acd")
    else:
        (stage / "data").mkdir()
        for filename, raw in data.items():
            _child(stage / "data", filename).write_bytes(raw)
    if read_data(stage) != data:
        raise ValueError("Physics verification failed")
    _sound(ac, stage, root.name)
    ui = stage / "ui/ui_car.json"
    card = json.loads(ui.read_text(encoding="utf-8-sig"), strict=False)
    card.update(name=title, parent=root.name)
    specs = card.get("specs", {})
    if keys and not info.get("visualOnly") and re.fullmatch(r"[0-9]+kg", specs.get("weight", "")):
        # UI weight excludes the driver. Add only the kit mass, as in the AC physics.
        weight = int(specs["weight"][:-2]) + sum(physics.PARTS[key].mass for key in keys)
        specs["weight"] = f"{weight:g}kg"
    if "engine" in info:
        # The recipient's factory figures cannot describe a different engine map.
        for field in ("bhp", "torque"):
            specs.pop(field, None)
        for field in ("powerCurve","torqueCurve"):
            card.pop(field, None)
    if not info.get("visualOnly") and (keys or info["final"] != "stock" or "engine" in info or "transmission" in info):
        for field in ("topspeed", "acceleration", "pwratio"):
            specs.pop(field, None)
    ui.write_text(json.dumps(card, ensure_ascii=False, indent=2), encoding="utf-8")
    receipt = {"recipe": info, "number": number, "contents": _contents(stage, skin if number is not None else None)}
    if number is None:
        receipt["bench"] = stage.name
    (stage / "map2lap_garage.json").write_text(json.dumps(receipt, indent=2), encoding="utf-8")


def _verified_copy(ac, model):
    """Check the Garage receipt and installed files before reusing, updating or deleting a car."""
    if not isinstance(model, str) or not re.fullmatch(r"m2l_(?:e30|paint)_[0-9a-f]{10}", model):
        raise InstallConflict("Only a Garage export can be changed.")
    folder = _child(Path(ac, "content/cars"), model)
    marker = folder / "map2lap_garage.json"
    if folder.is_symlink() or folder.is_junction() or marker.is_symlink() or not marker.is_file():
        raise InstallConflict("Cannot verify this Garage export.")
    raw = marker.read_bytes()
    receipt = json.loads(raw)
    recipe = receipt.get("recipe") if isinstance(receipt, dict) else None
    if not isinstance(recipe, dict) or recipe.get("version") != 1 or not recipe.get("source") or recipe["source"] == model:
        raise InstallConflict("Cannot verify this Garage export.")
    skin = recipe.get("skin")
    if not skin or _skins(folder) != [skin] or _contents(folder, skin) != receipt.get("contents"):
        raise InstallConflict("This car was edited outside the Garage. No files were changed.")
    return folder, recipe, hashlib.sha256(raw).hexdigest()


def _destination(ac, request, recipe, digest):
    """Select a car ID before writing sound references and packed data bound to that ID."""
    cars = Path(ac, "content/cars")
    prefix = "m2l_e30_" if recipe["source"] == E30 else "m2l_paint_"
    if "replace" in request:
        target, previous, revision = _verified_copy(ac, request["replace"])
        if (request.get("saveAs") or revision != request.get("revision")
                or previous["source"] != recipe["source"] or previous.get("sourceHash") !=
                _contents(cars / recipe["source"], previous["skin"])):
            raise InstallConflict("This car has changed. Reopen it before saving or use Save as.")
        return target, False
    if request.get("saveAs"):
        return cars / (prefix + uuid.uuid4().hex[:10]), False
    while True:
        target = cars / (prefix + digest.hexdigest()[:10])
        if not target.exists():
            return target, False
        _, existing, _ = _verified_copy(ac, target.name)
        if existing == recipe:
            return target, True
        # An in-place save keeps the previous ID. Leave that car alone and
        # give a later export of its original recipe a stable alternative ID.
        digest.update(b"next")


def _publish(ac, stage, target, request):
    """Swap a complete staged build into place. Keep the backup outside staging until success."""
    if "replace" not in request:
        if target.exists() or target.is_symlink():
            raise InstallConflict("Another car uses this folder. No files were changed.")
        stage.rename(target)
        return
    # Recheck after the potentially long paint and physics write.
    _, _, revision = _verified_copy(ac, target.name)
    if revision != request["revision"]:
        raise InstallConflict("This car changed while saving. Reopen it before saving again.")
    backup = target.with_name(".m2l-backup-" + uuid.uuid4().hex)
    target.rename(backup)
    try:
        stage.rename(target)
    except BaseException:
        backup.rename(target)
        raise
    shutil.rmtree(backup, ignore_errors=True)


def _bench_driver(data):
    """Add the offline controller to the temporary copy, preserving the car's own physics update."""
    from app.paths import SRC
    version = physics.ini(data, "car").get("HEADER", "VERSION", fallback="")
    if version in ("1","2"):
        physics._set(data, "car", "HEADER", "VERSION", "extended-"+version)
    elif not version.startswith("extended-"):
        raise ValueError("This car needs Manual mode for its physics version.")
    # Headless Practice can switch back to Street regardless of slot order.
    # Offer only the selected pair and its thermal curves in this disposable copy.
    tyres = physics.ini(data, "tyres")
    index = tyres.getint("COMPOUND_DEFAULT", "INDEX", fallback=0)
    suffix = f"_{index}" if index else ""
    if index and not all(axle+suffix in tyres for axle in ("FRONT","REAR")):
        raise ValueError("Missing selected tyre compound")

    def selected(match):
        if (match[2] or b"") != suffix.encode("ascii"):
            return b""
        return match[1]+match[3]

    sections = rb"(?ims)^(\[(?:THERMAL_)?(?:FRONT|REAR))(_\d+)?(\].*?)(?=^\[|\Z)"
    data["tyres.ini"] = re.sub(sections, selected, data["tyres.ini"])
    if index:
        physics._set(data, "tyres", "COMPOUND_DEFAULT", "INDEX", 0)
    app = Path(SRC, "acapp/Map2LapBench")
    name = next((key for key in data if key.lower()=="script.lua"), "script.lua")
    previous = data.get(name,b"").removeprefix(b"\xef\xbb\xbf")
    data[name] = (b"do\n" + previous + b"\nend\n" + (app/"physics.lua").read_bytes() +
                  b"\n" + (app/"Map2LapBench.lua").read_bytes())


def bench_copy(ac, model, skin):
    """Stage an exact installed car and skin with a private auto driver, including saved builds."""
    with _install_lock:
        cars = Path(ac, "content/cars")
        root = _child(cars, model)
        if (root/"map2lap_garage.json").exists():
            root, _, _ = _verified_copy(ac,model)
        else:
            root = _original(cars,model)
        if skin not in _skins(root):
            raise ValueError("Choose an installed skin.")
        _contents(root, skin)
        data = read_data(root)
        _bench_driver(data)
        name = "m2l_bench_" + uuid.uuid4().hex[:16]
        with tempfile.TemporaryDirectory(dir=cars, prefix=".m2l-garage-") as tmp:
            stage = Path(tmp, name)
            info = dict(source=model, skin=skin, final="stock")
            _write_copy(ac,root,stage,skin,[],data,_model_title(root)+" · Test bench",info,None)
            revision = hashlib.sha256((stage/"map2lap_garage.json").read_bytes()).hexdigest()
            _publish(ac, stage, cars/name, {})
        return dict(id=name, revision=revision)


def install(ac, request, *, bench_model=None, headless=False):
    """Publish a variant. A draft for bench_model always uses its own temporary car ID."""
    with _install_lock:
        if not isinstance(request, dict) or request.get("exportMode", "physics") not in ("visual", "physics"):
            raise ValueError("Choose an export mode")
        if bench_model is not None:
            if "exportMode" not in request or request.keys() & {"replace", "saveAs", "revision"}:
                raise ValueError("The test bench only accepts unsaved builds.")
            if request.get("model") != bench_model:
                _, previous, _ = _verified_copy(ac, bench_model)
                if previous["source"] != request.get("model"):
                    raise InstallConflict("This draft belongs to another car.")
        visual_only = request.get("exportMode") == "visual"
        root, skin, data, info = _selection(ac, request, visual_only=visual_only, bench=bench_model is not None)
        keys = [k for k in (request["front"], request["rear"]) if k != "stock"]
        # A digest keeps variant IDs short even for long skin names. A foreign directory always wins.
        recipe = dict(source=root.name, sourceHash=_contents(root, skin), skin=skin, parts=keys,
                      final="stock" if visual_only else request["final"], physics=info, version=1)
        if visual_only:
            recipe["visualOnly"] = True
        if "stance" in request:
            recipe["stance"] = garagesuspension.validate(data, request["stance"])
        if "visualStance" in request:
            visual = garagesuspension.validate(data, request["visualStance"], visual=True)
            stance = recipe.get("stance", {})
            if visual.keys() != stance.keys() or any(v["height"] != stance[k]["height"] for k,v in visual.items()):
                raise ValueError("Visual and physical stance must use the same axle heights")
            recipe["visualStance"] = visual
        if request.get("exportMode") == "physics":
            for kind in ("engine","transmission","controls"):
                if kind in request:
                    recipe[kind] = request[kind]

            def donor_data(name):
                return read_data(_original(root.parent,name))

            # All ranges refer to the unmodified recipient, even after the
            # first component has changed the effective spring rate.
            stock = garagerates.describe(data) if request.keys() & set(garagerates.KINDS) else None
            for kind in garagerates.KINDS:
                if kind in request:
                    garagerates.apply(data,request[kind],root.name,donor_data,kind,recipe.get("stance"),stock)
                    recipe[kind] = request[kind]
                    # Re-exporting the same donor choices must not reuse a mass-only copy.
                    recipe["suspensionVersion"] = 3
            if "stance" in recipe:
                garagesuspension.apply_physics(data, recipe["stance"])
                recipe["stancePhysics"] = True
        if "paint" in request:
            geometry = _url(root.name, "geometry", r=_stamp(_main(root)))
            layers = garagepaint.validate(request["paint"], geometry)
            if layers:
                recipe["paint"] = layers
                recipe["panelVersion"] = 1
            if layers or request["paint"].get("brakes"):
                # Previously installed variants baked dark stock pigments into the new colour.
                recipe["tintVersion"] = 2
            if not visual_only:
                for key in ("compound", "tyreSetup"):
                    if key in request["paint"]:
                        recipe[key] = request["paint"][key]
            if "treads" in request["paint"]:
                paths = _tread_paths(root, request["paint"]["treads"])
                recipe["treads"] = request["paint"]["treads"]
                recipe["treadSources"] = {p.parent.name: _rim_revision(p) for p in set(paths.values())}
            if "sizes" in request["paint"]:
                recipe["sizes"] = request["paint"]["sizes"]
                # Older copies moved the hub with the barrel. Keep those exports distinct.
                if any(edit["offset"] or edit["width"] for edit in recipe["sizes"].values()):
                    recipe["fixedHub"] = True
            if "brakes" in request["paint"]:
                brakes = recipe["brakes"] = garagebrakes.validate(request["paint"]["brakes"])
                if "source" in brakes:
                    source = _brake_source(root, brakes["source"])
                    recipe["brakeSource"] = _rim_revision(_main(source))
                    if request.get("exportMode") == "physics":
                        garagebrakes.apply_physics(data, read_data(source))
                        recipe["brakePhysics"] = True
            if "decals" in request["paint"]:
                recipe["decals"] = garagebodydecals.validate(request["paint"]["decals"])
                recipe["decalVersion"] = 2  # Continuous projection across adjacent panels.
            if "sidewalls" in request["paint"]:
                recipe["sidewalls"] = garagesidewall.selections(request["paint"]["sidewalls"])
            if "rims" in request["paint"]:
                recipe["rims"] = request["paint"]["rims"]
                recipe["rimFitVersion"] = 2  # Separate rotor-aware swaps from bead-only copies.
                paths = _rim_paths(root, recipe["rims"])
                recipe["rimSources"] = {p.parent.name: _rim_revision(p) for p in set(paths.values())}
            if "caps" in request["paint"]:
                recipe["caps"] = garagecaps.validate(request["paint"]["caps"])
            if "rimPaint" in request["paint"]:
                recipe["rimPaint"] = garagerims.validate_paint(request["paint"]["rimPaint"], recipe.get("rimSources", {}),
                                                             recipe.get("rims", {}))
        if bench_model is not None:
            if headless:
                _bench_driver(data)
            # FMOD events and data.acd both depend on the final folder name.
            target = root.parent / ("m2l_bench_" + uuid.uuid4().hex[:16])
            reuse, number, title = False, None, _model_title(root) + " · Test bench"
        else:
            digest = hashlib.sha256(json.dumps(recipe, sort_keys=True).encode())
            for file in sorted(data):
                digest.update(data[file])
            for key in keys:
                digest.update((garageparts.ASSETS / (key + ".glb")).read_bytes())
            target, reuse = _destination(ac, request, recipe, digest)
            group = _build_numbers(root.parent).get(root.name, {})
            number = next((n for n, (model, _, _) in group.items() if model == target.name), _free_number(group))
            title = _build_title(_model_title(root), number, visual_only)
        name = target.name
        result = dict(id=name, name=title, source=root.name)
        if reuse:
            result["revision"] = hashlib.sha256((target / "map2lap_garage.json").read_bytes()).hexdigest()
        else:
            with tempfile.TemporaryDirectory(dir=root.parent, prefix=".m2l-garage-") as tmp:
                stage = Path(tmp, name)
                _write_copy(ac, root, stage, skin, keys, data, title, recipe, number)
                # Use the exact staged receipt, including platform-specific line endings.
                revision = hashlib.sha256((stage / "map2lap_garage.json").read_bytes()).hexdigest()
                result["revision"] = revision
                if "replace" in request:
                    geometry = _url(root.name, "geometry", r=_stamp(_main(root)))
                    result["draft"] = _saved_build(recipe, geometry, revision)
                _publish(ac, stage, target, request)
        return result


def remove_bench_car(record):
    """Remove only the intact draft recorded for this Play session, even after a browser exit."""
    try:
        folder = Path(record["folder"])
        marker = folder / "map2lap_garage.json"
        if (not BENCH_ID.fullmatch(folder.name) or folder.parent.name != "cars" or folder.parent.parent.name != "content"
                or folder.is_symlink() or folder.is_junction() or marker.is_symlink() or not marker.is_file()):
            return
        raw = marker.read_bytes()
        if hashlib.sha256(raw).hexdigest() != record["revision"]:
            return
        receipt = json.loads(raw)
        if receipt.get("bench") != folder.name or _contents(folder, None) != receipt["contents"]:
            return
        with tempfile.TemporaryDirectory(dir=folder.parent, prefix=".m2l-bench-remove-") as tmp:
            folder.rename(Path(tmp, folder.name))
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        # A foreign modification or an open handle must not block race.ini recovery.
        return


def delete(ac, model):
    """Remove one intact, separately installed Garage export from ac. Leave original and foreign cars alone."""
    with _install_lock:
        folder, _, _ = _verified_copy(ac, model)
        # Move the whole car out of AC's list before cleaning up. A locked folder stays intact.
        with tempfile.TemporaryDirectory(dir=folder.parent, prefix=".m2l-remove-") as tmp:
            folder.rename(Path(tmp, model))
        return {"deleted": True}
