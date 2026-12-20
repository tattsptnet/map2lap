"""Player side of scheduled races. The installation key and AC ticket stay in this process."""
import base64
import configparser
import hashlib
import http.client
import io
import json
import math
import os
from pathlib import Path
import re
import shutil
import tempfile
import threading
import time
import sys
import urllib.error
import urllib.request
import uuid

from app import drivername, feedback, mytracks, system, version

_FOLDER = re.compile(r"[A-Za-z0-9_-][A-Za-z0-9_.-]{0,63}")
_files = threading.RLock()


class Refused(Exception):
    def __init__(self, message, status=409):
        super().__init__(message)
        self.status = status


def api_request(path, fields=None, method=None):
    """The authenticated request for the site's `/api/<path>`; never forwards credentials on redirects."""
    base = os.environ.get("MAP2LAP_RACES_URL", feedback.BASE_URL).rstrip("/")
    req = urllib.request.Request(f"{base}/api/{path}", method=method, headers={"User-Agent": version.USER_AGENT})
    req.add_unredirected_header("Authorization", "Bearer " + feedback.installation_key())
    if fields is not None:
        req.add_header("Content-Type", "application/json")
        req.data = json.dumps(fields).encode()
    return req


def _open(req, timeout, opener=None):
    """The site's response to `req` (through opener, an urllib opener, when given); Refused with the site's message
    or 503 when it cannot be reached."""
    try:
        return (opener.open if opener else urllib.request.urlopen)(req, timeout=timeout)
    except urllib.error.HTTPError as exc:
        try:
            message = json.load(exc).get("error")
        except (ValueError, OSError):
            message = None
        raise Refused(message or "Race service could not accept the request.", exc.code) from exc
    except (ValueError, OSError) as exc:
        raise Refused("Race service unavailable. Check your internet connection.", 503) from exc


def site_json(req, timeout=10, retry=False, opener=None):
    """Send req and read its JSON. Retry a read or idempotent report once on a broken connection."""
    for attempt in range(2 if retry else 1):
        try:
            with _open(req, timeout, opener) as response:
                return json.load(response)
        except Refused as exc:
            if (not retry or attempt or isinstance(exc.__cause__, urllib.error.HTTPError)
                    or not isinstance(exc.__cause__, OSError)):
                raise
        except (OSError, http.client.HTTPException, ValueError) as exc:
            if not retry or attempt or isinstance(exc, ValueError):
                raise Refused("Race service unavailable. Check your internet connection.", 503) from exc


def site_get(path, opener=None):
    """Read an API path on a fresh connection, with a second try after a network failure."""
    return site_json(api_request(path), timeout=5, retry=True, opener=opener)


def request(path="next", fields=None):
    """Send a race action once, or fetch a race resource by path."""
    if fields is None:
        return site_get(f"races/{path}")
    return site_json(api_request(f"races/{path}", fields))


LIVE_CAR = ("slot", "place", "name", "kind", "heading_deg", "progress_m", "gap_ahead_ms", "gap_leader_ms", "total_ms",
            "retired")


def live_view(race):
    """One live race event with AC positions (east, up, south in metres) for the 3D scene
    and geographic positions for the map when the track anchor is known. Pure."""
    cars = [car for car in race.get("cars") or [] if isinstance(car, dict)]
    anchor, frame = race.get("anchor"), None
    if isinstance(anchor, list) and len(anchor) == 2:
        import generator            # (BeamNG.Earth's geodesy: the frame the track was built in)
        frame = generator.geodesy.EnuFrame(*anchor)

    def car_view(car):
        position = car.get("position")
        if not (isinstance(position, list) and len(position) == 3
                and all(type(v) in (float, int) and math.isfinite(v) for v in position)):
            position = None
        at = None
        if position is not None and frame is not None:
            lat, lon, _ = frame.enu_to_geodetic(position[0], -position[2], 0.0)
            at = [round(float(lat), 7), round(float(lon), 7)]
        return {**{k: car.get(k) for k in LIVE_CAR}, "position": position, "at": at}

    return {**{k: race.get(k) for k in ("state", "race_id", "track", "track_version", "start_at_ms", "server_time_ms")},
            "cars": [car_view(car) for car in cars]}


def _ini(data, filename="race.ini"):
    ini = configparser.ConfigParser(interpolation=None, strict=False)
    ini.optionxform = str
    try:
        ini.read_string(data.decode("utf-8-sig"))
    except (configparser.Error, UnicodeError) as exc:
        raise Refused(f"Assetto Corsa's {filename} could not be read.") from exc
    return ini


def driver(path):
    """The local driver's AC name. Use a stable generated name if no profile is configured."""
    try:
        name = _ini(path.read_bytes()).get("CAR_0", "DRIVER_NAME", fallback="")
    except (Refused, OSError):
        name = ""
    # "Player" is AC's placeholder in race.ini when no name was set: the AC profile or Steam name comes first.
    if name.strip() in ("", "Player"):
        name = drivername.get(path.parents[1])
    name = name.strip()
    if name in ("", "Player"):
        suffix = hashlib.sha256(feedback.installation_key().encode()).hexdigest()[:6]
        name = f"Driver {suffix}"
    return " ".join(name.split())[:64]


def installed(ac, track, required):
    """Whether the local track exists in the version named by the race (None: base content)."""
    if not isinstance(track, str) or not _FOLDER.fullmatch(track):
        return False
    folder = ac / "content/tracks" / track
    if not (folder / (track + ".kn5")).is_file():
        return False
    if required is None:
        return True
    try:
        mark = json.loads((folder / mytracks.FILE).read_text(encoding="utf-8-sig")).get("official") or {}
        return mark.get("version") == required and track == "m2l_" + mark.get("id", "")
    except (ValueError, OSError, AttributeError, TypeError):
        return False


def has_car(ac, model):
    return isinstance(model, str) and _FOLDER.fullmatch(model) is not None and (ac / "content/cars" / model / "skins").is_dir()


def player_view(value, ac, name):
    """Enrich public grid data with local content availability. Never expose a join secret."""
    result = {k: value.get(k) for k in ("round_id", "track", "track_version", "cars", "grid_size",
                                         "registration", "registration_ms", "scheduled_ms", "server_time_ms", "entries", "entry", "preparing", "removed",
                                         "track_info", "record", "conditions", "timeMinutes", "car_names",
                                         "starting_grid", "current")}
    result.update(driver=name, installed=installed(ac, value["track"], value["track_version"]),
                  installed_cars=[c for c in value["cars"] if has_car(ac, c)], join=None)
    if ticket := value.get("join"):
        result["join"] = {k: ticket.get(k) for k in ("race_id", "slot", "track", "track_version", "car", "name", "start_at_ms",
                                                      "track_info", "record", "conditions", "timeMinutes", "starting_grid")}
        result["join"].update(installed=installed(ac, ticket["track"], ticket.get("track_version")),
                              car_installed=has_car(ac, ticket["car"]))
    return result


def _backup(path):
    return path.with_name(path.name + ".map2lap-join")


def pending(path, *, password=None, online_only=False):
    """Whether AC's launch is being prepared or played, optionally for this lobby session's password."""
    backup = _backup(path)
    if password is None and not online_only:
        return backup.is_file()
    try:
        saved = json.loads(backup.read_bytes())
    except FileNotFoundError:
        return False
    if password is None:
        return bool(saved["secret"])
    return saved["secret"] == hashlib.sha256(password.encode()).hexdigest()


def _write(path, data):
    temp = tempfile.NamedTemporaryFile(dir=path.parent, delete=False)
    name = Path(temp.name)
    try:
        with temp:
            temp.write(data)
            temp.flush()
            os.fsync(temp.fileno())
        os.replace(name, path)
    finally:
        name.unlink(missing_ok=True)


def _weather_block(script):
    """The track config section for the current lobby's unique Lua script name. Pure."""
    return f"\n; Map2Lap lobby precipitation\n[SCRIPT_...]\nSCRIPT={script}\n".encode("ascii")


def _restore_weather(record):
    """Remove this launch's script and config section, preserving other tools' edits."""
    folder = Path(record["folder"])
    script = folder / record["script"]
    config = folder / "ext_config.ini"
    if config.is_file():
        before = config.read_bytes()
        block = _weather_block(script.name)
        # Config editors may convert the appended section to Windows line endings during the drive.
        pattern = rb"\r?\n".join(re.escape(line) for line in block.split(b"\n"))
        remaining, removed = re.subn(pattern, b"", before, count=1)
        if removed:
            if remaining or record["had_config"]:
                _write(config, remaining)
            else:
                config.unlink()
    if script.is_file() and hashlib.sha256(script.read_bytes()).hexdigest() == record["digest"]:
        script.unlink()
    if not record["had_folder"] and folder.is_dir() and not any(folder.iterdir()):
        folder.rmdir()


def prepare(path, ticket, skin, *, effects=True, ac=None):
    """Save the offline session before atomically installing the site's AC connection details."""
    from app import weather
    fields = ("car", "track", "name", "host", "password")
    if any(not isinstance(ticket.get(k), str) or not ticket[k] or any(ord(c) < 32 for c in ticket[k]) for k in fields):
        raise Refused("The site returned an invalid race entry.")
    if (not all(_FOLDER.fullmatch(ticket[k]) for k in ("car", "track")) or
            not re.fullmatch(r"[A-Za-z0-9.-]+", ticket["host"]) or type(ticket.get("port")) is not int or
            not 1 <= ticket["port"] <= 65535):
        raise Refused("The site returned an invalid race address or car.")
    layout = ticket.get("layout", "")
    if not isinstance(layout, str) or (layout and not _FOLDER.fullmatch(layout)):
        raise Refused("The site returned an invalid track layout.")
    with _files:
        if pending(path):
            raise Refused("A multiplayer drive is already being prepared.")
        path.parent.mkdir(parents=True, exist_ok=True)
        original = path.read_bytes() if path.exists() else None
        ini = _ini(original or b"")
        for section in list(ini):
            if section.startswith(("CAR_", "SESSION_")) or section in ("REMOTE", "MAP2LAP_AI"):
                ini.remove_section(section)
        if "RACE" not in ini:
            ini.add_section("RACE")
        ini["RACE"].update(TRACK=ticket["track"], CONFIG_TRACK=layout, MODEL=ticket["car"], MODEL_CONFIG="", SKIN=skin, CARS="1")
        ini["CAR_0"] = dict(MODEL="-", SKIN=skin, DRIVER_NAME=ticket["name"])
        session = ticket.get("session", "practice" if ticket.get("kind") == "area" else "race")
        if session == "race":
            laps = str(ticket.get("laps") or 1)
            ini["SESSION_0"] = dict(NAME="Race", TYPE="3", LAPS=laps, SPAWN_SET="START")
            # The A–B green clock checks both lap counts, including the previous offline race's.
            ini["RACE"]["RACE_LAPS"] = laps
        elif session == "practice":
            ini.remove_option("RACE", "RACE_LAPS")
            ini["SESSION_0"] = dict(NAME="Practice", TYPE="1", SPAWN_SET="PIT")
        else:
            raise Refused("The lobby returned an unknown session.")
        conditions = weather.parse(ticket.get("conditions") or {}, windscreen_snow=False)
        weather.apply_session(ini, conditions)
        if ticket.get("source") == "kunos":
            # Online CSP uses the local session date even when acServer includes the date in its weather name.
            weather.apply_kunos_date(ini, conditions)
        ini["LIGHTING"]["__MAP2LAP_WEATHER_EFFECTS"] = str(int(effects))
        ini["REMOTE"] = dict(ACTIVE="1", SERVER_IP=ticket["host"], SERVER_PORT=str(ticket["port"]),
                             NAME=ticket["name"], TEAM="", GUID="", REQUESTED_CAR=ticket["car"], PASSWORD=ticket["password"])
        if not ini.has_section("REPLAY"):
            ini.add_section("REPLAY")  # map2lap.dll times from the green light only with ACTIVE=0 written
        for section in ("REPLAY", "BENCHMARK", "RESTART", "__PREVIEW_GENERATION"):
            if ini.has_section(section):
                ini[section]["ACTIVE"] = "0"
        precipitation = (Path(ac, "content/tracks", ticket["track"]) if ac and ticket.get("source") == "kunos"
                         and effects and conditions["kind"] in ("rain", "snow") else None)
        prepare_session(path, ini, password=ticket["password"], precipitation=precipitation)


_DAMAGE_FUEL = ("DAMAGE", "VISUALDAMAGE", "FUEL_RATE")


def _ini_bytes(ini):
    """Serialize an AC session or assists configuration. Pure."""
    stream = io.StringIO()
    ini.write(stream, space_around_delimiters=False)
    return stream.getvalue().encode()


def _music_assists(original, keys):
    """Disable the selected keys in the driver's assists configuration. Pure."""
    ini = _ini(original or b"", "assists.ini")
    if "ASSISTS" not in ini:
        ini.add_section("ASSISTS")
    ini["ASSISTS"].update(dict.fromkeys(keys, "0"))
    return _ini_bytes(ini)


def _restore_assists(path, saved, keys):
    """Restore the driver's assists after play, retaining changes another launcher made during the drive."""
    if not path.exists():
        return
    original = base64.b64decode(saved) if saved is not None else None
    current = path.read_bytes()
    if current == original:
        return
    if current == _music_assists(original, keys):
        if original is None:
            path.unlink()
        else:
            _write(path, original)
        return
    try:
        edited = _ini(current, "assists.ini")
    except Refused:
        return  # Another program replaced the file. Leave its version intact.
    previous = _ini(original or b"", "assists.ini")
    changed = False
    for key in keys:
        if edited.get("ASSISTS", key, fallback=None) == "0":
            if previous.has_option("ASSISTS", key):
                edited["ASSISTS"][key] = previous["ASSISTS"][key]
            else:
                edited.remove_option("ASSISTS", key)
            changed = True
    if changed:
        _write(path, _ini_bytes(edited))


def _stage_shuffle(folder, files):
    """Expose cached files inside the track, the only place CSP track scripts can read them."""
    folder.mkdir()
    for source in files:
        target = folder / source.name
        try:
            target.hardlink_to(source)
        except OSError:
            # A track on a different drive cannot share hard links with the AC cache.
            shutil.copyfile(source, target)


def _remove_session_files(record):
    """Remove only this session's files, including after an interrupted launch."""
    folder = Path(record["folder"])
    for name in record["files"]:
        (folder / name).unlink(missing_ok=True)
    if folder.is_dir() and not any(folder.iterdir()):
        folder.rmdir()


def _headless_block(token):
    """CSP override owned by a single automatic bench run. Pure."""
    return ("\r\n; Map2Lap bench "+token+"\r\n[HEADLESS_MODE]\r\nACTIVE=1\r\nENABLED=1\r\n").encode("ascii")


def _restore_display(path, record):
    """Remove only our CSP override, preserving any other edits during the run."""
    general = path.parent/"extension/general.ini"
    if not general.is_file():
        return
    raw = general.read_bytes()
    block = _headless_block(record["token"])
    if block in raw:
        clean = raw.replace(block, b"", 1)
        if clean or record["exists"]:
            _write(general, clean)
        else:
            general.unlink()


def prepare_session(path, ini, *, password=None, precipitation=None, disabled_assists=(), shuffle=None, live_folder=None, bench_car=None):
    """Back up race.ini and install a temporary session with its requested weather and driving assists."""
    from app import weather
    with _files:
        if pending(path):
            raise Refused("A drive is already being prepared.")
        original = path.read_bytes() if path.exists() else None
        data = _ini_bytes(ini)
        saved = dict(original=base64.b64encode(original).decode() if original is not None else None, started=time.time(),
                     digest=hashlib.sha256(data).hexdigest(), secret=hashlib.sha256(password.encode()).hexdigest() if password else None)
        if bench_car and ini.get("RACE", "__MAP2LAP_HEADLESS", fallback="") == "1":
            general = path.parent/"extension/general.ini"
            original_cfg = general.read_bytes() if general.exists() else b""
            if re.search(rb"(?im)^\s*\[HEADLESS_MODE\]", original_cfg):
                raise Refused("A separate CSP headless configuration is already active.")
            token = ini["RACE"]["__MAP2LAP_BENCH"]
            saved["headless"] = dict(token=token, exists=general.exists())
        if bench_car:
            saved["bench_car"] = bench_car
        if live_folder:
            # Only the session's own files. A user file added mid-drive keeps its parent.
            saved["live"] = dict(folder=str(live_folder), files=[
                str(p.relative_to(live_folder)) for p in live_folder.rglob("*") if p.is_file()])
        if shuffle:
            folder, files = shuffle
            if folder.exists():
                raise Refused("The track's shuffle folder is already in use.")
            saved["shuffle"] = dict(folder=str(folder), files=[source.name for source in files])
        if precipitation is not None:
            ext = precipitation / "extension"
            script = f"map2lap_lobby_{uuid.uuid4().hex}.lua"
            source = weather.SCRIPT.read_bytes()
            config = ext / "ext_config.ini"
            saved["weather"] = dict(folder=str(ext), script=script, digest=hashlib.sha256(source).hexdigest(),
                                    had_folder=ext.is_dir(), had_config=config.is_file())
        if disabled_assists:
            assists = path.with_name("assists.ini")
            before = assists.read_bytes() if assists.exists() else None
            disabled = _music_assists(before, disabled_assists)
            saved["assist_keys"] = disabled_assists
            saved["assists"] = base64.b64encode(before).decode() if before is not None else None
        _write(_backup(path), json.dumps(saved).encode())
        try:
            if shuffle:
                _stage_shuffle(*shuffle)
            if disabled_assists:
                _write(assists, disabled)
            if "weather" in saved:
                ext.mkdir(exist_ok=True)
                _write(ext / script, source)
                before = config.read_bytes() if config.exists() else b""
                _write(config, before + _weather_block(script))
            if "headless" in saved:
                general.parent.mkdir(exist_ok=True)
                _write(general, original_cfg + _headless_block(token))
            _write(path, data)
        except OSError:
            restore(path)
            raise


def restore(path):
    """Return AC to the exact previous session; preserve later edits made by another launcher."""
    with _files:
        backup = _backup(path)
        if not backup.is_file():
            return
        saved = json.loads(backup.read_bytes())
        if "headless" in saved:
            _restore_display(path, saved["headless"])
        if "assists" in saved:
            _restore_assists(path.with_name("assists.ini"), saved["assists"], saved.get("assist_keys", _DAMAGE_FUEL))
        if saved.get("weather"):
            _restore_weather(saved["weather"])
        if saved.get("shuffle"):
            _remove_session_files(saved["shuffle"])
        if saved.get("live"):
            record = saved["live"]
            folder = Path(record["folder"])
            _remove_session_files(record)
            for name in ("ai", "data", "extension", "ui", ""):
                part = folder/name
                if part.is_dir() and not any(part.iterdir()):
                    part.rmdir()
        data = path.read_bytes() if path.exists() else b""
        if hashlib.sha256(data).hexdigest() == saved["digest"]:
            if saved["original"] is None:
                path.unlink(missing_ok=True)
            else:
                _write(path, base64.b64decode(saved["original"]))
        else:
            ini = _ini(data)
            password = ini.get("REMOTE", "PASSWORD", fallback="")
            if hashlib.sha256(password.encode()).hexdigest() == saved["secret"]:
                ini["REMOTE"].update(ACTIVE="0", PASSWORD="")
                stream = io.StringIO()
                ini.write(stream, space_around_delimiters=False)
                _write(path, stream.getvalue().encode())
        if saved.get("bench_car"):
            from app import garage
            garage.remove_bench_car(saved["bench_car"])
        backup.unlink()


def watch(path):
    """Keep cleanup alive when the user closes Map2Lap during a race."""
    with _files:
        backup = _backup(path)
        if not backup.exists():
            return
        saved = json.loads(backup.read_bytes())
        if saved.get("watcher") and system.is_python(saved["watcher"]):
            return
        if time.time() >= saved["started"] + 90 and not system.running("acs.exe"):
            restore(path)
            return
        script = Path(__file__).resolve().parents[1] / "multiplayer_cleanup.py"
        helper = system._detached([sys.executable, str(script), str(path), saved["digest"]])
        saved["watcher"] = helper.pid
        _write(backup, json.dumps(saved).encode())


def cleanup(path, digest):
    """Restore this launch's session once AC exits, or if it never starts."""
    backup = _backup(path)
    for _ in range(50):
        if not backup.exists():
            return
        saved = json.loads(backup.read_bytes())
        if saved["digest"] != digest:
            return
        if saved.get("watcher") == os.getpid():
            break
        time.sleep(.1)
    else:
        return
    while not system.running("acs.exe") and time.time() < saved["started"] + 90:
        time.sleep(1)
    _watch_drive(saved.get("live"))
    if backup.exists() and json.loads(backup.read_bytes()).get("watcher") == os.getpid():
        restore(path)


def _watch_drive(live):
    """Keep reading the radio worker independently of the page until AC exits."""
    session = None
    if live:
        ext = Path(live["folder"])/"extension"
        if (ext/"live_audio.txt").exists():
            try:
                from track import songradio
                session = songradio.Session(ext)
            except Exception as error:
                print("Radio analysis unavailable", error, flush=True)
    try:
        while system.running("acs.exe"):
            if session:
                try:
                    session.poll()
                except Exception as error:
                    # Keep the last complete road during a reconnect. A failed
                    # measurement must never prevent restoring the session.
                    session.close()
                    print("Radio analysis interrupted", error, flush=True)
            time.sleep(1)
    finally:
        if session:
            session.close()
