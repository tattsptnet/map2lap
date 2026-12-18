"""Offline music catalogue and audio analysis for Assetto Corsa music stages."""
import functools
import hashlib
import io
import json
from pathlib import Path
import shutil
import tempfile

import numpy as np

from . import songnotes
from .paths import ROOT

DEMO = Path(ROOT, "assets/music/synth_demo.ogg")
IMPORTS = Path(ROOT, "library/music")
CATALOG = Path(ROOT, "out/godosurf/songs")
BUNDLED = Path(ROOT, "assets/music/songs")
MAX_UPLOAD_BYTES = 64 * 1024 * 1024
FORMATS = {".wav", ".ogg", ".mp3", ".flac"}
# What songnotes.measure returns, as a catalogue song's own analysis names it.
NOTES = {"window_dt", "duration", "energy", "band_energy", "bpm", "beat_confidence", "beat_times", "source_onsets", "sections"}


def _catalog():
    """Keep existing catalogue IDs when a local song also ships with Map2Lap."""
    seen = set()
    for folder in (CATALOG, BUNDLED):
        for path in folder.glob("*/track.json"):
            title = path.parent.name
            if title.startswith(".deleting-") or title in seen:
                continue
            seen.add(title)
            key = hashlib.sha256(title.encode()).hexdigest()
            yield "catalog-" + key, title, path


@functools.lru_cache(maxsize=512)
def _measured(path, changed):
    """The saved analysis' duration in seconds and BPM. changed: the file's time, so a new analysis is read again."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        track = data.get("track", data)
        return {key: track[key] for key in ("duration", "bpm") if isinstance(track.get(key), (int, float))}
    except (OSError, ValueError, AttributeError):
        return {}


def _entry(key, title, path):
    """A listed song with what its saved analysis measured."""
    return {"id": key, "title": title, **_measured(path, path.stat().st_mtime_ns)}


def songs():
    """List available local songs without decoding any audio: the demo has no saved analysis to show."""
    entries = [{"id": "demo", "title": "Synth Demo"}] if DEMO.is_file() else []
    entries.extend(_entry(*song) for song in _catalog())
    for path in IMPORTS.glob("upload-*/track.json"):
        title = (path.parent / "title").read_text(encoding="utf-8")
        entries.append(_entry(path.parent.name, title, path))
    return sorted(entries, key=lambda row: (row["title"].casefold(), row["id"]))


def _tempo(envelope, dt):
    """Estimate BPM from repeated rises in energy at dance or driving tempos. Pure."""
    rises = np.maximum(0, np.diff(envelope))
    # Search 70–180 BPM. A stationary sound or very short recording has no measurable tempo.
    slow = round(60 / (70 * dt))
    fast = round(60 / (180 * dt))
    if len(rises) <= slow * 2 or not rises.any():
        return 120.0
    scores = [np.dot(rises[:-lag], rises[lag:]) for lag in range(fast, slow + 1)]
    return round(60 / (dt * (fast + int(np.argmax(scores)))), 2) if max(scores) else 120.0


def _analyse(raw):
    """Decode audio bytes and measure an energy envelope for road phrases. Pure."""
    import soundfile as sf

    try:
        with sf.SoundFile(io.BytesIO(raw)) as audio:
            # A bounded stage keeps KN5 generation and AC memory use predictable.
            if not (1 <= audio.channels <= 8 and 1000 <= audio.samplerate <= 192000
                    and 1 <= audio.frames / audio.samplerate <= 15 * 60):
                raise ValueError("Choose a song between 1 second and 15 minutes (up to 8 channels and 192 kHz).")
            window = max(1, round(0.05 * audio.samplerate))
            dt = window / audio.samplerate
            levels = []
            for block in audio.blocks(blocksize=window * 16, dtype="float32", always_2d=True):
                power = np.mean(np.square(block, dtype=np.float64), axis=1)
                complete = len(power) // window * window
                levels.extend(np.sqrt(power[:complete].reshape(-1, window).mean(axis=1)))
                if complete < len(power):
                    levels.append(np.sqrt(power[complete:].mean()))
            duration = audio.frames / audio.samplerate
    except (sf.LibsndfileError, RuntimeError) as error:
        raise ValueError("Could not read the audio file.") from error
    levels = np.asarray(levels)
    if not len(levels) or not np.isfinite(levels).all():
        raise ValueError("The audio recording has no usable samples.")
    reference = max(1e-6, float(np.percentile(levels, 95)))
    energy = np.clip(levels / reference, 0, 1)
    return {"duration": duration, "window_dt": dt, "bpm": _tempo(energy, dt),
            "energy": energy.round(4).tolist()}


def upload(filename, raw):
    """Import audio and its analysis together. Identical audio keeps its original title."""
    name = Path(filename.replace("\\", "/")).name
    title = Path(name).stem.strip()
    if not title or not title.isprintable() or len(title) > 160 or Path(name).suffix.lower() not in FORMATS:
        raise ValueError("Choose an MP3, OGG, WAV or FLAC audio file with a song title.")
    if not 0 < len(raw) <= MAX_UPLOAD_BYTES:
        raise ValueError("Choose an audio file of up to 64 MiB.")
    key = "upload-" + hashlib.sha256(raw).hexdigest()
    dest = IMPORTS / key
    if not dest.exists():
        track = _analyse(raw)
        IMPORTS.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix=".import-", dir=IMPORTS) as tmp:
            folder = Path(tmp, "song")
            folder.mkdir()
            (folder / "title").write_text(title, encoding="utf-8")
            (folder / ("audio" + Path(name).suffix.lower())).write_bytes(raw)
            (folder / "track.json").write_text(json.dumps(track), encoding="utf-8")
            _measured_once(_recording(folder))
            try:
                folder.rename(dest)
            except OSError:
                if not dest.is_dir():
                    raise
    return _entry(key, (dest / "title").read_text(encoding="utf-8"), dest / "track.json")


def _stored(song_id):
    """What holds a listed song: its folder, or the demo's audio file. None for an unknown song."""
    if song_id == "demo":
        return DEMO if DEMO.is_file() else None
    for path in IMPORTS.glob("upload-*/track.json"):
        if path.parent.name == song_id:
            return path.parent
    return next((path.parent for key, _, path in _catalog() if key == song_id), None)


def removable(song_id):
    """Whether remove can delete this song's recording."""
    return _stored(song_id) is not None


def remove(song_id):
    """Delete a song's recording with its analysis. False for an unknown song or while a program holds it open."""
    stored = _stored(song_id)
    if stored is None:
        return False
    if stored.is_file():
        try:
            stored.unlink()
        except OSError:
            return False
        return True
    # The renamed folder is no longer listed, even if a locked file stays behind.
    gone = stored.with_name(".deleting-" + stored.name)
    shutil.rmtree(gone, ignore_errors=True)
    try:
        stored.rename(gone)
    except OSError:
        return False
    shutil.rmtree(gone, ignore_errors=True)
    return True


def _recording(folder):
    """The audio file an import was made from, None when it is gone."""
    return next((p for p in folder.glob("audio.*") if p.suffix in FORMATS), None)


def _measured_once(recording):
    """The notes of a recording. The first call saves them beside the file, later ones read them there."""
    path = recording.with_name(songnotes.FILE)
    try:
        saved = json.loads(path.read_text(encoding="utf-8"))
        if saved.pop("version") == songnotes.VERSION:
            return saved
    except (OSError, ValueError, KeyError, AttributeError, TypeError):
        pass
    found = songnotes.measure(recording)
    try:
        path.write_text(json.dumps({"version": songnotes.VERSION, **found}), encoding="utf-8")
    except OSError:
        pass        # (measured again at the next build)
    return found


def _with_notes(track, recording, measure=_measured_once, saved=None):
    """track with the notes of its analysis, else those of its recording, or as it is when that cannot be decoded."""
    if "source_onsets" in track:
        return {**track, "notes": {key: value for key, value in track.items() if key in NOTES}}
    if saved is not None:
        # A preview must not re-analyse a recording or replace the notes used for an older build.
        try:
            notes = json.loads(saved.read_text(encoding="utf-8"))
            return {**track, "notes": notes} if isinstance(notes, dict) else track
        except (ValueError, OSError):
            return track
    if recording is not None and recording.is_file():
        try:
            return {**track, "notes": measure(recording)}
        except (RuntimeError, OSError):      # (soundfile's errors are RuntimeErrors)
            pass
    return track


def analysis(song_id, *, saved_only=False):
    """Read the selected song's title and timing data from its catalogue entry, with its notes.

    saved_only reads the existing measurement without decoding audio or updating the notes."""
    if song_id == "demo" and DEMO.is_file():
        if saved_only:
            raise ValueError("The demo has no saved analysis.")
        return "Synth Demo", _with_notes(_analyse(DEMO.read_bytes()), DEMO, songnotes.measure)
    for key, title, path in _catalog():
        if key == song_id:
            data = json.loads(path.read_text(encoding="utf-8"))
            if data.get("format") != "godosurf-track/2":
                raise ValueError("Unsupported music track format.")
            track = data["track"]
            ride = data.get("ride", {})
            if sections := ride.get("sections"):
                track["sections"] = sections
                if profile := ride.get("lane_profile"):
                    # Catalogue levels count lane pairs. Keep their musical boundaries
                    # when selecting the wide sections of the racing road.
                    narrow = {"normal": 2, "mixed": 2, "wide": 3}.get(data.get("lane_layout"), 1)
                    level = profile["initial_max_lane"]
                    changes = {t["boundary_d"]: t["to_max_lane"] for t in profile["transitions"]}
                    for section in sections:
                        level = changes.get(section["start_d"], level)
                        section["wide_lanes"] = level > narrow
            return title, _with_notes(track, path.with_name("playback.ogg"), saved=path.with_name(songnotes.FILE) if saved_only else None)
    for path in IMPORTS.glob("upload-*/track.json"):
        if path.parent.name == song_id:
            track = json.loads(path.read_text(encoding="utf-8"))
            notes = path.with_name(songnotes.FILE) if saved_only else None
            return (path.parent / "title").read_text(encoding="utf-8"), _with_notes(track, _recording(path.parent), saved=notes)
    raise ValueError("Song not found.")


def playback(song_id):
    """Resolve the selected recording to a local Ogg Vorbis file for AC's FMOD player."""
    if song_id == "demo" and DEMO.is_file():
        return DEMO
    for key, _, track in _catalog():
        if key == song_id:
            audio = track.with_name("playback.ogg")
            if audio.is_file():
                return audio
            raise ValueError("The downloaded song is missing its audio file.")
    for track in IMPORTS.glob("upload-*/track.json"):
        if track.parent.name == song_id:
            source = _recording(track.parent)
            if source:
                return _vorbis(source)
            raise ValueError("The imported song is missing its audio file.")
    raise ValueError("Song not found.")


def _vorbis(source):
    """Cache FMOD-compatible audio next to the immutable import, preserving existing Vorbis recordings."""
    import soundfile as sf

    cached = source.with_name("playback.ogg")
    if cached.is_file():
        return cached
    with sf.SoundFile(source) as audio:
        if audio.subtype == "VORBIS":
            return source
        with tempfile.TemporaryDirectory(dir=source.parent) as temp:
            encoded = Path(temp, cached.name)
            with sf.SoundFile(encoded, "w", samplerate=audio.samplerate, channels=audio.channels,
                              format="OGG", subtype="VORBIS") as output:
                for block in audio.blocks(blocksize=32768, dtype="float32", always_2d=True):
                    output.write(block)
            encoded.replace(cached)
    return cached
