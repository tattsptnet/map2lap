import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
from types import SimpleNamespace
from tempfile import TemporaryDirectory
from contextlib import redirect_stdout
from io import StringIO

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'tools'))
from validate_track import surface_issues, validation_report, main
from road_obstacles import cap_ground_limits
import numpy as np


class SurfaceValidation(unittest.TestCase):
    def test_junction_markers_cannot_widen_known_ground_width(self):
        lo, hi = cap_ground_limits(
            np.array([-6., -1.5, -6., -6.]), np.array([4., 4., 4., 4.]),
            np.array([-3., -3., -3., np.nan]), np.array([3., 3., 3., np.nan]),
            np.array([True, True, False, True]))
        np.testing.assert_array_equal(lo, [-3., -1.5, -6., -6.])
        np.testing.assert_array_equal(hi, [3., 3., 4., 4.])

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


    def test_explicit_kn5_needs_no_ac_or_obj_tiles(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            anchor = root / 'out/tracks/sample/tiles/anchor.json'
            anchor.parent.mkdir(parents=True)
            anchor.write_text(json.dumps({'route': [[0, 0], [4, 2]]}), encoding='utf-8')
            model = root / 'model.kn5'
            model.touch()
            calls = []
            def measured(*args, **kwargs):
                calls.append((args, kwargs))
                return {'length_m': 4, '_surface_issues': []}
            fake = SimpleNamespace(HERE=str(root), measure=measured)
            args = ['validate_track', 'sample', '--build-root', temp, '--kn5', str(model)]
            with patch.dict(sys.modules, {'measure': fake}), patch.object(sys, 'argv', args), redirect_stdout(StringIO()) as out:
                self.assertEqual(main(), 0)
            self.assertEqual(calls[0][1]['kn5_path'], str(model.resolve()))
            self.assertEqual(calls[0][1]['route'].tolist(), [[0., -0.], [4., -2.]])
            self.assertEqual(json.loads(out.getvalue())['source'], 'kn5')

if __name__ == '__main__':
    unittest.main()
