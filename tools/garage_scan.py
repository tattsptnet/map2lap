"""Compare the Garage's geometry-only and label-assisted groupings on local AC cars."""
import argparse
from collections import Counter
import json
from pathlib import Path
import struct
import sys

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from app import garage, racecarassets, settings


def _batches(data):
    """Split a showroom response into the manifest and interleaved buffers. Pure."""
    start = struct.unpack_from("<I", data)[0] + 4
    return json.loads(data[4:start]), memoryview(data)[start:]


def _wheel_errors(batches, buffers):
    """Side-view distance in mm from unlabelled tyre centres to AC wheel pivots. Pure."""
    pivots, tyres, offset = {}, [], 0
    for batch in batches:
        wheel = batch.get("wheel")
        if wheel:
            pivots[wheel["corner"]] = np.array(wheel["pivot"])
        vertices = np.frombuffer(buffers, "<f4", batch["vertices"] * 8, offset).reshape(-1, 8)
        offset += vertices.nbytes
        indices = np.frombuffer(buffers, "<u4", batch["indices"], offset)
        offset += indices.nbytes
        start = 0
        for n, role, _ in batch["pieces"]:
            if role == "tyres":
                points = vertices[indices[start:start+n], :3]
                tyres.append((points.max(0)+points.min(0))/2)
            start += n
    # Match the closest hub in 3D without assuming a corner name. Camber and
    # tyre dish affect the axial coordinate, so compare only the side projection.
    errors = {}
    for centre in tyres:
        if not pivots:
            break
        corner = min(pivots, key=lambda k: np.linalg.norm(centre - pivots[k]))
        distance = np.linalg.norm((centre - pivots.pop(corner))[1:])
        errors[corner] = round(float(distance)*1000, 4)
    return errors


def _ranges(batches):
    """Index counts for each connected piece in each draw. Pure."""
    result = []
    for batch in batches:
        sizes = [n for n, _, _ in batch["pieces"]]
        if sum(sizes) != batch["indices"] or any(n <= 0 or n % 3 for n in sizes):
            raise ValueError("Invalid triangle partition")
        result.append(sizes)
    return result


def scan(root):
    """Check one car folder in both modes and return counts without saving model data."""
    path = garage._main(root)
    plain, buffers = _batches(racecarassets.geometry(path, showroom=True, hints=False))
    assisted, check = _batches(racecarassets.geometry(path, showroom=True))
    if _ranges(plain) != _ranges(assisted) or buffers != check:
        raise ValueError("Hints changed geometry or piece boundaries")
    shapes = Counter(role for b in plain for _, role, source in b["pieces"] if source == "shape")
    groups = Counter(role for b in assisted for _, role, _ in b["pieces"])
    return dict(triangles=sum(b["indices"] for b in plain)//3, pieces=sum(groups.values()),
                shape=shapes, assisted=groups, wheel_error_mm=_wheel_errors(plain, buffers))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("models", nargs="*", help="car IDs, default all installed cars with skins")
    parser.add_argument("--ac", type=Path, help="override the configured AC installation")
    parser.add_argument("--json", type=Path, help="save per-car counts, wheel offsets and errors")
    args = parser.parse_args()
    cars = (args.ac or Path(settings.ac_path())) / "content/cars"
    models = args.models or sorted(p.name for p in cars.iterdir() if (p / "skins").is_dir())
    if not models:
        parser.error("No installed cars found")
    results, errors = {}, {}
    for model in models:
        try:
            results[model] = scan(racecarassets._child(cars, model))
        except Exception as exc:
            errors[model] = str(exc)
            print(f"{model} failed ({exc})", file=sys.stderr)
    print(f"{len(results)}/{len(models)} cars with identical geometry and piece boundaries")
    for field in ("triangles", "pieces"):
        print(f"{sum(row[field] for row in results.values()):,} {field}")
    offsets = [err for row in results.values() for err in row["wheel_error_mm"].values()]
    if offsets:
        print(f"{len(offsets)} wheel centres compared in side view, worst offset {max(offsets):.3f} mm")
    print("Cars with candidates per assembly (shape alone / with label hints)")
    for role in sorted({k for row in results.values() for k in row["assisted"]}):
        counts = [sum(role in row[key] for row in results.values()) for key in ("shape", "assisted")]
        print(f"  {role:16} {counts[0]:3}/{counts[1]:3}")
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps(dict(cars=results, errors=errors), indent=2)+"\n", encoding="utf-8")
    return int(bool(errors))


if __name__ == "__main__":
    sys.exit(main())
