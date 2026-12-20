"""Install generated music stages and find them again from their source song."""
import filecmp
import hashlib
import json
import random
import re
import secrets
import shutil
import tempfile
from pathlib import Path
from zipfile import ZipFile

from app import debugapp, musicsource, mytracks, weather
from app.paths import SRC
from track import songalpine, songpresets, songsky

MARKER = Path(mytracks.MUSIC_FILE)
STEADY_LIGHT = "map2lap_steadylight.lua"    # (in a published song track: tools/publish_track.py)
STATIONS = {
    "sunshine": ("Sunshine Live", "https://stream.sunshine-live.de/live/mp3-128/stream.sunshine-live.de/"),
    "ilove": ("I Love Radio", "https://streams.ilovemusic.de/iloveradio1.mp3"),
    "dance": ("I Love 2 Dance", "https://play.ilovemusic.de/ilm_ilove2dance/mp3-192/"),
    "hardstyle": ("I Love Hardstyle", "https://play.ilovemusic.de/ilm_ilovehardstyle/mp3-192/"),
    "bass": ("I Love Bass", "https://play.ilovemusic.de/ilm_ilovebass/mp3-192/"),
    "hiphop": ("I Love Hip Hop", "https://play.ilovemusic.de/ilm_ilovehiphop/mp3-192/"),
    "rock": ("Rock Antenne", "https://stream.rockantenne.de/rockantenne/stream/mp3"),
    "oe3": ("Ö3", "https://orf-live.ors-shoutcast.at/oe3-q2a"),
    "fm4": ("FM4", "https://orf-live.ors-shoutcast.at/fm4-q2a"),
    "nts": ("NTS 1", "https://stream-relay-geo.ntslive.net/stream"),
    "nts2": ("NTS 2", "https://stream-relay-geo.ntslive.net/stream2"),
    "paradise": ("Radio Paradise", "https://stream.radioparadise.com/mp3-192"),
    "groovesalad": ("SomaFM Groove Salad", "https://ice1.somafm.com/groovesalad-128-mp3"),
    "australia": ("Massive Dance Radio", "https://cast3.torontocast.com:1235/stream"),
    "nowyswiat": ("Radio Nowy Świat", "https://stream.nowyswiat.online/mp3"),
    "fip": ("FIP", "https://icecast.radiofrance.fr/fip-midfi.mp3"),
    "fiprock": ("FIP Rock", "https://icecast.radiofrance.fr/fiprock-midfi.mp3"),
    "3fm": ("NPO 3FM", "https://icecast.omroep.nl/3fm-bb-mp3"),
}


def _versions(ac, name=None):
    """Yield ((song, layout, preset), build time, folder, marker) for every complete install, or just the one called name."""
    for marker in Path(ac, "content/tracks").glob("map2lap_music_*/data/map2lap_music.json"):
        folder = marker.parents[1]
        if name is not None and folder.name != name:
            continue
        try:
            source = json.loads(marker.read_text(encoding="utf-8"))
            song_id, built = source["song_id"], float(source["built"])
            key = song_id, source.get("kind", "route"), source.get("preset", "space")
            if isinstance(song_id, str) and (folder / (folder.name + ".kn5")).is_file():
                yield key, built, folder, source
        except (KeyError, OSError, TypeError, ValueError):
            continue


def _latest(ac, name=None):
    """The latest complete install per song, layout and graphics preset: {key: (build time, folder, marker)}."""
    result = {}
    for key, built, folder, source in _versions(ac, name):
        if key not in result or built > result[key][0]:
            result[key] = (built, folder, source)
    return result


def installed(ac, *, name=None):
    """Find the latest complete install per song, layout and graphics preset."""
    return {key: folder for key, (_, folder, _) in _latest(ac, name).items()}


def of_song(ac, song_id):
    """Every installed track of a song, versions changed by hand included."""
    return [folder for key, _, folder, _ in _versions(ac) if key[0] == song_id]


def song_choice(song):
    """Include the automatic Circuit design for the recording in the song selector. Pure."""
    from track import songmars
    return dict(song, planet=songmars.planet(song["id"]))


def catalogue(ac):
    """List local songs with their installed graphics and layout variants for the generator page."""
    songs = [song_choice(song) for song in musicsource.songs()]
    by_id = {song["id"]: song for song in songs}
    for (song_id, kind, preset), (built, folder, source) in _latest(ac).items():
        if song_id not in by_id or preset not in songpresets.PRESETS:
            continue
        song = by_id[song_id]
        info = {**layout_info(folder, kind), "generate_ai_line": source.get("generate_ai_line", True)}
        layouts = song.setdefault("variants", {}).setdefault(preset, {})
        layouts[kind] = {"name": folder.name, "built": built, "kn5_bytes": _model_bytes(folder), **info}
        if preset == "space":
            song["track" if kind == "route" else kind] = folder.name
            song[kind+"_info"] = info
    return {"songs": songs, "presets": [(p.key, p.label) for p in songpresets.PRESETS.values()]}


def _track_ui(folder):
    """Read the built music layout, including older installs without planet metadata."""
    try:
        ui = json.loads((folder/"ui/ui_track.json").read_text(encoding="utf-8-sig"))
        return ui if isinstance(ui, dict) else {}
    except (OSError, ValueError):
        return {}


def layout_info(folder, kind):
    """Read the installed length and tuning, including music tracks built before tuning was stored."""
    from track import songcourse, songroute
    try:
        ui = _track_ui(folder)
        profile = ui.get("map2lap_music_profile")
        if profile not in songroute.PROFILES:
            profile = "mountain"
        try:
            curviness = songcourse.curviness_percent(ui.get("map2lap_music_curviness"))
        except ValueError:
            curviness = 100
        # Before Circuit had a length slider, this field named the turn style.
        setting = ui.get("map2lap_music_setting", "100")
        if kind == "circuit" and setting in ("technical", "balanced", "flowing"):
            setting = "100"
        return {"setting": setting, "length_m": float(ui["length"]),
                **({"profile": profile} if kind == "route" else {}),
                **({"curviness": curviness} if kind in ("route", "circuit") else {}),
                "design": ui.get("map2lap_music_design", "auto"), "world": ui.get("map2lap_music_world"),
                "lanes": ui.get("map2lap_lanes"), "mixed_lanes": ui.get("map2lap_mixed_lanes") is True, "traffic": (folder/"data/traffic.json").is_file()}
    except (OSError, KeyError, TypeError, ValueError, AttributeError):
        return {"setting": "100"}


def preview(folder, route):
    """Energy and section marks in camera metres along the installed route, if the song is still available."""
    import numpy as np
    from app import songnotes
    from track import songcourse, songroute
    if len(route) < 2:
        return None
    try:
        source = json.loads((folder / MARKER).read_bytes())
        _, analysis = musicsource.analysis(source["song_id"], saved_only=True)
        is_route = source.get("kind", "route") == "route"
        if is_route:
            analysis = songroute.measured(analysis)
        song = songcourse.Pace(analysis)
        # The camera travels in plan metres. The installed path includes the chosen stage
        # length and any extra room the circuit needed to fit its bends.
        length = float(np.linalg.norm(np.diff(route, axis=0), axis=1).sum())
        scale = length/song.metres(song.duration)
        if is_route:
            parts = analysis.get("sections") or songnotes.sections(song.energy, song.dt)
            sections = [(part["start_t"], part["mean_energy"]) for part in parts]
        else:
            sections = [(t, e) for t, _, e in songcourse.phrases(analysis, song.energy, song.dt, song.duration, song.bar)]
        # Keep the original time windows. The final point lets the camera reach the finish.
        inside = song.time[:-1] < song.duration
        points = np.column_stack((song.station[:-1][inside]*scale, song.time[:-1][inside], song.energy[inside])).tolist()
        points.append([length, song.duration, points[-1][2]])
        return {"points": points, "sections": [
            {"metre": float(song.metres(t)*scale), "time": t, "energy": e} for t, e in sections
            if 0 <= t < song.duration and np.isfinite(e)]}
    except (OSError, KeyError, TypeError, ValueError, IndexError, AttributeError):
        # Removing the song from the library can leave playable installed versions.
        return None


def _model_bytes(folder):
    """The size of an installed track's model."""
    return (folder / (folder.name + ".kn5")).stat().st_size


def listing(ac):
    """Every installed song track for My tracks, the latest build first, versions changed by hand included."""
    titles = {song["id"]: song["title"] for song in musicsource.songs()}
    rows = []
    for (song_id, kind, preset), built, folder, _ in _versions(ac):
        label = songpresets.PLAYBACK[preset].label if preset in songpresets.PLAYBACK else preset
        info = layout_info(folder, kind)
        if isinstance(info.get("world"), str):
            label = info["world"].title()
        elif kind == "highway" and preset == "space":
            label = "City"
        rows.append({"name": folder.name, "title": titles.get(song_id) or _ui_title(folder, label), "song_id": song_id,
                     "kind": kind, "preset": preset, "preset_label": label, "built": built, "song_file": musicsource.removable(song_id),
                     "kn5_bytes": _model_bytes(folder), **info})
    return sorted(rows, key=lambda row: -row["built"])


def _ui_title(folder, label):
    """The song's title from the installed track, for a song no longer in the library."""
    try:
        return str(json.loads((folder/"ui/ui_track.json").read_text(encoding="utf-8-sig"))["name"]).removesuffix(" · " + label).removesuffix(" · Space")
    except (OSError, KeyError, TypeError, ValueError):
        return folder.name


def unpack(archive, temporary):
    """Unpack the locally generated AC archive in temporary and read the course length before publishing."""
    with ZipFile(archive) as source:
        source.extractall(temporary)
    folder = Path(temporary, "content/tracks", archive.stem)
    length = float(json.loads((folder / "ui/ui_track.json").read_text(encoding="utf-8"))["length"])
    return folder, length


def prepare(ac, folder, song_id, started, kind, preset, *, generate_ai_line, log):
    """Mark the staged export and fit or reuse its optional AI line before publication."""
    from track import ailinestate, fastlane
    model = folder / (folder.name + ".kn5")
    # The deck solver verifies the model and route against these hashes. The spline has its own record.
    source = {"song_id": song_id, "built": started, "kind": kind, "preset": preset,
              "generate_ai_line": generate_ai_line, "files": _generated(folder, model)}
    (folder / MARKER).write_text(json.dumps(source), encoding="utf-8")
    if not generate_ai_line:
        return
    previous = installed(ac).get((song_id, kind, preset))
    circuit = kind != "route"
    cached = ailinestate.matching_build_lane(previous, model, circuit) if previous else None
    if cached is not None:
        cached.install(folder, circuit)
        log(f"AI line: reused {len(cached.metres):,} points from the previous build")
    else:
        fastlane.regenerate(model, circuit=circuit, log=log)


def install(ac, folder, title, length):
    """Publish the prepared song folder, keeping versions changed by hand and other AC tracks."""
    from track import fastlane
    source = json.loads((folder / MARKER).read_bytes())
    kind = source["kind"]
    key = source["song_id"], kind, source["preset"]
    model = folder / (folder.name + ".kn5")
    size = model.stat().st_size
    has_line = (folder / fastlane.FILE).is_file()
    install_mixer(ac)
    versions = sorted((v for v in _versions(ac) if v[0][0] == source["song_id"]), key=lambda v: v[1])
    latest = next((v for v in reversed(versions) if v[0] == key), None)
    previous = latest[2] if latest else None
    if (previous and latest[3].get("generate_ai_line", True) == source["generate_ai_line"]
            and _same_stage(folder, model, previous)):
        name = previous.name
    else:
        # AC keys lap records by folder name. Keep the last name per layout
        # across switches, even after its model has been removed.
        names = {}
        for (_, layout, _), _, old, marker in versions:
            names.update(marker.get("layout_names", {}))
            names[layout] = old.name
        name = mytracks.free_name(ac, folder.name, after=names.get(kind))
        names[kind] = name
        (folder / MARKER).write_text(json.dumps(dict(source, layout_names=names)), encoding="utf-8")
        if name != folder.name:
            model.rename(folder / (name + ".kn5"))
        folder.rename(Path(ac, "content/tracks", name))
    # Only retire other layouts after publication. An identical retry can
    # now clean up an old track that AC held open on the previous attempt.
    for _, _, old, marker in versions:
        # A retired layout can only be removed explicitly. A new build cannot recreate it.
        if marker.get("kind") == "highway":
            continue
        if old.name != name and _untouched(old, marker.get("files")):
            remove(old)
    return {"name": name, "title": title, "kind": kind, "ab_timing": kind == "route", "kn5_bytes": size,
            "tiles": 0, "area_m": None, "length_m": length, "ai_line": has_line}


def _own_config(raw):
    """CSP config without the includes and script entries Map2Lap adds at Play. Pure."""
    from track import songscenery
    raw = re.sub(rb"\[SCRIPT_\.\.\.\]\r?\nSCRIPT=map2lap_\w+\.lua\r?\n", b"", weather.without_config(raw))
    # Keep the original fingerprint when Play repairs an Ocean track's standalone lamps.
    raw = raw.replace(b"\r\n", b"\n")
    raw = raw.replace(songscenery.STANDALONE_BOX_LIGHTING.encode(), songscenery.BOX_LIGHTING.encode(), 1)
    return b"\n".join(line for line in raw.splitlines() if line.strip())


def _generated(folder, model):
    """SHA-256 by relative path of the generated files that only a driver's own edit changes.

    Play refreshes extension/map2lap_*, and Content Manager edits the track's details under ui. The AI line has its own check.
    AC itself bakes shade into the tree models when it loads the track."""
    from scenery import treefx
    digests = {}
    for path in sorted(folder.rglob("*")):
        name = "model" if path == model else path.relative_to(folder).as_posix()
        if not path.is_file() or name.startswith(("ui/", "ai/", "extension/map2lap_")):
            continue
        if name == "extension/ext_config.ini":
            digests[name] = hashlib.sha256(_own_config(path.read_bytes())).hexdigest()
        elif _tree_model(name):
            digests[name] = treefx.fingerprint(path)
        else:
            with path.open("rb") as stream:
                digests[name] = hashlib.file_digest(stream, "sha256").hexdigest()
    return digests


def _tree_model(name):
    """Whether the file called name within a track is a TreeFX model. Pure."""
    return name.startswith("extension/trees/") and name.endswith(".bin")


def _untouched(folder, made):
    """Whether an installed version still has its generated files and no AI line from elsewhere."""
    from track import ailinestate, fastlane
    if not isinstance(made, dict):
        return False
    try:
        now = _generated(folder, folder / (folder.name + ".kn5"))
    except OSError:
        return False
    return (all(now.get(name) == digest for name, digest in made.items())
            and (not (folder / fastlane.FILE).is_file() or ailinestate.previous_build_lane(folder) is not None))


def remove(folder):
    """Delete an installed version. False when another program holds it open, which leaves it complete."""
    from app import ailanejobs, trackcopy
    # AC ignores this name, and the next server start clears what a locked file leaves behind.
    gone = folder.with_name(trackcopy.TEMPORARY + folder.name)
    shutil.rmtree(gone, ignore_errors=True)
    with ailanejobs.changing(folder / (folder.name + ".kn5")):
        try:
            folder.rename(gone)
        except OSError:
            return False
    shutil.rmtree(gone, ignore_errors=True)
    return True


def _same_stage(folder, model, previous):
    """Check all newly generated files against the last install, including a renamed model on a name collision."""
    from scenery import treefx
    config = folder / "extension/ext_config.ini"
    # AC also loads splines in Practice. An unverified extra spline needs a fresh install.
    if (folder/"ai/fast_lane.ai").is_file() != (previous/"ai/fast_lane.ai").is_file():
        return False
    for source in folder.rglob("*"):
        if source == folder / MARKER or not source.is_file():
            continue
        target = previous / ((previous.name + ".kn5") if source == model else source.relative_to(folder))
        if not target.is_file():
            return False
        if source == config:
            # Play adds the managed weather include beside the stage lighting.
            if weather.without_config(source.read_bytes()) != weather.without_config(target.read_bytes()):
                return False
        elif _tree_model(source.relative_to(folder).as_posix()):
            if treefx.fingerprint(source) != treefx.fingerprint(target):
                return False
        elif not filecmp.cmp(source, target, shallow=False):
            return False
    return True


def install_mixer(ac):
    """Install the CSP mixer companion in AC for launches from Map2Lap or Content Manager."""
    source = Path(SRC, "acapp/Map2LapStageMix")
    target = Path(ac, "apps/lua", source.name)
    _install_scripts(source, target, ("manifest.ini", "Map2LapStageMix.lua"))


# Mean longitudinal spacing per lane. At 72 km/h these presets leave about
# ten, six or three seconds between cars in free flow.
TRAFFIC_SPACING = {"light": 200, "normal": 120, "dense": 65}
# Scale the 110 km/h free-flow lane limit and the CSP car model together.
# Bends and queues can still cap a driver's speed below this target.
TRAFFIC_SPEED = {"default": 1.5, "medium": 2.25, "fast": 3, "autobahn": 3.75}
TRAFFIC_MODE = "map2lap-traffic"


def audio_mix(balance):
    """Song and game gains for a balance from 0 (game) to 100 (music). Pure."""
    song = min(1., balance / 50)
    # Centre retains the existing -6 dB game mix. Beyond it, lower game
    # audio to -20 dB at the music end, keeping driving cues audible.
    game = 1 - .5 * song if balance <= 50 else .5 * .2 ** ((balance - 50) / 50)
    return {"SONG_GAIN": str(song), "GAME_GAIN": str(game)}


def _shuffle_curves(song_id, preset):
    """Use the next recording's saved timing for the sky or city, without rebuilding its road."""
    from track import songcity, songorbit
    try:
        _, analysis = musicsource.analysis(song_id, saved_only=True)
        curves = songorbit.music_curves if preset == "space" else songcity.music_curves
        return json.dumps(curves(analysis), separators=(",", ":"), allow_nan=False).encode()
    except (OSError, ValueError, KeyError, TypeError, IndexError):
        # The demo and some older imports have audio but no saved analysis.
        return b"{}"


def _shuffle_file(song_id):
    """A safe, stable cache filename for a local song ID. Pure."""
    return hashlib.sha256(song_id.encode()).hexdigest() + ".ogg"


def remove_recording(ac, song_id):
    """Remove a song's shuffle copy and local recording when the driver deletes the song file."""
    try:
        Path(ac, "cache/map2lap_music", _shuffle_file(song_id)).unlink(missing_ok=True)
    except OSError:
        return False
    return not musicsource.removable(song_id) or musicsource.remove(song_id)


def _cache_recording(key, cache, stage):
    """Copy one Ogg file to AC if changed. Skip missing downloads and undecodable imports."""
    try:
        audio = musicsource.playback(key)
        stat = audio.stat()
    except (OSError, ValueError, RuntimeError):
        return None
    dest = cache / _shuffle_file(key)
    cached = dest.stat() if dest.is_file() else None
    if not cached or (cached.st_size, cached.st_mtime_ns) != (stat.st_size, stat.st_mtime_ns):
        shutil.copy2(audio, stage/dest.name)
        (stage/dest.name).replace(dest)
    return dest.name


def _duration(path):
    """Read the radio duration from the Ogg header and last page, without decoding the song."""
    import soundfile as sf
    try:
        return sf.info(path).duration
    except (OSError, RuntimeError):
        return 0


def prepare_shuffle(ac, folder, *, live=None, alternatives=True, plan=None):
    """Stage local recordings for folder. A live drive uses PCM even with a single recording."""
    source = live or json.loads((folder / MARKER).read_bytes())
    cache = Path(ac, "cache/map2lap_music")
    cache.mkdir(parents=True, exist_ok=True)
    songs = []
    keep = set()
    # Lua states can start with the same random seed across separate drives.
    library = musicsource.songs() if alternatives else []
    random.shuffle(library)
    with tempfile.TemporaryDirectory(dir=cache) as tmp:
        stage = Path(tmp)
        for song in library:
            key = song["id"]
            if key == source["song_id"]:
                continue
            filename = _cache_recording(key, cache, stage)
            if not filename:
                continue
            entry = {"title": song["title"], "file": filename, "duration": _duration(cache/filename)}
            if plan:
                try:
                    entry["design"] = plan(key, len(songs)+1)
                except (ValueError, KeyError, TypeError, IndexError, RuntimeError, OSError):
                    # An unreadable analysis cannot enter the audio queue without a matching road.
                    continue
            songs.append(entry)
            if live:
                keep.add(filename)
                continue
            timing = stage / f"{len(songs)}.json"
            timing.write_bytes(_shuffle_curves(key, source.get("preset", "space")))
            timing.replace(cache/timing.name)
            keep.update((filename, timing.name))
        # One private pair of CSP mappings per drive. The worker needs only
        # the file names in playlist order, never titles or import paths.
        stream = secrets.token_hex(8)
        order = stage / "stream.txt"
        order.write_text("\n".join([stream, *(s["file"] for s in songs)]), encoding="ascii")
        order.replace(cache/order.name)
        playlist = stage / "playlist.json"
        data = dict(track=folder.name, songs=songs, stream=stream, duration=_duration(folder/"extension/map2lap_song.ogg"))
        if live:
            data.update(live=True, title=live["title"])
        playlist.write_text(json.dumps(data), encoding="utf-8")
        playlist.replace(cache/playlist.name)
    if not live:
        for path in cache.iterdir():
            if path.name not in keep and re.fullmatch(r"[a-f0-9]{64}\.ogg|[0-9]+\.json", path.name):
                path.unlink(missing_ok=True)
    if songs or live:
        files = [cache / name for name in sorted(keep)]
        return folder / "extension/map2lap_shuffle", [*files, cache / "playlist.json", cache / "stream.txt"]


def prepare_traffic(ac, folder, spacing, *, oncoming=False):
    """Prepare this drive's CSP mode and return its session settings."""
    from track import songtraffic
    source = Path(SRC, "acapp", TRAFFIC_MODE)
    _install_scripts(source, Path(ac, "extension/lua/new-modes", TRAFFIC_MODE),
                     ("manifest.ini", "clearance.lua", "bends.lua", "merge.lua", "lamps.lua", "incidents.lua", "mode.lua"))
    path = Path(folder, "data/traffic.json")
    data = json.loads(path.read_bytes())
    converted = songtraffic.upgrade(data, oncoming=oncoming)
    if converted is not None:
        data = converted
        path = path.with_name("map2lap_song_traffic.json")
        raw = json.dumps(data, separators=(",", ":")).encode()
        if not path.exists() or path.read_bytes() != raw:
            with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
                staged = Path(tmp, path.name)
                staged.write_bytes(raw)
                staged.replace(path)
    # Recycle Route cars at the outer edge of CSP's spawn range. Closed layouts
    # keep CSP's default 1.5 km so traffic can stay on the loop.
    settings = {"PLAN": path.name, "SPACING": str(spacing)}
    marker = Path(folder, MARKER)
    radius = 1500
    if marker.is_file() and json.loads(marker.read_bytes()).get("kind", "route") == "route":
        radius = 1000
        settings["DESPAWN_M"] = str(radius)
    # Budget for both directions from the camera along a straight, allowing
    # four lanes or the effective lane count of a wider road.
    metres = songtraffic.lane_metres(data["lanes"])
    longest = max(songtraffic.lane_metres([lane]) for lane in data["lanes"])
    drivers = max(1, round(min(metres, 2*radius*max(4, metres/longest))/spacing))
    return {**settings, "DRIVERS": str(drivers)}


def _install_scripts(source, target, names):
    """Publish changed companion scripts in the Map2Lap-owned CSP folder."""
    if target.exists() and not debugapp.ours(target):
        raise ValueError(f"The {target.name} folder belongs to another app.")
    target.mkdir(parents=True, exist_ok=True)
    for name in names:
        data = (source / name).read_bytes()
        dest = target / name
        if not dest.is_file() or dest.read_bytes() != data:
            with tempfile.TemporaryDirectory(dir=target) as tmp:
                staged = Path(tmp, name)
                staged.write_bytes(data)
                staged.replace(dest)


def street_visuals(ext, changed):
    """Stage missing graphics data for an installed track or a publish copy. Return the matching scripts."""
    names = []
    lights = ext/"map2lap_wet.json"
    if lights.is_file() and (ext/"map2lap_roadwear.json").is_file():
        from track import songwet
        if not all((ext/("map2lap_glints."+suffix)).is_file() for suffix in ("json", "png")):
            for name, data in songwet.glints(json.loads(lights.read_bytes())).items():
                changed[ext/name] = data
        names.extend(("map2lap_roadwear.lua", "map2lap_wet.hlsl"))
    if (ext/"map2lap_neoncity.json").is_file():
        shader = "map2lap_shops.hlsl" if (ext/"map2lap_shops.dds").is_file() else "map2lap_neoncity.hlsl"
        if shader == "map2lap_shops.hlsl" and not (ext/"map2lap_skyline.kn5").is_file():
            from track import songskyline
            layout = json.loads((ext/"map2lap_neoncity.json").read_bytes())
            if layout.get("highway") and layout.get("blocks"):
                for name, data in songskyline.prepare(ext, layout).items():
                    changed[ext/name] = data
        names.extend((shader, "map2lap_neoncity.lua"))
    return names


def prepare_playback(folder, song_id=None, *, ac=None, preset="space", live=False, following=(), radio=False):
    """Install soundtrack assets on a staged build or upgrade a previously installed music track at Play."""
    folder = Path(folder)
    installed = song_id is None
    if installed:
        marker = folder / MARKER
        if not marker.is_file():
            # A published song track brings everything but the companion app, which lifts its nights and lights the car.
            if ac is not None and (folder / "extension" / STEADY_LIGHT).is_file():
                install_mixer(ac)
            return
        source = json.loads(marker.read_text(encoding="utf-8"))
        song_id = source["song_id"]
        preset = source.get("preset", "space")
        if ac is not None:
            install_mixer(ac)
    graphics = songpresets.resolve(preset, installed=installed)
    ext = folder / "extension"
    ext.mkdir(exist_ok=True)
    audio = ext / "map2lap_song.ogg"
    scripts = Path(__file__).resolve().parents[1] / "track"
    config = ext / "ext_config.ini"
    original = config.read_bytes() if config.exists() else b""
    lighting = original
    if installed and graphics.space_structures:
        from track import songscenery
        lighting = songscenery.refresh_lighting(original)
    additions, changed = [], {}
    crew = "map2lap_pitcrew.lua"
    # Use the installed scene even if the song was built before underwater Circuits.
    worlds = {_track_ui(folder).get("map2lap_music_world"), *following}
    # Underwater and on the daylight Alpine pass there is no starfield: they bring their own sky.
    starfield = graphics.starfield and not worlds <= {"ocean", "alpine"}
    names = ["map2lap_soundtrack.lua"]
    if "ice" in worlds or (ext/"map2lap_sand.png").is_file():
        names.append("map2lap_flurry.lua")
    if (ext/"map2lap_ocean.lua").is_file():
        names.extend(("map2lap_ocean.lua", "map2lap_ocean.hlsl"))
    # Living lava needs only the baked lava meshes, so older Lava builds get it on Play too.
    if "lava" in worlds:
        names.extend(("map2lap_magma.lua", "map2lap_embers.lua"))
    if not live:
        names.append("map2lap_songfinish.lua")
    if starfield:
        names.extend(("map2lap_moon.lua", *songsky.TEXTURES))
    # Only the pit-equipped layouts have a marshal mount and its registered script.
    if graphics.marshal and (ext / crew).is_file():
        names.append(crew)
    if graphics.space_structures and (ext / "map2lap_jet.lua").is_file():
        names.append("map2lap_jet.lua")
    if (ext / "map2lap_orbital.lua").is_file():
        names.append("map2lap_orbital.lua")
        if installed:
            names.append("map2lap_plasma.png")
    for library in ("map2lap_barriers", "map2lap_runoff", "map2lap_alpine"):
        if (ext / (library+".json")).is_file() and (ext / (library+".kn5")).is_file():
            names.append(library+".lua")
    if (ext / "map2lap_alpineair.json").is_file():
        names.append("map2lap_alpineair.lua")
    if (ext / songalpine.SKY).is_file():
        names.append("map2lap_alpinesky.lua")
    if (ext / "map2lap_medusa.lua").is_file():
        names.append("map2lap_medusa.lua")
    if (ext / "map2lap_swim.json").is_file():
        names.append("map2lap_swim.lua")
    names.extend(street_visuals(ext, changed))
    ai_model = ext / "map2lap_ai_marshal.kn5"
    needs_model = crew in names and not ai_model.is_file()
    for name in names:
        source = (scripts / name).read_bytes()
        dest = ext / name
        if not dest.is_file() or dest.read_bytes() != source:
            changed[dest] = source
        if dest.suffix != ".lua":
            continue
        block = f"[SCRIPT_...]\nSCRIPT={name}\n".encode()
        if block not in original.replace(b"\r\n", b"\n"):
            additions.append(block)
    if starfield:
        # The planets come from the song: every build and layout of it, under any free name, gets the same sky.
        for dest, data in ((ext / songsky.JSON, songsky.planet_json(song_id)),
                           (ext / songsky.MODELS, songsky.model_bytes())):
            if not dest.is_file() or dest.read_bytes() != data:
                changed[dest] = data
    if audio.is_file() and not changed and not additions and not needs_model and lighting == original:
        return
    # Publish the config last so retries after an interrupted copy find complete scripts.
    with tempfile.TemporaryDirectory(dir=ext) as tmp:
        staged = Path(tmp)
        if needs_model:
            from track import songpit
            songpit.write_ai_marshal(staged / ai_model.name, graphics.marshal)
            (staged / ai_model.name).replace(ai_model)
        if not radio and not audio.is_file():
            shutil.copyfile(musicsource.playback(song_id), staged / audio.name)
            (staged / audio.name).replace(audio)
        for dest, data in changed.items():
            (staged / dest.name).write_bytes(data)
            (staged / dest.name).replace(dest)
        if additions or lighting != original:
            (staged / config.name).write_bytes(b"\n".join([*additions, lighting]))
            (staged / config.name).replace(config)


def _live_sky(ext, cache, key, index, design):
    """Reuse the offline panorama on repeated drives. The picture only depends on the song."""
    from track import songaquarium, songorbit
    if design == "ocean":
        if index:
            (ext/f"live_{index}_water.jpg").write_bytes(songaquarium._water(key))
        return
    if index:
        (ext/f"live_{index}_planets.json").write_bytes(songsky.planet_json(key))
    # Keep the 4K paint pass out of the game loop and out of subsequent launches.
    cache.mkdir(parents=True, exist_ok=True)
    name = hashlib.sha256(key.encode()).hexdigest()+".jpg"
    path = cache/name
    if not path.is_file():
        with tempfile.TemporaryDirectory(dir=cache) as tmp:
            image = Path(tmp)/name
            image.write_bytes(songorbit._panorama(key))
            image.replace(path)
    shutil.copyfile(path, ext/(f"live_{index}_nebula.jpg" if index else "map2lap_nebula.jpg"))


def open_station(url):
    """Open a preset MP3 stream for playback or sampling without interleaved metadata."""
    from urllib.request import Request, urlopen
    return urlopen(Request(url, headers={"User-Agent": "Map2Lap/1.0"}), timeout=10)


def _radio_sample(url):
    """Measure a short live MP3 excerpt for the starting course without saving a recording."""
    from http.client import HTTPException
    import io
    import time

    import soundfile as sf
    from app import songnotes

    try:
        with open_station(url) as stream:
            # Start with the advertised bitrate. MP3 headers, variable rates
            # and partial frames make decoded time the actual stopping rule.
            rate = str(getattr(stream, "headers", {}).get("icy-br", ""))
            size = 1250*(int(rate) if rate.isdecimal() else 128)+4096
            raw = bytearray()
            deadline = time.monotonic()+20
            while time.monotonic()<deadline and len(raw)<2*1024*1024:
                block = stream.read(min(size, 2*1024*1024-len(raw)))
                if not block:
                    break
                raw.extend(block)
                with sf.SoundFile(io.BytesIO(raw)) as audio:
                    frames = 10*audio.samplerate
                    samples = audio.read(frames, dtype="float32", always_2d=True)
                    if len(samples)==frames:
                        wav = io.BytesIO()
                        sf.write(wav, samples, audio.samplerate, format="WAV", subtype="FLOAT")
                        wav.seek(0)
                        return songnotes.measure(wav)
                    size = max(4096, int(len(raw)*(frames/max(1, len(samples))-1))+4096)
            raise ValueError("Incomplete radio audio")
    except (HTTPException, OSError, ValueError, sf.LibsndfileError) as error:
        raise ValueError("The station did not return playable MP3 audio. Try another station.") from error


def radio_options():
    """Choose the opening world and elevation independently for a three-lane mixed Route."""
    from track import songliveworld, songroute
    return dict(kind="route", lanes=3, mixed_lanes=True, profile=random.choice(songroute.PROFILES),
                design=random.choice([*songliveworld.LANDMARKS, "city"]))


def _prepare_radio(ac, folder, live):
    """Seed a road from the station and let the music worker follow the broadcast during play."""
    from track import songlive, songliveworld
    station = live["station"]
    title, url = STATIONS[station]
    worlds = [live["design"], *(d for d in [*songliveworld.LANDMARKS, "city"] if d != live["design"])]
    key = "radio_" + worlds[0]
    sample = _radio_sample(url)
    sample["song_id"] = key
    songlive.start(folder, analysis=sample, song_id=key, rolling=True, following=worlds[1:], **live)
    ext = folder/"extension"
    for i, world in enumerate(worlds):
        _live_sky(ext, Path(ac, "cache/map2lap_music/skies"), "radio_"+world, i, world)
    install_mixer(ac)
    prepare_playback(folder, key, live=True, radio=True, following=worlds[1:])
    stream = secrets.token_hex(8)
    # The session receipt owns both the originals and the private shuffle links.
    order, playlist = ext/"stream.txt", ext/"playlist.json"
    order.write_text(f"{stream}\nradio {url}\n", encoding="ascii")
    playlist.write_text(json.dumps(dict(track=folder.name, songs=[], stream=stream, live=True,
                                        radio=True, title=title)), encoding="utf-8")
    return ext/"map2lap_shuffle", [order, playlist]


def prepare_live(ac, folder, live, alternatives):
    """Plan the selected recording and stage its launch strip, soundtrack and CSP script."""
    from track import songlive, songmars, songtrack
    if "station" in live:
        return _prepare_radio(ac, folder, live)
    _, analysis = musicsource.analysis(live["song_id"])
    ext = folder/"extension"
    ext.mkdir()
    shutil.copyfile(musicsource.playback(live["song_id"]), ext/"map2lap_song.ogg")
    layouts = installed(ac) if alternatives else {}
    skies = Path(ac, "cache/map2lap_music/skies")
    start_design = songlive.options(live)["design"]
    _live_sky(ext, skies, live["song_id"], 0, start_design)
    kits = {}

    def plan(key, index):
        """Use the song's installed world for this layout, or its automatic planet."""
        existing = layouts.get((key, live["kind"], "space"))
        world = _track_ui(existing).get("map2lap_music_world") if existing else None
        try:
            design = songtrack.resolve_design(live["kind"], key, world) if world else songmars.planet(key)
        except ValueError:
            design = songmars.planet(key)
        # Live drives have no Alpine world: such a song drives on its automatic planet.
        if design == "alpine":
            design = songmars.planet(key)
        _, other = musicsource.analysis(key)
        _live_sky(ext, skies, key, index, design)
        songlive.follow(ext, index, design, {**other, "song_id": key}, live, kits)
        return design

    shuffle = prepare_shuffle(ac, folder, live=live, alternatives=alternatives, plan=plan)
    songlive.start(folder, analysis={**analysis, "song_id": live["song_id"]}, following=kits, **live)
    if start_design == "ocean" and "ocean" in kits:
        # Keep the original sea available when a playlist comes back to song zero.
        from track import songaquarium
        (ext/"live_water.jpg").write_bytes(songaquarium._water(live["song_id"]))
    install_mixer(ac)
    prepare_playback(folder, live["song_id"], live=True, following=kits)
    return shuffle
