"""Measure installed Kunos racing lines and optionally the local catalogue's song Circuits."""
import argparse
import json
from pathlib import Path
import sys

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from app import musicsource, settings
from track import fastlane
import circuitstats

# One reference per venue. Keep alternative layouts from weighting a venue several times.
GP = set("""monza spa mugello imola magione ks_red_bull_ring/layout_gp ks_silverstone/gp
ks_barcelona/layout_gp ks_nurburgring/layout_gp_a ks_laguna_seca ks_brands_hatch/gp
ks_zandvoort ks_vallelunga/extended_circuit""".split())
HISTORIC = {"ks_silverstone1967", "ks_monza66"}


def references(ac):
    """Read the available closed racing layouts in the AC installation."""
    tracks = ac/"content/tracks"
    for venue in sorted({p.split("/")[0] for p in GP} | HISTORIC | {"ks_nordschleife"}):
        for path in sorted((tracks/venue).glob("**/ai/fast_lane.ai")):
            name = path.parent.parent.relative_to(tracks).as_posix()
            if name.endswith("/touristenfahrten"):  # open tourist timing
                continue
            group = ("gp" if name in GP else "historic" if venue in HISTORIC else
                     "endurance" if venue == "ks_nordschleife" else "variant")
            points, details, _ = fastlane.read_lane(path)
            yield group, name, circuitstats.profile(points["pos"], details["normal"])


def catalogue():
    """Fit the default racing line of each local song without installing it."""
    from track import songrace, songline
    for key, name, _ in sorted(musicsource._catalog()):
        _, analysis = musicsource.analysis(key, saved_only=True)
        rows = songrace.frames(analysis)
        centre, side = rows[:-1, 1:4], rows[:-1, 4:7]
        line, _ = songline._fit(np.stack((centre-side, centre, centre+side), axis=1), True)
        yield "song", name, circuitstats.profile(line, rows[:-1, 7:])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ac", type=Path, help="Assetto Corsa root (default from settings)")
    parser.add_argument("--songs", action="store_true", help="compare all local catalogue songs")
    parser.add_argument("--json", type=Path, help="save per-layout measurements including individual bends")
    args = parser.parse_args()
    groups = {}
    for group, name, row in references(args.ac or Path(settings.ac_path())):
        groups.setdefault(group, {})[name] = row
    if args.songs:
        for group, name, row in catalogue():
            groups.setdefault(group, {})[name] = row
    if not groups:
        parser.error("No reference lines found. Check --ac or add --songs.")
    keys = "km turn_deg_km climb_m min_kmh slow_pct fast_pct brakes_km passing changes bank_deg_p95".split()
    print(f'{"Group / median":<20}', *(f"{k:>9}" for k in keys))
    for group, rows in groups.items():
        values = [np.median([r[k] for r in rows.values()]) for k in keys]
        print(f"{group:12} {len(rows):7}", *(f"{v:9.2f}" for v in values))
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps(groups, indent=2, allow_nan=False)+"\n", encoding="utf-8")


if __name__ == "__main__":
    main()
