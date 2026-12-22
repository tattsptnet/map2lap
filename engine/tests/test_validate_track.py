import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'tools'))
from validate_track import surface_issues, validation_report


class SurfaceValidation(unittest.TestCase):
    def test_flat_and_grade(self):
        issues = surface_issues([0, 1, 2], [0, .2, .4], [[0, .2, .4]], [[True]*3], [True]*3)
        self.assertEqual(issues, [])

    def test_missing_centre_is_not_a_zero_step(self):
        issues = surface_issues([10, 11, 12, 13], [0, float('nan'), float('nan'), 0],
                                [[0, float('nan'), float('nan'), 0]], [[True]*4], [True]*4)
        self.assertEqual(issues, [{'kind': 'missing_centre', 'from_m': 11., 'to_m': 12.}])

    def test_lane_hole_only_inside_known_width(self):
        nan = float('nan')
        issues = surface_issues([0, 1, 2, 3], [0]*4, [[nan, nan, nan, 0]],
                                [[False, True, True, True]], [True, False, True, True])
        self.assertEqual(issues, [{'kind': 'missing_lane', 'from_m': 2., 'to_m': 2.}])

    def test_sudden_drop_and_recovery(self):
        issues = surface_issues([0, 1, 2], [3, 0, 3], [[3, 0, 3]], [[True]*3], [True]*3)
        self.assertEqual([(i['kind'], i['from_m'], i['to_m']) for i in issues],
                         [('centre_step', 0., 2.)])
        self.assertEqual(issues[0]['max_step_m'], 3.)

    def test_lane_step_not_hidden_by_flat_centre(self):
        issues = surface_issues([0, 1, 2], [0]*3, [[0, -2, 0]], [[True]*3], [True]*3)
        self.assertEqual(issues[0]['kind'], 'lane_step')
        self.assertEqual(issues[0]['max_step_m'], 2.)

    def test_report_flags_incomplete_coverage_and_serializes(self):
        result = validation_report('test', {'length_m': 3, 'clearance_missing_m': 2.,
                                    '_surface_issues': [], '_obstructions': [], '_trans': [], '_lane_roughness': [(2., 4.5)]})
        self.assertEqual(result['status'], 'review')
        self.assertEqual(result['track'], 'test')
        self.assertEqual(result['findings']['lane_roughness'], [[2., 4.5]])
        json.dumps(result, allow_nan=False)


if __name__ == '__main__':
    unittest.main()

