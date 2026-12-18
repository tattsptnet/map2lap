"""Circuit kerbs, sand runoff, suspended lights and desert on the exported song deck."""
from pathlib import Path
import sys
import tempfile
import unittest

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from track import songcourse, songpit, songrace, songscenery, songstructures


def course():
    """A circuit with changing width and bank, its two wall lines and its pit. Pure."""
    song = dict(energy=np.repeat([.3, .92, .4, .8], 60), duration=240., window_dt=1., bpm=130.,
                source_onsets=[dict(t=t, strength=1., band=2*(i%2), source="harmonic")
                               for i, t in enumerate(range(12, 228, 12))])
    rows = songcourse.mixed_frames(songrace.frames(song), song)
    mid, edge = rows[:, 1:4], rows[:, 4:7]
    pit = songpit.PitLane(np.stack((mid-edge, mid, mid+edge), axis=1), True)
    return pit, songscenery.field_edges(mid, edge, pit.width(pit.deck.distance))


def mountain_pass(radius, grade):
    """Two 2.4 km straights joined by a half circle, sampled every two metres. Pure."""
    d = np.arange(0., 2401., 2.)
    turn = np.linspace(0., np.pi, round(np.pi*radius/2)+1)[1:-1]
    x = np.r_[0*d, radius*(1-np.cos(turn)), 0*d+2*radius]
    z = np.r_[-d, -d[-1]-radius*np.sin(turn), -d[::-1]]
    heading = np.r_[0*d, turn, 0*d+np.pi]
    edge = 6*np.column_stack((np.cos(heading), 0*x, np.sin(heading)))
    mid = np.column_stack((x, grade*np.arange(len(x))*2, z))
    pit = songpit.PitLane(np.stack((mid-edge, mid, mid+edge), axis=1), False)
    return pit, songscenery.field_edges(mid, edge, pit.width(pit.deck.distance))


class MarsTest(unittest.TestCase):
    def test_slope_continues_across_the_valley_between_switchbacks(self):
        from track import songmars
        # A long return runs parallel to the upper straight. Check the
        # hillside between them where the two roads differ by 400 m.
        pit, sides = mountain_pass(200., -.10)
        x, z, y, _ = songmars.terrain(pit.deck, "pass", rims=sides)
        across = np.interp([0., 100., 200., 300., 400.], x, y[np.argmin(abs(z+700.))])
        for line in (pit.deck.centre, *sides):
            i, j = np.searchsorted(x, line[:, 0]), np.searchsorted(z, line[:, 2])
            for dx, dz in ((0, 0), (0, -1), (-1, 0), (-1, -1)):
                self.assertTrue(np.all(y[j+dz, i+dx] < line[:, 1]))
        # Each quarter carries some of the descent even with dunes on top.
        self.assertTrue(np.all(np.diff(across) < -40.), across)

    def test_long_climb_and_descent_keep_the_mountainside_at_both_walls(self):
        from track import songmars
        # Two long straights 72 m apart, joined by a hairpin. The far ends
        # differ by over 400 m, so a single slope limit cannot join them.
        for grade in (-.10, .10):
            with self.subTest(grade=grade):
                pit, sides = mountain_pass(36., grade)
                _, _, nodes = songmars.scenery(pit, *sides, 0, "pass")
                for label in ("left", "right"):
                    bank = next(n for n in nodes if n.name == "nocol_mars_bank_"+label)
                    rim, toe = bank.vertices["pos"].reshape(-1, 2, 3).transpose(1, 0, 2)
                    # The narrow strip behind the wall only closes the seam.
                    self.assertLess(np.max(rim[:, 1]-toe[:, 1]), 10.)

    def test_only_circuit_has_kerbs_and_each_design_keeps_its_own_runoff(self):
        from app import musictrack
        from track import kn5, songmars, songtrack
        song = dict(duration=48, window_dt=1., energy=np.repeat([.4, .96, .3, .72], 12))
        for kind, design in (("circuit", "space"), ("circuit", "city"), ("circuit", "desert"),
                             ("route", "ocean"), ("route", "desert")):
            with self.subTest(kind=kind, design=design), tempfile.TemporaryDirectory() as ac:
                archive = songtrack.build_song(song, "Kerbs", ac, kind=kind, design=design)
                folder, _ = musictrack.unpack(archive, ac)
                model = kn5.read(folder/(folder.name+".kn5"))
                meshes = list(kn5.walk_meshes(model["root"]))
                kerbs = [n for n in meshes if n.name.startswith("1KERB_")]
                self.assertEqual(bool(kerbs), kind == "circuit")
                for kerb in kerbs:
                    self.assertEqual(model["materials"][kerb.material].maps[0][2], songmars.SHEET)
                for prefix, expected in (("nocol_music_concrete_", design == "city"),
                                         ("1GRAVEL_ground_music_field_", design == "space"),
                                         ("nocol_music_underside", design in ("space", "city")),
                                         ("1GRAVEL_music_sand_", design in ("ocean", "desert"))):
                    self.assertEqual(any(n.name.startswith(prefix) for n in meshes), expected, prefix)
                for side in ("left", "right"):
                    self.assertTrue(any(n.name.startswith("1ROAD_deck_music_shoulder_"+side) for n in meshes))
                    self.assertTrue(any(n.name.startswith("1WALL_music_boundary_"+side) for n in meshes))

    def test_kerbs_replace_road_shoulder_without_gaps_or_gravel_overlap(self):
        from track import songmars
        pit, _ = course()
        deck = pit.deck
        for sign in (-1, 1):
            kerb = songmars.kerbs(pit, sign)
            self.assertTrue(kerb.any())
            self.assertFalse(kerb[abs(pit.offset(deck.distance)) <= pit.access_end].any())
            inside = deck.centre+sign*deck.width[:, None]*deck.right
            outside = inside+sign*songscenery.SHOULDER_WIDTH*deck.right
            nodes = songmars.shoulder(pit, 11, inside, outside, sign, 10)
            total = 0.
            for n in nodes:
                pos = n.vertices["pos"]
                self.assertIn(n.material, (10, 11))
                self.assertEqual(n.name.startswith("1KERB_"), n.material == 11)
                tri = pos[n.indices.reshape(-1, 3)]
                area = np.cross(tri[:, 1]-tri[:, 0], tri[:, 2]-tri[:, 0])[:, 1]
                self.assertTrue((area > 0).all())
                total += area.sum()
            quad = np.cross(outside[:-1]-inside[1:], outside[1:]-inside[:-1])
            self.assertAlmostEqual(total/abs(quad[:, 1].sum()), 1., delta=.001)

    def test_sand_reaches_the_walls_on_both_banks_and_behind_the_pits(self):
        from track import songground, songmars
        pit, sides = course()
        deck = pit.deck
        mats, images, nodes = songmars.scenery(pit, *sides, 0, "bank")
        for label, sign, rim in zip(("left", "right"), (-1, 1), sides):
            sand = next(n for n in nodes if n.name == "1GRAVEL_music_sand_"+label)
            self.assertTrue(sand.renderable)
            self.assertEqual(mats[sand.material].name, "music_mars_sand")
            np.testing.assert_allclose(sand.vertices["uv"]*songground.RUNOFF_TILE, sand.vertices["pos"][:, (0, 2)])
            inner, outer = sand.vertices["pos"].reshape(-1, 2, 3).transpose(1, 0, 2)
            width = deck.width+songscenery.SHOULDER_WIDTH
            if sign > 0:
                width += pit.width(deck.distance)
            np.testing.assert_allclose(inner, deck.centre+sign*width[:, None]*deck.right, atol=.001)
            np.testing.assert_array_equal(outer, rim.astype("f"))
            np.testing.assert_allclose(np.linalg.norm(inner-outer, axis=1).min(), 1 if sign > 0 else 12, atol=.001)
            tri = sand.vertices["pos"][sand.indices.reshape(-1, 3)]
            self.assertTrue((np.cross(tri[:, 1]-tri[:, 0], tri[:, 2]-tri[:, 0])[:, 1] > 0).all())
            bank = next(n for n in nodes if n.name == "nocol_mars_bank_"+label)
            np.testing.assert_array_equal(bank.vertices["pos"][::2], outer)

    def test_both_floating_lamp_models_remain_available_as_assets(self):
        for style in ("wing", "twin"):
            verts = songstructures._parts("lamp_"+style)["Optics"][0]["pos"]
            self.assertLess(np.abs(verts[:, 0]).min(), .5 if style == "wing" else 5.)
            if style == "twin":
                self.assertGreater(np.abs(verts[:, 0]).min(), 3.)

    def test_kerbs_stop_before_tunnels_and_their_approaches(self):
        from track import songmars
        pit, _ = course()
        deck = pit.deck
        st, spans = songstructures.tunnel_layout(deck, True, pit)
        for sign in (-1, 1):
            kerb = songmars.kerbs(pit, sign)
            for a, b in spans:
                self.assertFalse(kerb[(deck.distance >= st[a-1]) & (deck.distance <= st[b+1])].any())

    def test_protections_follow_the_sand_rim_even_at_the_pit(self):
        from track import songmars
        pit, sides = course()
        mats, images, nodes = songmars.scenery(pit, *sides, 12, "mars")
        self.assertTrue(images)
        self.assertTrue(any(n.name.startswith("M2L_PUMP_") for n in nodes))
        self.assertTrue(any(n.name.startswith("nocol_mars_drift") for n in nodes))
        nodes = [n for n in nodes if not n.name.startswith("M2L_PUMP_")]
        self.assertTrue(all(n.name.startswith(("nocol_mars_", "1GRAVEL_music_sand_")) for n in nodes))
        for n in nodes:
            self.assertTrue(12 <= n.material < 12+len(mats))
            self.assertLessEqual(len(n.vertices), 65535)
            self.assertTrue(np.isfinite(n.vertices["pos"]).all())
        for side, line in zip(("left", "right"), sides):
            points = np.concatenate([n.vertices["pos"] for n in nodes if n.name.startswith("nocol_mars_protection_"+side)])
            found = set(map(tuple, points))
            self.assertTrue(all(tuple(p) in found for p in line.astype("f")))
        for kind in ("brake_150", "brake_100", "brake_50", "banner", "fence", "rock", "dunes"):
            self.assertTrue(any(n.name.startswith("nocol_mars_"+kind) for n in nodes), kind)

    def test_brake_boards_have_an_unobstructed_bay(self):
        from track import songmars
        pit, sides = course()
        nodes = songmars._furniture(pit, *sides, 12)
        parts = songstructures._parts("mars")
        brake, banner = parts["brake"][0], parts["banner"][0]
        along = banner["pos"][:, 0]
        for side in ("left", "right"):
            signs = [n for n in nodes if n.name.startswith("nocol_mars_brake_") and n.name.endswith(side)]
            panels = [n for n in nodes if n.name.startswith("nocol_mars_banner_"+side)]
            for sign in signs:
                # The board stands across the wall, banners run along it. Neither can cross the other.
                boards = sign.vertices["pos"].reshape(-1, len(brake), 3).mean(axis=1)
                for panel in panels:
                    points = panel.vertices["pos"].reshape(-1, len(banner), 3)
                    ends = points[:, [along.argmin(), along.argmax()]]
                    for point in boards:
                        offsets = ends[:, :, [0, 2]]-point[[0, 2]]
                        self.assertTrue(((offsets[:, 0]*offsets[:, 1]).sum(axis=1) > 0).all())

    def test_sand_has_two_dimensional_detail_and_sandstone_has_smooth_contours(self):
        from track import songmars
        pit, sides = course()
        mats, images, nodes = songmars.scenery(pit, *sides, 0, "detail")
        for role in ("dunes", "rock0", "rock1", "rock2", "rock3"):
            meshes = [n for n in nodes if n.name.startswith("nocol_mars_"+role)]
            sheet = mats[meshes[0].material].maps[0][2]
            self.assertIn(sheet, dict(images))
            self.assertNotEqual(sheet, songmars.SHEET)
            uv = np.concatenate([n.vertices["uv"] for n in meshes])
            self.assertTrue((np.ptp(uv, axis=0) > .5).all())
            # Shared vertices interpolate normals around the flanks, even under raking light.
            self.assertLess(sum(len(n.vertices) for n in meshes), sum(n.indices.size//3 for n in meshes))

    def test_rock_bases_reach_the_sand_on_the_downhill_side(self):
        from track import songmars
        pit, _ = course()
        x, z, y, clearance = songmars.terrain(pit.deck, "ridge")
        for n in songmars._rocks(x, z, y, clearance, "ridge", 0):
            # The bottom cap uses the lowest strip of the cylindrical unwrap.
            foot = n.vertices["pos"][n.vertices["uv"][:, 1] > .92]
            i, j = np.searchsorted(x, foot[:, 0]), np.searchsorted(z, foot[:, 2])
            for dx, dz in ((0, 0), (0, -1), (-1, 0), (-1, -1)):
                self.assertTrue(np.all(foot[:, 1] <= y[j+dz, i+dx]))

    def test_planet_follows_relief_and_never_rises_through_either_road_edge(self):
        from track import songmars
        pit, sides = course()
        x, z, y, clearance = songmars.terrain(pit.deck, "dust")
        self.assertGreater(y.max()-y.min(), 45)
        # No cliff where the field sampling ends and the distant dunes take over.
        self.assertTrue(np.isfinite(clearance).all())
        for heights, axis in ((y, x), (y.T, z)):
            self.assertLess(np.max(abs(np.diff(heights)/np.diff(axis))), 1.)
        for line in (pit.deck.centre, *sides):
            i, j = np.searchsorted(x, line[:, 0]), np.searchsorted(z, line[:, 2])
            for dx, dz in ((0, 0), (0, -1), (-1, 0), (-1, -1)):
                self.assertTrue(np.all(y[j+dz, i+dx] < line[:, 1]))
        np.testing.assert_array_equal(y, songmars.terrain(pit.deck, "dust")[2])
        self.assertFalse(np.array_equal(y, songmars.terrain(pit.deck, "red")[2]))
