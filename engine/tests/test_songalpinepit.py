"""Alpine: the pass's own pit village, pit wall, grandstand and start and finish gates."""
from pathlib import Path
import sys
import tempfile
import unittest

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_songalpine import mountain_pass  # noqa: E402
from track import kn5, songpit  # noqa: E402

# The fixture's first straight runs along -z with its race edge at x = +6, so a point's metres right of the race edge
# are x - 6 and its station is -z. Its garages, around station 800 (songpit.APPROACH), all lie on that straight.
EDGE = 6.


def flat(nodes):
    """Every mesh node below nodes. Pure."""
    for node in nodes:
        if node.cls == 1:
            yield from flat(node.children)
        else:
            yield node


def positions(nodes):
    """All vertex positions of nodes, as one array. Pure."""
    return np.concatenate([n.vertices["pos"].astype(float) for n in flat(nodes)])


def photographic(test, materials, images):
    """Each textured material's maps are among the images; photo surfaces carry a normal map as well."""
    names = dict(images)
    for material in materials:
        maps = dict((slot, name) for slot, _, name in material.maps)
        test.assertIn(maps["txDiffuse"], names, material.name)
        if material.shader == "ksPerPixelNM":
            test.assertIn(maps["txNormal"], names, material.name)
    test.assertTrue(any(m.shader == "ksPerPixelNM" for m in materials))


class AlpinePitTest(unittest.TestCase):
    def test_garages_are_an_alpine_village_beside_the_pit_lane(self):
        from track import songalpinepit
        pit, sides = mountain_pass(200., -.10)
        mats, images, nodes = songalpinepit.fittings(pit, 5, line_material=1)
        photographic(self, mats, images)
        nodes = list(flat(nodes))
        # The timber houses face the pit lane from its far side, authored for a pit on the right: no mirror.
        houses = positions([n for n in nodes if n.name.startswith("nocol_alpine_pit_")])
        right = houses[:, 0]-EDGE
        # Even the eaves stay behind the painted line between the fast lane and the apron.
        self.assertGreater(right.min(), songpit.WORKING_LINES[1])
        self.assertLess(right.max(), 25.)
        first, last = (pit.points(x, 0., 0.)[2] for x in (-songpit.GARAGE_END, songpit.GARAGE_END))
        self.assertLess(houses[:, 2].min(), last+1.)
        self.assertGreater(houses[:, 2].max(), first-1.)
        # Higher than the space garages: a storey of boards above the bays and a pitched shingle roof.
        self.assertGreater(houses[:, 1].max()-houses[:, 1].min(), 9.)
        # The physical divider stays, hidden under the stone pit wall that is drawn over it.
        wall = [n for n in nodes if n.name.startswith("1WALL_")]
        self.assertEqual(len(wall), 1)
        self.assertFalse(wall[0].renderable)
        stones = positions([n for n in nodes if n.name.startswith("nocol_alpine_pitwall_")])
        self.assertTrue(np.all((stones[:, 0]-EDGE > 1.2) & (stones[:, 0]-EDGE < 2.3)))
        # The lanterns carry the box light material that CSP's box lighting lights.
        self.assertIn(songpit.BOX_LIGHT, [m.name for m in mats])
        # Nothing of the space pit.
        self.assertFalse(any(n.name.startswith(("nocol_music_garage", "nocol_music_pitwall")) for n in nodes))

    def test_start_gate_spans_the_road_and_carries_the_start_lights(self):
        from track import songalpinepit
        pit, sides = mountain_pass(200., -.10)
        with tempfile.TemporaryDirectory() as data:
            materials = [kn5.Material("song_road", "ksPerPixel", 0, 0, 0, [], [])]
            mats, images, nodes = songalpinepit.gates(pit, "Pass Song", Path(data), len(materials))
            self.assertTrue((Path(data)/"startinglights.ini").exists())
        photographic(self, mats, images)
        nodes = list(flat(nodes))
        lamps = [n for n in nodes if n.name.startswith("KS_START_LIGHT_")]
        self.assertEqual(sorted(n.name for n in lamps), [f"KS_START_LIGHT_{i}" for i in range(6)])
        # AC lights each lamp through its own material.
        self.assertEqual(len({n.material for n in lamps}), 6)
        lenses = positions(lamps)
        road = pit.deck.frame(pit.station(songalpinepit.START_AHEAD))[0]
        self.assertTrue(np.all(abs(lenses[:, 2]-road[2]) < 2.))
        # Clear of every car below them.
        self.assertTrue(np.all(lenses[:, 1]-road[1] > 3.4))
        start_gate = positions([n for n in nodes if n.name.startswith("nocol_alpine_gate_start")])
        # Its legs, below the span and the roofs.
        near = (abs(start_gate[:, 2]-road[2]) < 3.) & (start_gate[:, 1]-road[1] < 5.)
        # It rests on the left verge and, on the right, on the pit wall between the race and the pit lane.
        self.assertLess(start_gate[near, 0].min(), -EDGE-.5)
        self.assertLess(start_gate[near, 0].max()-EDGE, 2.6)
        self.assertGreater(start_gate[near, 0].max()-EDGE, 1.2)
        # An open stage also has a finish gate at its end.
        finish = positions([n for n in nodes if n.name.startswith("nocol_alpine_gate_finish")])
        end = pit.deck.frame(pit.deck.distance[-1]-songpit.RUNOUT)[0]
        self.assertLess(np.abs(finish[:, [0, 2]].mean(axis=0)-end[[0, 2]]).max(), 4.)

    def test_grandstand_stands_beyond_the_left_verge(self):
        from track import songalpinepit
        pit, (left, right) = mountain_pass(200., -.10)
        mats, images, nodes = songalpinepit.grandstand(pit, left, right, 3, "Pass Song")
        photographic(self, mats, images)
        stand = positions(nodes)
        self.assertLess(stand[:, 0].max(), left[0, 0])
        self.assertGreater(stand[:, 1].max()-stand[:, 1].min(), 8.)


if __name__ == "__main__":
    unittest.main()
