"""Bangkok shop modules for the Highway street frontage."""
from pathlib import Path
import sys
import unittest

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT/"src"))
from app import modeldata


class ShopHouseTest(unittest.TestCase):
    def test_independent_curb_origins_and_shared_artwork(self):
        self._check_library("shophouses", {"noodles", "radio", "hotel", "pharmacy", "video"})

    def test_tenements_fit_their_frontages(self):
        self._check_library("tenements", {"laundry", "flats08", "garage", "flats12", "records"})

    def test_four_towers_share_one_atlas_and_ground_plane(self):
        self._check_library("towers", {"court", "exchange", "relay", "twins"})

    def _check_library(self, asset, names):
        model = modeldata.load((ROOT/"assets/music"/(asset+".glb")).read_bytes())
        nodes = model.document["nodes"]
        self.assertEqual({nodes[i.node]["name"] for i in model.instances}, names)
        self.assertEqual(len(model.instances), len(names))
        self.assertEqual(len(model.images), 1)
        for instance in model.instances:
            with self.subTest(shop=nodes[instance.node]["name"]):
                parts = [model.primitives[i] for i in instance.primitives]
                xyz = np.concatenate([p.positions for p in parts])
                lo, hi = xyz.min(axis=0), xyz.max(axis=0)
                # The shop extends away from the street into +Z, as in songcity.frontages.
                np.testing.assert_allclose([lo[0]+hi[0], lo[1], lo[2]], 0., atol=1e-4)
                self.assertLessEqual(len(xyz), 65535)
                self.assertGreater(hi[1], 36. if asset=="towers" else 9.)
                roles = {model.materials[p.material]["name"] for p in parts}
                self.assertTrue({"concrete", "windows", "neon"} <= roles)
