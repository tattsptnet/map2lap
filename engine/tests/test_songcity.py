"""Reproducible, collision-free frontages for music stages and circuits."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2]/"src"))
from track import kn5, songcity, songpit


class SongCityTest(unittest.TestCase):
    def straight_road(self):
        z = np.arange(0., songpit.APPROACH+801., 2)
        mid = np.column_stack((0*z, .012*z, -z))
        right = np.array([6., 0., 0.])
        pit = songpit.PitLane(np.stack((mid-right, mid, mid+right), axis=1), False)
        left, right = mid-[20., 0., 0.], mid+[20., 0., 0.]
        return left, right, pit

    def test_city_export_uses_the_bundled_models_and_song_timing(self):
        analysis = dict(duration=75, window_dt=1., energy=[.3]*25+[.96]*25+[.35]*25)
        with tempfile.TemporaryDirectory() as temp:
            ext = Path(temp)
            songcity.write(ext, *self.straight_road(), analysis, "Night")
            city = json.loads((ext/"map2lap_neoncity.json").read_bytes())
            templates = {n.name for n in kn5.read(ext/"map2lap_neoncity.kn5")["root"].children}
            self.assertTrue(city["blocks"])
            self.assertEqual(city["music"]["duration"], 75)
            self.assertTrue(all(b["variant"] in templates for b in city["blocks"]))

    def test_pit_clearance_seed_and_perimeter(self):
        left, right, pit = self.straight_road()
        variants = [dict(name="shop", width=13., depth=8.), dict(name="tower", width=17., depth=10.)]
        args = (left, right, pit, variants)
        blocks = songcity.frontages(*args, seed=7)
        self.assertEqual(blocks, songcity.frontages(*args, seed=7))
        self.assertNotEqual(blocks, songcity.frontages(*args, seed=8))
        self.assertGreater(len(blocks), 30)
        for block in blocks:
            x, _, z = block["pos"]
            self.assertGreater(abs(x), 20.)
            self.assertLess(abs(x), 21.)
            self.assertGreater(x*block["outward"][0], 0.)
            if x > 0:
                self.assertGreater(abs(-z-songpit.APPROACH), songpit.ACCESS_END)
        self.assertEqual({b["variant"] for b in blocks}, {"shop", "tower"})

    def test_rectangle_cannot_span_another_road_or_building(self):
        space = songcity.Footprints()
        street = np.array([[0., -30.], [2., -30.], [2., 30.], [0., 30.]])
        space.add(street)
        crossing = np.array([[-10., 4.], [10., 4.], [10., 6.], [-10., 6.]])
        self.assertTrue(space.overlaps(crossing))
        self.assertFalse(space.overlaps(crossing + [15., 0.]))
