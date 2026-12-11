import unittest
from formal_anchor import qualify_curve,paired_speedup,Q_GRID
class TestAnchor(unittest.TestCase):
    def setUp(self):
        self.t=dict(points=[dict(psnr_db=x,payload_bps=y) for x,y in [(30,100),(31,200),(32,400),(33,800)]],required_psnr_db=[30,33],timing_target_db=32)
        self.m=[dict(qindex=q,psnr_db=x,payload_bps=100*2**(x-30)) for q,x in zip(reversed(Q_GRID),(29,29.5,30,30.5,31,31.5,32,32.5,33,33.5,34,34.5))]
    def test_curve(self):
        self.assertEqual(qualify_curve(self.t,self.m)['timing_qindex'],128)
    def test_missing_point(self):
        with self.assertRaises(ValueError): qualify_curve(self.t,self.m[:3])
    def test_no_extrapolation(self):
        for p in self.m: p['psnr_db']-=2
        with self.assertRaises(ValueError): qualify_curve(self.t,self.m)
    def test_rate(self):
        for p in self.m:p['payload_bps']*=1.06
        with self.assertRaises(ValueError):qualify_curve(self.t,self.m)
    def test_budget(self):
        self.m[-1]['qindex']=7
        with self.assertRaises(ValueError):qualify_curve(self.t,self.m)
    def test_pair(self):
        p=[dict(order='candidate,anchor' if i==1 else 'anchor,candidate',anchor_ns=120,candidate_ns=100,anchor_psnr_db=32,candidate_psnr_db=32.05) for i in range(3)]
        self.assertTrue(paired_speedup(self.t,p)['pass_numeric'])
        p[0]['candidate_ns']=120
        self.assertFalse(paired_speedup(self.t,p)['pass_numeric'])
        p[0]['candidate_psnr_db']=31.99
        with self.assertRaises(ValueError):paired_speedup(self.t,p)
if __name__=='__main__':unittest.main()
