"""One offline quality report for a generated route OR area, before/after export.

Reports are advisory until the remaining ambiguous levels and source-map
coverage differences can be distinguished reliably. Exit status 1 flags
review or incomplete coverage; a clean report is not a driving guarantee.
"""
import argparse
import contextlib
import json
import math
from pathlib import Path
import sys

import numpy as np

from validate_area import scan_network, scan_objects
from validate_track import validation_report


def quality_status(statuses):
    if 'review' in statuses:
        return 'review'
    if not statuses or any(s != 'no_findings' for s in statuses):
        return 'partial'
    return 'no_findings'


def run_stage(measure, root, track, anchor, kn5=None, network=True):
    measure.HERE = str(root)
    source = 'kn5' if kn5 is not None else 'obj'
    if source == 'obj' and not measure.tile_files(track):
        raise FileNotFoundError('no retained OBJ tiles')
    objects = measure._objects(track, (-math.inf, -math.inf, math.inf, math.inf), kn5_path=kn5)
    area = scan_objects(objects)
    statuses = [area['status']]
    if network:
        area['network'] = scan_network(measure, root, track, kn5)
        statuses.append(area['network']['status'])
        area['checks']['missing_surface'] = bool(area['network']['tested_samples'])
        area['checks']['network_longitudinal_steps'] = bool(area['network']['longitudinal_pairs'])
        area['checks']['network_profile_audit'] = bool(area['network']['profile_audit']['checks'])
        area['checks']['network_road_material'] = bool(area['network']['profile_audit']['material_checked'])
        area['checks']['network_collision_intrusion'] = bool(area['network']['profile_audit']['clearance']['checked_road_m'])
        area['checks']['junction_approaches'] = bool(area['network']['profile_audit']['junctions']['checked_samples'])
        area['checks']['kerb_over_road'] = bool(area['network']['profile_audit']['kerbs']['checked_top_faces'])
        area['checks']['lateral_terrain'] = bool(area['network']['profile_audit']['lateral_terrain']['checked_sections'])
        area['checks']['bridge_top_separation'] = bool(area['network']['bridge_separation']['checked_overlapping_samples'])
    result = {'source': source, 'area': area}
    route = np.asarray(anchor.get('route'), float)
    if route.ndim == 2 and route.shape[0] >= 2 and route.shape[1] == 2 and np.isfinite(route).all():
        measured = measure.measure(track, kn5_path=kn5, route=route * [1, -1])
        result['route'] = validation_report(track, measured)
        statuses.append(result['route']['status'])
    elif anchor.get('kind') != 'area' and not anchor.get('area'):
        statuses.append('partial')
    result['status'] = quality_status(statuses)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('track')
    parser.add_argument('--build-root', type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument('--kn5', type=Path, help='explicit exported KN5 file')
    parser.add_argument('--both', action='store_true', help='check retained OBJ as well as KN5')
    parser.add_argument('--skip-network', action='store_true', help='quick mesh scan only, without mapped lane coverage')
    args = parser.parse_args()
    if Path(args.track).name != args.track or args.track in ('', '.', '..'):
        parser.error('track must be a folder name')
    if args.both and args.kn5 is None:
        parser.error('--both requires --kn5')
    root = args.build_root.resolve()
    if args.kn5 is not None and (not args.kn5.is_file() or args.kn5.suffix.lower() != '.kn5'):
        parser.error('explicit KN5 file is missing or not a KN5')
    try:
        import measure
        anchor = json.loads((root/'out'/'tracks'/args.track/'tiles'/'anchor.json').read_text(encoding='utf-8'))
        with contextlib.redirect_stdout(sys.stderr):
            stages = ([run_stage(measure, root, args.track, anchor, network=not args.skip_network)]
                      if args.kn5 is None or args.both else [])
            if args.kn5 is not None:
                stages.append(run_stage(measure, root, args.track, anchor, args.kn5.resolve(), not args.skip_network))
        report = {'schema_version': 1, 'track': args.track, 'status': quality_status([s['status'] for s in stages]),
                  'stages': stages, 'network_enabled': not args.skip_network}
        print(json.dumps(report, indent=2, allow_nan=False))
        return int(report['status'] != 'no_findings')
    except (OSError, ValueError) as exc:
        parser.error(str(exc))


if __name__ == '__main__':
    sys.exit(main())
