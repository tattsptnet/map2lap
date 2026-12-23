"""Validate a previously generated route using its retained OBJ parts or an explicit KN5; no AC required."""
import argparse
import contextlib
import json
import math
from pathlib import Path
import sys

import numpy as np

# At the tool's 1 m longitudinal sampling interval, a 0.6 m abrupt
# change is already a 60% grade. Flag for review, not as proof of a fault:
# extremely steep mapped roads and level-selection errors can also trigger it.
STEP_M = .6


def _spans(mask, stations, kind, magnitude=None, pairs=False):
    """Consecutive flagged samples (or pairs) as route ranges. Pure."""
    idx = np.flatnonzero(mask)
    out = []
    for group in np.split(idx, np.flatnonzero(np.diff(idx) > 1) + 1):
        if not len(group):
            continue
        item = {"kind": kind, "from_m": float(stations[group[0]]),
                "to_m": float(stations[group[-1] + int(pairs)])}
        if magnitude is not None:
            item["max_step_m"] = round(float(np.max(magnitude[group])), 3)
        out.append(item)
    return out


def surface_issues(stations, centre, lanes, on, known_width):
    """Suspicious missing surfaces and height changes on the route's known carriageway. Pure."""
    stations, centre, lanes = (np.asarray(a, float) for a in (stations, centre, lanes))
    on, known_width = np.asarray(on, bool), np.asarray(known_width, bool)
    finite = np.isfinite(centre)
    present = np.isfinite(lanes)
    # A missing centre is a distinct finding; do not report the same station again per lane.
    missing_lane = (on & ~present).any(axis=0) & known_width & finite
    changes = np.abs(np.diff(centre))
    centre_step = (changes > STEP_M) & finite[:-1] & finite[1:]
    across = np.abs(np.diff(lanes, axis=1))
    valid = (on[:, :-1] & on[:, 1:] & present[:, :-1] & present[:, 1:]
             & known_width[:-1] & known_width[1:] & finite[:-1] & finite[1:])
    lane_change = np.max(np.where(valid, across, 0.), axis=0, initial=0.)
    return (_spans(~finite, stations, "missing_centre")
            + _spans(missing_lane, stations, "missing_lane")
            + _spans(centre_step, stations, "centre_step", changes, pairs=True)
            + _spans((lane_change > STEP_M) & ~centre_step, stations, "lane_step", lane_change, pairs=True))


def _json_value(value):
    """Convert NumPy scalars and arrays; record non-finite quantities as null. Pure."""
    if isinstance(value, np.ndarray):
        return _json_value(value.tolist())
    if isinstance(value, np.generic):
        return _json_value(value.item())
    if isinstance(value, dict):
        return {key: _json_value(v) for key, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_value(v) for v in value]
    if isinstance(value, float) and not math.isfinite(value):
        return None
    return value


def validation_report(track, result):
    """Machine-readable findings from measure.measure; clean never means proven driveable. Pure."""
    metrics = {k: v for k, v in result.items() if not k.startswith("_")}
    details = {k: result.get("_" + k, []) for k in
               ("surface_issues", "worst", "lane_roughness", "edges", "warp", "trans", "obstructions", "over_deck", "off_road")}
    review = (any(metrics.get(k, 0) > 0 for k in
                  ("over_05g_m", "lanes_over_05g_m", "edges_m", "warp_m", "over_deck_spots", "off_road_m",
                   "road_obstructions", "clearance_partial_m", "clearance_missing_m"))
              or bool(details["surface_issues"]) or bool(details["obstructions"]) or bool(details["lane_roughness"]))
    return _json_value({"schema_version": 1, "track": track, "status": "review" if review else "no_findings",
                        "metrics": metrics, "findings": details,
                        "clearance_coverage": result.get("_clearance_coverage", {})})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("track", help="generated track folder name under out/tracks")
    parser.add_argument("--build-root", type=Path, help="Map2Lap root containing out/tracks (default: this checkout)")
    parser.add_argument("--kn5", type=Path, help="finished KN5 matching the retained route; no AC installation lookup")
    parser.add_argument("--from", dest="start", type=float)
    parser.add_argument("--to", dest="end", type=float)
    args = parser.parse_args()
    if any(v is not None and (not math.isfinite(v) or v < 0) for v in (args.start, args.end)):
        parser.error("route bounds must be finite and non-negative")
    if args.end is not None and args.end <= (args.start or 0):
        parser.error("--to must be greater than --from")
    if Path(args.track).name != args.track or args.track in ("", ".", ".."):
        parser.error("track must be a folder name")
    import measure
    root = args.build_root or Path(measure.HERE)
    base = root / "out" / "tracks" / args.track
    anchor = base / "tiles" / "anchor.json"
    try:
        # Never let measure fall back to the installed AC route when validating an OBJ build.
        route = np.asarray(json.loads(anchor.read_text(encoding="utf-8")).get("route"), float)
        if route.ndim != 2 or route.shape[0] < 2 or route.shape[1] != 2 or not np.isfinite(route).all():
            raise ValueError("anchor has no valid route")
        if args.kn5 is not None:
            if not args.kn5.is_file() or args.kn5.suffix.lower() != ".kn5":
                raise ValueError("explicit KN5 file is missing or has the wrong extension")
        elif not any((base / "obj" / "parts").glob("t_*.obj")):
            raise ValueError("retained OBJ tiles are missing")
        measure.HERE = str(root.resolve())
        with contextlib.redirect_stdout(sys.stderr):
            result = measure.measure(args.track, args.start, args.end,
                                     kn5_path=str(args.kn5.resolve()) if args.kn5 else None,
                                     route=route * [1, -1])
        report = validation_report(args.track, result)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    report["source"] = "kn5" if args.kn5 else "obj"
    report["roughness_reference_speed_kmh"] = 100
    report["requested_from_m"] = args.start
    report["requested_to_m"] = args.end
    print(json.dumps(report, indent=2, allow_nan=False))
    return int(report["status"] == "review")


if __name__ == "__main__":
    sys.exit(main())
