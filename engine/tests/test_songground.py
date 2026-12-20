"""Texture detail stays in metres across recording lengths and planets."""
import io
from pathlib import Path
import sys
import unittest

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from track import groundmaterial, songmars, songscenery


class GroundTest(unittest.TestCase):
    def test_all_runoffs_and_banks_have_fine_grain_on_long_tracks(self):
        from track import songground
        details = set()
        # The Alpine pass has photo ground and shoulders of its own (songalpine.finish).
        for world in songmars.LANDSCAPES.keys() - {"alpine"}:
            with self.subTest(world=world):
                base = songscenery._light_material("rock", (.5, .4, .3), "planet.jpg", lit=True)
                span = np.array([2700., 7900.])
                terrain, runoff, images = songground.finish(world, base, *span)
                self.assertEqual(terrain.shader, groundmaterial.NM4)
                self.assertEqual(terrain.maps[0][2], "planet.jpg")
                self.assertTrue(all(name in dict(images) for _, _, name in terrain.maps[1:]))
                mult = next(p[2] for p in terrain.props if p[0] == "multR")
                self.assertAlmostEqual(span[0]/mult[0], span[1]/mult[1])
                pixels = Image.open(io.BytesIO(dict(images)[terrain.maps[2][2]])).width
                self.assertGreaterEqual(pixels*mult[0]/span[0], 24.)
                tile = dict(images)[runoff.maps[0][2]]
                details.add(tile)
                texture = np.asarray(Image.open(io.BytesIO(tile)), dtype=float)
                self.assertGreaterEqual(len(texture)/songground.RUNOFF_TILE, 128)
                self.assertGreater(abs(np.diff(texture[::5], axis=1)).mean(), 3.)
        self.assertEqual(len(details), 6)
