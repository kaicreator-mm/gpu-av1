import unittest
from scene_split_cost import propose,place,OFFSETS
class Split(unittest.TestCase):
    def test_assignment(self):
        p=place([100,100,100,1,1,1])
        self.assertEqual(p['critical_ns'],101)
        self.assertEqual(sorted(i for lane in p['lanes'] for i in lane),list(range(6)))
    def test_proposal(self):
        p=propose([180664039089,7570282084,275456531905,24931644694,150566336075],[100]*117,{i:i for i in OFFSETS})
        self.assertFalse(p['physical_admission'])
        self.assertEqual(len(p['options']),4)
        for q in p['options']:self.assertEqual(q['first_frames']+q['second_frames'],117)
    def test_invalid(self):
        with self.assertRaises(ValueError):propose([1]*5,[1]*116,{i:0 for i in OFFSETS})
