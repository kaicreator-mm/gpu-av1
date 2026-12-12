import unittest
from scene_fast_cost import propose
class Cost(unittest.TestCase):
    def test_observed_imbalance(self):
        a=propose([180664039089,7570282084,275456531905,24931644694,150566336075],((0,),(1,2),(3,4)))
        self.assertEqual(a['critical_window'],2)
        self.assertEqual(a['indivisible_lower_bound_ns'],275456531905)
        self.assertFalse(a['change'])
        self.assertFalse(a['physical_admission'])
    def test_large_gain(self):
        a=propose([100,100,100,1,1],((0,),(1,2),(3,4)))
        self.assertTrue(a['change'])
        self.assertLess(max(a['candidate_lane_ns']),max(a['baseline_lane_ns']))
    def test_invalid(self):
        for costs in ([1]*4,[1,1,1,1,True]):
            with self.assertRaises(ValueError):propose(costs,((0,),(1,2),(3,4)))
        with self.assertRaises(ValueError):propose([1]*5,((0,),(1,2),(2,4)))
