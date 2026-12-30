"""_Planner: all plans of a region, their bridges, tunnels and junctions."""
import math
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import numpy as np

import mapcells
import roads as roadsmod

from .settings import (
    ABUT_FILL_ON, APPROACH_ON, BETWEEN_ON, BETWEEN_WALL_CLASSES, CHAIN_ON, CLIP_MARGIN_M, COARSE_EASE_ON, COARSE_MAX_SLOPE, COARSE_MAX_STEP_M,
    COARSE_REACH_M, COARSE_SIGMA_M, CORNERS_ON, JOINT_FILL_ON, JUNCTION_SNAP_ON, JUNCTION_TAPER_M, LONG_PART_M, PLAN_SETS_MAX,
    PLAN_THREADS, RAIL_GRADE_ON, RAIL_TAG, RETRY_S, SPREAD_CELLS, TUNNEL_TAG, T_MAX,
    UNDER_ON, UNGRADED, UNGRADED_MARGIN_M, fell_back
)
from .snap import near_portal, road_rank, restore_portal_pins, settle_short_crossings, snap_junctions
from .profiles import Plan, clip_polyline, mapped_plan, plan_roads, road_id, trim_plan, tunnel_plan
from .points import PlanPack, grade_points
from .bridges import junction_ends, regrade_past_ends
from .ends import _Ends
from .approaches import _Approaches
from .abutments import _Abutments
from .tunnels import _Tunnels, apply_fork_height, approach_fork_heights, bind_paired_approaches, connect_floor, fork_arms, tunnel_boundaries

_UNSET = object()


class _Planner(_Ends, _Approaches, _Abutments, _Tunnels):
    """The road plans of one planning region (geotiles.PLAN_Z), in its frame, per map cell, made once (worker threads;
    it fetches the road cells it lacks). store: the PlanStore it belongs to (its other regions, its settings)."""

    def __init__(self, frame, mapdata, elev, widths=None, store=None, region=None):
        self.frame, self.md, self.elev, self.widths = frame, mapdata, elev, widths
        self.store, self.region = store, region
        self.cells = {}
        self.failed = {}        # cell key -> monotonic time of the last failed fetch
        self.lock = threading.Lock()
        self.key_locks = {}     # cell key -> Lock: one thread plans a cell, the others wait for it
        self.covers = {}        # cell key -> XY outlines of the vaults
        self.keeps = {}         # cell key -> [(xy (k, 2), half width)]: the UNGRADED roads' carriageways
        self.opens = {}         # cell key -> [(xy (k, 2), Spec)]: the tunnels' open sections (roads in the open)

    # the store's settings (set on the anchors' Graders after they are made): shared: plancache.PlanCache (the cells'
    # plans shared with the server's other processes); wet(lat, lon) -> water depth (m): tunnels under water are left
    # out, as roads.TunnelProfiles leaves them (their "open" sections graded a dam across the river: the Maastunnel's
    # bed raised from -6 m to -0.4 m); dem: its urgent lane (_plan_missing)
    def _store_attr(name):
        def get(self):
            own = self.__dict__.get("_own_" + name, _UNSET)
            if own is not _UNSET:
                return own
            return getattr(getattr(self, "store", None), name, None)

        def put(self, v):           # (a planner of its own: tests)
            self.__dict__["_own_" + name] = v
        return property(get, put)
    shared = _store_attr("shared")
    wet = _store_attr("wet")
    urban = _store_attr("urban")
    dem = _store_attr("dem")
    del _store_attr

    def _foreign(self, key):
        """The planner of cell key's region when it is not this one's (None: this one plans it)."""
        if self.store is None:
            return None
        import geotiles
        r = geotiles.region_of_cell(key)
        return None if r == self.region else self.store.planner(r)

    def _import(self, src, key):
        """Cell key planned by src (another region's planner), its vertices mapped exactly into this frame."""
        plans = src._cell_plans(key)
        with src.lock:
            if key not in src.cells:            # (its fetch failed: asked again later)
                return []
            keeps, covers, opens = src.keeps.get(key, []), src.covers.get(key, []), src.opens.get(key, [])
        import geotiles

        def m(xy):
            return geotiles.world_xy_map(src.frame, self.frame, xy)
        got = ([(fid, mapped_plan(p, m)) for fid, p in plans], [(m(xy), hw) for xy, hw in keeps],
               [m(outline) for outline in covers], [(m(xy), sp) for xy, sp in opens])
        with self.lock:
            self.cells.setdefault(key, got[0])
            self.keeps.setdefault(key, got[1])
            self.covers.setdefault(key, got[2])
            self.opens.setdefault(key, got[3])
            return self.cells[key]

    def _cell_plans(self, key):
        with self.lock:
            got = self.cells.get(key)
            kl = self.key_locks.setdefault(key, threading.Lock())
        if got is not None:
            return got
        src = self._foreign(key)
        if src is not None:
            with kl:
                return self._import(src, key)
        with kl:
            return self._plan_cell(key)

    def _plan_cell(self, key):
        with self.lock:
            got = self.cells.get(key)
            failed = self.failed.get(key)
        if got is not None:
            return got
        if failed is not None and time.monotonic() - failed < RETRY_S:
            return []               # offline: no block waits on the same failing fetch again
        shared, mine = (self.shared.claim(key) if self.shared is not None else (None, False))
        try:
            import revisit
            f0 = revisit.faults()
            got = shared if shared is not None else self._make_cell(key)
            if got is None:
                return []
            if mine:        # (kept for later visits too when complete: nothing it read failed or was missing)
                sound = revisit.faults() == f0
                self.shared.store(key, *got, persist=sound, fault=not sound)
        finally:
            if mine:
                self.shared.release(key)
        plans, keeps, covers, opens = got
        with self.lock:
            self.cells.setdefault(key, plans)
            self.keeps.setdefault(key, keeps)
            self.covers.setdefault(key, covers)
            self.opens.setdefault(key, opens)
            return self.cells[key]

    def _walls(self, key, *, strict=False):
        """The mapped walls of cell key (BETWEEN_WALL_CLASSES) as lines (k, 2) in the frame; [] when none, or when they
        could not be read (the walls between two roads at two levels then come from the ground alone:
        profiles._between_cuts)."""
        try:
            f = self.md.cell(key, layers=("infrastructure",), kind="demand").layers.get("infrastructure")
        except Exception as e:
            fell_back("grading: walls of %s: %s: %s", key, type(e).__name__, e)
            return None if strict else []
        if strict and (f is None or getattr(f, "_bnge_fault", None) is not None):
            return None
        cls = None if f is None else f.attrs.get("class")
        if cls is None or not len(f.kind):
            return []
        out = []
        for i in np.flatnonzero(np.isin(np.asarray(cls).astype(str), BETWEEN_WALL_CLASSES)):
            for part in f.parts(int(i)):
                for ring in part:
                    if len(ring) >= 2:
                        e, n, _ = self.frame.geodetic_to_enu(ring[:, 1], ring[:, 0], 0.0)
                        out.append(np.stack([np.asarray(e), np.asarray(n)], axis=1))
        return out

    def _make_cell(self, key, forks_only=False):
        """(plans, keeps, covers, opens) of key. forks_only: its mapped fork heights before trimming the arms."""
        try:
            feats = self.md.cell(key, layers=("roads",), kind="demand").layers.get("roads")
        except Exception as e:      # no road data: ungraded (asked again after RETRY_S)
            fell_back("grading: roads of %s: %s: %s", key, type(e).__name__, e)
            with self.lock:
                self.failed[key] = time.monotonic()
            return None
        plans = []
        if feats is not None and len(feats):
            specs = roadsmod.road_specs(feats, self.urban, self.widths)
            parts, ids, clipped = [], [], []
            box = self._clip_box(key)
            keeps = []
            for i in range(len(feats)):
                if specs[i] is not None and specs[i].cls in UNGRADED:
                    for ring in roadsmod.ground_parts(feats, i, self.urban, self.widths):
                        e, n, _ = self.frame.geodetic_to_enu(ring[:, 1], ring[:, 0], 0.0)
                        keeps.append((np.stack([np.asarray(e), np.asarray(n)], axis=1),
                                      specs[i].width / 2 + UNGRADED_MARGIN_M))
                    continue
                if specs[i] is None:
                    continue
                for ring in roadsmod.ground_parts(feats, i, self.urban, self.widths):     # not bridges / tunnels
                    pieces = self._near_cell(np.asarray(ring, np.float64), box)
                    for r in pieces:
                        parts.append((r, specs[i]))
                        ids.append(str(feats.ids[i]))
                        clipped.append(len(pieces) > 1 or r is not ring)
            pspecs = []
            abut = under = ends_xy = None
            if (ABUT_FILL_ON or APPROACH_ON) and parts:
                try:
                    pe = np.array([[r[0], r[-1]] for r, _sp in parts], np.float64).reshape(-1, 2)
                    e, n, _ = self.frame.geodetic_to_enu(pe[:, 1], pe[:, 0], 0.0)
                    ends_xy = np.stack([np.asarray(e), np.asarray(n)], axis=1)
                    abut = self._abut_ends(key, ends_xy).reshape(-1, 2)
                    if abut.any():          # (an end joining a road going on: no approach, APPROACH_TOUCH_M)
                        abut &= ~junction_ends(self._enu_lines([r for r, _sp in parts]), ids, abut)
                    # the ends onto a single bridge part
                    under = self._simple_abuts(np.stack([np.asarray(e), np.asarray(n)], axis=1),
                                               abut.ravel()).reshape(-1, 2)
                except Exception as e:      # no fills rather than no grading
                    fell_back("grading: abutments of %s: %s: %s", key, type(e).__name__, e)
            margin = CLIP_MARGIN_M if forks_only else 0.
            secs = self._tunnel_sections(feats, key, margin)
            lows, portals, neighbours = {}, {}, set()
            if parts:
                try:
                    lows = self._portal_lows(parts, key, portals, neighbours)
                except Exception as e:      # the approaches as the ground has them rather than no grading
                    fell_back("grading: tunnel approaches of %s: %s: %s", key, type(e).__name__, e)
            nearby_sections = list(secs)
            for other in sorted(neighbours, key=str):
                features = self.md.cell(other, layers=("roads",), kind="demand").layers.get("roads")
                if features is not None:
                    nearby_sections.extend(self._tunnel_sections(features, key, margin))
            unique_sections = {s[0]: s for s in nearby_sections if s[4]}
            ends, covers = tunnel_boundaries(unique_sections.values())
            if forks_only and not ends:
                return {}
            ext = pins = free = onto = None
            if CHAIN_ON and parts:
                try:
                    self._chain_cands(key, feats, specs)        # (this cell's own: its specs are at hand)
                    ext = self._height_extensions(parts, ids, lows)
                    onto = self._onto_bridge(ext)
                    pins = self._pins(parts, ids, ext, lows)
                except Exception as e:      # each part smoothed alone rather than no grading
                    fell_back("grading: road chains of %s: %s: %s", key, type(e).__name__, e)
            if ext is not None:
                try:
                    free = self._free_ends(parts, ids, ext)
                except Exception as e:      # blended as equals rather than no grading
                    fell_back("grading: free ends of %s: %s: %s", key, type(e).__name__, e)
            floor_pins = []
            pclip = []
            pparts = []                         # (fid, spec, lon/lat ring) of each plan (roadcorners.grade_rows)
            coarse = COARSE_EASE_ON and self._coarse(key)
            fine = self._fine(key)
            across = None
            # (on any elevation: on the coarse model each bank filled on its own left the Transfăgărășan's 10 m deck at
            # 21173 m between ends 4.3 m apart against their grades, the deck laid between them at 74 %)
            if JOINT_FILL_ON and ABUT_FILL_ON and under is not None and under.any():
                try:
                    across = self._joint_fills(ends_xy, under)
                except Exception as e:      # each bank its own fill rather than no grading
                    fell_back("grading: joint banks of %s: %s: %s", key, type(e).__name__, e)
            for j, (fid, part, cl, p) in enumerate(zip(ids, parts, clipped,
                                                       plan_roads(self.frame, parts, self.elev, abut, ext, pins,
                                                                  coarse=coarse, fine=fine, under=under,
                                                                  obs=self._obs(key), portal_lows=lows, ids=ids, onto=onto, portals=portals,
                                                                  across=across,
                                                                  walls=(lambda: self._walls(key)) if BETWEEN_ON
                                                                  else None))):
                if p is not None:
                    p.rid = road_id(fid)
                    if free is not None:
                        p.free = free[j]
                    connect_floor(p, fid, ends, lows.get(fid))
                    floor_pins.append([p.z[at] if p.portals[at] is not None else None for at in (0, -1)])
                    plans.append((fid, p))
                    pspecs.append(part[1])
                    pclip.append(cl)
                    pparts.append((fid, part[1], part[0]))
            if JUNCTION_SNAP_ON and plans:
                try:
                    snap_junctions([p for _f, p in plans], pspecs)
                except Exception as e:      # blended as before rather than no grading
                    fell_back("grading: junctions of %s: %s: %s", key, type(e).__name__, e)
            if COARSE_EASE_ON and plans:
                try:
                    self._ease_coarse(key, plans, pspecs)
                except Exception as e:      # as they were rather than no grading
                    fell_back("grading: coarse easing of %s: %s: %s", key, type(e).__name__, e)
            if APPROACH_ON and plans:
                try:
                    self._lift_approaches(key, plans, pspecs)
                except Exception as e:      # ungraded approaches rather than no grading
                    fell_back("grading: approaches of %s: %s: %s", key, type(e).__name__, e)
            if UNDER_ON and plans:
                try:
                    self._lower_underpasses(key, plans)
                except Exception as e:      # as the data has it rather than no grading
                    fell_back("grading: underpasses of %s: %s: %s", key, type(e).__name__, e)
            if JUNCTION_SNAP_ON and plans and (APPROACH_ON or UNDER_ON):
                # the side roads again, at their roads' heights after the approaches' lifts and the underpasses' dips
                # (snapped before them, every alley along Baltimore's Haven Street stood up to 3.5 m over the street
                # the dip had lowered: a hump at each)
                try:
                    snap_junctions([p for _f, p in plans], pspecs)
                except Exception as e:
                    fell_back("grading: junctions after the dips of %s: %s: %s", key, type(e).__name__, e)
            if JUNCTION_SNAP_ON and plans:
                settle_short_crossings(feats, plans, pspecs, self.frame)
                # Map coverage resolution is not an accuracy guarantee. Require
                # stronger geometric evidence on fine or unknown elevation.
                if not forks_only and any(sp.cls == "service" and sp.urban for sp in pspecs):
                    try:
                        from .v81_access import repair_connected_accesses
                        from .settings import log
                        stats = {}
                        coarse_source = self._coarse(key)
                        repaired = repair_connected_accesses(feats, plans, pspecs, self.frame,
                            self._walls(key, strict=True), coarse=coarse_source, stats=stats)
                        log.info("grading: access audit %s coarse=%s repaired=%d %s", key, coarse_source, repaired, stats)
                        import buildtrace
                        buildtrace.note("access_audit", str(key), f"coarse={coarse_source} repaired={repaired} {stats}")
                    except Exception as e:
                        fell_back("grading: mapped access repair of %s: %s: %s", key, type(e).__name__, e)
            # Junction smoothing and underpass grading can also move a pinned end. Reapply the
            # chain's absolute altitude at the mapped node before trimming plans to their cell.
            for (fid, plan), (_, _, ring), pins_at_floor in zip(plans, pparts, floor_pins):
                heights = [pins_at_floor[at] if pins_at_floor[at] is not None
                           else portals.get((fid, tuple(ring[at][:2]))) for at in (0, -1)]
                restore_portal_pins(plan, heights)
            if JUNCTION_SNAP_ON and plans:
                locations = {}
                arms = fork_arms(feats, pparts, [p for _, p in plans], locations)
                facts = approach_fork_heights(arms, self._obs(key)) if ends else {}
                if forks_only:
                    return facts
                self._join_forks(key, arms, locations, facts)
                bind_paired_approaches(self.frame, feats, specs, plans)
            if CORNERS_ON and plans:
                # the rounded corners of curbless junctions (roadcorners.py): the ground under each graded to its roads'
                # solved heights (trimmed to the cell's box with the roads' plans below)
                try:
                    import roadcorners
                    rings = roadcorners.ring_ids(feats)
                    crows, heights = roadcorners.grade_rows(pparts, [p for _f, p in plans], self.frame, rings)
                    corner_plans = roadcorners.grade(crows, rings, self._clip_box(key, 0.0), heights)
                    plans.extend(corner_plans)
                    pclip.extend([True] * len(corner_plans))
                except Exception as e:      # the roads' own grading rather than none
                    fell_back("grading: road corners of %s: %s: %s", key, type(e).__name__, e)
            # a long road's piece (planned with CLIP_MARGIN_M of the road either side for its profile) kept only within
            # the cell's own box: every stretch of road in one cell's plans, once (overlapping pieces from neighbouring
            # cells counted a road up to 9 times, and every batch of points graded differently: patches of ground
            # through the Stelvio's asphalt's 2.5 m step at a bridge end in Meppen)
            own = self._clip_box(key, 0.0)
            sub = feats.attrs.get("subtype")
            if RAIL_GRADE_ON and own is not None and sub is not None and (np.asarray(sub).astype(str) == "rail").any():
                try:            # the railways' bed lines (railways.grade_plans): cuttings and embankments for the track
                    import railways     # (the cells around only where this one has a line: their fetches cost)
                    rcells = [self.md.cell(k, layers=("roads",), kind="demand").layers.get("roads")
                              for k in railways.cells_near(self.frame, own)]
                    for fid, xy, z in railways.grade_plans(self.frame, rcells, own, self.elev):
                        p = Plan(xy, z, railways.GRADE_HALF_M)
                        p.rid = road_id(RAIL_TAG + fid)
                        plans.append((RAIL_TAG + fid, p))
                        pclip.append(True)
                except Exception as e:      # no rail grading rather than no grading
                    fell_back("grading: railways of %s: %s: %s", key, type(e).__name__, e)
            # every plan only within the cell's own box, so each stretch of road is planned by one cell (its dips
            # made with every road around: _lower_underpasses); the tunnels' ends graded as before, a part shorter
            # than LONG_PART_M by all of it (TunnelProfiles.ends grades them by the roads' plans alone)
            if own is not None:
                quad = self._clip_quad(key)
                plans = [(fid, piece) for fid, plan in plans for piece in trim_plan(plan, own if quad is None else quad)]
            for fid, spec, xy, z, kind in secs:
                if kind == 0:
                    plan = tunnel_plan(xy, z, spec)
                    owner = fid.split("#")[0].rsplit(".", 1)[0]
                    plan.abut = self._open_deck_ends(owner, xy)
                    connect_floor(plan, owner, ends, None)
                    plans.append((fid + TUNNEL_TAG, plan))
            opens = [(xy, spec) for _f, spec, xy, _z, k in secs if k == 0]
        else:
            covers, opens, keeps = [], [], []
        return {} if forks_only else (plans, keeps, covers, opens)

    def _fork_candidates(self, key):
        """Mapped fork IDs with an incident road that can reach a bore. Uses the unsolved map geometry."""
        parts = self._chain_cands(key)
        if not parts:
            return set()
        xy = np.array([p[0][at] for p in parts for at in (0, -1)])
        ll = np.array([p[3][at] for p in parts for at in (0, -1)])
        box = self._clip_box(key)
        if box is not None:
            x, y = xy.T
            ll = ll[(x >= box[0]) & (x <= box[2]) & (y >= box[1]) & (y <= box[3])]
        keys = {key, *mapcells.cells_of(ll[:, 1], ll[:, 0])}
        tubes = {(fid, j): ends for k in keys for fid, j, _, _, ends in self._tunnels_of(k)}
        if not tubes:
            return set()
        # connect_floor binds a ground part of the bore's own feature or a
        # surveyed/planned approach. The latter must meet a mapped tube end
        # (portal_roads allows the tube to extend past that ground-road end).
        reach = roadsmod.PORTAL_EXTEND_MAX_M + roadsmod.APPROACH_JOIN_M
        near = np.zeros(len(xy), bool)
        for tip in np.concatenate(list(tubes.values())):
            near |= np.square(xy - tip).sum(axis=1) <= reach**2
        nearby_ids = {fid for fid, _ in tubes}
        nearby_ids.update(parts[i][5] for i in np.flatnonzero(near.reshape(-1, 2).any(axis=1)))
        feats = self.md.cell(key, layers=("roads",), kind="demand").layers.get("roads")
        connectors = feats.rules.get("connectors") if feats is not None else None
        if connectors is None:
            return set()
        by_node = {}
        ground = {p[5] for p in parts if p[4].kind in roadsmod.BUILT}
        ends = (connectors.start == 0.) | (connectors.start == 1.)
        for node, fid in zip(connectors.value[ends].tolist(), feats.ids[connectors.feature[ends]].tolist()):
            if fid in ground:
                by_node.setdefault(node, set()).add(fid)
        return {node for node, ids in by_node.items() if len(ids) >= 3 and not ids.isdisjoint(nearby_ids)}

    def _join_forks(self, key, arms, locations, facts):
        """Apply each node cell's fork decision, even on a neighbour's solitary incoming road."""
        import revisit
        box = self._clip_box(key, 0.)
        memo = self.__dict__.setdefault("_fork_height_memo", {})
        candidates = self.__dict__.setdefault("_fork_candidate_memo", {})
        for node, rows in arms.items():
            fact = facts.get(node)
            if box is not None:
                plan, at, _ = rows[0]
                x, y = plan.xy[at]
                inset = min(x-box[0], y-box[1], box[2]-x, box[3]-y)
                if inset < -JUNCTION_TAPER_M:
                    continue
                if inset <= JUNCTION_TAPER_M:
                    lon, lat = locations[node]
                    owner = mapcells.cell_of(lat, lon)
                    with self.lock:
                        canonical = memo.get(owner)
                    if canonical is None:
                        # The node cell contains all incident map features. Solve it
                        # once with its adjacent portals in reach, without recursively
                        # asking other cells for their nodes.
                        f0 = revisit.faults()
                        try:
                            planner = self._foreign(owner) or self
                            with self.lock:
                                possible = candidates.get(owner)
                            if possible is None:
                                possible = planner._fork_candidates(owner)
                                if revisit.faults() == f0:
                                    with self.lock:
                                        candidates[owner] = possible
                            if node not in possible:
                                continue
                            canonical = planner._make_cell(owner, forks_only=True)
                        except Exception as e:
                            fell_back("grading: portal forks of %s: %s: %s", owner, type(e).__name__, e)
                            continue
                        if canonical is None:
                            continue
                        if revisit.faults() == f0:
                            with self.lock:
                                memo[owner] = canonical
                    fact = canonical.get(node)
            if fact is not None:
                apply_fork_height(rows, fact)

    def _clip_quad(self, key):
        """The cell's quad (4, 2: its corners SW, SE, NE, NW at h = 0) in the frame, or None for a key without bounds:
        the cells' own pieces of the plans (trim_plan), each place in one cell's whatever the frame."""
        if not hasattr(key, "bounds"):
            return None
        lon0, lat0, lon1, lat1 = key.bounds()
        e, n, _ = self.frame.geodetic_to_enu(np.array([lat0, lat0, lat1, lat1]), np.array([lon0, lon1, lon1, lon0]),
                                             0.0)
        return np.stack([np.asarray(e, np.float64), np.asarray(n, np.float64)], axis=1)

    def _clip_box(self, key, margin=CLIP_MARGIN_M):
        """The cell's box in the frame (east / north), margin wider each side; None for a key without bounds."""
        if not hasattr(key, "bounds"):
            return None
        lon0, lat0, lon1, lat1 = key.bounds()
        e, n, _ = self.frame.geodetic_to_enu(np.array([lat0, lat0, lat1, lat1]), np.array([lon0, lon1, lon0, lon1]),
                                             0.0)
        e, n = np.asarray(e), np.asarray(n)
        m = margin
        return float(e.min()) - m, float(n.min()) - m, float(e.max()) + m, float(n.max()) + m

    def _near_cell(self, ring, box):
        """A road part (lon/lat ring) as planned for a cell: as it is, or, longer than LONG_PART_M, the pieces of it
        within the cell's box (each its own plan). A cell's plans sampled the ground along every road through it
        to its ends: on the Bonneville salt flats, tracks one segment 27 km long, ~2,500 DEM tiles for one road
        tile's four cells. The profile's smoothing (SIGMA_M) reaches a few tens of metres: the plan
        within the cell is the same."""
        if box is None or len(ring) < 2:
            return [ring]
        e, n, _ = self.frame.geodetic_to_enu(ring[:, 1], ring[:, 0], 0.0)
        xy = np.stack([np.asarray(e, np.float64), np.asarray(n, np.float64)], axis=1)
        if float(np.hypot(*np.diff(xy, axis=0).T).sum()) <= LONG_PART_M:
            return [ring]
        out = []
        for run in clip_polyline(xy, box):
            la, lo, _ = self.frame.enu_to_geodetic(run[:, 0], run[:, 1], 0.0)
            out.append(np.stack([np.asarray(lo, np.float64), np.asarray(la, np.float64)], axis=1))
        return out

    def _obs(self, key, lonlat=None):
        """Ground-road observations in IGN coverage and on coarse terrain elsewhere."""
        import roadz
        prov = roadz.PROVIDER
        if prov is None or not prov.enabled:
            return None
        if not (self._coarse(key) if key is not None else self._coarse_ll(lonlat)):
            if key is not None:
                west, south, east, north = key.bounds()
                lon, lat = (west + east) / 2, (south + north) / 2
            else:
                lon, lat = lonlat[len(lonlat) // 2][:2]
            if "ign" not in roadz.sources_at(lat, lon, False):
                return None

        def obs(xy, spec):
            try:
                return prov.observed(self.frame, xy, spec.width / 2, 0)
            except Exception as e:      # the DEM's rather than no grading
                fell_back("grading: measured road heights: %s: %s", type(e).__name__, e)
                return None
        return obs


    def _coarse(self, key):
        """Is cell key's elevation only the coarse global model (dem.coarse_at its centre)? False without a DEM."""
        dem = getattr(self, "dem", None) or getattr(self.md, "dem", None)
        if dem is None or not hasattr(dem, "coarse_at"):
            return False
        lon0, lat0, lon1, lat1 = key.bounds()
        try:
            return bool(dem.coarse_at((lat0 + lat1) / 2, (lon0 + lon1) / 2))
        except Exception:
            return False

    def _fine(self, key):
        """Is cell key's elevation known to be fine (a DEM that tells coarse_at, not coarse there)?"""
        dem = getattr(self, "dem", None) or getattr(self.md, "dem", None)
        return dem is not None and hasattr(dem, "coarse_at") and not self._coarse(key)

    def _fine_ll(self, lonlat):
        """_fine at the middle of a part's (lon, lat) points, as _coarse_ll."""
        dem = getattr(self, "dem", None) or getattr(self.md, "dem", None)
        return dem is not None and hasattr(dem, "coarse_at") and not self._coarse_ll(lonlat)

    def _coarse_ll(self, lonlat):
        """dem.coarse_at the middle of a part's (lon, lat) points (the pins' and chains' own plans sample as the cell's)."""
        dem = getattr(self, "dem", None) or getattr(self.md, "dem", None)
        if dem is None or not hasattr(dem, "coarse_at") or not len(lonlat):
            return False
        lon, lat = np.asarray(lonlat, np.float64)[len(lonlat) // 2][:2]
        try:
            return bool(dem.coarse_at(float(lat), float(lon)))
        except Exception:
            return False

    def _ease_coarse(self, key, plans, pspecs):
        """COARSE_* above: the cell's plans eased together where its elevation is coarse (in place)."""
        if not self._coarse(key):
            return
        ps = [p for _f, p in plans]
        if len(ps) < 2:
            return
        import fast
        fast.require(94, "ease_coarse")
        off = np.r_[0, np.cumsum([len(p.xy) for p in ps])].astype(np.int64)
        xy = np.ascontiguousarray(np.concatenate([np.asarray(p.xy, np.float64)[:, :2] for p in ps]))
        z = np.ascontiguousarray(np.concatenate([np.asarray(p.z, np.float64) for p in ps]))
        rank = np.array([road_rank(sp) for sp in pspecs], np.int64)
        half = np.array([p.road_half for p in ps], np.float64)
        take = np.array([not any(p.abut) for p in ps], np.uint8)
        extra = {}
        if any(any(edge is not None for edge in p.portals) for p in ps):
            fast.require(127, "ease_coarse at tunnel approaches")
            extra["isolated"] = np.concatenate([near_portal(p, p.xy) for p in ps])
        out = fast._ef.ease_coarse(xy, z, off, rank, half, take, COARSE_REACH_M, COARSE_MAX_STEP_M, COARSE_MAX_SLOPE,
                                   COARSE_SIGMA_M, **extra)
        for j, p in enumerate(ps):
            p.z = np.asarray(out[off[j]:off[j + 1]], np.float64)


    def planned(self, key):
        """True once cell key's plans exist (made, or failed recently)."""
        src = self._foreign(key)
        if src is not None:
            return src.planned(key)
        with self.lock:
            f = self.failed.get(key)
            return key in self.cells or (f is not None and time.monotonic() - f < RETRY_S)

    def warm(self, key):
        """Make cell key's plans now (worker threads: the lookahead ahead of the player)."""
        self._cell_plans(key)

    def _plan_missing(self, keys):
        """The cells of keys not planned yet, planned at once on up to PLAN_THREADS threads (their map data and
        elevation downloads overlap: a fresh place's first block planned its 3-4 cells one after another, 27-35 s of
        its wait); the caller's urgent elevation lane (a teleport's first block) carried over."""
        with self.lock:
            missing = [k for k in keys if k not in self.cells]
        if len(missing) < 2:
            return
        dem = getattr(self, "dem", None)
        urgent = dem is not None and getattr(dem, "is_urgent", lambda: False)()

        def one(k):
            if urgent:
                with dem.urgent():
                    return self._cell_plans(k)
            return self._cell_plans(k)
        with ThreadPoolExecutor(min(len(missing), PLAN_THREADS), thread_name_prefix="plans") as ex:
            list(ex.map(one, missing))

    def plans(self, lat, lon, roads_only=False):
        """The Plans touching the points' area (each road once); roads_only: not the tunnels' (TUNNEL_TAG)."""
        return self._plan_set(self._keys(lat, lon), roads_only)[0]

    @staticmethod
    def _keys(lat, lon):
        """The map cells whose plans can reach the points."""
        lat = np.asarray(lat, np.float64)
        lon = np.asarray(lon, np.float64)
        pad = (T_MAX + 40.0) / 111320.0
        padlon = pad / max(0.05, math.cos(math.radians(float(np.mean(lat)))))
        keys = mapcells.cells_for_points(lat, lon, pad, padlon)
        if len(keys) > SPREAD_CELLS:        # points far apart: only the cells around them
            keys = mapcells.cells_near_points(lat, lon, pad, padlon)
        return keys

    def _plan_set(self, keys, roads_only):
        """(plans, PlanPack of them) of the cells keys: each road once, in the order of their keys. Remembered once all
        the cells are planned (a road tile asks for the same few cells' plans dozens of times: merging them cost a
        Canton tile set ~1.6 s)."""
        self._plan_missing(keys)
        mk = (tuple(sorted(str(k) for k in keys)), bool(roads_only))
        memo = self.__dict__.setdefault("_plan_sets", {})
        with self.lock:
            hit = memo.get(mk)
        if hit is not None:
            return hit
        got = {}
        for key in keys:
            for fid_part, p in self._cell_plans(key):
                if roads_only and TUNNEL_TAG in fid_part:
                    continue
                got.setdefault((fid_part, float(p.xy[0, 0]), float(p.xy[0, 1])), p)
        # in the order of their keys: grade_points' sums run in plan order, so every caller (the block, a road
        # tile, a far tile) gets the same heights at a point whatever other cells its points reached
        plans = [got[k] for k in sorted(got)]
        with self.lock:
            covers = [ring for key in keys for ring in self.covers.get(key, ())]
        out = (plans, PlanPack(plans, covers))
        with self.lock:
            if all(k in self.cells for k in keys):      # (not while a cell's fetch failed: it is asked again)
                if len(memo) >= PLAN_SETS_MAX:
                    memo.pop(next(iter(memo)))
                memo[mk] = out
        return out

    def apply(self, lat, lon, base, lift=0.0, roads_only=False, planned_only=False, upper=False):
        """base (the ungraded heights at the points) graded under the roads. Same shape as base.
        lift: m added under the roads (tapering with the grading's weight): the physics block and the
        road mesh use ROAD_LIFT, the visible ground tiles 0, so the road mesh lies exactly on the
        ground the tyres touch while the visible ground stays a little below it (no z-fighting;
        the user saw the tyres sink into a road mesh lifted above the physics ground).
        planned_only: graded only under the cells planned already (none planned here: the AI graph's wide window, whose
        planning held a Windows PC's road processes for minutes)."""
        lat = np.asarray(lat, np.float64)
        lon = np.asarray(lon, np.float64)
        base = np.asarray(base, np.float64)
        shape = base.shape
        if base.size == 0:
            return base
        keys = self._keys(lat, lon)
        if planned_only:
            with self.lock:
                have = {k for k in keys if k in self.cells}
            for k in keys:              # (a neighbouring region's, planned there: read in)
                src = None if k in have else self._foreign(k)
                if src is not None:
                    with src.lock:
                        if k in src.cells:
                            have.add(k)
            keys = [k for k in keys if k in have]
            if not keys:
                return base
        plans, pack = self._plan_set(keys, roads_only)
        if not plans:
            return base
        e, n, _ = self.frame.geodetic_to_enu(lat.ravel(), lon.ravel(), 0.0)
        e, n = np.asarray(e), np.asarray(n)
        out = grade_points(e, n, base.ravel(), pack, lift, upper)
        out = regrade_past_ends(e, n, base.ravel(), plans, out, lift, pack, upper)
        race = self._on_kept(e, n)
        if race is not None:                # (the terrain is a racetrack's surface)
            out[race] = base.ravel()[race]
        return out.reshape(shape)

    def open_tunnels(self, lat, lon):
        """[(lat (k,), lon (k,), Spec)] of the tunnels' open sections planned near the points: roads on the ground
        that the map calls tunnels (surface.paint_roads paints them: grass grew over the open road of Central Park's
        79th Street Transverse)."""
        lat = np.asarray(lat, np.float64)
        lon = np.asarray(lon, np.float64)
        if lat.size == 0:
            return []
        for key in mapcells.cells_for_points(lat, lon):
            self._cell_plans(key)
        with self.lock:
            secs = [o for v in self.opens.values() for o in v]
        out, seen = [], set()
        for xy, spec in secs:
            k = (round(float(xy[0, 0]), 2), round(float(xy[0, 1]), 2), len(xy))
            if k in seen:
                continue
            seen.add(k)
            la, lo, _ = self.frame.enu_to_geodetic(xy[:, 0], xy[:, 1], 0.0)
            la, lo = np.asarray(la), np.asarray(lo)
            if la.max() < lat.min() - 0.001 or la.min() > lat.max() + 0.001 or \
                    lo.max() < lon.min() - 0.0015 or lo.min() > lon.max() + 0.0015:
                continue
            out.append((la, lo, spec))
        return out

    def _on_kept(self, e, n):
        """Which points lie on an UNGRADED road's carriageway (+ UNGRADED_MARGIN_M), or None."""
        with self.lock:
            zones = [z for v in self.keeps.values() for z in v]
        if not zones or not len(e):
            return None
        import fast
        fast.require(0, "over_tunnel")
        mask = np.zeros(len(e), bool)
        ee, nn = np.ascontiguousarray(e, np.float64), np.ascontiguousarray(n, np.float64)
        for xy, hw in zones:
            fast._ef.over_tunnel(mask, ee, nn, np.ascontiguousarray(xy[:, :2], np.float64), float(hw), 0.0)
        return mask if mask.any() else None

    def _over_tunnels(self, e, n):
        """Which points lie inside a covered vault's plan-view outline. Pure given the loaded cells."""
        import fast
        with self.lock:
            outlines = [ring for zones in self.covers.values() for ring in zones]
        points = np.column_stack([e, n])
        mask = np.zeros(len(points), bool)
        for ring in outlines:
            mask |= fast._ef.points_inside(ring, points)
        return mask if mask.any() else None
