import unittest

import numpy as np

from acgrid import smooth_pavement
from buildings.sites import fit_road_frontage


class PavementSmoothing(unittest.TestCase):
    def test_linear_grade_and_crossfall_are_preserved(self):
        y, x = np.indices((15, 17))
        grade = 2. + .11*x - .07*y
        for cell, halo in ((1., 4), (2., 2)):
            result = smooth_pavement(grade, np.ones_like(grade, dtype=bool), cell)
            np.testing.assert_allclose(result, grade[halo:-halo, halo:-halo], atol=1e-12)

    def test_smoothed_ripple_is_bounded_and_identical_at_tile_border(self):
        z = np.zeros((15, 17))
        z[7, 8] = .21
        paved = np.ones_like(z, dtype=bool)
        west = smooth_pavement(z[:, :11], paved[:, :11], 2.)
        east = smooth_pavement(z[:, 6:], paved[:, 6:], 2.)
        np.testing.assert_array_equal(west[:, -1], east[:, 0])
        self.assertAlmostEqual(west[5, -1], .06)

    def test_uncertain_pavement_and_steep_steps_are_not_blended(self):
        z = np.zeros((11, 11))
        z[:, 6:] = 3.
        paved = np.ones_like(z, dtype=bool)
        paved[5, 5] = False
        result = smooth_pavement(z, paved, 2.)
        np.testing.assert_array_equal(result, z[2:-2, 2:-2])


class RoadFrontage(unittest.TestCase):
    def test_shallow_overlap_recesses_a_solid_front_wall(self):
        ring = np.array([[0., 2.5], [8., 2.5], [8., 9.], [0., 9.]])
        segments = np.array([[-5., 0., 15., 0.]])
        fitted = fit_road_frontage(ring, segments, np.array([3.5]))
        self.assertEqual(len(fitted), 4)
        self.assertAlmostEqual(fitted[:, 1].min(), 3.7)
        self.assertAlmostEqual(fitted[:, 1].max(), 9.)

    def test_road_crossing_and_distant_building_keep_their_footprint(self):
        ring = np.array([[0., -3.], [8., -3.], [8., 3.], [0., 3.]])
        segments = np.array([[-5., 0., 15., 0.]])
        self.assertIs(fit_road_frontage(ring, segments, np.array([3.5])), ring)
        distant = ring + [0., 12.]
        self.assertIs(fit_road_frontage(distant, segments, np.array([3.5])), distant)
