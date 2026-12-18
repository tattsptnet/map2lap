"""Settings of the generator page: settings.json next to this script (not in git).

    ac_path  Assetto Corsa folder the tracks go into; None: found through Steam (find_ac)
    clean    delete the build files afterwards (generator.clean_up; on the page the inverse checkbox "Keep build files",
             on by default: changing a track in the Editor will build on them)
    cores    % of the logical cores used for a build (parallel.SHARE)
    cache_gb size limit of the build's map data cache in GB, 0: none (mapcache.trim); Editor caches are separate
    car      car for "Play" (folder under content/cars); None: the one driven last (race.ini, server.play_car)
    debug_app the CSP app "Track Debug" in AC (debugapp)
    weather_effects Map2Lap's extra rain/snow/windscreen script and weather helper on Play; off allows native CSP effects
"""
import json
import os
import tempfile
import threading

from app import system
from app.paths import ROOT

FILE = os.path.join(ROOT, "settings.json")
LOCK = threading.RLock()
DEFAULTS = {"ac_path": None, "clean": False, "cores": 75, "cache_gb": 20,     # (20 GB: BeamNG.Earth's default)
            "car": None, "debug_app": False, "weather_effects": True,
            "feedback_key": None, "feedback_seen": {}}


def load():
    try:
        with LOCK, open(FILE, encoding="utf-8") as f:
            return {**DEFAULTS, **json.load(f)}
    except (OSError, ValueError):
        return dict(DEFAULTS)


def save(values):
    # A preferences change and a ticket acknowledgement can arrive on different HTTP threads.
    with LOCK:
        s = {**load(), **{k: v for k, v in values.items() if k in DEFAULTS}}
        tmp = tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=os.path.dirname(FILE) or ".", delete=False)
        try:
            with tmp:
                json.dump(s, tmp, ensure_ascii=False, indent=1)
            os.replace(tmp.name, FILE)
        finally:
            if os.path.exists(tmp.name):
                os.unlink(tmp.name)
        return s


def is_ac(path):
    """An AC folder: has content/tracks."""
    return bool(path) and os.path.isdir(os.path.join(path, "content", "tracks"))


def find_ac():
    """AC in the Steam libraries (system.steam_libraries); else None."""
    for lib in system.steam_libraries():
        p = os.path.join(lib, "steamapps", "common", "assettocorsa")
        if is_ac(p):
            return p
    return None


def ac_path():
    """The AC folder: the one set, else the one found, else Steam's default location."""
    return (load()["ac_path"] or find_ac()
            or os.path.join(system.STEAM_DEFAULT, "steamapps", "common", "assettocorsa"))
