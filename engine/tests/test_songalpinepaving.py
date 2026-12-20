"""Alpine: the pit lane's own paving, from the pit wall to the back walls of the boxes."""
import io
from pathlib import Path
import sys
import unittest

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_songalpine import mountain_pass  # noqa: E402
from track import songpit, songscenery  # noqa: E402


def lane(pit):
    """The pit asphalt's meshes as songscenery builds them. Pure."""
    distance = pit.deck.distance
    centre, right, _ = pit.deck.frame(distance)
    nodes = songscenery._shoulders(centre, right*pit.deck.rim[:, None], 0, False, pit.width(distance), 1, 0, planet=True)
    return [n for n in nodes if n.name.startswith("1PIT_music_lane")]


class AlpinePavingTest(unittest.TestCase):
    def test_paving_follows_the_boxes_and_the_entry_line(self):
        from track import songalpinepaving as paving
        pit, _ = mountain_pass(200., -.10)
        nodes = lane(pit)
        before = [n.vertices["pos"].copy() for n in nodes]
        paving.lay(nodes, pit)
        for node, pos in zip(nodes, before):
            # Only the picture changes: AC drives on this mesh.
            np.testing.assert_array_equal(node.vertices["pos"], pos)
        pos = np.concatenate([n.vertices["pos"] for n in nodes]).astype(float)
        uv = np.concatenate([n.vertices["uv"] for n in nodes]).astype(float)
        # The fixture's race edge is x = 6; its stations run along -z down a 10 % grade (test_songalpinepit).
        out, x = pos[:, 0]-6., -pos[:, 2]*np.hypot(1., .1)-songpit.APPROACH
        boxes = abs(x) <= songpit.GARAGE_END
        np.testing.assert_allclose(uv[boxes, 0], out[boxes]/paving.WIDTH, atol=2e-3)
        np.testing.assert_allclose(uv[boxes, 1]*-paving.LENGTH, x[boxes], atol=2e-2)
        # A whole number of boxes per repeat, so that the marks of each car end in its box.
        self.assertAlmostEqual(paving.LENGTH/songpit.BAY % 1., 0.)
        # At the mouths the paving bends with the painted line: what lies under it stays asphalt up to the line.
        mouth = (abs(x) > songpit.GARAGE_END+20.) & (out < .01)
        self.assertGreater(uv[mouth, 0].min()*paving.WIDTH, 1.)
        self.assertLess(uv[:, 0].max(), 1.+1e-3)

    def test_paving_is_asphalt_cobbles_and_concrete_with_relief(self):
        from track import songalpinepaving as paving
        material, images = paving.material("music_pit_asphalt")
        self.assertEqual((material.name, material.shader), ("music_pit_asphalt", "ksPerPixelNM"))
        self.assertEqual({name for _, _, name in material.maps}, {name for name, _ in images})
        colour, normal = (np.asarray(Image.open(io.BytesIO(data)).convert("RGB"), float) for data in paving.floor())
        self.assertEqual(colour.shape, normal.shape)
        per_metre = colour.shape[1]/paving.WIDTH

        def band(image, a, b):
            return image[:, int(a*per_metre):int(b*per_metre)]
        driven, cobbles, boxes = band(colour, 2.2, 9.2), band(colour, 10.4, 14.), band(colour, 15., 22.)
        # The boxes' concrete is brighter than the lane, the cobbles more lively than both.
        self.assertGreater(boxes.mean(), driven.mean()+15.)
        self.assertGreater(cobbles.std(), 1.3*max(driven.std(), boxes.std()))
        # Not plain: patches, tyre tracks and stains still show in 1 m averages.
        step = int(per_metre)
        for part, least in ((driven, 3.), (boxes, 3.)):
            grey = part.mean(axis=2)
            rows, columns = (n//step for n in grey.shape)
            blocks = grey[:rows*step, :columns*step].reshape(rows, step, columns, step).mean(axis=(1, 3))
            self.assertGreater(blocks.std(), least)
        self.assertGreater(band(normal, 10.4, 14.)[..., :2].std(), 8.)
        # The end of the picture continues its start.
        for image in (colour, normal):
            seam = abs(image[0]-image[-1]).mean()
            self.assertLess(seam, 1.6*abs(np.diff(image[:40], axis=0)).mean()+1.)


if __name__ == "__main__":
    unittest.main()
