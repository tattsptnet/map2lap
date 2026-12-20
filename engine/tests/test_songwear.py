"""Road paint and stardust on the Space deck."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from track import songwear as wear


class StardustTest(unittest.TestCase):
    def test_widths_and_edges(self):
        lanes = range(2, 6)
        spans = [wear.dust_lanes(lanes, (i + .5)/100) for i in range(100)]
        self.assertEqual([sum(len(s) == n for s in spans) for n in (1, 2, 4)], [60, 30, 10])
        self.assertEqual(set(spans), {range(2, 3), range(5, 6), range(2, 4), range(4, 6), lanes})
        for n in (1, 2):
            self.assertEqual(wear.dust_lanes(range(3, 3+n), .99), range(3, 3+n))

    def test_taper_keeps_only_continuous_lanes_and_charges_each_lane(self):
        distance = np.arange(1001.)
        lanes = ((distance >= 100).astype(int), np.full(len(distance), 3))
        quiet = distance < 300
        rng = Mock()
        rng.exponential.return_value = 2000.
        rng.random.side_effect = [.1, .99] * 2
        rng.uniform.side_effect = [60., 70., 80., 70.]
        rng.permutation.return_value = [0]
        args = distance, distance*0, lanes, quiet, (0., 1000.), rng
        patches = wear.plan(*args)
        self.assertEqual(len(patches), 1)
        alpha = wear._mask(0., 1000., 4, patches, 2)[:, :4, 3]
        np.testing.assert_array_equal(alpha[50], [255, 0, 0, 0])
        self.assertTrue(np.all((alpha[35, 1:] > 0) & (alpha[35, 1:] < 255)))
        self.assertEqual(wear.plan(*args), [])   # 80 m across three lanes exceeds 6%.


class KilometresTest(unittest.TestCase):
    def test_slow_has_priority_and_finish_stays_clear(self):
        slow = [wear.Patch("slow", i, 1997., 2003.) for i in range(3)]
        marks = wear.kilometres((0., 6010.), slow)
        self.assertEqual([m.km for m in marks], [2, 4])
        self.assertGreaterEqual(abs(marks[0].centre - 2000.), 20.)
        self.assertLessEqual(abs(marks[0].centre - 2000.), 50.)
        self.assertEqual(marks[1].centre, 4000.)
        self.assertEqual(wear.kilometres((0., 1900.), []), [])

    def test_the_alpine_pass_wears_lettering_but_no_enamel(self):
        d = np.arange(0., 4001., 2.)
        deck, uv = np.zeros((len(d), 3, 3)), np.zeros((len(d), 3, 2))
        deck[:, :, 0], deck[:, :, 2] = [-6., 0., 6.], -d[:, None]
        uv[:, :, 0], uv[:, :, 1] = [0., .5, 1.], d[:, None]/16
        patches = [wear.Patch(kind, 1, 100.*k, 100.*k+20.) for k, kind in enumerate(("worn", "swapped", "dust", "slow"), 1)]
        analysis = dict(duration=220., window_dt=1., energy=[.5]*220)
        with tempfile.TemporaryDirectory() as temp, patch.object(wear, "plan", return_value=patches):
            left = wear.write(Path(temp), deck, uv, 3, 4., d, analysis, "route", "100", enamel=False)
            with Image.open(Path(temp, "map2lap_roadwear.png")) as image:
                mask = np.array(image)
        self.assertEqual([p.kind for p in left], ["slow"])
        self.assertFalse(mask[..., 0].any() or mask[:, :-1, 1].any() or (mask[..., 3] < 255).any())
        self.assertTrue(mask[:, :-1, 2].any())

    def test_distance_paint_repeats_in_every_continuous_lane(self):
        d = np.arange(-200., 6501., 2.)
        deck = np.zeros((len(d), 3, 3))
        deck[:, :, 2] = -d[:, None]
        deck[:, :, 0] = [-4., 0., 4.]
        uv = np.zeros((len(d), 3, 2))
        uv[:, :, 1] = d[:, None]/16
        uv[:, :, 0] = [1/5, 2/5, 3/5]
        uv[d > 3000, :, 0] = [1/5, 2.5/5, 4/5]
        # A fourth lane opens halfway through the 6 KM lettering.
        uv[d >= 6000, :, 0] = [0., 2/5, 4/5]
        analysis = dict(duration=220., window_dt=1., energy=[.5]*220)
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)
            wear.write(path, deck, uv, 5, 4., d[d >= 0], analysis, "route", "100")
            info = json.loads((path/"map2lap_roadwear.json").read_text())
            with Image.open(path/"map2lap_roadwear.png") as image:
                mask = np.array(image)
            self.assertEqual(mask.shape[1], 6)
            # Keep the direction pair on its own seam, even where an outer lane ends.
            self.assertFalse(mask[:, -1, 0].any())
            for i, lanes in enumerate(([1, 2], [1, 2, 3], [1, 2, 3]), 1):
                row = int((2000*i - info["origin"])/info["row"])
                self.assertEqual(mask[row, -1, 1], i)
                for cells in mask[row-2:row+2, :-1, 2]:
                    self.assertEqual(np.flatnonzero(cells).tolist(), lanes)
                    self.assertTrue(np.all(cells[lanes] == cells[lanes[0]]))
                self.assertFalse(mask[row+10, :, 2].any())
            with Image.open(path/"map2lap_roadwear_paint.png") as image:
                tiles = np.array(image).reshape(info["columns"], 320, info["columns"], 1024)
            self.assertTrue(tiles[0, :, 0].any())  # SLOW
            self.assertTrue(tiles[0, :, 1].any())
            self.assertTrue(tiles[1, :, 0].any())
            self.assertFalse(np.array_equal(tiles[0, :, 1], tiles[1, :, 0]))
