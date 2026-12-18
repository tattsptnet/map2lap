"""Desert geology, modular oil works and shared road clearances."""
from pathlib import Path
import shutil
import subprocess
import sys
import unittest

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from track import songstructures


class DesertTest(unittest.TestCase):
    @unittest.skipUnless(shutil.which("luajit"), "LuaJIT needed for CSP script")
    def test_pump_linkage_and_particles(self):
        subprocess.run(["luajit", "engine/tests/songdesert.lua"], cwd=Path(__file__).resolve().parents[2], check=True)

    def test_refineries_are_repeatable_and_distinct(self):
        from track import songdesert
        plans = [songdesert.works("wind", i, 12) for i in range(8)]
        self.assertEqual(len(set(plans)), 8)
        self.assertEqual(plans[0], songdesert.works("wind", 0, 12))
        self.assertNotEqual(plans[0], songdesert.works("dust", 0, 12))
        for plan in plans:
            self.assertEqual(len(plan), 12)
            self.assertGreaterEqual(len({roof for roof, left, right in plan}), 2)
            self.assertTrue(any("flare" in row for row in plan))
        self.assertNotEqual({r for row in plans[0] for r in row},
                            {r for row in plans[1] for r in row})

    def test_desert_sculpting_preserves_the_corridor(self):
        from track import songdesert
        x = z = np.arange(-600., 601., 10.)
        clearance = np.abs(x)+np.zeros((len(z), 1))
        y = np.broadcast_to(z[:, None]*.1, clearance.shape).copy()
        before = y.copy()
        salt = songdesert.sculpt(x, z, y, clearance, "test")
        np.testing.assert_array_equal(y[clearance <= 60], before[clearance <= 60])
        self.assertGreater(np.ptp(y-before), 35.)
        self.assertGreater(salt.max(), .9)
        self.assertLess(salt.min(), .1)

    def test_portal_crowns_change_with_the_works(self):
        from track import songdesert
        crowns = [songdesert.crown("oil", i) for i in range(3)]
        self.assertEqual(len(set(crowns)), 3)
        for tag in crowns:
            v, _ = songstructures._parts("wasteland")[tag]
            self.assertGreater(v["pos"][:, 1].min(), 7.5)

    def test_oil_works_and_pump_parts_are_in_the_shipped_model(self):
        parts = songstructures._parts("wasteland")
        for key in ("tank", "flare", "column", "truss", "pipes", "beam", "crank", "pump", "scree", "wreck", "butte", "ridgeback"):
            v, f = parts[key]
            self.assertTrue(np.isfinite(v["pos"]).all())
            self.assertGreater(len(f), 20)
        self.assertLess(sum(len(f) for v, f in parts.values()), 30000)

    def test_bank_setbacks_check_the_whole_foundation(self):
        from track import songdesert
        d = np.arange(0., 3000., 2.)
        free = np.full((len(d), 2), 42.)
        free[500:700] = 0.
        sites = list(songdesert.sites(d, free, "wind"))
        self.assertIn("pump", {s[1] for s in sites})
        self.assertIn("scree", {s[1] for s in sites})
        for i, role, sign, offset, rise, scale, sy, sz, yaw in sites:
            radius = songdesert.radius(role)*scale
            self.assertGreater(offset, radius)
            self.assertGreater(free[abs(d-d[i]) <= radius, int(sign>0)].min(), offset+radius)


if __name__ == "__main__":
    unittest.main()
