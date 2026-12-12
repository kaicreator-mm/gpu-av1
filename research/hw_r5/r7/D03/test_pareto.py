import unittest
from pareto import aligned_tail,compare,choose
def row(s,r,fps=1.,psnr=30.,size=1000,output="e"):
    return dict(schema="r7.measurement.v1",formal_authority=False,source_sha256=s*64,source_receipt_sha256=r*64,
                ivf_sha256=output*64,recon_sha256=output*64,frames=2,payload_bytes=size,y_psnr=psnr,
                service_fps=fps,encode_fps=fps*1.1)
def pair(s,r="b",fps=1.2,psnr=29.8,size=1020,tail=(29.,29.),steady=1.2,output="f"):
    return compare(row(s,"a"),row(s,r,fps,psnr,size,output),a_tail=(30.,30.),b_tail=tail,steady_a=1.,steady_b=steady)
def select(pairs, sources=("1"*64,"2"*64)):
    return choose(baseline="safe",policies=("safe","fast"),sources=sources,comparisons={"fast":pairs})
class Tests(unittest.TestCase):
    def test_feasible(self):
        r=select([pair("1"),pair("2","c")])
        self.assertEqual(r["fastest_measured"],"fast");self.assertEqual(r["balanced_measured"],"fast")
        self.assertFalse(r["formal_authority"]);self.assertFalse(r["default_promotion"])
    def test_single_source_hold(self):
        r=select([pair("1")]);self.assertEqual(r["status"],"HOLD");self.assertIsNone(r["fastest_measured"])
    def test_quality_limits(self):
        for bad in (pair("2","c",psnr=29.49),pair("2","c",size=1051),pair("2","c",tail=(27.99,30.))):
            self.assertEqual(select([pair("1"),bad])["status"],"HOLD")
    def test_tail_boundary(self):
        self.assertTrue(aligned_tail([30.,None],[28.,None],2)["pass_tail"])
        self.assertFalse(aligned_tail([None],[99.],1)["pass_tail"])
        self.assertTrue(aligned_tail([20.],[None],1)["pass_tail"])
    def test_missing_steady_and_tail(self):
        p=compare(row("1","a"),row("1","b",1.3))
        self.assertIsNone(p["tail"]);self.assertIsNone(p["steady_ratio"])
        self.assertEqual(select([p,pair("2","c")])["status"],"HOLD")
    def test_small_gain_and_exact(self):
        a=pair("1",fps=1.02,psnr=30.,size=1000,tail=(30.,30.),output="e")
        b=pair("2","c",fps=1.03,psnr=30.,size=1000,tail=(30.,30.),output="e")
        self.assertTrue(a["exact_output"])
        self.assertEqual(select([a,b])["status"],"HOLD")
    def test_unmatched_duplicate_and_budget(self):
        with self.assertRaises(ValueError):compare(row("1","a"),row("2","b"))
        with self.assertRaises(ValueError):compare(row("1","a"),row("1","a"))
        with self.assertRaises(ValueError):select([pair("1"),pair("2"),pair("1","c"),pair("2","d")])
        with self.assertRaises(ValueError):select([pair("1"),pair("2")])
    def test_policy_bound(self):
        with self.assertRaises(ValueError):choose(baseline="safe",policies=("safe","a","b","c"),sources=("1"*64,),comparisons={})
    def test_no_measurement(self):
        r=choose(baseline="safe",policies=("safe","fast","balanced"),sources=("1"*64,"2"*64),comparisons={})
        self.assertEqual(r["status"],"HOLD");self.assertEqual(r["missing_policies"],["fast","balanced"])
if __name__=="__main__":unittest.main()
