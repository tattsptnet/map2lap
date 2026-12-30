"""Roads near the player (roads.py) and the road surfaces (surface.paint_roads): the class / surface rules,
the polyline helpers, the tile build (clipped, simplified, chunked, deterministic), the Tracker's
send / drop / anchor-change logic, and roads painted into the material grid."""
import json
import os
import sys
import tempfile
import math
import unittest
import unittest.mock
from types import SimpleNamespace

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import geodesy  # noqa: E402
import grading  # noqa: E402
import mapgeom  # noqa: E402
import roads  # noqa: E402
import sidewalks  # noqa: E402
import surface as sf  # noqa: E402

LAT, LON = 39.2834, -76.5934
FRAME = geodesy.EnuFrame(LAT, LON, 0.0)
M_LAT = 111320.0
M_LON = 111320.0 * np.cos(np.radians(LAT))


def rules(entries, kind="text"):
    """RuleTable from [(feature, value[, start, end]), ...] (default: covering whole features)."""
    if not entries:
        return mapgeom.RuleTable(np.zeros(0, np.int32), np.zeros(0, "<U8"), np.zeros(0, np.float32), np.zeros(0, np.float32))
    f = np.array([e[0] for e in entries], np.int32)
    v = np.array([e[1] for e in entries], np.float32 if kind == "float" else "<U32")
    a = np.array([e[2] if len(e) > 2 else 0.0 for e in entries], np.float32)
    b = np.array([e[3] if len(e) > 3 else 1.0 for e in entries], np.float32)
    return mapgeom.RuleTable(f, v, a, b)


def features(lines, classes, surfaces=(), widths=(), levels=(), flags=(), ids=None, subtypes=None):
    """Features of LINE roads; lines: list of [(east m, north m), ...] around (LAT, LON)."""
    coords, part_off, ring_off, coord_off = [], [0], [0], [0]
    for ln in lines:
        for e, n in ln:
            coords.append((LON + e / M_LON, LAT + n / M_LAT))
        coord_off.append(len(coords))
        ring_off.append(len(coord_off) - 1)
        part_off.append(len(ring_off) - 1)
    n = len(lines)
    return mapgeom.Features(
        layer="roads", ids=np.array(ids or [f"id{i:03d}" for i in range(n)]), kind=np.full(n, mapgeom.LINE, np.uint8),
        part_off=np.array(part_off, np.int64), ring_off=np.array(ring_off, np.int64),
        coord_off=np.array(coord_off, np.int64), lonlat=np.array(coords, np.float64),
        attrs={"class": np.array(classes), "subtype": np.array(subtypes or ["road"] * n)},
        rules={"surface": rules(list(surfaces)), "width": rules(list(widths), "float"),
               "level": rules(list(levels), "float"), "flags": rules(list(flags))})


def flat(lat, lon):
    return np.full(np.shape(lat), 10.0)


class OffsetPolylineTest(unittest.TestCase):
    def test_inner_sidewalk_does_not_loop_inside_a_tight_bend(self):
        """A 10.6 m street plus sidewalk bends more tightly than its 6.55 m offset at Cap Corse."""
        radius = 4.0
        t = np.linspace(0.0, np.pi / 2, 41)
        arc = np.c_[radius * np.cos(t), radius * np.sin(t), np.zeros(len(t))]
        centre = np.vstack([[[radius, -12.0, 0.0]], arc, [[-12.0, radius, 0.0]]])
        self.assertEqual(len(roads.offset_polyline(centre, 6.55)), len(centre),
                         "other offset users pair points with their source line")
        spec = roads.Spec(10.6, "paved", True, "residential", False, 2.5, 0, None)
        extras = roads.extras(spec, centre, 9.35, country="FR")
        edge = next(line for look, _, line in extras if look["m"] == "sidewalk_concrete" and look["side"] == 1)

        def cross(a, b):
            return a[0] * b[1] - a[1] * b[0]

        for i in range(len(edge) - 1):
            for j in range(i + 2, len(edge) - 1):
                a, v = edge[i, :2], edge[i + 1, :2] - edge[i, :2]
                b, w = edge[j, :2], edge[j + 1, :2] - edge[j, :2]
                den = cross(v, w)
                if abs(den) < 1e-9:
                    continue
                along = cross(b - a, w) / den
                across = cross(b - a, v) / den
                self.assertFalse(1e-8 < along < 1 - 1e-8 and 1e-8 < across < 1 - 1e-8,
                                 f"the inner curb crosses itself at segments {i}, {j}")
        curb, outward = sidewalks.run_geometry(edge, 1, 2.5)
        mesh = sidewalks.Builder((0.0, 0.0, 0.0), collision=True)
        mesh.add_run(curb, outward, 2.5)
        a, ab = centre[:-1, :2], np.diff(centre[:, :2], axis=0)
        for vertices in (mesh.arrays()[0], mesh.col.arrays()[0]):
            rel = vertices[:, None, :2] - a[None]
            along = np.clip((rel * ab).sum(2) / (ab * ab).sum(1), 0.0, 1.0)
            distance = np.linalg.norm(rel - along[:, :, None] * ab, axis=2).min(1)
            self.assertGreaterEqual(distance.min(), 5.2, "the sidewalk stays outside its road's 5.3 m half width")



class WalkLevelTest(unittest.TestCase):
    def test_sidewalk_stops_at_a_wall(self):
        """A sidewalk along y = 6 at the road's level 10 m: where the ground under it climbs a wall (x 30..50) it stops."""
        run = np.c_[np.arange(0.0, 81.0, 2.0), np.full(41, 6.0), np.full(41, 10.0)]

        def elev(la, lo):
            e = (np.asarray(lo) - LON) * M_LON
            return 10.0 + 0.3 * np.sin(e / 7.0) + np.where((e > 30) & (e < 50), 4.0, 0.0)
        pieces = roads._on_level(FRAME, elev, run)
        self.assertEqual(len(pieces), 2)
        self.assertLess(pieces[0][-1, 0], 31.0)
        self.assertGreater(pieces[1][0, 0], 49.0)
        self.assertEqual(len(roads._on_level(FRAME, lambda la, lo: np.full(np.shape(la), 10.4), run)), 1)

class RulesTest(unittest.TestCase):
    def test_surface_kind(self):
        self.assertEqual(roads.surface_kind("residential", None), "paved")
        self.assertEqual(roads.surface_kind("track", None), "dirt")
        self.assertEqual(roads.surface_kind("track", "asphalt"), "paved")
        self.assertEqual(roads.surface_kind("primary", "gravel"), "gravel")
        self.assertEqual(roads.surface_kind("primary", "unpaved"), "dirt")
        # the detail after a colon (or a second value after a semicolon) does not lose the base surface: İzmir's
        # sett streets were drawn as dirt/gravel tracks
        for v in ("cobblestone:flattened", "sett:pattern", "paving_stones:30", "sett;asphalt"):
            self.assertEqual(roads.surface_kind("residential", v), "cobble", v)
        self.assertEqual(roads.surface_kind("residential", "concrete:lanes"), "paved")
        # interlocking concrete pavers, under the names the map gives them
        for v in ("interlocking_pavers", "interlocking_stones"):
            self.assertEqual(roads.surface_kind("residential", v), "cobble", v)
        # the rock family and grass are unpaved, never a marked asphalt street (gridmap v2's Rock/Grass are
        # TerrainMaterials: a heightfield shader, not something a road decal can carry)
        for v in ("rock", "bedrock", "rocky", "grass", "grass_paver"):
            self.assertEqual(roads.surface_kind("residential", v), "dirt", v)
        for v in ("stone", "stones"):           # (OSM: mostly stone paving)
            self.assertEqual(roads.surface_kind("residential", v), "cobble", v)
        # a value not understood at all is the class's own surface, not the dirt road
        self.assertEqual(roads.surface_kind("residential", "whatever"), "paved")
        self.assertEqual(roads.surface_kind("track", "whatever"), "dirt")
        self.assertEqual(roads.surface_kind("unclassified", "wbm"), "gravel")
        self.assertEqual(roads.surface_kind("unclassified", "laterite"), "gravel")
        self.assertEqual(roads.surface_kind("residential", "interlocking"), "cobble")
        self.assertEqual(roads.surface_kind("primary", "bitumen"), "paved")

    def test_surface_token(self):
        self.assertEqual(roads.surface_token("sett:pattern"), "sett")
        self.assertEqual(roads.surface_token("sett;asphalt"), "sett")
        self.assertEqual(roads.surface_token(" Concrete:Lanes "), "concrete")
        self.assertIsNone(roads.surface_token(None))

    def test_deferred_specs_keep_their_own_surface(self):
        # no mapped width + an urban sample: these go through the deferred (ask) path, which used to reuse the
        # surface token left over from the last feature scanned (Codex on PR #119)
        f = features([[(0, 0), (10, 0)]] * 2, ["residential", "residential"],
                     surfaces=[(0, "concrete"), (1, "asphalt")])
        s = roads.road_specs(f, urban_fn=lambda lat, lon: np.ones(len(lat), bool))
        self.assertEqual([sp.surf for sp in s], ["concrete", "asphalt"])

    def test_sidewalks_follow_the_map_tag(self):
        f = features([[(0, 0), (100, 0)]] * 5, ["residential"] * 5)
        f.attrs["osm_sidewalk"] = np.array(["both", "left", "right", "separate", ""], object)
        town = lambda lat, lon: np.ones(len(lat), bool)                                  # noqa: E731
        s = roads.road_specs(f, urban_fn=town)
        self.assertEqual([roads.has_sidewalks(sp) for sp in s], [True, True, True, False, True])
        self.assertEqual(roads.walk_sides(s[1]), (1,))
        self.assertEqual(roads.walk_sides(s[2]), (-1,))
        self.assertEqual(roads.walk_sides(s[4]), (1, -1))                                # untagged: the town rule
        rural = roads.road_specs(features([[(0, 0), (100, 0)]], ["residential"]))[0]
        self.assertFalse(roads.has_sidewalks(rural))                                     # untagged, rural: none

    def test_unsided_yes_can_be_located_by_a_mapped_absence(self):
        f = features([[(0, 0), (100, 0)]] * 2, ["residential"] * 2)
        f.attrs["osm_sidewalk"] = np.array(["yes", "yes"])
        f.attrs["osm_sidewalk_left"] = np.array(["no", ""])
        with unittest.mock.patch.object(roads, "INFER_SIDEWALKS", False):
            known, unknown = roads.road_specs(f)
            self.assertEqual(roads.walk_sides(known), (-1,))
            self.assertFalse(roads.has_sidewalks(unknown))

    def test_side_tags_follow_source_way_direction(self):
        f = features([[(0, 0), (100, 0)]] * 2, ["residential"] * 2)
        f.rules["oneway"] = rules([(0, -1), (1, 1)], "float")
        f.attrs["osm_oneway"] = np.array(["yes", "-1"])
        f.attrs["osm_sidewalk_left"] = np.array(["yes", "yes"])
        f.attrs["osm_sidewalk_right"] = np.array(["no", "no"])
        for sp in roads.road_specs(f):
            self.assertEqual(roads.walk_sides(sp), (-1,))

    def test_urban_links_need_own_sidewalk_tag(self):
        f = features([[(0, 0), (100, 0)]] * 9,
                     ["primary", "secondary", "tertiary", "primary", "primary", "primary", "primary", "primary", "primary"])
        f.rules["subclass"] = rules([(i, "link") for i in range(8)])
        f.rules["oneway"] = rules([(i, 1.0) for i in range(7)], "float")
        f.attrs["osm_lanes"] = np.ones(9, np.int32)  # mapped lanes leave width to the urban classifier, as in Weblinger
        f.attrs["osm_sidewalk"] = np.array(["", "", "", "both", "left", "no", "separate", "", ""], object)
        s = roads.road_specs(f, urban_fn=lambda lat, lon: np.ones(len(lat), bool))
        self.assertEqual([sp.link for sp in s], [True] * 8 + [False])
        self.assertTrue(all(sp.urban for sp in s))
        self.assertEqual([roads.has_sidewalks(sp) for sp in s],
                         [False, False, False, True, True, False, False, False, True])
        self.assertEqual(roads.walk_sides(s[3]), (1, -1))
        self.assertEqual(roads.walk_sides(s[4]), (1,))

    def test_rock_and_grass_live_in_the_ground_layer(self):
        def spec(surf):
            return roads.Spec(6.0, "dirt", False, "residential", False, 2.5, 0, None, surf=surf)

        for v in ("rock", "rocky", "bedrock"):
            self.assertEqual(roads.terrain_surface(spec(v)), "rock", v)
            self.assertEqual(roads.surface_material_kind(spec(v)), "rock", v)
        for v in ("grass", "grass_paver"):
            self.assertEqual(roads.terrain_surface(spec(v)), "grass", v)
            self.assertEqual(roads.surface_material_kind(spec(v)), "grass", v)
        # everything else is drawn as a road decal, with its own mask material
        self.assertIsNone(roads.terrain_surface(spec("asphalt")))
        self.assertEqual(roads.surface_material_kind(spec("asphalt")), "dirt")
        self.assertIsNone(roads.terrain_surface(spec("sett:pattern")))

    def test_concrete_streets_get_gridmap_v2_concrete(self):
        f = features([[(0, 0), (10, 0)]] * 2, ["residential", "secondary"],
                     surfaces=[(0, "concrete"), (1, "asphalt")])
        s = roads.road_specs(f)
        self.assertEqual(s[0].surf, "concrete")
        self.assertEqual(s[0].kind, "paved", "marks, widths and the tyres' feel stay a paved road's")
        self.assertEqual(roads.look_of(s[0])["m"], "m_gm_concrete_plain")
        self.assertEqual(roads.look_of(s[1])["m"], "road_asphalt_2lane")
        self.assertEqual(roads.look_of(s[0])["tl"], roads.LOOK["paved"]["tl"], "the texture length is asphalt's")

    def test_specs_width_and_left_out(self):
        f = features([[(0, 0), (10, 0)]] * 6, ["residential", "footway", "primary", "tertiary", "track", "secondary"],
                     surfaces=[(4, "gravel")], widths=[(2, 14.0)], levels=[(3, 1.0)], flags=[(5, "is_bridge")])
        s = roads.road_specs(f)
        self.assertEqual(s[0][:2], (roads.STYLE["residential"][0] + 2 * roads.EDGE_STRIP_M, "paved"), "rural: edge strips")
        self.assertIsNone(s[1], "footways left out")
        self.assertEqual(s[2][:2], (14.0, "paved"), "width rule")
        self.assertIsNotNone(s[3], "a road at level 1 alone stays on the terrain")
        self.assertEqual(s[4][:2], (roads.STYLE["track"][0], "gravel"))
        self.assertIsNone(s[5], "bridge flag left out")

    def test_carriageway_parking_and_strips(self):
        res = roads.STYLE["residential"][0]
        self.assertEqual(roads.carriageway("residential", "paved", True), res + 2 * roads.PARKING_M, "city street: parking")
        self.assertEqual(roads.carriageway("residential", "paved", False), res + 2 * roads.EDGE_STRIP_M, "rural: strips")
        self.assertEqual(roads.carriageway("motorway", "paved", True), roads.STYLE["motorway"][0], "no parking on motorways")
        self.assertEqual(roads.carriageway("service", "paved", False), roads.STYLE["service"][0], "service: as is")
        self.assertEqual(roads.carriageway("track", "dirt", True), roads.STYLE["track"][0], "dirt: as is")
        self.assertEqual(roads.carriageway("residential", "paved", True, 7.5), 7.5, "a width rule is the carriageway")

    def test_urban_from_land_cover(self):
        f = features([[(0, 0), (10, 0)], [(0, 100), (10, 100)]], ["residential", "residential"], widths=[(1, 9.0)])
        s = roads.road_specs(f, lambda lat, lon: np.ones(np.shape(lat), bool))
        self.assertEqual(s[0][0], roads.STYLE["residential"][0] + 2 * roads.PARKING_M)
        self.assertEqual(s[1][0], 9.0, "width rule wins over the parking guess")

    def test_no_parking_lanes_on_a_fast_town_street(self):
        """Völkermarkt's Seenstraße, the old B82 mapped at 100 km/h through a built-up stretch, was drawn 10.8 m with two
        parking lanes for its 6.2 m: no parking lanes above 60 km/h; unknown limits keep them."""
        f = features([[(0, 0), (300, 0)]] * 6, ["residential"] * 6)
        f.attrs["osm_maxspeed"] = np.array([100.0, 40 * 1.609344, 60.0, 35 * 1.609344, 50.0, np.nan])
        s = roads.road_specs(f, lambda lat, lon: np.ones(np.shape(lat), bool))
        base = roads.STYLE["residential"][0]
        self.assertEqual([sp.width for sp in s], [base, base] + [base + 2 * roads.PARKING_M] * 4)
        for sp in s:
            drive, _lanes = roads.lane_layout(sp)
            self.assertEqual(drive, base, "the lanes painted and driven on the driving width")


class DualCarriagewayTest(unittest.TestCase):
    def feats(self, lines, names, classes=None):
        f = features(lines, classes or ["primary"] * len(lines))
        f.attrs["name"] = np.array(names)
        return f

    def test_divided_road_one_way_each_with_the_other_on_its_left(self):
        # Boston St (Baltimore): two "primary" carriageways 20 m apart, neither one-way in the data
        f = self.feats([[(0, 0), (300, 0)], [(300, 20), (0, 20)], [(0, -80), (300, -80)]],
                       ["Boston Street", "Boston Street", "Boston Street"])
        sp = roads.road_specs(f)
        self.assertTrue(sp[0].oneway and sp[1].oneway, "both carriageways one-way")
        self.assertEqual((sp[0].dir, sp[1].dir), (1, 1), "each runs with the other on its left (driving on the right)")
        self.assertFalse(sp[2].oneway, "a same-named road 80 m off is not a carriageway of it")
        self.assertLess(sp[0].width, roads.carriageway("primary", "paved", False, None, False), "a one-way width")
        lh = roads.road_specs(f, left_hand=True)
        self.assertEqual((lh[0].dir, lh[1].dir), (-1, -1), "driving on the left: the other way")
        ex = roads.extras(sp[0], np.array([[0, 0, 0], [300, 0, 0.0]]), LON)
        self.assertFalse(any(abs(abs(float(pts[0][1])) - roads.CENTRE["gap"]) < 1e-6 for _, _, pts in ex),
                         "no double centre line (a lane line instead)")

    def test_carriageways_never_overlap(self):
        """Two one-way trunk carriageways 9.6 m apart (Munich's McGraw-Graben): each narrower than the gap, not the
        class's 11 m; far apart they keep the class's width."""
        near = self.feats([[(0, 0), (300, 0)], [(300, 9.6), (0, 9.6)]], ["Graben", "Graben"], ["trunk", "trunk"])
        far = self.feats([[(0, 0), (300, 0)], [(300, 30), (0, 30)]], ["Graben", "Graben"], ["trunk", "trunk"])
        sp = roads.road_specs(near)
        for s_ in sp:
            self.assertAlmostEqual(s_.width, 9.6 - roads.DUAL_MIN_MEDIAN_M, delta=0.15)
        w = roads.carriageway("trunk", "paved", False, None, True)
        self.assertTrue(all(abs(s_.width - w) < 1e-9 for s_ in roads.road_specs(far)))

    def test_other_names_and_crossing_roads_untouched(self):
        f = self.feats([[(0, 0), (300, 0)], [(300, 20), (0, 20)], [(150, -100), (150, 100)]],
                       ["Boston Street", "Elliott Street", "Boston Street"])
        self.assertFalse(any(s.oneway for s in roads.road_specs(f)))


class GeometryTest(unittest.TestCase):
    def test_clip(self):
        pts = np.array([[-10.0, 5.0], [20.0, 5.0], [20.0, 30.0], [5.0, 30.0], [5.0, 5.0]])
        pieces = roads.clip_polyline(pts, 0, 0, 10, 10)
        self.assertEqual(len(pieces), 2)
        self.assertTrue(np.allclose(pieces[0], [[0, 5], [10, 5]]))
        self.assertTrue(np.allclose(pieces[1], [[5, 10], [5, 5]]))
        self.assertEqual(roads.clip_polyline(np.array([[20.0, 20], [30, 30]]), 0, 0, 10, 10), [])

    def test_simplify_densify_split(self):
        pts = np.array([[0.0, 0, 0], [10, 0.1, 0], [20, 0, 0], [30, 10, 0]])
        self.assertEqual(len(roads.simplify(pts)), 4, "paint keeps bends larger than its centimetre tolerance")
        s = roads.simplify(pts, tol=0.25)
        self.assertEqual(len(s), 3, "the 0.1 m bump goes, the corner stays")
        d = roads.densify(np.array([[0.0, 0, 0], [100, 0, 0]]))
        self.assertTrue((np.diff(d[:, 0]) <= roads.MAX_SPACING + 1e-9).all() and d[-1, 0] == 100)
        chunks = roads.split(np.arange(250 * 3, dtype=float).reshape(250, 3))
        self.assertTrue(all(len(c) <= roads.MAX_NODES for c in chunks))
        self.assertTrue(all(np.array_equal(a[-1], b[0]) for a, b in zip(chunks[:-1], chunks[1:])), "chunks share their ends")
        self.assertEqual(sum(len(c) for c in chunks) - (len(chunks) - 1), 250)

    def test_a_straight_deck_keeps_its_rise(self):
        # Lombard Street, Baltimore: on xy alone a straight bridge kept its two ends in a tile (both at
        # 22.2 m) and lost the 2.5 m rise between; the abutment's ground stood over the deck and a car drove into it
        x = np.arange(0.0, 160.0, 10.0)
        z = 22.0 + 2.5 * np.sin(np.pi * x / 160.0)
        pts = np.c_[x, np.zeros_like(x), z]
        self.assertEqual(len(roads.simplify(pts)), 2, "xy alone: the ends")
        kept = roads.simplify(pts, ztol=roads.SIMPLIFY_Z_M)
        dense = roads.densify(kept)
        self.assertLess(np.abs(np.interp(x, dense[:, 0], dense[:, 2]) - z).max(), roads.SIMPLIFY_Z_M + 1e-9)
        spec = roads.road_specs(features([[(0, 0), (160, 0)]], ["residential"]))[0]
        chunks = roads._deck_chunks([("b", spec, pts, LON)], (40.0, -50.0, 170.0, 50.0))   # (cut by a tile edge)
        deck = np.concatenate([np.asarray(c["n"]) for c in chunks if c.get("deck") and not c.get("ctx")])
        self.assertLess(np.abs(np.interp(deck[:, 0], x, z) - deck[:, 2]).max(), 0.1, "the deck's rise drawn")

    def drawn(self, x, z):
        """The deck chunk rows (x, z) drawn for a straight deck part solved at rows x, z."""
        pts = np.c_[x, np.zeros_like(x), z]
        spec = roads.road_specs(features([[(0, 0), (float(x[-1]), 0)]], ["residential"]))[0]
        chunks = roads._deck_chunks([("b", spec, pts, LON)], (-50.0, -50.0, 200.0, 50.0))
        deck = np.concatenate([np.asarray(c["n"]) for c in chunks if c.get("deck") and not c.get("ctx")])
        return deck[:, 0], deck[:, 2]

    def test_a_long_deck_is_drawn_through_its_solved_rows(self):
        # (a 30 cm crest over a 40 m deck: thinned to 5 cm, its rows 1-2 cm off the chord went, a kink at every row kept)
        x = np.arange(0.0, 40.1, 4.0)
        z = 100.0 + 0.3 * (1.0 - ((x - 20.0) / 20.0) ** 2)
        dx, dz = self.drawn(x, z)
        self.assertLess(np.abs(np.interp(x, dx, dz) - z).max(), roads.DECK_SIMPLIFY_Z_M + 1e-9)

    def test_a_short_deck_keeps_its_chord(self):
        # (an 8 m deck whose ends disagree with their grades: the cubic's S over its few rows, the chord rides smoother)
        x = np.array([0.0, 2.7, 5.4, 8.1])
        z = 100.0 + np.array([0.0, 0.021, -0.041, 0.024])
        dx, dz = self.drawn(x, z)
        self.assertGreater(np.abs(np.interp(x, dx, dz) - z).max(), 0.02)

    def test_tiles_near(self):
        ks = roads.tiles_near(0, 0, 300)
        self.assertIn((0, 0), ks)
        self.assertIn((-2, 0), ks)              # its side 256 m away
        self.assertNotIn((2, 0), ks)
        self.assertEqual(roads.tile_distance(0, 0, 10, 10), 0.0)
        self.assertEqual(roads.tile_distance(1, 0, 10, 10), roads.TILE - 10)

    def test_tiles_near_is_a_disc(self):
        # "change the quality/view distance radius from a square to a circle": a corner tile
        # within the radius on both axes (Chebyshev 256 m) but 362 m away (Euclidean) is not wanted at 300 m
        ks = roads.tiles_near(0, 0, 300)
        self.assertNotIn((-2, -2), ks)
        self.assertNotIn((1, 1), ks)
        self.assertIn((1, 1), roads.tiles_near(0, 0, 363))
        self.assertAlmostEqual(roads.tile_distance(1, 1, 0, 0), 256 * 2 ** 0.5)
        self.assertAlmostEqual(roads.tile_distance(-2, 0, 0, 0), 256.0)
        # every tile within the radius by the distance the trackers drop by, and none left out
        for x, y, r in ((0.0, 0.0, roads.SEND_M), (130.0, -77.0, 1280.0), (5.0, 250.0, 1600.0)):
            got = set(roads.tiles_near(x, y, r))
            box = {(tx, ty) for tx in range(-12, 13) for ty in range(-12, 13)}
            self.assertEqual(got, {k for k in box if roads.tile_distance(*k, x, y) <= r})
        # fewer tiles than the square of the same radius (~15 % at the road tiles' 640 m, ~18 % at the trees' 1280 m,
        # averaged over the car's place in its tile; the disc's limit is 21 %)
        spots = [(x, y) for x in range(0, 256, 32) for y in range(0, 256, 32)]
        for r, most in ((640.0, 0.88), (1280.0, 0.85)):
            sq = sum(len(range(int((x - r) // 256), int((x + r) // 256) + 1)) *
                     len(range(int((y - r) // 256), int((y + r) // 256) + 1)) for x, y in spots)
            self.assertLess(sum(len(roads.tiles_near(x, y, r)) for x, y in spots), most * sq, r)


class BuildTileTest(unittest.TestCase):
    """The road tiles with their carriageway meshes (BNGE_ROADS_IN_GROUND=0; InGroundTest: the default)."""

    def setUp(self):
        self._rig, roads.ROADS_IN_GROUND = roads.ROADS_IN_GROUND, False

    def tearDown(self):
        roads.ROADS_IN_GROUND = self._rig

    def test_only_confirmed_sidewalks_or_infer_each_unknown_side(self):
        town = lambda lat, lon: np.ones(len(lat), bool)
        for enabled, expected in ((False, [{1}, set(), set()]), (True, [{1}, {-1}, {1, -1}])):
            with unittest.mock.patch.object(roads, "INFER_SIDEWALKS", enabled):
                f = features([[(0, y), (250, y)] for y in (40, 100, 160)], ["residential"] * 3)
                f.attrs["osm_sidewalk_left"] = np.array(["yes", "separate", ""])
                f.attrs["osm_sidewalk_right"] = np.array(["no", "", ""])
                specs = roads.road_specs(f, town)
                self.assertEqual(len({s.width for s in specs}), 1)
                walks = []
                roads.build_tile(FRAME, 0, 0, [f], flat, town, walks=walks)
                self.assertEqual([{w["side"] for w in walks if w.get("fid") == fid} for fid in f.ids], expected)

    def test_separate_sidewalk_uses_its_own_line_park_path_stays_flat(self):
        f = features([[(0, y), (250, y)] for y in (100, 108, 116)],
                     ["residential", "footway", "footway"], widths=[(0, 6), (1, 2)])
        f.attrs["osm_sidewalk"] = np.array(["separate", "", ""])
        f.attrs["osm_footway"] = np.array(["", "sidewalk", ""])
        for enabled in (False, True):
            with unittest.mock.patch.object(roads, "INFER_SIDEWALKS", enabled):
                walks = []
                roads.build_tile(FRAME, 0, 0, [f], flat, walks=walks)
                self.assertEqual({w["fid"] for w in walks}, {f.ids[1]})
                self.assertEqual(walks[0]["w"], 2)
                self.assertAlmostEqual(walks[0]["pts"][0, 1], 108, delta=.5)
                self.assertEqual(walks[0]["side"], 1)

    def test_independent_mapped_curb_is_clipped_to_the_carriageway(self):
        f = features([[(0, y), (250, y)] for y in (100, 103.5)],
                     ["residential", "footway"], widths=[(0, 6), (1, 2)])
        f.attrs["osm_footway"] = np.array(["", "sidewalk"])
        walks = []
        roads.build_tile(FRAME, 0, 0, [f], flat, walks=walks)
        path = next(w for w in walks if w["fid"] == f.ids[1])
        self.assertTrue(path["blockers"])
        self.assertFalse(any(own for _, _, own in path["blockers"]))

    def test_build_clips_and_styles(self):
        f = features([[(-300, 50), (300, 50)], [(100, 10), (100, 200)]], ["primary", "track"])
        chunks = [c for c in roads.build_tile(FRAME, 0, 0, [f], flat) if c["m"] in {l["m"] for l in roads.LOOK.values()}]
        self.assertEqual(len(chunks), 2, "one surface chunk per road (lines and sidewalks aside)")
        prim = next(c for c in chunks if c["w"] == roads.STYLE["primary"][0] + 2 * roads.EDGE_STRIP_M)
        xs = [n[0] for n in prim["n"]]
        self.assertAlmostEqual(min(xs), -roads.OVERLAP, delta=0.05)
        self.assertAlmostEqual(max(xs), roads.TILE + roads.OVERLAP, delta=0.05)
        self.assertTrue(all(abs(n[1] - 50) < 0.3 for n in prim["n"]), "on its line (the test helper is spherical: ~0.13 m)")
        self.assertEqual(prim["m"], roads.LOOK["paved"]["m"])
        track = next(c for c in chunks if c is not prim)
        self.assertEqual(track["m"], roads.LOOK["dirt"]["m"])
        self.assertTrue(all(abs(n[2] - 10.0) < 0.05 for n in prim["n"]), "z on the DEM (flat, near the anchor)")

    def test_ramps_one_lane_wide(self):
        f = features([[(0, 0), (100, 0)]] * 3, ["motorway", "motorway", "primary"])
        f.rules["subclass"] = rules([(0, "link"), (2, "link")])
        f.rules["oneway"] = rules([(0, 1.0), (1, 1.0)], "float")
        s = roads.road_specs(f)
        self.assertEqual(s[0].width, roads.LINK_M[1], "a one-way motorway ramp")
        self.assertGreater(s[1].width, 10.0, "the motorway itself")
        self.assertEqual(s[2].width, roads.LINK_M[2], "a two-way slip road")
        self.assertEqual(roads.bridge_specs(features([[(0, 0), (100, 0)]], ["motorway"])), [None])

    def test_motorway_lanes_rural_two_urban_three(self):
        """every US Interstate had three lanes a direction, rural ones mostly have two; a rural road's edge
        strips were counted as lanes (a rural divided trunk had three too)."""
        pts = np.array([(0.0, 0.0, 0.0), (100.0, 0.0, 0.0)])

        def lanes(cls, urban):
            sp = roads.Spec(roads.carriageway(cls, "paved", urban, None, True), "paved", urban, cls, True, 2.5, 1)
            n = len({round(float(line[0][1]), 2) for look, w, line in roads.extras(sp, pts, -100.0)
                     if look.get("kind") == "lane"})
            return n + 1, sp
        n, rural = lanes("motorway", False)
        self.assertEqual(n, 2, "rural motorway carriageway")
        self.assertAlmostEqual(rural.width, roads.MOTORWAY_RURAL_M + 2 * roads.SHOULDER_M)
        edges = [line[0][1] for look, w, line in roads.extras(rural, pts, -100.0) if look.get("kind") == "edge"]
        self.assertEqual(sorted(round(abs(y), 2) for y in edges), [round(roads.MOTORWAY_RURAL_M / 2, 2)] * 2,
                         "edge lines between the lanes and the shoulders")
        self.assertEqual(lanes("motorway", True)[0], 3, "urban motorway carriageway")
        self.assertEqual(lanes("trunk", False)[0], 2, "rural divided trunk")
        # a ramp (one lane, LINK_M): its edge lines a lane apart, not inside the motorway's shoulders
        ramp = roads.Spec(roads.LINK_M[1], "paved", False, "motorway", True, 2.5, 1)
        edges = [line[0][1] for look, w, line in roads.extras(ramp, pts, -100.0) if look.get("kind") == "edge"]
        self.assertAlmostEqual(abs(edges[0] - edges[1]), roads.LINK_LANE_M, places=2)

    def test_divided_trunk_sidewalk_outer_side_only_when_slow(self):
        pts = np.array([(0.0, 0.0, 0.0), (100.0, 0.0, 0.0)])

        def walks(spec, left_hand=False):
            return [line[0][1] for look, w, line in roads.extras(spec, pts, -75.0, left_hand)
                    if look["m"] == roads.SIDEWALK["m"]]
        slow = roads.Spec(7.0, "paved", True, "trunk", True, 2.5, 1, 56.0)
        self.assertEqual(len(walks(slow)), 1)
        self.assertLess(walks(slow)[0], 0, "driving east on the right: the curb is south, the median north")
        self.assertGreater(walks(slow._replace(dir=-1))[0], 0)
        self.assertGreater(walks(slow, left_hand=True)[0], 0)
        self.assertEqual(walks(slow._replace(kmh=100.0)), [], "an expressway carriageway: none")
        self.assertEqual(walks(slow._replace(kmh=None)), [], "unknown limit and junctions: none")
        self.assertEqual(len(walks(slow._replace(kmh=None, gap=50.0))), 1, "no limit, a junction every block")
        self.assertEqual(walks(slow._replace(kmh=None, gap=900.0)), [], "no limit, interchanges far apart")
        f = features([[(0, 0), (300, 0)]], ["trunk"])
        f.rules["connectors"] = rules([(0, "A", 0.0, 0.0), (0, "B", 0.5, 0.5), (0, "C", 1.0, 1.0)])
        self.assertAlmostEqual(roads.road_specs(f)[0].gap, 150.0, delta=1.0)
        self.assertEqual(len(walks(roads.Spec(9.0, "paved", True, "trunk", False))), 2, "a two-way main street")

    def test_city_street_sidewalks_and_lines_stop_at_crossings(self):
        f = features([[(-300, 100), (300, 100)], [(120, -100), (120, 300)]], ["secondary", "residential"])
        chunks = roads.build_tile(FRAME, 0, 0, [f], flat, lambda la, lo: np.ones(np.shape(la), bool))
        by = {}
        for c in chunks:
            by.setdefault(c["m"], []).append(c)
        self.assertIn(roads.SIDEWALK["m"], by, "city streets get sidewalks")
        self.assertIn(roads.GUTTER["m"], by)
        self.assertIn("line_yellow", by, "double yellow centre line (Americas)")
        self.assertNotIn(roads.EDGE_LINE["m"], by, "no rural edge lines in the city")
        sec_w = roads.carriageway("secondary", "paved", True)
        res_w = roads.carriageway("residential", "paved", True)
        for c in by["line_yellow"]:              # the secondary's centre lines stop at the residential street
            for x, y, _ in c["n"]:
                self.assertFalse(abs(x - 120) < res_w / 2, (x, y))
        for c in by[roads.SIDEWALK["m"]]:        # no sidewalk crosses another street's carriageway
            for x, y, _ in c["n"]:
                on_sec = abs(y - 100) < sec_w / 2
                on_res = abs(x - 120) < res_w / 2
                self.assertFalse(on_sec and on_res, (x, y))
        sw = roads.SIDEWALK["w"]               # the corner: the secondary's sidewalk runs on to the
        sec_walk = [c for c in by[roads.SIDEWALK["m"]] if abs(c["n"][0][1] - 100) > 1 and   # residential's curb
                    all(abs(n[1] - c["n"][0][1]) < 0.01 for n in c["n"])]
        res_walk = [c for c in by[roads.SIDEWALK["m"]] if c not in sec_walk]
        xs = sorted(x for c in sec_walk for x, _, _ in (c["n"][0], c["n"][-1]))
        self.assertTrue(any(abs(x - (120 - res_w / 2)) < 0.6 for x in xs), ("to the curb", xs))
        for c in res_walk:                       # ... and the residential's stops at its outer edge
            for x, y, _ in c["n"]:
                self.assertGreater(abs(y - 100), sec_w / 2 + sw - 0.6, (x, y))
        yc = next(c["n"][0][1] for c in by[roads.LOOK["paved"]["m"]] if abs(c["n"][0][1] - 100) < 1)
        ys = sorted({round(c["n"][0][1], 3) for c in by["line_yellow"]})
        self.assertTrue(any(abs(y - (yc + roads.CENTRE["gap"])) < 0.01 for y in ys) and
                        any(abs(y - (yc - roads.CENTRE["gap"])) < 0.01 for y in ys), (yc, ys))

    def test_walk_cuts_open_the_sidewalk(self):
        # a gas station's made-up driveway (gasstations.tile_sites cuts): the sidewalk it crosses is cut, not the one
        # across the street ("the drive you added sidewalk blocks it")
        f = features([[(-300, 100), (300, 100)]], ["secondary"])
        urban = lambda la, lo: np.ones(np.shape(la), bool)      # noqa: E731

        def spans(walks, south):            # a run of that side past x = 50 (a straight run: its ends only)
            return [w for w in walks if (w["pts"][:, 1].mean() < 100) == south
                    and w["pts"][:, 0].min() < 47.0 and w["pts"][:, 0].max() > 53.0]

        def south_near(walks):
            return spans(walks, True)

        def north_near(walks):
            return spans(walks, False)
        plain, cut = [], []
        roads.build_tile(FRAME, 0, 0, [f], flat, urban, walks=plain)
        roads.build_tile(FRAME, 0, 0, [f], flat, urban, walks=cut, walk_cuts=[(np.array([(50.0, 70.0), (50.0, 95.5)]), 4.0)])
        self.assertTrue(south_near(plain))
        self.assertFalse(south_near(cut), "a gap where the driveway crosses")
        self.assertTrue(north_near(cut), "the far sidewalk kept")
        self.assertTrue(all(c for w in cut for c, end in zip(w["caps"], (w["pts"][0], w["pts"][-1]))
                            if abs(end[0] - 50) < 6 and end[1] < 100), "the cut ends capped")

    def test_sidewalk_at_deck_junction_clears_the_deck_but_an_underpass_keeps_its_walk(self):
        f = features([[(20, 100), (130, 100)], [(130, 100), (240, 100)],
                      [(105, 30), (130, 100)], [(60, 30), (60, 170)]],
                     ["trunk", "trunk", "residential", "residential"],
                     flags=[(0, "is_bridge"), (1, "is_bridge")])
        f.rules["connectors"] = rules([(0, "J", 1., 1.), (1, "J", 0., 0.), (2, "J", 1., 1.)])
        walks = []
        chunks = roads.build_tile(FRAME, 0, 0, [f], flat, lambda la, lo: np.ones(np.shape(la), bool),
                                  walks=walks)
        deck = next(c for c in chunks if c.get("deck") and c["fid"] == "id000")
        y = deck["n"][-1][1]
        branch = [w for w in walks if w.get("fid") == "id002"]
        self.assertEqual(len(branch), 2)
        for walk in branch:
            self.assertLessEqual(walk["pts"][:, 1].max(), y - deck["w"] / 2 + .05)
        below = [w for w in walks if w.get("fid") == "id003"]
        self.assertEqual(len(below), 2)
        for walk in below:
            self.assertLess(walk["pts"][:, 1].min(), y - 10)
            self.assertGreater(walk["pts"][:, 1].max(), y + 10)

    def test_sidewalk_passes_foreign_ground_road_to_mesh(self):
        """The cross road clips a sidewalk's slab even where its centreline remains clear."""
        f = features([[(-300, 100), (300, 100)], [(120, -100), (120, 300)]],
                     ["secondary", "residential"])
        walks = []
        roads.build_tile(FRAME, 0, 0, [f], flat, lambda la, lo: np.ones(np.shape(la), bool), walks=walks)
        own = [w for w in walks if w["fid"] == "id000"]
        self.assertTrue(own)
        self.assertTrue(any(any(abs(b[0][:, 0].mean() - 120) < 1 and not b[2] for b in w.get("blockers", ()))
                            for w in own), "the other road reaches the Rust mesh builder")
        self.assertTrue(all(b[2] for w in own for b in w.get("blockers", ()) if np.ptp(b[0][:, 0]) >= 1),
                        "its own road reaches it marked as its own")

    def test_a_joined_sidewalk_is_not_blocked_by_its_own_roads_next_piece(self):
        """One street in two features (Paris' Seine quay: split where its bus-lane tags change) gets one joined
        sidewalk run, labelled with the first feature. The second is its own road too: marked so, it does not cut the
        cross-sections whose curb lies on its edge. As a foreign blocker the Rust clip dropped every one, and the
        tile's walk mesh had no triangles (cdae.CdaeError "no triangles"; elsewhere ~100 m of sidewalk silently
        missing)."""
        import sidewalks
        f = features([[(-300, 100), (0, 100)], [(0, 100), (300, 100)]], ["secondary", "secondary"])
        walks = []
        roads.build_tile(FRAME, 0, 0, [f], flat, lambda la, lo: np.ones(np.shape(la), bool), walks=walks)
        self.assertTrue(walks)
        for w in walks:
            along = [b for b in w.get("blockers", ()) if np.ptp(b[0][:, 1]) < 1 and abs(b[0][:, 1].mean() - 100) < 1]
            self.assertTrue(all(b[2] for b in along), f"{w['fid']} side {w['side']}: its own street as a foreign one")
        b = sidewalks.Builder((0.0, 0.0, 0.0))
        for w in walks:
            curb, out = sidewalks.run_geometry(w["pts"], w["side"], w["w"])
            b.add_run(curb, out, w["w"], blockers=w.get("blockers", ()))
        self.assertGreater(len(b.arrays()[1]), 0)

    def test_sidewalk_mesh_runs_and_drains(self):
        import tempfile
        import cdae
        import sidewalks
        f = features([[(-300, 100), (300, 100)], [(120, -100), (120, 300)]], ["secondary", "residential"])
        walks = []
        chunks = roads.build_tile(FRAME, 0, 0, [f], flat, lambda la, lo: np.ones(np.shape(la), bool), walks=walks)
        self.assertFalse(any(c["m"] == roads.SIDEWALK["m"] for c in chunks), "sidewalks are the mesh, not decals")
        self.assertTrue(walks and {w["side"] for w in walks} == {1, -1})
        x0, y0, x1, y1 = roads.tile_bbox(0, 0)
        for w in walks:                              # clipped exactly to the tile; caps only at real ends
            self.assertTrue((w["pts"][:, 0] >= x0 - 1e-6).all() and (w["pts"][:, 0] <= x1 + 1e-6).all())
            for end, cap in ((w["pts"][0], w["caps"][0]), (w["pts"][-1], w["caps"][1])):
                self.assertEqual(cap, not roads._on_box(end, (x0, y0, x1, y1)))
        dr = [c for c in chunks if c["m"] == roads.DRAIN["m"]]
        self.assertTrue(dr, "storm drains at the corners")
        sec_w = roads.carriageway("secondary", "paved", True)
        curbs = [sidewalks.run_geometry(w["pts"], w["side"], roads.SIDEWALK["w"]) for w in walks]
        for c in dr:              # in the gutter: GUTTER w / 2 from a curb, on the road's side of it
            p = np.mean(np.array(c["n"])[:, :2], axis=0)
            best = min(((roads._seg_dist(p[None], cu[:-1, :2], cu[1:, :2]).min(), cu, o) for cu, o in curbs),
                       key=lambda t: t[0])
            d, cu, o = best
            k = int(np.argmin(np.hypot(*(cu[:, :2] - p).T)))
            self.assertAlmostEqual(d, roads.GUTTER["w"] / 2, delta=0.05)
            self.assertLess(float((p - cu[k, :2]) @ o[k]), 0, "on the road side of the curb")
        with tempfile.TemporaryDirectory() as d:
            path, n = roads.write_tile(d, "/vfs", 1, 0, 0, chunks, walks)
            import json
            with open(os.path.join(d, os.path.basename(path))) as fh:
                data = json.load(fh)
            self.assertEqual(data["walk"]["pos"], [x0, y0, 0.0])
            shape = cdae.read(os.path.join(d, os.path.basename(data["walk"]["shape"])))
            names = [m["name"] for m in shape["materials"]]      # the ones it uses, in the list's order (cdae.encode)
        self.assertEqual(names, [m for m in sidewalks.MATERIALS if m in names])
        self.assertIn("curbs", names)

    def test_sidewalks_follow_the_ground(self):
        # a straight street (two vertices) across a 5 m dip: the road mesh drapes on the ground every 2 m, the
        # sidewalks ran as a chord between the vertices, up to 5 m in the air beside it
        import sidewalks

        def dip(lat, lon):
            e = (np.asarray(lon) - LON) * M_LON
            return 10.0 - 5.0 * np.exp(-((e - 128.0) / 30.0) ** 2)

        def ground(xy):
            la, lo, _ = FRAME.enu_to_geodetic(xy[:, 0], xy[:, 1], 0.0)
            return FRAME.geodetic_to_enu(la, lo, dip(la, lo))[2]
        f = features([[(-300, 100), (300, 100)]], ["secondary"])
        walks = []
        chunks = roads.build_tile(FRAME, 0, 0, [f], dip, lambda la, lo: np.ones(np.shape(la), bool), walks=walks)
        # both sides (1.5.5 leaves a sidewalk out where the ground falls away from the road, so a side can be in
        # pieces); every piece is checked below
        self.assertEqual({w["side"] for w in walks}, {1, -1})
        for w in walks:
            curb, _ = sidewalks.run_geometry(w["pts"], w["side"], w["w"])
            s = np.r_[0.0, np.cumsum(np.hypot(*np.diff(curb[:, :2], axis=0).T))]
            fine = np.arange(0.0, s[-1], 0.5)               # between the run's points too (the mesh is linear there)
            xy = np.stack([np.interp(fine, s, curb[:, c]) for c in range(2)], axis=1)
            dz = np.interp(fine, s, curb[:, 2]) - ground(xy)
            self.assertLess(np.abs(dz).max(), 0.05, "the curb on the ground under it")
        for c in chunks:                                    # storm drains in the gutter, on the ground too
            if c["m"] == roads.DRAIN["m"]:
                n = np.array(c["n"])
                self.assertLess(np.abs(n[:, 2] - ground(n[:, :2])).max(), 0.05)

    def test_sidewalks_on_the_drawn_ground(self):
        # the road surfaces lie on the terrain block's own heights (its 2 m lattice rounded to the quantum, each
        # square cut south-west to north-east: roadmesh.follow), elev's smooth curve off them by up to the quantum and
        # more between the samples; the curbs take the same ground
        import roadmesh
        import sidewalks

        def hill(lat, lon):
            e = (np.asarray(lon) - LON) * M_LON
            n = (np.asarray(lat) - LAT) * M_LAT
            return 10.0 + 0.04 * e - 3.0 * np.exp(-((e - 128.0) ** 2 + (n - 147.0) ** 2) / 8.0 ** 2)   # a dip on the street

        def ground(x, y):
            return roadmesh.drawn_ground(FRAME, hill, np.c_[x, y], 1 / 32)
        f = features([[(-300, 40), (300, 190)]], ["secondary"])
        walks = []
        chunks = roads.build_tile(FRAME, 0, 0, [f], hill, lambda la, lo: np.ones(np.shape(la), bool), walks=walks,
                                  ground=ground)
        # both sides (1.5.5 leaves a sidewalk out where the ground falls away from the road, so a side can be in
        # pieces); every piece is checked below
        self.assertEqual({w["side"] for w in walks}, {1, -1})
        for w in walks:
            curb, _ = sidewalks.run_geometry(w["pts"], w["side"], w["w"])
            s = np.r_[0.0, np.cumsum(np.hypot(*np.diff(curb[:, :2], axis=0).T))]
            fine = np.arange(0.0, s[-1], 0.5)
            xy = np.stack([np.interp(fine, s, curb[:, c]) for c in range(2)], axis=1)
            dz = np.interp(fine, s, curb[:, 2]) - ground(xy[:, 0], xy[:, 1])
            self.assertLess(np.abs(dz).max(), 0.025, "the curb on the drawn ground under it")
        for c in chunks:
            if c["m"] == roads.DRAIN["m"]:
                n = np.array(c["n"])
                self.assertLess(np.abs(n[:, 2] - ground(n[:, 0], n[:, 1])).max(), 0.025)

    def test_sidewalks_on_flat_ground_keep_their_points(self):
        # the drape adds points only where the ground bends: a flat street's runs are as before (MAX_SPACING apart)
        f = features([[(-300, 100), (300, 100)]], ["secondary"])
        walks = []
        roads.build_tile(FRAME, 0, 0, [f], flat, lambda la, lo: np.ones(np.shape(la), bool), walks=walks)
        for w in walks:
            p = w["pts"]
            length = float(np.hypot(*np.diff(p[:, :2], axis=0).T).sum())
            self.assertEqual(len(p), math.ceil(length / roads.MAX_SPACING - 1e-9) + 1)

    def test_sidewalk_profile_faces_out(self):
        import sidewalks
        run = np.array([[0.0, 5.0, 10.0], [20.0, 5.0, 10.0], [40.0, 8.0, 10.0]])
        for side in (1, -1):
            curb, out = sidewalks.run_geometry(run, side, 2.5)
            b = sidewalks.Builder((0.0, 0.0, 0.0))
            b.add_run(curb, out, 2.5)
            P, T, UV, M = b.arrays()
            n = np.cross(P[T[:, 1]] - P[T[:, 0]], P[T[:, 2]] - P[T[:, 0]])
            n /= np.linalg.norm(n, axis=1)[:, None]
            top = n[:, 2] > 0.9
            self.assertTrue(top.any())
            self.assertAlmostEqual(P[:, 2].max(), 10.0 + sidewalks.CURB_H + 2.5 * sidewalks.CROSS_SLOPE, places=6)
            # the curb face looks at the road (away from the sidewalk)
            face = (np.abs(n[:, 2]) < 0.3) & (M == 0)
            c = P[T[face]].mean(1)
            near_curb = np.abs(np.hypot(*(c[:, :2] - curb[1, :2]).T)) < 15
            o3 = np.r_[out[1], 0.0]
            looks = n[face][near_curb] @ o3
            self.assertTrue((looks < 0).any(), "a face toward the road")
            # the back slopes down to the ground (1:2, sidewalks.BACK_RUN): it looks outward and up, a wheel rolls on it
            back = (M == 0) & (n[:, 2] > 0.5) & (n[:, 2] < 0.95) & ((n[:, :2] @ out[1]) > 0.3)
            self.assertTrue(back.any(), "a sloped back face")

    def test_junction_corners_crosswalks_ramps(self):
        import tempfile
        import junctions
        import sidewalks
        # four residential streets meeting at (120, 120) (Overture: split at the junction)
        X = (120.0, 120.0)
        arms = [[X, (300, 120)], [X, (120, 300)], [X, (-60, 120)], [X, (120, -60)]]
        f = features(arms, ["residential"] * 4)
        walks = []
        chunks = roads.build_tile(FRAME, 0, 0, [f], flat, lambda la, lo: np.ones(np.shape(la), bool), walks=walks)
        corners = [w["corner"] for w in walks if "corner" in w]
        runs = [w for w in walks if "corner" not in w]
        self.assertEqual(len(corners), 4, "a curb return in each quadrant")
        cw = [c for c in chunks if c["m"] == junctions.CROSSWALK["m"]]
        self.assertEqual(len(cw), 4, "a crosswalk on each arm")
        self.assertTrue(sum(len(w["ramps"]) for w in runs) + sum(len(c["ramps"]) for c in corners) >= 8,
                        "two curb ramps per crosswalk")
        # residential streets with parking: no curb extensions, the corners at the parking curb
        wd = roads.carriageway("residential", "paved", True) / 2
        cls_ = [np.array(c["n"])[:, :2] for c in chunks if c["m"] == roads.LOOK["paved"]["m"] and c["n"]]
        for c in corners:
            d = np.min([junctions._seg_dist(c["arc"][:, :2], ln) for ln in cls_], axis=0)
            self.assertGreater(float(d.min()), wd - 0.1, "the curb never on the parking lane")
            self.assertEqual(len(c["ramps"]), 0, "the crosswalks land on the sidewalk runs, not the corners")
        for c in chunks:
            if c["m"] == junctions.CROSSWALK["m"]:
                self.assertAlmostEqual(np.hypot(*np.subtract(c["n"][0][:2], c["n"][-1][:2])), 2 * wd, delta=0.3)
        w = roads.carriageway("residential", "paved", True) / 2
        for c in chunks:                        # no markings through the junction or its crosswalks
            if c["m"].startswith("line_") and c["w"] != junctions.STOP_LINE["w"]:
                for x, y, _ in c["n"]:
                    self.assertGreater(max(abs(x - X[0]), abs(y - X[1])), w + junctions.RADII["residential"], (x, y))
        stops = [c for c in chunks if c["m"] == junctions.STOP_LINE["m"] and c["w"] == junctions.STOP_LINE["w"]]
        self.assertEqual(len(stops), 4, "a stop line on each approach")
        for c in stops:                         # on the approach half, beyond the crosswalk
            a, b = np.array(c["n"][0][:2]), np.array(c["n"][-1][:2])
            self.assertLess(np.hypot(*(b - a)), w)
        fills = [c for c in chunks if c.get("poly")]
        self.assertEqual(len(fills), 4, "the corner asphalt")
        for c in corners:                       # the arc keeps RADIUS from its centre, between the curbs
            arc = c["arc"]
            d = np.hypot(arc[:, 0] - X[0], arc[:, 1] - X[1])
            self.assertTrue((d > w - 0.5).all(), d.min())
        near = [r for r in runs if np.hypot(*(r["pts"][0, :2] - X)) < 30 or np.hypot(*(r["pts"][-1, :2] - X)) < 30]
        for r in near:                          # sidewalk ends at a corner: no end cap there
            for end, cap in ((r["pts"][0], r["caps"][0]), (r["pts"][-1], r["caps"][1])):
                if np.hypot(*(end[:2] - X)) < 30:
                    self.assertFalse(cap)
        with tempfile.TemporaryDirectory() as d:
            mesh = __import__("roadmesh").build(FRAME, chunks, flat, (0.0, 0.0, 0.0))
            path, n = roads.write_tile(d, "/vfs", 1, 0, 0, chunks, walks, mesh)
            import cdae
            shape = cdae.read(os.path.join(d, "walks_1_0_0.cdae"))
            names = [m["name"] for m in shape["materials"]]      # the ones it uses, in the list's order (cdae.encode)
        self.assertEqual(names, [m for m in sidewalks.MATERIALS if m in names])
        self.assertIn("curbs", names)

    def test_acute_corner_is_rounded(self):
        # two streets leaving a junction 30 degrees apart (a triangular block's tip, Fells Point, report #46): a curb
        # return round the tip, not the sidewalks meeting in a wedge
        import junctions
        X = (120.0, 120.0)
        c30 = (120 + 180 * math.cos(math.radians(30)), 120 + 180 * math.sin(math.radians(30)))
        arms = [[X, (300, 120)], [X, c30], [X, (-60, 120)]]
        f = features(arms, ["residential"] * 3)
        walks = []
        roads.build_tile(FRAME, 0, 0, [f], flat, lambda la, lo: np.ones(np.shape(la), bool), walks=walks)
        corners = [w["corner"] for w in walks if "corner" in w]
        tips = [c for c in corners if np.mean(c["arc"][:, 1]) > 120 and np.mean(c["arc"][:, 0]) > 125
                and np.mean(c["arc"][:, 1]) < 120 + (np.mean(c["arc"][:, 0]) - 120) * 0.6]
        self.assertEqual(len(tips), 1, "the tip has its curb return")
        arc = tips[0]["arc"][:, :2]
        self.assertLess(float(np.hypot(*(arc - np.array(X)).T).min()), 40.0)
        self.assertLessEqual(junctions.ACUTE_R_MIN, junctions.RADII["residential"])

    def test_junction_short_connector_no_corner_on_roads(self):
        import junctions
        # two parallel streets joined by an 8 m connector (two junctions 8 m apart): no curb return
        # may put slab on a carriageway; crosswalks never cross another road
        arms = [[(-200, 100), (0, 100)], [(0, 100), (200, 100)], [(-200, 108), (0, 108)], [(0, 108), (200, 108)],
                [(0, 100), (0, 108)]]
        f = features(arms, ["residential"] * 5)
        walks = []
        chunks = roads.build_tile(FRAME, -1, 0, [f], flat, lambda la, lo: np.ones(np.shape(la), bool), walks=walks)
        w = roads.carriageway("residential", "paved", True) / 2
        lines = [np.array([(-200, 100), (200, 100)]), np.array([(-200, 108), (200, 108)]), np.array([(0, 100), (0, 108)])]
        for c in [wk["corner"] for wk in walks if "corner" in wk]:
            probe = c["arc"][:, :2] + c["inward"] * 1.0
            for ln in lines:
                self.assertGreater(junctions._seg_dist(probe, ln).min(), w - 0.5)
        for c in chunks:
            if c["m"] == junctions.CROSSWALK["m"]:
                a, b = np.array(c["n"][0][:2]), np.array(c["n"][-1][:2])
                for ln in lines:
                    if junctions._seg_dist(np.array([(a + b) / 2]), ln)[0] > 1.0:
                        self.assertFalse(junctions._crosses(a, b, ln))

    def test_offset_junction_corners_across_the_connector(self):
        import junctions
        # two junctions ~10 m apart on a diagonal connector no longer than the streets are wide (the user's
        # Fells Point junction): every quadrant gets a curb return, turning onto the connector's edge
        # at one node and off at the other, none on a carriageway, and the connector keeps no sidewalk
        A, B = (120.0, 120.0), (127.0, 113.0)
        arms = [[A, (120, 300)], [A, (-60, 120)], [A, B], [B, (127, -60)], [B, (300, 113)]]
        f = features(arms, ["residential"] * 5)
        walks = []
        roads.build_tile(FRAME, 0, 0, [f], flat, lambda la, lo: np.ones(np.shape(la), bool), walks=walks)
        corners = [wk["corner"] for wk in walks if "corner" in wk]
        self.assertEqual(len(corners), 4)
        w = roads.carriageway("residential", "paved", True) / 2
        lines = [np.array(a, np.float64) for a in arms]
        for c in corners:
            probe = c["arc"][:, :2] + c["inward"] * 1.0
            for ln in lines:
                self.assertGreater(junctions._seg_dist(probe, ln).min(), w - 0.5 - roads.PARKING_M)
        mid = np.array([(A[0] + B[0]) / 2, (A[1] + B[1]) / 2])
        for r in [wk for wk in walks if "pts" in wk]:
            self.assertGreater(np.hypot(*(r["pts"][:, :2] - mid).T).min(), w, "no sidewalk along the connector")

    def test_cobblestone_strips_no_paint(self):
        self.assertEqual(roads.surface_kind("residential", "paving_stones"), "cobble")
        f = features([[(-300, 50), (300, 50)]], ["tertiary"], surfaces=[(0, "paving_stones")])
        chunks = roads.build_tile(FRAME, 0, 0, [f], flat, lambda la, lo: np.ones(np.shape(la), bool))
        cob = [c for c in chunks if c["m"] == roads.LOOK["cobble"]["m"]]
        w = roads.carriageway("tertiary", "cobble", True)
        n = max(1, int(round(w / roads.LOOK["cobble"]["strip"])))
        self.assertEqual(len(cob), n, "parallel strips across the width")
        self.assertTrue(all(abs(c["w"] - w / n) < 0.01 for c in cob))
        self.assertTrue(any(c["m"] == roads.SIDEWALK["m"] for c in chunks), "cobbled city streets keep sidewalks")
        self.assertFalse(any(c["m"].startswith("line_") for c in chunks), "no lines painted on cobbles")

    def test_level_one_keeps_only_the_flagged_bridge_range(self):
        f = features([[(0, 0), (200, 0)]] * 3, ["trunk"] * 3,
                     levels=[(0, 1.0), (1, 1.0), (2, 2.0)],
                     flags=[(1, "is_bridge", 0.25, 0.5)])
        self.assertEqual(roads.tag_level_ranges(f, 0), [])
        self.assertEqual(roads.tag_level_ranges(f, 1), [(0.25, 0.5, "bridge")])
        self.assertEqual(roads.tag_level_ranges(f, 2), [(0.0, 1.0, "bridge")])

    def test_tower_passages_stay_bridge(self):
        """Tower Bridge: level 1 over 0.03-0.88, flags bridge / tunnel (through a tower, ~10 m) / bridge / tunnel /
        bridge: one bridge (the touching ranges merged, tunnel winning, made it a tunnel left out under water)."""
        fl = [(0, "is_bridge", 0.03, 0.34), (0, "is_tunnel", 0.34, 0.37), (0, "is_bridge", 0.37, 0.56),
              (0, "is_tunnel", 0.56, 0.59), (0, "is_bridge", 0.59, 0.88)]
        f = features([[(-190, 0), (190, 0)]], ["trunk"], levels=[(0, 1.0, 0.03, 0.88)], flags=fl)
        (a, b, k), = roads.level_ranges(f, 0)
        self.assertEqual(k, "bridge")
        self.assertAlmostEqual(a, 0.03, places=5)
        self.assertAlmostEqual(b, 0.88, places=5)
        # a real tunnel next to a bridge stays a tunnel; a level range where no flag is keeps its kind
        f2 = features([[(-500, 0), (500, 0)]], ["trunk"], levels=[(0, -1.0, 0.0, 0.2)],
                      flags=[(0, "is_bridge", 0.2, 0.3), (0, "is_tunnel", 0.3, 0.8)])
        self.assertEqual([k for _, _, k in roads.level_ranges(f2, 0)], ["tunnel", "bridge", "tunnel"])

    def test_short_mapped_bridge_keeps_geometry_and_level(self):
        """Oberstattgutbach's 9.18 m bridge on a 12.9 km feature must not disappear into the ground cutout."""
        a, b = 0.9578909277915955, 0.9586033225059509
        f = features([[(0, 0), (12900.058324, 0)]], ["tertiary"],
                     flags=[(0, "is_bridge", a, b)], levels=[(0, 2.0, a, b)])
        ground = roads.ground_parts(f, 0)
        deck = roads.bridge_parts(f, 0)
        self.assertEqual(len(deck), 1, "a real bridge survives even below 0.1% of its parent road")
        self.assertEqual(roads.BridgeProfiles.levels_of(f, 0), [2.0])
        self.assertEqual(len(ground), 2)
        np.testing.assert_allclose(ground[0][-1], deck[0][0], atol=1e-12)
        np.testing.assert_allclose(deck[0][-1], ground[1][0], atol=1e-12)
        length = (deck[0][-1, 0] - deck[0][0, 0]) * M_LON
        self.assertAlmostEqual(length, 9.19, places=2)

    def test_short_mapped_bridge_level_without_an_explicit_level(self):
        f = features([[(0, 0), (13000, 0)]], ["tertiary"],
                     flags=[(0, "is_bridge", 0.5, 0.5007)])
        self.assertEqual(roads.BridgeProfiles.levels_of(f, 0), [1.0])

    def test_short_ground_piece_between_bridges_on_a_long_segment(self):
        """The Transfăgărășan is one 24.5 km segment with a tunnel (no _deck_gaps): the 24 m of ground between two stream
        bridges stay a ground piece, as on a short segment. A share of the segment as the least piece dropped them:
        grass between the decks."""
        for length in (1200.0, 24545.0):
            f = features([[(0, 0), (length, 0)]], ["primary"],
                         flags=[(0, "is_bridge", 1000.0 / length, 1015.7 / length),
                                (0, "is_bridge", 1039.7 / length, 1087.5 / length),
                                (0, "is_tunnel", 1100.0 / length, 1150.0 / length)])
            pieces = [float(np.ptp(p[:, 0])) * M_LON for p in roads.ground_parts(f, 0)]
            self.assertTrue(any(abs(m - 24.0) < 0.05 for m in pieces), (length, pieces))

    def test_short_ground_piece_at_a_segment_end(self):
        """A 4.41 km motorway segment starts 3.65 m before its bridge (Grafenstein): those 3.65 m are its first ground
        piece."""
        length = 4410.0
        f = features([[(0, 0), (length, 0)]], ["motorway"], flags=[(0, "is_bridge", 3.65 / length, 60.0 / length)])
        first = roads.ground_parts(f, 0)[0]
        self.assertAlmostEqual(float(first[0, 0] - LON) * M_LON, 0.0, places=3)
        self.assertAlmostEqual(float(np.ptp(first[:, 0])) * M_LON, 3.65, delta=0.01)

    def test_no_ground_piece_between_ranges_one_float32_step_apart(self):
        """A bridge ending one float32 step (1.5 mm on 24.5 km) before a tunnel starts leaves no ground piece there."""
        length = 24545.0
        a = np.float32(0.5)
        b = np.nextafter(a, np.float32(1.0))
        f = features([[(0, 0), (length, 0)]], ["primary"],
                     flags=[(0, "is_bridge", 0.4, float(a)), (0, "is_tunnel", float(b), 0.6)])
        pieces = [float(np.ptp(p[:, 0])) * M_LON for p in roads.ground_parts(f, 0)]
        self.assertEqual(len(pieces), 2, pieces)
        self.assertTrue(all(m > 100.0 for m in pieces), pieces)

    def test_long_segment_with_a_short_ground_piece_is_a_road(self):
        """A 24.5 km segment that is bridge but for its last 20 m keeps its road spec (those 20 m are built); a segment
        bridge from end to end has none."""
        length = 24545.0
        f = features([[(0, 0), (length, 0)], [(0, 50), (length, 50)]], ["primary", "primary"],
                     flags=[(0, "is_bridge", 0.0, (length - 20.0) / length), (1, "is_bridge", 0.0, 1.0)])
        specs = roads.road_specs(f)
        self.assertIsNotNone(specs[0])
        self.assertIsNone(specs[1])

    def test_partial_bridge_kept_and_decked(self):
        # 400 m street with a mapped bridge on 40-60 % of it: ground parts drawn, the
        # bridge part a deck between the two abutments' heights (the ground slopes 5 % east)
        f = features([[(-200, 50), (200, 50)]], ["secondary"], flags=[(0, "is_bridge", 0.4, 0.6)])
        (a, b, k), = roads.level_ranges(f, 0)
        self.assertAlmostEqual(a, 0.4, places=5)
        self.assertAlmostEqual(b, 0.6, places=5)
        self.assertEqual(k, "bridge")
        self.assertEqual(len(roads.ground_parts(f, 0)), 2)
        self.assertEqual(len(roads.bridge_parts(f, 0)), 1)
        self.assertIsNotNone(roads.road_specs(f)[0], "a street with a bridge in it stays")
        self.assertIsNotNone(roads.bridge_specs(f)[0])
        # (OpenStreetMap's lane count makes the deck as wide as the road: a 4-lane bridge drawn at its class's 8 m,
        #)
        f4 = features([[(-200, 50), (200, 50)]], ["secondary"], flags=[(0, "is_bridge", 0.4, 0.6)])
        f4.attrs["osm_lanes"] = np.array([4.0])
        self.assertEqual(roads.bridge_specs(f4)[0].lanes, 4)
        self.assertAlmostEqual(roads.bridge_specs(f4)[0].width, roads.road_specs(f4)[0].width, places=6)
        self.assertGreater(roads.bridge_specs(f4)[0].width, roads.STYLE["secondary"][0] + 2.0)

        def slope(la, lo):
            e, _, _ = FRAME.geodetic_to_enu(np.asarray(la), np.asarray(lo), 0.0)
            return 10.0 + 0.05 * e
        chunks = roads.build_tile(FRAME, -1, 0, [f], slope)
        decks = [c for c in chunks if c.get("deck")]
        self.assertTrue(decks)
        for c in decks:
            for x, y, z in c["n"]:
                self.assertTrue(-41 <= x <= 1, x)              # the bridge range, clipped to the tile
                self.assertAlmostEqual(z, 10.0 + 0.05 * x, delta=0.3)   # straight between abutments
        asphalt = [c for c in chunks if c["m"] == roads.LOOK["paved"]["m"] and not c.get("deck")]
        for c in asphalt:
            for x, _, _ in c["n"]:
                self.assertFalse(-39 < x < -1, x)               # no ground road over the bridge range
        tunnel = features([[(-200, 50), (200, 50)]], ["secondary"], flags=[(0, "is_tunnel", 0.0, 1.0)])
        self.assertIsNone(roads.road_specs(tunnel)[0])
        self.assertIsNone(roads.bridge_specs(tunnel)[0])

    def test_offset_and_colour(self):
        pts = np.array([[0.0, 0, 5], [10, 0, 5], [10, 10, 5]])
        o = roads.offset_polyline(pts, 1.0)
        self.assertTrue(np.allclose(o[0], [0, 1, 5]) and np.allclose(o[-1], [9, 10, 5]))
        self.assertTrue(np.allclose(o[1], [9, 1, 5]), "mitred corner")
        self.assertEqual(roads.centre_colour(-76.6), "line_yellow")
        self.assertEqual(roads.centre_colour(12.5), "line_white")
        # the Americas' yellow centre line: double solid in town, broken (MUTCD 10 ft / 30 ft) on a rural two-lane road;
        # elsewhere one broken white line (the Gotthard road), its dashes the country's (DE: 6 m / 12 m)
        sp = roads.Spec(7.0, "paved", False, "primary", False)
        line = np.array([[0.0, 0, 5], [100, 0, 5]])
        centre = lambda s, lon, c=None: [(lk, ln) for lk, w, ln in roads.extras(s, line, lon, country=c)
                                         if lk.get("kind") == "centre"]
        town = centre(sp._replace(urban=True), -76.6, "US")
        self.assertEqual(len(town), 2)
        self.assertTrue(all(lk["m"] == "line_yellow" for lk, _ in town))
        rural = centre(sp, -76.6, "US")
        self.assertTrue(all(lk["m"] == "line_yellow" for lk, _ in rural))
        self.assertEqual(len(rural), 9, "a 3.05 m dash every 12.19 m along 100 m")
        self.assertAlmostEqual(float(rural[0][1][-1][0] - rural[0][1][0][0]), 3.05, places=2)
        de = centre(sp, 8.6, "DE")
        self.assertTrue(all(lk["m"] == "line_white" for lk, _ in de))
        self.assertEqual(len(de), 6, "6 m dashes every 18 m along 100 m")

    def test_feature_in_two_cells_once_and_deterministic(self):
        f = features([[(-300, 50), (300, 50)]], ["primary"])
        a = roads.build_tile(FRAME, 0, 0, [f, f], flat)
        b = roads.build_tile(FRAME, 0, 0, [f], flat)
        self.assertEqual(a, b)

    def test_write_tile(self):
        with tempfile.TemporaryDirectory() as tmp:
            path, n = roads.write_tile(tmp, "/temp/beamngEarth/s", 3, -1, 2, [{"m": "x", "w": 1, "tl": 1, "p": 1, "n": [[0, 0, 0], [1, 0, 0]]}])
            self.assertEqual((path, n), ("/temp/beamngEarth/s/roads_3_-1_2.json", 1))
            with open(os.path.join(tmp, "roads_3_-1_2.json")) as fh:
                self.assertEqual(json.load(fh)["chunks"][0]["m"], "x")


    def test_collider_boxes_deck(self):
        deck = {"deck": True, "w": 8, "n": [[0, 0, 10], [50, 0, 12]]}
        boxes = roads.collider_boxes(None, [deck, {"w": 6, "n": [[0, 0, 0], [5, 0, 0]]}])
        self.assertEqual(list(boxes), ["deck"])
        b = np.array(boxes["deck"])                    # every piece with the point before it: the span covered
        self.assertTrue(b[:, 0].min() < 0 and b[:, 3].max() > 50 and b[:, 1].min() <= -4.5 and b[:, 4].max() >= 4.5)
        self.assertTrue(b[:, 2].min() < 9 and b[:, 5].max() >= 14)
        self.assertEqual(roads.collider_boxes(None, None), {})





class PaintRoadsTest(unittest.TestCase):
    def grid(self, n=128):
        rows = np.arange(n)[:, None]
        cols = np.arange(n)[None, :]
        lat = LAT + (n / 2 - rows) * 2 / M_LAT + np.zeros((1, n))
        lon = LON + (cols - n / 2) * 2 / M_LON + np.zeros((n, 1))
        return lat, lon

    def test_affine(self):
        lat, lon = self.grid()
        f = sf.grid_affine(lat, lon)
        c, r = f(lon[10, 20], lat[10, 20])
        self.assertAlmostEqual(float(c), 20, places=3)
        self.assertAlmostEqual(float(r), 10, places=3)

    def test_paved_and_dirt_painted_at_width(self):
        lat, lon = self.grid()
        f = features([[(-200, 0), (200, 0)], [(20, -200), (20, 200)]], ["residential", "track"])
        idx = np.full(lat.shape, sf.GRASS, np.uint8)
        out = sf.paint_roads(idx, lat, lon, [f], 2.0)
        self.assertEqual(int(out[64, 10]), sf.ASPHALT, "on the east-west street")
        self.assertEqual(int(out[64 - 6, 10]), sf.GRASS, "12 m north of it: off the 8 m street (6 m + strips)")
        self.assertEqual(int(out[30, 74]), sf.DIRT, "on the track (20 m east)")
        self.assertEqual(int(out[64, 74]), sf.ASPHALT, "paved wins at the crossing")
        self.assertEqual(int(idx[64, 10]), sf.GRASS, "input untouched")

    def test_single_sidewalk_extends_the_ground_material_on_its_own_side(self):
        lat, lon = self.grid()
        f = features([[(-200, 0), (200, 0)]], ["residential"], widths=[(0, 8)])
        f.attrs["osm_sidewalk"] = np.array(["left"])
        out = sf.paint_roads(np.full(lat.shape, sf.GRASS, np.uint8), lat, lon, [f], 2.0)
        self.assertEqual(out[61, 10], sf.ASPHALT)
        self.assertEqual(out[67, 10], sf.VERGE)

    def test_bare_verge_beside_roads(self):
        """Grass tufts stood on the asphalt along road edges: a road without sidewalks gets a
        bare verge (VERGE_M a side) where the ground carries grass; rock stays rock."""
        lat, lon = self.grid()
        f = features([[(-200, 0), (200, 0)]], ["residential"])
        out = sf.paint_roads(np.full(lat.shape, sf.GRASS, np.uint8), lat, lon, [f], 2.0)
        col = [int(v) for v in out[:, 10]]
        self.assertEqual(col[64 - 2], sf.ASPHALT, "4 m north: the 8 m road's edge, painted")
        self.assertEqual(col[64 + 2], sf.ASPHALT, "4 m south: likewise (centred, not half a sample off)")
        self.assertEqual((col[64 - 3], col[64 + 3]), (sf.VERGE, sf.VERGE), "6 m either side: the verge")
        self.assertEqual(col[64 - 6], sf.GRASS, "12 m north: grass again")
        rock = sf.paint_roads(np.full(lat.shape, sf.ROCK, np.uint8), lat, lon, [f], 2.0)
        self.assertEqual(int(rock[64 - 3, 10]), sf.ROCK)
        f9 = features([[(-200, 0), (200, 0)]], ["residential"], widths=[(0, 9.0)])
        out9 = sf.paint_roads(np.full(lat.shape, sf.GRASS, np.uint8), lat, lon, [f9], 2.0)
        n = int((out9[:, 10] == sf.ASPHALT).sum())
        self.assertGreaterEqual(n * 2.0, 9.0, "a 9 m road painted at least 9 m wide (was 8)")

    def test_painted_where_longitude_exceeds_latitude(self):
        """Auckland's Northwestern Motorway (lon 174.6 > lat -36.8) drove as grass under its painted asphalt: the
        bridge and tunnel code, run first, had kept the features' lon / lat boxes in one column order and paint_roads
        read them in another. Where longitude exceeds latitude, that box lay off the grid for every road reaching past
        it to the west or north. Here a road crosses the grid; the boxes are made first, as ground.build does."""
        shift = np.array([174.6 - LON, -36.8 - LAT])
        lat, lon = self.grid()
        lat, lon = lat + shift[1], lon + shift[0]
        f = features([[(-200, 0), (200, 0)]], ["residential"])
        f.lonlat = f.lonlat + shift
        roads._feature_boxes(f)
        out = sf.paint_roads(np.full(lat.shape, sf.GRASS, np.uint8), lat, lon, [f], 2.0)
        self.assertEqual(int(out[64, 10]), sf.ASPHALT)

    def test_cobbles_under_the_tyres(self):
        lat, lon = self.grid()
        f = features([[(-200, 0), (200, 0)]], ["residential"], surfaces=[(0, "paving_stones")])
        out = sf.paint_roads(np.full(lat.shape, sf.GRASS, np.uint8), lat, lon, [f], 2.0)
        self.assertEqual(int(out[64, 10]), sf.COBBLE)
        self.assertEqual(sf.MATERIALS[sf.COBBLE][1], "COBBLESTONE")
        self.assertEqual(sf.DIRT, len(sf.MATERIALS) - 1, "dirt still last")

    def test_a_tunnels_open_section_painted(self):
        # a 'tunnel' in the map lying open (grading.Grader.open_tunnels): road, not grass (Central Park)
        lat, lon = self.grid()
        f = features([[(-200, 0), (200, 0)]], ["residential"], flags=[(0, "is_tunnel")])
        idx = np.full(lat.shape, sf.GRASS, np.uint8)
        self.assertEqual(int(sf.paint_roads(idx, lat, lon, [f], 2.0)[64, 10]), sf.GRASS, "a tunnel: not painted")
        la = np.array([LAT, LAT])
        lo = LON + np.array([-200.0, 200.0]) / M_LON
        out = sf.paint_roads(idx, lat, lon, [f], 2.0, extra=[(la, lo, roads.Spec(7.0, "paved", False, "residential"))])
        self.assertEqual(int(out[64, 10]), sf.ASPHALT)


class UrbanBesideTest(unittest.TestCase):
    def test_a_highway_through_a_built_up_strip_is_not_a_town_street(self):
        # the land cover counts the pavement itself as built-up: a road is urban only with built-up land beside it too
        # (the Eyre Highway through Eucla got footpaths and street furniture)
        f = features([[(0, 0), (400, 0)], [(0, 100), (400, 100)]], ["trunk", "residential"])

        def pavement_only(lat, lon):            # built-up within 6 m of the first road's line, and around the second
            e, n, _ = FRAME.geodetic_to_enu(np.asarray(lat), np.asarray(lon), 0.0)
            n = np.asarray(n)
            return (np.abs(n) < 6.0) | (np.abs(n - 100.0) < 60.0)
        specs = roads.road_specs(f, pavement_only)
        self.assertFalse(specs[0].urban, "built-up only on its own pavement")
        self.assertTrue(specs[1].urban, "built-up beside it")
        self.assertFalse(roads.has_sidewalks(specs[0]))

    def test_a_trunk_needs_a_town_on_both_sides(self):
        # a roadhouse on one side of a highway is no town's main street (Eucla: one side 33 %, the other 0 %)
        f = features([[(0, 0), (400, 0)], [(0, 200), (400, 200)]], ["trunk", "residential"])

        def one_side(lat, lon):                 # the pavement and 40 m north of each road built-up
            e, n, _ = FRAME.geodetic_to_enu(np.asarray(lat), np.asarray(lon), 0.0)
            n = np.asarray(n)
            return ((n > -6.0) & (n < 40.0)) | ((n > 194.0) & (n < 240.0))
        specs = roads.road_specs(f, one_side)
        self.assertFalse(specs[0].urban, "a trunk with built-up land on one side only")
        self.assertTrue(specs[1].urban, "a street with houses on one side is still a town street")
        both = roads.road_specs(f, lambda lat, lon: np.ones(np.shape(lat), bool))
        self.assertTrue(both[0].urban and roads.has_sidewalks(both[0]), "a town's main street on a highway")

    def test_the_shares_are_of_the_length_not_of_the_vertices(self):
        # 700 m through fields on two vertices, then nine in the last 60 m where it bends into a village: by its
        # vertices the road was built-up, by its length it is not
        bend = [(700.0 + 6.0 * k, 0.3 * k * k) for k in range(1, 10)]
        f = features([[(0, 0), (700, 0)] + bend, [(0, 0), (700, 0)]], ["primary", "primary"])

        def village(lat, lon):                  # all built-up past 640 m east
            e, n, _ = FRAME.geodetic_to_enu(np.asarray(lat), np.asarray(lon), 0.0)
            return np.asarray(e) > 640.0
        specs = roads.road_specs(f, village)
        self.assertFalse(specs[0].urban, "a village at its end is no town street throughout")
        self.assertFalse(roads.has_sidewalks(specs[0]))
        town = roads.road_specs(f, lambda lat, lon: np.asarray(
            FRAME.geodetic_to_enu(np.asarray(lat), np.asarray(lon), 0.0)[0]) > 100.0)
        self.assertTrue(town[0].urban, "built-up along most of its length")

    @staticmethod
    def _named(lines, classes, names):
        f = features(lines, classes)
        f.attrs["name"] = np.array(names)
        return f

    @staticmethod
    def _east(test):
        def fn(lat, lon):
            e, _n, _ = FRAME.geodetic_to_enu(np.asarray(lat), np.asarray(lon), 0.0)
            return test(np.asarray(e))
        return fn

    def test_a_short_piece_takes_its_street_s_context(self):
        """Völkermarkt's Seenstraße: a 21 m piece between two junctions, three of its four land-cover points built-up
        (a house at the corner, the junction's pavement), got parking lanes (10.8 m) between the 6.2 m rural street it
        continues and the primary it meets."""
        f = self._named([[(-200, 0), (0, 0)], [(0, 0), (20, 0)], [(20, -100), (20, 100)]],
                        ["tertiary", "tertiary", "primary"], ["Seenstraße", "Seenstraße", ""])
        corner = self._east(lambda e: (e > 5.0) & (e < 60.0))
        own = roads.road_specs(f, None)
        specs = roads.road_specs(f, corner)
        self.assertFalse(specs[0].urban)
        self.assertFalse(specs[1].urban, "the street it continues is rural")
        self.assertEqual(specs[1].width, specs[0].width)
        self.assertEqual(specs[1].width, own[1].width)

    def test_a_short_piece_in_town_stays_a_town_street(self):
        """A short piece of a town street over a gap in the land cover (a square, a park's corner) keeps its street's
        parking lanes and sidewalks."""
        f = self._named([[(-200, 0), (0, 0)], [(0, 0), (20, 0)], [(20, 0), (220, 0)]],
                        ["residential"] * 3, ["Hauptstraße"] * 3)
        gap = self._east(lambda e: (e < -5.0) | (e > 25.0))
        specs = roads.road_specs(f, gap)
        self.assertTrue(specs[0].urban and specs[2].urban)
        self.assertTrue(specs[1].urban, "both ends a town street of its name")
        self.assertEqual(specs[1].width, specs[0].width)

    def test_a_short_piece_keeps_its_own_context_otherwise(self):
        """Another street's piece, a long piece, or neighbours that disagree: the land cover's own answer stays."""
        corner = self._east(lambda e: (e > 5.0) & (e < 60.0))
        other = self._named([[(-200, 0), (0, 0)], [(0, 0), (20, 0)]], ["tertiary"] * 2, ["Seenstraße", "Drauweg"])
        self.assertTrue(roads.road_specs(other, corner)[1].urban, "another name")
        long_ = self._named([[(-200, 0), (0, 0)], [(0, 0), (60, 0)]], ["tertiary"] * 2, ["Seenstraße"] * 2)
        self.assertTrue(roads.road_specs(long_, self._east(lambda e: (e > 5.0) & (e < 90.0)))[1].urban, "long enough")
        split = self._named([[(-200, 0), (0, 0)], [(0, 0), (20, 0)], [(20, 0), (220, 0)]],
                            ["tertiary"] * 3, ["Seenstraße"] * 3)
        east_town = self._east(lambda e: e > 5.0)
        got = roads.road_specs(split, east_town)
        self.assertFalse(got[0].urban)
        self.assertTrue(got[2].urban)
        self.assertTrue(got[1].urban, "a rural end and an urban end: its own")


class TileNeedsTest(unittest.TestCase):
    def test_the_cells_a_tile_asks_for(self):
        frame = geodesy.EnuFrame(43.2965, 5.3698)
        own = set(roads.cells_of_tile(frame, 0, 0))
        needs = roads.tile_needs(frame, 0, 0, buildings=True, widths=True, water_ring=3)
        self.assertEqual(len(needs), len(set(needs)), "no (cell, layer) twice")
        self.assertEqual({k for k, ly in needs if ly == "building_parts"}, own)   # the tile's own cells first
        self.assertEqual({ly for k, ly in needs[:len(own) * 5]}, {"roads", "infrastructure", "buildings",
                                                                    "building_parts", "water"})
        xs = sorted({k.x for k in own})
        ring = {k for k, ly in needs if ly == "buildings"}
        self.assertEqual(sorted({k.x for k in ring}), list(range(xs[0] - 2, xs[-1] + 3)))
        water = {k for k, ly in needs if ly == "water"}
        self.assertEqual(sorted({k.x for k in water}), list(range(xs[0] - 3, xs[-1] + 4)))
        far = [i for i, (k, ly) in enumerate(needs) if ly == "water" and k not in own]
        self.assertEqual(far, list(range(far[0], len(needs))), "the water ring last")
        bare = roads.tile_needs(frame, 0, 0, buildings=False, widths=False, water_ring=0)
        self.assertEqual({ly for _, ly in bare}, {"roads", "infrastructure"})
        import gradesep
        r = 2 if gradesep.ON else 1     # (grading's ring of roads; gradesep's neighbours of those when it is on)
        self.assertEqual(sorted({k.x for k, ly in bare if ly == "roads"}), list(range(xs[0] - r, xs[-1] + r + 1)))


class InGroundTest(unittest.TestCase):
    """Carriageways painted into the ground (roads.ROADS_IN_GROUND, the default): no carriageway meshes, the markings
    kept."""

    def setUp(self):
        self._rig, roads.ROADS_IN_GROUND = roads.ROADS_IN_GROUND, True

    def tearDown(self):
        roads.ROADS_IN_GROUND = self._rig

    def test_no_carriageway_mesh_markings_kept(self):
        f = features([[(-300, 50), (300, 50)]], ["primary"])
        chunks = roads.build_tile(FRAME, 0, 0, [f], flat)
        surfaces = {l["m"] for l in roads.LOOK.values()}
        self.assertFalse([c for c in chunks if c["m"] in surfaces], "no carriageway mesh")
        self.assertTrue([c for c in chunks if c["m"] not in surfaces], "its lines stay")


class NearNodePairsTest(unittest.TestCase):
    def test_the_grid_gives_the_all_pairs_scans_pairs_in_its_order(self):
        import math
        import junctions
        rng = np.random.default_rng(3)
        pos = rng.uniform(0.0, 200.0, (500, 2))
        r = junctions.MERGE_M
        scan = [(a, b) for a in range(len(pos)) for b in range(a + 1, len(pos))
                if math.hypot(*(pos[a] - pos[b])) < r]
        self.assertTrue(scan)
        self.assertEqual(list(junctions._near_node_pairs(pos, r)), scan)


class RingWidthTest(unittest.TestCase):
    def test_a_mapped_roundabout_is_as_wide_as_the_guides_make_it(self):
        ring = [(30 * np.cos(a), 30 * np.sin(a)) for a in np.linspace(0, 2 * np.pi, 25)]
        f = features([ring, ring, [(-100, 80), (100, 80)]], ["residential", "tertiary", "residential"])
        f.attrs["osm_junction"] = np.array(["roundabout", "roundabout", ""], object)
        f.attrs["osm_lanes"] = np.array([np.nan, 2.0, np.nan])
        sp = roads.road_specs(f, lambda la, lo: np.ones(np.shape(la), bool))
        self.assertAlmostEqual(sp[0].width, roads.RING_LANE_M)
        self.assertAlmostEqual(sp[1].width, roads.RING_LANE_M + roads.RING_EXTRA_LANE_M)
        self.assertFalse(sp[0].urban)                   # no parking lanes on the ring
        self.assertFalse(roads.has_sidewalks(sp[0]))
        self.assertTrue(sp[2].urban)                    # a street beside it as before


class TangentProfileTest(unittest.TestCase):
    def test_meets_its_ends_at_their_grades(self):
        """The cubic keeps the ends' heights and leaves / meets them at the approaches' grades."""
        s = np.linspace(0.0, 32.0, 65)
        z = roads.tangent_profile(s, 485.22, 486.35, 0.026, 0.020)
        self.assertAlmostEqual(float(z[0]), 485.22)
        self.assertAlmostEqual(float(z[-1]), 486.35)
        self.assertAlmostEqual(float((z[1] - z[0]) / (s[1] - s[0])), 0.026, delta=0.001)     # (0.5 m steps)
        self.assertAlmostEqual(float((z[-1] - z[-2]) / (s[-1] - s[-2])), 0.020, delta=0.001)

    # a 35 m deck over a stream on lidar: its curve solve stood 0.48 m over the cubic with nothing to clear and fell
    # into one abutment at -14 %
    S = np.array([0, 3.4, 6.8, 10.1, 13.5, 16.9, 20.5, 24.0, 27.6, 31.2, 34.8])
    GROUND = np.array([527.102, 526.912, 526.647, 526.524, 526.463, 524.880, 525.865, 525.874, 525.877, 525.917,
                       525.947])
    SOLVED = np.array([527.102, 527.059, 527.001, 526.934, 526.859, 526.779, 526.693, 526.607, 526.530, 526.463,
                       525.947])

    def test_a_deck_over_nothing_to_clear_is_the_cubic(self):
        """Its approaches at its ends are junctions at grade: they ask for nothing, the ground only for itself."""
        need = roads._deck_needs(self.S, self.SOLVED, self.GROUND + roads.DECK_CLEAR,
                                 [(0.0, 527.10), (34.77, 525.95)], 5.73)
        zt = roads.tangent_profile(self.S, 527.102, 525.947, -0.0316, -0.0051)
        got = roads._lift_tangent(self.S, zt, need, 0.08)
        np.testing.assert_allclose(got, zt)
        gr = np.diff(got) / np.diff(self.S)
        self.assertLess(float(np.max(np.abs(np.diff(gr)))), 0.012)      # (the solve: 12.5 %)

    def test_lifted_over_what_it_must_clear_keeping_its_ends(self):
        """A road under the middle with a clearance the solve reached: the cubic lifted to it, its ends' heights and
        grades as they were; one the solve fell short of only as high as the solve got over its corridor."""
        s = np.linspace(0.0, 100.0, 101)
        solved = 100.0 + 2.0 * np.sin(np.pi * s / 100.0)         # (2 m up over the road)
        need = roads._deck_needs(s, solved, np.full(101, 90.0), [(50.0, 96.0)], 5.0)
        self.assertAlmostEqual(float(need[50]), 101.0)
        self.assertEqual(float(need[29]), 90.0)                     # (DECK_CLEAR_REACH_M either side)
        low = float(roads._deck_needs(s, solved, np.full(101, 90.0), [(50.0, 99.0)], 5.0)[50])
        self.assertAlmostEqual(low, 100.0 + 2.0 * np.sin(0.3 * np.pi))         # (the corridor's lowest)
        zt = roads.tangent_profile(s, 100.0, 100.0, 0.0, 0.0)
        got = roads._lift_tangent(s, zt, need, 0.08)
        self.assertGreaterEqual(float(got[30:71].min()), 101.0 - roads.TANGENT_TOL_M)
        self.assertEqual((float(got[0]), float(got[-1])), (100.0, 100.0))
        self.assertLess(abs(float(got[1] - got[0])), 0.01)              # (leaves level, as the approach)
        self.assertIsNone(roads._lift_tangent(s, zt, need, 0.01))       # (too steep a lift: none)


if __name__ == "__main__":
    unittest.main()


class MedianTest(unittest.TestCase):
    def test_mapped_only_preserves_the_median(self):
        sp = roads.Spec(7.0, "paved", True, "secondary", True, 2.5, 1, None, None, 19.0)
        line = np.array([[0., 0., 0.], [50., 0., 0.]])
        with unittest.mock.patch.object(roads, "INFER_SIDEWALKS", False):
            for left_hand in (False, True):
                bands = [look for look, _, _ in roads.extras(sp, line, 0, left_hand) if look["m"] == roads.SIDEWALK["m"]]
                self.assertEqual([(b["median"], b["side"]) for b in bands], [(True, -1 if left_hand else 1)])

    def test_divided_road_has_a_median(self):
        # report #48 (Boston Street): the carriageways' inner sides a curbed band and lawn, not two sidewalks
        sp = roads.Spec(7.0, "paved", True, "secondary", True, 2.5, 1, None, None, 19.0)
        self.assertTrue(roads.has_median(sp))
        self.assertEqual(roads.walk_sides(sp), (-1,), "the sidewalk on the outer (right) side only")
        self.assertEqual(roads.median_side(sp), 1)
        pts = np.c_[np.arange(0.0, 50.1, 5.0), np.zeros(11), np.zeros(11)]
        walks = [(lk, w) for lk, w, _ in roads.extras(sp, pts, -76.6) if lk["m"] == roads.SIDEWALK["m"]]
        self.assertEqual(sorted(w for _, w in walks), [roads.MEDIAN_CURB_W, sp.walk], "a wide median: curb bands")
        narrow = sp._replace(median=11.0)           # Boston Street: 4.5 m of median, one island curb to curb
        walks = [w for lk, w, _ in roads.extras(narrow, pts, -76.6) if lk["m"] == roads.SIDEWALK["m"]]
        self.assertIn(1.85, walks)
        # two one-way streets a block apart: not a median
        far = sp._replace(median=60.0)
        self.assertFalse(roads.has_median(far))
        self.assertEqual(roads.walk_sides(far), (1, -1))

    def test_median_painted_lawn(self):
        import surface as sf
        n = 128
        rows = np.arange(n)[:, None]
        cols = np.arange(n)[None, :]
        lat = LAT + (n / 2 - rows) * 2 / M_LAT + np.zeros((1, n))
        lon = LON + (cols - n / 2) * 2 / M_LON + np.zeros((n, 1))
        f = features([[(-200, 0), (200, 0)], [(200, 22), (-200, 22)]], ["secondary", "secondary"])
        f.attrs["name"] = np.array(["Boston Street", "Boston Street"], object)
        out = sf.paint_roads(np.full(lat.shape, sf.GRASS, np.uint8), lat, lon, [f], 2.0)
        self.assertEqual(int(out[64 - 5, 64]), sf.LAWN, "between the carriageways (a wide median): lawn")
        self.assertEqual(int(out[64, 64]), sf.ASPHALT)


class WallRunsTest(unittest.TestCase):
    def test_no_wall_under_a_bridge_deck(self):
        # the Bruce Highway: beside a motorway under an overpass the ground is the
        # abutment's fill; the wall rose to it, through the deck
        xy = np.c_[np.zeros(21), np.arange(-20.0, 21.0, 2.0)]          # a wall line along a road at z 8
        z = np.full(len(xy), 8.0)
        deck = {"deck": True, "w": 10.0, "n": [[-50.0, 0.0, 16.0], [50.0, 0.0, 16.0]]}   # 8 m over it, 10 m wide
        under = roads._under_decks(xy, z, [deck])
        self.assertTrue(under[np.abs(xy[:, 1]) <= 5 + roads.WALL_DECK_MARGIN_M].all())
        self.assertFalse(under[np.abs(xy[:, 1]) > 5 + roads.WALL_DECK_MARGIN_M + 0.5].any())
        low = dict(deck, n=[[-50.0, 0.0, 9.0], [50.0, 0.0, 9.0]])      # a deck at the road's own level: its approach
        self.assertFalse(roads._under_decks(xy, z, [low]).any())

    def test_one_wall_over_a_wavering_cut(self):
        cut = np.array([0, 0.5, 2.5, 1.9, 2.2, 1.5, 0.9, 1.0, 2.4, 2.6, 1.3, 0.2, 0, 2.1, 0, 0, 0])
        w = roads._wall_runs(cut)
        self.assertTrue(w[2:11].all(), "one wall from 2 to 10 (the 0.9 / 1.0 dip filled)")
        self.assertFalse(w[:2].any() or w[11:].any(), "no stub for a lone 2.1 m sample")




class ChainResolveTest(unittest.TestCase):
    """BridgeProfiles._resolve: a cell loaded at a loose end can put a longer copy of a part already in the chain into
    the pool (its ends then new); the chain is followed on instead of failing (KeyError, a Chicago road tile,
   ), whatever order the set of keys comes in."""

    def test_short_adjacent_decks_are_solved_together(self):
        lines = [np.array([[0., 0.], [0., 12.]]), np.array([[6.5, 4.], [6.5, 22.]])]
        spec = type("Spec", (), {"width": 7.0})()
        pool = {(name, 0): (spec, xy, LAT, 1.0, 2) for name, xy in zip(("a", "b"), lines)}
        for cls, expected in ((roads.BridgeProfiles, sorted(pool)), (roads.TunnelProfiles, [("a", 0)])):
            with self.subTest(cls=cls.__name__):
                profiles = cls(FRAME, lambda key: None, lambda la, lo: np.zeros(np.shape(la)))
                self.assertEqual(profiles._resolve(("a", 0), pool, {}, set()), expected)

    def test_part_grown_by_a_loaded_cell(self):
        spec = type("Spec", (), {"width": 8.0})()

        def part(x0, x1):
            xy = np.array([[x0, 0.0], [x1, 0.0]])
            return (spec, xy, LAT, 1.0, 2)

        class Grown(roads.BridgeProfiles):
            def _load(self, key, pool, ground):
                if pool[("b", 0)][1][-1][0] < 300:
                    pool[("b", 0)] = (spec, np.array([[100.0, 0.0], [300.0, 0.0]]), LAT, 1.0, 9)

        for first in (("a", 0), ("b", 0)):
            res = Grown(FRAME, lambda key: None, lambda la, lo: np.zeros(np.shape(la)))
            pool = {("a", 0): part(0.0, 100.0), ("b", 0): part(100.0, 200.0)}
            if first == ("b", 0):
                pool = {("b", 0): pool[("b", 0)], ("a", 0): pool[("a", 0)]}
            self.assertEqual(res._resolve(("a", 0), pool, {}, set()), [("a", 0), ("b", 0)])
            self.assertEqual(float(pool[("b", 0)][1][-1][0]), 300.0)


class TunnelReachTest(unittest.TestCase):
    """a tunnel's portal inside the carriageway of a road crossing over it moves out past that road."""

    def _ranges(self, lines, classes, flags):
        return roads.level_ranges(features(lines, classes, flags=flags), 0)

    def test_a_portal_in_a_carriageway_moves_past_it(self):
        # the tunnel road east-west, 400 m, its tunnel -20 .. +20 m; a motorway crossing at +18 m
        got = self._ranges([[(-200.0, 0.0), (200.0, 0.0)], [(18.0, -100.0), (18.0, 100.0)]],
                           ["unclassified", "motorway"], [(0, "is_tunnel", 0.45, 0.55)])
        (a, b, k), = got
        self.assertEqual(k, "tunnel")
        self.assertAlmostEqual(a, 0.45, places=4)                # (the other portal: no road there)
        half = roads.road_specs(features([[(18.0, -100.0), (18.0, 100.0)]], ["motorway"]))[0].width / 2
        self.assertGreaterEqual(b * 400.0 - 200.0, 18.0 + half + roads.TUNNEL_PORTAL_CLEAR_M - 0.01)

    def test_a_portal_in_the_lanes_of_a_road_alongside_moves_into_the_tunnel(self):
        # a service tunnel mapped as a ground stretch in a motorway's lanes, its portal there (the Gotthard road tunnel's
        # service gallery at Goeschenen): the portal moves in until it is clear of the motorway
        got = self._ranges([[(-200.0, 0.0), (-40.0, 0.0), (200.0, -80.0)], [(-200.0, 2.0), (-20.0, 2.0)]],
                           ["service", "motorway"], [(0, "is_tunnel", 0.3, 1.0)])
        (a, b, k), = got
        self.assertEqual(k, "tunnel")
        self.assertGreater(a, 0.3 + 0.01)
        self.assertAlmostEqual(b, 1.0, places=4)
        # entirely in its lanes: no tunnel
        got = self._ranges([[(-200.0, 0.0), (200.0, 0.0)], [(-250.0, 1.0), (250.0, 1.0)]],
                           ["service", "motorway"], [(0, "is_tunnel", 0.45, 0.5)])
        self.assertEqual(got, [])

    def test_a_road_away_from_the_portal_or_joined_there_moves_nothing(self):
        for other in ([(60.0, -100.0), (60.0, 100.0)],     # 40 m outside the portal
                      [(0.0, -100.0), (0.0, 100.0)],       # over the middle, its carriageway inside
                      [(21.0, 0.0), (21.0, 100.0)]):       # a side road joining the approach (its end there)
            got = self._ranges([[(-200.0, 0.0), (200.0, 0.0)], other], ["unclassified", "motorway"],
                               [(0, "is_tunnel", 0.45, 0.55)])
            self.assertEqual([(round(a, 4), round(b, 4), k) for a, b, k in got], [(0.45, 0.55, "tunnel")], other)


class TunnelCoverRoadsTest(unittest.TestCase):
    """a covered tunnel section goes on until the road crossing over it is covered."""

    def test_a_short_arch_grows_under_the_whole_carriageway(self):
        import fast
        fast.require(95, "tunnel_cover_roads")
        s = np.arange(0.0, 72.1, 4.0)
        xy = np.c_[s, np.zeros_like(s)]
        kinds = np.zeros(len(s), np.int64)
        kinds[(s >= 16) & (s <= 24)] = 1                   # an 8 m arch ...
        road = np.array([[20.0, -50.0], [20.0, 50.0]])     # ... under a road 13 m wide crossing at 20 m
        out = np.asarray(fast._ef.tunnel_cover_roads(np.ascontiguousarray(xy), s, kinds, road, np.array([0, 2], np.int64),
                                                     np.array([6.5]), 2.0, 0.35, 15.0, 8.0))
        covered = s[out > 0]
        self.assertLessEqual(covered.min(), 20 - 8.5)
        self.assertGreaterEqual(covered.max(), 20 + 8.5)
        far = np.asarray(fast._ef.tunnel_cover_roads(np.ascontiguousarray(xy), s, kinds, road + [50.0, 0.0],
                                                     np.array([0, 2], np.int64), np.array([6.5]), 2.0, 0.35, 15.0, 8.0))
        np.testing.assert_array_equal(far, kinds)          # a road far from the arch: as it was

    def test_a_covered_run_grows_with_the_kind_of_its_own_end(self):
        # A full tube with a short low arch at its far end is one run; the road going on from its near portal (the
        # A2's Kollmanntunnel at Griffen) covered the open portal sample there as a low arch, the run's lowest kind:
        # a one-sample section that took the full tube's portal.
        import fast
        fast.require(123, "tunnel_cover_roads by its own end's kind")
        s = np.arange(0.0, 60.1, 4.0)
        xy = np.c_[s, np.zeros_like(s)]
        kinds = np.full(len(s), 2, np.int64)
        kinds[0] = 0
        kinds[-2:] = 1
        approach = np.array([[-30.0, -2.0], [0.0, 0.0]])  # ending at the portal, a few degrees off the axis
        out = np.asarray(fast._ef.tunnel_cover_roads(np.ascontiguousarray(xy), s, kinds, approach,
                                                     np.array([0, 2], np.int64), np.array([5.8]), 2.0, 0.35, 15.0,
                                                     8.0))
        self.assertEqual(out[0], 2)
        np.testing.assert_array_equal(out[1:], kinds[1:])


class WorldConventionTest(unittest.TestCase):
    def test_a_roads_line_lies_where_the_ground_puts_it_whatever_its_height(self):
        """The road lines' x, y are their points' at h = 0 (as the ground's samples: heightmap.surface), their z at the
        road's height: 13 km out at 1650 m the lines lay 2.8 m east and 2.0 m north of the asphalt painted into the
        ground (US-163, Utah)."""
        f = features([[(12700.0, 7750.0), (13200.0, 7750.0)]], ["primary"])
        got = {}
        for h in (10.0, 2000.0):
            out = []
            roads.build_tile(FRAME, 50, 30, [f], lambda la, lo, h=h: np.full(np.shape(la), h), roads_out=out)
            self.assertEqual(len(out), 1)
            got[h] = out[0][2]
        np.testing.assert_allclose(got[2000.0][:, :2], got[10.0][:, :2], atol=1e-6)
        self.assertGreater(float(np.min(got[2000.0][:, 2] - got[10.0][:, 2])), 1980.0)
        la, lo = f.lonlat[:, 1], f.lonlat[:, 0]
        e, n, _ = FRAME.geodetic_to_enu(la, lo, 0.0)
        np.testing.assert_allclose(got[2000.0][:, 0], e, atol=1e-6)
        np.testing.assert_allclose(got[2000.0][:, 1], n, atol=1e-6)


class RetainingWallTest(unittest.TestCase):
    def test_parapet_keeps_both_ground_parts_of_a_tunnel_road_clear(self):
        spec = roads.Spec(7., "paved", False, "secondary")
        def road(fid, x, y, z):
            return fid, spec, np.column_stack([x, y, np.full(len(x), z)]), LON

        upper = road("upper", [0, 140], [0, 0], 20.)
        before = road("lower", [30, 30], [-20, 20], 10.)
        after = road("lower", [110, 110], [-20, 20], 10.)
        for order in ([before, after], [after, before]):
            walls = roads.retaining_walls(FRAME, [upper, *order], lambda la, lo: np.full(np.shape(la), 10.),
                                          (-10., -30., 150., 30.))
            runs = [w["base"][:, 0] for w in walls if w.get("parapet") and np.min(w["top"]) > 20.]
            self.assertTrue(any(run.min() < 70 < run.max() for run in runs))
            for crossing in (30, 110):
                self.assertFalse(any(run.min() < crossing < run.max() for run in runs))

    def _walls(self, ground_n):
        """retaining_walls beside a primary road along y = 0 (x 0..200) at 10 m, the ground ground_n(north m) + 10."""
        spec = roads.road_specs(features([[(0.0, 0.0), (200.0, 0.0)]], ["primary"]), None)[0]
        pts = np.c_[np.arange(0.0, 201.0, 5.0), np.zeros(41), np.full(41, 10.0)]

        def elev(la, lo):
            _e, n, _ = FRAME.geodetic_to_enu(np.asarray(la), np.asarray(lo), np.zeros(np.shape(la)))
            return 10.0 + ground_n(np.asarray(n))
        return [w for w in roads.retaining_walls(FRAME, [("r", spec, pts, LON)], elev, (0.0, -128.0, 256.0, 128.0))
                if "base" in w]

    def test_a_cut_step_gets_its_wall_a_natural_bank_none(self):
        """The grading's cut: flat to the core's edge, then 3 m up within a metre: a wall. A natural bank 3 m high over
        3 m (US-163 in Utah, a low eroded bank): the terrain draws it, no wall."""
        import grading
        rh = roads.carriageway("primary", "paved", True, None, False) / 2
        edge = rh + grading.shoulder(roads.Spec(2 * rh, "paved", False, "primary")) + grading.WALL_FLAT_M
        step = self._walls(lambda n: np.clip((n - edge) / 0.8, 0.0, 1.0) * 3.0)
        self.assertTrue(step, "a cutting's step: a wall")
        bank = self._walls(lambda n: np.clip((n - edge + 1.0) / 3.0, 0.0, 1.0) * 3.0)
        self.assertFalse(bank, "a natural bank: no wall")


class BridgeReachTest(unittest.TestCase):
    def test_a_range_being_lengthened_is_not_read_half_made(self):
        """(another planning thread asking meanwhile got the map's ranges as the lengthened ones: a road's end 10 m out on
        its bridge, 5 m under it, on the A2 in 1 build of 15)"""
        levels = roads.levels
        f = features([[(-200, 0), (200, 0)], [(0, -100), (0, 100)]], ["motorway", "residential"], flags=[(0, "is_bridge", 0.49, 0.51)])
        meanwhile = []
        boxes = levels._feature_boxes

        def asked_meanwhile(feats):
            if not meanwhile:
                meanwhile.append(None)
                meanwhile[0] = levels._bridge_reach(feats, 0)["ranges"]
            return boxes(feats)
        with unittest.mock.patch.object(levels, "_feature_boxes", asked_meanwhile):
            got = levels._bridge_reach(f, 0)["ranges"]
        self.assertLess(got[0][0], 0.49, "the crossing under it lengthens it")
        self.assertEqual(meanwhile[0], got)


class WallBetweenRoadsTest(unittest.TestCase):
    """A main road along y = 0, a lane above it at y = 6, the grading's step between them at y = 2.75 (Plan.cut, no height:
    _between_cuts). The stone wall there drew nothing: the wall test read the lane's flat top."""
    MAIN = roads.Spec(8.0, "paved", False, "secondary")
    LANE = roads.Spec(4.0, "paved", False, "service")

    def plan(self, fid, y, cut_at=None, side=0, x=(0.0, 200.0)):
        xs = np.arange(x[0], x[1] + 0.1, 4.0)
        cut = np.full((len(xs) - 1, 6), np.nan)
        if cut_at is not None:
            cut[:, side] = cut_at
        half = (self.MAIN if fid == "main" else self.LANE).width / 2
        return SimpleNamespace(xy=np.c_[xs, np.full(len(xs), y)], z=np.full(len(xs), 10.0), cut=cut, rid=grading.road_id(fid), tunnel=False,
                               half=half + 1.0, road_half=half)

    def walls(self, plans, step=3.0, width=0.5, at=2.75, lane_y=6.0, made=()):
        def elev(la, lo):
            _e, n, _ = FRAME.geodetic_to_enu(np.asarray(la), np.asarray(lo), np.zeros(np.shape(la)))
            return 10.0 + step * np.clip((np.asarray(n) - at) / width, 0.0, 1.0)
        pts = lambda y: np.c_[np.arange(0.0, 201.0, 5.0), np.full(41, y), np.full(41, 10.0)]  # noqa: E731
        rows = [("main", self.MAIN, pts(0.0), LON), ("lane", self.LANE, pts(lane_y), LON)]
        return [w for w in roads.retaining_walls(FRAME, rows, elev, (0.0, -128.0, 256.0, 128.0), plans_at=lambda xy: plans)
                if "base" in w and not w.get("parapet")]

    def test_a_step_between_two_roads_gets_its_wall_at_the_step_facing_the_lower(self):
        got = self.walls([self.plan("main", 0.0, 2.75), self.plan("lane", 6.0, 3.25, 3)])
        self.assertEqual(len(got), 1)
        np.testing.assert_allclose(got[0]["base"][:, 1], 2.75, atol=0.01)
        self.assertGreater(float(got[0]["top"].max()), 12.9, "up to the upper road")
        self.assertLess(float(got[0]["toward"][:, 1].max()), 0.0, "its face toward the main road, to the south")

    def test_the_wall_keeps_off_the_lane_above_it(self):
        got = self.walls([self.plan("main", 0.0, 2.75)])[0]
        self.assertLessEqual(float(got["thick"].max()), 6.0 - 2.0 - 2.75, "no top over the lane")

    def cuts(self, plans, step=3.0, width=0.5, at=2.75, lane_y=6.0):
        """The lines the ground is cut along, beside the walls."""
        def elev(la, lo):
            _e, n, _ = FRAME.geodetic_to_enu(np.asarray(la), np.asarray(lo), np.zeros(np.shape(la)))
            return 10.0 + step * np.clip((np.asarray(n) - at) / width, 0.0, 1.0)
        pts = lambda y: np.c_[np.arange(0.0, 201.0, 5.0), np.full(41, y), np.full(41, 10.0)]  # noqa: E731
        rows = [("main", self.MAIN, pts(0.0), LON), ("lane", self.LANE, pts(lane_y), LON)]
        out = []
        roads.retaining_walls(FRAME, rows, elev, (0.0, -128.0, 256.0, 128.0), plans_at=lambda xy: plans, cut_lines=out)
        return out

    def test_with_a_lane_right_behind_it_only_the_step_stays_no_wall_on_the_lane(self):
        """(the upper carriageway 0.1 m behind the face: the top reached 0.5 m into it)"""
        p = [self.plan("main", 0.0, 2.75)]
        self.assertEqual(self.walls(p, lane_y=4.85), [], "no room for a wall's depth")
        self.assertTrue(self.cuts(p, lane_y=4.85), "the ground's step all the same")

    def test_its_top_keeps_off_the_lane_as_deep_as_the_room_is(self):
        got = self.walls([self.plan("main", 0.0, 2.75)], lane_y=5.05)[0]
        self.assertLessEqual(float(got["thick"].max()), 0.3)

    def test_the_ground_is_cut_inside_the_wall_at_its_levels(self):
        """(scenery.wallcut, in another process: the wall as decided here)"""
        p = [self.plan("main", 0.0, 2.75)]
        wall, cut = self.walls(p)[0], self.cuts(p)[0]
        self.assertGreater(float(cut["base"][:, 1].min()), 2.75, "behind the face")
        self.assertLess(float(cut["base"][:, 1].max()), 2.75 + float(wall["thick"].min()), "inside its body")
        np.testing.assert_allclose(cut["low"], 10.0, atol=0.01)
        np.testing.assert_allclose(cut["high"], 13.0, atol=0.01)
        np.testing.assert_allclose(cut["toward"], wall["toward"])

    def test_the_top_stays_on_the_upper_level_to_the_wall_s_ends(self):
        """(lowered at its ends the upper ground stood over it, a skirt of bare ground on top)"""
        got = self.walls([self.plan("main", 0.0, 2.75)])[0]
        np.testing.assert_allclose(got["top"], 13.0 + roads.walls.WALL_TOP_M, atol=0.01)

    def test_the_upper_level_is_read_at_the_road_beside_not_just_behind_the_step(self):
        """(a step a metre or more short of the upper road, still climbing 1.5 m behind it: 1.56 m read of a 5 m step, no wall,
        a tooth at the road's edge, Cap Corse)"""
        main, lane = self.plan("main", 0.0, 2.75), self.plan("lane", 9.0, 3.25, 3)
        got = self.walls([main, lane], step=5.0, width=4.0, lane_y=9.0)
        self.assertEqual(len(got), 1)
        np.testing.assert_allclose(got[0]["top"], 15.0 + roads.walls.WALL_TOP_M, atol=0.01)
        self.assertEqual(self.walls([main], step=5.0, width=4.0, lane_y=9.0), [], "without its plan: read 1.5 m behind it, a slope")

    def test_a_road_far_off_is_not_beside_it(self):
        """(a road across a valley, parallel and 390 m off: the upper level read there, 189 m over the road, Heiligenblut)"""
        main, far = self.plan("main", 0.0, 2.75), self.plan("lane", 40.0)
        self.assertEqual(self.walls([main, far], step=30.0, width=40.0), [], "read 1.5 m behind the step: 1.1 m, no wall")

    def test_a_road_within_the_room_s_reach_is_beside_it_one_past_it_not(self):
        walls = roads.walls
        xy = np.array([[0.0, 0.0], [200.0, 0.0]])
        mid, d, n = np.array([[100.0, 0.0]]), np.array([[1.0, 0.0]]), np.array([[0.0, 1.0]])
        reach = 4.0 + walls.BETWEEN_ROOM_M + 2.0            # (its half, the room, the other's half)
        for y, found in ((6.0, True), (reach, True), (reach + 0.1, False)):
            q = SimpleNamespace(xy=xy + (0.0, y), z=np.zeros(2), rid=2, tunnel=False, half=3.0, road_half=2.0)
            off, half = walls._road_beside(mid, n, d, [q], 1, 4.0)
            self.assertEqual(bool(np.isfinite(off[0])), found, y)
            if found:
                self.assertAlmostEqual(off[0], y)
                self.assertEqual(half[0], 2.0)

    def test_with_no_road_beside_the_level_is_read_just_behind_the_step(self):
        walls = roads.walls
        off, _half = walls._road_beside(np.array([[100.0, 0.0]]), np.array([[0.0, 1.0]]), np.array([[1.0, 0.0]]), [], 1, 4.0)
        self.assertTrue(np.isinf(off[0]))

    @staticmethod
    def beside_for_every_mid(mid, n_out, d, plans, rid, half):
        """_road_beside finding every mid's foot on every plan: what its choice of mids must not change. Pure."""
        walls = roads.walls
        cos_par = np.cos(np.radians(walls.BETWEEN_PARALLEL_DEG))
        off, out_half = np.full(len(mid), np.inf), np.zeros(len(mid))
        for q in plans:
            if q.rid == rid or q.tunnel or len(q.xy) < 2:
                continue
            foot, on, u, _j, _t = grading._foot(mid, np.asarray(q.xy, np.float64)[:, :2])
            v = foot - mid
            o = (v * n_out).sum(1)
            ok = (on & (np.abs((u * d).sum(1)) >= cos_par) & (o > 0) & (np.abs((v * d).sum(1)) < grading.VERTEX_STEP) & (o < off)
                  & (o - q.road_half <= half + walls.BETWEEN_ROOM_M))
            off[ok], out_half[ok] = o[ok], q.road_half
        return off, out_half

    def test_only_the_mids_in_reach_are_measured_with_the_same_result(self):
        """Roads beside a road of any direction, near the frame's origin and 1000 km from it, the next plan nearer or not."""
        rng = np.random.default_rng(5)
        found = 0
        for run in range(300):
            at = rng.choice([0.0, 1e6])
            turn = np.cumsum(rng.normal(0, 0.15, 40)) + rng.uniform(0, 2 * np.pi)
            xy = at + np.cumsum(np.c_[np.cos(turn), np.sin(turn)] * 4.0, axis=0)
            mid = (xy[:-1] + xy[1:]) / 2
            d = np.diff(xy, axis=0)
            d /= np.hypot(*d.T)[:, None]
            n = np.c_[-d[:, 1], d[:, 0]] * rng.choice([-1.0, 1.0])
            plans = []
            for k in range(int(rng.integers(1, 6))):
                i, j = sorted(rng.choice(len(xy), 2, replace=False))
                side = rng.uniform(-30, 30)
                line = xy[i:j + 1] + side * np.r_[n, n[-1:]][i:j + 1] + rng.normal(0, 0.3, (j + 1 - i, 2))
                plans.append(SimpleNamespace(xy=line, rid=int(rng.integers(1, 4)), tunnel=bool(rng.random() < 0.1), half=4.0,
                                             road_half=float(rng.uniform(1, 8))))
            got = roads.walls._road_beside(mid, n, d, plans, 1, 4.0)
            want = self.beside_for_every_mid(mid, n, d, plans, 1, 4.0)
            np.testing.assert_array_equal(got[0], want[0])
            np.testing.assert_array_equal(got[1], want[1])
            found += int(np.isfinite(want[0]).sum())
        self.assertGreater(found, 1000, "roads beside it found, or this tests nothing")

    def test_the_cut_goes_on_into_a_cutting_s_step_of_the_same_ground(self):
        """(the step between two roads turns into the upper road's cutting past the wall: a 5 m tooth 3 m from the line, Cap Corse)"""
        main, lane = self.plan("main", 0.0, 2.75), self.plan("lane", 8.0)
        main.cut[25:, 0], main.cut[25:, 1] = 6.0, 15.0
        wall, cut = self.walls([main, lane], step=8.0, width=8.0, lane_y=8.0)[0], self.cuts([main, lane], step=8.0, width=8.0, lane_y=8.0)[0]
        self.assertLess(float(wall["base"][:, 0].max()), 101.0)
        self.assertGreater(float(cut["base"][:, 0].max()), 190.0)

    def test_past_a_wall_s_end_the_step_goes_on_being_cut(self):
        """(a wall stops at a tight bend, say, the step doesn't: no ramp coming back in front of the road)"""
        p = [self.plan("main", 0.0, 2.75)]
        real = grading.bend_zone
        self.addCleanup(setattr, grading, "bend_zone", real)
        grading.bend_zone = lambda mid: np.asarray(mid)[:, 0] > 100.0
        wall, cut = self.walls(p)[0], self.cuts(p)[0]
        self.assertLess(float(wall["base"][:, 0].max()), 101.0)
        self.assertGreater(float(cut["base"][:, 0].max()), 190.0)

    def test_a_slope_with_room_for_it_stays_the_terrain(self):
        """(3 m over 8 m of room between two carriageways: a bank)"""
        self.assertEqual(self.walls([self.plan("main", 0.0, 6.0)], width=6.0, at=4.5, lane_y=14.0), [])

    def test_a_step_lower_than_a_cutting_gets_none(self):
        """(SH16 at Waterview: 1.1 m, the map's own wall or none)"""
        self.assertEqual(self.walls([self.plan("main", 0.0, 2.75)], step=1.1), [])

    def test_the_upper_road_s_side_gets_none(self):
        self.assertEqual(self.walls([self.plan("lane", 6.0, 3.25, 3)]), [])

    def test_a_step_that_is_a_cutting_s_with_a_height_is_not_between_two_roads(self):
        p = self.plan("main", 0.0, 2.75)
        p.cut[:, 1] = 13.0
        self.assertEqual(self.walls([p]), [])

    def test_no_plans_no_such_wall(self):
        def elev(la, lo):
            return np.full(np.shape(la), 10.0)
        rows = [("main", self.MAIN, np.c_[np.arange(0.0, 201.0, 5.0), np.zeros(41), np.full(41, 10.0)], LON)]
        self.assertEqual(roads.retaining_walls(FRAME, rows, elev, (0.0, -128.0, 256.0, 128.0)), [])

    def test_a_road_cut_in_two_by_a_map_cell_has_one_wall_without_a_dip_at_the_cut(self):
        whole = self.walls([self.plan("main", 0.0, 2.75)])[0]
        cut = self.walls([self.plan("main", 0.0, 2.75, x=(100.0, 200.0)), self.plan("main", 0.0, 2.75, x=(0.0, 100.0))])[0]
        np.testing.assert_allclose(cut["top"], whole["top"], atol=1e-6)

    def test_a_tile_gets_only_its_own_stretch_and_neighbours_agree(self):
        p = self.plan("main", 0.0, 2.75, x=(0.0, 400.0))

        def elev(la, lo):
            _e, n, _ = FRAME.geodetic_to_enu(np.asarray(la), np.asarray(lo), np.zeros(np.shape(la)))
            return 10.0 + 3.0 * np.clip((np.asarray(n) - 2.75) / 0.5, 0.0, 1.0)
        rows = [("main", self.MAIN, np.c_[np.arange(0.0, 401.0, 5.0), np.zeros(81), np.full(81, 10.0)], LON),
                ("lane", self.LANE, np.c_[np.arange(0.0, 401.0, 5.0), np.full(81, 6.0), np.full(81, 10.0)], LON)]
        west = [w for w in roads.retaining_walls(FRAME, rows, elev, (0.0, -128.0, 256.0, 128.0), plans_at=lambda xy: [p]) if not w.get("parapet")]
        east = [w for w in roads.retaining_walls(FRAME, rows, elev, (256.0, -128.0, 512.0, 128.0), plans_at=lambda xy: [p]) if not w.get("parapet")]
        self.assertLess(float(west[0]["base"][:, 0].max()), 260.0)
        self.assertGreater(float(east[0]["base"][:, 0].min()), 250.0)
        a = dict(zip(np.round(west[0]["base"][:, 0], 3), west[0]["top"]))
        b = dict(zip(np.round(east[0]["base"][:, 0], 3), east[0]["top"]))
        shared = set(a) & set(b)
        self.assertTrue(shared, "they overlap")
        for x in shared:
            self.assertAlmostEqual(a[x], b[x], places=6)

