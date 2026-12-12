import unittest
from types import SimpleNamespace
from adaptive_portfolio import Portfolio,portfolio_scope
Z=(0,0);A=(16,0);B=(20,4)
class Tests(unittest.TestCase):
    def test_bound(self):
        p=Portfolio()
        self.assertEqual(p([Z,A,B],{A:10000,B:12500}),[Z,A])
        self.assertEqual(p([Z,A,B],{A:12500,B:10000}),[Z,B])
        self.assertEqual(p([Z,A,B],{A:10000,B:12499}),[Z,A,B])
        self.assertEqual(p([Z,A,B],{A:1,B:1000}),[Z,A,B])
        self.assertEqual(p.stats["pruned"],2)
    def test_zero_tie_missing(self):
        p=Portfolio()
        self.assertEqual(p([Z,A,B],{A:0,B:0}),[Z,A,B])
        self.assertEqual(p([Z,A,B],{A:100}),[Z,A,B])
        self.assertEqual(p([Z,A,A],{}),[Z,A])
        self.assertEqual(p([Z],{}),[Z])
        self.assertEqual(p.stats["missing"],1)
    def test_invalid(self):
        p=Portfolio()
        for v,s in (([A],{}),([Z,A],{A:-1}),([Z,A],{A:True}),([Z,A,B,A],{})):
            with self.assertRaises(ValueError):p(v,s)
    def test_actual_hook(self):
        import adaptive_partition as ap
        old=ap.motion_sse_portfolio
        d=SimpleNamespace(motion_trials=True)
        with self.assertRaises(RuntimeError):
            with portfolio_scope(ap.encode_frame,d) as (p,stats):
                self.assertIs(ap.motion_sse_portfolio,p)
                self.assertIs(d.motion_search_stats,stats)
                self.assertEqual(ap.motion_sse_portfolio([Z,A,B],{A:10000,B:20000}),[Z,A])
                raise RuntimeError("restore")
        self.assertIs(ap.motion_sse_portfolio,old)
        self.assertFalse(hasattr(d,"motion_search_stats"))
if __name__=="__main__":unittest.main()
