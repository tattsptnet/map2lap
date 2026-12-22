"""Conservative bridge span and deficit policies."""
import sys
from pathlib import Path
import unittest
import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from grading.approaches import fallback_underpass_drop, simple_bridge_chains


class UnderpassFallback(unittest.TestCase):
    def test_deficit_requires_an_independent_crossing(self):
        self.assertEqual(fallback_underpass_drop(10., 4., False), 0.)
        self.assertEqual(fallback_underpass_drop(10., 4., True), 4.)
        self.assertEqual(fallback_underpass_drop(10., 7.5, True), 0.)
        self.assertEqual(fallback_underpass_drop(20., 4., True), 8.)
        self.assertEqual(fallback_underpass_drop(float('nan'), 4., True), 0.)

    def test_two_parts_form_one_span_even_reversed(self):
        a = np.array([[0.,0.],[15.,0.]])
        b = np.array([[35.,0.],[15.,0.]])
        self.assertEqual(simple_bridge_chains([a,b]), [[(0,False),(1,True)]])

    def test_branch_or_cycle_not_treated_as_single_span(self):
        a = np.array([[0.,0.],[15.,0.]])
        b = np.array([[15.,0.],[35.,0.]])
        c = np.array([[15.,0.],[25.,10.]])
        self.assertEqual(simple_bridge_chains([a,b,c]), [])
        self.assertEqual(simple_bridge_chains([a,b,np.array([[35.,0.],[0.,0.]])]), [])


if __name__ == '__main__':
    unittest.main()
