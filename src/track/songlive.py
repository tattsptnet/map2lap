"""Stage a local song plan and the small part of its road needed to spawn in AC."""
import json
from pathlib import Path
import shutil

import numpy as np

from track import kn5, make_track_folder, obj_to_kn5, songaquarium, songcassette, songliveworld, songmars, songorbit, songroute, songscenery, songtrack


def _edge_materials(root, materials, textures, worlds):
    """Supply the same shoulder, glowing lip, concrete and protection atlas as installed tracks."""
    def sample(material):
        corners = [[(0., -5., 0.), (1., -5., 0.), (1., -5., -1.), (0., -5., -1.)]]
        root.children.extend(songscenery._quads("nocol_"+material.name, len(materials), corners))
        materials.append(material)

    textures.append(("music_cassette_shoulder.png", songcassette.shoulder()))
    sample(songscenery._light_material("live_shoulder", (.84, .89, 1.08), textures[-1][0], lit=True))
    if "space" in worlds:
        textures.append(songliveworld._white())
        sample(songscenery._light_material("live_rim_left", (5., .1, 2.3)))
        sample(songscenery._light_material("live_rim_right", (.1, 3.2, 5.)))
    if "city" in worlds:
        textures.append(songscenery._concrete_texture())
        sample(songscenery._light_material("live_concrete", (.36, .38, .52), textures[-1][0], lit=True))
    if worlds & songmars.LANDSCAPES.keys():
        paint, sheet = songmars.race_finish()
        paint.name = "live_barrier"
        textures.append(sheet)
        sample(paint)


def _starter_edges(root, centre, edge, field, city):
    """Keep the first shoulders, runoff and walls solid before CSP starts drawing the borders."""
    unit = edge/np.linalg.norm(edge, axis=1)[:, None]
    row = (np.arange(len(edge)-1)*2)[:, None, None]
    faces = (row+[[0, 1, 2], [1, 3, 2]]).reshape(-1, 3)
    for col, label in enumerate(("left", "right")):
        sign = 2*col-1
        inside = centre+sign*edge
        shoulder = inside+sign*songscenery.SHOULDER_WIDTH*unit
        rim = shoulder+sign*field[:, col, None]*unit
        for prefix, a, b in (("1ROAD_live_shoulder_", inside, shoulder), ("1GRAVEL_live_", shoulder, rim)):
            if city and prefix.startswith("1GRAVEL"):
                continue
            points = np.stack((a, b), axis=1).reshape(-1, 3)
            nodes = obj_to_kn5.mesh_nodes(prefix+label, 0, True, points, np.zeros((len(points), 2)),
                                          faces if sign>0 else faces[:, ::-1])
            for node in nodes:
                node.renderable = node.cast_shadows = 0
            root.children.extend(nodes)
        root.children.extend(songscenery._boundary(rim, label, 0, songscenery.BARRIER if city else 6.))


def options(request):
    """Validated options for a local live drive from its play request. Pure."""
    kind = request["kind"]
    if kind != "route":
        raise ValueError("Choose Route for a live drive.")
    mixed = request.get("mixed_lanes", False)
    if not isinstance(mixed, bool):
        raise ValueError("Mixed lanes must be true or false")
    design = songtrack.resolve_design(kind, request.get("song_id"), request.get("design", "auto"))
    # Live drives stream planet pieces; the Alpine pass is only built and installed. Drive it in Space instead.
    if design == "alpine":
        design = "space"
    return dict(kind=kind, design=design, setting=songtrack.build_setting(kind, request.get("setting")),
                lanes=songtrack.build_lanes(kind, request.get("lanes")), mixed_lanes=mixed,
                profile=songtrack.build_profile(kind, request.get("profile")))


def _plan(ext, analysis, settings, stem, kits=None, rows=None):
    """Write the same lane atlas coordinates and scenery index for every recording."""
    layout = options(settings)
    design = layout.pop("design")
    seed = analysis.get("song_id", "live")
    if rows is None:
        rows = songtrack.road_frames(analysis, **layout)
    usual, pitch, panels = songtrack.lane_atlas(False, layout["lanes"], layout["mixed_lanes"])
    if panels == usual:
        u = np.broadcast_to([0., .5, 1.], (len(rows), 3))
    else:
        u = songtrack.panel_u(2*np.linalg.norm(rows[:, 4:7], axis=1)/pitch, usual, panels)
    field = np.zeros((len(rows), 2))
    if design != "city":
        field[:] = songroute.fields(rows[:, 1:4], rows[:, 4:7])
    free, opening = songliveworld.stage(ext, design, seed, rows, field, stem=stem, kits=kits)
    np.savetxt(ext/(stem+".csv"), np.column_stack((rows, u[:, 0], u[:, 2], free, field, opening)), delimiter=",", fmt="%.12g")
    return rows, u, panels, design, seed, field


def follow(ext, index, design, analysis, settings, kits):
    """Stage an alternative plan under the same index used by both audio players."""
    _plan(ext, analysis, dict(settings, design=design), f"live_{index}", kits)


def _radio_plans(ext, analysis, settings, rows, following, frames):
    """Stage interchangeable designs and banked elevation frames on one Route centreline."""
    kits = {}
    for i, world in enumerate(following, 1):
        _plan(ext, dict(analysis, song_id="radio_"+world), dict(settings, design=world), f"live_{i}", kits, rows)
    # Profiles share the horizontal chords and lane changes. Save each set
    # of banked axes once, independent of which world the driver enters.
    layout = options(settings)
    layout.pop("design")
    profiles = [p for p in songroute.PROFILES if p != layout["profile"]]
    if frames:
        (ext/"live_order.txt").write_text(" ".join([layout["profile"], *profiles]), encoding="ascii")
        # Include every runtime file in the launch receipt for cleanup.
        for name in ("live_audio.txt", "live_turns.csv", "live_pending.csv"):
            (ext/name).touch()
        (ext/"live_revision.txt").write_text("0", encoding="ascii")
    for i, profile in enumerate(profiles, 1):
        alternate = frames[profile] if frames else songtrack.road_frames(analysis, **dict(layout, profile=profile))
        np.savetxt(ext/f"live_height_{i}.csv", alternate, delimiter=",", fmt="%.12g")


def start(folder, kind, analysis, *, following=(), rolling=False, **settings):
    """Write the selected song's road samples and a fixed spawn strip into its private session folder."""
    for name in ("data", "extension", "ui"):
        (folder/name).mkdir(parents=True, exist_ok=True)
    ext = folder/"extension"
    frames = None
    if rolling:
        from track import songradio
        frames = songradio.frames(analysis, grid=True)
    rows, u, panels, design, seed, field = _plan(ext, analysis, dict(kind=kind, **settings), "live",
                                                 rows=frames[settings["profile"]] if frames else None)
    if settings.get("station") and following:
        _radio_plans(ext, analysis, dict(kind=kind, **settings), rows, following, frames)
    # The first 48 two-metre intervals are permanent so CSP can register the next
    # surface during a standing start.
    d, centre, edge, up, forward = songtrack._frames(rows[:49])
    v, uv, _ = songtrack._deck(d, centre, edge, forward, 16., circuit=True)
    uv[:, 0] = u[:len(d)].ravel()
    road, texture = songtrack._road_material(True, panels, wet=design in ("city", "ocean", "ice"))
    materials = [road]
    root = kn5.Node(1, "map2lap", 1, matrix=tuple(np.eye(4).ravel()))
    root.children = obj_to_kn5.mesh_nodes("1ROAD_live", 0, True, *songtrack._race_surface(v, uv))
    _starter_edges(root, centre, edge, field[:len(centre)], design == "city")
    worlds = {design, *following}
    textures = [texture]
    _edge_materials(root, materials, textures, worlds)
    left, right = (side[0] for side in songscenery.field_edges(centre, edge, field=field[:len(centre)]))
    back = [[left, left+1.2*up[0], right+1.2*up[0], right]]
    root.children.extend(songscenery._quads("1WALL_live_back", len(materials)-1, back))
    songliveworld.backdrop(design, seed, root, materials, textures, following)
    if worlds - {"ocean"}:
        songorbit.live_library(ext)
    if following:
        songliveworld.pit_straight(ext)
    if any((world in ("city", "ocean", "ice")) != (design in ("city", "ocean", "ice")) for world in following):
        # The same atlas is shared across the dry and wet road finishes.
        other, _ = songtrack._road_material(True, panels, wet=design not in ("city", "ocean", "ice"))
        other.name = "live_alternate"
        materials.append(other)
        corners = [[(0., -5., 0.), (1., -5., 0.), (1., -5., -1.), (0., -5., -1.)]]
        root.children.extend(songscenery._quads("nocol_live_alternate", len(materials)-1, corners))
    # Keep 20 m behind the pit spawn and 12 m from pit to grid.
    for name, i in (("AC_START_0", 16), ("AC_PIT_0", 10), ("AC_HOTLAP_START_0", 16)):
        right = edge[i]/np.linalg.norm(edge[i])
        root.children.append(songtrack._marker(name, centre[i], right, up[i], forward[i]))
    kn5.write(folder/(folder.name+".kn5"), textures, materials, root)
    surfaces = make_track_folder.SURFACES
    if worlds == {"space"}:
        surfaces = make_track_folder.SURFACES_TEMPLATE.format(
            gravel_wav="", gravel_dirt="DIRT_ADDITIVE=0\n_EXT_SURFACE_TYPE=GRAVEL")
    (folder/"data/surfaces.ini").write_text(surfaces, encoding="utf-8")
    (folder/"ui/ui_track.json").write_text(json.dumps(dict(name="Live "+kind.title(), pitboxes="1", map2lap_music_world=design)), encoding="utf-8")
    mode = " radio" if settings.get("station") else " shuffle" if following else ""
    if settings.get("station") and following:
        mode = (" rolling" if rolling else "") + f" {1+len(following)} radio"
    (ext/"live.txt").write_text(kind+mode, encoding="ascii")
    # Each live piece owns its effect sources and releases them with its KN5 instances.
    prefix = Path(__file__).with_name("map2lap_desert.lua").read_bytes() if "desert" in worlds else b"local oil=nil\n"
    if "space" in worlds:
        prefix += b"local streamingOrbital=true\n"+Path(__file__).with_name("map2lap_orbital.lua").read_bytes()
    if "alien" in worlds:
        prefix += b"local streamingMedusa=true\n"+Path(__file__).with_name("map2lap_medusa.lua").read_bytes()
    if "ocean" in worlds:
        songaquarium.optics(ext)
        prefix += b"local streamingOcean=true\n"
        for script in ("map2lap_swim.lua", "map2lap_ocean.lua"):
            prefix += Path(__file__).with_name(script).read_bytes()
    (ext/"map2lap_live.lua").write_bytes(prefix+Path(__file__).with_name("map2lap_live.lua").read_bytes())
    config = "[SCRIPT_...]\nSCRIPT=map2lap_live.lua\n"
    if worlds & {"ice", "ocean"}:
        shutil.copyfile(Path(__file__).with_name("map2lap_flurry.lua"), ext/"map2lap_flurry.lua")
        config += "[SCRIPT_...]\nSCRIPT=map2lap_flurry.lua\n"
    if "space" in worlds:
        field_script = "map2lap_forcefield.lua"
        shutil.copyfile(Path(__file__).with_name(field_script), ext/field_script)
        config += f"[SCRIPT_...]\nSCRIPT={field_script}\n"
    (ext/"ext_config.ini").write_text(config, encoding="ascii")
