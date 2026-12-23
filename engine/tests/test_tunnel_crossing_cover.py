import unittest
import numpy as np
from roads.tunnels import inferred_portal_trim, seed_crossing_cover, shallow_service_cover, SERVICE_LOW_H
import roadmesh


class TunnelCrossingCover(unittest.TestCase):
    def setUp(self):
        self.s = np.arange(0., 41., 4.)
        self.xy = np.c_[self.s, np.zeros(len(self.s))]
        self.kinds = np.zeros(len(self.s), int)
        self.cross = np.array([[20., -20.], [20., 20.]])

    def test_short_crossing_retains_cover_and_original_levels(self):
        cover = np.where(abs(self.s - 20.) <= 4., 5.4, 1.)
        result = seed_crossing_cover(self.xy, self.s, self.kinds, cover, [self.cross], [4.3])
        self.assertTrue((result[abs(self.s-20.) <= 6.3] == 1).all())
        self.assertEqual(result[0], 0)
        self.assertEqual(result[-1], 0)
        self.assertTrue((self.kinds == 0).all())
        self.assertEqual(cover[5], 5.4)

    def test_shallow_and_parallel_not_covered(self):
        np.testing.assert_array_equal(seed_crossing_cover(self.xy, self.s, self.kinds,
                                      np.full(len(self.s), 1.), [self.cross], [4.3]), self.kinds)
        np.testing.assert_array_equal(seed_crossing_cover(self.xy, self.s, self.kinds,
                                      np.full(len(self.s), 6.), [self.xy+[0., 1.]], [4.3]), self.kinds)

    def test_portal_crossing_not_promoted(self):
        np.testing.assert_array_equal(seed_crossing_cover(self.xy, self.s, self.kinds,
                                      np.full(len(self.s), 6.), [self.cross- [20., 0.]], [4.3]), self.kinds)

    def test_existing_full_tunnel_and_gallery_preserved(self):
        kinds = self.kinds.copy()
        kinds[4], kinds[5] = 2, 3
        result = seed_crossing_cover(self.xy, self.s, kinds, np.full(len(self.s), 6.), [self.cross], [4.3])
        self.assertEqual(result[4], 2)
        self.assertEqual(result[5], 3)

    def test_inferred_portal_keeps_structural_minimum_without_caps(self):
        caps, ups = inferred_portal_trim([2.83, 4.2])
        self.assertEqual(caps, (0., 0.))
        self.assertEqual(ups, [roadmesh.LOW_PORTAL_UP]*2)

    def test_service_fit_preserves_portal_heights_and_upper_road(self):
        s = np.arange(0., 41., 1.)
        xy = np.c_[s, np.zeros(len(s))]
        floor = np.zeros(len(s)); ground = np.full(len(s), 3.)
        kinds = np.zeros(len(s), int)
        fitted, covered = shallow_service_cover(xy,s,ground,floor,kinds,[self.cross],[4.3])
        self.assertTrue(covered[20])
        self.assertEqual(fitted[0], floor[0]); self.assertEqual(fitted[-1], floor[-1])
        self.assertGreaterEqual(ground[20]-fitted[20], SERVICE_LOW_H+.65-1e-8)
        self.assertLessEqual(np.max(abs(np.diff(fitted))), .22)
        np.testing.assert_array_equal(ground,np.full(len(s),3.))

    def test_service_fit_does_not_invent_deep_or_near_portal_crossing(self):
        floor = np.zeros(len(self.s)); ground = np.full(len(self.s),1.)
        fit, kinds = shallow_service_cover(self.xy,self.s,ground,floor,self.kinds,[self.cross],[4.3])
        np.testing.assert_array_equal(fit,floor); np.testing.assert_array_equal(kinds,self.kinds)
        fit, kinds = shallow_service_cover(self.xy,self.s,np.full(len(self.s),3.),floor,self.kinds,
                                           [self.cross-[20.,0.]],[4.3])
        np.testing.assert_array_equal(fit,floor); np.testing.assert_array_equal(kinds,self.kinds)


if __name__ == '__main__':
    unittest.main()
