"""Offline, route-independent scan of exported drivable road geometry.

Detect extreme slopes of collision faces, without joining surfaces across
levels. Reports are review candidates, never permission to flatten terrain.
Works on retained OBJ tiles or an explicitly supplied KN5. No game required.
"""
import argparse
import hashlib
import json
import math
from pathlib import Path
import sys
from zipfile import ZipFile

import numpy as np
from profile_audit import profile_audit, road_material_present
from network_clearance import scan_ribbons
from junction_audit import audit_junctions
from kerb_audit import audit_kerbs


def road_kind(name):
    if name.startswith('1ROAD_ground_') or (name.startswith('1ROAD') and '_ground_' in name):
        return 'ground'
    if name.startswith('1ROAD_deck'):
        return 'deck'
    if name.startswith('1ROAD_stitch_'):
        return 'stitch'
    if name.startswith('1WALL_deck_con'):
        return 'tunnel_floor'
    return None


def steep_faces(triangles, *, grade_limit=.60, min_rise=.30, min_run=.25, min_area=.10):
    """Return (indices, grades) for upward, nondegenerate collision faces.

    Grade is the steepest direction in the XZ plane, not a difference
    between nearby, possibly grade-separated surfaces. Small mesh details
    below min_rise are deliberately not classed as a major discontinuity.
    """
    t = np.asarray(triangles, dtype=float).reshape(-1, 3, 3)
    n = np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0])
    horizontal = np.hypot(n[:, 0], n[:, 2])
    up = n[:, 1] > 1e-8
    grade = np.divide(horizontal, n[:, 1], out=np.zeros(len(t)), where=up)
    rise = np.ptp(t[:, :, 1], axis=1)
    # Vertical cut walls, slab side faces and numerical slivers have almost
    # no horizontal footprint. They are not drivable ramps. The run along
    # the steepest direction is rise/grade, not the longest triangle edge.
    run = np.divide(rise, grade, out=np.zeros(len(t)), where=grade > 0)
    keep = (up & (grade > grade_limit) & (rise >= min_rise)
            & (run >= min_run) & (n[:, 1] >= 2 * min_area))
    return np.flatnonzero(keep), grade[keep]


def scan_objects(objects, *, grade_limit=.60, min_rise=.30, group_m=5.):
    """Stream meshes and group extreme faces in spatial bins, retaining level.

    Unlike a single route profile, scans every road collision mesh in the
    inputs. Adjacent bins may belong to one physical defect. Missing faces
    cannot be inferred just from the remaining triangles; coverage is explicit.
    """
    counts = {}
    groups = {}
    for name, vertices, faces in objects:
        kind = road_kind(name)
        if kind is None:
            continue
        t = np.asarray(vertices)[np.asarray(faces, dtype=np.int64)]
        idx, grades = steep_faces(t, grade_limit=grade_limit, min_rise=min_rise)
        row = counts.setdefault(kind, {'meshes': 0, 'triangles': 0, 'steep_triangles': 0})
        row['meshes'] += 1
        row['triangles'] += len(t)
        row['steep_triangles'] += len(idx)
        for tri, grade in zip(t[idx], grades):
            x, y, z = (float(v) for v in tri.mean(axis=0))
            key = (kind, math.floor(x / group_m), math.floor(z / group_m), math.floor(y / group_m))
            item = groups.setdefault(key, {'kind': kind, 'x': x, 'y': y, 'z': z, 'object': name,
                                           'triangles': 0, 'max_grade': 0., 'max_rise_m': 0.})
            item['triangles'] += 1
            item['max_rise_m'] = max(item['max_rise_m'], float(np.ptp(tri[:, 1])))
            if grade > item['max_grade']:
                item.update(x=x, y=y, z=z, object=name, max_grade=float(grade))
    findings = sorted(groups.values(), key=lambda row: (-row['max_grade'], row['x'], row['z']))
    for row in findings:
        for k in ('x', 'y', 'z', 'max_grade', 'max_rise_m'):
            row[k] = round(row[k], 3)
    return {'status': 'review' if findings else ('no_findings' if counts else 'no_coverage'),
            'coverage': counts, 'findings': findings,
            'checks': {'steep_collision_faces': True, 'missing_surface': False,
                       'bridge_clearance': False, 'obstructions': False},
            'thresholds': {'grade': grade_limit, 'rise_m': min_rise, 'group_m': group_m,
                           'min_projected_run_m': .25, 'min_projected_area_m2': .10}}


def network_samples(feature, tile, step=1.):
    """Mapped carriageway samples owned by one tile; AC x/z coordinates.

    Include the centre and two interior lane points. Level ranges belonging
    to ambiguous multipart geometry cannot be safely assigned, so explicitly
    mark them unknown instead of treating a bridge as a ground road.
    """
    spec = feature.get('spec') or {}
    ranges = feature.get('level_ranges') or []
    tags = feature.get('tags') or {}
    # Entirely elevated/underground road features have no ground-road Spec
    # in the editor archive. Check their mapped centre even when a reliable
    # lane width is unavailable. Never invent a width for the two side lanes.
    centre_only = (not spec and bool(ranges) and tags.get('subtype') == 'road' and
                   tags.get('class') in ('motorway','trunk','primary','secondary','tertiary','residential',
                                         'unclassified','living_street','service','track','unknown'))
    if not centre_only and spec.get('kind') not in ('paved', 'cobble', 'dirt', 'gravel'):
        return []
    width = float(spec.get('width') or 0.)
    if not centre_only and (not math.isfinite(width) or width <= 0.):
        return []
    bounds = (tile[0]*256, -(tile[1]+1)*256, (tile[0]+1)*256, -tile[1]*256)
    geometry = feature.get('geometry') or []
    out = []
    for line in geometry:
        p = np.asarray(line, float)
        if p.ndim != 2 or p.shape[1] != 2 or len(p) < 2 or not np.isfinite(p).all():
            continue
        s = np.r_[0., np.cumsum(np.linalg.norm(np.diff(p, axis=0), axis=1))]
        if s[-1] <= 0.:
            continue
        # Same map line is present in neighbouring tile archives. A stable
        # geometry key joins the sample sequences across tile boundaries
        # without conflating separate parts or roads sharing an ID.
        line_key = hashlib.sha256(np.ascontiguousarray(p, dtype='<f8').tobytes()).hexdigest()[:20]
        sample = np.unique(np.r_[np.arange(0., s[-1], step), s[-1]])
        centre = np.c_[np.interp(sample, s, p[:, 0]), np.interp(sample, s, p[:, 1])]
        own = ((centre[:, 0] >= bounds[0]) & (centre[:, 0] < bounds[2])
               & (centre[:, 1] > bounds[1]) & (centre[:, 1] <= bounds[3]))
        for i in np.flatnonzero(own):
            at = sample[i]
            before, after = max(0., at-step), min(s[-1], at+step)
            tangent = np.array([np.interp(after, s, p[:, k])-np.interp(before, s, p[:, k]) for k in (0, 1)])
            norm = np.linalg.norm(tangent)
            if norm < 1e-8:
                continue
            normal = np.array([-tangent[1], tangent[0]]) / norm
            kind = 'ground'
            if len(geometry) > 1 and ranges:
                kind = 'unknown'
            else:
                for a, b, level in ranges:
                    if a <= at/s[-1] <= b:
                        kind = level
            lanes = [(1, 0.)] if centre_only else [(0,-width/4.), (1,0.), (2,width/4.), (3,-width*.48), (4,width*.48)]
            for lane, offset in lanes:
                x, z = centre[i] + offset*normal
                out.append((str(feature.get('id', '')), kind, lane, float(at), float(x), float(z), line_key))
    return out


def sample_status(names, level):
    """Distinguish no collision geometry from uncertain level matching.

    A mapped tunnel may actually have an open cut; an Auto-Stitch face has
    no level encoded in its name. Those are coverage, not proof of clearance.
    """
    if not len(names):
        return 'missing_surface'
    if level == 'unknown':
        return 'unknown_level'
    if any(str(n).startswith('1ROAD_stitch_') for n in names):
        return 'unknown_level'
    if level == 'bridge':
        return 'present' if any(str(n).startswith('1ROAD_deck') for n in names) else 'expected_level_missing'
    if level == 'tunnel':
        return 'present' if any(str(n).startswith('1WALL_deck_con') for n in names) else 'unknown_level'
    return 'present' if any('_ground_' in str(n) for n in names) else 'expected_level_missing'


def sample_tile(x, z):
    """Owner of an AC coordinate, matching network_samples' half-open bounds."""
    return math.floor(x/256.), math.floor(-z/256.)


def matching_height(heights, names, level):
    """Only a uniquely identified surface of the expected mapped level.

    Coincident triangles may give duplicated hits. Stacked or conflicting
    hits at a tile seam cannot be resolved by selecting the highest/lower
    surface indiscriminately, so they remain unknown for this check.
    """
    if sample_status(names, level) != 'present':
        return None
    if level == 'ground':
        accept = lambda name: '_ground_' in name
    elif level == 'bridge':
        accept = lambda name: name.startswith('1ROAD_deck')
    elif level == 'tunnel':
        accept = lambda name: name.startswith('1WALL_deck_con')
    else:
        return None
    vals = [float(h) for h, n in zip(heights, names) if accept(str(n)) and math.isfinite(h)]
    return float(np.mean(vals)) if vals and max(vals)-min(vals) <= .05 else None


def reconcile_portals(profiles, alternatives, *, grade=.20):
    """Resolve a one-sample discrepancy at a mapped bridge/tunnel endpoint.

    A mesh can start a metre before the fraction in the feature metadata.
    Only reassign a station if the alternate level is uniquely present and
    continuous with BOTH neighbours, with a matching mapped level on one side.
    Preserve the original height and assignment in the audit report.
    """
    adjustments = []
    for key, samples in profiles.items():
        rows = sorted(samples.items())
        for (_, a), (station_key, b), (_, c) in zip(rows, rows[1:], rows[2:]):
            s, level, x, z, h = b
            if a[4] is None or h is None or c[4] is None or a[1] == c[1]:
                continue
            if not (.1 <= s-a[0] <= 1.01 and .1 <= c[0]-s <= 1.01):
                continue
            if level not in (a[1], c[1]):
                continue
            other = c[1] if a[1] == level else a[1]
            if {level, other} not in ({'ground', 'bridge'}, {'ground', 'tunnel'}):
                continue
            alt = alternatives.get((key, station_key), {}).get(other)
            if alt is None or abs(h-alt) < .30:
                continue
            run0 = math.hypot(x-a[2], z-a[3]); run1 = math.hypot(c[2]-x, c[3]-z)
            if min(run0, run1) < .1:
                continue
            if abs(alt-a[4]) > grade*run0 or abs(c[4]-alt) > grade*run1:
                continue
            if abs(h-a[4]) <= grade*run0 and abs(c[4]-h) <= grade*run1:
                continue
            samples[station_key] = (s, other, x, z, alt)
            adjustments.append({'feature': key[0], 'lane': key[2], 'station_m': round(s, 3),
                                'mapped_level': level, 'mesh_level': other,
                                'mapped_height_m': round(h, 3), 'mesh_height_m': round(alt, 3)})
    return adjustments


def longitudinal_steps(profiles, *, step_limit=.60):
    """Join adjacent sampled heights across tiles, within one road level.

    Compare only known consecutive stations of the same line and lane.
    Never bridge a missing or ambiguous sample. A discontinuity at a change
    of map level is reported separately for review, not assumed to be a hole.
    """
    findings = []
    compared = 0
    for (fid, line_key, lane), samples in profiles.items():
        row = sorted(samples.values(), key=lambda r: r[0])
        for (s0, l0, x0, z0, h0), (s1, l1, x1, z1, h1) in zip(row[:-1], row[1:]):
            ds = s1-s0
            if h0 is None or h1 is None or not .1 <= ds <= 1.01:
                continue
            # Use actual XY run; a tight bend on an outer lane should not
            # artificially amplify the step via centreline station spacing.
            run = math.hypot(x1-x0, z1-z0)
            if run < .1:
                continue
            compared += 1
            dh = abs(h1-h0)
            if dh >= .30 and dh/run > step_limit:
                findings.append({'feature': fid, 'kind': 'longitudinal_step' if l0 == l1 else 'level_transition_step',
                                 'level': l0 if l0 == l1 else l0+'->'+l1, 'lane': lane,
                                 'x': round((x0+x1)/2, 3), 'z': round((z0+z1)/2, 3),
                                 'from_m': round(s0, 3), 'to_m': round(s1, 3), 'rise_m': round(dh, 3)})
    return compared, findings


def bridge_separation(profiles, alternatives, *, target_m=4.):
    """Audit the upper bound on headroom of mapped lower-road samples.

    The bridge's driving surface is above its actual underside. A separation
    smaller than target cannot possibly offer target headroom; a larger
    separation is not proof of clearance. Exclude samples reconciled onto
    the bridge itself and audit only known ground/tunnel floor heights.
    """
    checked, groups = 0, {}
    for key, samples in profiles.items():
        for station_key, (station, level, x, z, h) in samples.items():
            if level not in ('ground', 'tunnel') or h is None:
                continue
            deck = alternatives.get((key, station_key), {}).get('bridge')
            if deck is None or deck <= h + .05:
                continue
            checked += 1
            gap = deck - h
            if gap >= target_m:
                continue
            group_key = (key[0], key[1], math.floor(station/5.))
            row = groups.setdefault(group_key, {'feature': key[0], 'kind': 'low_deck_separation',
                                     'samples': 0, 'min_top_separation_m': math.inf})
            row['samples'] += 1
            if gap < row['min_top_separation_m']:
                row.update(min_top_separation_m=gap, x=round(x,3), z=round(z,3), station_m=round(station,3))
    findings = list(groups.values())
    for row in findings:
        row['min_top_separation_m'] = round(row['min_top_separation_m'], 3)
    return {'checked_overlapping_samples': checked, 'target_m': target_m, 'findings': findings,
            'status': 'review' if findings else 'partial', 'actual_underside_measured': False}


def level_gap_findings(profiles, lower_hits, *, max_span=15., max_grade=.20, min_drop=.40):
    """A missing ground carriageway with a distinct lower surface in its place.

    Compare only the same mapped road/line/lane, bracketed by reliable ground
    on both sides. Never promote the lower surface to the expected level or
    invent a height where the expected grade cannot be constrained.
    """
    results = []
    wanted = {key for key, station in lower_hits}
    for key in sorted(wanted):
        rows = sorted(profiles[key].items())
        i = 0
        while i < len(rows):
            if rows[i][1][1] != 'ground' or rows[i][1][4] is not None:
                i += 1
                continue
            begin = i
            while i < len(rows) and rows[i][1][1] == 'ground' and rows[i][1][4] is None:
                i += 1
            if begin == 0 or i == len(rows):
                continue
            left, right = rows[begin-1][1], rows[i][1]
            if left[1] != 'ground' or right[1] != 'ground' or left[4] is None or right[4] is None:
                continue
            span = right[0] - left[0]
            sequence = [r[1][0] for r in rows[begin-1:i+1]]
            if not 0 < span <= max_span or max(np.diff(sequence)) > 1.5 or abs(right[4]-left[4])/span > max_grade:
                continue
            drops = []
            for station, row in rows[begin:i]:
                expected = left[4] + (right[4]-left[4])*(row[0]-left[0])/span
                alt = lower_hits.get((key, station))
                if alt is not None and expected-alt >= min_drop:
                    drops.append((expected-alt, row, alt))
            if not drops:
                continue
            drop, row, alt = max(drops, key=lambda val:val[0])
            results.append({'feature':key[0], 'line':key[1], 'lane':key[2], 'kind':'ground_over_lower_surface_missing',
                'x':round(row[2],3), 'z':round(row[3],3), 'station_m':round(row[0],3),
                'bracket_span_m':round(span,3), 'missing_samples':i-begin, 'lower_hits':len(drops),
                'max_drop_m':round(drop,3), 'lower_height_m':round(alt,3),
                'expected_height_estimate_m':round(alt+drop,3), 'status':'review_clearance_not_repair'})
    return results


def scan_network(measure, root, track, kn5_path=None):
    """Use retained map feature lines as independent expected road coverage."""
    parts = root / 'out' / 'tracks' / track / 'obj' / 'parts'
    counts = {}
    tiles = 0
    groups = {}
    profiles = {}
    alternatives = {}
    lower_hits = {}
    centre_only_samples = 0
    material_groups = {}
    material_checked = 0
    dirt_material_unverified = 0
    clearance_findings = []
    clearance_checked = 0.
    junction_summary = {"junctions":0, "checked_samples":0, "missing_samples":0, "uncertain_samples":0, "findings":[]}
    from v81_lateral_audit import audit_lateral
    lateral_summary = {"checked_sections":0, "uncertain_sections":0, "findings":[]}
    kerb_summary = {"checked_top_faces":0, "painted_samples":0, "findings":[]}
    paths = sorted(parts.glob('t_*.editor.zip'))
    metadata_keys = {tuple(map(int, p.name.split('.')[0][2:].split('_'))) for p in paths}
    anchor_path = parts.parent.parent / 'tiles' / 'anchor.json'
    anchor = json.loads(anchor_path.read_text(encoding='utf-8')) if anchor_path.is_file() else {}
    expected_keys = {tuple(key) for key in anchor.get('tiles', [])}
    tile_keys = expected_keys or metadata_keys
    for path in paths:
        with ZipFile(path) as archive:
            data = json.loads(archive.read('tile.json'))
        tile = data['tile']
        query = []
        specs = {}
        for f in data.get('features', []):
            if f.get('layer') != 'roads':
                continue
            sampled = network_samples(f, tile)
            specs[str(f.get("id", ""))] = (f.get("spec") or {}).get("kind")
            if not f.get('spec'):
                centre_only_samples += sum(sample_tile(*row[4:6]) in tile_keys for row in sampled)
            query.extend(sampled)
        # A lane may extend beyond the built footprint. Do not call the
        # deliberate outer map boundary a hole in a generated road.
        owned = [row for row in query if sample_tile(*row[4:6]) in tile_keys]
        counts['outside_build'] = counts.get('outside_build', 0) + len(query)-len(owned)
        query = owned
        tiles += 1
        if not query:
            continue
        q = np.array([row[4:6] for row in query], float)
        low, high = q.min(0)-15., q.max(0)+15.
        obstacles = []
        (tri, _deck, names), paint, _ = measure._track_parts(track, (*low, *high), obstacles=obstacles, kn5_path=kn5_path)
        tile_profiles = {}
        hits = measure._heights(tri, names, q[:, 0], q[:, 1]) if len(tri) else [((), ())]*len(q)
        for row, (heights, labels) in zip(query, hits):
            fid, level, lane, station, x, z, line_key = row
            status = sample_status(labels, level)
            h = matching_height(heights, labels, level)
            if status == 'present' and h is None:
                status = 'ambiguous_height'
            counts[status] = counts.get(status, 0)+1
            sample = (station, level, x, z, h)
            if level == 'ground':
                material = road_material_present(heights, labels, specs.get(fid), h)
                if material is not None:
                    material_checked += 1
                elif h is not None and specs.get(fid) == "dirt":
                    dirt_material_unverified += 1
                if material is False:
                    gkey = (fid, line_key, math.floor(station/5.))
                    item = material_groups.setdefault(gkey, {'feature':fid,'kind':'road_material_missing',
                        'level':level,'x':round(x,3),'z':round(z,3),'station_m':round(station,3),'samples':0})
                    item['samples'] += 1
            key = (fid, line_key, lane)
            profiles.setdefault(key, {})[round(station, 6)] = sample
            tile_profiles.setdefault(key, {})[round(station, 6)] = sample
            if h is None and level == 'ground' and status == 'expected_level_missing':
                # Only a single unambiguous alternative height is diagnostic.
                vals = [matching_height(heights, labels, k) for k in ('bridge', 'tunnel')]
                vals = [v for v in vals if v is not None]
                if len(vals) == 1:
                    lower_hits[(key, round(station, 6))] = vals[0]
            if h is not None and level in ('ground', 'bridge', 'tunnel'):
                alt = {k: matching_height(heights, labels, k) for k in ('ground', 'bridge', 'tunnel') if k != level}
                if any(value is not None for value in alt.values()):
                    alternatives[(key, round(station, 6))] = alt
            if status not in ('missing_surface', 'expected_level_missing'):
                continue
            key = (fid, status, level, math.floor(station/5.))
            group = groups.setdefault(key, {'feature': fid, 'kind': status, 'level': level,
                                            'x': round(x, 3), 'z': round(z, 3), 'samples': 0})
            group['samples'] += 1
        clearance = scan_ribbons(tile_profiles, obstacles)
        clearance_findings.extend(clearance['findings'])
        clearance_checked += clearance['checked_road_m']
        junction = audit_junctions(data.get('features', []),tile,tri,names,measure._heights,matching_height)
        kerbs = audit_kerbs(obstacles,tri,names,paint,measure._heights,profiles=tile_profiles,tile=tile)
        lateral = audit_lateral(data.get('features', []),tile_profiles,tri,names,measure._heights,matching_height,
                                lambda x,z: sample_tile(x,z) in tile_keys)
        for total, result in ((junction_summary,junction),(kerb_summary,kerbs),(lateral_summary,lateral)):
            for k,v in result.items():
                if k=='findings': total[k].extend(v)
                else: total[k]+=v
    tested = sum(v for k, v in counts.items() if k != 'outside_build')
    adjustments = reconcile_portals(profiles, alternatives)
    pairs, steps = longitudinal_steps(profiles)
    separation = bridge_separation(profiles, alternatives)
    quality = profile_audit(profiles)
    quality["level_gap_findings"] = level_gap_findings(profiles, lower_hits)
    quality["material_checked"] = material_checked
    quality["dirt_material_unverified"] = dirt_material_unverified
    quality["material_findings"] = list(material_groups.values())
    quality["clearance"] = {"checked_road_m": round(clearance_checked,3), "findings": clearance_findings}
    quality["junctions"] = junction_summary
    quality["kerbs"] = kerb_summary
    quality["lateral_terrain"] = lateral_summary
    missing_metadata = sorted(expected_keys - metadata_keys)
    return {'tiles_with_metadata': tiles, 'sample_counts': counts, 'tested_samples': tested,
            'expected_tiles': len(expected_keys) if expected_keys else None,
            'missing_metadata_tiles': [list(key) for key in missing_metadata],
            'longitudinal_pairs': pairs, 'longitudinal_steps': steps, 'profile_audit': quality,
            'portal_level_adjustments': adjustments, 'bridge_separation': separation, 'centre_only_samples': centre_only_samples, 'findings': list(groups.values()),
            'status': 'review' if groups or steps or separation['findings'] or quality['findings'] or material_groups or clearance_findings or junction_summary['findings'] or kerb_summary['findings'] or lateral_summary['findings'] else ('partial' if dirt_material_unverified or missing_metadata or not expected_keys or centre_only_samples or counts.get('unknown_level') or counts.get('ambiguous_height') else
                                               'no_findings' if tested else 'no_coverage')}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('track')
    parser.add_argument('--build-root', type=Path, required=True)
    parser.add_argument('--kn5', type=Path)
    parser.add_argument('--network', action='store_true', help='also sample mapped road centres and lanes for missing surfaces')
    args = parser.parse_args()
    if Path(args.track).name != args.track or args.track in ('', '.', '..'):
        parser.error('track must be a folder name')
    import measure
    measure.HERE = str(args.build_root.resolve())
    if args.kn5 is None and not measure.tile_files(args.track):
        parser.error('no retained OBJ tiles')
    if args.kn5 is not None and not args.kn5.is_file():
        parser.error('KN5 does not exist')
    objects = measure._objects(args.track, (-math.inf, -math.inf, math.inf, math.inf), kn5_path=args.kn5)
    result = scan_objects(objects)
    if args.network:
        network = scan_network(measure, args.build_root.resolve(), args.track, args.kn5)
        result['network'] = network
        result['checks']['missing_surface'] = bool(network['tested_samples'])
        result['checks']['network_longitudinal_steps'] = bool(network['longitudinal_pairs'])
        result['checks']['network_profile_audit'] = bool(network['profile_audit']['checks'])
        result['checks']['network_road_material'] = bool(network['profile_audit']['material_checked'])
        result['checks']['network_collision_intrusion'] = bool(network['profile_audit']['clearance']['checked_road_m'])
        result['checks']['junction_approaches'] = bool(network['profile_audit']['junctions']['checked_samples'])
        result['checks']['kerb_over_road'] = bool(network['profile_audit']['kerbs']['checked_top_faces'])
        result['checks']['lateral_terrain'] = bool(network['profile_audit']['lateral_terrain']['checked_sections'])
        result['checks']['bridge_top_separation'] = bool(network['bridge_separation']['checked_overlapping_samples'])
        if network['status'] == 'review':
            result['status'] = 'review'
        elif network['status'] != 'no_findings' and result['status'] == 'no_findings':
            result['status'] = 'partial'
    result.update(schema_version=1, track=args.track, source='kn5' if args.kn5 else 'obj')
    print(json.dumps(result, indent=2, allow_nan=False))
    return 0 if result['status'] == 'no_findings' else 1


if __name__ == '__main__':
    sys.exit(main())
