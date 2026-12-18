"""Read the installed racing surface and scenery for spectators, directly from the files AC drives."""
import json
from pathlib import Path

from app import housewindowbank, mytracks, raceparking, trackview
from track import songsky

SKY_IMAGES = ("map2lap_nebula.jpg", *songsky.TEXTURES)      # (the view asks for them by their place here)


def _is_song(ac, name):
    """Whether the installed track is a song's: its own folder name, or the mark of a published one (publish_track.py)."""
    info = mytracks.load(str(Path(ac, "content", "tracks", name)))
    return name.startswith("map2lap_music_") or (info or {}).get("song") is True


def installed_path(ac, name):
    """KN5 of a Map2Lap track in ac, including published tracks without editor metadata."""
    root = Path(ac, "content", "tracks", name)
    path = root / (name + ".kn5")
    song = name.startswith("map2lap_music_") and (root / mytracks.MUSIC_FILE).is_file()
    if not (song or (root / mytracks.FILE).is_file()) or not path.is_file():
        raise trackview.NotOurs(name)
    return path


def material(source):
    """A material's look, with the colour it glows with by itself (ksEmissive) if it does: on song tracks nearly all do. Pure."""
    look = trackview._material(source)
    glow = next((p[3] for p in source.props if p[0] == "ksEmissive"), ())
    return {**look, "emissive": list(glow)} if any(glow) else look


def sky(extension):
    """What a song track's sky script draws as if at infinity (map2lap_moon.lua), None without a panorama (underwater)."""
    if not all((extension / file).is_file() for file in (*SKY_IMAGES, songsky.JSON, "map2lap_orbit.json")):
        return None
    orbit = json.loads((extension / "map2lap_orbit.json").read_bytes())
    return {"images": {Path(file).stem.removeprefix("map2lap_").removeprefix("planet_"): i for i, file in enumerate(SKY_IMAGES)},
            "planets": json.loads((extension / songsky.JSON).read_bytes())["planets"],
            "polar": (orbit.get("design") or orbit.get("rocks")) == "ice",
            # A published track holds its clouds at full light (publish_track.py); others breathe with the song around half.
            "energy": 1. if (orbit.get("music") or {}).get("steady") else .5}


def index(path, scan, revision):
    """Renderable meshes, materials, textures and start of the installed KN5 at path."""
    anchor, route = trackview._route(path.parent)
    linear_images = trackview._linear_images(scan["materials"])
    fields = ("name", "material", "vertices", "indices", "lod_in", "lod_out", "center", "radius")
    return {**raceparking.index(path.parent), **housewindowbank.race_index(path.parent), "revision": revision, "mesh_batch": trackview.BATCH_PARTS, "start": trackview._start(scan["points"].get(trackview.START)),
            "anchor": anchor, "route": route, "objects": {},
            "treefx": (path.parent / "extension/trees/trees.txt").is_file(),
            "meshes": [{"i": i, **{k: m[k] for k in fields}} for i, m in enumerate(scan["meshes"])
                       if m["renderable"] and m["active"]],
            "materials": [material(m) for m in scan["materials"]],
            "textures": [{"name": t, "size": size, "linear": t in linear_images} for t, _, size in scan["textures"]]}


def asset(ac, name, kind, number, revision):
    """Index or numbered mesh/image at the requested revision of the installed racing track."""
    path = installed_path(ac, name)
    if kind == "parked":
        return raceparking.model(path.parent, int(number), revision), "model/gltf-binary"
    song = _is_song(ac, name)
    path, scan, current = trackview.scan_file(path, rigid_frames=song)
    if kind is None:
        data = index(path, scan, current)
        if song:
            from app import musictrack
            data["song"] = musictrack.preview(path.parent, data["route"])
            data["sky"] = sky(path.parent / "extension")
        return data, "application/json"
    if current != revision:
        raise trackview.Unreadable("The installed track changed. Reopen the 3D view.")
    if kind == "sky":
        file = SKY_IMAGES[int(number)]
        return (path.parent / "extension" / file).read_bytes(), "image/jpeg" if file.endswith(".jpg") else "image/png"
    if kind == "meshes":
        indices = [int(i) for i in number.split(",")]
        return trackview.scanned_mesh_batch(path, scan, indices, current), "application/octet-stream"
    read = trackview.scanned_mesh_bytes if kind == "mesh" else trackview.scanned_texture_bytes
    return read(path, scan, int(number), current), "application/octet-stream"


def trees(ac, name, model, image):
    """Installed TreeFX placements, a model or one of its embedded images."""
    path = installed_path(ac, name)
    folder = path.parent / "extension/trees"
    if model:
        file = folder / (model + ".bin")
        tree = trackview._tree_read(file, trackview._revision(file.stat()))
        if image:
            return tree["textures"][image], "image/png"
        return trackview.tree_geometry(tree), "application/json"
    from scenery import treefx
    with (folder / "trees.txt").open(encoding="utf-8-sig") as src:
        parsed = (treefx.parse(line) for line in src)
        placements = {f"trees#{i}": tree for i, tree in enumerate(filter(None, parsed))}
    return trackview.tree_positions(placements, placements, trackview._revision(path.stat()), 0, len(placements)), "application/json"
