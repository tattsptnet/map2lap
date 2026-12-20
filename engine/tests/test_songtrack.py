"""A song's bank, width and direction reach AC collision and timing."""
import io
import json
import re
from pathlib import Path
import sys
import tempfile
import unittest
from zipfile import ZipFile

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from track import kn5


def deck_rows(nodes, field="pos"):
    """Left, centre and right samples of a collision deck across mesh splits. Pure."""
    from track import songline
    return songline._deck({n.name+"/0": (None, n.vertices[field], None, n.indices.reshape(-1, 3))
                           for n in nodes if n.name.startswith("1ROAD_deck_music")})


class SongTrackTest(unittest.TestCase):
    def test_layout_defaults_for_length_and_lanes(self):
        from track import songtrack
        for kind, setting, lanes in (("route", "230", 2), ("circuit", "100", 3)):
            with self.subTest(kind=kind):
                self.assertEqual((songtrack.build_setting(kind, None), songtrack.build_lanes(kind, None)), (setting, lanes))

    def test_race_deck_survives_a_kn5_split_inside_a_row(self):
        from track import songline, songtrack
        d = np.arange(6.) * 2
        centre = np.column_stack((d*0, d*0, -d))
        side = np.column_stack((4 + d/5, d/20, d*0))
        vertices, _, faces = songtrack._deck(d, centre, side, None, circuit=True)
        # The exporter fits 21,845 triangles per node. A split after five
        # triangles leaves the same partial row in the two local index tables.
        meshes = {}
        for key, part in zip(("1ROAD_deck_music/0", "1ROAD_deck_music_1/1"), (faces[:5], faces[5:])):
            used, indices = np.unique(part.ravel(), return_inverse=True)
            meshes[key] = None, vertices[used], None, indices.reshape(-1, 3)
        np.testing.assert_array_equal(songline._deck(meshes), vertices.reshape(-1, 3, 3))

    def test_race_line_blends_into_a_short_grid_across_the_lap_seam(self):
        from track import fastlane, songline
        # Older one-car laps pin only the last four metres and the start gate.
        n = 400
        theta = np.arange(n)*2*np.pi/n
        right = np.column_stack((np.cos(theta), np.zeros(n), -np.sin(theta)))
        centre = right * (127 + 15*np.sin(3*theta))[:, None]
        edge = 7 * fastlane._unit(np.cross(np.roll(centre, -1, axis=0) - np.roll(centre, 1, axis=0), fastlane.UP))
        deck = np.stack((centre-edge, centre, centre+edge), axis=1)
        fixed = np.zeros(n, bool)
        fixed[[-2, -1, 0]] = True
        xyz, _ = songline._fit(deck, True, fixed)
        np.testing.assert_allclose(xyz[fixed], deck[fixed, 1])
        curvature = fastlane._curvature(xyz[:, [0, 2]], 1, True)
        self.assertLess(np.max(abs(curvature)), 1/35)

    def test_twenty_marked_start_and_pit_slots_on_each_song_layout(self):
        from track import obj_to_kn5, songtrack
        analysis = dict(duration=12., window_dt=1., energy=[.8]*12, bpm=125.)
        with tempfile.TemporaryDirectory() as temp:
            for kind in ("route", "circuit"):
                with self.subTest(kind=kind):
                    path = songtrack.build_song(analysis, "Grid", temp, kind=kind)
                    with ZipFile(path) as archive:
                        archive.extractall(temp)
                    folder = Path(temp, "content/tracks", path.stem)
                    model = kn5.read(folder/(path.stem + ".kn5"))
                    nodes = {n.name:n for n in model["root"].children}
                    self.assertEqual(int(json.loads((folder/"ui/ui_track.json").read_text())["pitboxes"]), 20)
                    for i in range(20):
                        mat = model["materials"][nodes[f"nocol_grid_{i}"].material]
                        self.assertEqual(mat.name, "music_grid_magenta" if i%2 == 0 else "music_grid_cyan")
                    road = nodes["1ROAD_deck_music"]
                    pos = road.vertices["pos"]
                    mesh = {"1ROAD_deck_music": (None, pos, None, road.indices.reshape(-1,3))}
                    pit = nodes["1PIT_music_lane"]
                    pit_surface = {"1ROAD_sample": (None, pit.vertices["pos"], None, pit.indices.reshape(-1, 3))}
                    self.assertIn("IS_PITLANE=1", (folder/"data/surfaces.ini").read_text())
                    ext = folder/"extension"
                    self.assertFalse((ext/"map2lap_neoncity.json").exists())
                    wear = (ext/"map2lap_roadwear.lua").read_text()
                    self.assertIn("map2lap_roadwear_paint.png", wear)
                    self.assertTrue((ext/"map2lap_roadwear_paint.png").is_file())
                    self.assertIn("SCRIPT=map2lap_pitwall.lua", (ext/"ext_config.ini").read_text())
                    self.assertTrue((ext/"map2lap_pitwall.lua").is_file())
                    crew_script = "map2lap_pitcrew.lua"
                    self.assertIn("SCRIPT="+crew_script, (folder/"extension/ext_config.ini").read_text())
                    self.assertTrue((folder/"extension"/crew_script).is_file())
                    self.assertTrue(any(n.name.startswith("nocol_music_alien") for n in nodes["M2L_PIT_MARSHAL"].children))
                    ai_crew = kn5.read(folder/"extension/map2lap_ai_marshal.kn5")
                    meshes = ai_crew["root"].children
                    self.assertTrue({"nocol_ai_alien_skin", "nocol_ai_alien_ears"} <= {n.name for n in meshes})
                    self.assertTrue(all(n.renderable and n.material < len(ai_crew["materials"]) for n in meshes))
                    self.assertTrue(all(np.max(np.abs(n.vertices["pos"])) < 3. for n in meshes))
                    self.assertTrue(any(n.startswith("nocol_music_garage") for n in nodes))
                    wall = nodes["1WALL_music_lane_divider"]
                    # AC gives a mesh no collision when its name holds two surface keys.
                    keys = ["WALL"] + re.findall(r"^KEY=(\w+)", (folder/"data/surfaces.ini").read_text(), re.M)
                    for name in nodes:
                        if name[0].isdigit():
                            self.assertEqual(sum(key in name.upper() for key in keys), 1, name)
                    self.assertFalse(any(n.startswith("1WALL_music_arch") for n in nodes))
                    self.assertFalse(any(n.startswith("nocol_music_lamp") for n in nodes))
                    collider = wall.vertices["pos"]
                    if kind == "route":
                        # Check both attached mouths and the entire driven path up to each end of the wall.
                        middle = nodes["AC_PIT_0"].matrix[14]-33.6
                        np.testing.assert_allclose([collider[:, 2].min(), collider[:, 2].max()], middle+np.array([-96., 96.]))
                        np.testing.assert_allclose([collider[:, 0].min(), collider[:, 0].max()], [7.45, 8.05], atol=.01)
                        for sign in (-1, 1):
                            for t in np.linspace(0., 1., 25):
                                z = middle + sign*(159.6-63.6*t)
                                x = 6.-3.6+10.1*t*t*(3.-2.*t)
                                for tyre in (x-1.2, x+1.2):
                                    surface = obj_to_kn5.road_levels(mesh, tyre, z) + obj_to_kn5.road_levels(pit_surface, tyre, z)
                                    self.assertTrue(any(abs(y) < .02 for y in surface))
                    boundary = nodes["1WALL_music_boundary_right"].vertices["pos"][::2] + [0., .4, 0.]
                    if kind == "route":
                        effect = np.loadtxt((ext/"map2lap_boundary.csv").read_text().split("\n\n")[0].splitlines(), delimiter=",")
                        np.testing.assert_allclose(effect[-2:-len(boundary)-2:-1], boundary, atol=.001)
                        behind = boundary[np.abs(boundary[:, 2]-middle) < 70.]
                        self.assertTrue(np.all(behind[:, 0] > 6.+22.53))
                    pit_slots = []
                    grid = []
                    for i in range(20):
                        start = np.array(nodes[f"AC_START_{i}"].matrix).reshape(4,4)
                        bay = np.array(nodes[f"AC_PIT_{i}"].matrix).reshape(4, 4)
                        pit_slots.append(bay[3, :3])
                        self.assertGreater(bay[3, 0], 12.)
                        self.assertLess(bay[2, 2], -.95)
                        for along in (-2.5, 2.5):
                            for across in (-1.2, 1.2):
                                wheel = bay[3, :3] + along*bay[2, :3] + across*bay[0, :3]
                                levels = obj_to_kn5.road_levels(pit_surface, wheel[0], wheel[2])
                                self.assertTrue(any(abs(wheel[1]-y-obj_to_kn5.START_LIFT) < .20 for y in levels))
                                self.assertFalse(obj_to_kn5.road_levels(mesh, wheel[0], wheel[2]))
                        self.assertTrue(nodes[f"nocol_grid_{i}"].renderable)
                        slot = start[3,:3]
                        for along in (-2.5, 2.5):
                            for across in (-1.2, 1.2):
                                wheel = slot + along*start[2,:3] + across*start[0,:3]
                                levels = obj_to_kn5.road_levels(mesh, wheel[0], wheel[2])
                                self.assertTrue(any(abs(wheel[1] - y - obj_to_kn5.START_LIFT) < .15 for y in levels))
                        if grid:
                            self.assertGreater((grid[-1]-slot) @ start[2,:3], 6)
                            self.assertTrue(all(np.linalg.norm(other-slot) > 6 for other in grid))
                        grid.append(slot)
                    for j, bay in enumerate(pit_slots):
                        self.assertTrue(all(np.linalg.norm(bay-other) > 5 for other in pit_slots[:j]))
                    self.assertNotIn("AC_START_20", nodes)
                    if kind == "route":
                        self.assertTrue(all(p[2] > 0 for p in grid))
                    self.assertLess(float(grid[0][0]), 0)
                    self.assertGreater(float(grid[1][0]), 0)

    def test_driver_ideal_line_follows_the_banked_song_deck(self):
        from track import songtrack
        analysis = dict(duration=75, window_dt=1., energy=np.repeat([.3, .96, .35], 25), bpm=120.)
        with tempfile.TemporaryDirectory() as temp:
            for kind, mixed in (("route", True), ("circuit", False)):
                with self.subTest(kind=kind):
                    archive = songtrack.build_song(analysis, "Ideal line", temp, kind=kind, mixed_lanes=mixed)
                    with ZipFile(archive) as source:
                        source.extractall(temp)
                    folder = Path(temp, "content/tracks", archive.stem)
                    nodes = kn5.read(folder/(archive.stem + ".kn5"))["root"].children
                    deck = deck_rows(nodes)
                    # Long diagonals across a bank transition lift the wheel path between rows.
                    # Keep each transverse edge within one eighth of the road.
                    limit = np.linalg.norm(deck[:-1, 2]-deck[:-1, 0], axis=1)/8
                    faces = np.concatenate([n.vertices["pos"][n.indices.reshape(-1, 3)] for n in nodes
                                            if re.fullmatch(r"1ROAD_deck_music(?:_\d+)?", n.name)])
                    across = np.linalg.norm(faces[::2, 1]-faces[::2, 0], axis=1).reshape(len(limit), -1)
                    self.assertTrue(np.all(across <= limit[:, None]+.001), across.max())
                    arrows = [n for n in nodes if n.name.startswith("nocol_music_ideal_")]
                    self.assertGreater(len({n.material for n in arrows}), 2)
                    self.assertTrue(all(not n.cast_shadows for n in arrows))
                    self.assertFalse((folder/"data/ideal_line.ai").exists())
                    self.assertFalse((folder/"ai/fast_lane.ai").exists())
                    self.assertIn("SCRIPT=map2lap_songline.lua", (folder/"extension/ext_config.ini").read_text())
                    self.assertTrue((folder/"extension/map2lap_songline.lua").is_file())
                    centre = deck[:,1]
                    side = deck[:,2] - centre
                    half = np.linalg.norm(side, axis=1)
                    right = side / half[:,None]
                    offsets, stations = [], []
                    for node in arrows:
                        for arrow in node.vertices["pos"].reshape(-1,4,3):
                            pos = arrow.mean(axis=0)
                            i = np.linalg.norm(centre-pos, axis=1).argmin()
                            delta = pos - centre[i]
                            x = delta @ right[i]
                            self.assertLess(abs(x), half[i]-2.3)
                            self.assertLess(np.ptp(arrow, axis=0).max(), 2.5)
                            if 0 < i < len(deck)-1:
                                forward = centre[i+1] - centre[i-1]
                                up = np.cross(right[i], forward)
                                height = delta @ up / np.linalg.norm(up)
                                self.assertTrue(-.01 < height < .10)
                            offsets.append(x)
                            stations.append(i)
                    self.assertGreater(max(offsets)-min(offsets), 2)
                    self.assertLessEqual(min(stations), 1)
                    # Arrows stand 4 m apart and none starts in the last metre: at most 5 m of 2 m rows stay free.
                    self.assertGreaterEqual(max(stations), len(deck)-4)

    def test_banked_road_timed_between_supported_start_and_runout(self):
        from track import songtrack
        # The second section is banked 90 degrees, and the deck widens from 6 to 10 m.
        rows = [[0, 0, 0, 0, 3, 0, 0, 0, 1, 0],
                [10, 0, 1, -10, 0, 5, 0, -1, 0, 0],
                [20, 0, 1, -20, 3, 0, 0, 0, 1, 0]]
        with tempfile.TemporaryDirectory() as temp:
            path = songtrack.build(rows, "Test Song", Path(temp))
            with ZipFile(path) as archive:
                archive.extractall(temp)
            folder = Path(temp, "content/tracks/map2lap_ride_test_song")
            data = kn5.read(folder / "map2lap_ride_test_song.kn5")
            self.assertEqual(data["end"], data["size"])
            nodes = {node.name: node for node in data["root"].children}
            road = nodes["1ROAD_music_ride"]
            points = road.vertices["pos"]
            for point in ([0, 6, -10], [0, -4, -10], [0, 1, -10]):
                self.assertTrue(np.any(np.all(points == point, axis=1)))
            for gate, z in (("START", 0), ("FINISH", -20)):
                pair = [nodes[f"AC_AB_{gate}_{side}"].matrix[12:15] for side in ("L", "R")]
                self.assertAlmostEqual(np.mean(pair, axis=0)[2], z)
                self.assertGreater(pair[1][0], pair[0][0])
            self.assertLess(points[:, 2].min(), -20)
            for name in ("AC_START_0", "AC_PIT_0", "AC_HOTLAP_START_0"):
                node = nodes[name]
                self.assertGreater(node.matrix[14], 0)
                self.assertLess(node.matrix[14], points[:, 2].max())
                self.assertAlmostEqual(node.matrix[10], -1)
            faces = points[road.indices.astype(int).reshape(-1, 3)]
            lead = faces[faces[:, :, 2].mean(axis=1) > 0]
            self.assertTrue(np.all(np.cross(lead[:, 1]-lead[:, 0], lead[:, 2]-lead[:, 0])[:, 1] > 0))
            self.assertEqual(json.loads((folder / "ui/ui_track.json").read_text())["run"], "point-to-point")
            self.assertIn("KEY=ROAD", (folder / "data/surfaces.ini").read_text())
            self.assertTrue((folder / "map.png").is_file())

    def test_music_circuit_is_a_continuous_banked_lap_with_clear_timing_lines(self):
        from track import songtrack
        a = dict(song_id="test", energy=np.repeat([.3, .95, .4, .75], 15), duration=60, window_dt=1., bpm=125.)
        with tempfile.TemporaryDirectory() as temp:
            path = songtrack.build_song(a, "Night", Path(temp), kind="circuit")
            with ZipFile(path) as archive:
                archive.extractall(temp)
            folder = Path(temp, "content/tracks", path.stem)
            nodes = {n.name:n for n in kn5.read(folder/(path.stem+".kn5"))["root"].children}
            for prefix in ("1KERB_music_", "nocol_mars_dunes", "nocol_mars_rock", "nocol_mars_protection",
                           "nocol_mars_banner", "nocol_mars_fence", "nocol_music_sky"):
                self.assertTrue(any(name.startswith(prefix) for name in nodes), prefix)
            self.assertIn("KEY=KERB", (folder/"data/surfaces.ini").read_text())
            self.assertTrue((folder/"extension/map2lap_nebula.jpg").is_file())
            self.assertTrue({"nocol_music_edge", "nocol_music_edge_magenta"}.issubset(nodes))
            road = deck_rows(nodes.values())
            np.testing.assert_array_equal(road[0], road[-1])
            self.assertLess(np.linalg.norm(np.diff(road[:,1], axis=0), axis=1).max(), 2.2)
            self.assertGreater(abs(road[:,2,1]-road[:,1,1]).max(), .4)
            self.assertFalse(any(n.startswith("AC_AB_") or n in ("1WALL_music_boundary_start",
                "1WALL_music_boundary_end") for n in nodes))
            for k in range(3):
                gate = np.mean([nodes[f"AC_TIME_{k}_{s}"].matrix[12:15] for s in ("L","R")], axis=0)
                if k:
                    self.assertLess(np.linalg.norm(road[:,1]-gate, axis=1).min(), .3)
                else:
                    self.assertGreater(nodes["AC_TIME_0_R"].matrix[12], 19)
            for name in ("AC_START_0", "AC_HOTLAP_START_0"):
                slot = nodes[name].matrix[12:15]
                self.assertGreater(slot[2], 0)
                expected_x = 0 if name == "AC_HOTLAP_START_0" else -(15+2.6)/6
                self.assertAlmostEqual(slot[0], expected_x, places=2)
                self.assertLess(np.linalg.norm(road[:,1]-(slot - np.array([expected_x, 0, 0])), axis=1).min(), 1.5)
            # AC's native timing gates count solo laps without an AI spline.
            self.assertFalse((folder/"ai/fast_lane.ai").exists())
            self.assertFalse(any(n.startswith(("nocol_music_lamp", "1WALL_music_arch")) for n in nodes))
            ext = folder/"extension"
            self.assertFalse((ext/"map2lap_boundary.csv").exists())
            self.assertFalse((ext/"map2lap_forcefield.lua").exists())
            self.assertNotIn("map2lap_forcefield", (ext/"ext_config.ini").read_text())
            gravel = (folder/"data/surfaces.ini").read_text().split("KEY=GRAVEL")[1].split("[")[0]
            self.assertIn("DIRT_ADDITIVE=1", gravel)
            self.assertFalse(any(n.startswith(("1GRAVEL_ground_music_field", "nocol_music_underside")) for n in nodes))
            for side in ("left", "right"):
                sand = nodes["1GRAVEL_music_sand_"+side]
                self.assertTrue(sand.renderable)
                wall = nodes["1WALL_music_boundary_"+side].vertices["pos"][::2]
                np.testing.assert_allclose(sand.vertices["pos"][1::2], wall+[0., .4, 0.], atol=.001)
                shoulder = nodes["1ROAD_deck_music_shoulder_"+side].vertices["pos"]
                points = set(map(tuple, shoulder))
                self.assertTrue(all(tuple(v) in points for v in sand.vertices["pos"][::2]))
            self.assertEqual(["music", "circuit", "traffic-planner-ready"], json.loads((folder/"ui/ui_track.json").read_text())["tags"])
            lanes = json.loads((folder/"data/traffic.json").read_text())["lanes"]
            self.assertEqual(len(lanes), 3)
            for lane in lanes:
                self.assertTrue(lane["loop"])
                points = np.array(lane["points"])
                self.assertGreater(np.linalg.norm(points[0] - points[-1]), .01)
                self.assertLess(np.linalg.norm(points[0] - points[-1]), 12)

    def test_mixed_lanes_leave_room_between_changes_and_across_the_timing_line(self):
        from track import songcourse
        # Two long parts with only 210 m of ordinary road between them, then a short quiet dip.
        parts = ((0, .3), (65, .6), (72, .9), (140, .6), (150, .3), (160, .6), (185, .9))
        analysis = dict(duration=250, window_dt=1., energy=[.5]*250,
                        sections=[dict(start_t=t, mean_energy=e) for t, e in parts])
        d = np.arange(7501.)
        rows = np.zeros((len(d), 10))
        rows[:, 0], rows[:, 4] = d, 7.5
        width = 2*songcourse.mixed_frames(rows, analysis)[:, 4]
        np.testing.assert_allclose(width[[1000, 3300, 4650, 6300]], [10, 20, 15, 20])
        changes = np.flatnonzero(abs(np.diff(width)) > 1e-8)
        runs = np.split(changes, np.flatnonzero(np.diff(changes) > 1)+1)
        self.assertEqual(len(runs), 6)
        for previous, following in zip(runs, runs[1:]+runs[:1]):
            steady = (d[following[0]]-d[previous[-1]+1]) % d[-1]
            self.assertGreaterEqual(steady, 20*150/3.6)

    def test_a_longer_circuit_can_fit_a_short_peak(self):
        from track import songcourse
        # A peak at 30 m per song second has 600 m at 100%, 1200 m at 200%.
        parts = ((0, .6), (50, .9), (70, .6))
        analysis = dict(duration=130, window_dt=1., energy=[.5]*130,
                        sections=[dict(start_t=t, mean_energy=e) for t, e in parts])
        for length, widest in ((3900, 15), (7800, 20)):
            rows = np.zeros((length+1, 10))
            rows[:, 0], rows[:, 4] = np.arange(length+1), 7.5
            width = 2*songcourse.mixed_frames(rows, analysis, 3)[:, 4]
            self.assertAlmostEqual(width.max(), widest)

    def test_lane_opening_and_closing_lengths_in_metres(self):
        from unittest.mock import patch
        from track import songpit, songtrack
        # A long central peak between two quiet parts. Read the actual banked widths before KN5 rounding.
        analysis = dict(duration=225, window_dt=1., energy=np.repeat([.3, .96, .3], 75), bpm=120.,
                        sections=[dict(start_t=75*i, mean_energy=e) for i, e in enumerate((.3, .96, .3))])
        for kind, length in (("route", 180.), ("circuit", 180.)):
            with self.subTest(kind=kind), patch.object(songtrack, "_write", side_effect=lambda rows, *a, **kw: rows):
                rows = songtrack.build_song(analysis, "Tapers", None, kind=kind, mixed_lanes=True)
                at = rows[:, 0]
                width = 2*np.linalg.norm(rows[:, 4:7], axis=1)
                np.testing.assert_allclose(width[at <= songpit.ACCESS_END], width[0], atol=1e-6)
                if kind != "route":
                    np.testing.assert_allclose(width[at >= at[-1]-songpit.ACCESS_END], width[0], atol=1e-6)
                # Full changes, including the grid and finish, span the requested distance to within a road row.
                moving = np.flatnonzero(abs(np.diff(width)) > 1e-8)
                runs = np.split(moving, np.flatnonzero(np.diff(moving) > 1)+1)
                self.assertEqual(len(runs), 4)
                spans = [at[run[-1]+1]-at[run[0]] for run in runs]
                np.testing.assert_allclose(spans, length, atol=4.)
                speed = {"route": 100, "circuit": 150}[kind]
                for a, b in zip(runs, runs[1:]):
                    self.assertGreaterEqual(at[b[0]]-at[a[-1]+1], 20*speed/3.6)
                if kind != "route":
                    self.assertGreaterEqual(at[-1]-at[runs[-1][-1]+1]+at[runs[0][0]], 20*speed/3.6)

    def test_mixed_lanes_open_and_merge_with_fixed_lane_pitch_and_edge_guides(self):
        from track import songpit, songtrack
        a = dict(duration=75, window_dt=1., energy=np.repeat([.3,.96,.35],25), bpm=120.)
        with tempfile.TemporaryDirectory() as temp:
            for mixed in (False, True):
                archive = songtrack.build_song(a, "Pulse", Path(temp), mixed_lanes=mixed)
                with ZipFile(archive) as source:
                    source.extractall(temp)
                folder = Path(temp, "content/tracks", archive.stem)
                nodes = kn5.read(folder/(archive.stem+".kn5"))["root"].children
                points = deck_rows(nodes)
                centre = points[:,1]
                width = np.linalg.norm(points[:,2]-points[:,0], axis=1)
                # The first long quad ends at the gate. Skip the pit exit and the 180 m merge beyond it.
                distance = np.cumsum(np.linalg.norm(np.diff(centre[1:], axis=0), axis=1))
                middle = slice(2+np.searchsorted(distance, songpit.ACCESS_END+180.),
                               2+np.searchsorted(distance, distance[-2]-200.))
                rails = [n for n in nodes if n.name.startswith("nocol_music_merge_rail")]
                if not mixed:
                    base = centre.copy()
                    # Two lanes between the three at both gates, with a rail where the right one ends.
                    np.testing.assert_allclose(width[[0,1,-2,-1]], 12, atol=.001)
                    np.testing.assert_allclose(width[middle], 8, atol=.001)
                    self.assertTrue(rails)
                    continue
                np.testing.assert_array_equal(centre, base)
                np.testing.assert_allclose(width[[0,-1]], 12, atol=.001)
                self.assertAlmostEqual(width.min(), 8, places=3)
                wide = middle.start+width[middle].argmax()
                self.assertAlmostEqual(width[wide], 12, places=3)
                plan = json.loads((folder/"data/traffic.json").read_text())
                self.assertTrue(plan["intersections"])
                for row in (width.argmin(), wide):
                    # Count lanes crossing the road station on its banked lateral axis.
                    right = (points[row,2]-centre[row]) / (width[row]/2)
                    forward = centre[row+1] - centre[row]
                    offsets = []
                    for lane in plan["lanes"]:
                        path = np.array(lane["points"])
                        dot = (path-centre[row]) @ forward
                        for i in np.flatnonzero((dot[:-1] <= .001) & (dot[1:] > .001)):
                            nearest = path[i] + (path[i+1]-path[i]) * (-dot[i]/(dot[i+1]-dot[i]))
                            if np.linalg.norm(nearest-centre[row]) < width[row]/2:
                                offsets.append((nearest-centre[row]) @ right)
                    expected = np.arange(2-width[row]/2, width[row]/2, 4)
                    np.testing.assert_allclose(sorted(offsets), expected, atol=.15)
                self.assertIn("ALLOW_NEW_MODE_SCRIPTS=1", (folder/"data/surfaces.ini").read_text())
                self.assertGreater(np.diff(width).max(), .01)
                self.assertLess(np.diff(width).min(), -.01)
                self.assertLess(np.abs(np.diff(width)).max(), .30)
                u = deck_rows(nodes, "uv")[:, :, 0]
                np.testing.assert_allclose(u[:,2]-u[:,0], width/20, atol=.0001)
                # The third lane opens on the forward side of the double line at u = 2/5.
                np.testing.assert_allclose(u[width.argmin(),[0,2]], [.2,.6], atol=.0001)
                np.testing.assert_allclose(u[wide,[0,2]], [.2,.8], atol=.0001)
                self.assertTrue(rails and all("right" in r.name for r in rails))
                self.assertTrue(all(r.renderable for r in rails))

    def test_the_chosen_lanes_set_the_road_its_dividers_and_the_traffic(self):
        from track import songtrack
        a = dict(duration=210, window_dt=1., energy=np.repeat([.3, .96, .35], 70))
        # Layout, lanes, Mixed lanes, the least and the greatest lanes of the road, panels of its atlas.
        cases = (("circuit", 6, False, 6, 6, 6), ("circuit", 5, True, 4, 6, 7),
                 ("circuit", 2, True, 2, 3, 4), ("route", 4, False, 4, 4, 4), ("route", 3, True, 2, 4, 5),
                 ("route", 6, True, 5, 7, 8), ("circuit", 6, True, 5, 7, 8), ("circuit", 2, False, 2, 2, 2))
        for kind, lanes, mixed, least, most, panels in cases:
            with self.subTest(kind=kind, lanes=lanes, mixed=mixed), tempfile.TemporaryDirectory() as temp:
                archive = songtrack.build_song(a, "Pulse", temp, kind=kind, lanes=lanes, mixed_lanes=mixed)
                with ZipFile(archive) as source:
                    source.extractall(temp)
                folder = Path(temp, "content/tracks", archive.stem)
                nodes = kn5.read(folder/(archive.stem+".kn5"))["root"].children
                points = deck_rows(nodes)
                width = np.linalg.norm(points[:, 2]-points[:, 0], axis=1)/(4 if kind == "route" else 5)
                np.testing.assert_allclose([width.min(), width.max()], [least, most], atol=.002)
                # Every panel of the atlas is one lane, so a divider runs between any two of them.
                u = deck_rows(nodes, "uv")[:, :, 0]
                np.testing.assert_allclose((u[:, 2]-u[:, 0])*panels, width, atol=.002)
                plan = json.loads((folder/"data/traffic.json").read_text())
                self.assertEqual(len({lane["name"].split()[1] for lane in plan["lanes"]}), most)
                if kind == "circuit":
                    self.assertEqual(sum(lane["loop"] for lane in plan["lanes"]), least)
                self.assertEqual(json.loads((folder/"ui/ui_track.json").read_text())["map2lap_lanes"], lanes)
        for kind, lanes in (("route", 1), ("circuit", 7), ("route", 7), ("circuit", 1), ("route", "3"), ("route", True)):
            with self.subTest(kind=kind, lanes=lanes), self.assertRaises(ValueError):
                songtrack.build_lanes(kind, lanes)

    def test_mixed_circuit_preserves_the_lap_and_only_loops_continuous_lanes(self):
        from track import songtrack
        a = dict(duration=180, window_dt=1., energy=np.repeat([.3, .96, .35], 60))
        with tempfile.TemporaryDirectory() as temp:
            for mixed in (False, True):
                archive = songtrack.build_song(a, "Pulse", temp, kind="circuit", mixed_lanes=mixed)
                with ZipFile(archive) as source:
                    source.extractall(temp)
                folder = Path(temp, "content/tracks", archive.stem)
                points = deck_rows(kn5.read(folder/(archive.stem+".kn5"))["root"].children)
                centre = points[:, 1]
                width = np.linalg.norm(points[:, 2]-points[:, 0], axis=1)
                if not mixed:
                    base = centre.copy()
                    np.testing.assert_allclose(width, 15, atol=.001)
                    continue
                np.testing.assert_array_equal(centre, base)
                np.testing.assert_array_equal(points[0], points[-1])
                np.testing.assert_allclose([width[0], width.min(), width.max()], [15, 10, 20], atol=.002)
                plan = json.loads((folder/"data/traffic.json").read_text())
                self.assertEqual(sum(lane["loop"] for lane in plan["lanes"]), 2)
                self.assertTrue(plan["intersections"])
                for lane in plan["lanes"]:
                    path = np.array(lane["points"])
                    if lane["loop"]:
                        path = np.vstack((path, path[0]))
                    self.assertLess(np.linalg.norm(np.diff(path, axis=0), axis=1).max(), 20)

    def test_direct_two_lane_changes_hold_the_double_line_steady(self):
        from track import songcourse, songtrack
        d = np.arange(0., 1200., 2.)
        for usual in range(3, 7):
            with self.subTest(lanes=usual):
                width = songcourse.smooth(d, usual+np.where((d >= 300) & (d < 900), 1., -1.), 90.)
                panels = usual+2
                u = songtrack.panel_u(width, usual, panels)
                offset = panels//2-u[:, 1]*panels
                # Both outer lanes taper together. Even totals split evenly,
                # odd totals keep the extra half-lane of width on the right.
                np.testing.assert_allclose(offset, 0. if usual % 2 else -.5, atol=1e-6)

    def test_direction_boundary_is_a_continuous_pair_between_broken_lane_lines(self):
        from track import songtrack
        for cassettes in (False, True):
            for panels in (2, 5, 8):
                with self.subTest(cassettes=cassettes, panels=panels):
                    _, (_, png) = songtrack._road_material(True, panels, cassettes)
                    rgb = np.asarray(Image.open(io.BytesIO(png)), dtype=float)
                    x = (np.arange(rgb.shape[1])+.5)*4*panels/rgb.shape[1] - 4*(panels//2)
                    gap = rgb[:, np.argmin(abs(x)), 2]
                    for sign in (-1, 1):
                        stripe = rgb[:, np.argmin(abs(x-sign*.15))]
                        self.assertGreater((stripe[:, 2]-gap).min(), 70)
                        self.assertGreater((sign*(stripe[:, 1]-stripe[:, 0])).min(), 70)
                    for i in range(1, panels):
                        offset = 4*(i-panels//2)
                        if offset:
                            marking = rgb[:, np.argmin(abs(x-offset))]
                            self.assertLess(np.percentile(marking[:, 2], 25), 110)
                            self.assertGreater(np.median(marking[:, 2]), 155)
                            self.assertGreater(np.sign(offset)*np.median(marking[:, 1]-marking[:, 0]), 45)

    def test_merge_rails_are_continuous_and_ease_into_the_banked_shoulder(self):
        from track import songrails, songstructures
        materials = dict.fromkeys(("housing", "magenta", "cyan", "ceramic", "pearl", "screen_left", "screen_right"), 0)
        d = np.arange(0., 290., 2.)
        centre = np.column_stack((0*d, 0*d, -d))
        right = np.array([.96, .28, 0.])
        up = np.array([-.28, .96, 0.])
        # Two separated width changes, one at each end of a constant-width stretch.
        profile = np.clip((d-16)/96, 0, 1) - np.clip((d-176)/96, 0, 1)
        for side in (-1, 1):
            edge = (6+side*2*profile[:,None])*right
            nodes = songrails.merge_rails(songstructures.Deck(centre, edge, 1.8), 3, [], materials)
            triangles = np.concatenate([n.vertices["pos"][n.indices.reshape(-1,3)] for n in nodes])
            starts = triangles.reshape(-1,3)
            ends = np.roll(triangles,-1,axis=1).reshape(-1,3)
            def heights(station):
                # Slice the actual KN5 triangles between sampled road rows.
                hit = (starts[:,2] > -station) != (ends[:,2] > -station)
                a, b = starts[hit], ends[hit]
                t = (-station-a[:,2])/(b[:,2]-a[:,2])
                return (a+t[:,None]*(b-a))@up
            self.assertFalse(len(heights(145)))
            for begin in (16,176):
                samples = [heights(begin+s) for s in np.arange(.5,96.,1.)]
                self.assertTrue(all(len(h) for h in samples), "gap within a merge rail")
                tops = np.array([h.max() for h in samples])
                self.assertLess(max(tops[0],tops[-1]), .01)
                self.assertLess(max(tops[2]-tops[0],tops[-3]-tops[-1]), .04)
                self.assertLess(np.abs(np.diff(tops)).max(), .09)
                for h in samples[30:66]:
                    self.assertAlmostEqual(h.max(), .855, places=3)
                    self.assertTrue(np.any((h >= .31) & (h <= .40)))

    def test_a_route_is_longer_than_a_circuit_of_the_same_song(self):
        from track import songtrack
        analysis = dict(energy=[.9]*180, duration=180, window_dt=1., bpm=120.)
        base_length = (24 + 12*.9)*180
        with tempfile.TemporaryDirectory() as temp:
            for kind, expected in (("route", 2.30*base_length), ("circuit", base_length)):
                archive = songtrack.build_song(analysis, "Open Road", Path(temp), kind=kind)
                with ZipFile(archive) as source:
                    prefix = f"content/tracks/{archive.stem}"
                    length = int(json.loads(source.read(prefix + "/ui/ui_track.json"))["length"])
                    # A route is laid out in plan, its climb adds a few metres.
                    self.assertAlmostEqual(length, expected, delta=.01*expected if kind == "route" else 5)

    def test_circuit_curvature_clears_runoff_and_grades_stay_driveable(self):
        from track import songrace
        for seconds, seed in ((2, 0), (22, 4), (35, 7), (180, 8)):
            energy = np.repeat(np.random.default_rng(seed).random((seconds+9)//10), 10)[:seconds]
            analysis = dict(energy=energy, duration=seconds, bpm=87+seed*9, window_dt=1.)
            lap = songrace.frames(analysis)
            ds = np.diff(lap[:,0])
            yaw = np.unwrap(np.arctan2(np.diff(lap[:,1]), -np.diff(lap[:,3])))
            self.assertLess(np.max(abs(np.diff(yaw)/ds[1:])), 1/35)
            self.assertLess(np.max(abs(np.diff(lap[:,2])/ds)), .06)
            # A lap turns through a full revolution and rejoins in the original direction.
            self.assertAlmostEqual(abs(yaw[-1]-yaw[0]), 2*np.pi, places=3)

    def test_a_circuit_eases_its_bends_before_it_outgrows_the_song(self):
        from track import songcourse, songrace
        # A short song with hard level changes: at full strength one corner has no room, and giving it
        # room by enlarging the lap made 20 km of a 1.9 km course.
        for repeat, bpm in ((15, 125.), (10, 100.), (8, 160.)):
            levels = np.repeat([.3, .95, .4, .75], repeat)
            analysis = dict(energy=levels, duration=len(levels), window_dt=1., bpm=bpm)
            song = songcourse.Pace(analysis)
            lap = songrace.frames(analysis)
            self.assertLess(lap[-1,0], 1.25*max(songrace.MIN_LAP, song.metres(song.duration)))

    def test_open_circuit_leaves_both_ai_shoulders_clear(self):
        from track import fastlane, songstructures
        centre = np.array([[0., 0., 0.], [0., 0., -148.]])
        edge = np.tile([6., 0., 0.], (2, 1))
        mats = dict.fromkeys(("housing", "glass", "panel", "magenta", "cyan", "pearl", "rotor", "graphite", "ceramic"), 0)
        deck = songstructures.Deck(centre, edge, 1.8)
        fixtures = songstructures.structures(deck, mats, songstructures.tunnel_layout(deck, True), circuit=True)
        floor = np.array([[-7.8, 0., 0.], [7.8, 0., 0.], [-7.8, 0., -148.], [7.8, 0., -148.]])
        meshes = {"1ROAD_deck_test": (None, floor, None, np.array([[0,1,2], [2,1,3]]))}
        meshes.update({n.name: (None, n.vertices["pos"], None, n.indices.reshape(-1, 3)) for n in fixtures})
        road = fastlane._local_roads(meshes)
        self.assertFalse(fixtures)
        for at in (2., 74., 146.):
            lo, hi, _ = fastlane._span(road, np.array([0., 0., -at]), np.array([1., 0., 0.]), at)
            np.testing.assert_allclose([lo, hi], [-7.8, 7.8])
        lo, hi, _ = fastlane._span(road, np.array([0., 0., -40.]), np.array([1., 0., 0.]), 40.)
        np.testing.assert_allclose([lo, hi], [-7.8, 7.8])

    def test_only_circuits_have_five_metre_lanes_and_tunnel_clearance(self):
        from track import songrace, songroute, songscenery
        analysis = dict(energy=[.65]*80, duration=80, window_dt=1., bpm=120.)
        stage = songroute.frames(analysis, lanes=3)
        lap = songrace.frames(analysis)
        for frames, lane in ((stage, 4.), (lap, 5.)):
            np.testing.assert_allclose(2*np.linalg.norm(frames[:,4:7], axis=1)/3, lane, atol=.001)
        # Inspect the tunnel collider and the vault lights on an incline.
        z = -np.arange(0., 801., 2)
        centre = np.column_stack((0*z, 0*z, z))
        angle = np.deg2rad(14)
        right = np.array([np.cos(angle), np.sin(angle), 0])
        up = np.array([-np.sin(angle), np.cos(angle), 0])
        deck = np.stack((centre-7.5*right, centre, centre+7.5*right), axis=1)
        nodes = songscenery.scenery(deck.reshape(-1,3), 0, circuit=True)[2]
        pts = np.concatenate([n.vertices["pos"] for n in nodes if n.name.startswith("1WALL_music_tunnel")])
        ground = pts[(pts@up < 1.8) & (pts@up > -.16)]
        for sign in (-1, 1):
            feet = sign*(ground@right)
            self.assertGreater(feet[feet>0].min(), 7.5)
            self.assertLessEqual(feet[feet>0].max(), 9.32)
        lamps = np.concatenate([n.vertices["pos"] for n in nodes if n.name.startswith("nocol_music_tunnel_lit_lamps")])
        self.assertGreater((lamps@up).min(), 6.)

    def test_non_latin_song_title_is_preserved_in_game(self):
        from track import songtrack
        rows = [[0, 0, 0, 0, 3, 0, 0, 0, 1, 0], [1, 0, 0, -1, 3, 0, 0, 0, 1, 0]]
        with tempfile.TemporaryDirectory() as temp:
            path = songtrack.build(rows, "夜", Path(temp))
            with ZipFile(path) as archive:
                metadata = next(n for n in archive.namelist() if n.endswith("/ui_track.json"))
                self.assertEqual(json.loads(archive.read(metadata))["name"], "夜")

    def test_invalid_frame_cannot_replace_previous_package(self):
        from track import songtrack
        with tempfile.TemporaryDirectory() as temp:
            target = Path(temp, "map2lap_ride_bad.zip")
            target.write_bytes(b"previous build")
            with self.assertRaises(ValueError):
                songtrack.build([[0] * 10, [1] * 10], "Bad", Path(temp))
            self.assertEqual(target.read_bytes(), b"previous build")

    def test_generated_race_has_an_inward_star_sky_neon_edges_and_normal_ac_road(self):
        from track import songtrack
        with tempfile.TemporaryDirectory() as temp:
            path = songtrack.build_song(dict(energy=[.5]*40, window_dt=1, duration=40), "Night Run", temp)
            self.assertEqual(path.stem, "map2lap_music_night_run")
            with ZipFile(path) as archive:
                archive.extractall(temp)
            folder = Path(temp, "content/tracks", path.stem)
            data = kn5.read(folder / (path.stem + ".kn5"))
            meshes = {n.name: n for n in data["root"].children if n.cls == 2}
            self.assertFalse(any("kerb" in name.lower() or name.startswith("nocol_mars_") for name in meshes))
            self.assertTrue({"nocol_music_edge", "nocol_music_edge_magenta"}.issubset(meshes))
            self.assertEqual({name.split("_")[0] for name in meshes if name[0].isdigit()},
                             {"1ROAD", "1GRAVEL", "1WALL", "1PIT"})
            self.assertFalse(any(n.startswith(("1KERB", "1GRASS")) for n in meshes))
            self.assertFalse(any(n.startswith(("1WALL_music_tunnel", "nocol_music_tunnel", "nocol_music_portal",
                                               "M2L_TURBINE_")) for n in meshes))
            self.assertTrue(any(n.name.startswith("M2L_ORBITAL_") for n in data["root"].children))
            self.assertIn("SCRIPT=map2lap_orbital.lua", (folder/"extension/ext_config.ini").read_text())
            walls = [n for n in meshes.values() if n.name.startswith("1WALL_music_boundary")]
            self.assertTrue(walls)
            self.assertTrue((folder/"extension/map2lap_forcefield.lua").is_file())
            from track.make_track_folder import SURFACES
            from configparser import ConfigParser
            base, stage = ConfigParser(), ConfigParser()
            base.read_string(SURFACES)
            stage.read(folder / "data/surfaces.ini")
            for name in base.sections():
                expected = dict(base[name])
                if name == "_SCRIPTING_PHYSICS":
                    expected.update(allow_new_mode_scripts="1", allow_tools="1")
                if expected.get("key") == "GRAVEL":
                    self.assertEqual(expected["wav"], "grass.wav")
                    self.assertEqual(expected["dirt_additive"], "1")
                    expected["wav"] = ""
                    expected["dirt_additive"] = "0"
                    expected["_ext_surface_type"] = "GRAVEL"
                self.assertEqual(dict(stage[name]), expected)
            self.assertIn("SCRIPT=map2lap_forcefield.lua", (folder/"extension/ext_config.ini").read_text())
            for wall in walls:
                self.assertEqual(wall.renderable, 0)
                front, back = np.split(wall.indices.reshape(-1, 3), 2)
                np.testing.assert_array_equal(front, back[:, ::-1])
            sky = meshes["nocol_music_sky"]
            road = meshes["1ROAD_deck_music"].vertices["pos"]
            eye = road.mean(axis=0)
            triangles = sky.vertices["pos"][sky.indices.reshape(-1, 3)]
            normals = np.cross(triangles[:, 1]-triangles[:, 0], triangles[:, 2]-triangles[:, 0])
            self.assertTrue(np.all((normals * (eye-triangles[:, 0])).sum(axis=1) > 0))
            self.assertEqual(sky.cast_shadows, 0)
            # The moon script draws the stars from the view direction, so they lie at infinity and not on the box.
            self.assertNotIn("nocol_music_stars", meshes)
            props = {key: rgb for key, _, _, rgb, _ in data["materials"][meshes["nocol_music_edge"].material].props}
            self.assertGreater(max(props["ksEmissive"]), .5)
            self.assertIn("KEY=ROAD", (folder / "data/surfaces.ini").read_text())
            self.assertTrue((folder / "ui/preview.png").is_file())

    def test_racing_deck_has_two_colour_light_falloff_and_dark_panels(self):
        from track import songtrack
        _, (_, encoded) = songtrack._road_material(racing=True)
        with Image.open(io.BytesIO(encoded)) as image:
            # The median along the road skips the transverse panel joints and distance markers.
            across = np.median(np.asarray(image), axis=0)
        # Sample each stroke of the direction pair and the single forward divider.
        def at(x):
            return across[round((len(across)-1)*x/12)]
        left, right, middle = at(3.85), at(4.15), at(6.)
        self.assertGreater(left[0], left[1]*1.4)
        self.assertGreater(right[1], right[0]*2)
        self.assertGreater(at(8.)[1], at(8.)[0]*2)
        for halo in (at(3.73), at(4.27), at(8.12)):
            self.assertGreater(halo.sum(), middle.sum()*1.25)
        self.assertLess(middle.max(), 100)

    def test_circuit_has_tunnel_lights_and_no_street_lamps(self):
        from track import songscenery
        # One full tunnel with no second entrance.
        z = -np.arange(0., 1201., 2)
        centre = np.column_stack((0*z, 0*z, z))
        side = np.array([6., 0., 0.])
        def build(mid):
            deck = np.stack((mid-side, mid, mid+side), axis=1).reshape(-1, 3)
            return {n.name: n for n in songscenery.scenery(deck, 0, circuit=True)[2]}
        meshes = build(centre)
        walls = np.concatenate([n.vertices["pos"] for key, n in meshes.items() if key.startswith("1WALL_music_tunnel")])
        start, end = -walls[:, 2].max(), -walls[:, 2].min()
        self.assertFalse(any(name.startswith("nocol_music_lamp") for name in meshes))
        shell = meshes["nocol_music_tunnel"].vertices["pos"]
        self.assertGreater(start, 90)
        self.assertLess(end, -z[-1]-80)
        self.assertGreater(end-start, 75)
        self.assertGreater(shell[np.abs(shell[:, 0]) < 5, 1].min(), 5)
        faces = shell[meshes["nocol_music_tunnel"].indices.reshape(-1, 3)]
        roof = faces[(faces[:, :, 1] > 6).all(axis=1)]
        self.assertTrue((np.cross(roof[:, 1]-roof[:, 0], roof[:, 2]-roof[:, 0])[:, 1] < 0).any())
        vault = meshes["nocol_music_tunnel_lit_lamps"].vertices["pos"]
        self.assertTrue(((start < -vault[:, 2]) & (-vault[:, 2] < end)).all())
        for sign in (-1, 1):
            self.assertTrue(((sign*vault[:, 0] > 2) & (vault[:, 1] > 7)).any())
        self.assertNotIn("nocol_music_tunnel", build(centre[:120]))

    def test_ceiling_turbines_have_a_rotating_hub_and_fixed_mount_in_the_export(self):
        from track import songtrack
        with tempfile.TemporaryDirectory() as temp:
            path = songtrack.build_song(dict(energy=[.55]*65, duration=65, window_dt=1), "Turbines", temp, design="city")
            with ZipFile(path) as archive:
                archive.extractall(temp)
            folder = Path(temp, "content/tracks", path.stem)
            ui = json.loads((folder/"ui/ui_track.json").read_bytes())
            self.assertIn(ui["map2lap_music_world"].title(), ui["description"])
            roots = kn5.read(folder / (path.stem + ".kn5"))["root"].children
            fans = [n for n in roots if n.name.startswith("M2L_TURBINE_")]
            self.assertGreater(len(fans), 0)
            for fan in fans:
                spin, = [n for n in fan.children if n.name.startswith("M2L_ROTOR_")]
                self.assertTrue(any("housing" in child.name for child in fan.children))
                self.assertTrue(all("rotor" in child.name for child in spin.children))
                blades = spin.children[0].vertices["pos"]
                self.assertLess(abs(blades[:, :2].max(axis=0)+blades[:, :2].min(axis=0)).max(), .14)
                self.assertGreater(spin.matrix[13]+blades[:, 1].min(), 5.3)
            self.assertIn("SCRIPT=map2lap_turbines.lua", (folder/"extension/ext_config.ini").read_text())
            self.assertTrue((folder/"extension/map2lap_turbines.lua").is_file())

    def test_tunnel_fans_pair_over_four_local_lanes_on_a_banked_deck(self):
        from track import songcourse, songroute, songscenery
        d = np.arange(0., 801., 2.)
        mid = np.column_stack((0*d, 0*d, -d))
        right = np.array([.96, .28, 0.])
        # A single tunnel widens from three lanes to four, then five.
        lanes = np.interp(d, [200, 240, 340, 380], [3, 4, 4, 5])
        for circuit, pitch in ((False, songroute.LANE), (True, songcourse.CIRCUIT_LANE)):
            edge = lanes[:, None]*pitch/2*right
            vertices = np.stack((mid-edge, mid, mid+edge), axis=1).reshape(-1, 3)
            nodes = songscenery.scenery(vertices, 0, circuit=circuit)[2]
            fans = [n for n in nodes if n.name.startswith("M2L_TURBINE_")]
            rotors = [c.name for n in fans for c in n.children if c.name.startswith("M2L_ROTOR_")]
            self.assertEqual(len(set(rotors)), len(fans))
            mounts = np.array([n.matrix[12:15] for n in fans])
            stations = np.unique(-mounts[:, 2])
            self.assertEqual(len(stations), 5)
            for at in stations:
                row = mounts[-mounts[:, 2] == at]
                count = np.interp(at, d, lanes)
                expected = [0.] if count < 4 else np.array([-1., 1.])*pitch*count/8
                np.testing.assert_allclose(np.sort(row @ right), expected, atol=.001)
                np.testing.assert_allclose(row @ [-.28, .96, 0.], 0., atol=.001)

    def test_both_portals_frame_the_banked_road_with_driver_facing_signs(self):
        from track import songscenery
        z = -np.arange(0., 801., 2)
        mid = np.column_stack((0*z, 0*z, z))
        right = np.array([.96, .28, 0.])
        up = np.array([-.28, .96, 0.])
        for half in (4., 15.):
            deck = np.stack((mid-half*right, mid, mid+half*right), axis=1)
            mats, textures, meshes = songscenery.scenery(deck.reshape(-1, 3), 0)
            frame = [n for n in meshes if n.name.startswith("nocol_music_portal_")]
            self.assertTrue(frame)
            self.assertFalse(any(n.name.startswith("1WALL_music_portal") for n in meshes))
            wall = np.concatenate([n.vertices["pos"] for n in meshes if n.name.startswith("1WALL_music_tunnel")])
            faces = next(n for n in frame if n.name == "nocol_music_portal_sign")
            self.assertIn(mats[faces.material].maps[0][2], dict(textures))
            corners = faces.vertices["pos"]
            self.assertEqual(len(corners), 8)
            self.assertGreater((corners @ up).min(), 5.5)
            self.assertLess((corners @ up).max(), 7.3)
            self.assertAlmostEqual(np.ptp(corners @ right), 5.76, places=3)
            np.testing.assert_allclose(np.unique(corners[:, 2]), [wall[:, 2].min(), wall[:, 2].max()], atol=1.5)
            triangles = corners[faces.indices.reshape(-1, 3)]
            self.assertTrue((np.cross(triangles[:, 1]-triangles[:, 0], triangles[:, 2]-triangles[:, 0])[:, 2] > 0).all())
            self.assertEqual(len(np.unique(faces.vertices["uv"][:, 0])), 4)

    def test_long_tunnel_takes_nineteen_intervals_then_leaves_open_sky(self):
        from track import songstructures
        stations = np.arange(0., 3000., 18.)
        side = np.tile([1., 0., 0.], (len(stations), 1))
        spans = songstructures.tunnel_spans(stations, side, stations[-1])
        self.assertGreater(len(spans), 1)
        first, end = spans[0]
        self.assertEqual(stations[end]-stations[first], 342.)
        for (_, last), (start, stop) in zip(spans, spans[1:]):
            self.assertGreaterEqual(stations[start]-stations[last], 850.)
            self.assertLessEqual(stations[stop]-stations[start], 350.)
        # Never stretch a tunnel through a gap just to reach the new maximum.
        clear = np.zeros(len(stations), bool)
        clear[10:16] = True
        clear[80:85] = True
        self.assertEqual(songstructures.tunnel_spans(stations, side, stations[-1], clear), [(10, 15)])

    def test_tunnel_outer_casings_follow_the_banks_and_leave_the_collision_shell_inside(self):
        from track import songscenery
        z = -np.arange(0., 801., 2)
        mid = np.column_stack((0*z, 0*z, z))
        bank = np.deg2rad(14)
        right = np.array([np.cos(bank), np.sin(bank), 0])
        up = np.array([-np.sin(bank), np.cos(bank), 0])
        for width in (4., 15.):
            deck = np.stack((mid-width*right, mid, mid+width*right), axis=1)
            materials, _, meshes = songscenery.scenery(deck.reshape(-1, 3), 0)
            nodes = {n.name: n for n in meshes}
            for suffix in ("", "_lit"):
                base = "music_tunnel"+suffix
                shell = nodes["1WALL_"+base]
                np.testing.assert_array_equal(shell.vertices["pos"], nodes["nocol_"+base].vertices["pos"])
                self.assertFalse(any(n.startswith("1WALL_"+base+"_ceramic") for n in nodes))
                for role in ("ceramic", "graphite"):
                    mesh = nodes["nocol_"+base+"_"+role]
                    self.assertEqual(materials[mesh.material].name, "music_rail_"+role)
                    self.assertTrue(mesh.renderable)
                outer = nodes["nocol_"+base+"_ceramic"].vertices["pos"]
                self.assertGreater((outer @ up).max(), (shell.vertices["pos"] @ up).max())
                for side in (-1, 1):
                    self.assertGreater((side*(outer @ right)).max(), (side*(shell.vertices["pos"] @ right)).max())
                    self.assertLess((side*(outer @ right)).max(), width+songscenery.SHOULDER_WIDTH+.4)

    def test_tunnel_panels_have_visible_seams_between_the_luminous_ribs(self):
        from track import songscenery
        z = -np.arange(0., 801., 2)
        mid = np.column_stack((0*z, 0*z, z))
        side = np.array([6., 0., 0.])
        materials, textures, nodes = songscenery.scenery(np.stack((mid-side, mid, mid+side), axis=1).reshape(-1, 3), 0)
        shell = next(n for n in nodes if n.name == "nocol_music_tunnel")
        surface = materials[shell.material]
        with Image.open(io.BytesIO(dict(textures)[surface.maps[0][2]])) as tile:
            pixels = np.asarray(tile)
        self.assertGreater(np.ptp(pixels[:, :, 2]), 35)
        self.assertGreater(np.median(pixels[:, :, 2]), 45)
        self.assertGreater(np.median(pixels[:, :, 2]), np.median(pixels[:, :, 0]))
        for side, sign, channel in (("left", -1, 0), ("right", 1, 2)):
            strip = next(n for n in nodes if n.name == "nocol_music_tunnel_"+side)
            self.assertTrue((sign*strip.vertices["pos"][:, 0] > 0).all())
            emission = next(p[3] for p in materials[strip.material].props if p[0] == "ksEmissive")
            self.assertGreater(emission[channel], 2)

    def test_banked_shoulders_support_tunnel_walls(self):
        from track import songscenery
        z = -np.arange(0., 801., 2)
        mid = np.column_stack((0*z, 0*z, z))
        bank = np.deg2rad(14)
        right = np.array([np.cos(bank), np.sin(bank), 0])
        up = np.array([-np.sin(bank), np.cos(bank), 0])
        deck = np.stack((mid-6*right, mid, mid+6*right), axis=1)
        meshes = songscenery.scenery(deck.reshape(-1, 3), 0)[2]
        def points(name):
            return np.concatenate([n.vertices["pos"] for n in meshes if n.name == name or n.name.startswith(name+"_")])
        shoulder = points("1ROAD_deck_music_shoulder")
        fields = [n for n in meshes if n.name.startswith("1GRAVEL_ground_music_field")]
        self.assertTrue(fields and all(not n.renderable for n in fields))
        gravel = np.concatenate([n.vertices["pos"] for n in fields])
        self.assertTrue(np.all(abs(gravel @ up) < .002))
        self.assertAlmostEqual(abs(gravel @ right).max(), 19.8, places=3)
        for mesh in fields:
            p = mesh.vertices["pos"][mesh.indices.reshape(-1, 3)]
            self.assertTrue((np.cross(p[:, 1]-p[:, 0], p[:, 2]-p[:, 0]) @ up > 0).all())
        # A continuous upright rim catches cars coming off either bank and behind the grid/runout.
        ends = []
        for side in ("left", "right"):
            outer = gravel[(abs(abs(gravel @ right)-19.8) < .002) & (gravel[:, 0]*(1 if side=="right" else -1)>0)]
            wall = next(n for n in meshes if n.name == "1WALL_music_boundary_"+side)
            self.assertEqual(wall.renderable, 0)
            bottom, top = wall.vertices["pos"].reshape(-1, 2, 3).transpose(1, 0, 2)
            outer = outer[np.argsort(-outer[:, 2])]
            np.testing.assert_allclose(bottom[:, [0,2]], outer[:, [0,2]], atol=.002)
            self.assertTrue((bottom[:,1] < outer[:,1]).all() and (top[:,1] > outer[:,1]+4).all())
            front, back = np.split(wall.indices.reshape(-1,3), 2)
            np.testing.assert_array_equal(front, back[:,::-1])
            ends.append(bottom[[0,-1]])
        for i, label in enumerate(("start","end")):
            cap = next(n for n in meshes if n.name == "1WALL_music_boundary_"+label)
            np.testing.assert_allclose(cap.vertices["pos"][::2], [e[i] for e in ends], atol=.002)
        # Both top edges have to meet every actual road station.
        for sign in (-1, 1):
            on_seam = np.isclose(gravel @ right, sign*7.8, atol=.002)
            np.testing.assert_array_equal(np.unique(gravel[on_seam, 2]), z[::-1])
            inners = shoulder[np.isclose(shoulder @ right, sign*6, atol=.002) & (np.abs(shoulder @ up) < .002)]
            np.testing.assert_array_equal(np.unique(inners[:, 2]), z[::-1])
        p = points("nocol_music_tunnel")
        for sign in (-1, 1):
            contact = p[(p @ right * sign > 6) & (np.abs(p @ up) < .16)]
            self.assertGreater(len(contact), 4)
            self.assertLessEqual(abs(contact @ right).max(), abs(shoulder @ right).max()+.02)

    def test_weather_preserves_circuit_tunnel_lighting(self):
        from track import songtrack
        from app import weather
        with tempfile.TemporaryDirectory() as temp:
            song = dict(song_id="test", energy=[.8]*60, window_dt=1, duration=60)
            path = songtrack.build_song(song, "Lights", temp, kind="circuit")
            with ZipFile(path) as archive:
                archive.extractall(temp)
            folder = Path(temp, "content/tracks", path.stem)
            data = kn5.read(folder / (path.stem + ".kn5"))
            meshes = {n.name: n for n in data["root"].children if n.cls == 2}
            self.assertFalse(any(name.startswith("nocol_music_lamp") for name in meshes))
            self.assertIn("nocol_oil_arch", meshes)
            self.assertTrue((folder/"extension/map2lap_desert.lua").is_file())
            self.assertIn("flare,", (folder/"extension/map2lap_desert.csv").read_text())
            self.assertNotIn("nocol_music_tunnel", meshes)
            heads = meshes["nocol_music_tunnel_lit_lamps"]
            material = data["materials"][heads.material].name
            config = folder / "extension/ext_config.ini"
            original = config.read_text()
            self.assertIn("[LIGHT_SERIES_...]", original)
            self.assertIn("MATERIALS = " + material, original)
            self.assertIn("1, 0.68, 0.36", original)
            self.assertIn("SHADOWS = 0", original)
            weather.install_track(folder)
            self.assertIn(original, config.read_text())
