"""Second-row towers keep the same song, road and store footprints as the first row."""
from pathlib import Path
import sys
import unittest

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT/"src"))
from track import songcity, songfrontages, songpit, songscenery


class TowerTest(unittest.TestCase):
    def test_energy_changes_density_and_height_behind_existing_shops(self):
        z = np.arange(0., 5201., 2.)
        mid = np.column_stack((38*np.sin(z/167), 4*np.cos(z/90), -z))
        right = np.column_stack((10+4*np.sin(z/142), 1.8*np.cos(z/91), 0*z))
        pit = songpit.PitLane(np.stack((mid-right, mid, mid+right), axis=1), True)
        left, right = songscenery.field_edges(mid, right, pit.width(pit.deck.distance), None)
        analysis = dict(duration=100, window_dt=1., energy=[.03]*50+[.98]*50)
        shops = [dict(name="shop", width=5., depth=13.), dict(name="flat", width=14., depth=12., residential=True)]
        towers = [dict(name="high"+str(h), width=25., depth=19., tower=True, height=h) for h in (45,60,74,90)]
        def arrange(models):
            return songfrontages.streets(left, right, pit, models, 85, analysis)
        blocks = arrange(shops+towers)
        self.assertEqual(blocks, arrange(shops+towers))
        self.assertEqual(arrange(shops), [b for b in blocks if not b["variant"].startswith("high")])
        space = songcity.Footprints()
        for a,b,c,d in zip(left[:-1],right[:-1],right[1:],left[1:]):
            space.add(np.array([a,b,c,d])[:, [0,2]])
        heights = [[], []]
        for b in blocks:
            model = next(m for m in shops+towers if m["name"]==b["variant"])
            p = np.array(b["pos"])
            side = np.array(b["forward"])*model["width"]/2
            rear = np.array(b["outward"])*model["depth"]
            poly = np.array([p-side,p+side,p+side+rear,p-side+rear])[:, [0,2]]
            self.assertFalse(space.overlaps(poly))
            space.add(poly)
            if model.get("tower"):
                self.assertGreater(b["radius"], model["height"])
                self.assertGreater(min(np.linalg.norm(wall[:,[0,2]]-p[[0,2]],axis=1).min()
                                       for wall in (left,right)), 15.)
                heights[int(p[2] < -2600)].append(model["height"])
        self.assertGreater(len(heights[0]), 8)
        self.assertGreater(len(heights[1]), len(heights[0]))
        self.assertGreater(np.mean(heights[1]), np.mean(heights[0]))
