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
import time

from app import system
from app.paths import ROOT

FILE = os.path.join(ROOT, "settings.json")
LOCK = threading.RLock()
DEFAULTS = {"ac_path": None, "clean": False, "cores": 75, "cache_gb": 20,     # (20 GB: BeamNG.Earth's default)
            "car": None, "debug_app": False, "weather_effects": True,
            "feedback_key": None, "feedback_seen": {}}


def _read():
    """Read settings under LOCK. Only a missing file is safe to initialise on save."""
    try:
        with open(FILE, encoding="utf-8-sig") as f:
            values = json.load(f)
    except FileNotFoundError:
        return dict(DEFAULTS)
    if not isinstance(values, dict):
        raise ValueError("Invalid settings.json")
    return {**DEFAULTS, **values}


def load():
    try:
        with LOCK:
            return _read()
    except (OSError, ValueError):
        return dict(DEFAULTS)


def _replace(temporary):
    """Replace settings.json atomically, allowing a brief Windows file lock to clear."""
    # Scanners and readers can briefly deny a rename. Bound the wait under LOCK to 300 ms.
    for delay in (0.1, 0.2, None):
        try:
            os.replace(temporary, FILE)
            return
        except OSError as e:
            if delay is None or getattr(e, "winerror", None) not in (5, 32, 33):
                raise
            time.sleep(delay)


def save(values):
    # A preferences change and a ticket acknowledgement can arrive on different HTTP threads.
    with LOCK:
        s = {**_read(), **{k: v for k, v in values.items() if k in DEFAULTS}}
        tmp = tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=os.path.dirname(FILE) or ".", delete=False)
        try:
            with tmp:
                json.dump(s, tmp, ensure_ascii=False, indent=1)
            _replace(tmp.name)
        finally:
            if os.path.exists(tmp.name):
                os.unlink(tmp.name)
        return s


def is_ac(path):
    """An AC folder: has content/tracks."""
    return bool(path) and os.path.isdir(os.path.join(path, "content", "tracks"))


def checked_ac_path(value):
    """Check a pasted or picked AC folder without changing the saved path. Empty means Steam detection."""
    if value is not None and not isinstance(value, str):
        raise ValueError("Enter the path to your Assetto Corsa folder.")
    path = (value or "").strip()
    if not path:
        return None
    # Explorer's Copy as path includes a pair of quotes, even for paths without spaces.
    if len(path) >= 2 and (path[0], path[-1]) in (('"', '"'), ('“', '”'), ('„', '“')):
        path = path[1:-1]
    if not path or "\x00" in path:
        raise ValueError("Enter the path to your Assetto Corsa folder.")
    path = os.path.normpath(path)
    try:
        # isdir hides permission errors. Opening the directory also checks that tracks can be listed.
        with os.scandir(os.path.join(path, "content", "tracks")):
            return path
    except (FileNotFoundError, NotADirectoryError):
        if not os.path.isdir(path):
            raise ValueError("Folder not found. Check the drive and path.") from None
        raise ValueError("This folder is missing content/tracks. Choose the Assetto Corsa installation folder.") from None
    except PermissionError:
        raise ValueError("Cannot read content/tracks. Check the folder permissions.") from None
    except OSError:
        raise ValueError("Cannot open content/tracks. Check the drive and path.") from None


def find_ac():
    """AC in the Steam libraries (system.steam_libraries); else None."""
    for lib in system.steam_libraries():
        p = os.path.join(lib, "steamapps", "common", "assettocorsa")
        if is_ac(p):
            return p
    return None


def ac_path(values=None):
    """The AC folder: the one set, else the one found, else Steam's default location."""
    return ((values if values is not None else load())["ac_path"] or find_ac()
            or os.path.join(system.STEAM_DEFAULT, "steamapps", "common", "assettocorsa"))
