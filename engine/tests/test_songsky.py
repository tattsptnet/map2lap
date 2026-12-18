"""The planets on a Space stage's night sky: which, where and how they are lit."""
import json
import os
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "src"))

from track import songsky  # noqa: E402

NAMES = [f"song_{i}" for i in range(200)]


class SongSkyTest(unittest.TestCase):
    def test_six_to_eight_distinct_worlds_without_a_fixed_kind(self):
        counts = set()
        for name in NAMES:
            kinds = [p["kind"] for p in songsky.planets(name)]
            self.assertEqual(len(set(kinds)), len(kinds), name)
            counts.add(len(kinds))
        self.assertEqual(counts, {6, 7, 8})
        seen = {p["kind"] for name in NAMES for p in songsky.planets(name)}
        self.assertNotIn("magma", seen)
        self.assertFalse(any("magma" in name for name in songsky.TEXTURES))
        self.assertGreaterEqual(len(seen), 9)
        for kind in seen:
            self.assertTrue(any(kind not in {p["kind"] for p in songsky.planets(n)} for n in NAMES))
            self.assertIn(f"map2lap_planet_{kind}.png", songsky.TEXTURES)

    def test_the_same_planets_every_time_and_other_ones_on_another_stage(self):
        self.assertEqual(songsky.planet_json(NAMES[0]), songsky.planet_json(NAMES[0]))
        self.assertNotEqual(songsky.planet_json(NAMES[0]), songsky.planet_json(NAMES[1]))
        data = json.loads(songsky.planet_json(NAMES[0]))
        self.assertEqual([p["kind"] for p in data["planets"]], [p["kind"] for p in songsky.planets(NAMES[0])])

    def test_seed_controls_continuous_size_and_animation_across_processes(self):
        # No missing sizes between ordinary and very large worlds.
        radii = [np.degrees(songsky.extent(songsky.planets(n)[0])) for n in NAMES]
        self.assertTrue(any(7 < r < 8 for r in radii))
        output = subprocess.check_output(
            [sys.executable, "-c", "from track import songsky; print(songsky.planet_json('demo').decode())"],
            cwd=Path(songsky.__file__).parents[1])
        self.assertEqual(output.strip(), songsky.planet_json("demo"))

    def test_planets_stand_apart_around_the_whole_sphere_with_their_rings(self):
        for name in NAMES:
            planets = songsky.planets(name)
            angles = [(np.degrees(np.arcsin(p["centre"][1])), np.degrees(songsky.extent(p))) for p in planets]
            self.assertGreaterEqual(sum(4 <= e-r and e+r <= 28 for e, r in angles), 2, name)
            self.assertTrue(any(-28 <= e-r and e+r <= -4 for e, r in angles), name)
            self.assertTrue(any(e < -28 and r >= 4 for e, r in angles), name)
            self.assertTrue(any(e > 28 for e, r in angles), name)
            for p in planets:
                centre = np.array(p["centre"])
                self.assertAlmostEqual(np.linalg.norm(centre), 1, places=4)
            for i, a in enumerate(planets):
                for b in planets[i+1:]:
                    apart = np.arccos(np.clip(np.dot(a["centre"], b["centre"]), -1, 1))
                    self.assertGreater(apart, songsky.extent(a) + songsky.extent(b) + np.radians(4.9), name)

    def test_each_planet_turns_once_in_one_to_three_minutes(self):
        for name in NAMES:
            for p in songsky.planets(name):
                self.assertTrue(60 <= p["period"] <= 180, (name, p))

    def test_every_kind_can_be_a_small_companion_or_the_largest_world(self):
        sizes = {}
        for name in NAMES:
            for p in songsky.planets(name):
                sizes.setdefault(p["kind"], []).append(np.degrees(songsky.extent(p)))
        for kind, radii in sizes.items():
            self.assertLess(min(radii), 3, kind)
            self.assertGreater(max(radii), 5, kind)
        self.assertGreater(max(map(max, sizes.values())), 8)

    def test_moon_and_clouds_have_detail_at_driving_distance(self):
        from PIL import Image
        for texture in ("map2lap_moon.png", "map2lap_clouds.png"):
            self.assertIn(texture, songsky.TEXTURES)
            with Image.open(Path(songsky.__file__).parent / texture) as image:
                self.assertGreater(np.asarray(image.convert("L").resize((32, 32))).std(), 12)

    @unittest.skipUnless(shutil.which("luajit"), "Requires LuaJIT for CSP drawing")
    def test_draw_inside_shallow_box_and_animate(self):
        script = Path(songsky.__file__).with_name("map2lap_moon.lua")
        for theme in ("route", "lava", "desert", "highway", "jungle", "ice", "alien", "moon", "monolith", "live", "flattened", "steady"):
            with self.subTest(theme=theme):
                result = subprocess.run(["luajit", str(Path(__file__).with_name("songsky_draw.lua")),
                                         str(script), theme], capture_output=True, text=True)
                self.assertEqual(result.returncode, 0, result.stderr)

    def test_light_falls_mostly_from_the_viewer_side_so_most_of_each_disc_is_lit(self):
        for name in NAMES:
            for p in songsky.planets(name):
                centre, light, pole = (np.array(p[k]) for k in ("centre", "light", "pole"))
                self.assertAlmostEqual(np.linalg.norm(light), 1, places=4)
                self.assertAlmostEqual(np.linalg.norm(pole), 1, places=4)
                # The angle between the light and the viewer: under about 60 degrees most of the disc is lit.
                self.assertGreater(np.dot(light, -centre), .45)
                if p["kind"] == "saturn":
                    # The rings open between 12 and 30 degrees toward the viewer: never edge-on, never flat.
                    opening = np.degrees(np.arcsin(abs(np.dot(pole, centre))))
                    self.assertTrue(12 <= opening <= 30, (name, opening))

    def test_models_are_a_unit_sphere_and_saturns_rings_in_its_equator_plane(self):
        import tempfile
        from track import kn5
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp, songsky.MODELS)
            path.write_bytes(songsky.model_bytes())
            meshes = {n.name: n for n in kn5.walk_meshes(kn5.read(path)["root"])}
        body, rings = meshes[songsky.BODY].vertices["pos"], meshes[songsky.RINGS].vertices["pos"]
        np.testing.assert_allclose(np.linalg.norm(body, axis=1), 1, atol=1e-5)
        self.assertTrue(np.all(body.max(axis=0) > .99) and np.all(body.min(axis=0) < -.99))
        np.testing.assert_allclose(rings[:, 1], 0, atol=1e-6)
        radii = np.linalg.norm(rings[:, [0, 2]], axis=1)
        self.assertAlmostEqual(radii.min(), 1.24, places=4)
        self.assertAlmostEqual(radii.max(), songsky.RING_OUTER, places=4)
        self.assertEqual(songsky.model_bytes(), songsky.model_bytes())


if __name__ == "__main__":
    unittest.main()
