from pathlib import Path
import sys,unittest,json
from types import SimpleNamespace
import numpy as np
HERE=Path(__file__).parent;sys.path.insert(0,str(HERE))
from v84_sign_clearance import classify,face_mask

def square(x0=-2,x1=2,z0=-2,z1=2,y=1):
    p=np.array([[x0,y,z0],[x1,y,z0],[x1,y,z1],[x0,y,z1]])
    return p[[[0,1,2],[0,2,3]]]
class Tests(unittest.TestCase):
    def test_paved_sign(self):self.assertEqual(classify([0,.7,0],square()),('intrusion_candidate',9))
    def test_other_level(self):self.assertEqual(classify([0,-3,0],square()),('clear_at_probe',0))
    def test_roadside(self):self.assertEqual(classify([3,.7,0],square()),('clear_at_probe',0))
    def test_edge(self):self.assertEqual(classify([2,.7,0],square())[0],'review_edge')
    def test_missing(self):self.assertEqual(classify([0,.7,0],[])[0],'review_unavailable')
    def test_owners(self):
        listing=SimpleNamespace(kinds=['road sign','road sign','town sign'],sorts=['speeds','speeds','towns'],at=[[0,.7,0],[4,.7,0],[0,.7,0]])
        memo={};owners=np.array([0,2,1,0,-1]);np.testing.assert_equal(face_mask(owners,listing,square(),memo),[False,True,True,False,True]);self.assertEqual(set(memo),{0,1});np.testing.assert_equal(face_mask([0,1],listing,square(),memo),[False,True])
if __name__=='__main__':unittest.main()
