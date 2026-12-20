"""Local generator page: http://localhost:8800

Set points on the OpenStreetMap map, look at the route (OSRM), choose the corridor width and the name, build the
track; or an area instead of a route. "My tracks": build the tracks built before again with the current release
(mytracks), as a copy, delete them, play them. "Editor": a built track in 3D (trackview). The page: web/, built from ui/. Settings
(settings.py): AC folder, Play car, CPU share, map data cache limit (mapcache), keep build files.
Only one build at a time. It runs as a process of its own (generator.py): Stop ends it with its worker processes,
and every build uses the current code (a running server would otherwise build with the code from its start).
Editor data, library and road-tool HTTP handlers live in server_editor.py, server_library.py and server_roadtools.py.

    .venv\\Scripts\\python.exe server.py
"""
import configparser
import json
import gzip
import math
import os
import queue
import re
import secrets
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
import time
import traceback
import webbrowser
from functools import lru_cache
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

from app import buildoptions, circuitlap, drivername, named, personalbest

if __name__ == "__main__":      # (before the engine loads: the python.exe left waiting stays small)
    named.restart_as("server")

import generator  # noqa: E402
import numpy as np  # noqa: E402
import plancache  # noqa: E402  (the engine's: generator put it on the path)

from app import (acplugin, ailanejobs, builtroad, csp, debugapp, feedback, mapcache, materiallibrary, objectlibrary, modeldata, mytracks, railbridges, roadbend, roadnet, roadregion, roadseparation, settings, sidewalkcuts, system, trackband, trackcode, trackcopy, trackedits, trackheights, trackkerbs, tracknative, trackstitch, tracksource, tracksurfaces,  # noqa: E402
                 trackdetail, trackinspect, trackpaint, trackview, updater, version, weather)
from app.paths import ROOT, SRC  # noqa: E402
from track import songpresets  # noqa: E402
from app import garage, garagebench, garagebodydecals, garagesidewall, musicsource, musictrack, multiplayer, official, racecarassets, raceview, sitefeed  # noqa: E402
from app import kunosimport, kunostracks, kunosview, lobby, lobbydigest, lobbyfresh  # noqa: E402
from server_editor import EditorHandlers, IMAGE_TYPES  # noqa: E402
from server_library import LibraryHandlers, MATERIAL_UPLOADS  # noqa: E402
from server_roadtools import RoadToolHandlers  # noqa: E402
from track import ailinestate, dnfparking, fastlane, kn5, obj_to_kn5, route_race  # noqa: E402

PORT = 8800
job = {"state": "idle", "log": [], "result": None, "error": None,     # state: idle running stopping stopped done error
       "progress": None, "started": None, "ended": None}              # progress: generator.PHASES {phase, done, total}
running = {"proc": None, "clearing": False}     # clearing: the map data cache is being cleared (no build)
lock, dialog_lock, play_lock = threading.Lock(), threading.Lock(), threading.Lock()
# The running build {name, clean, started, pid}: if the file is still there when the server starts, the server ended
# in the middle of a build (console window closed), and tidy_interrupted tidies up
MARK = os.path.join(ROOT, "out", "build_running.json")
BUILD_LOG = "build.log"     # a build's log among its build files (out/tracks/<name>): written only while "Keep build
                            # files" is on, replaced by the next build of the track, deleted with the build files
EDITOR_PATH = re.compile(r"/api/editor/([^/]+)/(?:index|(mesh|texture)/(\d+)\?r=([\w-]+)(?:&d=\d+)?(?:&c=[a-f0-9]*)?(?:&p=[a-f0-9]{64})?)")
MESH_BATCH_PATH = re.compile(r"/api/editor/([^/]+)/(meshes)/(\d+(?:,\d+)+)\?r=([\w-]+)")
RACE_TRACK_PATH = re.compile(r"/api/multiplayer/track/([A-Za-z0-9_-]+)/(?:index|(mesh|texture|parked|sky)/(\d+)\?r=([\w-]+))")
KUNOS_VIEW_PATH = re.compile(r"/api/kunos/view/([a-z0-9_-]+)~([a-z0-9_-]*)/(?:index|(mesh|meshes|texture)/(\d+(?:,\d+)*)\?r=([\w-]+))")
RACE_MESH_BATCH_PATH = re.compile(r"/api/multiplayer/track/([A-Za-z0-9_-]+)/(meshes)/(\d+(?:,\d+)+)\?r=([\w-]+)")
RACE_TREES_PATH = re.compile(r"/api/multiplayer/track/([A-Za-z0-9_-]+)/treefx(?:/([a-z0-9_]+)(?:/([A-Za-z0-9_-]+\.png))?)?")
COPIES_PATH = re.compile(r"/api/editor/([^/]+)/copies")
GLOW_PATH = re.compile(r"/api/editor/([^/]+)/glow/(glow_(?:fac|shp|off)_[0-2]\.png)")
SURFACE_PATH = re.compile(r"/api/editor/([^/]+)/surface")
AI_LINE_PATH = re.compile(r"/api/editor/([^/]+)/ai-line(?:\?r=([\w-]+))?")
SURFACE_PREPARE_PATH = re.compile(r"/api/editor/([^/]+)/surface/prepare")
EDITS_PATH = re.compile(r"/api/editor/([^/]+)/edits")
SAVE_PATH = re.compile(r"/api/editor/([^/]+)/save")
BRUSH_PATH = re.compile(r"/api/editor/([^/]+)/brush(/preview)?")
COPY_PATH = re.compile(r"/api/editor/([^/]+)/copy")
MOVE_PATH = re.compile(r"/api/editor/([^/]+)/move")
PROGRESS_PATH = re.compile(r"/api/editor/([^/]+)/paint-progress")
painting = {}       # {track: {"phase", "done", "total"}} of the Apply running on it (trackedits.paint), for the page's bar
TREEFX_PATH = re.compile(r"/api/editor/([^/]+)/treefx(?:/([a-z0-9_]+)(?:/([A-Za-z0-9_-]+\.png))?)?")     # (its trees, a model, its images)
BAND_PATH = re.compile(r"/api/editor/([^/]+)/band(?:/(way|preview))?")
SEPARATE_PATH = re.compile(r"/api/editor/([^/]+)/separate(?:/(way))?")
BEND_PATH = re.compile(r"/api/editor/([^/]+)/bend(?:/(way))?")
BANK_PATH = re.compile(r"/api/editor/([^/]+)/bank(?:/(way))?")
RAILBRIDGE_PATH = re.compile(r"/api/editor/([^/]+)/railbridge")
SIDEWALK_PATH = re.compile(r"/api/editor/([^/]+)/(?:sidewalk|guardrail)")
KERB_PATH = re.compile(r"/api/editor/([^/]+)/kerb/way")
STITCH_PATH = re.compile(r"/api/editor/([^/]+)/stitch/way")
LOCAL_HOSTS = ("127.0.0.1", "localhost")
TITLE_MAX = 80                  # (a track's name as Save in the Editor takes it: longer ones are cut)
WEB = os.path.join(SRC, "web")      # the page as built from ui/ (bun run build)
WEB_TYPES = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8",
             ".css": "text/css; charset=utf-8", ".png": "image/png", ".svg": "image/svg+xml"}


def log(msg):
    with lock:
        job["log"].append(str(msg))


def build_log(name, clean):
    """The file a build's log goes into (BUILD_LOG), open for writing, or None while its files are not kept."""
    if clean:
        return None
    work = os.path.join(ROOT, "out", "tracks", name)
    os.makedirs(work, exist_ok=True)
    return open(os.path.join(work, BUILD_LOG), "w", encoding="utf-8")


def run_build(args, name, clean, started, terrain_cell_m=2, parked_cars=True, tree_spacing_m=0, ground_quality="sd",
              auto_stitch=False, generate_ai_line=True, infer_sidewalks=True):
    model = Path(settings.ac_path(), "content", "tracks", name, name + ".kn5")
    with ailanejobs.changing(model, drain=True):
        _run_build(args, name, clean, started, terrain_cell_m, parked_cars, tree_spacing_m, ground_quality, auto_stitch, generate_ai_line, infer_sidewalks)


def _run_build(args, name, clean, started, terrain_cell_m, parked_cars, tree_spacing_m, ground_quality, auto_stitch, generate_ai_line, infer_sidewalks):
    code, result, keep, pid = None, None, None, None
    try:
        keep = build_log(name, clean)
        options = {"terrain_cell_m": terrain_cell_m, "parked_cars": parked_cars, "tree_spacing_m": tree_spacing_m, "ground_quality": ground_quality,
                   "infer_sidewalks": infer_sidewalks, "auto_stitch": auto_stitch, "generate_ai_line": generate_ai_line}
        p = subprocess.Popen([named.exe("build"), "-u", os.path.join(SRC, "generator.py"), "--result", *args], cwd=ROOT,
                             stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8",
                             errors="replace", env={**named.child_env(), "PYTHONIOENCODING": "utf-8",
                                                    **buildoptions.environment(options)}, **system.GROUP)
        running["proc"], pid = p, p.pid
        os.makedirs(os.path.dirname(MARK), exist_ok=True)
        with open(MARK, "w", encoding="utf-8") as f:
            json.dump({"name": name, "clean": clean, "started": started, "pid": p.pid}, f)
        for line in p.stdout:
            if line.startswith("RESULT "):
                result = json.loads(line[len("RESULT "):])
            elif line.startswith("PROGRESS "):
                with lock:
                    job["progress"] = json.loads(line[len("PROGRESS "):])
            else:
                log(line.rstrip())
                if keep:
                    keep.write(line)
                    keep.flush()        # (to read while it runs)
        code = p.wait()
        with lock:
            job["ended"] = time.time()
    except Exception as e:      # (show errors on the page rather than ending the server)
        log(traceback.format_exc())
        if keep:
            keep.write(traceback.format_exc())
        _tidy_failed(name, clean, started, pid)
        with lock:
            job.update(state="error", error=str(e), ended=time.time())
        _unmark()
        return
    finally:
        running["proc"] = None
        if keep:
            keep.close()
    with lock:
        stopped = job["state"] == "stopping"
    if stopped:
        log("Stopped.")
        tidy(name, True, started, pid=pid)      # (its build files too: Stop leaves nothing, kept or not)
        with lock:
            job["state"] = "stopped"
    elif code == 0 and result:
        if result.get("kn5") and result.get("kind") != "circuit" and not result.get("area_m"):
            result["ab_timing"] = _has_ab_timing(result["kn5"])
        with lock:
            job.update(state="done", result=result)
    else:
        _tidy_failed(name, clean, started, pid)
        with lock:
            job.update(state="error", error=f"the generator ended with exit code {code} (see the log)")
    _unmark()


def _unmark():
    try:
        os.remove(MARK)
    except OSError:
        pass


def tidy(name, clean, started, say=log, pid=None):
    """What an aborted build (Stop, or the server ended halfway) left behind: its temporary data (if clean), the plans
    its processes shared (of build process pid: killed, it never removed them itself, plancache.drop_runs) and a
    half-built track in AC. Half-built: its kn5 is missing or from this build, and its settings (data/map2lap.json,
    written last by the build) are not (AC won't load such a track). An old track the build hadn't touched yet
    (Rebuild before "Writing track folder") stays."""
    work = os.path.join(ROOT, "out", "tracks", name)
    if clean and os.path.isdir(work):
        generator.clean_up(work, say)
    if pid:
        plancache.drop_runs(os.path.join(ROOT, "cache"), pid)
    root = os.path.join(settings.ac_path(), "content", "tracks", name)
    info, kn5 = os.path.join(root, mytracks.FILE), os.path.join(root, name + ".kn5")
    done = os.path.exists(info) and os.path.getmtime(info) >= started
    touched = not os.path.exists(kn5) or os.path.getmtime(kn5) >= started
    if os.path.isdir(root) and touched and not done:
        shutil.rmtree(root, ignore_errors=True)
        say("Incomplete track removed from AC")


def _tidy_failed(name, clean, started, pid=None):
    """A failed build leaves as little as a stopped one (a full disk: the half track and, unless kept, the work folder take the room);
    its own failing changes nothing about what the page says."""
    try:
        tidy(name, clean, started, pid=pid)
    except OSError as e:
        log(f"Could not tidy up: {e}")


def tidy_interrupted():
    """On server start: if the last server ended in the middle of a build, end that build (if it still runs) and tidy
    up (tidy); the messages then show in the page's log."""
    try:
        with open(MARK, encoding="utf-8") as f:
            m = json.load(f)
    except (OSError, ValueError):
        return
    log(f"The last build (“{m['name']}”) was cut off when Map2Lap was closed: tidying up")
    pid = m.get("pid")
    if pid and system.is_python(pid):          # (still there: without a server nobody sees it any more)
        system.kill_tree(pid)
        log("Its build process was still running: stopped")
    tidy(m["name"], m.get("clean", True), m.get("started", 0.0), pid=pid)
    _unmark()
    log("Done.")


def browse_folder(start):
    """The system's folder picker (system.browse_folder), one at a time; None: cancelled."""
    with dialog_lock:
        return system.browse_folder(start)


def settings_view(s=None):
    """Return one consistent snapshot of saved settings and the active installation."""
    s = settings.load() if s is None else s
    path = settings.ac_path(s)
    return {"ac_path": path, "ac_ok": settings.is_ac(path), "clean": s["clean"], "cores": s["cores"],
            "cache_gb": s["cache_gb"], "car": s["car"], "debug_app": s["debug_app"], "weather_effects": s["weather_effects"],
            "threads": os.cpu_count() or 2, "version": version.VERSION}


def saved_in_editor(name):
    """The answer (HTTP code, response) to a build that would replace the track name, saved in the Editor: its own work, which no
    build takes the place of. None for any other name. Two titles can give one name."""
    title = mytracks.saved_in_editor(settings.ac_path(), name)
    if title is None:
        return None
    return 409, {"error": f"A track saved in the Editor is called “{title}”: a build can't replace it, choose another name"}


def new_job(title, area, width, options):
    """Keep the submitted plan with its job so a reopened page shows that build, e.g. a five-step area."""
    plan = {"title": title, "phases": generator.AREA_PHASES if area else generator.PHASES, "options": options}
    if not area:
        plan["width"] = float(width or 100)
    return dict(state="running", log=[], result=None, error=None, progress=None, started=time.time(), ended=None, plan=plan)


def _build_blocker():
    """Why another build cannot begin while the server lock is held."""
    if job["state"] in ("running", "stopping"):
        return "A build is already running"
    if csp.busy():
        return "CSP is being installed: wait for it, then build"
    if trackcopy.busy():
        return "A track is being saved in the Editor: wait for it, then try again"
    if running["clearing"]:
        return "The map data is being cleared, try again in a moment"
    if updater.state["state"] in ("downloading", "restarting"):
        return "Map2Lap is installing an update"
    return None


def start_music_build(song_id, kind="route", setting=None, mixed_lanes=False, preset="space", lanes=None,
                      generate_ai_line=True, design="auto", profile=None, curviness=None):
    """Start the selected song as a stage in the configured AC installation."""
    ac = settings.ac_path()
    if not settings.is_ac(ac):
        return 400, {"error": "Assetto Corsa folder not found: set it in Settings"}
    from track import songcourse, songtrack
    try:
        songpresets.resolve(preset)
        setting = songtrack.build_setting(kind, setting)
        lanes = songtrack.build_lanes(kind, lanes)
        profile = songtrack.build_profile(kind, profile)
        curviness = songcourse.curviness_percent(curviness)
        songtrack.resolve_design(kind, song_id, design)
    except ValueError as error:
        return 400, {"error": str(error)}
    if not isinstance(mixed_lanes, bool):
        return 400, {"error": "Mixed lanes must be true or false"}
    if not isinstance(generate_ai_line, bool):
        return 400, {"error": "AI line must be true or false"}
    song = next((entry for entry in musicsource.songs() if entry["id"] == song_id), None)
    if song is None:
        return 404, {"error": "Song not found"}
    with lock:
        if error := _build_blocker():
            return 409, {"error": error}
        if official_state["state"] == "downloading":
            return 409, {"error": "A track is already being installed"}
        if play_lock.locked() or route_race.ac_running():
            return 409, {"error": "Close Assetto Corsa before generating a music track."}
        plan = {"title": song["title"], "phases": [*songtrack.BUILD_STEPS, "ai_line", "install"],
                "options": {"generate_ai_line": generate_ai_line}, "music_song_id": song_id, "music_kind": kind,
                "music_setting": setting, "music_curviness": curviness, "music_lanes": lanes, "music_mixed_lanes": mixed_lanes,
                "music_preset": preset, "music_design": design}
        if profile is not None:
            plan["music_profile"] = profile
        started = time.time()
        job.update(state="running", log=[], result=None, error=None, progress=None, started=started, ended=None, plan=plan)
    threading.Thread(target=run_music_build,
                     args=(ac, song_id, started, kind, setting, lanes, mixed_lanes, preset, generate_ai_line, design, profile, curviness),
                     daemon=True).start()
    return 200, {"ok": True, "plan": plan}


class _MusicStopped(Exception):
    """Stop was pressed during a music build."""


def _music_step(phase):
    """Set one music build phase, or raise _MusicStopped when Stop was pressed before it."""
    with lock:
        if job["state"] == "stopping":
            raise _MusicStopped
        phases = job["plan"]["phases"]
        job["progress"] = {"phase": phase, "done": 0, "total": 1, "step": phases.index(phase) + 1, "steps": len(phases)}


def _music_heading(title, analysis, song_id, kind, setting, lanes, mixed_lanes, scene):
    """The first log lines of a music build: the song and what was chosen for it. Pure."""
    facts = [title]
    if duration := analysis.get("duration"):
        facts.append(f"{int(duration) // 60}:{int(duration) % 60:02d}")
    if bpm := analysis.get("bpm"):
        facts.append(f"{bpm:.0f} BPM")
    saved = "" if song_id == "demo" else " (saved analysis)"
    layout = f"Route, stage length {setting}%" if kind == "route" else f"Circuit, lap length {setting}%"
    return [f"Song: {', '.join(facts)}{saved}",
            f"{layout}, {scene.title()}, {lanes} lanes{', mixed' if mixed_lanes else ''}"]


def run_music_build(ac, song_id, started, kind, setting, lanes, mixed_lanes, preset, generate_ai_line,
                    design="auto", profile=None, curviness=None):
    """Write the selected stage to a temporary directory, then publish it under a free name."""
    try:
        from track import songtrack
        title, analysis = musicsource.analysis(song_id)
        scene = songtrack.resolve_design(kind, song_id, design)
        for line in _music_heading(title, analysis, song_id, kind, setting, lanes, mixed_lanes, scene):
            log(line)
        if profile:
            log(f"Elevation profile: {profile.title()}")
        if curviness is not None:
            log(f"Curviness: {curviness}%")
        with tempfile.TemporaryDirectory(prefix=".map2lap-music-", dir=Path(ac, "content/tracks")) as temp:
            archive = songtrack.build_song({**analysis, "song_id": song_id}, title, Path(temp), kind=kind, setting=setting,
                                           lanes=lanes, mixed_lanes=mixed_lanes, preset=preset, design=design, profile=profile,
                                           curviness=curviness, step=_music_step, say=log)
            folder, length = musictrack.unpack(archive, temp)
            musictrack.prepare_playback(folder, song_id, preset=preset)
            if generate_ai_line:
                _music_step("ai_line")
            musictrack.prepare(ac, folder, song_id, started, kind, preset, generate_ai_line=generate_ai_line, log=log)
            _music_step("install")
            with lock:
                if job["state"] == "stopping":
                    return
                if route_race.ac_running():
                    raise ValueError("Close Assetto Corsa and generate the track again.")
                result = musictrack.install(ac, folder, title, length)
                ended = time.time()
                result["seconds"] = ended - started
                job.update(state="done", result=result, ended=ended)
                job["progress"]["done"] = 1
                job["log"].append(f"Installed: content/tracks/{result['name']}")
    except _MusicStopped:
        pass        # (finally marks it stopped)
    except Exception as error:
        with lock:
            if job["started"] == started and job["state"] == "running":
                job["log"].append(traceback.format_exc())
                job.update(state="error", error=str(error), ended=time.time())
    finally:
        with lock:
            if job["state"] == "stopping" and job["started"] == started:
                job["log"].append("Stopped.")
                job.update(state="stopped", ended=time.time())


def start_build(name, title, points, width, area, terrain_cell_m=2, parked_cars=True, tree_spacing_m=0, ground_quality="sd",
                kind="route", *, circuit_source=None, ai_source=None, auto_stitch=False, generate_ai_line=True, infer_sidewalks=True):
    """Start a build (new and rebuild); returns (HTTP code, response)."""
    if not settings.is_ac(settings.ac_path()):
        return 400, {"error": "Assetto Corsa folder not found: set it in Settings"}
    if not area and len(points) < 2:
        return 400, {"error": "Set a start and a finish, or draw an area"}
    try:
        options = buildoptions.checked({"terrain_cell_m": terrain_cell_m, "parked_cars": parked_cars,
                                        "tree_spacing_m": tree_spacing_m, "ground_quality": ground_quality,
                                        "infer_sidewalks": infer_sidewalks, "auto_stitch": auto_stitch, "generate_ai_line": generate_ai_line, "area": area})
    except ValueError as e:
        return 400, {"error": str(e)}
    s = settings.load()
    clean = s["clean"]
    args = ["--name", name, "--title", title, "--cores", str(s["cores"]), "--cache-gb", str(s["cache_gb"])]
    if area:
        args += ["--area", *(str(float(v)) for v in area)]
    else:                           # ("--": a point like -33.9,151.2 is not an option)
        if kind == "circuit":
            args.append("--circuit")
            if circuit_source:
                args += ["--circuit-source", circuit_source]
        if ai_source:
            args += ["--ai-source", ai_source]
        args += ["--width", str(float(width or 100)), "--", *(f"{la},{lo}" for la, lo in points)]
    if clean:
        args.insert(0, "--clean")
    with lock:
        if error := _build_blocker():
            return 409, {"error": error}
        # Check under the same lock as editor saves before replacing a track.
        saved = saved_in_editor(name)
        if saved:
            return saved
        if Path(settings.ac_path(), "content/tracks", name, musictrack.MARKER).exists():
            return 409, {"error": "A music track already uses this name. Choose another track name."}
        job.update(new_job(title, area, width, options))
        started = job["started"]
        plan = job["plan"]
    threading.Thread(target=run_build, args=(args, name, clean, started, options["terrain_cell_m"],
                                           options["parked_cars"], options["tree_spacing_m"], options["ground_quality"]),
                     kwargs={"infer_sidewalks": options["infer_sidewalks"], "auto_stitch": options["auto_stitch"], "generate_ai_line": options["generate_ai_line"]}, daemon=True).start()
    return 200, {"ok": True, "plan": plan}


def delete_track(name, song_tracks=False, song_file=False):
    """Delete one of our tracks (My tracks): its AC folder and its work folder; Map2Lap tracks only, not during a
    build. Renamed first: if AC holds the kn5 open that fails and nothing is missing (instead of half deleted);
    song_tracks and song_file: what else goes with a song track (_delete_music);
    returns (HTTP code, response)."""
    root = os.path.join(settings.ac_path(), "content", "tracks", name)
    if name and os.path.isfile(os.path.join(root, musictrack.MARKER)):
        return _delete_music(Path(root), song_tracks, song_file)
    if not name or not os.path.exists(os.path.join(root, mytracks.FILE)):
        return 404, {"error": "That is not a Map2Lap track"}
    try:
        with trackcopy.alone():
            with lock:
                if job["state"] in ("running", "stopping"):
                    return 409, {"error": "Not while a build is running"}
            gone = root + ".deleting"
            shutil.rmtree(gone, ignore_errors=True)         # (left over from an earlier attempt)
            try:
                os.rename(root, gone)
            except OSError:
                return 409, {"error": "Could not delete it: close Assetto Corsa (or Content Manager's preview) and try again"}
            shutil.rmtree(gone, ignore_errors=True)
            trackedits.clear(name)
            tracknative.forget(name)
            shutil.rmtree(os.path.join(ROOT, "out", "tracks", name), ignore_errors=True)
            tracksource.tidy(settings.ac_path())            # (its source, if no copy names it)
    except trackcopy.Busy:
        return 409, {"error": "A track is being saved in the Editor: wait for it, then try again"}
    return 200, {"ok": True}


def _delete_music(folder, song_tracks=False, song_file=False):
    """Delete an installed song track and the build result that names it; returns (HTTP code, response).

    song_tracks: the song's other installed tracks too. song_file: the song's recording too, last and only
    once every chosen track is gone, so a refused delete can be tried again. "deleted" tells whether folder is gone."""
    with lock:
        if job["state"] in ("running", "stopping"):
            return 409, {"error": "Not while a build is running"}
        song_id = json.loads((folder / musictrack.MARKER).read_text(encoding="utf-8")).get("song_id")
        others = [f for f in musictrack.of_song(settings.ac_path(), song_id) if f != folder] if song_tracks else []
        if not musictrack.remove(folder):
            return 409, {"error": "Could not delete it: close Assetto Corsa (or Content Manager's preview) and try again"}
        locked = [other.name for other in others if not musictrack.remove(other)]
        gone = {folder.name, *(other.name for other in others)} - set(locked)
        if (job.get("result") or {}).get("name") in gone:
            job.update(state="idle", result=None, plan=None, progress=None)
        if locked:
            return 409, {"deleted": True, "error": "Could not delete " + ", ".join(locked)
                         + ": close Assetto Corsa (or Content Manager's preview) and try again"}
        if song_file and not musictrack.remove_recording(settings.ac_path(), song_id):
            return 409, {"deleted": True, "error": "The track is deleted. Could not delete the song file: close the program that uses it."}
    return 200, {"ok": True}


def track_facts(ac, tracks):
    """tracks (mytracks.listing) with what the page shows beside the settings: build_files, ab_timing (a route's kn5
    has A-B gates) and best_lap from AC's personal bests. Returns tracks."""
    for track in best_laps(ac, tracks):
        track["build_files"] = has_build_files(track["name"])
        if track["kind"] == "route" and not track.get("area_m") and track["kn5_bytes"]:
            name = track["name"]
            track["ab_timing"] = _has_ab_timing(os.path.join(ac, "content", "tracks", name, name + ".kn5"))
    return tracks


def best_laps(ac, tracks):
    """tracks with best_lap from AC's personal bests where there is one. Returns tracks."""
    if not tracks:
        return tracks
    times = personalbest.fastest_by_track(os.path.join(system.documents(ac), "Assetto Corsa"))
    for track in tracks:
        if (best := times.get(track["name"].casefold())) is not None:
            model, elapsed = best
            track["best_lap"] = {"car": car_name(model), "time_ms": elapsed}
    return tracks


OFFICIAL_CATALOG = os.path.join(ROOT, "out", "official-catalog.json")     # (the last catalog read: offline, it is shown)
official_state = {"state": "idle", "id": None, "done": 0, "total": 0, "error": None}


def official_catalog():
    """(entries, error): the site's catalog, saved for the next time; offline the last one saved, with a message."""
    try:
        entries = official.fetch_catalog()
    except (OSError, ValueError) as e:
        try:
            with open(OFFICIAL_CATALOG, encoding="utf-8") as f:
                entries = official.parse_catalog(json.load(f))
        except (OSError, ValueError):
            entries = []
        why = str(e) if isinstance(e, ValueError) else "The Map2Lap track list could not be reached"
        return entries, why + ("; showing the last one read" if entries else "")
    os.makedirs(os.path.dirname(OFFICIAL_CATALOG), exist_ok=True)
    with open(OFFICIAL_CATALOG, "w", encoding="utf-8") as f:
        json.dump({"schema": official.SCHEMA, "tracks": entries}, f)
    return entries, None


def official_tracks():
    """My tracks → Map2Lap: (200, {tracks, error}); the installed ones with the same facts as My tracks → Built."""
    entries, error = official_catalog()
    ac = settings.ac_path()
    mine = [t for t in mytracks.listing(ac) if t.get("official")]
    return 200, {"tracks": track_facts(ac, official.listing(entries, mine)), "error": error}


def official_install(track_id):
    """Install (or update) the official track track_id in the background (official.install, progress in
    official_state); not while AC runs (its files may be open), a build runs or another install runs.
    Returns (HTTP code, response)."""
    entry = next((e for e in official_catalog()[0] if e["id"] == track_id), None)
    if entry is None:
        return 404, {"error": "That track is not in the Map2Lap catalog"}
    return install_official_entry(entry)


def install_official_entry(entry):
    """Queue one checked catalog entry in the shared official-track installer."""
    if route_race.ac_running():
        return 409, {"error": "Close Assetto Corsa first: it may be using the track's files"}
    with lock:
        if job["state"] in ("running", "stopping"):
            return 409, {"error": "Not while a build is running"}
        if official_state["state"] == "downloading":
            return 409, {"error": "A track is already being installed"}
        official_state.update(state="downloading", id=entry["id"], done=0, total=entry.get("download_bytes") or 0, error=None)
    threading.Thread(target=_official_install, args=(settings.ac_path(), entry), daemon=True).start()
    return 200, {"ok": True}


def _official_install(ac, entry):
    try:
        official.install(ac, entry, state=official_state)
    except Exception as e:      # (any failure: the page shows it; official.install left nothing behind)
        official_state.update(state="error", error=str(e) if isinstance(e, ValueError) else
                              "The download stopped (try again)")
        return
    official_state["state"] = "done"


def race_ini():
    return os.path.join(system.documents(settings.ac_path()), "Assetto Corsa", "cfg", "race.ini")


def car_name(model):
    """A car's name from its ui_car.json (some mods: broken JSON, then the folder name)."""
    try:
        with open(os.path.join(settings.ac_path(), "content", "cars", model, "ui", "ui_car.json"),
                  encoding="utf-8-sig", errors="replace") as f:
            return str(json.loads(f.read(), strict=False).get("name") or model).strip()
    except (OSError, ValueError, AttributeError):
        return model


def cars():
    """Installed cars with skins, identifying Garage copies by their export receipt."""
    root = os.path.join(settings.ac_path(), "content", "cars")
    entries = garage.build_entries(Path(root))
    out = [{"id": d, "edited": os.path.isfile(os.path.join(root, d, "map2lap_garage.json")),
            **(entries.get(d) or {"name": car_name(d)})}
           for d in (os.listdir(root) if os.path.isdir(root) else [])
           if os.path.isdir(os.path.join(root, d, "skins")) and not garage.is_bench_copy(Path(root, d))]
    return sorted(out, key=lambda c: c["name"].lower())


def last_car():
    """The car driven last from race.ini (Content Manager writes it on every start): folder or None."""
    import configparser
    ini = configparser.ConfigParser(interpolation=None, strict=False)
    ini.optionxform = str
    try:
        ini.read(race_ini(), encoding="utf-8")
        return ini.get("RACE", "MODEL")
    except (configparser.Error, OSError, UnicodeDecodeError):
        return None


def play_car():
    """The car for Play: the one set (if still installed), else the one driven last; (folder, name) or (None,
    None)."""
    model = settings.load()["car"]
    if not (model and os.path.isdir(os.path.join(settings.ac_path(), "content", "cars", model))):
        model = last_car()
    return (model, car_name(model)) if model else (None, None)


def sun_angle(clock):
    """race.ini's [LIGHTING] SUN_ANGLE for a local clock hour, as Content Manager writes it: 16 degrees an hour from 13:00,
    below -80 and above 80 too for the hours of the night (CSP reads them). Pure."""
    return 16.0 * (clock - 13.0)


def valid_clock(clock):
    """Whether clock is an hour of the day, 0 up to 24. Pure."""
    return isinstance(clock, (int, float)) and not isinstance(clock, bool) and 0 <= clock < 24     # (NaN compares false)


@lru_cache(maxsize=128)
def _timing_points_present(path, revision):
    """Read gate names of this installed KN5 revision. Edits and rebuilds have their own revision."""
    points = kn5.scan(path)["points"]
    return route_race.has_gates(points)


def _has_ab_timing(path):
    try:
        stat = os.stat(path)
        return _timing_points_present(path, (stat.st_ino, stat.st_size, stat.st_mtime_ns))
    except (OSError, ValueError, struct.error, AssertionError):
        return False


def _opponent_limit(track_dir):
    """Available AI grid slots from the installed default layout."""
    root = Path(track_dir)
    info = mytracks.load(root) or {}
    if info.get("area") or not ((root / fastlane.ROUTE).is_file() or (root / fastlane.FILE).is_file() or mytracks.is_circuit(root)):
        return 0
    try:
        data = json.loads((root / "ui/ui_track.json").read_text(encoding="utf-8-sig"))
        pits = data.get("pitboxes")
        if type(pits) is not int and not (isinstance(pits, str) and pits.isdecimal()):
            return 0
        return max(0, min(int(pits), obj_to_kn5.SLOTS) - 1)
    except (OSError, ValueError, AttributeError):
        return 0


def _race_ai(ai, track_dir, installed, *, limit=None):
    """Validate a Race's opponent count, common strength, aggression and optional car."""
    # Aggression 50 by default: at 0 opponents held back from the car ahead and rarely overtook (2026-11-25).
    if ai is None:
        return 0, 95, 50, ""
    if not isinstance(ai, dict):
        raise ValueError("Invalid AI settings")
    opponents, strength, aggression, car = (ai.get(key, default) for key, default in
                                            (("opponents", 0), ("strength", 95), ("aggression", 50), ("car", "")))
    if limit is None:
        limit = _opponent_limit(track_dir)
    if type(opponents) is not int or not 0 <= opponents <= limit:
        raise ValueError(f"Choose up to {limit} AI opponents" if limit else "This track has no AI grid and line")
    # Content Manager's standard Quick Drive ranges. Per-car aggression is written as a percentage.
    if type(strength) is not int or not 70 <= strength <= 100:
        raise ValueError("AI strength must be 70–100%")
    if type(aggression) is not int or not 0 <= aggression <= 100:
        raise ValueError("AI aggression must be 0–100%")
    if not isinstance(car, str) or (car and car not in installed):
        raise ValueError("That opponent car is not installed")
    return opponents, strength, aggression, car


def _car_skins(ac, model):
    """Installed livery directories for a validated car, in a stable order."""
    return sorted(path.name for path in (Path(ac) / "content/cars" / model / "skins").iterdir() if path.is_dir())


def _write_race_grid(ini, player, ai, ac, installed):
    """Write AI entries into race.ini; the local player starts behind the opponents."""
    opponents, strength, aggression, opponent_car = ai
    if not opponents:
        return
    model = ini["RACE"]["MODEL"]
    opponent_car = opponent_car or model
    if opponent_car not in installed:
        raise ValueError("That opponent car is not installed")
    skins = _car_skins(ac, opponent_car)
    if not skins:
        raise ValueError("The opponent car has no installed skins")
    if opponent_car == model and (skin := ini[player].get("SKIN", ini["RACE"].get("SKIN"))) in skins:
        skins.remove(skin)
        skins.append(skin)
    ini["RACE"].update({"CARS": str(opponents + 1), "AI_LEVEL": "100"})
    ini["SESSION_0"]["STARTING_POSITION"] = str(opponents + 1)
    for i in range(opponents):
        ini[f"CAR_{i + 1}"] = {
            "MODEL": opponent_car, "SKIN": skins[i % len(skins)], "SETUP": "", "MODEL_CONFIG": "",
            "AI_LEVEL": str(strength), "AI_AGGRESSION": str(aggression), "DRIVER_NAME": f"AI {i + 1}",
            "BALLAST": "0", "RESTRICTOR": "0", "NATION_CODE": "", "NATIONALITY": "",
        }


def _watch_best(race_file, track, car):
    """Watch a timed session's result independently of the Play request."""
    started_ns = os.stat(race_file).st_mtime_ns
    documents = os.path.dirname(os.path.dirname(race_file))
    threading.Thread(target=personalbest.watch, args=(documents, track, car, started_ns), daemon=True).start()


def _previous_best(ac, race_file, ini, resume=False):
    """Pick up the last timed local drive if the server wasn't around when AC closed."""
    track = ini.get("RACE", "TRACK", fallback="")
    car = ini.get("RACE", "MODEL", fallback="")
    session = ini.get("SESSION_0", "TYPE", fallback="")
    if (not track or generator.slug(track) != track or not car or
            (session != "3" and ini.get("RACE", "CARS", fallback="") != "1") or
            ini.get("RACE", "CONFIG_TRACK", fallback="") or
            ini.get("REMOTE", "ACTIVE", fallback="0") != "0" or session not in ("1", "3", "4")):
        return
    directory = os.path.join(ac, "content", "tracks", track)
    if not mytracks.is_circuit(directory):
        if session == "3" and ini.get("SESSION_0", "LAPS", fallback="") != "1":
            return
        if not _has_ab_timing(os.path.join(directory, track + ".kn5")):
            return
    try:
        if resume and system.running("acs.exe"):
            _watch_best(race_file, track, car)
        else:
            documents = os.path.dirname(os.path.dirname(race_file))
            personalbest.import_result(documents, track, car, os.stat(race_file).st_mtime_ns)
    except (OSError, UnicodeError) as error:
        print(f"Assetto Corsa Personal Best could not be saved: {error}", flush=True)


def _resume_best():
    """Recheck the last timed session when the generator page starts."""
    import configparser
    ac = settings.ac_path()
    if not ac:
        return
    race_file = race_ini()
    ini = configparser.ConfigParser(interpolation=None, strict=False)
    try:
        ini.read(race_file, encoding="utf-8-sig")
    except (configparser.Error, UnicodeError):
        return
    _previous_best(ac, race_file, ini, resume=True)


def _retire_route_layouts(ac):
    """On server startup, remove Map2Lap's old green-to-finish layouts while AC is closed."""
    if not ac or route_race.ac_running():
        return
    for config in (Path(ac) / "content/tracks").glob(f"*/{route_race.RACE}"):
        folder = config.parent
        if not (folder / mytracks.FILE).is_file() or not (folder / route_race.PRACTICE_MODEL).is_file():
            continue
        try:
            if route_race.remove_race_layout(folder / f"{folder.name}.kn5"):
                print(f"Removed old Route Race layout from {folder}", flush=True)
        except (OSError, UnicodeError) as error:
            print(f"Could not remove old Route Race layout from {folder}: {error}", flush=True)


def _play_blocker():
    """Why AC cannot start right now, while the server lock is held."""
    if job["state"] in ("running", "stopping"):
        return "Not while a build is running"
    if csp.busy():
        return "CSP is being installed: wait for it, then play"
    if system.running("acs.exe"):
        return "Assetto Corsa is already running"
    if settings.ac_path() and multiplayer.pending(Path(race_ini())):
        return "A drive is already being prepared"
    return None


def _grid_now(snapshot):
    """The cached grid with its server clock advanced since receipt, including during a short reconnect. Pure."""
    grid = snapshot["grid"]
    if grid is None:
        return None
    return {**grid, "server_time_ms": grid["server_time_ms"] + int(1000 * snapshot["grid_age_s"])}


def fresh_grid():
    """The current official grid for an action, asking the site only if the stream has no current grid."""
    snapshot = feed.snapshot()
    return _grid_now(snapshot) if sitefeed.fresh(snapshot, "grid") else multiplayer.site_get("races/next")


def join_multiplayer(race_id):
    """Start only the signed-in installation's current race; no address or password from browser input."""
    if not play_lock.acquire(blocking=False):
        raise multiplayer.Refused("A drive is already being prepared.")
    try:
        ac = Path(settings.ac_path() or "")
        _remote_ready(ac)
        asked = time.monotonic()
        next_race = fresh_grid()
        ticket = next_race.get("join")
        if not ticket or ticket["race_id"] != race_id or ticket["start_at_ms"] <= next_race["server_time_ms"]:
            raise multiplayer.Refused("The join window for this race has closed.")
        if not multiplayer.installed(ac, ticket["track"], ticket.get("track_version")):
            raise multiplayer.Refused("Install the race's track version first.")
        if not multiplayer.has_car(ac, ticket["car"]):
            raise multiplayer.Refused("The assigned car is not installed.")
        def still_open():
            if (time.monotonic() - asked) * 1000 >= ticket["start_at_ms"] - next_race["server_time_ms"]:
                raise multiplayer.Refused("The race has started. Enter the next grid.")
        _launch_remote(ac, ticket, still_open)
        return {"ok": True}
    finally:
        play_lock.release()


def _remote_ready(ac):
    """Refused when AC at ac cannot join a server now: no AC, AC or a build running, Steam or Proton missing."""
    if not (ac / "acs.exe").is_file():
        raise multiplayer.Refused("Choose your Assetto Corsa installation in Settings.")
    with lock:
        if error := _play_blocker():
            raise multiplayer.Refused(error)
    if not system.ensure_steam():
        raise multiplayer.Refused("Start Steam and sign in, then try again.")
    if not system.WIN and not system.proton(str(ac)):
        raise multiplayer.Refused("Drive once in Assetto Corsa via Steam so Map2Lap can find Proton.")


def _launch_remote(ac, ticket, still_open=lambda: None):
    """Start AC at ac on the server of ticket (multiplayer.prepare's fields), its conditions as the track's weather;
    race.ini comes back when AC ends (multiplayer.watch). still_open: raises Refused when the join came too late."""
    skins = _car_skins(str(ac), ticket["car"])
    path = Path(race_ini())
    effects = settings.load()["weather_effects"]
    conditions = weather.parse(ticket.get("conditions") or {}, windscreen_snow=False)
    with lock:
        if error := _play_blocker():
            raise multiplayer.Refused(error)
        if official_state["state"] == "downloading":
            raise multiplayer.Refused("Wait until the track installation finishes.")
        try:
            with trackcopy.alone():
                if ticket.get("source") != "kunos":
                    weather.install_track(ac / "content/tracks" / ticket["track"], conditions, effects=effects)
                    musictrack.prepare_playback(ac / "content/tracks" / ticket["track"], ac=ac)
                weather.install_controller(ac)
        except trackcopy.Busy:
            raise multiplayer.Refused("Wait for the Editor save before starting this race.") from None
        still_open()
        try:
            acplugin.install(ac)  # its green clock times the server's Map2Lap route as offline
        except (OSError, UnicodeError) as error:
            print(f"AC timing plugin could not be installed: {error}", flush=True)
        multiplayer.prepare(path, ticket, skins[0] if skins else "", effects=effects, ac=ac)
        _start_temporary_session(ac, path, effects)


def _start_temporary_session(ac, path, effects, shuffle=None):
    """Start AC with the prepared race.ini at path and restore the session if launch fails."""
    try:
        multiplayer.watch(path)
        system.start_ac(str(ac), weather_effects=effects, shuffle=shuffle)
    except Exception:
        multiplayer.restore(path)
        raise


# Self-hosted lobbies (app/lobby.py): this installation hosts at most one and is a member of at most one.
def _feed_busy():
    """Keep the site connection for a host, a member or an unfinished multiplayer launch after the tab closes."""
    if hosting.phase != "closed":
        return True
    snapshot = feed.snapshot()
    if sitefeed.fresh(snapshot, "lobby"):
        member = snapshot["lobby"] or snapshot.get("member_lobby")
    else:
        member = lobby_member["id"] or snapshot["lobby"] or snapshot.get("member_lobby")
    return bool(member or (settings.ac_path() and multiplayer.pending(Path(race_ini()), online_only=True)))


feed = sitefeed.SiteFeed(busy=_feed_busy)
hosting = lobby.Hosting(feed=feed)
# Serialize member actions with background progress so a late report cannot undo a completed check or leave.
member_lock = threading.RLock()
progress_lock = threading.Lock()
progress_worker, last_progress = None, (None, float("-inf"))
lobby_member = {"id": None, "state": None, "checksum": None, "track": None}   # state: checking, building, ready, failed
LOBBY_ID = re.compile(r"[0-9a-f-]{36}")
JOIN_REASONS = {"version": "The host uses another Map2Lap version: both need the same to build the same track",
                "data": "The host built on other map data (a newer Overture release or OSM tags): the host should "
                        "rebuild and open the lobby again"}


def lobby_overview():
    """GET /api/lobby: this installation's tracks with why each cannot be hosted (None: it can), the site's open
    lobbies (error: why they could not be read), the hosting state and this installation's membership."""
    ac = settings.ac_path()
    tracks = []
    if ac:
        built = [track for track in mytracks.listing(ac) if not track.get("edited")]
        current = lobbyfresh.current_data(False) if any(not t.get("official") for t in built) else {}
        for t in built:
            tracks.append(lobby.build_choice(Path(ac, "content/tracks", t["name"]), t, time.time(), current))
        tracks.extend(kunostracks.listing(ac))
    snapshot = feed.snapshot()
    lobbies = [{**item, "members": len(item["members"])} for item in snapshot["lobbies"] or ()]
    error = snapshot.get("error")
    if not sitefeed.fresh(snapshot, "lobbies") and (snapshot["silent_s"] or 0) >= 10:
        error = error or "Lobby service unavailable. Reconnecting…"
    return {"tracks": tracks, "lobbies": lobbies, "error": error, "hosting": hosting.state(),
            "member": dict(lobby_member), "fresh_s": lobbyfresh.FRESH_S}


def _member_state(lobby_id, state, **extra):
    """Tell the site this member's build state; remembered here for the page."""
    lobby.report(lobby_id, {"state": state, **extra})
    lobby_member.update(id=lobby_id, state=state, reason=extra.get("reason"))


def _build_progress(lobby_id):
    """Queue this member's latest build progress or completion check without holding up a page read."""
    global progress_worker, last_progress
    if lobby_member["id"] != lobby_id or lobby_member["state"] != "building":
        return
    with lock:
        running = job["state"] in ("running", "stopping")
        progress = job.get("progress")
    fraction = None
    if running:
        if not isinstance(progress, dict) or not progress.get("steps"):
            return
        done = progress["step"] - 1 + (progress["done"] / progress["total"] if progress.get("total") else 0)
        fraction = round(min(1, done / progress["steps"]), 3)

    def send():
        with member_lock:
            if lobby_member["id"] != lobby_id or lobby_member["state"] != "building":
                return
            try:
                if running:
                    lobby.report(lobby_id, {"state": "building", "progress": fraction})
                else:
                    lobby_check(lobby_id)
            except multiplayer.Refused as exc:
                lobby.log.info("Could not report lobby build state: %s", exc)

    with progress_lock:
        if progress_worker and progress_worker.is_alive():
            return
        now = time.monotonic()
        if last_progress[0] == (lobby_id, running) and now - last_progress[1] < 3:
            return
        last_progress = ((lobby_id, running), now)
        progress_worker = threading.Thread(target=send, name="Lobby build report", daemon=True)
        progress_worker.start()


def _own_lobby(snapshot, lobby_id, *, current=False):
    """The matching private lobby view, optionally requiring receipt on the current connection. Pure."""
    require_fresh = current or sitefeed.fresh(snapshot, "lobby")
    for topic in ("lobby", "member_lobby"):
        own = snapshot.get(topic)
        if own and own["id"] == lobby_id and (not require_fresh or sitefeed.fresh(snapshot, topic)):
            return own
    return None


def session_lobbies(snapshot):
    """The host and guest cards for this installation, without connection details or private track codes."""
    cards = []
    for topic in ("lobby", "member_lobby"):
        view = snapshot.get(topic)
        if not view or not view.get("you") or (sitefeed.fresh(snapshot, "lobby") and not sitefeed.fresh(snapshot, topic)):
            continue
        _build_progress(view["id"])
        build_failed = (lobby_member["id"] == view["id"] and lobby_member["state"] == "failed"
                        and lobby_member.get("reason") == "build")
        cards.append({**{k: view.get(k) for k in ("id", "title", "you", "car", "kind", "session", "starts", "slots")},
                      "members": [{k: m.get(k) for k in ("name", "state", "progress", "reason", "host")}
                                  for m in view["members"]],
                      "build_error": "Your build differs from the host's track." if build_failed else None,
                      "can_drive": sitefeed.fresh(snapshot, topic) and bool(view.get("ticket"))})
    return cards


def lobby_view(lobby_id):
    """Read the selected lobby locally. Only the private view for this installation can enable Drive."""
    snapshot = feed.snapshot()
    own = _own_lobby(snapshot, lobby_id)
    view = own or next((item for item in snapshot["lobbies"] or () if item["id"] == lobby_id), None)
    if view is None:
        if sitefeed.fresh(snapshot, "lobbies") and sitefeed.fresh(snapshot, "lobby"):
            raise multiplayer.Refused("No such lobby.", 404)
        raise multiplayer.Refused("Lobby service unavailable. Reconnecting…", 503)
    if own and own.get("you") == "member" and lobby_member["id"] is None and _own_lobby(snapshot, lobby_id, current=True):
        with member_lock:
            if lobby_member["id"] is None:
                _check_joined_track(lobby_id, own)
    if own and own.get("you"):
        _build_progress(lobby_id)
    return {**{k: v for k, v in view.items() if k not in ("ticket", "info")},
            "you": own.get("you") if own else None, "can_drive": bool(own and own.get("ticket")),
            "member": dict(lobby_member) if lobby_member["id"] == lobby_id else None}


def _matching_lobby_track(folder, expected):
    """Whether the installed KN5 and driving surfaces in folder match the host's checksum."""
    try:
        return bool(expected and any(folder.glob("*.kn5")) and lobbydigest.driving_checksum(folder) == expected)
    except (OSError, ValueError, struct.error):
        return False


def _lobby_content_installed(ac, view):
    """Check the Kunos layout or numbered Map2Lap release selected by the host."""
    if view["source"] == "kunos":
        return kunostracks.entry(ac, view["track"], view.get("layout", ""))
    release = view.get("track_version")
    return ac and type(release) is int and release > 0 and multiplayer.installed(Path(ac), view["track"], release)


def _check_lobby_content(lobby_id, view):
    """Report readiness for a lobby whose guests install the selected course."""
    track = view["track"]
    installed = _lobby_content_installed(settings.ac_path(), view)
    lobby_member.update(id=lobby_id, track=track, checksum=None)
    if installed:
        _member_state(lobby_id, "ready")
    else:
        _member_state(lobby_id, "failed", reason="content")
    return dict(lobby_member)


def _check_joined_track(lobby_id, view):
    """Adopt the joined membership. Verify an existing track once and report readiness without starting a build."""
    if lobby_member["id"] == lobby_id and lobby_member["state"] in ("building", "ready"):
        return
    if view.get("source") in ("kunos", "official"):
        return _check_lobby_content(lobby_id, view)
    track = view.get("track")
    ac = settings.ac_path()
    folder = Path(ac, "content", "tracks", track) if ac and multiplayer._FOLDER.fullmatch(track or "") else None
    if folder and folder.is_dir() and not view.get("info"):
        # A restored membership comes from the stream, which omits private build information.
        view = multiplayer.site_get(f"lobbies/{lobby_id}")
        if view.get("you") != "member" or view.get("track") != track:
            return
    expected = (view.get("info") or {}).get("checksum")
    lobby_member.update(id=lobby_id, state="checking", reason=None, track=track, checksum=expected)
    try:
        if folder and _matching_lobby_track(folder, expected):
            reason = lobbyfresh.join_check(view, lobbyfresh.current_data(True))
            if reason:
                _member_state(lobby_id, "failed", reason=reason)
            else:
                _member_state(lobby_id, "ready")
    finally:
        if lobby_member["state"] == "checking":
            lobby_member["state"] = None


def lobby_join(lobby_id, password):
    """Join the lobby and report an already installed matching track as ready."""
    view = lobby.request(f"{lobby_id}/join", {"name": multiplayer.driver(Path(race_ini())), "password": password})
    if view.get("you") == "member":
        _check_joined_track(lobby_id, view)
    return {k: v for k, v in view.items() if k not in ("ticket", "info")}


def lobby_build(lobby_id):
    """Build the lobby's track from its code under the host's folder name, unless it is there already (the same
    checksum: ready at once). Never replaces another track of that name. Refused (and reported to the site as failed
    with its reason) when this installation cannot build it the same."""
    ac = settings.ac_path()
    if not ac:
        raise multiplayer.Refused("Choose your Assetto Corsa installation in Settings.")
    view = multiplayer.site_get(f"lobbies/{lobby_id}")
    if view.get("you") is None:
        raise multiplayer.Refused("Join the lobby first.")
    if view.get("source") in ("kunos", "official"):
        return _check_lobby_content(lobby_id, view)
    if reason := lobbyfresh.join_check(view, lobbyfresh.current_data(True)):
        _member_state(lobby_id, "failed", reason=reason)
        raise multiplayer.Refused(JOIN_REASONS[reason])
    track, expected = view["track"], view["info"]["checksum"]
    if not multiplayer._FOLDER.fullmatch(track or ""):
        raise multiplayer.Refused("The lobby names no valid track folder.")
    folder = Path(ac, "content", "tracks", track)
    lobby_member.update(id=lobby_id, checksum=expected, track=track)
    if folder.exists():
        if _matching_lobby_track(folder, expected):
            _member_state(lobby_id, "ready")
            return dict(lobby_member)
        raise multiplayer.Refused(f"You have another track named {track}. Rename or delete it to join this lobby.")
    try:
        code = trackcode.decode(view["info"]["code"])
    except trackcode.BadCode as e:
        raise multiplayer.Refused(f"The lobby's track code is not valid: {e}") from None
    status, answer = start_build(track, code["title"] or view.get("title") or track, code.get("points") or [],
                                 code.get("width"), code.get("area"), code["terrain_cell_m"], code["parked_cars"],
                                 code["tree_spacing_m"], code["ground_quality"], kind=code.get("kind", "route"),
                                 infer_sidewalks=code["infer_sidewalks"], auto_stitch=code["auto_stitch"], generate_ai_line=code["generate_ai_line"])
    if status != 200:
        raise multiplayer.Refused(answer.get("error") or "The build could not start.", status)
    # The build is already running locally. Its completion still needs a checksum and report after a timeout.
    lobby_member["state"] = "building"
    lobby.report(lobby_id, {"state": "building", "progress": 0})
    return dict(lobby_member)


def lobby_check(lobby_id):
    """After the build: ready when the built track's checksum is the host's, else failed ("build")."""
    if lobby_member["id"] != lobby_id or lobby_member["state"] not in ("building", "failed"):
        return dict(lobby_member)
    if lobby_member.get("reason") == "content":
        return dict(lobby_member)
    with lock:
        state = job["state"]
    if state in ("running", "stopping"):
        raise multiplayer.Refused("The track is still being built.")
    folder = Path(settings.ac_path() or "", "content", "tracks", lobby_member["track"])
    same = state == "done" and _matching_lobby_track(folder, lobby_member["checksum"])
    if same:
        _member_state(lobby_id, "ready")
    else:
        _member_state(lobby_id, "failed", reason="build")
    return dict(lobby_member)


def lobby_drive(lobby_id):
    """Start AC on the lobby's acServer with the ticket the site gives a ready member (or the host) after a start;
    the host drives on its own PC's server. Not while AC, a build or a CSP install runs."""
    if not play_lock.acquire(blocking=False):
        raise multiplayer.Refused("A drive is already being prepared.")
    try:
        ac = Path(settings.ac_path() or "")
        _remote_ready(ac)
        view = _own_lobby(feed.snapshot(), lobby_id, current=True)
        if view is None:
            view = multiplayer.site_get(f"lobbies/{lobby_id}")
        ticket = view.get("ticket")
        if not ticket:
            raise multiplayer.Refused("The host has not started yet, or your track is not ready.")
        if hosting.state()["lobby"] == lobby_id:
            ticket = {**ticket, "host": "127.0.0.1"}
        if ticket.get("source") in ("kunos", "official"):
            if not _lobby_content_installed(ac, ticket):
                message = ("Install the lobby’s Kunos track and layout in Steam." if ticket["source"] == "kunos"
                           else "Install the lobby’s Map2Lap track version in My tracks.")
                raise multiplayer.Refused(message)
        elif not multiplayer.installed(ac, ticket["track"], None):
            raise multiplayer.Refused("Build the lobby's track first.")
        if not multiplayer.has_car(ac, ticket["car"]):
            raise multiplayer.Refused("The lobby's car is not installed.")
        _launch_remote(ac, ticket)
        if view.get("you") == "host":
            hosting.driver_launched(lobby_id, ticket["password"], Path(race_ini()))
        return {"ok": True}
    finally:
        play_lock.release()


def lobby_host(body):
    """Open a lobby on an own build, published track or Kunos layout with the options in body."""
    ac = settings.ac_path()
    if not ac:
        raise multiplayer.Refused("Choose your Assetto Corsa installation in Settings.")
    name = body.get("track")
    if not isinstance(name, str) or not multiplayer._FOLDER.fullmatch(name):
        raise multiplayer.Refused("Choose an installed track.", 400)
    source, layout = body.get("source", "m2l"), body.get("layout", "")
    if source not in ("m2l", "official", "kunos") or not isinstance(layout, str) or (layout and source != "kunos"):
        raise multiplayer.Refused("Choose a valid track source and layout.", 400)
    clock = body.get("clock", 13)
    if not valid_clock(clock):
        raise multiplayer.Refused("Choose a time of day.", 400)
    car = body.get("car")
    if not multiplayer.has_car(Path(ac), car):
        raise multiplayer.Refused("That car is not installed.", 400)
    laps = body.get("laps")
    if laps is not None and (not isinstance(laps, int) or isinstance(laps, bool) or not 1 <= laps <= 99):
        raise multiplayer.Refused("Laps must be 1 to 99.", 400)
    try:
        conditions = weather.parse(body.get("weather") or {})
    except ValueError as e:
        raise multiplayer.Refused(str(e), 400) from None
    password = body.get("lobby_password") or None
    if password is not None and (not isinstance(password, str) or len(password) > 64):
        raise multiplayer.Refused("The lobby password is at most 64 characters.", 400)
    slots = body.get("slots", lobbyfresh.MAX_PLAYERS)
    if not isinstance(slots, int) or isinstance(slots, bool) or not 2 <= slots <= lobbyfresh.MAX_PLAYERS:
        raise multiplayer.Refused(f"Places must be 2 to {lobbyfresh.MAX_PLAYERS}.", 400)
    with lock:
        if error := _play_blocker():
            raise multiplayer.Refused(error)
    options = {"car": car, "laps": laps or 3, "sun_angle": sun_angle(clock), "weather": conditions, "slots": slots,
               "lobby_password": password, "name": multiplayer.driver(Path(race_ini()))}
    if "session" in body:
        options["session"] = body["session"]
    return hosting.open(ac, Path(ac, "content", "tracks", name), {**options, "source": source, "layout": layout})


def shutdown():
    """Map2Lap ends: a hosted lobby closes (acServer stops, the router's ports close, the site forgets it)."""
    feed.stop()
    hosting.close()


def start_bench(body):
    """Run an installed car on the Kunos 2 km straight in still, dry conditions."""
    model = body.get("model") if isinstance(body, dict) else None
    if not isinstance(model, str) or not model:
        return 400, {"error": "Choose an installed car."}
    mode, test = body.get("mode", "auto"), body.get("test", "full")
    if mode not in ("auto", "manual") or test not in ("full", "zeroTo100", "fortyTo80", "brake80", "zeroTo200", "eightyTo160"):
        return 400, {"error": "Choose a test bench driving mode and measurement."}
    build = body.get("build")
    if "build" in body and not isinstance(build, dict):
        return 400, {"error": "Choose a valid test bench draft."}
    if not csp.inspect(settings.ac_path()).get("enabled"):
        return 409, {"error": "Enable CSP before starting the test bench."}
    return play("ks_drag", 13, {}, model, session="practice", stock_layout="drag2000",
                skin=body.get("skin") if build is None else None, grip="Optimum", bench=(mode, test, build))


def _launch_play(ac, track_file, race_file, ini, selected_weather, effects, *, timed, record=False, stock=False, disabled_assists=(), music_oncoming=False, live=None, bench=False):
    """Prepare the track and launch one AC session while status requests remain independent."""
    name = ini.get("RACE", "TRACK")
    live_folder = None
    bench_car = None
    if not play_lock.acquire(blocking=False):
        return 409, {"error": "A drive is already being prepared"}
    try:
        with lock:
            if error := _play_blocker():
                return 409, {"error": error}
        ini.remove_option("RACE", "__MAP2LAP_HEADLESS")
        if bench:
            mode, test, draft = bench
            # CSP 0.2.11 is the first build verified with the limited physics channel.
            headless = mode == "auto" and (csp.inspect(ac).get("build") or 0) >= 3465
            selected = ini["RACE"]["MODEL"]
            if draft is not None or headless:
                # Export under play_lock, outside the status lock. A continuation
                # can select a livery that only exists on the original donor.
                try:
                    if headless:
                        if not acplugin.install(ac):
                            return 409, {"error":"Close Assetto Corsa before starting the bench."}
                        ini["RACE"]["__MAP2LAP_HEADLESS"] = "1"
                    skin = draft["skin"] if draft is not None else ini["RACE"]["SKIN"]
                    if draft is None:
                        copy = garage.bench_copy(ac, selected, skin)
                    else:
                        copy = garage.install(ac, draft, bench_model=selected, headless=headless)
                except garage.InstallConflict as error:
                    return 409, {"error": str(error)}
                except (OSError, ValueError, KeyError, AttributeError, TypeError, EOFError,
                        struct.error, configparser.Error, AssertionError, ImportError):
                    return 400, {"error": "Could not prepare the draft for AC. Check the original car and its parts."}
                bench_car = dict(folder=str(Path(ac, "content/cars", copy["id"])), revision=copy["revision"])
                ini["RACE"].update(MODEL=copy["id"], SKIN=skin)
                player = next(section for section in ini.sections() if section.upper() == "CAR_0")
                ini[player]["SKIN"] = skin
        try:
            track_dir = os.path.dirname(track_file)
            shuffle = None
            if not stock:
                try:
                    alternatives = ini.getboolean("MAP2LAP_AUDIO", "SHUFFLE", fallback=False)
                    if live:
                        Path(track_dir).mkdir()
                        live_folder = Path(track_dir)
                        shuffle = musictrack.prepare_live(ac, live_folder, live, alternatives)
                        ini["MAP2LAP_AUDIO"]["SHUFFLE"] = "1"
                    else:
                        musictrack.prepare_playback(track_dir, ac=ac)
                    if alternatives and not live:
                        shuffle = musictrack.prepare_shuffle(ac, Path(track_dir))
                        if not shuffle:
                            ini.remove_option("MAP2LAP_AUDIO", "SHUFFLE")
                except (OSError, ValueError, RuntimeError) as error:
                    return 409, {"error": f"Could not prepare the stage soundtrack: {error}"}
                if "MAP2LAP_TRAFFIC" in ini:
                    try:
                        traffic = ini["MAP2LAP_TRAFFIC"]
                        traffic.update(musictrack.prepare_traffic(ac, track_dir, traffic.getint("SPACING"),
                                                                  oncoming=music_oncoming))
                    except (OSError, ValueError, KeyError) as error:
                        return 409, {"error": f"Could not prepare song traffic: {error}"}
                weather.install_track(track_dir, weather.scenery_options(ini, selected_weather), effects=effects)
            if ini.get('LIGHTING', '__CM_WEATHER_CONTROLLER', fallback='') == 'map2lap':
                weather.install_controller(ac)
        except OSError as error:
            return 409, {"error": f"Weather could not be prepared: {error}"}
        with lock:
            if error := _play_blocker():
                return 409, {"error": error}
            if not stock and ini.getint("RACE", "CARS") > 1 and ini.getint("SESSION_0", "TYPE") == 3:
                try:
                    with trackcopy.alone():
                        if route_race.ac_running():
                            return 409, {"error": "Assetto Corsa is using the track"}
                        dnfparking.install(Path(track_file))
                except trackcopy.Busy:
                    return 409, {"error": "Wait for the current Editor save before racing"}
                except OSError as error:
                    return 409, {"error": f"Could not prepare retired AI parking: {error}"}
            if not stock and ini.getint("SESSION_0", "TYPE") == 3:
                try:
                    acplugin.install(ac)
                except (OSError, UnicodeError) as error:
                    print(f"AC timing plugin could not be installed: {error}", flush=True)
            def start():
                nonlocal live_folder, bench_car
                if stock or disabled_assists or shuffle or ini.get("RACE", "__CM_CUSTOM_MODE", fallback="") == musictrack.TRAFFIC_MODE:
                    path = Path(race_file)
                    precipitation = Path(track_dir) if stock and effects and selected_weather["kind"] in ("rain", "snow") else None
                    multiplayer.prepare_session(path, ini, precipitation=precipitation, disabled_assists=disabled_assists,
                                                shuffle=shuffle, live_folder=live_folder, bench_car=bench_car)
                    live_folder = bench_car = None  # The session receipt owns cleanup from here.
                    _start_temporary_session(ac, path, effects, shuffle[0] if shuffle else None)
                    return
                with open(race_file, "w", encoding="utf-8") as f:
                    ini.write(f, space_around_delimiters=False)
                system.start_ac(ac, weather_effects=effects)
            ini.remove_option("RACE", "__MAP2LAP_RECORDING")
            ini.remove_option("RACE", "__MAP2LAP_STAGE")
            ini.remove_option("RACE", "__MAP2LAP_BENCH")
            ini.remove_option("RACE", "__MAP2LAP_BENCH_EXPIRES")
            ini.remove_option("RACE", "__MAP2LAP_BENCH_MODE")
            ini.remove_option("RACE", "__MAP2LAP_BENCH_TEST")
            if bench:
                try:
                    token = garagebench.launch(ac, race_file, ini, start, mode, test, model=selected)
                    return 200, {"token": token, "model": selected}
                except (OSError, ValueError, multiplayer.Refused) as error:
                    return 409, {"error": str(error)}
            if record:
                from app import recordingpractice
                try:
                    token = recordingpractice.launch(ac, Path(track_file), ini["RACE"]["CONFIG_TRACK"], race_file, ini, start)
                except (OSError, ValueError) as error:
                    return 409, {"error": str(error)}
                return 200, {"token": token}
            start()
            if timed:
                _watch_best(race_file, name, ini.get("RACE", "MODEL"))
    finally:
        if live_folder:
            shutil.rmtree(live_folder, ignore_errors=True)
        if bench_car:
            garage.remove_bench_car(bench_car)
        play_lock.release()
    return 200, {"ok": True}


def play(name, clock=None, weather_options=None, car=None, *, session=None, laps=None, ai=None, grip=None, record=False, stock_layout=None, skin=None, bench=False,
         music_no_damage=False, music_no_fuel=False, music_traffic=False, music_oncoming=False, music_density="light", music_speed="default", music_balance=50,
         music_shuffle=False, music_off=False, music_live=None):
    """Drive the track in AC (My tracks and the Editor, "Play"): race.ini the way Content Manager writes it, with the last
    settings (car, skin, weather, assists) but this track and offline; then acs.exe (system.start_ac;
    system.ensure_steam starts Steam if needed). clock: local start hour, defaulting to 21 for songs and the last hour elsewhere.
    car: an installed car folder for this session, empty for last driven, None for the saved setting.
    session: Practice, Hotlap or Race; laps and ai are Race options. Without a session, laps selects Race.
    Returns (HTTP code, response)."""
    import configparser
    if clock is not None and not valid_clock(clock):
        return 400, {"error": "The time of day is not an hour of the day"}
    if grip is not None and not weather.valid_grip(grip):
        return 400, {"error": "Choose a track grip preset or percentages between 0 and 100"}
    if not isinstance(music_shuffle, bool) or not isinstance(music_off, bool) or (music_off and music_shuffle):
        return 400, {"error": "Choose Off, Loop song or Shuffle"}
    if not isinstance(music_traffic, bool):
        return 400, {"error": "Choose traffic on or off"}
    if not isinstance(music_oncoming, bool):
        return 400, {"error": "Choose oncoming traffic on or off"}
    if not isinstance(music_density, str) or music_density not in musictrack.TRAFFIC_SPACING:
        return 400, {"error": "Choose Light, Normal or Dense traffic"}
    if type(music_balance) is not int or not 0 <= music_balance <= 100:
        return 400, {"error": "Choose an audio balance from 0 to 100"}
    if not isinstance(music_speed, str) or music_speed not in musictrack.TRAFFIC_SPEED:
        return 400, {"error": "Choose Default, Medium, Fast or Autobahn traffic speed"}
    installed = {c["id"] for c in cars()} if car or ai is not None else set()
    if car is not None and (not isinstance(car, str) or (car and car not in installed)):
        return 400, {"error": "That car is not installed"}
    try:
        selected_weather = weather.parse(weather_options) if weather_options is not None else None
    except ValueError as error:
        return 400, {"error": str(error)}
    ac = settings.ac_path()
    if skin is not None and (not car or not isinstance(skin, str) or skin not in _car_skins(ac, car)):
        return 400, {"error": "That skin is not installed for the selected car"}
    if music_live is not None:
        if (not isinstance(music_live, dict) or ("station" not in music_live and music_live.get("kind") != "route")
                or session not in (None, "practice") or laps is not None or record or stock_layout is not None
                or ("song_id" in music_live) == ("station" in music_live)):
            return 400, {"error": "Choose a song for a live Route or a radio station for Practice."}
        if "station" in music_live:
            station = music_live["station"]
            if not isinstance(station, str) or station not in musictrack.STATIONS:
                return 400, {"error": "Choose an available radio station."}
            source = dict(station=station, title=musictrack.STATIONS[station][0])
            # Radio owns the layout even for a browser opened before the controls changed.
            music_live = musictrack.radio_options()
        else:
            song = next((s for s in musicsource.songs() if s["id"] == music_live["song_id"]), None)
            if not song:
                return 400, {"error": "Choose an available song for live Practice."}
            source = dict(song_id=song["id"], title=song["title"])
        from track import songlive
        try:
            options = songlive.options(music_live)
        except ValueError as error:
            return 400, {"error": str(error)}
        music_live = dict(**source, **options)
        if not csp.inspect(ac).get("enabled"):
            return 409, {"error": "Enable CSP before starting a live drive."}
        name = "map2lap_music_live_" + secrets.token_hex(8)
        music_traffic = False
    track_dir = os.path.join(ac, "content", "tracks", name)
    track_file = os.path.join(track_dir, name + ".kn5")
    stock = stock_layout is not None or (name in kunostracks.LAYOUTS and not Path(track_dir, mytracks.FILE).is_file())
    if session is None:
        session = "practice" if laps is None else "race"
    if stock:
        options = kunostracks.play_options(ac, name, stock_layout or "")
        if options is None:
            if bench:
                return 404, {"error": "The test bench requires the Kunos Drag 2000m layout in Assetto Corsa."}
            return 404, {"error": "This Kunos track or layout is not installed"}
        if session not in options["sessions"] or record:
            return 400, {"error": "This session is unavailable for the selected Kunos layout"}
        selected_weather = selected_weather or weather.parse({})
    elif not music_live and not os.path.exists(track_file):
        return 404, {"error": "This track has no track file (build it again)"}
    circuit = options["kind"] == "circuit" if stock else mytracks.is_circuit(track_dir)
    timed_route = not circuit and (stock or _has_ab_timing(track_file))
    if session not in ("practice", "hotlap", "race"):
        return 400, {"error": "Choose Practice, Hotlap or Race"}
    if session != "race" and (laps is not None or ai is not None):
        return 400, {"error": "Laps and AI opponents are Race options"}
    if record and (not (circuit or timed_route) or session != "practice"):
        return 400, {"error": "Recording requires Practice on a Circuit or a Route with start and finish timing."}
    if session == "hotlap" and not (circuit or timed_route):
        return 400, {"error": "Hotlap requires a Circuit or a Route with start and finish timing"}
    lane_choice = ai if isinstance(ai, dict) else {}
    if session == "race":
        if laps is None and timed_route:
            laps = 1
        # AC represents the session's lap count as a signed 32-bit integer.
        if type(laps) is not int or not 1 <= laps < 2**31:
            return 400, {"error": "Enter a whole number of laps from 1 to 2147483647"}
        if not circuit and not (timed_route and laps == 1):
            return 400, {"error": "Race requires a Circuit or one run on a Route with start and finish timing"}
        try:
            ai = _race_ai(ai, track_dir, installed, limit=options["max_opponents"] if stock else None)
        except ValueError as error:
            return 400, {"error": str(error)}
    with lock:
        if error := _play_blocker():
            return 409, {"error": error}
    if not system.ensure_steam():
        return 409, {"error": "Steam did not start (or is not signed in): start it and try again"}
    ini = configparser.ConfigParser(interpolation=None, strict=False)
    ini.optionxform = str
    race_file = race_ini()
    try:
        ini.read(race_file, encoding="utf-8-sig")
    except (configparser.Error, UnicodeDecodeError):
        ini = None
    if ini is None or not ini.has_option("RACE", "MODEL"):
        return 409, {"error": "Drive once in Assetto Corsa first, so Map2Lap knows your car"}
    _previous_best(ac, race_file, ini)
    player = next((section for section in ini.sections() if section.upper() == "CAR_0"), "CAR_0")
    model = play_car()[0] if car is None else (last_car() if car == "" else car)
    if model and (bench or model != ini.get("RACE", "MODEL") or skin is not None):
        skin = skin or next(iter(_car_skins(ac, model)), "")
        for k, v in (("MODEL", model), ("MODEL_CONFIG", ""), ("SKIN", skin)):
            ini.set("RACE", k, v)
        if ini.has_section(player):
            for k, v in (("MODEL", "-"), ("MODEL_CONFIG", ""), ("SKIN", skin), ("SETUP", "")):
                ini.set(player, k, v)
    if not ini.has_section(player):
        ini[player] = {"MODEL": "-", "MODEL_CONFIG": "", "SKIN": ini.get("RACE", "SKIN", fallback=""), "SETUP": ""}
    driver_keys = [key for key in ini[player] if key.casefold() == "driver_name"]
    if not any(ini[player][key].strip() for key in driver_keys):
        ini[player][driver_keys[-1] if driver_keys else "DRIVER_NAME"] = drivername.get(os.path.dirname(os.path.dirname(race_file)))
    ini.set("RACE", "TRACK", name)
    ini.set("RACE", "CONFIG_TRACK", stock_layout or "")
    ini.set("RACE", "CARS", "1")
    ini.remove_option("RACE", "__CM_CUSTOM_MODE")
    ini.remove_section("MAP2LAP_TRAFFIC")
    music_stage = bool(music_live) or (not stock and Path(track_dir, musictrack.MARKER).is_file())
    ini.remove_section("MAP2LAP_AUDIO")
    if music_stage:
        if music_off and not music_live:
            ini["MAP2LAP_AUDIO"] = {**musictrack.audio_mix(0), "OFF": "1"}
        else:
            ini["MAP2LAP_AUDIO"] = musictrack.audio_mix(music_balance)
        if music_shuffle:
            ini["MAP2LAP_AUDIO"]["SHUFFLE"] = "1"
    if music_traffic and session == "practice" and music_stage and not record:
        if not Path(track_dir, "data/traffic.json").is_file():
            return 409, {"error": "Regenerate this music track once to add traffic, or turn Traffic off."}
        ini.set("RACE", "__CM_CUSTOM_MODE", musictrack.TRAFFIC_MODE)
        ini["MAP2LAP_TRAFFIC"] = {"SPACING": str(musictrack.TRAFFIC_SPACING[music_density]),
                                 "SPEED_MULT": str(musictrack.TRAFFIC_SPEED[music_speed])}
    for sec in ini.sections():
        if (sec.upper().startswith("CAR_") and sec != player) or (sec.startswith("SESSION_") and sec != "SESSION_0"):
            ini.remove_section(sec)
    for sec in ("REMOTE", "REPLAY", "BENCHMARK", "RESTART", "__PREVIEW_GENERATION"):
        if sec in ("REMOTE", "REPLAY") and not ini.has_section(sec):
            ini.add_section(sec)
        if ini.has_section(sec):
            ini.set(sec, "ACTIVE", "0")
    start = {"NAME": "Practice", "TYPE": "1", "DURATION_MINUTES": "0", "SPAWN_SET": "START"}
    if session == "practice":
        if music_stage:
            start["SPAWN_SET"] = "PIT"
        if not ini.has_section("SESSION_0"):
            ini.add_section("SESSION_0")
        ini["SESSION_0"].update(start)
        for option in ("LAPS", "STARTING_POSITION", "WAIT_TIME"):
            ini.remove_option("SESSION_0", option)
        ini.remove_option("RACE", "RACE_LAPS")
    elif session == "hotlap":
        ini["SESSION_0"] = {**start, "NAME": "Hotlap", "TYPE": "4", "SPAWN_SET": "HOTLAP_START"}
        ini.remove_option("RACE", "RACE_LAPS")
    else:
        ini["SESSION_0"] = {**start, "NAME": "Race", "TYPE": "3", "LAPS": str(laps), "WAIT_TIME": "0"}
        ini["RACE"]["RACE_LAPS"] = str(laps)
        try:
            _write_race_grid(ini, player, ai, ac, installed)
        except (OSError, ValueError) as error:
            return 400, {"error": str(error)}
    ini.remove_section("MAP2LAP_AI")
    if session == "race" and not stock:
        ini["MAP2LAP_AI"] = acplugin.AI_SPACING  # opponents race closer (map2lap.dll, race sessions only)
    if music_stage and clock is None:
        clock = 21
    if clock is not None:
        if not ini.has_section("LIGHTING"):
            ini.add_section("LIGHTING")
        ini.set("LIGHTING", "SUN_ANGLE", f"{sun_angle(clock):.2f}")
    if grip is not None:
        weather.apply_grip(ini, grip)
    if selected_weather is not None:
        weather.apply_session(ini, selected_weather)
    if stock:
        weather.apply_kunos_date(ini, selected_weather)
    elif music_stage:
        # A full-moon evening gives WeatherFX a visible moon and directional light
        # on fictional song tracks. Keep the separately selected driving time.
        ini["LIGHTING"]["__CM_DATE"] = "1706140800"  # 2024-01-25 UTC
        ini["LIGHTING"]["__CM_DATE_USE_TIME"] = "0"
    effects = settings.load()['weather_effects']
    if not ini.has_section('LIGHTING'):
        ini.add_section('LIGHTING')
    ini['LIGHTING']['__MAP2LAP_WEATHER_EFFECTS'] = str(int(effects))

    disabled_assists = ()
    if music_stage and (music_no_damage or music_no_fuel):
        if music_no_damage is True:
            disabled_assists = ("DAMAGE", "VISUALDAMAGE")
        if music_no_fuel is True:
            disabled_assists += ("FUEL_RATE",)

    def launch():
        return _launch_play(ac, track_file, race_file, ini, selected_weather, effects, timed=not stock and (circuit or timed_route),
                            record=record, stock=stock, disabled_assists=disabled_assists, music_oncoming=music_oncoming, live=music_live, bench=bench)

    if not stock and session == "race" and ai[0]:
        return ailanejobs.race(Path(track_file), circuit, lane_choice, launch)
    return launch()


def has_build_files(name):
    """Whether the track name's build files are kept (out/tracks/<name>/tiles: what the tools set the engine up from)."""
    return os.path.isdir(os.path.join(ROOT, "out", "tracks", name, "tiles"))


_unreadable_told = set()    # (editor_state: each track's fault once in the console, not on every focus of the page)


def editor_state(ac, name):
    """{"draft": the Editor changes of the track name in the AC folder ac (trackedits.changes), "repair": its paint record
    no longer fits its kn5 (tracknative.Stale), a Rebuild repairs that} for the selected track. Other Editor records it can't read
    (a kn5 being written): one broken change, so its Rebuild asks first. Either way the console says why once."""
    try:
        return {"draft": trackedits.changes(ac, name), "repair": False}
    except tracknative.Stale as error:
        _tell_unreadable(ac, name, error.detail)
        return {"draft": 0, "repair": True}
    except (ValueError, OSError, trackview.Unreadable) as error:
        _tell_unreadable(ac, name, str(error))
        return {"draft": 1, "repair": False}


def _tell_unreadable(ac, name, why):
    if (ac, name, why) not in _unreadable_told:
        _unreadable_told.add((ac, name, why))
        print(f"My tracks: the Editor records of {name} can't be read: {why}", flush=True)


def web_file(path, web=WEB):
    """The page's file for the URL path, or None (nothing outside the folder web). Pure."""
    rel = "index.html" if path == "/" else unquote(path.split("?")[0]).lstrip("/")
    file = os.path.normpath(os.path.join(web, rel))
    if not file.startswith(os.path.normpath(web) + os.sep) or not os.path.isfile(file):
        return None
    return file


def install_csp(path):
    """Explicit install for the AC folder shown by the page; captures the path before background work starts."""
    ac = settings.ac_path()
    if not isinstance(path, str) or os.path.normcase(os.path.realpath(path)) != os.path.normcase(os.path.realpath(ac)):
        return 409, {"error": "The Assetto Corsa folder changed. Check the folder and try again."}
    with lock:
        if job["state"] in ("running", "stopping") or running["clearing"] or trackcopy.busy():
            return 409, {"error": "Wait for the current build, save or cache cleanup before installing CSP."}
        if updater.state["state"] in ("downloading", "restarting"):
            return 409, {"error": "Map2Lap is installing an update"}
        try:
            return 202, csp.start(ac)
        except (ValueError, OSError) as error:
            return 409, {"error": str(error)}


def install_update():
    """Settings → "Install update": the newest release is downloaded in the background (updater), then the server ends
    for "Start Map2Lap.bat" (start.sh) to put it in and start it again; not during a build; returns (HTTP code,
    response)."""
    if not updater.possible():
        return 409, {"error": "Not a release folder: update it with git"}
    with lock:
        if csp.busy():
            return 409, {"error": "Wait for CSP installation before updating Map2Lap"}
        if job["state"] in ("running", "stopping") or running["clearing"]:
            return 409, {"error": "Not while a build is running"}
        if trackcopy.busy():
            return 409, {"error": "A track is being saved in the Editor: wait for it, then update"}
        if updater.state["state"] in ("downloading", "restarting"):
            return 409, {"error": "The update is already being installed"}
        updater.state.update(state="downloading", done=0, total=0, error=None)
    rel = version.latest(fresh=True)
    if not (rel and rel["archive"] and version.key(rel["version"]) > version.key(version.VERSION)):
        updater.state["state"] = "idle"
        return 409, {"error": "No newer release for this system on GitHub"}
    threading.Thread(target=_install, args=(rel,), daemon=True).start()
    return 200, {"ok": True, "version": rel["version"]}


def _install(rel):
    try:
        updater.download(rel)
    except Exception as e:
        updater.state.update(state="error", error=str(e))
        return
    updater.state["state"] = "restarting"
    time.sleep(2)                   # (the page's next poll sees "restarting")
    shutdown()
    os._exit(updater.RESTART)


def clear_cache():
    """Delete the map data (Settings), not during a build; returns (HTTP code, response)."""
    with lock:
        if job["state"] in ("running", "stopping") or running["clearing"]:
            return 409, {"error": "Not while a build is running"}
        running["clearing"] = True
    try:
        freed = mapcache.clear()
        size, files = mapcache.usage()
    finally:
        with lock:
            running["clearing"] = False
    return 200, {"bytes": size, "files": files, "freed": freed}


def build_files_bytes():
    """Bytes of the build files in out/tracks: what "Keep build files" (Settings) has kept, a build's while it runs."""
    total = 0
    for folder, _dirs, files in os.walk(os.path.join(ROOT, "out", "tracks")):
        for name in files:
            try:
                total += os.path.getsize(os.path.join(folder, name))
            except OSError:         # (gone in the meantime)
                pass
    return total


def clear_build_files():
    """Delete the build files (Settings), not during a build; the tracks in AC, the map data and the settings stay;
    returns (HTTP code, response)."""
    with lock:
        if job["state"] in ("running", "stopping") or running["clearing"]:
            return 409, {"error": "Not while a build is running"}
        running["clearing"] = True
    try:
        shutil.rmtree(os.path.join(ROOT, "out", "tracks"), ignore_errors=True)
        size = build_files_bytes()
    finally:
        with lock:
            running["clearing"] = False
    return 200, {"bytes": size}


class Server(ThreadingHTTPServer):
    # (the 5 of socketserver: a burst finds the queue full, and Windows refuses the connection: the page's "Failed to fetch")
    request_queue_size = 128


class Handler(EditorHandlers, LibraryHandlers, RoadToolHandlers, BaseHTTPRequestHandler):
    # (connections kept: the Editor asks for a long track's 66,000 parts, each on a connection of its own would leave a port waiting
    # for minutes, of the 16,000 Windows has for them)
    protocol_version = "HTTP/1.1"

    def _send(self, code, body, ctype="application/json; charset=utf-8", headers=None):
        data = body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        for name, value in (headers or {}).items():
            self.send_header(name, value)
        if self.command != "GET":       # (a request refused can leave its body unread: the next one would start in it)
            self.send_header("Connection", "close")
        try:
            self.end_headers()
            self.wfile.write(data)
        except (ConnectionAbortedError, ConnectionResetError, BrokenPipeError):
            # Selection changes can cancel an in-flight reply; never send an error on that dead connection.
            self.close_connection = True

    def _send_weights(self, compressed, ctype="application/octet-stream"):
        """Let Fetch decompress lossless weights; clients declining gzip receive identical original bytes."""
        accepts = self.headers.get("Accept-Encoding", "")
        encoded = any(re.fullmatch(r"gzip(?:\s*;\s*q=(?:1(?:\.0*)?|0\.[0-9]*[1-9][0-9]*))?", part.strip(), re.I)
                      for part in accepts.split(","))
        headers = {"Vary": "Accept-Encoding", **({"Content-Encoding": "gzip"} if encoded else {})}
        self._send(200, compressed if encoded else gzip.decompress(compressed), ctype, headers)

    def _body(self):
        n = int(self.headers.get("Content-Length", 0))
        return json.loads(self.rfile.read(n) or b"{}")

    def _own_page(self, content_type="application/json"):
        """Whether a request can only come from the page itself: another site can't send this type without asking first (no
        answer to that here), nor reach this server under another name."""
        host = (self.headers.get("Host") or "").rsplit(":", 1)[0]
        return host in LOCAL_HOSTS and (self.headers.get("Content-Type") or "").split(";", 1)[0].strip() == content_type

    def _import_kunos(self):
        """Import a stock Kunos layout as a new track (kunosimport.run); the answer {name, title} comes when it is whole. One
        at a time with Save (trackcopy's lock): both decide a free name and the disk's room before they write."""
        if not self._own_page():
            return self._send(403, {"error": "Only the page itself can import a track"})
        try:
            body = self._body()
            track, layout = body["track"], body.get("layout", "")
            if not isinstance(track, str) or not isinstance(layout, str):
                raise ValueError
        except (ValueError, AttributeError, KeyError, TypeError):
            return self._send(400, {"error": "No request"})
        if not trackcopy._making.acquire(blocking=False):
            return self._send(409, {"error": "A track is being saved already"})
        try:
            self._send(200, kunosimport.run(settings.ac_path(), track, layout))
        except trackcopy.Refused as e:
            self._send(409, {"error": str(e)})
        except OSError as e:
            self._send(500, {"error": str(e)})
        finally:
            trackcopy._making.release()

    def _save_track(self, name):
        """Save in the Editor (trackcopy.save): the track name in its place, or (copy) as a new one; the answer comes when it is
        written."""
        if not self._own_page():
            return self._send(403, {"error": "Only the page itself can save a track"})
        if not trackedits.NAME.fullmatch(name):
            return self._send(404, {"error": "This track has no track file (build it again)"})
        try:
            body = self._body()
            copy, revision = bool(body.get("copy")), body.get("revision")
            title = (body.get("title") or "").strip()[:TITLE_MAX] or None
        except (ValueError, AttributeError):
            return self._send(400, {"error": "No request"})

        def may_start():
            with lock:
                if job["state"] in ("running", "stopping"):
                    raise trackcopy.Refused("A build is running: wait for it, then try again")
                if updater.state["state"] in ("downloading", "restarting"):
                    raise trackcopy.Refused("Map2Lap is installing an update: wait for it, then save")
        ac = settings.ac_path()
        if copy and (not title or title in (t["title"] for t in mytracks.listing(ac))):     # (a tab's list can be older than this)
            return self._send(409, {"error": "A new track needs a name no track has"})
        copy_to = mytracks.free_name(ac, generator.slug(title)) if copy else None
        try:
            self._send(200, trackcopy.save(ac, name, copy_to, title, revision, may_start))
        except trackview.NotOurs:
            self._send(404, {"error": "This track has no track file (build it again)"})
        except trackcopy.Busy:
            self._send(409, {"error": "A track is being saved already"})
        except (trackcopy.Refused, trackedits.Invalid) as e:
            self._send(409, {"error": str(e)})
        except OSError as e:
            self._send(500, {"error": str(e)})

    def do_PUT(self):
        edits = EDITS_PATH.fullmatch(self.path)
        if not edits:
            return self._send(404, {"error": "not found"})
        if not self._own_page():
            return self._send(403, {"error": "Only the page itself can save changes"})
        try:
            size = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            size = -1
        if size < 0:
            self.close_connection = True
            return self._send(400, {"error": "No list of changes"})
        if size > trackedits.MAX_PUT_BYTES:
            self.close_connection = True    # (its body stays unread)
            return self._send(413, {"error": "Too many changes"})
        try:
            body = json.loads(self.rfile.read(size))
        except ValueError:
            return self._send(400, {"error": "No list of changes"})
        # (the draft has its own limit; the Undo steps beside it theirs, trackhistory.MAX_BYTES)
        if size > trackedits.MAX_BYTES and isinstance(body, dict) and len(json.dumps({k: v for k, v in body.items() if k != "history"})) > trackedits.MAX_BYTES:
            return self._send(413, {"error": "Too many changes"})
        self._edits_answer(lambda: trackedits.save_telling(settings.ac_path(), edits[1], body))

    def _feedback(self, route=None):
        """Serve local feedback JSON. Only this page can submit or acknowledge a ticket."""
        headers = {"Cache-Control": "no-store"}
        try:
            if self.command == "GET":
                if (self.headers.get("Host") or "").rsplit(":", 1)[0] not in LOCAL_HOSTS:
                    return self._send(403, {"error": "Only the Map2Lap page can read tickets."})
                return self._send(200, feedback.history(opened=self.path.endswith("?open=1")), headers=headers)
            if not self._own_page():
                return self._send(403, {"error": "Only the Map2Lap page can change tickets."})
            length = int(self.headers.get("Content-Length", 0))
            if not 0 <= length <= feedback.BODY_BYTES:
                return self._send(413, {"error": "The upload is too large."})
            body = self._body()
            if not isinstance(body, dict):
                raise ValueError()
            if route[2] == "seen":
                return self._send(200, feedback.mark_seen(route[1], body.get("entry")))
            return self._send(201, feedback.send(body, route[1]))
        except feedback.FeedbackError as exc:
            if "retry_after" in exc.answer:
                headers["Retry-After"] = str(exc.answer["retry_after"])
            return self._send(exc.status, exc.answer, headers=headers)
        except ValueError:
            return self._send(400, {"error": "Invalid feedback request."})
        except OSError:
            return self._send(500, {"error": "Could not read or save feedback settings."})

    def _lobby(self, action, lobby_id=None):
        """Local-only lobby controls (app/lobby.py); the page never sees addresses or acServer passwords."""
        headers = {"Cache-Control": "no-store"}
        if (self.headers.get("Host") or "").rsplit(":", 1)[0] not in LOCAL_HOSTS:
            return self._send(403, {"error": "Open the Multiplayer tab in Map2Lap."})
        try:
            body = {}
            if self.command == "POST":
                if not self._own_page():
                    return self._send(403, {"error": "Only Map2Lap can change a lobby."})
                if not 0 <= int(self.headers.get("Content-Length", 0)) <= 4096:
                    return self._send(413, {"error": "Invalid lobby request."})
                body = self._body()
                if not isinstance(body, dict):
                    raise ValueError()
            if lobby_id is not None and not LOBBY_ID.fullmatch(lobby_id):
                return self._send(404, {"error": "No such lobby."}, headers=headers)
            feed.want()
            run = {
                "overview": lobby_overview, "view": lambda: lobby_view(lobby_id), "host": lambda: lobby_host(body),
                "play": hosting.play, "close": lambda: hosting.close() or hosting.state(),
                "join": lambda: lobby_join(lobby_id, body.get("password")),
                "leave": lambda: (lobby.request(f"{lobby_id}/leave", {}),
                                  lobby_member.update(id=None, state=None, checksum=None, track=None))[0],
                "build": lambda: lobby_build(lobby_id), "check": lambda: lobby_check(lobby_id),
                "drive": lambda: lobby_drive(lobby_id),
            }[action]
            if action in ("host", "close", "join", "leave", "build", "check"):
                with member_lock:
                    value = run()
            else:
                value = run()
            return self._send(200, value, headers=headers)
        except multiplayer.Refused as exc:
            return self._send(exc.status, {"error": str(exc)}, headers=headers)
        except (ValueError, KeyError, TypeError, OSError):
            return self._send(400, {"error": "Could not change the lobby. Check the track and AC settings."}, headers=headers)

    def _multiplayer(self, action):
        """Local-only race controls; the page sees availability, never the server password."""
        headers = {"Cache-Control": "no-store"}
        if (self.headers.get("Host") or "").rsplit(":", 1)[0] not in LOCAL_HOSTS:
            return self._send(403, {"error": "Open the Multiplayer tab in Map2Lap."})
        try:
            body = {}
            if self.command == "POST":
                if not self._own_page():
                    return self._send(403, {"error": "Only Map2Lap can enter a race."})
                if not 0 <= int(self.headers.get("Content-Length", 0)) <= 4096:
                    return self._send(413, {"error": "Invalid race request."})
                body = self._body()
                if not isinstance(body, dict):
                    raise ValueError()
            if action == "appearance":
                return self._send(200, multiplayer.request(action), headers=headers)
            feed.want()
            ac = Path(settings.ac_path() or "")
            if action == "join":
                return self._send(200, join_multiplayer(body.get("race_id")), headers=headers)
            name = multiplayer.driver(Path(race_ini())) if settings.ac_path() else "Player"
            if action == "roll":
                car = body.get("car")
                if not multiplayer.has_car(ac, car) or not multiplayer.installed(ac, body.get("track"), body.get("track_version")):
                    raise multiplayer.Refused("Install the required track and car before entering.")
                fields = {k: body.get(k) for k in ("round_id", "track", "track_version", "car")}
                with member_lock:
                    value = multiplayer.request("roll", {**fields, "name": name})
                    if value.get("entry"):
                        if hosting.phase != "closed":
                            hosting.close(notify_site=False)
                        lobby_member.update(id=None, state=None, checksum=None, track=None)
            elif action == "car":
                if not multiplayer.has_car(ac, body.get("car")):
                    raise multiplayer.Refused("Install the selected car first.")
                value = multiplayer.request("car", {k: body.get(k) for k in ("round_id", "car")})
            elif action == "leave":
                value = multiplayer.request("leave", {"round_id": body.get("round_id")})
            elif action == "install":
                value = fresh_grid()
                target = value.get("join") if body.get("race_id") else value
                if view_id := body.get("view_race_id"):
                    target = next((race for race in (value.get("current"), value.get("preparing"), value.get("join"), value)
                                   if race and (race.get("race_id") or race.get("round_id")) == view_id
                                   and race.get("track") == body.get("track")), None)
                if (not target or (body.get("race_id") and target.get("race_id") != body["race_id"])
                        or target["track"] != body.get("track") or target.get("track_version") != body.get("track_version")):
                    raise multiplayer.Refused("The race track changed. Refresh the grid.")
                if not (ac / "acs.exe").is_file():
                    raise multiplayer.Refused("Choose your Assetto Corsa installation in Settings.")
                track_id = target["track"].removeprefix("m2l_")
                if not official.ID.fullmatch(track_id):
                    raise multiplayer.Refused("No Map2Lap download for this track.")
                if target.get("track_version") is None:
                    return self._send(*official_install(track_id), headers=headers)
                candidate = multiplayer.request(f"track/{track_id}/{target['track_version']}")
                entries = official.parse_catalog({"schema": 1, "tracks": [candidate]})
                if not entries or entries[0]["folder"] != target["track"] or entries[0]["version"] != target["track_version"]:
                    raise multiplayer.Refused("The exact race track version is not downloadable.")
                return self._send(*install_official_entry(entries[0]), headers=headers)
            else:
                snapshot = feed.snapshot()
                status = {k: snapshot.get(k) for k in ("state", "silent_s", "error")}
                session = {"feed": status, "lobbies": session_lobbies(snapshot), "host_error": hosting.error}
                value = _grid_now(snapshot)
                if value is None:
                    return self._send(200, {**session, "grid": None}, headers=headers)
            view = multiplayer.player_view(value, ac, name)
            if action == "next":
                view.update(session)
            elif value.get("warning"):
                view["warning"] = value["warning"]
            view["install_progress"] = dict(official_state)
            view["launch_pending"] = multiplayer.pending(Path(race_ini()), online_only=True)
            return self._send(200, view, headers=headers)
        except multiplayer.Refused as exc:
            return self._send(exc.status, {"error": str(exc)}, headers=headers)
        except (ValueError, KeyError, TypeError, OSError):
            return self._send(400, {"error": "Could not prepare the race. Check the track and AC settings."}, headers=headers)

    def _station_preview(self, url):
        """Play a preset that accepts Map2Lap clients but declines direct HTML audio."""
        from http.client import HTTPException
        if (self.headers.get("Host") or "").rsplit(":", 1)[0] not in LOCAL_HOSTS:
            return self._send(403, {"error": "Open Radio in Map2Lap."})
        try:
            stream = musictrack.open_station(url)
        except (OSError, HTTPException):
            return self._send(502, {"error": "Station unavailable"})
        with stream:
            self.close_connection = True
            try:
                self.send_response(200)
                self.send_header("Content-Type", "audio/mpeg")
                self.send_header("Cache-Control", "no-store")
                self.send_header("Connection", "close")
                self.end_headers()
                # 4 KiB is about a quarter second at 128 kbps. Release
                # the station connection promptly when the user stops.
                while block := stream.read(4096):
                    self.wfile.write(block)
            except (OSError, HTTPException):
                pass  # The station or the preview closed the stream.

    def _live_stream(self):
        """Relay the newest positions to this local race map. Release its upstream interest when it closes."""
        if (self.headers.get("Host") or "").rsplit(":", 1)[0] not in LOCAL_HOSTS:
            return self._send(403, {"error": "Open the Multiplayer tab in Map2Lap."})
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "close")
        self.close_connection = True
        try:
            self.end_headers()
            self.wfile.write(b"retry: 1000\n\n")
            listener = feed.listen()
            try:
                while True:
                    try:
                        view = listener.get(timeout=2)
                        self.wfile.write(b"data: " + json.dumps(view, ensure_ascii=False).encode("utf-8") + b"\n\n")
                    except queue.Empty:
                        self.wfile.write(b": ping\n\n")
            finally:
                feed.unlisten(listener)
        except (ConnectionAbortedError, ConnectionResetError, BrokenPipeError):
            pass                            # the page closed the stream (left the Multiplayer workspace)

    def do_GET(self):
        if self.path.startswith(garage.PREFIX):
            if (self.headers.get("Host") or "").rsplit(":", 1)[0] not in LOCAL_HOSTS:
                return self._send(403, {"error": "Open Garage in Map2Lap"})
            try:
                if urlsplit(self.path).path == "/api/garage/bench":
                    token = parse_qs(urlsplit(self.path).query).get("token", [""])[0]
                    try:
                        result = garagebench.result(token)
                    except ValueError as error:
                        return self._send(404, {"error": str(error)})
                    return self._send(200, result, headers={"Cache-Control": "no-store"})
                body, mime = garage.serve(settings.ac_path(), self.path)
                return self._send(200, body, mime, headers={"Cache-Control": "private, no-cache"})
            except (OSError, ValueError, KeyError, TypeError, struct.error, configparser.Error, AssertionError):
                return self._send(404, {"error": "Car unavailable. Check the original model and its skins."})
        if window := re.fullmatch(r"/api/house-windows/([a-z_]+)/([a-z]+)\.glb", self.path):
            from app import housewindows
            try:
                body = housewindows.glb(window[1], "" if window[2] == "original" else window[2])
            except (ValueError, OSError):
                return self._send(404, {"error": "Window model unavailable"})
            return self._send(200, body, "model/gltf-binary", headers={"Cache-Control": "private, max-age=3600"})
        if self.path == "/api/lobby":
            return self._lobby("overview")
        if route := re.fullmatch(r"/api/lobby/([^/]+)", self.path):
            return self._lobby("view", route[1])
        if self.path == "/api/multiplayer":
            return self._multiplayer("next")
        if self.path == "/api/multiplayer/appearance":
            return self._multiplayer("appearance")
        if self.path.startswith(racecarassets.PREFIX):
            if (self.headers.get("Host") or "").rsplit(":", 1)[0] not in LOCAL_HOSTS:
                return self._send(403, {"error": "Open the Multiplayer tab in Map2Lap."})
            try:
                body, mime = racecarassets.serve(settings.ac_path(), self.path)
                cache = "no-cache" if mime == "application/json" else "private, max-age=31536000, immutable"
                return self._send(200, body, mime, headers={"Cache-Control": cache})
            except (ValueError, KeyError, OSError, TypeError, struct.error, configparser.Error, AssertionError):
                return self._send(404, {"error": "The installed car appearance is unavailable."})
        if match := (RACE_TRACK_PATH.fullmatch(self.path) or RACE_MESH_BATCH_PATH.fullmatch(self.path)
                     or RACE_TREES_PATH.fullmatch(self.path) or KUNOS_VIEW_PATH.fullmatch(self.path)):
            read = {RACE_TREES_PATH: raceview.trees, KUNOS_VIEW_PATH: kunosview.asset}.get(match.re, raceview.asset)
            try:
                body, mime = read(settings.ac_path(), *match.groups())
                return self._send(200, body, mime)
            except (trackview.NotOurs, FileNotFoundError, IndexError, KeyError):
                return self._send(404, {"error": "The installed race track or part is missing."})
            except trackview.InvalidMeshBatch as error:
                return self._send(400, {"error": str(error)})
            except (trackview.Unreadable, ValueError, OSError) as error:
                return self._send(409, {"error": str(error)})
        if self.path == "/api/multiplayer/live":
            return self._live_stream()
        if self.path in ("/api/feedback", "/api/feedback?open=1"):
            return self._feedback()
        lane = re.fullmatch(r"/api/editor/([a-z0-9_]+)/ai-line/progress", self.path)
        if lane:
            name = lane[1]
            model = Path(settings.ac_path(), "content", "tracks", name, name + ".kn5")
            return self._send(200, {"phase": ailanejobs.track(model).phase}, headers={"Cache-Control": "no-store"})
        progress = PROGRESS_PATH.fullmatch(self.path)
        if progress:
            return self._send(200, painting.get(generator.slug(progress[1]), {}))
        weights = re.fullmatch(r"/api/editor/([^/]+)/paint-weights/([a-f0-9]{64})", self.path)
        if weights:
            try:
                return self._send_weights(trackdetail.weight_bundle(settings.ac_path(), generator.slug(weights[1]), weights[2]))
            except trackview.Unreadable as error:
                return self._send(409, {"error": str(error)})
            except (ValueError, OSError, trackview.NotOurs) as error:
                return self._send(400, {"error": str(error)})
        region = re.fullmatch(r"/api/editor/([^/]+)/paint-region/([a-f0-9]{64})/([a-f0-9]{64})", self.path)
        if region:
            try:
                raw = trackdetail.region_image(settings.ac_path(), generator.slug(region[1]), region[2], region[3])
                return self._send(200, raw, "application/octet-stream")
            except (ValueError, OSError, trackview.Unreadable, trackview.NotOurs) as error:
                return self._send(400, {"error": str(error)})
        if self.path == "/api/csp":
            return self._send(200, csp.status(settings.ac_path()))
        if urlsplit(self.path).path.startswith("/api/library/"):
            return self._library()
        model_asset = re.fullmatch(r"/api/editor/([^/]+)/model-asset/([a-f0-9]{64})", self.path)
        if model_asset:
            try:
                from app import trackmodels
                return self._send(200, trackmodels.original(settings.ac_path(), model_asset[1], model_asset[2]), "model/gltf-binary")
            except (ValueError, OSError, trackview.NotOurs) as error:
                return self._send(404, {"error": str(error)})
        detail = re.fullmatch(r"/api/editor/([^/]+)/(paint-mask|paint-asset|paint-data|paint-preview)/([a-f0-9]{64})", self.path)
        if detail:
            try:
                ac, name = settings.ac_path(), generator.slug(detail[1])
                if detail[2] == "paint-mask":
                    return self._send_weights(trackdetail.compressed_mask(ac, name, detail[3]), "image/vnd-ms.dds")
                reader = {"paint-mask": trackdetail.mask, "paint-asset": trackdetail.image, "paint-data": trackdetail.detail_image,
                          "paint-preview": trackinspect.paint_preview}[detail[2]]
                raw = reader(ac, name, detail[3])
                return self._send(200, raw, "image/png" if detail[2] in {"paint-preview", "paint-data"} else "image/vnd-ms.dds")
            except trackview.Unreadable as error:
                return self._send(409, {"error": str(error)})
            except (ValueError, OSError, trackview.NotOurs) as error:
                return self._send(400, {"error": str(error)})
        editor, edits = EDITOR_PATH.fullmatch(self.path) or MESH_BATCH_PATH.fullmatch(self.path), EDITS_PATH.fullmatch(self.path)
        if editor:
            self._editor(editor)
        elif (source := re.fullmatch(r"/api/editor/([a-z0-9_]+)/ai-line/source/(original|[0-9a-f]{64})(?:\?r=([\w-]+))?", self.path)):
            self._ai_line(source[1], source[3], source[2])
        elif (prepared := re.fullmatch(r"/api/editor/([a-z0-9_]+)/ai-line/prepared/([0-9a-f]{64})(?:\?r=([\w-]+))?", self.path)):
            self._ai_line(prepared[1], prepared[3], prepared[2], prepared=True)
        elif (ai_line := AI_LINE_PATH.fullmatch(self.path)):
            self._ai_line(*ai_line.groups())
        elif (inspection := re.fullmatch(r"/api/editor/([^/]+)/(inspect|thumbnail|appearance|statistics)", urlsplit(self.path).path)):
            self._inspect(inspection[1], inspection[2])
        elif (surface := SURFACE_PATH.fullmatch(urlsplit(self.path).path)):
            self._surface(surface[1])
        elif (preparing := SURFACE_PREPARE_PATH.fullmatch(urlsplit(self.path).path)):
            self._prepare_surface(preparing[1])
        elif (glow := GLOW_PATH.fullmatch(self.path)):
            mask = trackview.glow_bytes(settings.ac_path(), generator.slug(glow[1]), glow[2])
            self._send(200 if mask else 204, mask or b"", "image/png")     # (204: a track built before: no fault in the browser's log)
        elif (trees := TREEFX_PATH.fullmatch(self.path)):
            self._treefx(*trees.groups())
        elif (copies := COPIES_PATH.fullmatch(self.path)):
            self._edits_answer(lambda: trackview.copy_index(settings.ac_path(), generator.slug(copies[1])))
        elif edits:
            read = trackedits.open_draft if self.headers.get("X-Map2Lap-Edits") == "compact" else trackedits.load_with_history
            self._edits_answer(lambda: read(settings.ac_path(), edits[1]), headers={"Cache-Control": "no-store"})
        elif (history := re.fullmatch(r"/api/editor/([a-z0-9_]+)/edits/history", urlsplit(self.path).path)):
            query = parse_qs(urlsplit(self.path).query)
            self._edits_answer(lambda: trackedits.opened_history(settings.ac_path(), history[1], query.get("base", [""])[0],
                                                                 int(query.get("revision", ["-1"])[0])),
                               headers={"Cache-Control": "no-store"})
        elif (saved_edits := re.fullmatch(r"/api/editor/([^/]+)/edits/saved", self.path)):
            self._edits_answer(lambda: trackedits.saved_edits(settings.ac_path(), generator.slug(saved_edits[1])))
        elif station := re.fullmatch(r"/api/music/radio/([a-z0-9]+)", self.path):
            entry = musictrack.STATIONS.get(station[1])
            if not entry:
                return self._send(404, {"error": "Unknown station"})
            if station[1] == "groovesalad":
                return self._station_preview(entry[1])
            self._send(302, b"", headers={"Location": entry[1], "Cache-Control": "no-store"})
        elif self.path == "/api/music/songs":
            try:
                ac = settings.ac_path()
                catalogue = musictrack.catalogue(ac)
                best_laps(ac, [track for song in catalogue["songs"] for layouts in song.get("variants", {}).values()
                               for track in layouts.values()])
                self._send(200, catalogue, headers={"Cache-Control": "no-store"})
            except (OSError, ValueError) as error:
                self._send(400, {"error": str(error)})
        elif self.path == "/api/music/tracks":
            try:
                ac = settings.ac_path()
                self._send(200, {"tracks": best_laps(ac, musictrack.listing(ac))}, headers={"Cache-Control": "no-store"})
            except (OSError, ValueError) as error:
                self._send(400, {"error": str(error)})
        elif urlsplit(self.path).path == "/api/music/map":
            query = parse_qs(urlsplit(self.path).query)
            song_id = query.get("song_id", [""])[0]
            kind = query.get("kind", ["route"])[0]
            preset = query.get("preset", ["space"])[0]
            folder = musictrack.installed(settings.ac_path(), name=query.get("track", [None])[0]).get((song_id, kind, preset))
            if folder and (folder / "map.png").is_file():
                self._send(200, (folder / "map.png").read_bytes(), "image/png", headers={"Cache-Control": "no-store"})
            else:
                self._send(404, {"error": "No installed stage map for this song"})
        elif self.path == "/api/status":
            with lock:
                st = dict(job)
            st["elapsed"] = ((st["ended"] or time.time()) - st["started"]) if st["started"] else None
            self._send(200, st)
        elif self.path == "/api/settings":
            self._send(200, settings_view())
        elif self.path == "/api/tracks":
            self._send(200, {"tracks": track_facts(settings.ac_path(), mytracks.listing(settings.ac_path())),
                             "car": play_car()[1]})
        elif match := re.fullmatch(r"/api/kunos/([a-z0-9_-]+)(?:/([a-z0-9_-]+))?/map\.png", self.path):
            image = kunostracks.map_image(settings.ac_path(), match[1], match[2] or "")
            self._send(200 if image else 204, image or b"", "image/png", headers={"Cache-Control": "no-cache"})
        elif self.path == "/api/kunos":
            self._send(200, {"tracks": kunostracks.listing(settings.ac_path())})
        elif self.path == "/api/official":
            self._send(*official_tracks())
        elif self.path == "/api/official/progress":
            self._send(200, official_state)
        elif (selected := re.fullmatch(r"/api/tracks/([a-z0-9_]+)/editor-state", self.path)):
            self._send(200, editor_state(settings.ac_path(), selected[1]), headers={"Cache-Control": "no-store"})
        elif self.path == "/api/cars":
            last = last_car()
            self._send(200, {"cars": cars(), "last": car_name(last) if last else None})
        elif urlsplit(self.path).path == "/api/play/options":
            query = parse_qs(urlsplit(self.path).query, keep_blank_values=True)
            name = query.get("name", [""])[0]
            if "layout" in query:
                options = kunostracks.play_options(settings.ac_path(), name, query["layout"][0])
                if options is None:
                    return self._send(404, {"error": "This Kunos track or layout is not installed"})
            else:
                track = Path(settings.ac_path(), "content/tracks", generator.slug(name))
                options = {"max_opponents": _opponent_limit(track)}
            self._send(200, {**options, "grip": weather.grip_options(race_ini())})
        elif self.path in ("/api/update", "/api/update?fresh=1"):   # (a newer Map2Lap on GitHub: the page links it)
            rel = version.latest(fresh=self.path.endswith("fresh=1"))
            newer = bool(rel) and version.key(rel["version"]) > version.key(version.VERSION)
            self._send(200, {"newer": newer, "can_install": newer and bool(rel["archive"]) and updater.possible(),
                             **(rel or {})})
        elif self.path == "/api/update/progress":
            self._send(200, updater.state)
        elif self.path == "/api/cache":             # (counts every file: ~2 s for 170,000)
            size, files = mapcache.usage()
            self._send(200, {"bytes": size, "files": files})
        elif self.path == "/api/buildfiles":
            self._send(200, {"bytes": build_files_bytes()})
        else:
            file = web_file(self.path)
            if file is None:
                return self._send(404, {"error": "not found"})
            with open(file, "rb") as f:
                self._send(200, f.read(), WEB_TYPES.get(os.path.splitext(file)[1], "application/octet-stream"))

    def _music_upload(self):
        """Read one bounded audio upload directly, keeping JSON requests separate."""
        if not self._own_page("application/octet-stream"):
            return self._send(403, {"error": "Only the Map2Lap page can import a song"})
        try:
            size = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            size = 0
        if not 0 < size <= musicsource.MAX_UPLOAD_BYTES:
            self.close_connection = True
            return self._send(413 if size > 0 else 400, {"error": "Choose an audio file of up to 64 MiB"})
        filename = parse_qs(urlsplit(self.path).query).get("name", [""])[0]
        try:
            data = self.rfile.read(size)
            if len(data) != size:
                raise ValueError("The audio upload was interrupted")
            song = musicsource.upload(filename, data)
            self._send(200, {"song": musictrack.song_choice(song)})
        except (OSError, ValueError) as error:
            self._send(400, {"error": str(error)})

    def do_POST(self):
        if self.path in ("/api/garage/preview", "/api/garage/export", "/api/garage/delete", "/api/garage/sidewall",
                         "/api/garage/decal", "/api/garage/caps", "/api/garage/bench", "/api/garage/bench/start", "/api/garage/bench/cancel"):
            if not self._own_page():
                return self._send(403, {"error": "Open Garage in Map2Lap"})
            try:
                body = self._body()
                if self.path.endswith(("/bench", "/bench/start")):
                    return self._send(*start_bench(body))
                if self.path.endswith("/bench/cancel"):
                    try:
                        return self._send(200, garagebench.cancel(body.get("token")))
                    except ValueError as error:
                        return self._send(404, {"error": str(error)})
                    except OSError:
                        return self._send(409, {"error": "Could not signal the test bench. Press Esc in AC."})
                if self.path.endswith("/caps"):
                    return self._send(200, garage.cap_preview(settings.ac_path(), body))
                if self.path.endswith("/decal"):
                    return self._send(200, garagebodydecals.preview(body), "image/png")
                if self.path.endswith("/sidewall"):
                    return self._send(200, garagesidewall.preview(body), "image/png")
                if self.path.endswith("/preview"):
                    return self._send(200, garage.preview(settings.ac_path(), body))
                with play_lock:
                    deleting = self.path.endswith("/delete")
                    if system.running("acs.exe"):
                        action = "deleting" if deleting else "exporting"
                        if not deleting and isinstance(body, dict):
                            if body.get("replace"):
                                action = "saving"
                            elif body.get("saveAs"):
                                action = "saving a copy"
                        return self._send(409, {"error": f"Close Assetto Corsa before {action}."})
                    if deleting:
                        return self._send(200, garage.delete(settings.ac_path(), body.get("model")))
                    return self._send(200, garage.install(settings.ac_path(), body))
            except garage.InstallConflict as error:
                return self._send(409, {"error": str(error)})
            except ImportError:
                return self._send(400, {"error": "The AC archive reader is missing. Install the dependencies in requirements.txt."})
            except (OSError, ValueError, KeyError, AttributeError, TypeError, EOFError,
                    struct.error, configparser.Error, AssertionError):
                if self.path.endswith("/delete"):
                    return self._send(400, {"error": "Could not remove this car. Check the Garage export and close Content Manager's preview."})
                return self._send(400, {"error": "Check the original car, its physics and sound files, and write access to the cars folder."})
        if urlsplit(self.path).path == "/api/music/upload":
            return self._music_upload()
        if self.path == "/api/music/build":
            if not self._own_page():
                return self._send(403, {"error": "Only the Map2Lap page can build a music track"})
            try:
                body = self._body()
                self._send(*start_music_build(body.get("song_id"), body.get("kind", "route"), body.get("setting"), body.get("mixed_lanes", False),
                                              body.get("preset", "space"), body.get("lanes"), body.get("generate_ai_line", True),
                                              body.get("design", "auto"), body.get("profile"), body.get("curviness")))
            except (AttributeError, OSError, ValueError) as error:
                self._send(400, {"error": str(error)})
            return
        if route := re.fullmatch(r"/api/lobby/(host|play|close)", self.path):
            return self._lobby(route[1])
        if route := re.fullmatch(r"/api/lobby/([^/]+)/(join|leave|build|check|drive)", self.path):
            return self._lobby(route[2], route[1])
        if route := re.fullmatch(r"/api/multiplayer/(roll|car|leave|join|install)", self.path):
            return self._multiplayer(route[1])
        if route := re.fullmatch(r"/api/feedback(?:/([1-9][0-9]*)/(messages|seen))?", self.path):
            return self._feedback(route)
        record = re.fullmatch(r"/api/editor/([a-z0-9_]+)/ai-line/record(?:/([0-9a-f]{32}))?", self.path)
        if record:
            if not self._own_page():
                return self._send(403, {"error": "Only the editor can record a line"})
            from app import recordingpractice
            try:
                model = Path(trackview.kn5_path(settings.ac_path(), record[1]))
                if record[2]:
                    return self._send(200, recordingpractice.result(model, record[2]))
                body = self._body()
                return self._send(*play(record[1], body.get("clock"), body.get("weather"), session="practice", record=True))
            except (ValueError, OSError, trackview.NotOurs) as error:
                return self._send(400, {"error": str(error)})
        preview = re.fullmatch(r"/api/editor/([a-z0-9_]+)/ai-line/(move-preview|margins|prepare)(?:/([0-9a-f]{64}))?", self.path)
        if preview:
            if not self._own_page():
                return self._send(403, {"error": "Only the editor can preview AI line edits"})
            try:
                from server_editor import _installed_lane, _margin_preview, _move_preview
                body = self._body()
                if preview[2] == "prepare":
                    from app import lanerecording
                    with _installed_lane(preview[1]) as model:
                        ready = lanerecording.prepare(model, body.get("source"), body.get("aiCorrections", []))
                        result = {k: ready[k] for k in ("file", "skipped")}
                elif preview[2] == "margins":
                    with _installed_lane(preview[1]) as model:
                        result = _margin_preview(model, body)
                else:
                    model = Path(trackview.kn5_path(settings.ac_path(), preview[1]))
                    result = _move_preview(model, {**body, "source": preview[3]} if preview[3] else body)
                return self._send(200, result)
            except trackview.Unreadable as e:
                return self._send(409, {"changed": True, "error": str(e)})
            except (trackview.NotOurs, *ailinestate.ERRORS) as e:
                return self._send(400, {"error": ailinestate.reason(e)})
        lane = re.fullmatch(r"/api/editor/([a-z0-9_]+)/ai-line/recalculate", self.path)
        if lane:
            if not self._own_page():
                return self._send(403, {"error": "Only the page itself can recalculate a line"})
            ac, name = settings.ac_path(), lane[1]
            try:
                model = Path(trackview.kn5_path(ac, name))
            except trackview.NotOurs:
                return self._send(404, {"error": "Track file missing"})
            if (mytracks.load(model.parent) or {}).get("area"):
                return self._send(400, {"error": "AI lines require a Route or Circuit"})
            try:
                options = self._body()
                saved_inputs = options.get("inputs")
                retry = options.get("retry", True) is True
            except (ValueError, AttributeError):
                return self._send(400, {"error": "Invalid AI line request"})
            if saved_inputs is None and trackedits.changes(ac, name):
                return self._send(409, {"error": "Save the track first."})
            with lock:
                if error := _play_blocker():
                    return self._send(200, {"status": "deferred", "message": error})
            result = ailanejobs.ensure(model, mytracks.is_circuit(model.parent), retry=retry, saved_inputs=saved_inputs,
                                       place_margins=retry)
            if result["status"] in ("superseded", "deferred") or result.get("hints", {}).get("unplaced") == "manual":
                return self._send(200, result)
            if result["status"] != "ready":
                return self._send(409, {"error": result.get("message", "The installed AI line changed. Please retry.")})
            return self._send(200, result)
        if self.path == "/api/csp/install":
            if not self._own_page():
                return self._send(403, {"error": "Only the page itself can install CSP"})
            try:
                size = int(self.headers.get("Content-Length") or 0)
                if not 0 < size <= 4096:
                    return self._send(400, {"error": "No valid CSP installation request"})
                body = self._body()
                if not isinstance(body, dict):
                    raise ValueError("No valid CSP installation request")
                code, answer = install_csp(body.get("path"))
                return self._send(code, answer)
            except (ValueError, TypeError):
                return self._send(400, {"error": "No valid CSP installation request"})
        if urlsplit(self.path).path.startswith("/api/library/"):
            return self._library()
        density = re.fullmatch(r"/api/editor/([^/]+)/car-density", self.path)
        if density:
            if not self._own_page():
                return self._send(403, {"error": "Only the page itself can edit car density"})
            if int(self.headers.get("Content-Length") or 0) > trackedits.MAX_BYTES:
                self.close_connection = True
                return self._send(413, {"error": "Select fewer cars"})
            return self._edits_answer(lambda: trackedits.car_density(settings.ac_path(), density[1], self._body()))
        spacing = re.fullmatch(r"/api/editor/([^/]+)/tree-spacing", self.path)
        if spacing:
            if not self._own_page():
                return self._send(403, {'error': 'Only the page itself can edit tree spacing'})
            if int(self.headers.get('Content-Length') or 0) > trackedits.MAX_BYTES:
                self.close_connection = True
                return self._send(413, {'error': 'Select fewer trees'})
            return self._edits_answer(lambda: trackedits.tree_spacing(settings.ac_path(), spacing[1], self._body()))
        house = re.fullmatch(r"/api/editor/([a-z0-9_]+)/house-preview", self.path)
        if house:
            if not self._own_page():
                return self._send(403, {"error": "Open the house in the Editor"})
            if int(self.headers.get("Content-Length") or 0) > 4096:
                return self._send(413, {"error": "Select one house"})
            return self._house_preview(house[1])
        wall = re.fullmatch(r"/api/editor/([^/]+)/wall", self.path)
        if wall:
            if not self._own_page():
                return self._send(403, {"error": "Only the page itself can edit a wall"})
            if int(self.headers.get("Content-Length") or 0) > trackedits.MAX_BYTES:
                self.close_connection = True
                return self._send(413, {"error": "Select fewer walls"})
            return self._edits_answer(lambda: trackedits.wall_edit(settings.ac_path(), wall[1], self._body()))
        paint = re.fullmatch(r"/api/editor/([^/]+)/(paint|paint-settings|textures|verge-material)", self.path)
        if paint:
            if not self._own_page():
                return self._send(403, {"error": "Only the page itself can edit materials"})
            if int(self.headers.get("Content-Length") or 0) > trackedits.MAX_BYTES:
                self.close_connection = True
                return self._send(413, {"error": "Too many material changes"})
            def work():
                body = self._body()
                ac, name = settings.ac_path(), generator.slug(paint[1])
                if paint[2] == "paint":
                    try:
                        return trackedits.paint(ac, name, body, lambda phase, done, total: painting.update(
                            {name: {"phase": phase, "done": done, "total": total}}))
                    finally:
                        painting.pop(name, None)
                if paint[2] == "verge-material":
                    return trackedits.verge_edit(ac, name, body)
                if paint[2] == "paint-settings":
                    return trackedits.restyle(ac, name, body)
                try:
                    return {"paints": body["paints"], "textures": trackpaint.descriptors(ac, name, body["base"], body["paints"])}
                except (ValueError, KeyError, TypeError) as e:
                    raise trackedits.Invalid(str(e)) from e
            return self._edits_answer(work)
        move = MOVE_PATH.fullmatch(self.path)
        if move:
            if not self._own_page():
                return self._send(403, {"error": "Only the page itself can move an object"})
            if int(self.headers.get("Content-Length") or 0) > trackedits.MAX_BYTES:
                self.close_connection = True
                return self._send(413, {"error": "No objects to move"})
            return self._edits_answer(lambda: trackedits.grounded(settings.ac_path(), move[1], self._body()))
        copy = COPY_PATH.fullmatch(self.path)
        if copy:
            if not self._own_page():
                return self._send(403, {"error": "Only the page itself can copy an object"})
            if int(self.headers.get("Content-Length") or 0) > trackedits.MAX_BYTES:
                self.close_connection = True
                return self._send(413, {"error": "No object to copy"})
            return self._edits_answer(lambda: trackedits.copy_template(settings.ac_path(), copy[1], self._body()))
        model = re.fullmatch(r"/api/editor/([^/]+)/model", self.path)
        if model:
            if not self._own_page():
                return self._send(403, {"error": "Only the page itself can place a model"})
            if int(self.headers.get("Content-Length") or 0) > trackedits.MAX_BYTES:
                self.close_connection = True
                return self._send(413, {"error": "Too many model settings"})
            return self._edits_answer(lambda: trackedits.model(settings.ac_path(), model[1], self._body()))
        save = SAVE_PATH.fullmatch(self.path)
        if save:
            return self._save_track(save[1])
        if self.path == "/api/kunos/import":
            return self._import_kunos()
        brush = BRUSH_PATH.fullmatch(self.path)
        if brush:
            return self._brush(brush[1], bool(brush[2]))
        band = BAND_PATH.fullmatch(self.path)
        if band:
            return self._band(band[1], band[2])
        bend = BEND_PATH.fullmatch(self.path)
        if bend:
            return self._bend(bend[1], bend[2])
        bank = BANK_PATH.fullmatch(self.path)
        if bank:
            return self._bank(bank[1], bank[2])
        separate = SEPARATE_PATH.fullmatch(self.path)
        if separate:
            return self._separate(separate[1], separate[2])
        railbridge = RAILBRIDGE_PATH.fullmatch(self.path)
        if railbridge:
            return self._railbridge(railbridge[1])
        sidewalk = SIDEWALK_PATH.fullmatch(self.path)
        if sidewalk:
            return self._sidewalk(sidewalk[1])
        kerb = KERB_PATH.fullmatch(self.path)
        if kerb:
            return self._kerb_way(kerb[1])
        stitch = STITCH_PATH.fullmatch(self.path)
        if stitch:
            return self._stitch_way(stitch[1])
        try:
            body = self._body()
            if self.path == "/api/route":
                points = [tuple(p) for p in body["points"]]
                try:
                    if body.get("circuit_draft"):
                        pts, length = generator.circuit_draft(points)
                    elif body.get("kind") == "circuit":
                        lap = generator.circuit_route(points)
                        pts, length = lap.coords, lap.length_m
                    else:
                        pts, length = generator.route(points)
                except circuitlap.NoLap as e:
                    return self._send(400, {"error": str(e)})
                self._send(200, {"coords": pts, "length_m": length})
            elif self.path == "/api/name":            # suggestion for the track name (generator.auto_title)
                self._send(200, {"title": generator.auto_title([tuple(p) for p in body.get("points") or []],
                                                               body.get("area"))})
            elif self.path == "/api/place":           # name for a pin set on the map (town, district)
                town, part = generator.place(float(body["lat"]), float(body["lon"]))
                self._send(200, {"name": ", ".join(x for x in (town, part) if x) or None})
            elif self.path == "/api/code" and body.get("make"):     # the code of a new route or area
                try:
                    code = trackcode.encode({**body["make"], "track_version": version.TRACK_VERSION})
                except ValueError as e:
                    return self._send(400, {"error": str(e)})
                self._send(200, {"code": code})
            elif self.path == "/api/code":            # a pasted track code: its pins and width, or its area
                try:
                    got = trackcode.decode(body.get("code"))
                except trackcode.BadCode as e:
                    self._send(200, {"error": str(e)})
                else:
                    self._send(200, {**got, "current": version.TRACK_VERSION})
            elif self.path == "/api/search":          # places for the start/finish/place fields
                self._send(200, {"places": generator.search((body.get("q") or "").strip()[:200])})
            elif self.path == "/api/settings":
                new = {}
                if "ac_path" in body:                  # (empty: look through Steam again)
                    try:
                        new["ac_path"] = settings.checked_ac_path(body["ac_path"])
                    except ValueError as e:
                        return self._send(400, {"error": str(e)})
                if "clean" in body:
                    new["clean"] = bool(body["clean"])
                if "cores" in body:
                    new["cores"] = min(100, max(1, int(body["cores"])))
                if "cache_gb" in body:                 # (0: no limit)
                    new["cache_gb"] = min(10000.0, max(0.0, float(body["cache_gb"])))
                if "car" in body:                      # (empty: the one driven last)
                    car = (body["car"] or "").strip() or None
                    if car and not os.path.isdir(os.path.join(settings.ac_path(), "content", "cars", car)):
                        return self._send(400, {"error": "That car is not installed"})
                    new["car"] = car
                if "debug_app" in body:
                    new["debug_app"] = bool(body["debug_app"])
                if "weather_effects" in body:
                    if not isinstance(body['weather_effects'], bool):
                        return self._send(400, {"error": "Weather effects must be on or off"})
                    new['weather_effects'] = body['weather_effects']
                try:
                    s = settings.save(new)
                except PermissionError:
                    return self._send(500, {"error": "Cannot save settings.json. Check write access to the Map2Lap folder and settings.json."})
                except OSError as e:
                    return self._send(500, {"error": f"Could not save settings.json in the Map2Lap folder. {e.strerror or e}"})
                except ValueError:
                    return self._send(500, {"error": "Cannot read settings.json in the Map2Lap folder. Check the file format."})
                if "debug_app" in new or ("ac_path" in new and s["debug_app"]):   # (into a newly set AC folder too)
                    try:
                        debugapp.sync(settings.ac_path(s), s["debug_app"])
                    except OSError as e:
                        return self._send(200, {**settings_view(s), "warning": f"Settings saved. Could not update Track Debug. {e}"})
                self._send(200, settings_view(s))
            elif self.path == "/api/browse":
                try:
                    self._send(200, {"path": browse_folder(settings.ac_path())})
                except system.NoPicker as e:
                    self._send(409, {"error": str(e)})
            elif self.path == "/api/build":
                name = generator.slug(body.get("name") or "route")
                mode = {"kind": "circuit"} if body.get("kind") == "circuit" else {}
                self._send(*start_build(name, body.get("title") or name, [tuple(p) for p in body.get("points") or []],
                                        body.get("width", 100), body.get("area"), body.get("terrain_cell_m", 2),
                                        body.get("parked_cars", True), body.get("tree_spacing_m", 0),
                                        body.get("ground_quality", "sd"), auto_stitch=body.get("auto_stitch", False),
                                        infer_sidewalks=body.get("infer_sidewalks", True), generate_ai_line=body.get("generate_ai_line", True), **mode))
            elif self.path == "/api/rebuild":           # a track from "My tracks" with its settings,
                name = generator.slug(body.get("name") or "")      # replaced or (copy) as a new one next to it
                info = mytracks.load(os.path.join(settings.ac_path(), "content", "tracks", name))
                if info is None:
                    return self._send(404, {"error": "No saved build settings for this track"})
                if info.get("official"):            # (finished as published: app/official.py)
                    return self._send(409, {"error": "Published Map2Lap tracks cannot be rebuilt"})
                title = info["title"]
                mode = {"kind": "circuit", "circuit_source": name} if info.get("kind") == "circuit" else {}
                edits = info.get("edits") or {}
                if edits.get("aiCorrections") or edits.get("aiMargins"):
                    mode["ai_source"] = name
                if body.get("copy"):
                    name, title = mytracks.copy_name(settings.ac_path(), name, title)
                self._send(*start_build(name, title, [tuple(p) for p in info["points"]], body.get("width", info.get("width")),
                                        info.get("area"), body.get("terrain_cell_m", info.get("terrain_cell_m", 2)),
                                        body.get("parked_cars", info.get("parked_cars", True)),
                                        body.get("tree_spacing_m", info.get("tree_spacing_m", 0)),
                                        body.get("ground_quality", info.get("ground_quality", "sd")),
                                        auto_stitch=body.get("auto_stitch", info.get("auto_stitch", False)),
                                        infer_sidewalks=body.get("infer_sidewalks", info.get("infer_sidewalks", True)),
                                        generate_ai_line=body.get("generate_ai_line", info.get("generate_ai_line", True)), **mode))
            elif self.path == "/api/kunos/play":
                name, layout = body.get("name"), body.get("layout")
                if not isinstance(name, str) or name not in kunostracks.LAYOUTS or not isinstance(layout, str):
                    return self._send(400, {"error": "Choose an installed Kunos track and layout"})
                self._send(*play(name, body.get("clock"), body.get("weather"), body.get("car"),
                                 session=body.get("session"), laps=body.get("laps"), ai=body.get("ai"),
                                 grip=body.get("grip"), stock_layout=layout))
            elif self.path == "/api/play":
                if body.get("hotlap", False) is not False:
                    self._send(400, {"error": "Choose the session with the session field"})
                else:
                    self._send(*play(generator.slug(body.get("name") or ""), body.get("clock"), body.get("weather"),
                                     body.get("car"), session=body.get("session"), laps=body.get("laps"), ai=body.get("ai"),
                                     grip=body.get("grip"), music_no_damage=body.get("music_no_damage", False),
                                     music_no_fuel=body.get("music_no_fuel", False), music_traffic=body.get("music_traffic", False),
                                     music_oncoming=body.get("music_oncoming", False),
                                     music_density=body.get("music_density", "light"), music_speed=body.get("music_speed", "default"),
                                     music_balance=body.get("music_balance", 50), music_shuffle=body.get("music_shuffle", False),
                                     music_off=body.get("music_off", False), music_live=body.get("music_live"),
                                     **({"skin": body["skin"]} if "skin" in body else {})))
            elif self.path == "/api/official/install":
                self._send(*official_install(str(body.get("id") or "")))
            elif self.path == "/api/delete":
                self._send(*delete_track(generator.slug(body.get("name") or ""), song_tracks=body.get("song_tracks") is True,
                                         song_file=body.get("song_file") is True))
            elif self.path == "/api/cache/clear":
                self._send(*clear_cache())
            elif self.path == "/api/buildfiles/clear":
                self._send(*clear_build_files())
            elif self.path == "/api/update/install":
                self._send(*install_update())
            elif self.path == "/api/stop":
                with lock:
                    if job["state"] == "running" and (job.get("plan") or {}).get("music_song_id"):
                        job["state"] = "stopping"
                        return self._send(200, {"ok": True})
                    p = running["proc"]
                    if job["state"] != "running" or p is None:
                        return self._send(409, {"error": "No build is running"})
                    job["state"] = "stopping"
                system.kill_tree(p.pid)         # (with the worker processes)
                self._send(200, {"ok": True})
            else:
                self._send(404, {"error": "not found"})
        except Exception as e:
            self._send(500, {"error": str(e)})

    def log_message(self, fmt, *args):      # (no line per status request in the terminal)
        pass


if __name__ == "__main__":
    system.trust_windows_certificates()
    srv = Server(("127.0.0.1", PORT), Handler)
    tidy_interrupted()
    _retire_route_layouts(settings.ac_path())
    _resume_best()
    if settings.ac_path() and multiplayer.pending(Path(race_ini())):
        multiplayer.watch(Path(race_ini()))
    try:
        trackcopy.tidy(settings.ac_path() or "")
    except OSError:
        pass                            # (AC folder not reachable: the next try makes its own room)
    updater.drop_old()
    try:                                # (AC as Settings say)
        debugapp.sync(settings.ac_path(), settings.load()["debug_app"])
    except OSError:
        pass
    print(f"Map2Lap: http://localhost:{PORT}  (stop with Ctrl+C)", flush=True)
    if "--no-browser" not in os.sys.argv:
        webbrowser.open(f"http://localhost:{PORT}")
    try:
        srv.serve_forever()
    finally:
        shutdown()
