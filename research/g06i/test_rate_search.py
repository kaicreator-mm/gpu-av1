import copy,json,unittest
from pathlib import Path
from rate_search import BoundedSearch
from stream_quality import audit_groups
class Tests(unittest.TestCase):
    def test_debt_and_actual_trials(self):
        c=BoundedSearch(120000,128,8);self.assertEqual(c.proposal(3,[]),128);self.assertEqual(c.proposal(3,[(128,18112)]),176);self.assertEqual(c.proposal(3,[(128,18112),(176,12664)]),192);r=c.choose(3,[(128,18112),(176,12664),(192,11496)]);self.assertEqual(r['qindex'],192);self.assertEqual(r['debt_bits'],'-504');self.assertEqual(str(c.budget(3)),'61512/5')
    def test_no_monotonic_assumption(self):
        c=BoundedSearch(120000,128,8);a=[(128,18000),(176,19000),(160,20000)]
        # A worse high-Q trial does not erase the best actual observed candidate.
        q=c.proposal(3,a[:2]);self.assertIsNotNone(q);a[2]=(q,20000);self.assertEqual(c.choose(3,a)['qindex'],128)
    def test_trial_bound_and_reject(self):
        c=BoundedSearch(120000,128,8)
        for a in ([],[(144,12000)],[(128,18000)],[(128,18000),(128,12000)],[(128,18000),(176,12000),(192,12000)]):
            with self.subTest(a=a),self.assertRaises(ValueError):c.choose(3,a)
        self.assertEqual(c.frames,0)
    def test_target_met_and_saturation(self):
        c=BoundedSearch(120000,128,8);self.assertIsNone(c.proposal(3,[(128,12000)]));self.assertEqual(c.choose(3,[(128,12000)])['qindex'],128)
        c=BoundedSearch(1000,240,4);self.assertIsNone(c.proposal(2,[(240,10000)]));self.assertEqual(c.choose(2,[(240,10000)])['qindex'],240)
    def test_budget_scope(self):
        c=BoundedSearch(120000,128,8)
        for k in (1,9):
            with self.assertRaises(ValueError):c.budget(k)
if __name__=='__main__':unittest.main(verbosity=2)
