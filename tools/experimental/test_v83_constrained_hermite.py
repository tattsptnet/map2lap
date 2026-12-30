import sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).parent))
import numpy as np
from v83_constrained_hermite import basis,fit,project_slabs

class TestConstrainedHermite(unittest.TestCase):
    def test_linear_basis(self):
        k=np.array([0.,3.,7.]);x=np.linspace(0,7,30);c=np.r_[2+k*.1,np.full(3,.1*np.mean(np.diff(k)))];np.testing.assert_allclose(basis(k,x)@c,2+.1*x,atol=1e-12);np.testing.assert_allclose(basis(k,x,1)@c,.1,atol=1e-12);np.testing.assert_allclose(basis(k,x,2)@c,0.,atol=1e-12)
    def test_slab(self):
        a=np.array([[1.,0.],[0.,1.],[1.,1.]]);x,_,r=project_slabs(a,[0,0,1],[1,1,1],[0.,0.]);self.assertLess(r,1e-7);self.assertAlmostEqual(x.sum(),1.)
    def test_flat(self):
        s=np.arange(21.);z=np.zeros_like(s);r=fit(np.array([0.,10.,20.]),s,z,z,[0,0],[(0,.02),(0,.02)],[],grade_cap=.08,curve_cap=.02,local_edges=[(i,i+1,.08) for i in range(20)]);self.assertEqual(r['status'],'pass')
    def test_impossible(self):
        s=np.arange(5.);z=np.zeros_like(s);r=fit(np.array([0.,2.,4.]),s,z,z,[0,0],[(0,.02),(0,.02)],[(2.,2.)],grade_cap=.08,curve_cap=.02,local_edges=[],max_iter=100);self.assertEqual(r['status'],'reject')

if __name__=='__main__':unittest.main()
