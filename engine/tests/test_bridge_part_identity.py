import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from roads import BridgeProfiles, TunnelProfiles
from roads.chains import ChainView

class BridgePartIdentityTest(unittest.TestCase):
    def test_missing_earlier_span_does_not_change_common_bridge_key(self):
        common=np.array([[1., 40.], [1.01, 40.]])
        other=np.array([[.9, 40.], [.91, 40.]])
        self.assertEqual(BridgeProfiles.part_key('way', 1, common), BridgeProfiles.part_key('way', 0, common))
        self.assertNotEqual(BridgeProfiles.part_key('way', 0, other), BridgeProfiles.part_key('way', 0, common))
        self.assertEqual(TunnelProfiles.part_key('way', 1, common), ('way', 1))

    def test_adjacent_cells_queue_same_bridge_once(self):
        common=np.array([[1., 40.], [1.01, 40.]])
        earlier=np.array([[.9, 40.], [.91, 40.]])
        class Features:
            ids=['way']
            def __init__(self, rings): self.rings=rings
            def __len__(self): return 1
        class Profiles(BridgeProfiles):
            specs_of=staticmethod(lambda feats: [object()])
            parts_of=staticmethod(lambda feats, i: feats.rings)
        st=SimpleNamespace(region=(0, 0))
        cs=SimpleNamespace(cls=Profiles,elev=None,store_at=lambda *args: st)
        view=ChainView(cs, None)
        with patch('roads.chains.mapgeom.enu_xy', side_effect=lambda f, frame, r: (r[:,0]*1000,r[:,1]*1000)):
            todo=view._todo([Features([earlier, common]), Features([common])], (980,39980,1030,40020))
        # The earlier bridge is entirely outside this box; its absence from cell two must not change the key.
        self.assertEqual(len(todo[(0,0)][1]),1)

    def test_todo_selects_requested_geometry_not_old_list_index(self):
        common=np.array([[1.,40.],[1.01,40.]])
        earlier=np.array([[.9,40.],[.91,40.]])
        class Profiles(BridgeProfiles):
            parts_of=staticmethod(lambda feats,i: feats.rings)
        p=Profiles(None,None,None)
        feats=SimpleNamespace(ids=['way'],rings=[earlier, common])
        key=p.part_key('way',0,common)
        solved=(object(),np.array([[0.,0.],[1.,0.]]),np.array([3.,3.]),1.)
        with patch.object(p,'_chain_of',return_value=solved) as solve:
            self.assertEqual(len(p.parts_todo([(key,feats,0)])),1)
        self.assertEqual(solve.call_args.args[1],[(40.,1.),(40.,1.01)])

    def test_missing_endpoint_cell_span_is_seeded_from_request(self):
        part=('way', (1,2,3,4))
        entry=(object(), np.array([[0.,0.],[16.,0.]]), 40., 1., 2, '')
        profile=BridgeProfiles(None,None,None)
        with patch.object(profile,'_load'), patch.object(profile,'_resolve', side_effect=RuntimeError('stop after lookup')) as resolve:
            with self.assertRaisesRegex(RuntimeError,'stop after lookup'):
                profile._chain_of(part, [(40.,1.),(40.,1.001)], seed=lambda: entry)
        self.assertIs(resolve.call_args.args[1][part],entry)

if __name__=='__main__': unittest.main()

