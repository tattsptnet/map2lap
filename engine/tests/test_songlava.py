"""Circuit volcanic basin, incandescent channels and embedded Blender scenery."""
import io
from pathlib import Path
import sys
import unittest

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))


class LavaTest(unittest.TestCase):
    def test_coarse_terrain_keeps_a_full_cell_clear_of_the_pit(self):
        from track import songlava
        x = np.arange(-900., 901., 30.)
        distance = np.hypot(x, x[:, None])
        y = np.zeros_like(distance)
        songlava._basin(x, x, y, distance, "pass")
        # A corner of a 30 m cell can be another 42 m from a wide pit wall.
        self.assertTrue((y[distance <= 40.+np.hypot(30., 30.)] == 0.).all())

    def test_hot_channels_stay_outside_the_runoff(self):
        from track import songlava
        x = np.arange(-990., 991., 10.)
        distance = abs(np.hypot(x, x[:, None])-390.)
        y = 8.*np.sin(x/50.)+x[:, None]*.05
        before = y.copy()
        materials, images, nodes = songlava.landscape(x, x, y, distance, "rift", 7)
        np.testing.assert_array_equal(y[distance <= 60.], before[distance <= 60.])
        self.assertTrue(np.isfinite(y).all())
        for m in materials:
            self.assertIn(m.maps[0][2], dict(images))
        pixels = np.asarray(Image.open(io.BytesIO(dict(images)[materials[0].maps[0][2]])))
        hot = pixels[:, :, 0] > 215
        axis = np.linspace(x[0], x[-1], len(hot))
        self.assertFalse(hot[abs(np.hypot(axis, axis[:, None])-390.) < 40.].any())
        self.assertGreater(hot.mean(), .005)
        self.assertTrue(any(n.name.startswith("nocol_lava_caldera") for n in nodes))
        self.assertTrue(any(n.name.startswith("nocol_lava_basalt") for n in nodes))
        # Cooling ridges need a dedicated sheet at driving distance. Avoid bare sectors on the ring.
        ridges = [n for n in nodes if n.name.startswith("nocol_lava_ridge")]
        self.assertTrue(ridges)
        self.assertEqual(materials[ridges[0].material-7].maps[0][2], "music_lava_ridge.jpg")
        p = np.concatenate([n.vertices["pos"] for n in ridges])
        self.assertLess(abs(np.hypot(p[:, 0], p[:, 2])-390.).min(), 70.)
        counts, _ = np.histogram(np.arctan2(p[:, 0], p[:, 2]), bins=24, range=(-np.pi, np.pi))
        self.assertTrue(np.all(counts > 0))
        # Bright streams spill light onto the rock at the foot of the ridge.
        sheet = np.asarray(Image.open(io.BytesIO(dict(images)["music_lava_ridge.jpg"])))
        verts = np.concatenate([n.vertices for n in ridges])
        u, v = verts["uv"].T
        self.assertTrue((u > 1.).any())
        red = sheet[(v*len(sheet)).astype(int), ((u % 1.)*sheet.shape[1]).astype(int), 0]
        streams = verts["pos"][(red > 220) & (v > .68) & (v < .90)]
        i, j = np.searchsorted(axis, streams[:, 0]), np.searchsorted(axis, streams[:, 2])
        self.assertGreater(np.mean(pixels[j, i, 0] > 100), .7)
        for n in nodes:
            self.assertTrue(n.name.startswith("nocol_lava_"))
            self.assertTrue(7 < n.material < 7+len(materials))
            self.assertLessEqual(len(n.vertices), 65535)
            self.assertLess(len(n.vertices), n.indices.size//3)
            p = n.vertices["pos"]
            self.assertTrue(np.all(abs(np.hypot(p[:, 0], p[:, 2])-390.) > 45.))
            if n.name.startswith("nocol_lava_caldera"):
                # The last visible row must meet the hillside without exposing a vertical cliff.
                edge = p[np.isclose(n.vertices["uv"][:, 1], .945)]
                i, j = np.searchsorted(x, edge[:, 0]), np.searchsorted(x, edge[:, 2])
                self.assertTrue(np.all(edge[:, 1] < y[j, i]+14.))
            # The open bottom ring of every module must be below even the lowest cell corner.
            foot = p[n.vertices["uv"][:, 1] > .99]
            self.assertGreater(len(foot), 0)
            i, j = np.searchsorted(x, foot[:, 0]), np.searchsorted(x, foot[:, 2])
            for dx, dz in ((0, 0), (0, -1), (-1, 0), (-1, -1)):
                self.assertTrue(np.all(foot[:, 1] < y[j+dz, i+dx]))


if __name__ == "__main__":
    unittest.main()
