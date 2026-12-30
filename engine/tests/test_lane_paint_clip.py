import sys,unittest
from pathlib import Path
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from lane_paint_clip import cut_paint

def line(a,b):return np.array([a,b],float)
class Test(unittest.TestCase):
    def test_short_dash_not_lost_to_far_blocker(self):
        p=line([0,0,1],[2,0,3]);q=line([0,10],[3,10]);r=cut_paint(p,[(q,1.)],.1);np.testing.assert_array_equal(r[0],p)
    def test_perpendicular_intersection_and_z(self):
        p=line([0,0,0],[10,0,10]);q=line([5,-2],[5,2]);r=cut_paint(p,[(q,1.)],.2);self.assertEqual(len(r),2);self.assertAlmostEqual(r[0][-1,0],3.89999);self.assertAlmostEqual(r[1][0,0],6.10001);self.assertAlmostEqual(r[0][-1,2],3.89999)
    def test_capsule_end_and_parallel(self):
        p=line([0,0,0],[10,0,0]);q=line([4,0],[6,0]);r=cut_paint(p,[(q,1.)]);self.assertEqual(len(r),2);self.assertAlmostEqual(r[0][-1,0],2.99999);self.assertAlmostEqual(r[1][0,0],7.00001)
    def test_no_false_bridge_across_obstacle(self):
        p=np.array([[0,0,2],[5,0,3],[10,0,4]],float);q=line([5,-1],[5,1]);r=cut_paint(p,[(q,1.)]);self.assertEqual(len(r),2);self.assertLess(r[0][-1,0],4);self.assertGreater(r[1][0,0],6)
    def test_tile_boundary_pieces_keep_paint(self):
        p=line([0,0,0],[10,0,10]);q=line([5,-1],[5,1]);old=cut_paint(p,[(q,1.)]);first=cut_paint(line([0,0,0],[2,0,2]),[(q,1.)]);second=cut_paint(line([2,0,2],[10,0,10]),[(q,1.)]);np.testing.assert_allclose(first[0][-1],second[0][0]);self.assertAlmostEqual(sum(np.linalg.norm(np.diff(x[:,:2],axis=0),axis=1).sum() for x in first+second),sum(np.linalg.norm(np.diff(x[:,:2],axis=0),axis=1).sum() for x in old))
    def test_union_and_fully_blocked(self):
        p=line([0,0,0],[10,0,0]);q=line([0,0],[10,0]);self.assertFalse(cut_paint(p,[(q,1.)]));r=cut_paint(p,[(line([4,-1],[4,1]),2.),(line([6,-1],[6,1]),2.)]);self.assertEqual(len(r),2);self.assertLess(r[0][-1,0],2);self.assertGreater(r[1][0,0],8)

if __name__=='__main__':unittest.main()
