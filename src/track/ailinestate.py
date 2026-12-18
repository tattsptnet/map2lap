"""Validity of Map2Lap AI lines in installed and staged track folders."""
import hashlib
import json
import os
import re
from pathlib import Path
import shutil
import struct
import tempfile
from typing import NamedTuple

import numpy as np

from track import aicorrections, aihints, aimargins, fastlane, route_race

FILE = Path("data/map2lap_ai.json")
RECORDINGS = Path("data/map2lap_recordings")
# When line code changes, bump this and update LaneCodeVersionTest in engine/tests/test_fastlane.py.
# For comments or refactors proven to leave the generated line unchanged, update only the test's source digest.
CODE_VERSION = 21
# Song-only changes invalidate generated song lines without expiring mapped tracks and recordings.
SONG_CODE_VERSION = 2
ERRORS = (AssertionError, IndexError, KeyError, OSError, ValueError, struct.error)


class Deferred(ValueError):
    """AC started before this update could be installed."""


def reason(error):
    """User-visible reason for a failed lane. Pure."""
    if isinstance(error, KeyError):
        return f"Missing KN5 marker {error}"
    if isinstance(error, OSError):
        return f"{Path(error.filename).name}: {error.strerror}" if error.filename else str(error)
    return str(error) or "Invalid installed KN5"


def fingerprint(inputs, circuit, *, boxes=None):
    """Hash the delimited lane inputs in driving order. Pure."""
    route, markers, meshes, mapped, rings, origin, corrections = inputs
    digest = hashlib.sha256()

    def field(raw):
        digest.update(struct.pack("<Q", len(raw)))
        digest.update(raw)

    field(struct.pack("<I?", CODE_VERSION, circuit))
    if fastlane.song_deck(meshes):
        field(struct.pack("<I", SONG_CODE_VERSION))
    field(struct.pack("<d", getattr(meshes, "cell", fastlane.aicorridor.acgrid.CELL)))
    if mapped:
        field(struct.pack("<2d", fastlane.AI_ROAD_EDGE_M, fastlane.surface.PHOTO_ROAD_EDGE_M))
    field(json.dumps(corrections, sort_keys=True, separators=(",", ":"), allow_nan=False).encode())
    if corrections:
        field(np.asarray(origin, dtype="<f8").tobytes())
    field(route.astype("<f8", copy=False).tobytes())
    field(struct.pack("<I", len(markers)))
    for name, matrix in sorted(markers.items()):
        field(name.encode())
        field(struct.pack("<16f", *matrix))
    if boxes is not None:
        field(b"queried obstacles")
        field(boxes.astype("<f8").tobytes())
        meshes = _scoped_meshes(meshes, boxes, field)
    field(struct.pack("<I", len(meshes)))
    for key, (_, vertices, _, faces) in meshes.items():
        # The absolute KN5 mesh index also counts trees and decorations.
        field(key.rsplit("/", 1)[0].encode())
        field(vertices.astype("<f4").tobytes())
        field(faces.astype("<u2", copy=False).tobytes())
    for roads in (mapped, rings):
        entries = [(np.asarray(points, dtype="<f8").tobytes(), width) for points, width in roads]
        field(struct.pack("<I", len(entries)))
        # Ring membership is a union and its set iteration order varies by process.
        for coords, width in (sorted(entries) if roads is rings else entries):
            field(coords)
            field(struct.pack("<d", width))
    return digest.hexdigest()


def _scoped_meshes(meshes, boxes, field):
    """Hash nearby obstacle faces by their collision role and return the solver's other meshes."""
    floors = {}
    walls, slabs = [], []
    for key, mesh in meshes.items():
        # Free waypoint edits can use raised sidewalk meshes as a floor.
        if not key.startswith("1WALL_"):
            floors[key] = mesh
            continue
        triangles = _queried_triangles(boxes, mesh[1], mesh[3])
        if len(triangles):
            group = slabs if key.startswith("1WALL_deck_con") else walls
            group.append(triangles.astype("<f4").reshape(-1, 9))
    # A model placement can regroup the same faces into different KN5 batches.
    for group in (walls, slabs):
        if group:
            rows = np.concatenate(group).view(np.dtype("V36")).ravel()
            rows.sort()
            field(rows.tobytes())
        else:
            field(b"")
    return floors


def _queried_triangles(boxes, vertices, faces):
    """Obstacle triangles touching any previously searched rectangle in X/Z. Pure."""
    xz = vertices[:, fastlane.XZ]
    nearby = boxes[((boxes[:, :2] <= xz.max(axis=0)) & (boxes[:, 2:] >= xz.min(axis=0))).all(axis=1)]
    if not len(nearby):
        return ()
    corners = xz[faces]
    low, high = corners.min(axis=1), corners.max(axis=1)
    hit = np.zeros(len(faces), dtype=bool)
    for rect in nearby:
        hit |= fastlane._overlap(low, high, *rect)
    return vertices[faces[hit]]


def obstacle_coverage(inputs, circuit):
    """Bind the solver's actual obstacle searches to the geometry that could affect its result. Pure."""
    boxes = list(inputs[2].obstacle_boxes.values())
    if boxes:
        return {"boxes": boxes, "inputs": fingerprint(inputs, circuit, boxes=np.asarray(boxes))}


def coverage_matches(inputs, circuit, coverage):
    """Check all floor and route inputs and obstacles in the saved solver searches. Pure."""
    if not isinstance(coverage, dict) or not coverage.get("inputs"):
        return False
    try:
        boxes = np.asarray(coverage["boxes"], dtype=float)
        if boxes.ndim != 2 or boxes.shape[1] != 4 or not len(boxes) or not np.isfinite(boxes).all():
            return False
        return fingerprint(inputs, circuit, boxes=boxes) == coverage["inputs"]
    except (KeyError, TypeError, ValueError):
        return False


def _raw_record(folder):
    """Read the lane metadata independently of later geometry and recipe edits."""
    try:
        data = json.loads((folder / FILE).read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _record(folder):
    data = _raw_record(folder)
    if data.get("schema") == 2 and data.get("code") == CODE_VERSION and data.get("corrections") == aicorrections.recipe(folder):
        return data
    return {}


def _write(folder, inputs, status, **fields):
    path = folder / FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    data = dict(schema=2, code=CODE_VERSION, corrections=aicorrections.recipe(folder), inputs=inputs, status=status, **fields)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        tmp = Path(stream.name)
    try:
        tmp.write_text(json.dumps(data), encoding="utf-8")
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def checksum(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


class BuildLane(NamedTuple):
    inputs: str
    points: np.ndarray
    detail: np.ndarray
    metres: np.ndarray
    skipped: dict
    coverage: dict | None = None

    def install(self, folder, circuit):
        """Write this verified spline and its hints into a staged track with matching inputs."""
        fastlane._write_lane(folder / fastlane.FILE, self.points, self.detail)
        record_ready(folder, self.inputs, self.skipped, circuit=circuit, metres=self.metres, coverage=self.coverage)


def matching_build_lane(previous, model, circuit):
    """Return a generated spline whose verified bytes and driving inputs match the new model."""
    lane = previous_build_lane(previous)
    if lane is not None:
        try:
            if lane.inputs == input_key(model, circuit):
                return lane
        except ERRORS:
            pass
    return None


def previous_build_lane(folder):
    """Capture a verified generated spline before the builder clears the old track files."""
    try:
        record = _record(folder)
        if (record.get("status") != "ready" or not record.get("inputs") or record.get("recorded")
                or recorded_key(folder) or not isinstance(record.get("skipped"), dict)):
            return None
        raw = (folder / fastlane.FILE).read_bytes()
        if hashlib.sha256(raw).hexdigest() != record.get("lane"):
            return None
        points, detail, tail = fastlane.decode_lane(raw)
        # _write_lane must reproduce every byte, including the header and the absent search grid.
        if tail != fastlane.COUNT.pack(0) or not raw.startswith(fastlane.HEADER.pack(7, len(points), 0, 0)):
            return None
        metres = _sample_metres(record.get("metres"), len(points))
        if metres is not None:
            return BuildLane(record["inputs"], points, detail, metres, record["skipped"], record.get("coverage"))
    except (OSError, ValueError, TypeError, AttributeError):
        pass
    return None


def _sample_metres(values, count):
    """Return finite route metres for exactly count samples. Pure."""
    values = np.asarray(values, dtype=float)
    if values.shape == (count,) and np.isfinite(values).all():
        return values
    return None


def _metres(record, lane, digest):
    """Read finite recorded route metres only for the very same samples."""
    if not digest or digest != record.get("lane") or record.get("metres") is None:
        return None
    try:
        return _sample_metres(record["metres"], len(fastlane.read_lane(lane)[0]))
    except (TypeError, ValueError):
        pass
    return None


def lane_metres(folder, lane: Path) -> np.ndarray | None:
    """Recover the route correspondence bound to lane, even after its recipe has changed."""
    return _metres(_raw_record(folder), lane, checksum(lane) if lane.is_file() else None)


def _saved_margins(folder):
    """Keep usable saved entries when an older or hand-edited recipe also has a bad margin."""
    items = aimargins.recipe(folder)
    if not isinstance(items, list):
        return [], {"aiMargins": "Invalid danger zone"}
    margins, rejected, seen = [], {}, set()
    for i, item in enumerate(items):
        key = item.get("id") if isinstance(item, dict) else None
        key = key if isinstance(key, str) and key else f"Margin {i + 1}"
        error = aimargins.problem([item])
        if error or key in seen:
            rejected[key] = error or "Invalid danger zone"
        else:
            seen.add(key)
            margins.append(item)
    return margins, rejected


def _route(folder, circuit):
    """Read the directed route when its origin and horizontal path can resolve saved anchors."""
    try:
        path, origin = fastlane.read_route(folder)
    except (FileNotFoundError, ValueError):
        return None
    if (len(origin) != 2 or not np.isfinite(origin).all() or path.shape[1] != 2 or len(path) < 2
            or not np.isfinite(path).all() or not (path[1:] != path[0]).any()):
        return None
    return aicorrections.Route(path, origin, circuit)


def crosses_gap(start, end, gaps, length, circuit=True):
    """Whether a hint includes an unverified section of the selected recording. Pure."""
    if not circuit:
        return any(low <= max(start, end) and min(start, end) <= high for low, high in gaps)
    return any(low <= b and a <= high for a, b in aimargins.intervals(start % length, end % length, length)
               for low, high in gaps)


def _driven_hints(margins, route, metres, native, gaps, rejected):
    """Translate inherited marks onto a measured lap. Marks created on this lap already own its metres."""
    driven, stations = native
    def translate(value, before, after, source_length, target_length):
        if not driven.circuit:
            if not before[0] <= value <= before[-1]:
                raise ValueError("Stored only: outside the verified route section.")
            return float(np.interp(value, before, after))
        source = np.unwrap(before, period=source_length)
        target = np.unwrap(after, period=target_length)
        at = source[0] + (value-source[0]) % source_length
        return float(np.interp(at, np.r_[source,source[0]+source_length], np.r_[target,target[0]+target_length]) % target_length)
    placed = []
    for zone in margins:
        marks = dict(zone)
        old = {}
        try:
            for key in ("start", "end"):
                anchor = zone[key]
                if anchor.get("route") == driven.key:
                    continue
                if route is None or metres is None:
                    raise ValueError("Stored only: no reliable route match on this recording.")
                old[key], level = route.resolve(anchor)
                at = translate(old[key], metres, stations, route.length, driven.length)
                marks[key] = dict(anchor, route=driven.key, metre=at, level=level, origin=driven.origin,
                                  context=driven.context(at).tolist())
            if old and gaps:
                for key in ("start","end"):
                    if key not in old:
                        old[key] = translate(marks[key]["metre"], stations, metres, driven.length, route.length)
                if crosses_gap(old["start"], old["end"], gaps, route.length, route.circuit):
                    raise ValueError("Stored only: the recording diverges from this route section.")
            placed.append(marks)
        except ValueError as error:
            rejected[zone["id"]] = str(error)
    return placed


def _render(folder, lane, circuit, margins, rejected, metres, unplaced, gaps=(), *, native=None):
    """Resolve margins against the recipe's route and the selected lane's own samples."""
    placement = None
    if native:
        margins = _driven_hints(margins, _route(folder,circuit), metres, native, gaps, rejected)
        placement = native
    elif margins and metres is not None:
        route = _route(folder, circuit)
        if route is None:
            for margin in margins:
                metre = margin["start"]["metre"]
                rejected[margin["id"]] = f"Unresolved route anchor at route metre {metre:.1f}: saved route unavailable"
            margins = []
        else:
            placement = route, metres
            if gaps:
                for margin in margins:
                    try:
                        start, end = (route.resolve(margin[k])[0] for k in ("start", "end"))
                        if crosses_gap(start, end, gaps, route.length, circuit):
                            rejected[margin["id"]] = "Stored only: the recording diverges from this route section."
                    except ValueError as error:
                        rejected[margin["id"]] = str(error)
                margins = [m for m in margins if m["id"] not in rejected]
    result, profile = aihints.render_profile(lane, circuit, margins, placement, unplaced)
    return result._replace(rejected=rejected | result.rejected), profile


def _expected(folder, circuit, lane=None, metres=None, margins=None):
    """Return expected hints and their profile. An absent profile indicates an unreadable lane."""
    lane = folder / fastlane.FILE if lane is None else lane
    margins, rejected = _saved_margins(folder) if margins is None else (margins, {})
    gaps, native = [], None
    unplaced = "recalculate" if margins else None
    if not lane.is_file():
        return aihints.Hints(b"", rejected, unplaced, []), None
    if margins and metres is None:
        record = _raw_record(folder)
        digest = checksum(lane)
        metres = _metres(record, lane, digest)
        if record.get("recorded") and record.get("lane") == digest:
            unplaced = "recorded"
            gaps = record.get("gaps", [])
            digest_source = recorded_key(folder)
            if digest_source and record.get("drivenMetres") is not None:
                from track import drivenline
                raw = folder / RECORDINGS / (digest_source + ".ai")
                _, origin = fastlane.read_route(folder)
                native = drivenline.driven_route(fastlane.read_lane(raw)[0], origin, circuit)[2], np.asarray(record["drivenMetres"])
        elif record.get("status") == "ready" and record.get("lane") and record["lane"] != digest:
            unplaced = "manual"
    try:
        return _render(folder, lane, circuit, margins, rejected, metres, unplaced, gaps, native=native)
    except fastlane.NoLine:
        return aihints.Hints(b"", rejected, unplaced, []), None


def hints(folder, circuit, *, lane=None, metres=None) -> aihints.Hints:
    """Return the expected INI and margin placement for the saved recipe."""
    return _expected(folder, circuit, lane, metres)[0]


def margin_preview(folder, circuit, margins):
    """Preview draft margins on the installed lane using the same placement and merge as the INI."""
    result, profile = _expected(folder, circuit, margins=margins)
    return preview_fields(result, profile)


def preview_fields(result, profile):
    """Render shared hint locations and rejection reasons for the Editor. Pure."""
    profile = profile or aihints.Profile([], {}, {})
    locations = dict(profile.locations)
    for key, error in result.rejected.items():
        locations[key] = {**locations.get(key, {}), "error": error}
    return dict(sections=profile.sections, scalars=profile.scalars, margins=locations, unplaced=result.unplaced)


def sync_hints(folder, circuit, *, report_deferred=False) -> aihints.Hints:
    """Install hints from the saved recipe and lane, retiring editor sections for an unreadable lane."""
    result, profile = _expected(folder, circuit)
    if route_race.ac_running():
        if report_deferred:
            raise Deferred("Close Assetto Corsa before updating the AI hints.")
    else:
        aihints.install(folder, result.data if profile is not None else None)
    return result


def hints_state(folder, circuit) -> dict:
    """Check whether applying the recipe would change the installed INI."""
    expected = hints(folder, circuit)
    path = folder / aihints.FILE
    actual = path.read_bytes() if path.is_file() else b""
    return dict(state="current" if actual == aihints.compose(actual, expected.data) else "stale",
                unplaced=expected.unplaced, rejected=expected.rejected)


def _ready_data(folder, lane, skipped, circuit, metres):
    """Render from the exact correspondence written to the ready record, including its precision."""
    fields = dict(lane=checksum(lane), skipped=skipped or {})
    if metres is not None:
        metres = np.round(np.asarray(metres, dtype=float), 2)
        fields["metres"] = metres.tolist()
    margins, rejected = _saved_margins(folder)
    result, _ = _render(folder, lane, circuit, margins, rejected, metres, "recalculate")
    return fields, result.data


def record_ready(folder, inputs, skipped=None, *, circuit=False, metres=None, coverage=None):
    """Record the generated lane, its route metres and hints in the build folder."""
    fields, data = _ready_data(folder, folder / fastlane.FILE, skipped, circuit, metres)
    if not route_race.ac_running():
        aihints.install(folder, data)
    _write(folder, inputs, "ready", coverage=coverage, **fields)


def publish(folder, inputs, candidate, skipped=None, *, circuit=False, metres=None, coverage=None):
    """Install a worker's complete candidate, restoring the original bytes on metadata failure."""
    fields, data = _ready_data(folder, candidate, skipped, circuit, metres)
    publish_files(folder, inputs, candidate, dict(fields, coverage=coverage), data)


def publish_files(folder, inputs, candidate, fields, data):
    """Install the prepared spline, placement record and hint sections as one publication."""
    lane = folder / fastlane.FILE
    lane.parent.mkdir(exist_ok=True)
    hint_path = folder / aihints.FILE
    previous_hints = hint_path.read_bytes() if hint_path.is_file() else None
    backup = candidate.with_suffix(".previous")
    if lane.exists():
        shutil.copy2(lane, backup)
    if route_race.ac_running():
        raise Deferred("Close Assetto Corsa before replacing the AI line.")
    os.replace(candidate, lane)
    try:
        aihints.install(folder, data)
        _write(folder, inputs, "ready", **fields)
    except OSError:
        if backup.exists():
            os.replace(backup, lane)
        else:
            lane.unlink(missing_ok=True)
        aihints.replace(folder, previous_hints)
        raise


def clear(folder, inputs, message=None):
    (folder / fastlane.FILE).unlink(missing_ok=True)
    mark_outdated(folder, inputs, message)


def mark_outdated(folder, inputs, message=None, *, keep=None):
    """Retain the last installed bytes for display while recording their race eligibility."""
    lane = folder / fastlane.FILE
    fields = {}
    if lane.is_file():
        if keep is None:
            record = _raw_record(folder)
            keep = record.get("lane"), record.get("metres")
        digest, metres = keep
        if metres is not None and digest == checksum(lane):
            fields.update(lane=digest, metres=np.asarray(metres).tolist())
    elif not route_race.ac_running():
        aihints.install(folder, None)
    _write(folder, inputs, "failed" if message else "pending", message=message, **fields)


def status(folder, inputs):
    """Classify installed bytes against a known input fingerprint."""
    if inputs and inputs == recorded_key(folder):
        lane = folder / fastlane.FILE
        record = _raw_record(folder)
        expected = record.get("lane") if record.get("recorded") and record.get("inputs") == inputs else inputs
        if lane.is_file() and checksum(lane) == expected:
            old_export = record.get("recorded") and record.get("code") != CODE_VERSION
            raw_copy = expected == inputs and "drivenMetres" not in record and (folder / RECORDINGS / (inputs+".ai")).is_file()
            if old_export or raw_copy:
                return {"status":"pending", "inputs":inputs, "recorded":True}
            return {"status": "ready", "inputs": inputs, "lane": expected, "recorded": True}
        return {"status": "failed", "recorded": True,
                "message": "The installed recording is missing or changed. Recalculate the AI line to restore it."}
    record = _record(folder)
    if inputs == record.get("inputs") and record.get("status") == "failed" and record.get("message"):
        return {"status": "failed", "message": record["message"]}
    if inputs and inputs == record.get("inputs"):
        if record.get("status") == "ready" and record.get("lane") and (folder / fastlane.FILE).is_file():
            actual = checksum(folder / fastlane.FILE)
            return {"status": "ready" if actual == record["lane"] else "manual", "lane": actual, "inputs": inputs}
    return {"status": "pending"}


def recorded_key(folder):
    """Return the exact spline selected for AC in the installed recipe."""
    try:
        recipe = json.loads((folder / "data/map2lap.json").read_bytes()).get("edits") or {}
    except (FileNotFoundError, ValueError):
        return None
    key = recipe.get("aiLine") if isinstance(recipe, dict) else None
    return key if isinstance(key,str) and re.fullmatch("[0-9a-f]{64}",key) else None


def input_key(model, circuit):
    """Identify the selected recording or fingerprint the automatic solver's inputs."""
    if selected := recorded_key(Path(model).parent):
        return selected
    return fingerprint(fastlane.lane_inputs(Path(model), circuit, lambda line: None), circuit)


def inspect(model, circuit):
    """Compare the saved reference with the current model and installed line."""
    return status(Path(model).parent, input_key(model, circuit))


def carry(source, model, circuit):
    """Stage the installed preview and classify it against the finished Save inputs."""
    model, source = Path(model), Path(source)
    target = model.parent / fastlane.FILE
    if (source / fastlane.FILE).is_file():
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source / fastlane.FILE, target)
    rebound = None
    try:
        record = _record(source)
        inputs = None
        if record.get("coverage") and record.get("status") == "ready" and not recorded_key(model.parent):
            inputs = fastlane.lane_inputs(model, circuit, lambda _: None)
            key = fingerprint(inputs, circuit)
        else:
            key = input_key(model, circuit)
        state = status(source, key)
        if inputs is not None and state["status"] == "pending":
            # A hand-replaced spline may travel outside the automatic solver's checked corridor.
            previous = status(source, record["inputs"])
            if previous["status"] == "ready" and coverage_matches(inputs, circuit, record["coverage"]):
                state = previous
                rebound = {**record, "inputs": key}
    except ERRORS as error:
        key = None
        state = {"status": "failed", "message": reason(error)}
    if state["status"] in ("manual", "ready"):
        (model.parent / FILE).parent.mkdir(parents=True, exist_ok=True)
        if rebound is not None:
            (model.parent / FILE).write_text(json.dumps(rebound), encoding="utf-8")
        else:
            shutil.copy2(source / FILE, model.parent / FILE)
    else:
        record = _raw_record(source)
        mark_outdated(model.parent, key, state.get("message"), keep=(record.get("lane"), record.get("metres")))
    # Begin with the installed INI, including its absence, so a deferred Save
    # carries exactly the bytes AC last saw even when the staging folder came from an older source.
    old = source / aihints.FILE
    aihints.replace(model.parent, old.read_bytes() if old.is_file() else None)
    sync_hints(model.parent, circuit)
    return {**state, "inputs": key}
