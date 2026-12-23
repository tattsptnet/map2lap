"""Compare two final KN5 quality reports for the same saved route."""
import argparse
import json
from pathlib import Path


def metrics(report):
    """Extract route metrics and network counts from the final exported mesh."""
    stages = [stage for stage in report['stages'] if stage['source'] == 'kn5']
    if report['schema_version'] != 1 or len(stages) != 1:
        raise ValueError('expected one exported KN5 validation stage')
    stage = stages[0]
    route = stage['route']
    area = stage['area']
    network = area['network']
    if not network['tested_samples'] or network['missing_metadata_tiles']:
        raise ValueError('expected network checks and metadata for every tile')
    return {
        **route['metrics'],
        'route_surface_issues': len(route['findings']['surface_issues']),
        'steep_area_regions': len(area['findings']),
        'network_longitudinal_steps': len(network['longitudinal_steps']),
        'network_bridge_clearance_findings': len(network['bridge_separation']['findings']),
        'network_missing_surfaces': sum(network['sample_counts'].get(key, 0)
                                        for key in ('missing_surface', 'expected_level_missing')),
    }


def compare(baseline, candidate, no_increase=(), decrease=()):
    before, after = metrics(baseline), metrics(candidate)
    if before['length_m'] != after['length_m']:
        raise ValueError('expected reports for the same route length')
    unknown = (set(no_increase) | set(decrease)) - (before.keys() & after.keys())
    if unknown:
        raise ValueError('unknown metrics: ' + ', '.join(sorted(unknown)))
    violations = [key for key in no_increase if after[key] > before[key]]
    violations.extend(key for key in decrease if after[key] >= before[key])
    return {
        'baseline': baseline['track'],
        'candidate': candidate['track'],
        'candidate_quality': candidate['status'],
        'checks': {'no_increase': list(no_increase), 'decrease': list(decrease)},
        'violations': sorted(set(violations)),
        'metrics': {key: {'baseline': before[key], 'candidate': after[key]}
                    for key in sorted(before.keys() & after.keys())},
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('baseline', type=Path)
    parser.add_argument('candidate', type=Path)
    parser.add_argument('--no-increase', nargs='+', default=[], metavar='METRIC')
    parser.add_argument('--decrease', nargs='+', default=[], metavar='METRIC')
    args = parser.parse_args()
    try:
        reports = [json.loads(path.read_text(encoding='utf-8')) for path in (args.baseline, args.candidate)]
        result = compare(*reports, args.no_increase, args.decrease)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        parser.error(str(exc))
    print(json.dumps(result, indent=2, allow_nan=False))
    return int(bool(result['violations']))


if __name__ == '__main__':
    raise SystemExit(main())
