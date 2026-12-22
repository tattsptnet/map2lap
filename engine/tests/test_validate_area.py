import sys
from pathlib import Path
import unittest

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'tools'))
from validate_area import (bridge_separation, longitudinal_steps, matching_height, network_samples, reconcile_portals, road_kind,
                           sample_status, sample_tile, scan_objects, steep_faces)


def triangle(rise, height=0.):
    # Upward XZ winding, one metre along X and Z.
    return np.array([[0., height, 0.], [0., height, 1.], [1., height + rise, 0.]])


class AreaValidation(unittest.TestCase):
    def test_detect_abrupt_grade_not_hills(self):
        idx, grades = steep_faces([triangle(.12), triangle(1.47), triangle(.02)])
        self.assertEqual(idx.tolist(), [1])
        self.assertAlmostEqual(grades[0], 1.47)

    def test_degenerate_and_downward_not_driving_faces(self):
        a = triangle(1.)
        idx, _ = steep_faces([a[::-1], a[[0, 0, 1]], a])
        self.assertEqual(idx.tolist(), [2])

    def test_nearly_vertical_wall_not_a_driving_ramp(self):
        a = triangle(2.)
        a[:, 0] *= .001
        idx, _ = steep_faces([a, triangle(1.)])
        self.assertEqual(idx.tolist(), [1])

    def test_levels_never_compared(self):
        faces = [[0, 1, 2]]
        objects = [('1ROAD_ground_0_0', triangle(.1), faces),
                   ('1ROAD_deck_a', triangle(.1, 5.), faces)]
        result = scan_objects(objects)
        self.assertEqual(result['status'], 'no_findings')
        self.assertFalse(result['checks']['missing_surface'])
        self.assertEqual(set(result['coverage']), {'ground', 'deck'})

    def test_reports_position_and_coverage(self):
        result = scan_objects([('1ROAD_ground_0_0', triangle(1.2), [[0, 1, 2]]),
                               ('1GRASS_ground_0_0', triangle(2.), [[0, 1, 2]])])
        self.assertEqual(result['status'], 'review')
        self.assertEqual(len(result['findings']), 1)
        self.assertAlmostEqual(result['findings'][0]['max_grade'], 1.2)
        self.assertEqual(result['coverage']['ground']['triangles'], 1)

    def test_no_geometry_not_passed(self):
        self.assertEqual(scan_objects([])['status'], 'no_coverage')
        self.assertIsNone(road_kind('nocol_road_asphalt'))

    def test_network_samples_owned_once_and_correct_level(self):
        feature = {'id': 'r', 'spec': {'kind': 'paved', 'width': 8.},
                   'geometry': [[[250., -10.], [262., -10.]]],
                   'level_ranges': [[.4, .6, 'bridge']]}
        a = network_samples(feature, (0, 0))
        b = network_samples(feature, (1, 0))
        self.assertEqual(len(a)+len(b), 13*3)
        self.assertFalse(set((r[0],r[2],r[3]) for r in a) & set((r[0],r[2],r[3]) for r in b))
        self.assertTrue(any(r[1] == 'bridge' for r in a+b))

    def test_ground_below_bridge_not_proof_of_bridge(self):
        self.assertEqual(sample_status(['1ROAD_ground_0_0'], 'bridge'), 'expected_level_missing')
        self.assertEqual(sample_status([], 'ground'), 'missing_surface')
        self.assertEqual(sample_status(['1ROAD_ground_0_0'], 'tunnel'), 'unknown_level')
        self.assertEqual(sample_status(['1ROAD_ground_0_0', '1ROAD_deck_a'], 'ground'), 'present')

    def test_entirely_elevated_feature_missing_width_uses_centre_only(self):
        feature = {'id':'bridge','geometry':[[[10.,-10.],[20.,-10.]]],
                   'tags':{'class':'secondary','subtype':'road'},'level_ranges':[[0.,1.,'bridge']]}
        rows = network_samples(feature,(0,0))
        self.assertEqual(len(rows),11)
        self.assertTrue(all(r[1]=='bridge' and r[2]==1 for r in rows))
        feature['tags']['class']='footway'
        self.assertFalse(network_samples(feature,(0,0)))

    def test_map_boundary_tile_ownership(self):
        self.assertEqual(sample_tile(256, -256), (1, 1))
        self.assertEqual(sample_tile(-.1, .1), (-1, -1))

    def test_select_known_level_without_merging_stacked_roads(self):
        names = ['1ROAD_ground_0_0', '1ROAD_deck_a']
        self.assertAlmostEqual(matching_height([2., 7.], names, 'ground'), 2.)
        self.assertAlmostEqual(matching_height([2., 7.], names, 'bridge'), 7.)
        self.assertIsNone(matching_height([2., 7.], [names[0], names[0]], 'ground'))

    def test_network_step_at_tile_seam_and_not_at_level_transition(self):
        samples = {0.: (0., 'ground', 255., 0., 2.),
                   1.: (1., 'ground', 256., 0., 3.2),
                   2.: (2., 'bridge', 257., 0., 8.),
                   3.: (3., 'bridge', 258., 0., None),
                   4.: (4., 'bridge', 259., 0., 4.)}
        compared, found = longitudinal_steps({('road', 'line', 1): samples})
        self.assertEqual(compared, 2)
        self.assertEqual(len(found), 2)
        self.assertEqual(found[0]['rise_m'], 1.2)
        self.assertEqual(found[1]['kind'], 'level_transition_step')

    def test_portal_mesh_starts_one_sample_early(self):
        key = ('road', 'line', 1)
        profiles = {key: {0.: (0., 'ground', 0., 0., 3.5),
                          1.: (1., 'ground', 1., 0., 2.7),
                          2.: (2., 'bridge', 2., 0., 3.55)}}
        changes = reconcile_portals(profiles, {(key, 1.): {'bridge': 3.52}})
        self.assertEqual(len(changes), 1)
        self.assertEqual(changes[0]['mapped_height_m'], 2.7)
        self.assertFalse(longitudinal_steps(profiles)[1])

    def test_no_reassignment_without_continuity_or_transition(self):
        key = ('road', 'line', 1)
        samples = {0.: (0., 'ground', 0., 0., 3.5),
                   1.: (1., 'ground', 1., 0., 2.7),
                   2.: (2., 'ground', 2., 0., 3.55)}
        profiles = {key: samples}
        self.assertFalse(reconcile_portals(profiles, {(key, 1.): {'bridge': 3.52}}))
        samples[2.] = (2., 'bridge', 2., 0., 5.)
        self.assertFalse(reconcile_portals(profiles, {(key, 1.): {'bridge': 3.52}}))
        self.assertTrue(longitudinal_steps(profiles)[1])

    def test_low_deck_separation_is_upper_bound_not_certification(self):
        key = ('road', 'line', 1)
        profiles = {key: {0.: (0., 'ground', 0., 0., 2.),
                          1.: (1., 'ground', 1., 0., 2.),
                          2.: (2., 'bridge', 2., 0., 5.)}}
        alternatives = {(key, 0.): {'bridge': 2.7}, (key, 1.): {'bridge': 8.},
                        (key, 2.): {'bridge': 5.2}}
        result = bridge_separation(profiles, alternatives)
        self.assertEqual(result['checked_overlapping_samples'], 2)
        self.assertEqual(result['findings'][0]['min_top_separation_m'], .7)
        self.assertEqual(result['status'], 'review')
        self.assertFalse(result['actual_underside_measured'])


if __name__ == '__main__':
    unittest.main()
