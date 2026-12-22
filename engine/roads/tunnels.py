"""TunnelProfiles: floors, portals and their approaches, holes in the terrain, tunnel meshes."""
import hashlib
import json
import math
import os
import tempfile
import threading

import numpy as np

import mapcells
import mapgeom
import roadmesh

from .style import BUILT, EDGE_DECAL, GUTTER, ROADS_IN_GROUND, SIDEWALK, SIMPLIFY_Z_M, log, look_of, terrain_surface
from .specs import DUAL_ANGLE_DEG, DUAL_MIN_MEDIAN_M, road_specs
from .levels import PORTAL_EXTEND_MAX_M, TWIN_FRONT_STEP_M, gallery_parts, ground_parts, tunnel_parts, tunnel_specs
from .tiles import _along, _chunk, split
from .walks import clip_polyline, densify, extras, simplify
from .groundedges import road_edge_faces
from .rows import attach_rows, continuations, end_leg, road_strip_faces
from .decks import (CONCRETE_WALL_CLASSES, DECK_CURVE_K, SECTION_MIN_M, STACK_STEP_M, TUNNEL_COVER,
                    TUNNEL_ROAD_CLEAR_M, TUNNEL_ROAD_MIN_SIN,
                    UNDER_DECK, _EndJoin, cover_roads, portal_cover)
from .bridges import BridgeProfiles, DECK_STEP
from .sharedtube import strip_samples, tile_rows, twin_tunnels
from .deckmesh import _deck_look, _deck_tilt


TUNNEL_WET_SHARE = 0.25 # a tunnel part with more of its points under water is left out (TunnelProfiles.wet)
TUNNEL_WET_COVER_M = 60.0   # m: water this far over the chain's lower portal is no underwater tunnel's (_mark_drowned)
TUNNEL_WET_RUN_M = 20.0 # ... and a tunnel chain passing under water this far away from its ends (_mark_drowned)
TUNNEL_OPEN_COVER = 4.0 # m: a 'tunnel' whose ground nowhere rises this far over the straight line between its portals
                        # is an underpass in the open (under a bridge the map does not draw as a deck over it): a road
                        # on the ground, no tube, portals or holes (Central Park's 86th Street Transverse under its
                        # park bridges got portal frames standing in the open). Between it
                        # and TUNNEL_COVER: a low arch (a park's stone bridge over a sunken road, Central Park's West
                        # Drive over the 86th Street Transverse: 3.4 m clearance under ~1.5 m of arch and soil):
                        # straight between its portals, its tube as high as the ground over it allows (TUNNEL_SOIL_M
                        # under it, at least TUNNEL_LOW_H), of stone (roadmesh.tunnel)
PORTAL_LOOK_M = 12.0    # m inside a portal where the ground over it is read for its face's height ...
PORTAL_GROUND_M = 0.5   # ... which reaches this far over that ground ...
PORTAL_UP_MIN = 1.0     # ... and at least this far over the vault
FULL_MIN_M = 60.0       # a covered section reaching TUNNEL_COVER is a full tunnel (a rock tube) if it is this long or
FULL_DEEP_M = 16.0      # has this much ground over it somewhere; shorter and shallower, an underpass under an embankment:
                        # a low arch, the ground built up over it (a 31 m underpass under the E6 in Norway with 8.6 m of
                        # embankment over it stood as a bare 6.8 m concrete tube on the ground beside the road)
TUNNEL_SOIL_M = 1.0     # m of arch and soil kept over a low tunnel's vault
ARCH_SIZE_SKIP_M = 5.0  # m at a low arch's mouths left out when its height is sized from the cover over it
ROAD_CAP_JOIN_M = 20.0  # a road with an end this near a low arch's mouth joins it (its own road going on), not one over it
ROAD_CAP_GAP_M = 0.5    # m a low arch's stone top stops short of a carriageway over its mouth ...
ROAD_CAP_OVER_M = 1.0   # ... and its portal face reaches at most this far over that road
TUNNEL_LOW_H = 3.6      # m: the lowest tube (floor to vault)
MAJOR_LOW_H = 5.0       # m: ... on a major road (CONCRETE_WALL_CLASSES: road tunnels clear ~4.5 m, a truck ~4 m)
SERVICE_LOW_H = 2.8     # passenger-car service passage only; not a public-road clearance standard
SERVICE_MAX_DROP = 1.5  # m, only where a short unsurveyed crossing can retain its original portal pins
SERVICE_MAX_GRADE = .22 # bound a short service ramp; don't steepen an already steeper surveyed/terrain approach


def seed_crossing_cover(xy, s, kinds, cover, lines, halves, *, min_cover=TUNNEL_OPEN_COVER,
                        padding=TUNNEL_ROAD_CLEAR_M):
    """Keep the upper road continuous above a short, mapped tunnel crossing.

    The DEM-based section classifier can discard a real, short covered run
    as noise. A transverse ground road crossing the interior of a mapped
    tunnel, with sufficient inferred vertical separation, is independent
    evidence of a covered section. Retain the floor, and protect the full
    width of the crossing; never join or flatten the two road profiles.
    A crossing at a portal, shallow/unknown cover, or non-crossing parallel
    road is not evidence to infer a new roof. Pure.
    """
    xy, s, cover = np.asarray(xy, float), np.asarray(s, float), np.asarray(cover, float)
    result = np.array(kinds, np.int64, copy=True)
    if len(xy) < 2 or not (result == 0).any():
        return result
    a, d = xy[:-1], np.diff(xy, axis=0)
    ld = np.maximum(np.linalg.norm(d, axis=1), 1e-9)
    for line, hw in zip(lines, halves):
        line = np.asarray(line, float)[:, :2]
        # Skip unrelated ground roads before iterating their segments.
        if (line.max(0) < xy.min(0)).any() or (line.min(0) > xy.max(0)).any():
            continue
        for b, c in zip(line[:-1], line[1:]):
            r = c - b
            lr = np.linalg.norm(r)
            if lr < 1e-9:
                continue
            den = d[:, 0]*r[1] - d[:, 1]*r[0]
            ok = np.abs(den) > 1e-12
            safe = np.where(ok, den, 1.)
            q = b - a
            t = (q[:, 0]*r[1] - q[:, 1]*r[0]) / safe
            u = (q[:, 0]*d[:, 1] - q[:, 1]*d[:, 0]) / safe
            sine = np.abs(den) / (ld * lr)
            for i in np.flatnonzero(ok & (t >= 0) & (t <= 1) & (u >= 0) & (u <= 1)
                                    & (sine >= TUNNEL_ROAD_MIN_SIN)):
                sc = s[i] + t[i]*(s[i+1]-s[i])
                reach = float(hw)/sine[i] + padding
                if sc-reach <= s[0] or sc+reach >= s[-1]:
                    continue
                if not np.interp(sc, s, cover) >= min_cover:
                    continue
                # Include the bracketing samples even for a coarse profile.
                lo = max(0, np.searchsorted(s, sc-reach, side='right')-1)
                hi = min(len(s), np.searchsorted(s, sc+reach, side='left')+1)
                row = result[lo:hi]
                row[row == 0] = 1
    return result


def shallow_service_cover(xy, s, g, floor, kinds, lines, halves):
    """Fit a small passenger-car vault below a confirmed short service crossing.

    Preserve both portal pins and the upper road. Only a modest, smoothly
    tapered downward adjustment of the unobserved lower floor is allowed.
    Reject a fit that exceeds the depth/grade bounds rather than punching a
    hole in an upper road or silently inventing a steep ramp.
    """
    s, g, floor = map(lambda a: np.asarray(a, float), (s,g,floor))
    if len(s)<3 or s[-1]-s[0]>80. or not np.isfinite([s,g,floor]).all() or np.any(np.diff(s)<=0) or np.any(kinds):
        return floor, kinds
    cover = g-floor
    # Actual carriageway constraint, independent of the portal margin.
    core = seed_crossing_cover(xy,s,kinds,cover,lines,halves,min_cover=2.5,padding=0.) != 0
    candidate = seed_crossing_cover(xy,s,kinds,cover,lines,halves,min_cover=2.5,padding=3.)
    if not core.any() or not candidate.any() or core[0] or core[-1]:
        return floor, kinds
    need = np.where(core, np.maximum(0., SERVICE_LOW_H+.65-cover), 0.)
    if np.max(need)>SERVICE_MAX_DROP:
        return floor, kinds
    # A cosine plateau over the stations that actually need extra clearance.
    # Both original endpoints and the offset tangent there remain unchanged.
    used = np.flatnonzero(need>1e-6)
    changed = floor.copy()
    if len(used):
        a,b = s[used[0]],s[used[-1]]
        if a<=s[0] or b>=s[-1]:
            return floor,kinds
        left = .5*(1.-np.cos(np.pi*np.clip((s-s[0])/(a-s[0]),0.,1.)))
        right = .5*(1.-np.cos(np.pi*np.clip((s[-1]-s)/(s[-1]-b),0.,1.)))
        changed -= np.max(need)*np.minimum(left,right)
        old_grade = abs(np.diff(floor)/np.diff(s))
        new_grade = abs(np.diff(changed)/np.diff(s))
        if np.any(new_grade>np.maximum(SERVICE_MAX_GRADE,old_grade)+1e-6):
            return floor,kinds
    if np.any((g-changed)[core]<SERVICE_LOW_H+.65-1e-6):
        return floor,kinds
    return changed,candidate


def inferred_portal_trim(ups):
    """No decorative stone cap or DEM-derived tall parapet for inferred cover.

    Keep the ordinary structural portal minimum. Does not change the vault
    or the elevations of either road. Explicit zero depths suppress caps.
    """
    return (0., 0.), [roadmesh.LOW_PORTAL_UP for _ in ups]


def tunnel_sections(s, g, open_cover=None, full_cover=None, min_m=SECTION_MIN_M, profile=None):
    """A tunnel's road level and its sections from the ground over it (g at arc lengths s): (floor, kinds). floor: the
    supplied road profile, or the lower convex hull of (s, g) when the profile is unknown; kinds per
    sample: 0 open road, 1 a low arch, 2 a full tunnel (a run with TUNNEL_OPEN_COVER over the floor, full where it
    reaches TUNNEL_COVER; runs and gaps shorter than min_m merged away). One long 'tunnel' in the map can be a sunken
    road with arches and a rock tunnel along it (Central Park's 79th Street Transverse, 683 m: one tube).
    The Rust kernel (fast). Pure."""
    s = np.ascontiguousarray(s, np.float64)
    g = np.ascontiguousarray(g, np.float64)
    oc = TUNNEL_OPEN_COVER if open_cover is None else open_cover
    fc = TUNNEL_COVER if full_cover is None else full_cover
    step = float(np.median(np.diff(s))) if len(s) > 1 else 1.0
    min_n = max(1, int(math.ceil(min_m / max(step, 1e-6))))
    import fast
    fast.require(127, "tunnel floor and cover")
    f, k = fast._ef.tunnel_sections(s, g, float(oc), float(fc), int(min_n), profile)
    return _shallow_full_low(s, g, np.asarray(f), np.asarray(k))


# An avalanche gallery (osmtags.GALLERY_FLAG) is a roof against the slope on pillars, open toward the valley: a road in
# the open at the tunnel's floor (straight under the roof: the lower hull, the scan never saw the road there), graded and
# painted as an open section, with the gallery drawn over it (roadmesh.tunnel's galleries): GALLERY_KIND along all of
# the map's gallery. The elevation data cannot tell its roof from the rock it leans on: the cover over the floor
# (tunnel_sections) put the Grossglockner road's Freiwand gallery's roof from route metre 575 or 296 or nowhere as the
# floor's height moved by a few metres. As a tube it stood in the open, a low arch's grass cap across the lanes, its
# terrain holes and portal faces in the slope. (Where the map's way runs on past the real roof, so does the drawn one.)
GALLERY_KIND = 3
GALLERY_ON_M = 1.0      # m from a gallery's line a tunnel sample counts as on it (the same line, resampled)


def gallery_kinds(xy, kinds, lines, kind=GALLERY_KIND):
    """kinds (tunnel_sections') with the samples of xy (k, 2) within GALLERY_ON_M of a gallery's line (lines: [(m, 2)] in
    the same frame) set to kind (UNDER_DECK kept). Pure."""
    kinds = np.array(kinds, np.int64)
    on = _near_lines(xy, lines, GALLERY_ON_M)
    kinds[on & (kinds != UNDER_DECK)] = kind
    return kinds


def _near_lines(xy, lines, tol):
    """Which points of xy (k, 2) lie within tol m of one of the polylines lines ([(m, 2)]). Pure."""
    xy = np.asarray(xy, np.float64)[:, :2]
    on = np.zeros(len(xy), bool)
    for ln in lines:
        on |= _line_gap(xy, ln)[0] <= tol
    return on


def _line_gap(xy, ln):
    """(distance (k,), segment index (k,), fraction along it (k,)) of each point of xy (k, 2) to the polyline ln (m, 2)'s
    nearest point; inf without a segment. Pure."""
    xy = np.asarray(xy, np.float64)[:, :2]
    ln = np.asarray(ln, np.float64)[:, :2]
    if len(ln) < 2:
        return np.full(len(xy), np.inf), np.zeros(len(xy), np.int64), np.zeros(len(xy))
    a, d = ln[:-1], ln[1:] - ln[:-1]
    t = np.clip(((xy[:, None, :] - a[None]) * d[None]).sum(-1) / np.maximum((d * d).sum(-1), 1e-12)[None], 0.0, 1.0)
    gap = np.hypot(*(xy[:, None, :] - (a[None] + t[..., None] * d[None])).transpose(2, 0, 1))
    k = gap.argmin(axis=1)
    r = np.arange(len(xy))
    return gap[r, k], k, t[r, k]


# A tunnel's floor is the lower hull of the ground along it and along the road going on out of each portal, as far as
# that road's profile smoothing reaches (approach_reach: grading.profile_sigma's three sigma); the approach's road lies
# at most at that hull (grading.Grader._portal_lows). Hulled over the tunnel alone, its portal stood on whatever the
# elevation data had at that one point and the road climbed to it: the Freiwand gallery's way began on a 6 m step of the
# cliff in the data, its approach 30 % up to it and 11 % on (a crest the cars took off from). Where the approach's
# ground lies on the hull (a valley road into a mountain) nothing changes: the Lilienberg tunnel's approaches by under
# 10 cm. (A road that really crosses a crest just before a portal would be cut down to the hull there.)
APPROACH_JOIN_M = 2.0   # m between a portal and the end of the ground road going on from it (the map's shared node)
APPROACH_ON_M = 1.0     # m from an approach's line a road sample takes its hull's height (the same line, resampled)
APPROACH_TURN = 0.0     # cosine: an approach leaves its portal less than 90 degrees off the tunnel's direction
# cosine: a road is held at an approach's hull only where it runs along it, under 45 degrees off (the approach's own road,
# resampled: a few degrees). A road crossing it is another road at its own height: the road over an underpass crosses
# the stretch its tube was carried on under it (_clear_portals), and its point there held at the floor would dip it metres
# down to the tube's floor. (A
# road meeting an approach at under 45 degrees, a slip road merging, is held over its last metres as the approach is.)
APPROACH_ALONG_COS = math.cos(math.radians(45.0))


def approach_reach(spec):
    """m of a tunnel's approaches for road spec: its profile smoothing's reach (grading.profile_sigma)."""
    import grading
    return 3.0 * grading.profile_sigma(spec) + grading.PROFILE_STEP


def approach_lines(feats, frame, owners=False, urban=None, widths=None):
    """The ground roads' lines [(m, 2)] of feats in the frame (ground_parts of the roads road_specs builds)."""
    out = []
    rs = road_specs(feats)
    for i in range(len(feats)):
        if rs[i] is None:
            continue
        for ring in ground_parts(feats, i, urban, widths):
            e, n = mapgeom.enu_xy(feats, frame, ring)
            line = np.stack([e, n], axis=1)
            out.append((str(feats.ids[i]), line) if owners else line)
    return out


def portal_approaches(xy, lines, reach):
    """(before, after) of a tunnel part's line xy (k, 2): the ground road going on out of its start / its end, from the
    portal outward reach m along the one of lines ([(m, 2)] in the same frame) with an end within APPROACH_JOIN_M of the
    portal that leaves it most nearly straight on ((m, 2), its first point at the portal); None where none does
    (portal_roads). Pure."""
    return portal_roads(xy, lines, reach)[0]


# A tube can run on past the end of the ground road going on from it: _clear_portals carries an underpass's end on until
# its portal face clears the road it passes under, and the road's way still starts at the map's end, inside the tube.
# Looked for only at the portal, that road was no approach: the Weblinger Gürtel's underpass (Graz) was carried on 8 m,
# its road's profile not held at the floor's hull began on the elevation's edge of the road overhead, 20 cm over the
# road under it, and held that for 40 m (a hump onto the floor at the portal). Such a road is the approach from where its
# line passes the portal, and it lies on the floor over the stretch inside (portal_lows).
def portal_roads(xy, lines, reach, selected=None):
    """((before, after), (m before, m after)) of a tunnel part's line xy (k, 2): portal_approaches, and the m of the tube
    each approach's road runs inside it before its portal (0.0 where it ends at the portal). A road with no end at the
    portal but one on the tube's line within PORTAL_EXTEND_MAX_M of it, its line passing the portal, is the approach from
    there. Pure."""
    xy = np.asarray(xy, np.float64)[:, :2]
    out, inside = [], []
    for end in (0, 1):
        line = xy if end == 0 else xy[::-1]
        p = line[0]
        d = p - _along(line, 5.0)               # (out of the tunnel)
        d = d / max(float(np.hypot(*d)), 1e-9)
        best, bc, m, index = None, APPROACH_TURN, 0.0, None
        for i, ln in enumerate(lines):
            ln = np.asarray(ln, np.float64)[:, :2]
            if len(ln) < 2:
                continue
            for o in (ln, ln[::-1]):
                if float(np.hypot(*(o[0] - p))) > APPROACH_JOIN_M:
                    continue
                v = _along(o, 5.0) - o[0]
                c = float(v @ d) / max(float(np.hypot(*v)), 1e-9)
                if c > bc:
                    best, bc, index = o, c, i
        if best is None:
            best, m, index = _road_through_portal(line, d, lines)
        if selected is not None:
            selected.append(index)
        if best is None:
            out.append(None)
            inside.append(0.0)
            continue
        sa = np.r_[0.0, np.cumsum(np.hypot(*np.diff(best, axis=0).T))]
        cut = best[sa < reach]
        if sa[-1] > reach:
            cut = np.vstack([cut, _along(best, reach)])
        out.append(cut if len(cut) >= 2 else None)
        inside.append(m if len(cut) >= 2 else 0.0)
    return tuple(out), tuple(inside)


def _road_through_portal(line, d, lines):
    """(the road of lines ([(m, 2)]) going on out through the portal line[0] of a tube's line (k, 2, from that portal
    inward) from its end inside the tube (portal_roads): its line from where it passes the portal ((m, 2)), the m of the
    tube's line from the portal to its end), or (None, 0.0). d: out of the tube. Pure."""
    p = line[0]
    sl = np.r_[0.0, np.cumsum(np.hypot(*np.diff(line, axis=0).T))]
    best, bc, bm, index = None, APPROACH_TURN, 0.0, None
    for i, ln in enumerate(lines):
        ln = np.asarray(ln, np.float64)[:, :2]
        if len(ln) < 2:
            continue
        for o in (ln, ln[::-1]):
            gap, k, t = _line_gap(o[:1], line)
            m = float(sl[k[0]] + t[0] * (sl[k[0] + 1] - sl[k[0]]))
            if gap[0] > APPROACH_JOIN_M or not 0.0 < m <= PORTAL_EXTEND_MAX_M:
                continue
            gp, kp, tp = _line_gap(p[None], o)
            if gp[0] > APPROACH_JOIN_M:
                continue                        # (it ends inside, not on through the portal)
            so = np.r_[0.0, np.cumsum(np.hypot(*np.diff(o, axis=0).T))]
            at = float(so[kp[0]] + tp[0] * (so[kp[0] + 1] - so[kp[0]]))
            rest = np.vstack([_along(o, at)[None], o[so > at + 1e-6]])
            if len(rest) < 2:
                continue
            v = _along(rest, 5.0) - rest[0]
            c = float(v @ d) / max(float(np.hypot(*v)), 1e-9)
            if c > bc:
                best, bc, bm, index = rest, c, m, i
    return best, bm, index


def shared_solution(directory, key, solve):
    """Read or publish this build's canonical tunnel chain, including measured floors and approach heights."""
    import xproc
    path = os.path.join(directory, key + ".json")
    lock = path + ".lock"

    def read():
        try:
            with open(path, encoding="utf-8") as stream:
                return json.load(stream)
        except FileNotFoundError:
            return None

    # A worker taking over a stale lock still publishes atomically. All consumers use the stored result.
    while True:
        value, acquired = xproc.once(lock, read, xproc.STALE_S)
        if value is not None:
            return value
        if acquired:
            break
        import time
        time.sleep(xproc.POLL_S)
    tmp = None
    try:
        value = solve()
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=directory, delete=False) as stream:
            tmp = stream.name
            json.dump(value, stream, separators=(",", ":"))
        os.replace(tmp, path)
        return value
    finally:
        if tmp and os.path.exists(tmp):
            os.remove(tmp)
        xproc.release(lock)


def _surveyed_portal(app):
    """A measured height at the connected approach's portal, or None. Pure."""
    if app is not None and len(app) > 3 and np.isfinite(app[3][0]):
        return float(app[3][0])
    return None


def _surveyed_bore(s, anchors, approaches):
    """Interpolate the bore's height anchors along s, meeting the grade of surveyed portal approaches. Pure."""
    known = np.flatnonzero(np.isfinite(anchors))
    floor = np.interp(s, s[known], anchors[known])
    if len(known) < 2:
        return floor
    curves = []
    for direction, app in zip((1, -1), approaches):
        if _surveyed_portal(app) is None or not len(app[0]) or app[0][0] <= 0. or not np.isfinite(app[3][1]):
            continue
        at, other = known[::direction][:2]
        span = abs(s[other] - s[at])
        if span <= 0.:
            continue
        chord = (anchors[other] - anchors[at]) / span
        inward = (app[3][0] - app[3][1]) / app[0][0]
        # A monotone Hermite tangent preserves the rise between observations.
        # At Daluis a straight unknown bore met a nearly level road at a 15% kink.
        tangent = np.clip(inward, min(0., 3. * chord), max(0., 3. * chord))
        change = tangent - chord
        reach = min(span, DECK_CURVE_K * abs(change))
        if reach > 0.:
            curves.append((at, change, reach))
    # Where the two curves meet in one unmeasured span, use a single Hermite
    # cubic. Overlapping shorter corrections can reverse a monotone rise.
    shared = len(known) == 2 and sum(reach for _, _, reach in curves) > s[-1] - s[0]
    for at, change, reach in curves:
        distance = abs(s - s[at])
        extent = s[-1] - s[0] if shared else reach
        floor += change * distance * np.maximum(0., 1. - distance / extent) ** 2
    return floor


def approach_floor(s, g, before=None, after=None):
    """tunnel_sections of a tunnel's samples (s: arc lengths, g: ground) with its approaches' joined on (before /
    after: (arc lengths from the portal outward, > 0; their ground), or None): (floor, kinds) at the tunnel's samples,
    and (before, after) the hull at the approaches' samples (None where none). Pure."""
    s, g = np.asarray(s, np.float64), np.asarray(g, np.float64)
    # A surveyed road joined to the tunnel supplies its portal height. Terrain on
    # that approach can lie under the pavement (a shelf road or a portal on a deck).
    apps = (before, after)
    g = g.copy()
    sides = []
    for at, app in zip((0, -1), apps):
        if app is None:
            sides.append((np.empty(0), np.empty(0)))
            continue
        distances, ground = np.asarray(app[0]), np.asarray(app[1])
        if len(app) > 3:
            survey = np.asarray(app[3])
            if np.isfinite(survey[0]):
                g[at] = survey[0]
            ground = np.where(np.isfinite(survey[1:]), survey[1:], ground)
        sides.append((distances, ground))
    (sb, gb), (sa, ga) = sides
    floor, kinds = tunnel_sections(np.r_[s[0]-sb[::-1], s, s[-1]+sa], np.r_[gb[::-1], g, ga])
    nb, k = len(sb), len(s)
    hulls = [floor[:nb][::-1].copy() if nb else None, floor[nb+k:].copy() if len(sa) else None]
    for end, app in enumerate(apps):
        if app is None or len(app) <= 3:
            continue
        survey = np.asarray(app[3])
        known = np.isfinite(survey)
        if known[0]:
            floor[nb if end == 0 else nb+k-1] = survey[0]
        # Keep observed rises in the pavement and interpolate gaps along the
        # approach. Beyond the last observation the terrain hull supplies its end.
        distances = np.r_[0., app[0]]
        anchors = np.r_[floor[nb if end == 0 else nb+k-1], hulls[end]]
        anchors[known] = survey[known]
        known[[0, -1]] = True
        hulls[end] = np.interp(distances[1:], distances[known], anchors[known])
    bore = floor[nb:nb + k]
    bore_kinds = np.asarray(kinds)[nb:nb + k]
    pins = [_surveyed_portal(app) for app in apps]
    if all(height is not None for height in pins):
        # Outside pavement past a measured mouth must not tilt the last rows inside it.
        bore = np.interp(s, s[[0, -1]], pins)
        bore, bore_kinds = tunnel_sections(s, g, profile=bore)
    return bore, bore_kinds, tuple(hulls)


def approach_samples(apps, step, ground_fn, frame=None, half=0., local=False, others=((), ())):
    """portal_approaches' (before, after) resampled every step m, the portal left out, with their ground (ground_fn(xy
    (m, 2)) -> (m,)): each (arc lengths from the portal, ground, points (m, 2)) or None. Pure given ground_fn."""
    import grading
    out = []
    for a, neighbours in zip(apps, others):
        if a is None:
            out.append(None)
            continue
        q, sa = grading.resample(a, step)
        if len(q) < 2:
            out.append(None)
            continue
        app = (sa[1:], np.asarray(ground_fn(q[1:]), np.float64), q[1:])
        if frame is not None:
            import roadz
            provider = roadz.PROVIDER
            if provider is not None and provider.enabled:
                try:
                    z = provider.ign_approach(frame, q, half)
                    if z is None:
                        z = provider.observed(frame, q, half, 0)
                        if z is not None:
                            # A generic surface survey has no shared tunnel node.
                            # Only take it where this approach is the unique map road in matching reach.
                            reach = half + roadz.MATCH_REACH_M
                            nearby = [ln for ln in neighbours if (ln.max(0) >= q.min(0)-reach).all()
                                      and (ln.min(0) <= q.max(0)+reach).all()]
                            z = np.where(_near_lines(q, nearby, reach), np.nan, z)
                    if z is not None and np.isfinite(z).any():
                        if local:
                            la, lo, _ = frame.enu_to_geodetic(q[:, 0], q[:, 1], 0.)
                            z = np.where(np.isfinite(z), frame.geodetic_to_enu(la, lo, np.nan_to_num(z))[2], np.nan)
                        app += (z,)
                except Exception as ex:
                    log.debug("surveyed tunnel approach: %s", ex)
        out.append(app)
    return tuple(out)


def approach_heights(xy, lows):
    """(k,) the approaches' hull height at each point of a road's line xy (k, 2, in order) within APPROACH_ON_M of one
    of lows ([(line (m, 2), z (m,))]: interpolated along it) where the road runs along it (APPROACH_ALONG_COS), NaN
    elsewhere; the lowest where several. Pure."""
    xy = np.asarray(xy, np.float64)[:, :2]
    out = np.full(len(xy), np.nan)
    tan = np.gradient(xy, axis=0) if len(xy) >= 2 else None
    for ln, z in lows:
        ln = np.asarray(ln, np.float64)[:, :2]
        gap, k, t = _line_gap(xy, ln)
        z = np.asarray(z, np.float64)
        zz = z[k] + t * (z[np.minimum(k + 1, len(z) - 1)] - z[k])
        on = gap <= APPROACH_ON_M
        if tan is not None and len(ln) >= 2:
            seg = ln[np.minimum(k + 1, len(ln) - 1)] - ln[k]
            c = np.abs((tan * seg).sum(1)) / np.maximum(np.hypot(*tan.T) * np.hypot(*seg.T), 1e-12)
            on &= c >= APPROACH_ALONG_COS
        out[on] = np.fmin(out[on], zz[on])
    return out


def portal_lows(xy, s, floor, apps, hulls, inside, step):
    """[(line (m, 2), heights (m,))] of a tunnel part (its line xy (k, 2), arc lengths s, floor) for approach_heights:
    per portal with an approach (apps: approach_samples', hulls: approach_floor's), the portal on to the approach's
    samples at the hull; where its road runs inside the tube (inside: portal_roads' m per end), that stretch and one
    step (m between the samples) more at the floor before it. Pure."""
    xy, s, floor = np.asarray(xy, np.float64)[:, :2], np.asarray(s, np.float64), np.asarray(floor, np.float64)
    out = []
    for app, hull, m, at in zip(apps, hulls, inside, (0, -1)):
        if app is None or hull is None:
            continue
        back = m + step if m > 0 else 0.0
        idx = np.flatnonzero(s <= back)[::-1] if at == 0 else np.flatnonzero(s >= s[-1] - back)
        out.append((np.vstack([xy[idx], app[2]]), np.r_[floor[idx], hull]))
    return out


def _shallow_full_low(s, g, floor, kinds):
    """kinds with each full-tunnel run (2) shorter than FULL_MIN_M and nowhere FULL_DEEP_M under the ground a low arch
    (1). Pure."""
    kinds = np.array(kinds, np.int64)
    i, n = 0, len(kinds)
    while i < n:
        if kinds[i] != 2:
            i += 1
            continue
        j = i
        while j + 1 < n and kinds[j + 1] == 2:
            j += 1
        if s[j] - s[i] < FULL_MIN_M and float(np.max(g[i:j + 1] - floor[i:j + 1])) < FULL_DEEP_M:
            kinds[i:j + 1] = 1
        i = j + 1
    return floor, kinds


def _joint_heights(ends, degrees, stations, observed, inferred, approaches):
    """Connected underground node heights between known road elevations, weighted by run length. Pure."""
    count = len(degrees)
    fixed = [[] for _ in range(count)]
    baseline = np.zeros(count)
    matrix, rhs = np.zeros((count, count)), np.zeros(count)
    for k, nodes in ends.items():
        s, survey = stations[k], observed[k]
        known = np.flatnonzero(np.isfinite(survey))
        for end, node in enumerate(nodes):
            at = -1 if end else 0
            guess = inferred[k][at]
            baseline[node] += guess / degrees[node]
            app = approaches[k][end]
            if app is not None and len(app) > 3 and np.isfinite(app[3][0]):
                fixed[node].append(app[3][0])
            elif np.isfinite(survey[at]):
                fixed[node].append(survey[at])
            elif degrees[node] == 1:
                fixed[node].append(guess)
            if len(known):
                i = known[at]
                distance = abs(s[i] - s[at])
                if distance > 0.:
                    weight = 1. / distance
                    matrix[node, node] += weight
                    rhs[node] += weight * survey[i]
            elif s[-1] > 0.:
                weight = 1. / s[-1]
                matrix[node, node] += weight
                matrix[node, nodes[1-end]] -= weight
    heights = baseline.copy()
    for i, values in enumerate(fixed):
        if values:
            heights[i] = np.median(values)
    free = np.array([not values for values in fixed], bool)
    if free.any():
        # On a chain this is linear interpolation by arc length. At a branch the
        # adjoining runs share one node. A closed unsurveyed component keeps its datum.
        heights[free] += np.linalg.lstsq(matrix[np.ix_(free, free)], (rhs-matrix@heights)[free], rcond=None)[0]
    return heights


def _section_samples(values, start, end):
    """Inclusive tunnel section of a sampled array, with interpolated ends at fractional vertex indices. Pure."""
    if start == int(start) and end == int(end):
        return values[int(start):int(end) + 1]
    pos = np.r_[start, np.arange(np.floor(start) + 1, np.ceil(end)), end]
    lo, hi = pos.astype(np.intp), np.ceil(pos).astype(np.intp)
    fraction = (pos - lo).reshape((-1,) + (1,) * (values.ndim - 1))
    return values[lo] + fraction * (values[hi] - values[lo])


def _portal_front(xy, secs, end):
    """(open section index or None, covered section index, sample, outward unit direction) of one end. Pure."""
    order = range(len(secs) - 1, -1, -1) if end else range(len(secs))
    first, *rest = order
    open_i = first if secs[first][2] == 0 else None
    covered_i = rest[0] if open_i is not None and rest else first
    a, b, kind = secs[covered_i]
    if kind not in (1, 2) or b <= a:
        return None
    at = int(b if end else a)
    delta = xy[at] - xy[at - 1 if end else at + 1]
    length = np.linalg.norm(delta)
    if length <= 1e-9:
        return None
    return open_i, covered_i, at, delta / length


def _align_open_fronts(parts, sections, stations):
    """Extend each shorter covered carriageway to its shared bore's outermost portal row. Changes sections."""
    for twin in twin_tunnels(parts):
        for end in (0, 1):
            fronts = []
            for index, rev in zip(twin.indices, twin.reversed):
                fid, _, xy, _, _ = parts[index]
                at_end = end ^ rev
                front = _portal_front(xy, sections[fid], at_end)
                if front is not None:
                    fronts.append((fid, xy, at_end, *front))
            if len(fronts) < 2 or not any(f[3] is not None for f in fronts):
                continue
            outward = np.sum([f[-1] for f in fronts], axis=0)
            _, ref_xy, _, _, _, ref_at, normal = max(fronts, key=lambda f: f[1][f[-2]] @ outward)
            for fid, xy, at_end, open_i, covered_i, at, direction in fronts:
                if open_i is None or direction @ normal <= 0.:
                    continue
                rel = (xy - ref_xy[ref_at]) @ normal
                if rel[at] >= -TWIN_FRONT_STEP_M:
                    continue
                # Carry on along this lane's own floor until it meets the other lane's transverse row.
                # A distant portal across a fork or a mapped stagger beyond this part stays where it is.
                step = 1 if at_end else -1
                ahead = np.flatnonzero(rel[at::step] >= 0.)
                if not len(ahead):
                    continue
                i = at + step * int(ahead[0])
                j = i - step
                frac = -rel[j] / (rel[i] - rel[j])
                s = stations[fid]
                if abs(s[j] + frac * (s[i] - s[j]) - s[at]) > PORTAL_EXTEND_MAX_M:
                    continue
                boundary = j + frac * step
                secs = sections[fid]
                a, b, kind = secs[covered_i]
                secs[covered_i] = (a, boundary, kind) if at_end else (boundary, b, kind)
                a, b, _ = secs[open_i]
                secs[open_i] = (boundary, b, 0) if at_end else (a, boundary, 0)


class TunnelProfiles(BridgeProfiles):
    """Floor heights per tunnel part for one anchor frame, each chain (joined parts: a tunnel split over several
    segments) resolved once, as BridgeProfiles; each part cut into its sections (tunnel_sections): open roads
    (open_parts), low arches (heights) and full tunnels, each a part of its own (fid#k) with its own portals. Worker
    threads."""
    GEOMETRIC_PART_KEYS = False  # tunnel portal/section IDs retain the source part ordinal
    specs_of = staticmethod(lambda feats: tunnel_specs(feats))
    parts_of = staticmethod(lambda feats, i: tunnel_parts(feats, i))
    levels_of = staticmethod(lambda feats, i: [-1.0] * len(tunnel_parts(feats, i)))
    END_JOINS = False
    BESIDE_STEP_M = STACK_STEP_M

    def _structure(self, chain):                # (no truss over a tunnel)
        return [], []

    wet = None      # wet(lat, lon) -> water depth (m): tunnels under water are left out (the sea's WaterBlocks reach
                    # 100 m down: a car in the tube would float; earthd / blockworker set the sea's depth)
    open = None
    raw = None      # raw(lat, lon) -> the ground without the roads' grading (the cover over a tunnel is read on it)
    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.portal_heights = {}  # Per part end: (connected surface feature, absolute height), or None.
        self.approach_profiles = {}  # part id -> (connected feature, lat/lon/absolute height samples) per approach
        self.open = set()           # sub-part fids that are open roads
        self.roofs = {}             # sub-part fid -> True: an avalanche gallery's covered section (GALLERY_KIND), open
        self._gal = {}              # feature id -> its galleries' lines in the frame (gallery_parts; _load)
        self.heights = {}           # sub-part fid -> a low arch's tube height
        self.ups = {}               # sub-part fid -> its portal faces' reach over the vault at its start and end
        self.sections = {}          # part fid -> [(i0, i1, kind)] (inclusive sample ranges, possibly fractional at a shared portal)
        self.caps = {}              # sub-part fid -> a low arch's stone top's depth at its start and end (None: the
                                    # full roadmesh.LOW_CAP_M), stopping short of a road over its mouth (_road_caps)
        self._hw = {}               # (fid, "g") -> half the carriageway of a ground road in `ground` (_load)
        self.mouths = {}            # sub-part fid -> (its start is a portal, its end is one): not where a low arch
                                    # meets a full tunnel inside the hill (no hole, no portal face there)
        self._tls = threading.local()   # a thread's solved sections, kept with its parts (_commit) or dropped
        self._drowned = {}          # part id (fid.j) -> its chain has a part under water (drowned)

    def _raw_ground(self, xy):
        la, lo, _ = self.frame.enu_to_geodetic(xy[:, 0], xy[:, 1], 0.0)
        return self.frame.geodetic_to_enu(la, lo, np.asarray(self.raw(la, lo), np.float64))[2]

    @staticmethod
    def _part_id(key):
        # one feature can come as several parts (clipped differently in the map cells around: 97th Street's arch as
        # 45 m and 30 m pieces, the shorter one's sections cut the longer one's terrain 15 m short)
        return f"{key[0]}.{key[1]}"

    def _commit(self, k, ground=None):
        staged = getattr(self._tls, "staged", {}).pop(k, None)
        if staged is None:
            return
        pid = self._part_id(k)
        secs, subs, lows, portals = staged
        self.approach_profiles[pid] = lows
        self.portal_heights[pid] = portals
        self.sections[pid] = secs
        for n, (kind, th, ups, mouths, caps) in subs.items():
            sub = f"{pid}#{n}"
            if kind in (0, GALLERY_KIND):
                self.open.add(sub)
                if kind == GALLERY_KIND:
                    self.roofs[sub] = True
                continue
            if kind == 1:
                self.heights[sub] = th
            self.ups[sub] = ups
            self.mouths[sub] = mouths
            if caps is not None:
                self.caps[sub] = caps

    def _mark_drowned(self, comp, pool):
        """Mark every part of the chain comp drowned when one of its parts is under water for more than
        TUNNEL_WET_SHARE of its points: an underwater tunnel is left out whole. Overture splits one into pieces (the
        Burnley Tunnel, Melbourne: the piece under the Yarra was left out, the dry piece from Batman Avenue to the
        bank was built, an open trench across the avenue with its mouth at the river)."""
        if self.wet is None:
            return
        wet = False
        gfn = self._raw_ground if self.raw is not None else self._ground
        low = None                      # (the lowest ground at the parts' ends: the lower portal's)
        for k in comp:
            xy = np.asarray(pool[k][1], np.float64)
            if len(xy) >= 2:
                ge = np.asarray(gfn(xy[[0, -1]]), np.float64)
                if np.isfinite(ge).any():
                    low = float(np.nanmin(ge)) if low is None else min(low, float(np.nanmin(ge)))
        for k in comp:
            xy = np.asarray(pool[k][1], np.float64)
            if len(xy) < 2:
                continue
            la, lo, _ = self.frame.enu_to_geodetic(xy[:, 0], xy[:, 1], 0.0)
            w = np.asarray(self.wet(la, lo), np.float64) > 0.5
            if w.any() and low is not None:
                # (water far above the portals is a mountain lake over a deep tunnel, not a river over a shallow one:
                # one pond 900 m over the Gotthard road tunnel left all 17 km of it out)
                g = np.asarray(gfn(xy), np.float64)
                w &= ~(g - low > TUNNEL_WET_COVER_M)
            if w.mean() > TUNNEL_WET_SHARE or wet_run_inside(xy, w) >= TUNNEL_WET_RUN_M:
                wet = True
                break
        with self.lock:
            for k in comp:
                self._drowned[self._part_id(k)] = wet

    def drowned(self, key, ring):
        """Is tunnel part key (fid, j) (ring: its lon/lat points) in a chain with a part under water
        (_mark_drowned)? The grader asks the same (grading.Grader._tunnel_sections), so the ground under a left-out
        tunnel is not cut for it either."""
        pid = self._part_id(key)
        with self.lock:
            got = self._drowned.get(pid)
        if got is not None or self.wet is None:
            return bool(got)
        pool, ground, loaded = {}, {}, set()
        for p in (ring[0], ring[-1]):
            ck = mapcells.cell_of(float(p[1]), float(p[0]))
            if str(ck) not in loaded:
                loaded.add(str(ck))
                self._load(ck, pool, ground)
        if key not in pool:
            return False
        self._mark_drowned(self._resolve(key, pool, ground, loaded), pool)
        with self.lock:
            return bool(self._drowned.get(pid))

    solution_dir = None

    def approach_facts(self, part, ring):
        """The canonical chain's measured approaches and portal altitudes at the two mapped ends."""
        self._chain_of(part, [(p[1], p[0]) for p in (ring[0], ring[-1])])
        pid = self._part_id(part)
        with self.lock:
            if self._drowned.get(pid):
                return (), ()
            return self.approach_profiles.get(pid, ()), self.portal_heights.get(pid, ())

    def _solve(self, comp, pool, ground):
        """Distribute the chain owner's result to every process reading this build."""
        if self.solution_dir is None:
            return self._solve_chain(comp, pool, ground)
        keys = sorted(comp)
        digest = hashlib.sha256(f"floor-9:{self.region}".encode())
        for key in keys:
            digest.update(str(key).encode())
            digest.update(np.ascontiguousarray(pool[key][1], np.float64).tobytes())

        def solve():
            floors, _ = self._solve_chain(keys, pool, ground)
            return [[floor.tolist(), self._tls.staged.get(k), bool(self._drowned.get(self._part_id(k)))]
                    for k, floor in zip(keys, floors)]

        rows = shared_solution(self.solution_dir, digest.hexdigest(), solve)
        self._tls.staged = {}
        result = {}
        for k, (z, staged, wet) in zip(keys, rows):
            if staged:
                secs, subs, lows, portals = staged
                self._tls.staged[k] = secs, {int(i): v for i, v in subs.items()}, lows, portals
            self._drowned[self._part_id(k)] = wet
            result[k] = np.asarray(z, np.float64)
        return [result[k] for k in comp], None

    def _solve_chain(self, comp, pool, ground):
        """Solve floor, sections and connected approaches together from map geometry and elevation."""
        import roadmesh
        self._mark_drowned(comp, pool)
        gfn = self._raw_ground if self.raw is not None else self._ground
        floors, sections = {}, {}
        self._tls.staged = {}           # (committed by parts() right after, the rest dropped with the next solve)
        nk = _EndJoin()                 # (the parts' ends another part of the chain goes on from: no portal there)
        jends = {k: (nk(np.asarray(pool[k][1])[0]), nk(np.asarray(pool[k][1])[-1])) for k in comp
                 if len(pool[k][1]) >= 2}
        jdeg = {}
        for a, b in jends.values():
            jdeg[a] = jdeg.get(a, 0) + 1
            jdeg[b] = jdeg.get(b, 0) + 1
        stations, grounds, inferred, surveys, approaches, facts = {}, {}, {}, {}, {}, {}
        inferred_cover = {}
        service_cover = {}
        for k, nodes in jends.items():
            xy = np.asarray(pool[k][1], np.float64)
            s = np.r_[0., np.cumsum(np.linalg.norm(np.diff(xy, axis=0), axis=1))]
            g = np.asarray(gfn(xy), np.float64)
            apps, inside, owners = self._approaches(xy, pool[k][0], gfn)
            apps = tuple(app if jdeg[node] == 1 else None for app, node in zip(apps, nodes))
            floor, _, hulls = approach_floor(s, g, *apps)
            stations[k], grounds[k], inferred[k] = s, g, floor
            surveys[k] = self._surveyed_floor(k, pool, xy)
            approaches[k], facts[k] = apps, (inside, owners, hulls)
        joints = _joint_heights(jends, jdeg, stations, surveys, inferred, approaches)
        for k in comp:
            xy = np.asarray(pool[k][1], np.float64)
            if k not in jends:
                floors[k] = np.full(len(xy), np.nan)
                continue
            s, g = stations[k], grounds[k]
            apps, (inside, owners, hulls) = approaches[k], facts[k]
            pins = joints[list(jends[k])]
            heights = surveys[k].copy()
            if np.isfinite(heights).any() or all(_surveyed_portal(app) is not None for app in apps):
                heights[[0, -1]] = pins
                floor = _surveyed_bore(s, heights, apps)
            else:
                surface = g.copy()
                surface[[0, -1]] = pins
                floor, _ = tunnel_sections(s, surface)
            floor, kinds = tunnel_sections(s, g, profile=floor)
            kinds = portal_cover(kinds, g - floor, pool[k][0], s)
            # Remember newly inferred cover separately from existing roofs. The
            # soil above is already the upper road's surface; decorative stone
            # caps built over a short inferred crossing can intrude into it.
            original_kinds = self._cover_roads(xy, s, kinds, ground)
            kinds = self._cover_roads(xy, s, kinds, ground, cover=g-floor)
            spec = pool[k][0]
            service_cover[k] = False
            if (spec is not None and spec.cls == 'service' and spec.width <= 5.5 and
                    not np.isfinite(surveys[k]).any() and not np.any(kinds)):
                lines, halves = self._crossing_roads(ground)
                fitted, shallow = shallow_service_cover(xy,s,g,floor,kinds,lines,halves)
                if np.any(shallow):
                    floor, kinds = fitted, shallow
                    service_cover[k] = True
            inferred_cover[k] = (original_kinds == 0) & (kinds == 1)
            kinds = gallery_kinds(xy, kinds, self._gal.get(str(k[0]), ()))
            secs, i = [], 0
            while i < len(kinds):
                j = i
                while j + 1 < len(kinds) and kinds[j + 1] == kinds[i]:
                    j += 1
                secs.append((i, j, int(kinds[i])))
                i = j + 1
            # neighbouring sections share their end sample (no gap between a portal and the open road)
            sections[k] = [(a if n == 0 else a - 1, b, kd) for n, (a, b, kd) in enumerate(secs)]
            floors[k] = floor

        # A few centimetres of cover can move only one lane's portal by an entire sample. A staggered opening
        # at the Weblinger Gürtel left a gap beside the vault in the terrain cut.
        if any(len(secs) > 1 and (secs[0][2] == 0 or secs[-1][2] == 0) for secs in sections.values()):
            parts = [(k, pool[k][0], pool[k][1], floors[k], pool[k][2]) for k in sorted(sections)
                     if any(kind in (1, 2) for _, _, kind in sections[k]) and not self._drowned.get(self._part_id(k))]
            _align_open_fronts(parts, sections, stations)

        for k, secs in sections.items():
            xy = np.asarray(pool[k][1], np.float64)
            s, g, floor = stations[k], grounds[k], floors[k]
            apps, (inside, owners, hulls) = approaches[k], facts[k]
            cover = g - floor
            log.debug("tunnel %s: sections %s over %.0f m", k, secs, s[-1])
            subs = {}
            for n, (a, b, kd) in enumerate(secs):
                if kd in (0, GALLERY_KIND):
                    subs[n] = (kd, None, None, None, None)
                    continue
                s_, c_ = _section_samples(s, a, b), _section_samples(cover, a, b)
                th = roadmesh.TUNNEL_H
                if kd == 1:
                    k0, k1 = int(len(c_) * 0.2), max(int(len(c_) * 0.8), int(len(c_) * 0.2) + 1)
                    base = float(np.percentile(c_[k0:k1], 20))
                    # nor over the thinnest cover along it (ARCH_SIZE_SKIP_M at its mouths aside, where the ground
                    # rises over it): the vault follows a sloping floor, and sized from the middle it rose out of the
                    # ground near a mouth, its stone top 2 m over the E6 beside it (an underpass in Norway)
                    inner = (s_ >= s_[0] + ARCH_SIZE_SKIP_M) & (s_ <= s_[-1] - ARCH_SIZE_SKIP_M)
                    if inner.any():
                        base = min(base, float(c_[inner].min()))
                    low_h = MAJOR_LOW_H if pool[k][0] is not None and pool[k][0].cls in CONCRETE_WALL_CLASSES \
                        else TUNNEL_LOW_H         # (a motorway's box clears a truck, its top in a mound if need be)
                    th = float(np.clip(base - TUNNEL_SOIL_M, low_h, roadmesh.TUNNEL_H))
                    if service_cover.get(k):
                        th = SERVICE_LOW_H
                ups = []
                for near in (s_ <= s_[0] + PORTAL_LOOK_M, s_ >= s_[-1] - PORTAL_LOOK_M):
                    cv = float(np.max(c_[near])) if near.any() else th
                    ups.append(float(np.clip(cv + PORTAL_GROUND_M - th, PORTAL_UP_MIN, roadmesh.PORTAL_FRAME)))
                mouths = (n == 0 or secs[n - 1][2] in (0, GALLERY_KIND),
                          n == len(secs) - 1 or secs[n + 1][2] in (0, GALLERY_KIND))
                caps = None
                if kd == 1:
                    caps, ups = self._road_caps(_section_samples(xy, a, b), _section_samples(floor, a, b),
                                               th, ups, mouths, pool[k][0].width, ground)
                    if _section_samples(inferred_cover[k].astype(float), a, b).any():
                        # The inferred vault retains its full interior and
                        # structural portal. Do not add a raised cap over the
                        # existing upper carriageway; use the standard minimum
                        # portal parapet instead of the DEM's highest sample.
                        caps, ups = inferred_portal_trim(ups)
                subs[n] = (kd, th, ups, mouths, caps)
            lows = []
            # Carry a surveyed tunnel endpoint onto an unsurveyed approach.
            # The correction ends at its first measured station, or at the end of the approach hull.
            fitted = []
            for at, app, hull in zip((0, -1), apps, hulls):
                if hull is not None:
                    known = np.flatnonzero(np.isfinite(app[3][1:])) if len(app) > 3 else []
                    reach = app[0][known[0]] if len(known) else app[0][-1]
                    if reach > 0.:
                        hull = hull + (floor[at]-inferred[k][at])*np.maximum(0., 1.-app[0]/reach)
                fitted.append(hull)
            profiles = portal_lows(xy, s, floor, apps, fitted, inside, DECK_STEP)
            active = [fid for fid, app, hull in zip(owners, apps, hulls) if app is not None and hull is not None]
            for fid, (points, h) in zip(active, profiles):
                lat, lon, _ = self.frame.enu_to_geodetic(*points.T, 0.)
                _, _, altitude = self.frame.enu_to_geodetic(*points.T, h)
                lows.append((fid, np.column_stack([lat, lon, altitude]).tolist()))
            portals = []
            for at, node in zip((0, -1), jends[k]):
                altitude = float(self.frame.enu_to_geodetic(*xy[at], floor[at])[2])
                owner = owners[int(at == -1)]
                portals.append((owner, altitude) if owner is not None and jdeg[node] == 1 else None)
            self._tls.staged[k] = (secs, subs, lows, portals)
        return [floors[k] for k in comp], None

    def _surveyed_floor(self, key, pool, xy):
        """Surveyed underground pavement in the chain frame, with NaN at unmeasured stations."""
        import roadz
        missing = np.full(len(xy), np.nan)
        provider = roadz.PROVIDER
        if provider is None or not provider.enabled:
            return missing
        try:
            part = pool[key]
            name = part[5] if len(part) > 5 else ""
            z = provider.observed(self.frame, xy, part[0].width / 2, -1, "" if name in ("None", "nan") else name)
            if z is None:
                return missing
            lat, lon, _ = self.frame.enu_to_geodetic(*xy.T, 0.)
            return np.where(np.isfinite(z), self.frame.geodetic_to_enu(lat, lon, np.nan_to_num(z))[2], np.nan)
        except Exception as ex:
            log.debug("surveyed tunnel floor %s: %s: %s", key, type(ex).__name__, ex)
            return missing

    def _approaches(self, xy, spec, gfn):
        """approach_samples of tunnel line xy (k, 2) (road spec) among the ground roads of its portals' map cells
        (portal_approaches), every DECK_STEP on the ground gfn: (before, after)."""
        if spec is None or len(xy) < 2:
            return (None, None), (0., 0.), (None, None)
        la, lo, _ = self.frame.enu_to_geodetic(xy[[0, -1], 0], xy[[0, -1], 1], 0.0)
        lines = []
        for ck in {str(c): c for c in (mapcells.cell_of(float(a), float(b)) for a, b in zip(la, lo))}.values():
            lines += self._approach_lines(ck)
        selected = []
        found, inside = portal_roads(xy, [line for _, line in lines], approach_reach(spec), selected)
        owners = [lines[i][0] if i is not None else None for i in selected]
        neighbours = [[ln for other, ln in lines if other != owner] for owner in owners]
        return approach_samples(found, DECK_STEP, gfn, self.frame, spec.width / 2,
                                local=True, others=neighbours), inside, owners

    def _approach_lines(self, key):
        """approach_lines of map cell key, made once."""
        memo = self.__dict__.setdefault("approach_memo", {})
        with self.lock:
            got = memo.get(str(key))
        if got is None:
            feats = self.cell_fn(key)
            got = (approach_lines(feats, self.frame, True, getattr(self, "urban", None), getattr(self, "widths", None))
                   if feats is not None and len(feats) else [])
            with self.lock:
                memo[str(key)] = got
        return got

    def _load(self, key, pool, ground):
        super()._load(key, pool, ground)
        done = self.__dict__.setdefault("hw_done", set())
        if str(key) in done:            # (the same half widths each time: once per cell)
            return
        done.add(str(key))
        feats = self.cell_fn(key)
        if feats is None or len(feats) == 0:
            return
        rs = road_specs(feats, getattr(self, "urban", None), getattr(self, "widths", None))
        for i in range(len(feats)):
            if rs[i] is not None:
                self._hw[(str(feats.ids[i]), "g")] = rs[i].width / 2
            gal = gallery_parts(feats, i)
            if gal:
                self._gal.setdefault(str(feats.ids[i]), [np.stack(mapgeom.enu_xy(feats, self.frame, r), axis=1)
                                                         for r in gal])

    def _crossing_roads(self, ground):
        """Ground-road lines with the widths used by the cover solver."""
        lines, halves = [], []
        for gk, lns in (ground or {}).items():
            hw = self._hw.get(gk)
            if hw is None:
                continue
            for ln in lns:
                ln = np.asarray(ln, np.float64).reshape(-1, 2)
                if len(ln) >= 2:
                    lines.append(ln)
                    halves.append(hw)
        return lines, halves

    def _cover_roads(self, xy, s, kinds, ground, cover=None):
        """kinds with each covered section carried on until the ground roads crossing over it are covered (their
        carriageway and TUNNEL_ROAD_CLEAR_M past it): earthfast.tunnel_cover_roads."""
        lines, halves = self._crossing_roads(ground)
        if cover is not None:
            kinds = seed_crossing_cover(xy, s, kinds, cover, lines, halves)
        return cover_roads(xy, s, kinds, lines, halves)

    def _road_caps(self, xy, floor, th, ups, mouths, width, ground):
        """A low arch's stone tops (roadmesh.LOW_CAP_M back from each portal face over its mouth) and face reaches where
        a road on the ground runs over a mouth (not one joined there: ends of it within ROAD_CAP_JOIN_M): the top stops
        ROAD_CAP_GAP_M short of the carriageway, the face ROAD_CAP_OVER_M over the road at most (an underpass under
        the E6 in Norway: its stone top 1.7 m over the lanes, 4 m into them). ((start, end) depths or None
        where nothing changes, ups)."""
        import fast
        import roadmesh
        fast.require(45, "first_probe_near_lines")
        side = width / 2 + roadmesh.TUNNEL_SHOULDER + roadmesh.LOW_PORTAL_SIDE
        caps, ups, any_ = [None, None], list(ups), False
        lines, radius = [], []
        for gk, lns in ground.items():
            hw = self._hw.get(gk)
            if hw is None:
                continue
            for ln in lns:
                lines.append(np.asarray(ln, np.float64).reshape(-1, 2))
                radius.append(hw)
        if not lines or len(xy) < 2:
            return None, ups
        pts = np.concatenate(lines)
        starts = np.concatenate([[0], np.cumsum([len(ln) for ln in lines])]).astype(np.int64)
        radius = np.asarray(radius, np.float64)
        ds = np.arange(0.0, roadmesh.LOW_CAP_M + 0.25, 0.5)
        for e, (at, nb) in enumerate(((0, 1), (-1, -2))):
            if not mouths[e]:
                continue
            p = xy[at]
            tin = xy[nb] - p
            tin = tin / max(float(np.hypot(*tin)), 1e-9)
            nrm = np.array([-tin[1], tin[0]])
            mid = p + tin * ds[:, None]
            probes = np.stack([mid, mid + nrm * side, mid - nrm * side], 1).reshape(-1, 2)
            got = fast._ef.first_probe_near_lines(pts, starts, radius, ROAD_CAP_GAP_M, (float(p[0]), float(p[1])),
                                                  ROAD_CAP_JOIN_M, probes)
            depth = None
            if got is not None:
                i, hx, hy = got
                depth = max(0.0, float(ds[i // 3]) - ROAD_CAP_GAP_M)
                road_z = float(self._ground(np.array([[hx, hy]]))[0])
                top = road_z + ROAD_CAP_OVER_M - float(floor[at]) - th
                ups[e] = float(max(roadmesh.LOW_PORTAL_UP, min(ups[e], top)))
            if depth is not None:
                caps[e], any_ = depth, True
        return (tuple(caps) if any_ else None), ups

    def cap_m(self, fid):
        """(start, end): a low arch's stone top depth over each mouth, None for roadmesh.LOW_CAP_M."""
        with self.lock:
            return self.caps.get(fid, (None, None))

    def portal_ups(self, fid):
        """(at the part's start, at its end): the portal faces' reach over the vault, PORTAL_GROUND_M over the ground
        just inside (within PORTAL_LOOK_M), PORTAL_UP_MIN..roadmesh.PORTAL_FRAME (a 6 m frame stood ~10 m over the
        flat park at the 79th Street Transverse); the full frame when not known."""
        import roadmesh
        with self.lock:
            return self.ups.get(fid, [roadmesh.PORTAL_FRAME, roadmesh.PORTAL_FRAME])

    def height(self, fid):
        """The tube's height (floor to vault) of a sub-part: a low arch's, else roadmesh.TUNNEL_H."""
        import roadmesh
        with self.lock:
            return self.heights.get(fid, roadmesh.TUNNEL_H)

    def mouth(self, fid):
        """(start, end) of a sub-part: True where it is a portal."""
        with self.lock:
            return self.mouths.get(fid, (True, True))

    def _split(self, parts):
        """parts (whole map parts) as their sections' sub-parts (fid#n, spec, xy, z, lon)."""
        out = []
        for fid, spec, xy, z, lon in parts:
            with self.lock:
                secs = self.sections.get(fid)
            if not secs:
                out.append((f"{fid}#0", spec, xy, z, lon))
                continue
            for n, (a, b, kd) in enumerate(secs):
                if b > a:
                    out.append((f"{fid}#{n}", spec, _section_samples(np.asarray(xy), a, b),
                                _section_samples(np.asarray(z), a, b), lon))
        return out

    def open_parts(self, cells_feats, box):
        """[(fid, spec, xy, z, lon)] of the open sections near box: roads at the floor (the ground graded to it,
        grading.Grader._open_tunnels; _tunnel_chunks)."""
        return self._open_of(super().parts(cells_feats, box))

    def _open_of(self, whole):
        with self.lock:
            opened = set(self.open)
        # (an open section under water is an underwater tunnel with no ground over it: the Sydney Harbour Tunnel
        # was drawn as a road across the harbour)
        return self._dry([p for p in self._split(whole) if p[0] in opened])

    def parts(self, cells_feats, box):
        return self._closed_of(super().parts(cells_feats, box))

    def _closed_of(self, whole):
        out = self._split(whole)
        with self.lock:
            opened = set(self.open)
        return self._dry([p for p in out if p[0] not in opened])

    def parts_todo(self, todo, solved_only=False, open_=False):
        """BridgeProfiles.parts_todo split into sections: the closed ones (parts), or the open ones (open_)."""
        whole = super().parts_todo(todo, solved_only)
        return self._open_of(whole) if open_ else self._closed_of(whole)

    def _adopt_extra(self, comp):
        pids = {self._part_id(k) for k in comp}

        def mine(d):
            return {k: v for k, v in d.items() if str(k).split("#")[0] in pids}
        return {"portal_heights": mine(self.portal_heights), "approach_profiles": mine(self.approach_profiles), "sections": mine(self.sections), "heights": mine(self.heights), "ups": mine(self.ups),
                "caps": mine(self.caps), "mouths": mine(self.mouths), "roofs": mine(self.roofs),
                "open": {o for o in self.open if o.split("#")[0] in pids},
                "drowned": {k: v for k, v in self._drowned.items() if k in pids}}

    def _adopt_take(self, extra):
        if not extra:
            return
        for name in ("portal_heights", "approach_profiles", "sections", "heights", "ups", "caps", "mouths", "roofs"):
            for k, v in extra.get(name, {}).items():
                getattr(self, name).setdefault(k, v)
        self.open.update(extra["open"])
        for k, v in extra["drowned"].items():
            self._drowned.setdefault(k, v)

    def _dry(self, out):
        """The parts not under water for more than TUNNEL_WET_SHARE of their points, nor in a chain with one."""
        if self.wet is None or not out:
            return out
        keep = []
        for p in out:
            with self.lock:
                if self._drowned.get(str(p[0]).split("#")[0]):      # (its chain is under water: _mark_drowned)
                    continue
            xy = np.asarray(p[2], np.float64)
            la, lo, _ = self.frame.enu_to_geodetic(xy[:, 0], xy[:, 1], 0.0)
            # under water for a good part of it (a portal on a river bank, Fort Pitt's east end 0.6 m "in" the
            # Monongahela, is not: that dropped one of its two tubes)
            if (np.asarray(self.wet(la, lo)) > 0.5).mean() <= TUNNEL_WET_SHARE:
                keep.append(p)
        return keep


def wet_run_inside(xy, wet):
    """The longest run (m) of wet points along the line xy that touches neither end: a tunnel under a river (the
    Burnley Tunnel's 70 m under the Yarra, 2 % of its 3.2 km), not one whose portal is on a bank (Fort
    Pitt's east end 0.6 m "in" the Monongahela). earthfast.wet_run_inside (Rust)."""
    import fast
    fast.require(48, "wet_run_inside")
    return float(fast._ef.wet_run_inside(np.ascontiguousarray(xy, np.float64), np.ascontiguousarray(wet, bool)))


def portal_floor_rows(chunks):
    """Per terminal end of the tunnel chunks (ground_ends): (its portal's key or None, its banked floor row (3, 3):
    left, middle, right; the end row's ends and middle without floor_rows, the unit-less direction (2,) into the
    bore). Pure."""
    rows = []
    for c in chunks:
        if not c.get("tunnel"):
            continue
        for end, terminal in enumerate(c.get("ground_ends", ())):
            if terminal:
                at = -1 if end else 0
                a, b = np.asarray(c["end_rows"][end], np.float64)
                row = np.asarray(c["floor_rows"][at] if c.get("floor_rows") else [a, (a + b) / 2, b], np.float64)
                inside = np.subtract(c["n"][-2 if end else 1], c["n"][at])[:2]
                rows.append((c.get("portal_keys", (None, None))[end], row, inside))
    return rows


def _paired_ground_faces(plans, cell, terrain, box):
    """Road planes on each side of a mapped pair and the ground between their inner edges. Pure given terrain."""
    from grading.profiles import _foot
    triangles = []
    for p in plans:
        peers = {rid for fork in p.fork_peers if fork is not None and len(fork) == 3 for rid in fork[1]}
        if not peers:
            continue
        if box is not None and (p.bbox[2] < box[0] or p.bbox[3] < box[1] or p.bbox[0] > box[2] or p.bbox[1] > box[3]):
            continue
        line = p.xy[:, :2]
        arc = np.r_[0., np.cumsum(np.linalg.norm(np.diff(line, axis=0), axis=1))]
        for q in plans:
            if q.rid not in peers:
                continue
            # Include bends and ends of either arm in the cross sections.
            # Joining only one centreline's knots cuts inside a bend of its peer.
            _, crosses, _, seg, at = _foot(q.xy[:, :2], line)
            other_knots = arc[seg] + at*(arc[seg+1] - arc[seg])
            samples = np.unique(np.r_[arc, other_knots[crosses], np.arange(0., arc[-1], cell)])
            samples = samples[np.r_[True, np.diff(samples) > 1e-6]]
            xy = np.column_stack([np.interp(samples, arc, values) for values in line.T])
            tangent = np.gradient(xy, axis=0)
            tangent /= np.maximum(np.linalg.norm(tangent, axis=1)[:, None], 1e-9)
            foot, inside, direction, k, t = _foot(xy, q.xy[:, :2])
            delta = foot - xy
            gap = np.linalg.norm(delta, axis=1)
            # One terrain triangle can span both roads even when their edges
            # clear one another. Constrain the pavement on both sides of that triangle.
            near = (inside & (gap > DUAL_MIN_MEDIAN_M)
                    & (gap < p.road_half + q.road_half + np.sqrt(2.)*cell)
                    & (abs((tangent*direction).sum(1)) >= math.cos(math.radians(DUAL_ANGLE_DEG))))
            adjacent = np.flatnonzero(near[1:] & near[:-1])
            if not len(adjacent):
                continue
            normal = delta / np.maximum(gap[:, None], 1e-9)
            # A mapped carriageway reaches at most its share of the space
            # between the axes. Keep the change of level in the median.
            available = gap / (p.road_half + q.road_half + DUAL_MIN_MEDIAN_M)
            share = np.minimum(1., available)
            zp, zq = np.split(terrain(np.vstack([xy, foot])), 2)
            bp = 0. if p.bank is None else np.interp(samples, arc, p.bank)*(tangent[:,0]*normal[:,1] - tangent[:,1]*normal[:,0])
            bq = 0. if q.bank is None else (q.bank[k]+t*(q.bank[k+1]-q.bank[k])) * (
                direction[:,0]*normal[:,1] - direction[:,1]*normal[:,0])
            rows = []
            for axis, z, bank, offset in ((xy,zp,bp,-p.road_half), (xy,zp,bp,share*p.road_half),
                                          (foot,zq,bq,-share*q.road_half), (foot,zq,bq,q.road_half)):
                rows.append(np.column_stack([axis + normal*np.broadcast_to(offset, len(z))[:,None], z+bank*offset]))
            cross = np.stack(rows, axis=1)
            same_side = (delta[adjacent]*delta[adjacent + 1]).sum(1) > 0.
            triangles.append(road_strip_faces(cross, adjacent[same_side]))
    return np.concatenate(triangles) if triangles else np.empty((0, 3))


def approach_faces(rows, plans, cell, terrain, keys=None, box=None, *, bank_faces=None):
    """The faces (6 k, 3: triangles) the ground lies on before each banked floor row (rows (n, 3, 3), portal_floor_rows)
    out to its approach's width: from the row back to the terrain (terrain(xy) -> heights) where an oblique row clears
    the terrain triangle reaching it. plans: the grading's plans near the rows (their portals, portal_keys, xy,
    road_half); keys: per row its portal's key (None: any plan's portal within APPROACH_JOIN_M). The ground
    (structurecut.cut) and the marks draped on it (roadmesh.follow_ground) lie on them. Paired carriageways in the
    tile's box also retain their road planes where one terrain cell spans both. Ground edges follow the graded
    pavement where a switchback or a mapped cut separates two road levels. Append the separating switchback
    bank triangles to bank_faces if given."""
    surfaces = []
    for i, row in enumerate(rows):
        centre = row[1, :2]
        best = None
        for plan in plans:
            for end, edge in enumerate(plan.portals):
                if edge is None or (keys is not None and keys[i] is not None and keys[i] != plan.portal_keys[end]):
                    continue
                error = min(np.max(np.linalg.norm(e-row[[0, 2], :2], axis=1)) for e in (edge, edge[::-1]))
                line = plan.xy[::-1] if end else plan.xy
                gap = np.linalg.norm(line[0] - centre)
                if max(error, gap) <= APPROACH_JOIN_M and (best is None or error+gap < best[0]):
                    best = error+gap, line, plan.road_half
        if best is None:
            continue
        _, line, half = best
        arc = np.r_[0., np.cumsum(np.linalg.norm(np.diff(line, axis=0), axis=1))]
        across = row[2, :2] - row[0, :2]
        width = np.linalg.norm(across)
        if width == 0. or arc[-1] == 0.:
            continue
        normal = np.array([-across[1], across[0]]) / width
        # Span the terrain triangle reaching the rim and the run needed for an
        # oblique cross-section to clear it across the whole road width.
        direction = end_leg(line, 0)
        if direction is None:
            continue
        side = np.array([-direction[1], direction[0]])
        run = (np.sqrt(2.)*cell + half*abs(normal @ side)) / max(abs(normal @ direction), 1e-9)
        run = min(run, max(width, 2*half) + np.sqrt(2.)*cell, arc[-1] / 2)
        at = min(np.searchsorted(arc, run, side="right")-1, len(line)-2)
        direction = end_leg(line[at:], 0)
        if direction is None:
            continue
        back = line[at] + (run-arc[at])*direction
        side = np.array([-direction[1], direction[0]]) * half
        if side @ across < 0.:
            side = -side
        rear_xy = np.stack([back-side, back, back+side])
        # If this short approach ends before an oblique row clears its rim,
        # clip the rear points at the portal plane to avoid overlapping the floor.
        outward = normal if (line[1]-centre) @ normal >= 0. else -normal
        depths = (rear_xy-centre) @ outward
        for k in np.flatnonzero(depths < 0.):
            rear_xy[k] = row[k, :2]
        surfaces.append((row, rear_xy))
    ground = np.vstack((_paired_ground_faces(plans, cell, terrain, box), road_edge_faces(plans, cell, terrain, box, bank_faces=bank_faces)))
    if not surfaces:
        return ground
    points = np.concatenate([xy for _, xy in surfaces])
    rear = np.column_stack([points, terrain(points)]).reshape(-1, 3, 3)
    faces = []
    for (row, _), back in zip(surfaces, rear):
        clipped = np.all(back[:, :2] == row[:, :2], axis=1)
        back[clipped] = row[clipped]
        for k in (0, 1):
            faces.extend((row[k], row[k+1], back[k+1], row[k], back[k+1], back[k]))
    return np.vstack([np.asarray(faces), ground])


TUNNEL = {"m": "road_asphalt_2lane", "tl": 11.0, "p": 20}     # the road surface in a tunnel (a deck: collides)
LOW_HOLE_M = 3.0            # m from a low arch's ends: its mouths, flat at its floor (arch_raise) and cut away ...
LOW_HOLE_STEP = 2.5         # ... the cut a terrain grid step further (the squares from the floor up to the soil)
TUNNEL_HOLE_MARGIN = 0.5    # m around the tube a portal's terrain hole reaches (above, below and sideways)


def _vault_limits(plan, parts, heights, mouths):
    """Interior clearance and active portals from the roads reaching each shared front. Pure."""
    th = min((heights or {}).get(parts[i][0],roadmesh.TUNNEL_H) for i in plan.indices)
    ends = [any((mouths or {}).get(parts[plan.indices[j]][0], (True,True))[e ^ plan.reversed[j]]
                for j in limits) for e,limits in enumerate(plan.limits)]
    return th, ends


def tunnel_hole_mask(parts, u, cx, cy, square, heights=None, mouths=None, split=False):
    """Terrain cells to omit for tunnel parts (fid, spec, xy, floor, lon); u holds
    their corner heights on a square-spaced lattice about (cx, cy). A full tube's
    native kernel marks cells; a low arch's corner mask is converted to cells.
    split returns the two masks before converting the low arch's samples.
    The ground above a vault and below a tube crossing a hollow stays. Pure."""
    import fast
    import roadmesh
    n = u.shape[0]
    half = n * square / 2
    x0, y0 = cx - half, cy - half
    mask = np.zeros(u.shape, bool)
    low_samples = np.zeros(u.shape, bool)
    # twin tunnels (twin_tunnels): their one tube round both reaches over the strip between them too, and its mouths are
    # cut whatever the height (the ground left between the carriageways sloped into the shared opening, its portal face
    # covering what is above)
    parts = list(parts)
    plans = twin_tunnels(parts)
    paired = {i for plan in plans for i in plan.indices}
    for plan in plans:
        th, ends = _vault_limits(plan, parts, heights, mouths)
        low = th < roadmesh.TUNNEL_H-.05
        yy,xx = np.indices(u.shape, dtype=float)
        offset = 0. if low else .5
        k, floor, station, length = strip_samples(plan.outer, (x0+(xx.ravel()+offset)*square),
            (y0+(yy.ravel()+offset)*square), roadmesh.TUNNEL_SHOULDER + TUNNEL_HOLE_MARGIN)
        reach = LOW_HOLE_M if low else LOW_HOLE_M+LOW_HOLE_STEP
        opening = ((station<=reach)&ends[0]) | ((station>=length-reach)&ends[1])
        if low:
            low_samples.flat[k[opening]] = True
        else:
            iy,ix = np.unravel_index(k,u.shape)
            corners = np.stack([u[np.minimum(iy+y,n-1),np.minimum(ix+x,n-1)] for x,y in ((0,0),(0,1),(1,0),(1,1))])
            inside = (corners.max(0)>=floor-TUNNEL_HOLE_MARGIN)&(corners.min(0)<=floor+th+TUNNEL_HOLE_MARGIN)
            mask.flat[k[inside|opening]] = True
    fast.require(88, "tunnel_holes")
    u = np.ascontiguousarray(u, np.float64)
    for i, (_fid, spec, xy, z, _lon) in enumerate(parts):
        if i in paired:
            continue
        xy = np.asarray(xy, np.float64)
        z = np.asarray(z, np.float64)
        if len(xy) < 2 or not np.isfinite(z).all():
            continue
        hw = spec.width / 2 + roadmesh.TUNNEL_SHOULDER + TUNNEL_HOLE_MARGIN
        th = (heights or {}).get(_fid, roadmesh.TUNNEL_H)       # heights: a low arch's tube (TunnelProfiles.heights)
        low = th < roadmesh.TUNNEL_H - 0.05
        m0, m1 = (mouths or {}).get(_fid, (True, True))
        # Full tubes mark terrain cells directly. Low arches mark samples around
        # their mouth transitions; convert those to cells here, once, so the
        # ground writer does not widen every full-tube cut by another grid step.
        target = low_samples if low else mask
        fast._ef.tunnel_holes(target, u, float(x0), float(y0), float(square), np.ascontiguousarray(xy),
                              np.ascontiguousarray(z), float(hw), float(th), bool(low), bool(m0), bool(m1),
                              float(TUNNEL_HOLE_MARGIN), float(LOW_HOLE_M if low else LOW_HOLE_M + LOW_HOLE_STEP),
                              float(ARCH_SIDE_M + 1.0), not low)
    if split:
        return mask, low_samples
    mask[:-1, :-1] |= (low_samples[:-1, :-1] | low_samples[1:, :-1] |
                      low_samples[:-1, 1:] | low_samples[1:, 1:])
    return mask


def spare_open_floors(mask, parts, x0, y0, square):
    """mask (samples at (x0 + ix * square, y0 + iy * square)) with the hole samples filled again whose cells reach past
    the floor of a twin tunnel's stretch with no tube over it (twin_spans: past the shared tube, its floor lies open). The
    terrain drops every cell with a corner on a hole sample; beside a tube its wall closes that off, here nothing does: a
    2 m cell past the floor's edge was a hole a car fell through beside the road, at a divided road's underpass whose
    portals the map puts 10 m apart (the Weblinger Gürtel, Graz). Pure."""
    spans = twin_spans(parts)
    if not spans or not mask.any():
        return mask
    mask = mask.copy()
    corners = np.array([[-1, -1], [-1, 1], [1, -1], [1, 1]], np.float64) * square
    for fid, spec, xy, _z, _lon in parts:
        if fid not in spans:
            continue
        line = np.asarray(xy, np.float64)[:, :2]
        a, b = spans[fid]
        half = spec.width / 2
        lo, hi = line.min(0) - half - 2 * square, line.max(0) + half + 2 * square
        for iy, ix in np.argwhere(mask):
            q = np.array([x0 + ix * square, y0 + iy * square])
            if not ((q >= lo) & (q <= hi)).all():
                continue
            if a <= _arc_on(line, q) <= b:      # (under the shared tube)
                continue
            seg_a, seg = line[:-1], np.diff(line, axis=0)
            l2 = np.maximum((seg * seg).sum(1), 1e-12)
            p = q + corners
            t = np.clip(((p[:, None] - seg_a[None]) * seg[None]).sum(2) / l2[None], 0.0, 1.0)
            d = np.hypot(*(p[:, None] - seg_a[None] - t[..., None] * seg[None]).transpose(2, 0, 1)).min(1)
            if d.min() <= half + square and d.max() > half:
                mask[iy, ix] = False
    return mask


ARCH_SIDE_M = 1.0           # m beside a low arch's tube its soil is raised too
ARCH_SOIL_MIN = 0.6         # m of ground kept over a low arch's vault (arch_raise)
# Twin tunnels (twin_tunnels) have one tube round both, along the stretch they run side by side; the grading keeps the
# ground over that stretch alone (grading._twin_trimmed). A twin's arch reaching past it has no tube over it: its soil is
# not raised there, its floor lies open as at a mouth. Raised over the twin's whole mapped length, a divided road's
# underpass whose carriageways' portals the map puts 10 m apart had the ground 6 m over the longer one's floor in front
# of the shared tube: a wall across its lanes, one-sided, and no ground to drive on under it.


def arch_raise(parts, heights, px, py, z, mouths=None):
    """z (ground heights at the anchor-frame points px, py) raised over the low arches among parts (TunnelProfiles
    parts; heights: their tubes, TunnelProfiles.heights) to ARCH_SOIL_MIN over the vault, beside it too, but for
    their mouths (LOW_HOLE_M, cut there by tunnel_hole_mask): the ground dipping into a low tube near its mouths
    made one-sided terrain triangles from the road's level up to the soil, seen as dark wedges in the opening from
    outside (Central Park). Pure."""
    import fast
    import roadmesh
    z = np.array(z, np.float64, copy=True)
    fast.require(0, "arch_raise_part")
    px = np.ascontiguousarray(px, np.float64)
    py = np.ascontiguousarray(py, np.float64)
    plans = twin_tunnels(parts)
    paired = {i for plan in plans for i in plan.indices}
    for plan in plans:
        th, ends = _vault_limits(plan, parts, heights, mouths)
        if th >= roadmesh.TUNNEL_H-.05:
            continue
        margin = roadmesh.TUNNEL_SHOULDER + ARCH_SIDE_M
        for tails in plan.tails:
            for tail in tails:
                if tail is not None:
                    k,floor,_,_ = strip_samples(tail[:,[0,2]], px,py,margin)
                    z[k] = np.minimum(z[k], floor-.02)
        k,floor,s,length = strip_samples(plan.outer,px,py,margin)
        mouth = ((s<=LOW_HOLE_M)&ends[0]) | ((s>=length-LOW_HOLE_M)&ends[1])
        z[k] = np.where(mouth, np.minimum(z[k],floor-.02), np.maximum(z[k],floor+th+ARCH_SOIL_MIN))
    for i,(fid, spec, xy, zf, _lon) in enumerate(parts):
        if i in paired:
            continue
        th = (heights or {}).get(fid)
        if th is None or th >= roadmesh.TUNNEL_H - 0.05:
            continue
        xy = np.asarray(xy, np.float64)
        zf = np.asarray(zf, np.float64)
        if len(xy) < 2 or not np.isfinite(zf).all():
            continue
        hw = spec.width / 2 + roadmesh.TUNNEL_SHOULDER + ARCH_SIDE_M
        m0, m1 = (mouths or {}).get(fid, (True, True))
        # the Rust kernel (per piece) on the points in its box
        lo, hi = xy.min(0) - hw, xy.max(0) + hw
        k = np.flatnonzero((px >= lo[0]) & (px <= hi[0]) & (py >= lo[1]) & (py <= hi[1]))
        if len(k):
            zk = np.ascontiguousarray(z[k])
            fast._ef.arch_raise_part(zk, np.ascontiguousarray(px[k]), np.ascontiguousarray(py[k]),
                                     np.ascontiguousarray(xy), np.ascontiguousarray(zf), float(hw), float(th),
                                     float(ARCH_SOIL_MIN), float(LOW_HOLE_M), bool(m0), bool(m1))
            z[k] = zk
    return z


def twin_spans(parts):
    """Covered arcs on the original tunnel parts, from the common transverse sections. Pure."""
    return {parts[i][0]: span for plan in twin_tunnels(parts) for i, span in zip(plan.indices, plan.spans)}


def _arc_on(xy, q):
    """m along polyline xy (k, 2) to its point nearest q. Pure."""
    a, ab = xy[:-1], np.diff(xy, axis=0)
    l2 = np.maximum((ab * ab).sum(1), 1e-12)
    t = np.clip(((q - a) * ab).sum(1) / l2, 0.0, 1.0)
    i = int(np.argmin(np.hypot(*(a + t[:, None] * ab - q).T)))
    return float(np.sqrt(l2[:i]).sum() + np.sqrt(l2[i]) * t[i])


def tunnel_floor_at(parts, x, y):
    """The floor height of the tunnel tubes among parts ([(fid, spec, xy, z, lon)]) over the point (x, y), the lowest
    one, or None outside them (within the road's half width + roadmesh.TUNNEL_SHOULDER). Pure."""
    import roadmesh
    best = None
    p = np.array([x, y], np.float64)
    for _fid, spec, xy, z, _lon in parts:
        xy = np.asarray(xy, np.float64)
        z = np.asarray(z, np.float64)
        if len(xy) < 2 or not np.isfinite(z).all():
            continue
        hw = spec.width / 2 + roadmesh.TUNNEL_SHOULDER
        a, b = xy[:-1], xy[1:]
        ab = b - a
        L2 = np.maximum((ab * ab).sum(1), 1e-12)
        t = np.clip(((p - a) * ab).sum(1) / L2, 0.0, 1.0)
        d = np.hypot(*(a + t[:, None] * ab - p).T)
        j = int(np.argmin(d))
        if d[j] <= hw:
            f = float(z[j] + t[j] * (z[j + 1] - z[j]))
            best = f if best is None else min(best, f)
    return best


def block_arch_raise(tunnels, cell_fn, frame, la, lo, z, box):
    """arch_raise for geodetic ground heights z at the points (la, lo) of a block in the anchor-frame box
    (x0, y0, x1, y1), the tunnels from the map cells under it; returns geodetic heights. z as it was when the cells
    are not at hand."""
    try:
        x0, y0, x1, y1 = box
        cla, clo, _ = frame.enu_to_geodetic(np.array([x0, x1]), np.array([y0, y1]), np.zeros(2))
        keys = mapcells.cells_for_bbox(float(cla.min()), float(clo.min()), float(cla.max()), float(clo.max()))
        cells = []
        for key in keys:
            try:
                cells.append(cell_fn(key))
            except Exception:
                cells.append(None)
        parts = tunnels.parts(cells, box)
        if not parts or not tunnels.heights:
            return z
        la = np.asarray(la, np.float64).ravel()
        lo = np.asarray(lo, np.float64).ravel()
        h = np.asarray(z, np.float64).ravel()
        # The floors lie in the anchor's frame, which rises off the ellipsoid by about d²/2R: compared with geodetic
        # heights, Grafenstein's A2 underpasses 13 km out got 13 m pits before their portals. Up is linear in the
        # height at a fixed lat/lon, so the change made in the frame goes back exactly.
        e, n, u0 = frame.geodetic_to_enu(la, lo, 0.0)
        per_m = np.asarray(frame.geodetic_to_enu(la, lo, 1.0)[2], np.float64) - u0
        u = u0 + per_m * h
        raised = arch_raise(parts, tunnels.heights, np.asarray(e), np.asarray(n), u, getattr(tunnels, "mouths", None))
        return (h + (raised - u) / per_m).reshape(np.shape(z))
    except Exception as ex:         # no raise rather than no block (a network error quietly; a bug where it shows)
        (log.debug if isinstance(ex, OSError) else log.warning)("arch raise: %s: %s", type(ex).__name__, ex)
        return z


def block_tunnel_holes(tunnels, cell_fn, frame, keep, cx, cy, square, with_parts=False):
    """tunnel_hole_mask for a terrain block being built (heightmap.generate's keep: lat, lon, u), its tunnels from
    the map cells under it (cell_fn(key) -> roads Features) through the anchor's TunnelProfiles; with_parts: (mask,
    those parts)."""
    lat, lon, u = keep["lat"], keep["lon"], keep["u"]
    keys = mapcells.cells_for_points(lat, lon)
    cells = []
    for k in keys:
        try:
            cells.append(cell_fn(k))
        except Exception as e:      # a cell not at hand (offline, a network error): no tunnels from it this time
            log.debug("tunnel holes: cell %s: %s: %s", k, type(e).__name__, e)
            cells.append(None)
    half = u.shape[0] * square / 2
    try:
        parts = tunnels.parts(cells, (cx - half, cy - half, cx + half, cy + half))
    except Exception as e:          # a chain's other cells not at hand (offline): no holes this time
        (log.debug if isinstance(e, OSError) else log.warning)("tunnel holes: %s: %s", type(e).__name__, e)
        return (None, []) if with_parts else None
    if not parts:
        return (None, []) if with_parts else None
    full, low = tunnel_hole_mask(parts, u, cx, cy, square, getattr(tunnels, "heights", None),
                                 getattr(tunnels, "mouths", None), split=True)
    if full.any():
        full = spare_carriageways(full, parts, cells, frame, cx, cy, square)
    if low.any():
        low = spare_carriageways(low, parts, cells, frame, cx, cy, square)
    full[:-1, :-1] |= (low[:-1, :-1] | low[1:, :-1] | low[:-1, 1:] | low[1:, 1:])
    return (full, parts) if with_parts else full


HOLE_ROAD_MARGIN = 0.3      # m past another road's carriageway no tunnel hole is cut (spare_carriageways)
HOLE_JOIN_M = 3.0           # m: a road with an end this near a tunnel part's end is its approach (its mouth cut)


def spare_carriageways(mask, parts, cells, frame, cx, cy, square):
    """mask with the hole samples inside the carriageway of a ground road that is not the tunnel's (another feature, not
    an approach joined at a mouth) filled again: a portal's opening reaching into a road beside or over it left a hole in
    its lanes (the A-7 near Málaga, a 2 m drop at the edge of a carriageway beside an underpass's mouth)."""
    import fast
    own = {str(p[0]).split("#")[0] for p in parts}
    ends = np.array([np.asarray(p[2], np.float64)[k, :2] for p in parts for k in (0, -1) if len(p[2])], np.float64)
    others = []
    for feats in cells:
        if feats is None or len(feats) == 0:
            continue
        rs = road_specs(feats)
        for i, sp in enumerate(rs):
            fid = str(feats.ids[i])
            if sp is None or sp.kind not in BUILT or fid in own:
                continue
            for ring in ground_parts(feats, i):
                e, n = mapgeom.enu_xy(feats, frame, ring)
                xy = np.c_[e, n]
                if len(xy) < 2:
                    continue
                if len(ends) and min(float(np.min(np.hypot(*(ends - xy[0]).T))),
                                     float(np.min(np.hypot(*(ends - xy[-1]).T)))) < HOLE_JOIN_M:
                    continue            # (its approach: the mouth is cut into it)
                others.append((fid, sp.width / 2, xy))
    if not others:
        return mask
    oth = fast.Others(others)
    n = mask.shape[0]
    x0, y0 = cx - n * square / 2, cy - n * square / 2
    out = mask.copy()
    for iy, ix in zip(*np.nonzero(mask)):
        q = (x0 + ix * square, y0 + iy * square)
        # The hole kernel has already tested vertical clearance. Another road's XY margin
        # cannot put terrain back inside that opening (offset twin portals at Weblinger).
        # Outside the actual floor footprint its neighbouring road still needs support.
        if tunnel_floor_at(parts, *q) is not None:
            continue
        if not oth.clear(q, None, HOLE_ROAD_MARGIN):
            out[iy, ix] = False
    return out


def _tunnel_bank(tunnels, xy, fid):
    """Cross slope along the tunnel from the two connected approach plans. Pure given tunnels."""
    if not callable(getattr(tunnels, "plans_at", None)):
        return None
    import grading
    plans = tunnels.plans_at(xy[[0, -1]])
    a = grading.portal_bank(plans, xy[0], xy[1] - xy[0], f"{fid}:0")
    b = grading.portal_bank(plans, xy[-1], xy[-1] - xy[-2], f"{fid}:1")
    if a is None and b is None:
        return None
    s = np.r_[0., np.cumsum(np.linalg.norm(np.diff(xy, axis=0), axis=1))]
    return np.interp(s, [0., s[-1]], [a if a is not None else b, b if b is not None else a])


def _shared_chunks(plan, parts, tunnels, box, median_seams):
    """Clip the vault and its supporting carriageways together. Keep each floor's source ID."""
    import grading
    lanes = [parts[i] for i in plan.indices]
    ids = [str(p[0]) for p in lanes]
    key = "shared:" + "+".join(sorted(ids))
    height = min(getattr(tunnels, "height", lambda _: roadmesh.TUNNEL_H)(fid) for fid in ids)
    mouths = [getattr(tunnels, "mouth", lambda _: (True, True))(fid)[::-1 if rev else 1]
              for fid,rev in zip(ids,plan.reversed)]
    def terminal_values(method, end):
        values = [getattr(tunnels, method, lambda _: (None,None))(ids[j])[end ^ plan.reversed[j]]
                  for j in plan.limits[end]]
        return [float(v) for v in values if v is not None]

    ups, caps, portals = [], [], []
    for e in (0,1):
        ups.append(max((v-grading.ROAD_LIFT for v in terminal_values("portal_ups", e)), default=None))
        caps.append(min(terminal_values("cap_m", e), default=None))
        portals.append(any(mouths[j][e] for j in plan.limits[e]))
    length = float(np.linalg.norm(np.diff(plan.mid[:,:2],axis=0),axis=1).sum())

    def floor(j, rows, ends, under):
        fid,spec = lanes[j][:2]
        base = str(fid).split("#")[0].rsplit(".",1)[0]
        ch = _chunk(_deck_look(spec), spec.width, rows[:,1])
        ch.update(fixed=True, tunnel=True, deck=True, no_tube=True, fid=base, surface_id=base+":"+str(fid),
                  shared_floor=under, floor_rows=rows.tolist(), n=rows[:,1].tolist(), tunnel_h=height,
                  end_rows=[rows[at,[0,2]].tolist() if end else None for at,end in zip((0,-1),ends)],
                  portal_keys=[f"{fid}:{e ^ int(plan.reversed[j])}" for e in (0, 1)],
                  ground_ends=ends, portal=ends, ends=roadmesh.part_ends(np.c_[lanes[j][2],lanes[j][3]]))
        return ch

    if median_seams is not None:
        for j in range(len(lanes)-1):
            axis = plan.rows[:,j,1]
            other = plan.rows[:,j+1,1]
            gap = np.linalg.norm(other[:,:2]-axis[:,:2],axis=1)-(lanes[j][1].width+lanes[j+1][1].width)/2
            median_seams.append((plan.rows[:,j,0], gap, lanes[j][1], lanes[j+1][1]))

    chunks = []
    for rows, ends in tile_rows(plan.mid, plan.rows, box):
        outer = rows[:,[-1,0],[0,2]]
        mid = outer.mean(1)
        width = np.linalg.norm(outer[:,0,:2]-outer[:,1,:2], axis=1)
        tube = _chunk(TUNNEL, width.max(), mid)
        tube.update(fixed=True, tunnel=True, tube_only=True, deck=False, surface_id=key, n=mid.tolist(),
                    outer_rows=outer.tolist(), tunnel_h=height, tunnel_len=length,
                    concrete=any(p[1].cls in CONCRETE_WALL_CLASSES for p in lanes),
                    portal=[bool(e and p) for e,p in zip(ends,portals)], portal_up=ups, cap_m=caps)
        chunks.append(tube)
        for j, tails in enumerate(plan.tails):
            terminals = [bool(e and mouth and tail is None) for e,mouth,tail in zip(ends,mouths[j],tails)]
            chunks.append(floor(j, rows[:,j], terminals, True))
    for j, tails in enumerate(plan.tails):
        for end, tail in enumerate(tails):
            if tail is None:
                continue
            for rows, ends in tile_rows(tail[:,1], tail, box):
                terminals = [bool(e==end and at and mouths[j][e]) for e,at in enumerate(ends)]
                chunks.append(floor(j, rows, terminals, False))
    return chunks


def _tunnel_chunks(tunnels, cells, exact, terrain_paint=True, median_seams=None):
    """The chunks of the tunnels crossing the tile box `exact`: the road surface ("deck", "tunnel": the tube is
    built around it, roadmesh.tunnel) and its lines, every one "fixed" at the floor's heights; a surface chunk
    ending at its part's end carries "portal": [start is one, end is one]. Twin tunnels (twin_tunnels): their surfaces
    are floors without a tube ("no_tube"), and the shared vault and both shoulders use those same outer floor rows. Their heights: the floor's, ROAD_LIFT over its grading profile."""
    import grading
    import roadmesh
    out = []
    if getattr(tunnels, "open_parts", None) is not None:
        for fid, spec, xy, z, lon in tunnels.open_parts(cells, exact):
            if not np.isfinite(z).all():
                continue
            pts = np.c_[xy, z]
            # The graded ground already carries the open road's material and grip.
            lines = [] if ROADS_IN_GROUND or (terrain_paint and terrain_surface(spec)) else [(look_of(spec), spec.width, pts)]
            lines.extend((look, w, line) for look, w, line in extras(spec, pts, lon)
                         if look["m"] not in (SIDEWALK["m"], GUTTER["m"], EDGE_DECAL["m"]))
            for look, w, line in lines:
                for piece in clip_polyline(line, *exact):
                    for c in split(densify(simplify(piece))):
                        if len(c) >= 2:
                            out.append(_chunk(look, w, c))
    parts = [p for p in tunnels.parts(cells, exact) if np.isfinite(p[3]).all()]
    banks = [_tunnel_bank(tunnels, xy, fid) for fid, _, xy, _, _ in parts]
    common = continuations([(np.c_[xy, z + grading.ROAD_LIFT], spec.width/2, bank)
                            for (_, spec, xy, z, _), bank in zip(parts, banks)])
    jobs = []                                   # (fid, its ends, [(look, width, line)])
    lifted = [(fid,spec,xy,np.asarray(z)+grading.ROAD_LIFT,lon) for fid,spec,xy,z,lon in parts]
    twins = twin_tunnels(lifted, banks, common)
    twinned = {i for plan in twins for i in plan.indices}
    for plan in twins:
        out.extend(_shared_chunks(plan, lifted, tunnels, exact, median_seams))
    for n, (fid, spec, xy, z, lon) in enumerate(parts):
        pts = np.c_[xy, np.asarray(z, np.float64) + grading.ROAD_LIFT]
        look = _deck_look(spec)
        mouths = tunnels.mouth(fid) if hasattr(tunnels, "mouth") else (True, True)
        bank = banks[n]
        matched = [common.get((n, e)) for e in (0, 1)]
        floor = {**look, "deck": True, "tunnel": True, "mouths": mouths, "connected": matched,
                 "no_tube": n in twinned, "floor_bank": bank}
        lines = [] if n in twinned else [(floor, spec.width, pts)]
        for look, w, line in extras(spec, pts, lon):
            if look["m"] not in (SIDEWALK["m"], GUTTER["m"], EDGE_DECAL["m"]):     # (no ground beside a deck)
                lines.append((look, w, line))
        jobs.append((fid, (pts[0, :2], pts[-1, :2]), lines, spec))
    for fid, ends, lines, spec in jobs:
        length = max((float(np.hypot(*np.diff(np.asarray(ln)[:, :2], axis=0).T).sum()) for _, _, ln in lines
                      if len(ln) >= 2), default=0.0)
        for look, w, line in lines:
            for piece in clip_polyline(line, *exact):
                for c in split(densify(simplify(piece, ztol=SIMPLIFY_Z_M))):
                    if len(c) >= 2:
                        ch = _chunk(look, w, c)
                        ch["fixed"] = True
                        ch["fid"] = str(fid).split("#")[0].rsplit(".", 1)[0]
                        ch["surface_id"] = ch["fid"] + ":" + str(fid)
                        if look.get("floor_bank") is not None:
                            b, _offset = _deck_tilt(line[:, :2], look["floor_bank"], c[:, :2])
                            ch["bank"] = np.round(b, 6).tolist()
                        if look.get("tunnel"):
                            if look.get("deck"):
                                ch["ends"] = roadmesh.part_ends(line)
                                ch["portal_keys"] = [f"{fid}:0", f"{fid}:1"]
                                attach_rows(ch, c, line, w / 2, look.get("floor_bank"), look["mouths"], look["connected"])
                            ch["tunnel"] = True
                            ch["deck"] = not look.get("tube_only")      # (a twin's tube: no floor, no road surface)
                            ch["tunnel_len"] = round(length, 1)             # (the whole sub-part's: sound_boxes)
                            if spec.cls in CONCRETE_WALL_CLASSES:
                                ch["concrete"] = True   # (a major road's low arch: concrete, as its cutting's walls)
                            for flag in ("no_tube", "tube_only"):
                                if look.get(flag):
                                    ch[flag] = True
                            if getattr(tunnels, "height", None) is not None:
                                ch["tunnel_h"] = tunnels.height(fid)
                            if getattr(tunnels, "portal_ups", None) is not None:
                                # (over the floor's own heights: its face's top stays where TunnelProfiles put it)
                                u0, u1 = (None if u is None else u - grading.ROAD_LIFT for u in tunnels.portal_ups(fid))
                                at = lambda p: u0 if np.hypot(*(p - ends[0])) < 0.5 else u1    # noqa: E731
                                ch["portal_up"] = [at(c[0, :2]), at(c[-1, :2])]
                            if getattr(tunnels, "cap_m", None) is not None:
                                c0, c1 = tunnels.cap_m(fid)
                                if c0 is not None or c1 is not None:
                                    atc = lambda p: c0 if np.hypot(*(p - ends[0])) < 0.5 else c1    # noqa: E731
                                    ch["cap_m"] = [atc(c[0, :2]), atc(c[-1, :2])]
                            m0, m1 = tunnels.mouth(fid) if getattr(tunnels, "mouth", None) is not None else (True, True)
                            isp = lambda p: bool((np.hypot(*(p - ends[0])) < 0.5 and m0) or      # noqa: E731
                                                 (np.hypot(*(p - ends[1])) < 0.5 and m1))
                            ch["portal"] = [isp(c[at, :2]) and not (look.get("connected", [None,None])[e]
                                                and np.allclose(c[at], line[at], atol=1e-8, rtol=0))
                                                for e, at in enumerate((0, -1))]
                        out.append(ch)
    return out
