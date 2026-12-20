"""Alpine: the village, the inn and the cable car above the pass, and what flies there."""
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
from test_songalpine import mountain_pass  # noqa: E402
from track import songalpinefarm, songalpinevillage as village, songmars, songpit  # noqa: E402


class AlpineVillageTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pit, (cls.left, cls.right) = mountain_pass(150., .05)
        cls.plan = {}
        songmars.scenery(cls.pit, cls.left, cls.right, 0, "farms", "alpine", plan=cls.plan)
        cls.rows = songalpinefarm.placements(cls.pit, cls.left, cls.right, cls.plan)
        cls.ground = cls.plan["ground"]

    def of(self, *models):
        return [(r[0], *np.reshape(r[1:], (3, 3))) for r in self.rows if r[0] in models]

    def road(self, p):
        return np.linalg.norm(self.pit.deck.centre[:, [0, 2]]-np.asarray(p)[[0, 2]], axis=1).min()

    def test_houses_gather_around_a_church_on_level_plots(self):
        (_, church, _, _), = self.of("church")
        near = [h for h in self.of("farmhouse", "barn") if np.linalg.norm(h[1]-church) < 90.]
        self.assertGreaterEqual(len(near), 4)
        self.assertGreater(self.road(church), 60.)
        ring = np.linspace(0., 2*np.pi, 13)[:-1]
        for model, p, _, look in [*self.of("church", "inn", "terminal"), *near]:
            # A station's origin is the entrance of its rope, 15 m before its middle.
            p = p-15.*look if model == "terminal" else p
            r = .8*songalpinefarm.ROOM[model]
            around = songalpinefarm.height(*self.ground, p[0]+r*np.cos(ring), p[2]+r*np.sin(ring))
            self.assertLess(np.ptp(around), 1.2, model)

    def test_the_inns_terrace_looks_at_the_road(self):
        (_, inn, _, look), = self.of("inn")
        self.assertTrue(40. < self.road(inn) < 110.)
        self.assertLess(self.road(inn-15.*look), self.road(inn)-8.)

    def test_cable_car_clears_the_ground_the_road_and_the_pits(self):
        air = self.plan["air"]
        self.assertEqual(len(self.of("terminal")), 2)
        towers = self.of("tower")
        self.assertGreaterEqual(len(towers), 1)
        for _, p, side, look in towers:
            self.assertGreater(self.road(p), 25.)
            np.testing.assert_allclose(np.cross([0., 1., 0.], look), side, atol=1e-5)
        for rope in (air["up"], air["down"]):
            rope = np.array(rope)
            steps = np.linalg.norm(np.diff(rope, axis=0), axis=1)
            self.assertLess(np.ptp(steps[1:-1]), .6)                 # even points: the cabins keep their speed
            drop = rope[:, 1]-songalpinefarm.height(*self.ground, rope[:, 0], rope[:, 2])
            self.assertGreater(drop.min(), 3.2)                      # a cabin hangs 3.1 m under its rope
            distance = np.array([self.road(p) for p in rope])
            if (distance < 14.).any():
                deck = self.pit.deck
                for p in rope[distance < 14.]:
                    k = np.linalg.norm(deck.centre[:, [0, 2]]-p[[0, 2]], axis=1).argmin()
                    self.assertGreater(p[1]-deck.centre[k, 1], 8.2)       # the cabins pass 5 m above the road
                    self.assertGreater(abs(self.pit.offset(deck.distance[k])), songpit.ACCESS_END+60.)
        # No tree reaches into the cabins' way.
        line = np.array(air["up"])
        for tree in self.plan["trees"]:
            k = np.linalg.norm(line[:, [0, 2]]-np.array(tree["pos"])[[0, 2]], axis=1).argmin()
            self.assertGreater(np.linalg.norm(line[k, [0, 2]]-np.array(tree["pos"])[[0, 2]]), 6.)

    def test_cable_car_also_climbs_a_wall_behind_a_level_valley(self):
        # A long song's valley floor stays level for 250 m beside the road, then the mountain rises at once.
        x = z = np.arange(-900., 901., 5.)
        out = np.broadcast_to(np.abs(x), (len(z), len(x)))
        y = 190.*np.clip((out-250.)/230., 0., 1.)+.1*np.maximum(out-480., 0.)
        meadow = (out < 250.).astype(float)
        for seed in range(3):
            line = village.cableway(x, z, y, out, (meadow, 0.*y, 0.*y, 0.*y), [], np.random.default_rng(seed))
            self.assertIsNotNone(line, seed)
            self.assertGreater(line[0][-1, 1]-line[0][0, 1], 60.)

    def test_gliders_and_birds_circle_clear_of_the_mountains(self):
        flyers = self.plan["air"]["flyers"]
        self.assertEqual({f["model"] for f in flyers}, {"glider", "balloon", "buzzard"})
        turn = np.linspace(0., 2*np.pi, 25)
        for f in flyers:
            ground = songalpinefarm.height(*self.ground, f["x"]+f["r"]*np.cos(turn), f["z"]+f["r"]*np.sin(turn))
            self.assertGreater(f["y"]-f["bob"]-ground.max(), 12., f["model"])

    def test_haymaking_and_sheep_share_the_meadows(self):
        kinds = [r[0] for r in self.rows]
        self.assertGreaterEqual(kinds.count("haystack"), 12)
        self.assertGreaterEqual(sum(k in ("sheep", "sheepgraze", "lamb") for k in kinds), 12)
        for model in ("tractor", "beehouse"):
            self.assertIn(model, kinds)

    @unittest.skipUnless(shutil.which("luajit"), "Needs LuaJIT")
    def test_lua_moves_cabins_along_the_ropes_and_banks_the_gliders(self):
        with tempfile.TemporaryDirectory() as folder:
            file = Path(folder)/"air.json"
            file.write_text(json.dumps(self.plan["air"]))
            subprocess.run(["luajit", str(Path(__file__).with_name("songalpineair.lua")),
                            str(ROOT/"src/track/map2lap_alpineair.lua")], check=True)


if __name__ == "__main__":
    unittest.main()
