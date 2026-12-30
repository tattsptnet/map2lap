import sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).parent))
import numpy as np
from v83_smooth_lift import smooth

def graph(n=41):
    return {'base':[0.]*n,'edges':[(i,i+1,.12) for i in range(n-1)],'minimums':[(n//2,1.)],
            'anchors':[(0,0.),(n-1,0.)],'links':[],'sections':[{'part':'deck','start':0,'count':n,'xy':[[i,0] for i in range(n)]}]}

class TestSmooth(unittest.TestCase):
    def test_smooth_feasible(self):
        g=graph();r=smooth(g,curvature_floor=.03)
        self.assertEqual(r['status'],'constraints_pass',r)
        h=np.array(r['heights']);self.assertGreaterEqual(h[20],1-1e-5)
        self.assertLessEqual(np.max(abs(np.diff(h,2))),.0301)
        self.assertLessEqual(np.max(abs(np.diff(h))),.1201)
        self.assertAlmostEqual(h[0],0.,places=5);self.assertAlmostEqual(h[-1],0.,places=5)
    def test_infeasible_short_span(self):
        self.assertEqual(smooth(graph(5))['status'],'linear_constraints_infeasible')
    def test_reject_unconverged(self):
        r=smooth(graph(),curvature_floor=.001,max_iter=1)
        self.assertEqual(r['status'],'not_converged_reject');self.assertIsNone(r['heights'])
    def test_incompatible_fixed_connection(self):
        g=graph();g['base'][-1]=.1;g['anchors'][-1]=(40,.1);g['links']=[(0,40,0.)]
        self.assertEqual(smooth(g)['status'],'linear_constraints_infeasible')

if __name__=='__main__':unittest.main()
