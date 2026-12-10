import unittest
from regional_mode import *
class TestMode(unittest.TestCase):
 def test_rank(self):
    p=(ZERO,(4,0),(0,4),(8,0))
    a,s=rank(p,lambda v:sum(map(abs,v)),2,reference_ready=True)
    self.assertEqual(a,(ZERO,(0,4)))
    with self.assertRaises(ValueError):rank(p,lambda v:0,2,reference_ready=False)
    with self.assertRaises(ValueError):rank(p,lambda v:0,3,reference_ready=True)
    with self.assertRaises(ValueError):rank(p+((4,0),),lambda v:0,4,reference_ready=True)
 def test_negative(self):
    p=(ZERO,(4,0),(0,4))
    a,_=rank(p,lambda v:0,16,reference_ready=True)
    rows,_,_=compare(p,a,lambda v:(0,0,0,v) if v==(4,0) else (1,0,1,v),reference_ready=True)
    self.assertFalse(rows[0]["recall"])
    self.assertEqual(rows[0]["rd_regret"],1)
    self.assertTrue(rows[-1]["decision_equal"])
 def test_wire(self):
    with self.assertRaises(ValueError):MotionPool(b"",640,384)
