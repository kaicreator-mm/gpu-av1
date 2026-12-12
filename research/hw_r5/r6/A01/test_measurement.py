import tempfile
import unittest
from pathlib import Path
from measurement import Ledger, SOURCES, ORDER, digest, interval_union, analyze

class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name)/'ledger.db'
        self.plan = {s:{a:digest([s,a]) for a in ('A','B')} for s in SOURCES}
        self.l = Ledger(self.path,self.plan)
    def tearDown(self):
        self.l.close(); self.tmp.cleanup()
    def reserve(self,s,a):
        return self.l.reserve(s,a,self.plan[s][a])
    def test_order_and_manifest(self):
        with self.assertRaises(ValueError): self.reserve('BBB360','B')
        with self.assertRaises(ValueError): self.l.reserve('BBB360','A','0'*64)
        self.assertEqual(self.reserve('BBB360','A'),0)
    def test_pending_restart(self):
        self.reserve('BBB360','A'); self.l.close(); self.l=Ledger(self.path,self.plan)
        with self.assertRaises(ValueError): self.reserve('Bigora','A')
        self.l.finish('BBB360',0,'ABORT')
        with self.assertRaises(ValueError): self.reserve('BBB360','B')
    def test_terminal_immutable(self):
        with self.assertRaises(ValueError): self.l.finish('BBB360',0,'PASS','1'*64)
        self.reserve('BBB360','A'); self.l.finish('BBB360',0,'FAIL')
        with self.assertRaises(ValueError): self.l.finish('BBB360',0,'PASS','1'*64)
    def test_plan_drift(self):
        with self.assertRaises(ValueError): Ledger(self.path,{s:{'A':'a'*64,'B':'b'*64} for s in SOURCES})
    def complete(self,drift=False):
        receipts={}
        for s in SOURCES:
            for i,a in enumerate(ORDER):
                self.assertEqual(self.reserve(s,a),i)
                r=dict(manifest=self.plan[s][a],source_sha256=SOURCES[s],frames=360,dual_decode_exact=True,resource_pass=True,released=True,ivf_sha256='1'*64,recon_sha256='2'*64,ledger_sha256=digest([s,i]),semantic_ledger_sha256='3'*64,service_ns=200 if a=='A' else 100,encode_merge_ns=180 if a=='A' else 90,payload_bytes=123,y_psnr=30.0,frame_y_psnr=[30.0]*360)
                if drift and i==7: r['ivf_sha256']='4'*64
                receipts[s,i]=r; self.l.finish(s,i,'PASS',digest(r))
        return receipts
    def test_budget_and_pairs(self):
        rr=self.complete()
        with self.assertRaises(ValueError): self.reserve('BBB360','A')
        self.assertEqual(analyze(self.l,rr)['sources']['Bigora']['median_service_ratio'],2)
        self.assertFalse(analyze(self.l,rr)['formal_authority'])
    def test_drift(self):
        rr=self.complete(True)
        with self.assertRaises(ValueError): analyze(self.l,rr)
    def test_incomplete(self):
        with self.assertRaises(ValueError): analyze(self.l,{})
    def test_union(self):
        self.assertEqual(interval_union([(0,10),(2,7),(8,12),(15,20)]),17)
        with self.assertRaises(ValueError): interval_union([(4,3)])

if __name__=='__main__': unittest.main()
