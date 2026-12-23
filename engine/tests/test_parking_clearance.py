"""Synthetic curb parking lane protection (no map downloads)."""
import sys
from pathlib import Path
import unittest

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT/'engine'), str(ROOT/'src')]
import parking
import roads
from scenery import cars, parkedcars


class ParkingClearance(unittest.TestCase):
    def test_only_adequate_two_way_parking_lanes(self):
        spec = roads.Spec(11., 'paved', True, 'residential', lanes=2)
        self.assertAlmostEqual(parking.curb_driving_half(spec), 3.2)
        for bad in (spec._replace(width=8.), spec._replace(lanes=4),
                    spec._replace(oneway=True), spec._replace(urban=False),
                    spec._replace(kmh=80), spec._replace(cls='motorway')):
            self.assertIsNone(parking.curb_driving_half(bad))

    def test_model_footprint_stays_in_reserved_strip(self):
        line = np.array([[0., 0., 0.], [50., 0., 0.]])
        for side in (-1, 1):
            self.assertTrue(parking.curb_footprint_clear(np.array([25., side*4.35, 0.]),
                            [1., 0.], line, side, 3.2, 11.))
            self.assertFalse(parking.curb_footprint_clear(np.array([25., side*3.8, 0.]),
                             [1., 0.], line, side, 3.2, 11.))
            self.assertFalse(parking.curb_footprint_clear(np.array([25., side*5., 0.]),
                             [1., 0.], line, side, 3.2, 11.))

    def test_model_bounds_fit_clearance_envelope(self):
        hl, hw = parking.CURB_MODEL_HALF_M
        for key in parkedcars.KEYS:
            box = np.abs(parkedcars.bounds(key)).max(axis=0)
            self.assertLessEqual(box[0], hw)
            self.assertLessEqual(box[2], hl)

    def test_sparse_curb_density_does_not_change_lots(self):
        spots = [[0., 0., 0., 0.], [0., 0., 0., 0., 1]]
        self.assertEqual(cars.fill_shares(spots), [.15, .7])
        ring = np.array([[-100., -100.], [100., -100.], [100., 100.], [-100., 100.]])
        np.testing.assert_allclose(cars.fill_shares(spots, [ring], ['retail']), [.25, .9])


if __name__ == '__main__':
    unittest.main()
