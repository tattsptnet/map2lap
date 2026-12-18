"""Import of a stock Kunos layout as a new track under Built that the Editor edits like ours: its KN5 files merged into one
world-frame <name>.kn5 (kunosmerge), its object list (kunosobjects), the layout's data, AI line, map, ui and skins, and CSP's
own settings for the Kunos folder as the new track's extension/ext_config.ini (CSP finds them by folder name, which changes).
The Kunos folder and CSP's config folder are only read. Made in a hidden folder and renamed into place: whole or not there.
"""
import configparser
import json
import os
import re
import shutil
import time
from pathlib import Path

import numpy as np

from app import kunostracks, kunosview, mytracks, trackcopy, version
from track import kn5, kunosmerge, kunosobjects, objectlist

Refused = trackcopy.Refused        # (the server answers it as Save's: the reason in plain words)


def _keys_in(surfaces):
    """The surface keys of the surfaces.ini at path, none when it is missing. Pure but for reading it."""
    if not Path(surfaces).is_file():
        return ()
    ini = configparser.ConfigParser(interpolation=None, strict=False)
    ini.read_string(Path(surfaces).read_text(encoding="utf-8-sig", errors="replace"))
    return tuple(ini[s]["KEY"].strip() for s in ini.sections() if s.startswith("SURFACE_") and ini[s].get("KEY", "").strip())


def _keys(ac, surfaces):
    """The surface keys AC reads for a layout whose surfaces.ini is at path: its own system/data/surfaces.ini's first (ROAD,
    GRASS, KERB, SAND, which layouts use without listing them), then the layout's. Pure but for reading them."""
    return tuple(dict.fromkeys(kunosobjects.AC_KEYS + _keys_in(Path(ac, "system/data/surfaces.ini")) + _keys_in(surfaces)))


def _retitle(path, title):
    """ui_track.json at path with its name set to title (Kunos writes UTF-8, sometimes with a BOM or as cp1252)."""
    raw = path.read_bytes()
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("cp1252")
    ui = json.loads(text, strict=False)
    ui["name"] = title
    path.write_text(json.dumps(ui, ensure_ascii=False, indent=2), encoding="utf-8")


def _geometry(path, scan):
    """geometry(i): the world positions (n, 3) and triangles (t, 3) of mesh i of the merged KN5 at path (kunosmerge bakes
    them), read once."""
    read = {}

    def geometry(i):
        if i not in read:
            with open(path, "rb") as f:
                vertices, triangles = kn5.mesh_arrays(f, scan["meshes"][i])
            read[i] = (vertices["pos"], triangles)
        return read[i]
    return geometry


def _reorder(path, scan, orders):
    """Give the meshes of the KN5 at path their triangles in the orders {mesh number: order} (kunosobjects), in place: the
    same triangles, so AC draws the same, and each thing standing apart a run of them that the object list can name."""
    with open(path, "r+b") as f:
        for i, order in orders.items():
            m = scan["meshes"][i]
            at = m["offset"] + m["vertices"] * kn5.VERTEX.itemsize + 4        # (the indices follow the vertices and their count)
            f.seek(at)
            triangles = np.frombuffer(f.read(m["indices"] * 2), "<u2").reshape(-1, 3)
            f.seek(at)
            f.write(np.ascontiguousarray(triangles[order]).tobytes())


def _copy_tree(source, target):
    if source.is_dir():
        shutil.copytree(source, target, dirs_exist_ok=True)


def _csp(ac, folder, extension):
    """CSP's settings for the Kunos folder, when it has any: its ini as ext_config.ini, and the models it names beside it."""
    config = Path(ac, "extension/config/tracks")
    ini = config / f"{folder}.ini"
    if not ini.is_file():
        return
    extension.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(ini, extension / "ext_config.ini")
    for model in config.glob(f"{folder}__*.kn5"):
        shutil.copyfile(model, extension / model.name)


def _stage(ac, entry, kunos, layout, name, title, stage):
    """Write the whole track into stage."""
    data = stage / "data"
    layout_dir = kunos / layout if layout else kunos
    _copy_tree(layout_dir / "data", data)
    _copy_tree(layout_dir / "ai", stage / "ai")
    _copy_tree(kunos / "ui" / layout if layout else kunos / "ui", stage / "ui")
    _copy_tree(kunos / "skins", stage / "skins")
    if (layout_dir / "map.png").is_file():
        shutil.copyfile(layout_dir / "map.png", stage / "map.png")
    if (stage / "ui/ui_track.json").is_file():
        _retitle(stage / "ui/ui_track.json", title)
    _csp(ac, kunos.name, stage / "extension")
    files = kunostracks.layout_models(kunos, layout)
    out = str(stage / f"{name}.kn5")
    try:
        boxes = kunosmerge.merge([(str(kunos / f), kunosview._placement(p, r)) for f, p, r in files], out)
    except PermissionError as error:
        raise Refused("Could not read the Kunos track's files. Close Assetto Corsa and try again.") from error
    scan = kn5.scan(out)
    objects, orders = kunosobjects.objects_of(scan["meshes"], boxes, [m.name for m in scan["materials"]],
                                              _keys(ac, layout_dir / "data/surfaces.ini"), _geometry(out, scan),
                                              [m.shader for m in scan["materials"]])
    _reorder(out, scan, orders)
    objectlist.write(out, objects)      # (after the reorder: the list records the kn5's state)
    models = [[f, (kunos / f).stat().st_mtime_ns, (kunos / f).stat().st_size] for f, _, _ in files]
    mytracks.save(str(stage), {"title": title, "kind": entry["kind"], "kunos": {"folder": kunos.name, "layout": layout,
                                                                              "models": models},
                               "version": version.VERSION, "track_version": version.TRACK_VERSION, "built": time.time()})


def run(ac, folder, layout):
    """Import the installed Kunos layout folder/layout into a new track of ac: {"name", "title"}. Refused when it is no
    installed stock layout or the disk lacks room."""
    entry = kunostracks.entry(ac, folder, layout)
    if not entry:
        raise Refused("This Kunos layout is not installed.")
    kunos = Path(ac, "content/tracks", folder)
    tracks = kunos.parent
    size = sum((kunos / f).stat().st_size for f, _, _ in kunostracks.layout_models(kunos, layout))
    trackcopy._check_room(str(tracks), size, False)
    # (the Editor takes only generator-style names, trackedits.NAME: trento-bondone becomes trento_bondone)
    name = mytracks.free_name(ac, re.sub(r"[^a-z0-9_]", "_", (f"{folder}_{layout}" if layout else folder).lower()))
    title = f"{entry['title']} (Map2Lap)"
    stage = tracks / (trackcopy.TEMPORARY + name)
    shutil.rmtree(stage, ignore_errors=True)
    stage.mkdir()
    try:
        _stage(ac, entry, kunos, layout, name, title, stage)
        os.rename(stage, tracks / name)
    except BaseException:
        shutil.rmtree(stage, ignore_errors=True)
        raise
    return {"name": name, "title": title}
