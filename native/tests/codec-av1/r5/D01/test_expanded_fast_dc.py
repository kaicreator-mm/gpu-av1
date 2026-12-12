import unittest
from expanded_fast_dc import eligible
class DC(unittest.TestCase):
    def test_threshold(self):
        for n in (16,32,64):
            self.assertTrue(eligible(n,0))
            self.assertTrue(eligible(n,n*n*36))
            self.assertFalse(eligible(n,n*n*36+1))
    def test_domain(self):
        for n,s in ((8,0),(16,-1),(16,True),(32,32*32*65025+1)):
            with self.assertRaises(ValueError):eligible(n,s)
