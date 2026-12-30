"""Where roads meet: ranks, junction heights, carriageways side by side."""
import numpy as np

import roads as roadsmod

from .settings import (
    CHAIN_JOIN_M, COARSE_EASE_ON, JUNCTION_END_M, JUNCTION_MAX_M, JUNCTION_PARALLEL_DEG, JUNCTION_RANK, JUNCTION_REACH_M,
    JUNCTION_TAPER_M, SHOULDER_M, SIDEWALK_MARGIN_M, T_MAX
)


def road_rank(spec):
    """Higher: the road that keeps its profile at a junction (snap_junctions); a link ranks just under its class."""
    cls = spec.cls or ""
    base = cls.removesuffix("_link")
    r = JUNCTION_RANK.get(base, 0) * 2
    return r - 1 if cls != base else r


def _parallel_at(p, end, q, x, y):
    """Does Plan p's end (0 / -1) at (x, y) run within JUNCTION_PARALLEL_DEG of Plan q's nearest
    segment, either way?"""
    if len(p.xy) < 2 or len(q.xy) < 2:
        return False
    u = p.xy[1, :2] - p.xy[0, :2] if end == 0 else p.xy[-1, :2] - p.xy[-2, :2]
    a, b = q.xy[:-1, :2], q.xy[1:, :2]
    d = b - a
    ll = np.maximum((d * d).sum(1), 1e-12)
    t = np.clip(((x - a[:, 0]) * d[:, 0] + (y - a[:, 1]) * d[:, 1]) / ll, 0.0, 1.0)
    i = int(np.argmin(np.hypot(a[:, 0] + d[:, 0] * t - x, a[:, 1] + d[:, 1] * t - y)))
    c = abs(float(u @ d[i])) / max(float(np.hypot(*u)) * float(np.sqrt(ll[i])), 1e-12)
    return c >= np.cos(np.radians(JUNCTION_PARALLEL_DEG))


def _nearest_on(p, x, y):
    """(distance, height, arc position from p's nearer end) of the point of Plan p's centreline nearest (x, y)."""
    a, b = p.xy[:-1, :2], p.xy[1:, :2]
    d = b - a
    ll = np.maximum((d * d).sum(1), 1e-12)
    t = np.clip(((x - a[:, 0]) * d[:, 0] + (y - a[:, 1]) * d[:, 1]) / ll, 0.0, 1.0)
    q = a + d * t[:, None]
    dist = np.hypot(q[:, 0] - x, q[:, 1] - y)
    i = int(dist.argmin())
    seg = np.sqrt(ll)
    s = float(seg[:i].sum() + seg[i] * t[i])
    return float(dist[i]), float(p.z[i] + (p.z[i + 1] - p.z[i]) * t[i]), min(s, float(seg.sum()) - s)


def near_portal(plan, xy):
    """Points near a connected floor row, within the approach grading reach. Pure."""
    xy = np.asarray(xy)
    mask = np.zeros(xy.shape[:-1], bool)
    for edge in plan.portals:
        if edge is not None:
            reach = plan.half + T_MAX + np.linalg.norm(edge[1]-edge[0])/2
            mask |= np.linalg.norm(xy-edge.mean(0), axis=-1) <= reach
    return mask


def snap_junctions(plans, specs):
    """A side road's end at a junction takes the height of the road it joins, eased in over
    JUNCTION_TAPER_M along the side road (each road is smoothed on its own: a side road met the main road up to a metre
    off, blended over BLEND_R only: a bump at every turn-off). Plans are changed in place, the higher ranks first, so
    a residential street joining a tertiary road meets it at its already adjusted height. plans: [Plan], specs:
    their Specs."""
    order = sorted(range(len(plans)), key=lambda j: -road_rank(specs[j]))
    rank = np.array([road_rank(sp) for sp in specs])
    boxes = np.array([q.bbox for q in plans], np.float64).reshape(-1, 4)
    for j in order:
        p = plans[j]
        if len(p.xy) < 2:
            continue
        seg = np.hypot(*np.diff(p.xy[:, :2], axis=0).T)
        s = np.r_[0.0, np.cumsum(seg)]
        length = s[-1]
        dz = np.zeros(len(p.z))
        for end in (0, -1):
            if p.abut[end] or p.portals[end] is not None:
                continue            # a bridge abutment's end: the deck's height (dev)
            x, y = float(p.xy[end, 0]), float(p.xy[end, 1])
            best = None
            near = np.flatnonzero((rank >= rank[j]) & (boxes[:, 0] <= x) & (x <= boxes[:, 2]) & (boxes[:, 1] <= y)
                                  & (y <= boxes[:, 3]))
            for k in near:
                if k == j:
                    continue
                q = plans[k]
                dist, zq, from_end = _nearest_on(q, x, y)
                # At a portal only an actual adjoining endpoint shares this road's level.
                if (near_portal(q, [x, y]) or near_portal(p, [x, y])) and (
                        dist > CHAIN_JOIN_M or from_end > CHAIN_JOIN_M):
                    continue
                if dist > q.road_half + JUNCTION_REACH_M:
                    continue
                if rank[k] == rank[j] and from_end < JUNCTION_END_M:
                    continue        # the same class end to end: a road's continuation, not a junction
                # A nearby parallel road of a different class is not a junction
                # either. Retain true centreline joins (e.g. a shallow slip road).
                # This prevents a frontage road / ramp at another level being
                # pulled to the adjacent primary road merely because it is close.
                if _parallel_at(p, end, q, x, y) and (rank[k] == rank[j] or dist > CHAIN_JOIN_M):
                    continue
                if best is None or dist < best[0]:
                    best = (dist, zq)
            if best is None:
                continue
            delta = best[1] - p.z[end]
            if abs(delta) > JUNCTION_MAX_M:
                continue            # a ramp up to an overpass, or bad data: as it was
            taper = min(JUNCTION_TAPER_M, 0.5 * length)
            u = (s if end == 0 else length - s) / max(taper, 1e-6)
            dz += delta * np.where(u < 1.0, 0.5 * (1.0 + np.cos(np.pi * np.clip(u, 0.0, 1.0))), 0.0)
        # crossings (Perm: service roads crossing a primary at a shared node stood as 4-5 m walls across
        # it): where this road runs over a higher-ranked road's carriageway away from its own ends, it takes that
        # road's height there, eased in over JUNCTION_TAPER_M either side (with the coarse easing: BNE_COARSE_EASE=1)
        for k in ([] if not COARSE_EASE_ON else np.flatnonzero((rank > rank[j]) & (boxes[:, 0] <= p.bbox[2]) & (boxes[:, 2] >= p.bbox[0])
                                & (boxes[:, 1] <= p.bbox[3]) & (boxes[:, 3] >= p.bbox[1]))):
            q = plans[k]
            if len(q.xy) < 2:
                continue
            inner = np.flatnonzero((s > JUNCTION_END_M) & (s < length - JUNCTION_END_M))
            if not len(inner):
                continue
            a, b = q.xy[:-1, :2], q.xy[1:, :2]
            d = b - a
            ll = np.maximum((d * d).sum(1), 1e-12)
            P = p.xy[inner, :2]
            t = np.clip(((P[:, None, 0] - a[None, :, 0]) * d[None, :, 0] + (P[:, None, 1] - a[None, :, 1]) * d[None, :, 1])
                        / ll[None, :], 0.0, 1.0)
            dist = np.hypot(a[None, :, 0] + t * d[None, :, 0] - P[:, None, 0], a[None, :, 1] + t * d[None, :, 1] - P[:, None, 1])
            si = dist.argmin(1)
            dmin = dist[np.arange(len(inner)), si]
            hit = (dmin <= q.road_half) & ~near_portal(p, P) & ~near_portal(q, P)
            if not hit.any():
                continue
            h = int(np.argmin(np.where(hit, dmin, np.inf)))       # the crossing point (nearest the other's line)
            i_, sg = int(inner[h]), int(si[h])
            zq = float(q.z[sg] + (q.z[sg + 1] - q.z[sg]) * t[h, sg])
            delta = zq - (p.z[i_] + dz[i_])
            if abs(delta) > JUNCTION_MAX_M or abs(delta) < 0.05:
                continue
            u = np.abs(s - s[i_]) / max(min(JUNCTION_TAPER_M, 0.5 * length), 1e-6)
            dz += delta * np.where(u < 1.0, 0.5 * (1.0 + np.cos(np.pi * np.clip(u, 0.0, 1.0))), 0.0)
        if dz.any():
            p.z = p.z + dz


# The final absolute portal pin is already authoritative. If earlier grading
# moved its endpoint, restoring only a single vertex inserts a sharp step.
# Limit the added slope, preserve the opposite end and the undisturbed profile.
PORTAL_PIN_EXTRA_GRADE = .12
PORTAL_PIN_MIN_TAPER_M = 4.


def restore_portal_pins(plan, heights):
    """Restore known endpoint heights with a local cosine taper. Pure except
    for plan.z. Does not discover new portals or modify their geometry.
    Keep V7's exact endpoint semantics even if a segment is too short to
    accommodate the ideal correction; don't propagate an uncertain large lift.
    """
    z = np.asarray(plan.z, dtype=np.float64)
    if len(z) < 2:
        return
    arc = np.r_[0., np.linalg.norm(np.diff(plan.xy[:, :2], axis=0), axis=1).cumsum()]
    length = float(arc[-1])
    delta = np.zeros(len(z))
    for at, height in zip((0, -1), heights):
        if height is None or not np.isfinite(height):
            continue
        diff = float(height)-z[at]
        if not np.isfinite(diff) or abs(diff) < 1e-9:
            continue
        # Keep the existing behavior for an anomalously large difference or
        # for a structural tunnel plan; only ease a known ground approach.
        if not plan.tunnel and abs(diff) <= JUNCTION_MAX_M and length > 0.:
            desired = max(PORTAL_PIN_MIN_TAPER_M, abs(diff)*np.pi/(2*PORTAL_PIN_EXTRA_GRADE))
            reach = min(desired, JUNCTION_TAPER_M, length/2.)
            if reach > 0.:
                distance = arc if at==0 else length-arc
                u = np.clip(distance/reach,0.,1.)
                delta += diff*(.5+.5*np.cos(np.pi*u))
    plan.z = z+delta
    for at,height in zip((0,-1),heights):
        if height is not None and np.isfinite(height):
            plan.z[at] = float(height)


def settle_short_crossings(feats, plans, specs, frame):
    """Continue the through pavement across a mapped side road ending just beyond its junction."""
    nodes = feats.rules.get("connectors")
    if nodes is None:
        return
    by_id = {}
    for (fid, plan), spec in zip(plans, specs):
        by_id.setdefault(fid, []).append((plan, road_rank(spec)))
    peers = {}
    candidates = []
    for i, fid in enumerate(feats.ids):
        if fid not in by_id:
            continue
        rings = feats.parts(i)
        if len(rings) != 1 or len(rings[0]) != 1:
            continue
        ll = rings[0][0]
        if len(ll) < 2:
            continue
        inner = [(node, frac) for node, frac, _ in nodes.for_feature(i) if 0. < frac < 1.]
        for node, _ in inner:
            peers.setdefault(node, []).append(fid)
        if not inner:
            continue
        east, north, _ = frame.geodetic_to_enu(ll[:, 1], ll[:, 0], 0.)
        xy = np.column_stack((east, north))
        length = np.linalg.norm(np.diff(xy, axis=0), axis=1).sum()
        for node, frac in inner:
            if min(frac, 1. - frac) * length >= JUNCTION_END_M:
                continue
            lon, lat = roadsmod.sub_polyline(ll, frac, frac)[0, :2]
            e, n, _ = frame.geodetic_to_enu(lat, lon, 0.)
            candidates.append((fid, node, float(e), float(n), 0 if frac < .5 else -1))
    for fid, node, x, y, end in candidates:
        for tip, rank in by_id[fid]:
            if tip.tunnel or any(tip.abut) or any(row is not None for row in tip.portals):
                continue
            if np.linalg.norm(tip.xy[end] - [x, y]) > JUNCTION_END_M:
                continue
            if _nearest_on(tip, x, y)[0] > CHAIN_JOIN_M:
                continue
            neighbours = [(r, q) for other in peers[node] if other != fid for q, r in by_id[other]
                          if r > rank and not q.tunnel and _nearest_on(q, x, y)[0] < CHAIN_JOIN_M]
            if not neighbours:
                continue
            _, main = max(neighbours, key=lambda pair: (pair[0], pair[1].road_half))
            _settle_crossing_tip(tip, main, end, x, y)


def _settle_crossing_tip(tip, main, end, x, y):
    """Match the side road to the through pavement across their shared junction, easing in on its approach."""
    if near_portal(main, [x, y]) or near_portal(tip, [x, y]):
        return
    arc = np.r_[0., np.linalg.norm(np.diff(tip.xy, axis=0), axis=1).cumsum()]
    inward = arc if end == 0 else arc[-1] - arc
    # The mapped junction can lie several metres before a side road's last point.
    # Through the crossing, a steep driveway must meet the trunk across its width.
    # Beyond it the side road returns to its own profile before its other end.
    crossing = min(np.linalg.norm(tip.xy[end] - [x, y]) + main.half, arc[-1] / 2)
    reach = min(JUNCTION_TAPER_M, arc[-1] - crossing)
    if reach <= 0.:
        return
    for i in np.flatnonzero(inward < crossing + reach):
        gap, pavement, _ = _nearest_on(main, *tip.xy[i])
        if abs(tip.z[i] - pavement) > JUNCTION_MAX_M:
            continue
        fade = np.clip(max(inward[i] - crossing, gap - main.half) / reach, 0., 1.)
        tip.z[i] += (pavement - tip.z[i]) * (.5 + .5 * np.cos(np.pi * fade))


def shoulder(spec):
    """m of flat ground beyond the carriageway edge, each side. Like the core width, never from the land
    cover: a road class that gets sidewalks in towns keeps a sidewalk-wide verge everywhere."""
    if spec.kind not in roadsmod.BUILT:
        return 0.0
    if spec.cls in roadsmod.SIDEWALK_CLASSES or (spec.cls == "trunk" and (not spec.oneway
                                                                          or roadsmod._arterial(spec))):
        return spec.walk + SIDEWALK_MARGIN_M
    return SHOULDER_M


def _with_lows(obs, lows):
    """plan_roads' obs with the tunnels' approaches held at their hulls (lows: Grader._portal_lows) where no source
    measured the road (roads.approach_heights). Pure given obs."""
    if not lows:
        return obs

    def got(xy, spec):
        o = obs(xy, spec) if obs is not None else None
        low = roadsmod.approach_heights(xy, lows)
        if o is None or len(o) != len(xy):
            return low
        return np.where(np.isfinite(o), o, low)
    return got


def _twin_trimmed(secs):
    """secs ([(fid, spec, xy, z, kind)]) with the covered sections of twin tunnels (roads.twin_tunnels: side by side,
    one tube round both) cut to the stretch they share: one twin's portal a few metres deeper than the other's, the
    other's ground kept as it is over it (TUNNEL_KEEP_M wide) left the deeper one's approach on the hill there, its road
    mesh a wedge up into their shared mouth (Réunion's Route des Tamarins). Pure."""
    cov = [n for n, sec in enumerate(secs) if sec[4] and len(sec[2]) >= 2]
    if len(cov) < 2:
        return secs
    parts = [(secs[n][0], secs[n][1], np.asarray(secs[n][2], np.float64), np.asarray(secs[n][3], np.float64), 0.0)
             for n in cov]
    out = list(secs)
    for plan in roadsmod.twin_tunnels(parts):
        for j, i in enumerate(plan.indices):
            fid, spec, _, _, kind = secs[cov[i]]
            axis = plan.rows[:,j,1]
            if plan.reversed[j]:
                axis = axis[::-1]
            out[cov[i]] = (fid, spec, axis[:,:2], axis[:,2], kind)
    return out
