import sys, unittest, copy
from pathlib import Path
sys.path.insert(0,str(Path(__file__).parent))
from v83_runtime_bridge_solver import normalize, solve_bridge_graph


def graph():
    return {'base':[10.04,10.04,10.04,10.,10.,10.,10.],
            'sections':[{'part':'deck:x','start':0,'count':3,'xy':[[0,0],[10,0],[20,0]]},
                        {'part':'a','start':3,'count':2,'xy':[[0,0],[-10,0]]},
                        {'part':'b','start':5,'count':2,'xy':[[20,0],[30,0]]}],
            'edges':[[0,1,.6],[1,2,.6],[3,4,.8],[5,6,.8]],
            'links':[[0,3,0.],[2,5,0.]],'minimums':[[1,10.04]],'anchors':[[4,10.],[6,10.]]}


class TestRuntimeBridgeSolver(unittest.TestCase):
    def test_normalization_and_source_preserved(self):
        g=graph(); old=copy.deepcopy(g);g['anchors'].append([0,10.04]);old=copy.deepcopy(g)
        n=normalize(g,.04)
        self.assertEqual(g,old)
        for i,j,_ in g['links']: self.assertAlmostEqual(n['base'][i],n['base'][j])
        self.assertAlmostEqual(n['minimums'][0][1],10.)
        self.assertAlmostEqual(n['anchors'][-1][1],10.)
        self.assertEqual(n['anchors'][:2],g['anchors'][:2])
    def test_no_double_normalization(self):
        with self.assertRaises(ValueError): normalize(normalize(graph(),.04),.04)
    def test_bad_partition(self):
        g=graph();g['sections'][-1]['start']=4
        with self.assertRaises(ValueError):normalize(g,.04)
    def test_invalid_link(self):
        g=graph();g['links'][0][0]=1
        with self.assertRaises(ValueError):normalize(g,.04)
    def test_clear_deck_unchanged(self):
        self.assertEqual(solve_bridge_graph(graph())['status'],'not_needed')
    def test_infeasible_rejected(self):
        g=graph();g['minimums'][0][1]=20.
        self.assertEqual(solve_bridge_graph(g)['status'],'reject_graph')


if __name__=='__main__':unittest.main()
