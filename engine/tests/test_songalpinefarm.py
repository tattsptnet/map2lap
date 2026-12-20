"""Alpine: farms, barns and huts on the meadows and the pasture fences along the road."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT/"src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_songalpine import mountain_pass
from track import kn5, songalpinefarm, songmars, songscenery

BUILDINGS = {"farmhouse", "barn", "hut", "chapel"}


class AlpineFarmTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pit, (cls.left, cls.right) = mountain_pass(150., .05)
        cls.plan = {}
        songmars.scenery(cls.pit, cls.left, cls.right, 0, "farms", "alpine", plan=cls.plan)
        cls.rows = songalpinefarm.placements(cls.pit, cls.left, cls.right, cls.plan)
        cls.homes = [r for r in cls.rows if r[0] in BUILDINGS]
        cls.fences = [r for r in cls.rows if r[0] == "fence"]

    def road_distance(self, p):
        return np.linalg.norm(self.pit.deck.centre[:, [0, 2]]-np.asarray(p)[[0, 2]], axis=1).min()

    def test_farms_stand_on_the_meadow_beside_the_road_and_face_it(self):
        kinds = [r[0] for r in self.homes]
        self.assertGreaterEqual(kinds.count("farmhouse"), 3)
        self.assertGreaterEqual(kinds.count("barn"), 3)
        self.assertGreaterEqual(kinds.count("hut"), 3)
        x, z, y = self.plan["ground"]
        for model, *values in self.homes:
            p, side, look = np.reshape(values, (3, 3))
            self.assertGreater(self.road_distance(p), 35.)
            # A building stands level, its axes a rotation (no mirror): side = up x look.
            np.testing.assert_allclose(np.cross([0., 1., 0.], look), side, atol=1e-5)
            # Its walls reach 2 m below its floor: no corner hangs in the air, no floor is buried.
            for a, b in ((-1, -1), (-1, 1), (1, -1), (1, 1)):
                r = songalpinefarm.SITES[model].radius*.7
                q = p+a*r*side+b*r*look
                ground = songalpinefarm.height(x, z, y, q[0], q[2])
                self.assertLess(p[1]-2., ground+.05, model)
                self.assertGreater(p[1]+1.2, ground, model)
        # The front (-look) of every farmhouse looks towards the nearest road, in the village towards the church.
        church = next(np.array(r[1:4]) for r in self.rows if r[0] == "church")
        for model, *values in (r for r in self.homes if r[0] == "farmhouse"):
            p, side, look = np.reshape(values, (3, 3))
            if np.linalg.norm(p-church) < 90.:
                self.assertLess(np.linalg.norm(p-10.*look-church), np.linalg.norm(p-church)-5.)
                continue
            self.assertLess(self.road_distance(p-10.*look), self.road_distance(p)-5.)

    def test_herds_graze_on_gentle_meadow_behind_the_fence(self):
        x, z, y = self.plan["ground"]
        cows = [r for r in self.rows if r[0].startswith("cow")]
        self.assertGreaterEqual(len(cows), 15)
        # Several breeds and poses, never one copied cow.
        self.assertGreaterEqual(len({r[0] for r in cows}), 5)
        places = np.array([r[1:4] for r in cows])
        fence = np.array([r[1:4] for r in self.fences])
        for p in places:
            # On the ground, outside the fence, in company.
            self.assertLess(abs(p[1]-songalpinefarm.height(x, z, y, p[0], p[2])), .1)
            self.assertGreater(self.road_distance(p), 30.)
            self.assertGreater(np.linalg.norm(fence-p, axis=1).min(), 2.)
            gaps = np.sort(np.linalg.norm(places-p, axis=1))
            self.assertGreater(gaps[1], 1.9)
            self.assertLess(gaps[2], 40.)
        kinds = {r[0] for r in self.rows}
        for model in ("trough", "cross", "signpost", "chapel", "woodpile", "bale", "bench", "arnica", "daisies", "bells"):
            self.assertIn(model, kinds)
        self.assertTrue({"boulder", "boulderflat", "boulders"} & kinds)

    def test_nothing_stands_inside_a_building(self):
        solid = [r for r in self.rows if r[0] in songalpinefarm.SITES]
        for model, px, _, pz, *_ in self.rows:
            if model in songalpinefarm.SITES or model in songalpinefarm.MARKERS or model == "fence":
                continue
            for home, hx, _, hz, *_ in solid:
                self.assertGreater(np.hypot(px-hx, pz-hz), songalpinefarm.SITES[home].radius*.75, (model, home))

    def test_no_tree_grows_through_a_building(self):
        trees = np.array([[t["pos"][0], t["pos"][2]] for t in self.plan["trees"]])
        for model, x, y, z, *_ in self.homes:
            gap = np.linalg.norm(trees-[x, z], axis=1).min()
            self.assertGreater(gap, songalpinefarm.SITES[model].radius)

    def test_fences_follow_both_sides_on_the_ground_and_leave_the_pit_open(self):
        self.assertGreater(len(self.fences)*songalpinefarm.BAY, 1.2*self.pit.deck.distance[-1])
        x, z, y = self.plan["ground"]
        near = self.pit.deck.frame(self.pit.station(0.))[0]
        for _, *values in self.fences[::7]:
            p, side, look = np.reshape(values, (3, 3))
            for foot in (p, p+side*songalpinefarm.BAY):
                self.assertAlmostEqual(foot[1], songalpinefarm.height(x, z, y, foot[0], foot[2]), delta=.15)
            self.assertAlmostEqual(np.linalg.norm(side[[0, 2]]), 1., delta=.15)
            self.assertGreater(np.linalg.norm(p-near), 55.)

    def test_the_meadow_reaches_the_fence_at_the_height_the_car_drives_on(self):
        # The grass strip beside the road ends at the fence. The ground it stands on lay a metre lower and hid the fence
        # behind the strip.
        x, z, y = self.plan["ground"]
        deck = self.pit.deck
        away = np.abs(self.pit.offset(deck.distance)) > 120.
        for rim in (self.left, self.right):
            width = np.linalg.norm(rim-deck.centre, axis=1)
            for share in np.linspace(0., 1., 9):
                p = (deck.centre+share*(rim-deck.centre))[away]
                drop = p[:, 1]-songalpinefarm.height(x, z, y, p[:, 0], p[:, 2])
                self.assertGreater(drop.min(), 0.)                  # never through the road or above the verge
                if (share*width[away] > deck.rim[away]).all():
                    # (The cells along the shoulder also have corners half a metre under the paving.)
                    self.assertLess(np.percentile(drop, 99), .45)
        for _, *values in self.fences[::7]:
            foot = np.array(values[:3])
            rim = min((self.left, self.right), key=lambda r: np.hypot(*(r-foot)[:, [0, 2]].T).min())
            k = np.hypot(*(rim-foot)[:, [0, 2]].T).argmin()
            self.assertAlmostEqual(foot[1], rim[k, 1], delta=.35)

    def test_marker_posts_line_the_road_red_on_the_right_and_stones_guard_tight_bends(self):
        pit, sides = mountain_pass(60., .05)
        rows = songalpinefarm.markers(pit, *sides)
        deck = pit.deck
        kinds = {r[0] for r in rows}
        self.assertEqual(kinds, {"post", "snowpost", "stone", "mossstone"})
        # Snow poles on the upper part of the pass, plain posts below.
        mean = {k: np.mean([r[2] for r in rows if r[0] == k]) for k in kinds}
        self.assertGreater(mean["snowpost"], mean["post"])
        sides_seen = set()
        for model, *values in rows:
            p, side, look = np.reshape(values, (3, 3))
            i = np.linalg.norm(deck.centre-p, axis=1).argmin()
            out = (p-deck.centre[i])@deck.right[i]
            sign = np.sign(out)
            # On the grass just beyond the paved shoulder, clear of the pit apron.
            edge = deck.width[i]+songscenery.SHOULDER_WIDTH
            self.assertTrue(edge < abs(out) < edge+1.2, (model, out))
            self.assertFalse(sign > 0 and abs(pit.offset(deck.distance[i])) < pit.access_end)
            if model.endswith("post"):
                # The red reflector (+z) meets the traffic on its own side of the road.
                forward = deck.centre[min(i+1, len(deck.centre)-1)]-deck.centre[max(i-1, 0)]
                self.assertLess(sign*(look@forward), 0.)
                sides_seen.add(sign)
            else:
                # The half circle turns right, so its outer edge is the left one.
                self.assertEqual(sign, -1.)
        self.assertEqual(sides_seen, {-1., 1.})

    def test_library_holds_each_model_once_and_lua_streams_it(self):
        with tempfile.TemporaryDirectory() as folder:
            songalpinefarm.write(Path(folder), self.rows, self.plan["air"])
            bank = kn5.read(Path(folder)/"map2lap_alpine.kn5")
            names = [n.name for n in bank["root"].children]
            # Every track's ropes are its own: the one model that no file holds.
            self.assertEqual({r[0] for r in self.rows}-set(songalpinefarm.MODELS), {"cable"})
            for model in (*songalpinefarm.MODELS, "cable"):
                self.assertTrue(any(n.startswith(f"nocol_alpine_{model}_") for n in names), model)
            plan = json.loads((Path(folder)/"map2lap_alpine.json").read_bytes())
            self.assertEqual(len(plan), len(self.rows))
            self.assertTrue(all(len(r) == 10 for r in plan))

    @unittest.skipUnless(shutil.which("luajit"), "Needs LuaJIT")
    def test_lua_shows_near_models_and_retires_far_ones(self):
        subprocess.run(["luajit", str(Path(__file__).with_name("songalpinefarm.lua")),
                        str(ROOT/"src/track/map2lap_alpine.lua")], check=True)

    @unittest.skipUnless(shutil.which("luajit"), "Needs LuaJIT")
    def test_sky_turns_to_the_sun_and_lets_the_night_through(self):
        subprocess.run(["luajit", str(Path(__file__).with_name("songalpinesky.lua")),
                        str(ROOT/"src/track/map2lap_alpinesky.lua")], check=True)


if __name__ == "__main__":
    unittest.main()
