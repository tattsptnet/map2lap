"""Local showroom and isolated E30 installs. Only server-owned paths can be written."""
import hashlib
import json
from pathlib import Path
import re
import shutil
import tempfile
import threading
from urllib.parse import parse_qs, quote, unquote, urlencode, urlsplit

from app import garageparts, garagephysics as physics, racecarassets as assets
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

    finish = dict(name=material.name, shader=material.shader, map=url("txDiffuse"), blend=bool(material.blend),
                  cutoff=params.get("ksAlphaRef", .5) if material.alpha_tested else 0,
                  detail=url("txDetail") if params.get("useDetail") else None, repeat=params.get("detailUVMultiplier", 1))
    if material.name.startswith("M2L_") and "ksSpecularEXP" in params:
        # Invert the kit's KN5 finish. Use the installed material even if a later release changes the GLB.
        finish["kit"] = dict(metalness=params.get("ksSpecular", 0), roughness=(2 / (2 + max(0, params["ksSpecularEXP"])))**.25)
    return finish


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
    paints = [_finish(root, skin, textures, m) for m in materials]
    return dict(geometry=_url(model, "geometry", r=revision), materials=paints, skins=skins, skin=skin, tuning=model == E30)


def serve(ac, url):
    """Serve only installed, named car resources and the four local kit assets."""
    path = urlsplit(url)
    model, action = map(unquote, path.path[len(PREFIX):].split("/", 1))
    params = {k: v[0] for k, v in parse_qs(path.query).items()}
    if model == "parts" and action in physics.PARTS:
        return (garageparts.ASSETS / (action + ".glb")).read_bytes(), "model/gltf-binary"
    skin = params.get("skin", "")
    if action == "appearance":
        return appearance(ac, model, skin), "application/json"
    root = _child(Path(ac, "content/cars"), model)
    if action == "geometry":
        main = _main(root)
        if _stamp(main) != params["r"]:
            raise ValueError("Car changed")
        return assets.geometry(main, showroom=True), "application/octet-stream"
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
    return raw, "application/octet-stream"


def _selection(ac, request):
    """Check the vehicle and recalculate every value from local source files."""
    if not isinstance(request, dict) or request.get("model") != E30:
        raise ValueError("Choose the original BMW M3 E30")
    root = _child(Path(ac, "content/cars"), E30)
    skin = request.get("skin")
    if skin not in _skins(root):
        raise ValueError("Select an installed skin")
    front, rear, final = (request.get(key) for key in ("front", "rear", "final"))
    data, info = physics.tune(read_data(root), front, rear, final)
    return root, skin, data, info


def preview(ac, request):
    """Reference figures for the selected E30 kit."""
    return _selection(ac, request)[3]


def _sound(ac, stage):
    """Bind the stock FMOD bank's event identifiers to the new car ID."""
    sfx = stage / "sfx"
    guids = sfx / "GUIDs.txt"
    source = guids if guids.exists() else Path(ac, "content/sfx/GUIDs.txt")
    lines = [line.replace(E30, stage.name) for line in source.read_text(encoding="utf-8-sig").splitlines()
             if re.search(rf"(?:event:/cars/|bank:/){E30}(?:/|$)", line)]
    if not any("event:/cars/" in line for line in lines):
        raise ValueError("Missing original E30 sound events")
    guids.write_text("\n".join(lines)+"\n", encoding="utf-8")
    (sfx / (E30 + ".bank")).rename(sfx / (stage.name + ".bank"))


def _contents(root, skin):
    """Fingerprint playable files for one livery. Ignore other skins and AC-generated previews."""
    digest = hashlib.sha256()
    for path in sorted(root.rglob("*")):
        relative = path.relative_to(root)
        if path.is_symlink() or path.is_junction():
            raise ValueError("Use an original E30 folder without redirected files")
        if relative.parts[0] == "skins" and relative.parts[1:2] != (skin,):
            continue
        if not path.is_file() or path.name in ("map2lap_garage.json", "preview.jpg", "preview.png"):
            continue
        digest.update(relative.as_posix().encode("utf-8"))
        with path.open("rb") as stream:
            digest.update(hashlib.file_digest(stream, "sha256").digest())
    return digest.hexdigest()


def _write_copy(ac, root, stage, skin, keys, data, title, info):
    """Populate and verify a new staging folder only. No hard links back to stock files."""
    def skip(folder, names):
        if Path(folder) == root:
            return {"data", "data.acd"}
        if Path(folder) == root / "skins":
            return set(names) - {skin}
        return set()

    shutil.copytree(root, stage, ignore=skip)
    if keys:
        lods = physics.ini(data, "lods")
        for section in lods.sections():
            if section.startswith("LOD_"):
                name = lods[section]["FILE"]
                if not name.lower().endswith(".kn5") or name.lower() == "collider.kn5":
                    raise ValueError("Invalid E30 level of detail")
                garageparts.append(_child(root, name), _child(stage, name), keys)
    if (root / "data.acd").is_file():
        import acd
        acd.write_file(data, stage / "data.acd")
    else:
        (stage / "data").mkdir()
        for filename, raw in data.items():
            _child(stage / "data", filename).write_bytes(raw)
    if read_data(stage) != data:
        raise ValueError("Physics verification failed")
    _sound(ac, stage)
    ui = stage / "ui/ui_car.json"
    card = json.loads(ui.read_text(encoding="utf-8-sig"), strict=False)
    card.update(name=title, parent=E30)
    specs = card.get("specs", {})
    if keys and re.fullmatch(r"[0-9]+kg", specs.get("weight", "")):
        # UI weight excludes the driver. Add only the kit mass, as in the AC physics.
        weight = int(specs["weight"][:-2]) + sum(physics.PARTS[key].mass for key in keys)
        specs["weight"] = f"{weight:g}kg"
    for field in ("topspeed", "acceleration", "pwratio"):
        specs.pop(field, None)
    ui.write_text(json.dumps(card, ensure_ascii=False, indent=2), encoding="utf-8")
    receipt = {"recipe": info, "contents": _contents(stage, skin)}
    (stage / "map2lap_garage.json").write_text(json.dumps(receipt, indent=2), encoding="utf-8")


def install(ac, request):
    """Atomically publish a local variant. Repeat exports reuse only the same verified recipe."""
    with _install_lock:
        root, skin, data, info = _selection(ac, request)
        keys = [k for k in (request["front"], request["rear"]) if k != "stock"]
        # A digest keeps variant IDs short even for long skin names. A foreign directory always wins.
        recipe = dict(source=E30, sourceHash=_contents(root, skin), skin=skin, parts=keys, final=request["final"], physics=info, version=1)
        digest = hashlib.sha256(json.dumps(recipe, sort_keys=True).encode())
        for file in sorted(data):
            digest.update(data[file])
        for key in keys:
            digest.update((garageparts.ASSETS / (key + ".glb")).read_bytes())
        name = "m2l_e30_" + digest.hexdigest()[:10]
        title = "BMW M3 E30 · " + " / ".join([*(key.upper() if key == "gt" else key.title() for key in keys),
                                            f"{info['final']:.2f}", skin.replace("_", " ")])
        target = _child(root.parent, name)
        marker = target / "map2lap_garage.json"
        if target.exists():
            if not marker.is_file() or marker.is_symlink():
                raise InstallConflict("Another car uses this folder. Move it before exporting. No files were changed.")
            receipt = json.loads(marker.read_text(encoding="utf-8"))
            if receipt != {"recipe": recipe, "contents": _contents(target, skin)}:
                raise InstallConflict(f"{name} was edited outside the Garage. Move it before exporting again. No files were changed.")
        else:
            with tempfile.TemporaryDirectory(dir=root.parent, prefix=".m2l-garage-") as tmp:
                stage = Path(tmp, name)
                _write_copy(ac, root, stage, skin, keys, data, title, recipe)
                stage.rename(target)
        return dict(id=name, name=title)
