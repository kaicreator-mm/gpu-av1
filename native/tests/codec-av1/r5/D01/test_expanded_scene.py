import unittest
from expanded_scene import inspect,plan,score
class Scene(unittest.TestCase):
    def test_actual_inventory(self):
        x=inspect()
        self.assertEqual([z['index'] for z in x['cuts']],[123,248])
        self.assertEqual([z['first'] for z in x['plan']],[0,120,123,240,248])
        self.assertEqual(sum(z['frames'] for z in x['plan']),360)
        self.assertFalse(x['formal_authority'])
    def test_bounds(self):
        self.assertEqual(score(b'\x00\xff',b'\xff\xff'),255)
        for a in ([0],[360],[123,123],[248,123],[True]):
            with self.assertRaises(ValueError):plan(a)
