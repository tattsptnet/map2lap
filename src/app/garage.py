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

from app import (garagebrakes, garagecaps, garagecoats, garagedecals, garageengine, garagepaint, garagepaintwrite, garageparts,
                 garagephysics as physics, garagerims, garagesidewall, garagesize, garagerates, garagesuspension, garagetread, racecarassets as assets)
from app.racecarassets import _child, _header, _images, _stamp

PREFIX = "/api/garage/"
E30 = "bmw_m3_e30"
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
    cutoff = params.get("ksAlphaRef", 0) or .5
    finish = dict(name=material.name, shader=material.shader, map=url("txDiffuse"), blend=bool(material.blend),
                  cutoff=cutoff if material.alpha_tested else 0,
                  detail=url("txDetail") if params.get("useDetail") else None, repeat=params.get("detailUVMultiplier", 1))
    # A skin replacement invalidates the solid colours sampled on the original geometry.
    if finish["map"] and textures[maps["txDiffuse"]][0] == "main":
        finish["embeddedMask"] = True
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
    return dict(**garagesize.compounds(data), **garagesuspension.describe(data), engine=garageengine.available(data),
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
    return garageengine.catalogue_entry(root, read_data(root))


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


def _rate_sets(ac, model, params):
    """List the fitted rates for the current car, accounting for installed body parts."""
    folder = Path(ac,"content/cars")
    data = read_data(_original(folder, model))
    if model == E30 and any(params.get(k,"stock") != "stock" for k in ("front","rear")):
        data, _ = physics.tune(data,params.get("front","stock"),params.get("rear","stock"),"stock")
    target = garagerates.describe(data)
    result = {model:target}
    for entry in folder.iterdir():
        if entry.name == model:
            continue
        try:
            root = _original(folder,entry.name)
            archive = root/"data.acd"
            files = [archive] if archive.is_file() else [root/"data"/name for name in ("car.ini","suspensions.ini","setup.ini")]
            source = _rate_set(root,tuple(_stamp(path) if path.exists() else None for path in files))
            result[root.name] = {k:garagerates.adapt(target[k],source[k]) for k in target}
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


def _selection(ac, request, *, visual_only=False):
    """Check the vehicle and recalculate every value from local source files."""
    if not isinstance(request, dict) or not isinstance(request.get("model"), str):
        raise ValueError("Choose an installed car")
    model = request["model"]
    if model != E30 and not any(request.get(k) for k in ("paint","stance","engine",*garagerates.KINDS)):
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
            garagesize.validate(paint["sizes"])
        return root, skin, data, None
    if "engine" in request and request.get("exportMode") == "physics":
        garageengine.apply(data, request["engine"], model, lambda name: read_data(_original(root.parent,name)))
    donor_data = None
    if isinstance(paint, dict) and "compound" in paint:
        choice = paint["compound"]
        if isinstance(choice, dict):
            if set(choice) != {"model", "index"} or choice["model"] == root.name:
                raise ValueError("Choose another car for the compound")
            donor = _original(root.parent, choice["model"])
            donor_data = read_data(donor)
            garagesize.import_compound(data, donor_data, choice["index"])
        else:
            garagesize.choose_compound(data, choice)
    if isinstance(paint, dict) and "sizes" in paint:
        garagesize.adjust(data, paint["sizes"])
    info = None
    if model == E30:
        data, info = physics.tune(data, front, rear, final)
    if donor_data is not None:
        garagesize.match_load(data, donor_data)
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
    """Fingerprint playable files for one livery. Ignore other skins and AC-generated previews."""
    digest = hashlib.sha256()
    for path in sorted(root.rglob("*")):
        relative = path.relative_to(root)
        if path.is_symlink() or path.is_junction():
            raise ValueError("Use an original car folder without redirected files")
        if relative.parts[0] == "skins" and relative.parts[1:2] != (skin,):
            continue
        if not path.is_file() or path.name in ("map2lap_garage.json", "preview.jpg", "preview.png"):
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
    parts = recipe.get("parts",[])
    front = next((p for p in parts if p in physics.FRONT),"stock")
    rear = next((p for p in parts if p in physics.REAR),"stock")
    final = recipe.get("final","stock")
    physics.validate_kit(front,rear,final)
    result = dict(source=root.name,skin=skin,front=front,rear=rear,final=final,
                  revision=hashlib.sha256(raw).hexdigest())
    result.update({k:recipe[k] for k in ("engine","stance",*garagerates.KINDS) if k in recipe})
    paint = {k:recipe[k] for k in ("rims","rimPaint","caps","sizes","brakes","sidewalls","compound") if k in recipe}
    if "treads" in recipe:
        # The receipt's treadSources holds file stamps. The browser stores car IDs there.
        paint["treadSources"] = recipe["treads"]
    if paint or recipe.get("paint"):
        result["paint"] = dict(paint,version=1,geometry=geometry,skin=skin,active=True,
                               layers=garagepaint.validate_layers(recipe.get("paint",[])))
    return result


def _write_copy(ac, root, stage, skin, keys, data, title, info):
    """Populate and verify a new staging folder only. No hard links back to stock files."""
    def skip(folder, names):
        if Path(folder) == root:
            return {"data", "data.acd"}
        if Path(folder) == root / "skins":
            return set(names) - {skin}
        return set()

    shutil.copytree(root, stage, ignore=skip)
    layers = info.get("paint", [])
    sidewalls = info.get("sidewalls")
    caps = info.get("caps")
    rims = _rim_paths(root, info["rims"]) if info.get("rims") else {}
    sizes = info.get("sizes")
    treads = _tread_paths(root, info["treads"]) if info.get("treads") else {}
    brakes = info.get("brakes")
    brake_source = _main(_brake_source(root, brakes["source"])) if brakes and "source" in brakes else None
    stance = info.get("stance")
    custom = layers or sidewalls or rims or caps or sizes or treads or brakes or stance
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
                                             caps, sizes, treads, brakes, brake_source, stance)
            garagepaintwrite.bind_lights(data, aliases)
            if any(garagedecals.contains(d["symbol"]) for group in (sidewalls, caps) if group for d in group.values()):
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
    if not info.get("visualOnly") and (keys or info["final"] != "stock" or "engine" in info):
        for field in ("topspeed", "acceleration", "pwratio"):
            specs.pop(field, None)
    ui.write_text(json.dumps(card, ensure_ascii=False, indent=2), encoding="utf-8")
    receipt = {"recipe": info, "contents": _contents(stage, skin)}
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


def install(ac, request):
    """Atomically publish a local variant. Repeat exports reuse only the same verified recipe."""
    with _install_lock:
        if not isinstance(request, dict) or request.get("exportMode", "physics") not in ("visual", "physics"):
            raise ValueError("Choose an export mode")
        visual_only = request.get("exportMode") == "visual"
        root, skin, data, info = _selection(ac, request, visual_only=visual_only)
        keys = [k for k in (request["front"], request["rear"]) if k != "stock"]
        # A digest keeps variant IDs short even for long skin names. A foreign directory always wins.
        recipe = dict(source=root.name, sourceHash=_contents(root, skin), skin=skin, parts=keys,
                      final="stock" if visual_only else request["final"], physics=info, version=1)
        if visual_only:
            recipe["visualOnly"] = True
        if request.get("exportMode") == "physics":
            if "engine" in request:
                recipe["engine"] = request["engine"]

            def donor_data(name):
                return read_data(_original(root.parent,name))

            for kind in garagerates.KINDS:
                if kind in request:
                    garagerates.apply(data,request[kind],root.name,donor_data,kind)
                    recipe[kind] = request[kind]
        if "stance" in request:
            recipe["stance"] = garagesuspension.validate(data, request["stance"])
            if request.get("exportMode") == "physics":
                garagesuspension.apply_physics(data, recipe["stance"])
                recipe["stancePhysics"] = True
        if "paint" in request:
            geometry = _url(root.name, "geometry", r=_stamp(_main(root)))
            layers = garagepaint.validate(request["paint"], geometry)
            if layers:
                recipe["paint"] = layers
            if layers or request["paint"].get("brakes"):
                # Previously installed variants baked dark stock pigments into the new colour.
                recipe["tintVersion"] = 2
            if not visual_only and "compound" in request["paint"]:
                recipe["compound"] = request["paint"]["compound"]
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
            if "sidewalls" in request["paint"]:
                recipe["sidewalls"] = garagesidewall.selections(request["paint"]["sidewalls"])
            if "rims" in request["paint"]:
                recipe["rims"] = request["paint"]["rims"]
                paths = _rim_paths(root, recipe["rims"])
                recipe["rimSources"] = {p.parent.name: _rim_revision(p) for p in set(paths.values())}
            if "caps" in request["paint"]:
                recipe["caps"] = garagecaps.validate(request["paint"]["caps"])
            if "rimPaint" in request["paint"]:
                recipe["rimPaint"] = garagerims.validate_paint(request["paint"]["rimPaint"], recipe.get("rimSources", {}),
                                                             recipe.get("rims", {}))
        digest = hashlib.sha256(json.dumps(recipe, sort_keys=True).encode())
        for file in sorted(data):
            digest.update(data[file])
        for key in keys:
            digest.update((garageparts.ASSETS / (key + ".glb")).read_bytes())
        target, reuse = _destination(ac, request, recipe, digest)
        name = target.name
        labels = [key.upper() if key == "gt" else key.title() for key in keys]
        if visual_only:
            labels.insert(0, "Visuals only")
        if info:
            labels.append(f"{info['final']:.2f}")
        if "paint" in recipe:
            first = recipe["paint"][0]["coat"]
            labels.append(first["finish"].title()+" "+first["color"])
        if "compound" in recipe:
            tyres = garagesize.compounds(data)
            labels.append(tyres["compounds"][tyres["compound"]]["name"])
        if recipe.get("treads"):
            labels.append("Tread")
        if recipe.get("sizes"):
            labels.append("Wheel size")
        if recipe.get("caps"):
            labels.append("Caps")
        if recipe.get("rims"):
            labels.append("Rims")
        if "engine" in recipe:
            labels.append("Engine swap" if recipe["engine"]["source"] != root.name else "Engine tune")
        if recipe.get("springs"):
            labels.append("Springs")
        if recipe.get("dampers"):
            labels.append("Dampers")
        if recipe.get("bars"):
            labels.append("Anti-roll bars")
        for kind in ("travel","heave"):
            if recipe.get(kind):
                labels.append(kind.title())
        if recipe.get("stance"):
            labels.append("Stance")
        if recipe.get("brakes"):
            labels.append("Brakes")
        if recipe.get("sidewalls"):
            labels.append("Sidewalls")
        car = json.loads((root / "ui/ui_car.json").read_text(encoding="utf-8-sig"), strict=False)
        title = str(car.get("name") or root.name) + " · " + " / ".join([*labels, skin.replace("_", " ")])
        if not reuse:
            with tempfile.TemporaryDirectory(dir=root.parent, prefix=".m2l-garage-") as tmp:
                stage = Path(tmp, name)
                _write_copy(ac, root, stage, skin, keys, data, title, recipe)
                _publish(ac, stage, target, request)
        return dict(id=name, name=title)


def delete(ac, model):
    """Remove one intact, separately installed Garage export from ac. Leave original and foreign cars alone."""
    with _install_lock:
        folder, _, _ = _verified_copy(ac, model)
        # Move the whole car out of AC's list before cleaning up. A locked folder stays intact.
        with tempfile.TemporaryDirectory(dir=folder.parent, prefix=".m2l-remove-") as tmp:
            folder.rename(Path(tmp, model))
        return {"deleted": True}
