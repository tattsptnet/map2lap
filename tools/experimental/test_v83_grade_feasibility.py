import sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).parent))
import numpy as np
from v83_grade_feasibility import solve

class TestGradeFeasibility(unittest.TestCase):
    def test_raise_with_long_ramps(self):
        r=solve([0,0,0],[(0,1,5),(1,2,5)],[(1,4)],[(0,0),(2,0)])
        self.assertTrue(r['feasible']);np.testing.assert_allclose(r['height'],[0,4,0])
    def test_short_ramp_rejected(self):
        r=solve([0,0,0],[(0,1,.75),(1,2,5)],[(1,4)],[(0,0),(2,0)])
        self.assertFalse(r['feasible']);self.assertAlmostEqual(r['maximum_deficit_m'],3.25)
    def test_connected_junction_propagated(self):
        r=solve([0,0,0,0,0],[(0,1,1),(1,2,0),(2,3,4),(2,4,4)],[(0,4)],[(3,0),(4,0)])
        self.assertTrue(r['feasible']);np.testing.assert_allclose(r['height'],[4,3,3,0,0])
    def test_branch_anchor_veto(self):
        r=solve([0,0,0,0,0],[(0,1,1),(1,2,0),(2,3,4),(2,4,1)],[(0,4)],[(3,0),(4,0)])
        self.assertFalse(r['feasible']);self.assertAlmostEqual(r['maximum_deficit_m'],2.)
        self.assertEqual(r['upper_origin'][0],4)
        self.assertEqual(r['lower_origin'][4],0)
    def test_raise_cap_witness(self):
        r=solve([0,0],[(0,1,2)],[(1,12)],max_raise_m=8)
        self.assertEqual(r['upper_origin'][1],1)
        self.assertEqual(r['lower_origin'][0],1)
    def test_lift_cap(self):
        self.assertFalse(solve([0,0],[(0,1,10)],[(0,9)],max_raise_m=8)['feasible'])
    def test_disconnected_lower_road_unchanged(self):
        r=solve([0,0,-1,-1],[(0,1,5),(2,3,.1)],[(0,4)],[(1,0)])
        self.assertTrue(r['feasible']);np.testing.assert_allclose(r['height'],[4,0,-1,-1])
    def test_existing_height_mismatch_is_not_silently_flattened(self):
        self.assertFalse(solve([0,1],[(0,1,0)],anchors=[(0,0),(1,1)])['feasible'])
    def test_duplicate_order_independence(self):
        e=[(0,1,2),(1,2,2),(0,2,3)];a=solve([0,0,0],e,[(0,4)]);b=solve([0,0,0],list(reversed(e)),[(0,4)])
        np.testing.assert_array_equal(a['height'],b['height'])
    def test_nonfinite_inputs(self):
        with self.assertRaises(ValueError):solve([0,float('nan')],[])

if __name__=='__main__':unittest.main()
