"""Overhead walkways and hanging vines on unobstructed rainforest straights."""
from pathlib import Path
import sys
import unittest

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from track import songpit, songscenery, songstructures


def _road(length):
    """Banked, sloping straight with three to five lanes. Pure."""
    d = np.arange(0., length+1., 2.)
    mid = np.column_stack((0*d, .04*d, -d))
    right = np.column_stack((d*0+.995, d*0+.1, d*0))
    edge = right * np.linspace(7.5, 12.5, len(d))[:, None]
    pit = songpit.PitLane(np.stack((mid-edge, mid, mid+edge), axis=1), True)
    return pit, *songscenery.field_edges(mid, edge, pit.width(pit.deck.distance))


class CanopyTest(unittest.TestCase):
    def test_suspended_walkway_and_lianas_leave_six_metres_above_the_whole_field(self):
        from track import songcanopy
        pit, left, right = _road(4400.)
        mats, images, nodes = songcanopy.crossings(pit, left, right, "canopy", 12)
        self.assertTrue(images and mats[0].alpha_tested)
        self.assertEqual({n.name.split("_")[2] for n in nodes}, {"tree", "bridge", "vine"})
        st, spans = songstructures.tunnel_layout(pit.deck, True, pit)
        for node in nodes:
            self.assertTrue(node.name.startswith("nocol_canopy_"))
            self.assertLessEqual(len(node.vertices), 65535)
            self.assertTrue(12 <= node.material < 12+len(mats))
            x, y, z = node.vertices["pos"].T
            d = np.interp(-z, -left[:, 2], pit.deck.distance)
            self.assertTrue((abs(pit.offset(d)) > pit.access_end).all())
            for a, b in spans:
                self.assertFalse(((st[a]-18. < d) & (d < st[b]+18.)).any())
            wall = np.interp(d, pit.deck.distance, right[:, 0])
            self.assertFalse(((np.abs(x) < wall+1.) & (y+.04*z-.101*x < 6.)).any())
        self.assertLess(sum(n.indices.size//3 for n in nodes), 180000)

    def test_no_room_in_the_start_grid(self):
        from track import songcanopy
        self.assertEqual(songcanopy.crossings(*_road(300.), "short", 0), ([], [], []))
