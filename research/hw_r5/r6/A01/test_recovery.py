import tempfile,unittest
from pathlib import Path
from measurement import Ledger,SOURCES,digest,RECOVERY_ORDER,analyze
from runner import diagnostic_swap
class Recovery(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.plan={s:{a:digest([s,a]) for a in 'AB'} for s in SOURCES};self.l=Ledger(Path(self.tmp.name)/'db',self.plan);self.addCleanup(self.l.close)
    def res(self,s,a,recovery=False):return self.l.reserve(s,a,self.plan[s][a],recovery=recovery)
    def seed(self):
        for i,a in enumerate('ABA'):
            self.res('BBB360',a);self.l.finish('BBB360',i,'FAIL' if i==2 else 'PASS',None if i==2 else '1'*64)
    def test_resume(self):
        self.seed()
        with self.assertRaises(ValueError):self.res('BBB360','B')
        self.assertEqual(self.res('BBB360','B',True),3);self.l.finish('BBB360',3,'PASS','2'*64)
        with self.assertRaises(ValueError):self.res('BBB360','B',True)
        self.assertEqual(self.res('BBB360','A',True),4)
        with self.assertRaises(ValueError):self.res('Bigora','A',True)
    def test_no_failure_no_recovery(self):
        with self.assertRaises(ValueError):self.res('BBB360','A',True)
    def test_paging(self):
        c=dict(swap_current=0,swap_max=0,events=dict(max=0,oom=0,oom_kill=0))
        r=dict(status='SCOPED_RESOURCE_PASS',exit_code=0,monitor_errors=[],before=c,after=c,window=dict(swap_out_pages=0,swap_in_pages=1,min_available_bytes=10<<30))
        x=dict(host_swap_in_pages=1,host_swap_out_pages=0)
        self.assertEqual(diagnostic_swap(r,x),'GLOBAL_SWAPIN_DESCRIPTIVE_ONLY')
        r['window']['swap_in_pages']=5
        with self.assertRaises(ValueError):diagnostic_swap(r,x)
        r['window']['swap_in_pages']=1;r['window']['swap_out_pages']=1
        with self.assertRaises(ValueError):diagnostic_swap(r,x)
    def test_complete_recovery(self):
        receipts={}
        for s,order in RECOVERY_ORDER.items():
            for i,a in enumerate(order):
                self.res(s,a,i>2 if s=='BBB360' else True)
                if (s,i)==('BBB360',2):self.l.finish(s,i,'FAIL');continue
                r=dict(manifest=self.plan[s][a],source_sha256=SOURCES[s],frames=360,dual_decode_exact=True,resource_pass=True,released=True,ivf_sha256='1'*64,recon_sha256='2'*64,ledger_sha256=digest([s,i]),semantic_ledger_sha256='3'*64,service_ns=200 if a=='A' else 100,encode_merge_ns=180 if a=='A' else 90,payload_bytes=123,y_psnr=30.,frame_y_psnr=[30.]*360)
                receipts[s,i]=r;self.l.finish(s,i,'PASS',digest(r))
        result=analyze(self.l,receipts,recovery=True);self.assertEqual(result['sources']['BBB360']['paired_repetitions'],2);self.assertEqual(result['sources']['Bigora']['paired_repetitions'],3);self.assertEqual(result['unused_budget'],1);self.assertFalse(result['formal_authority'])
if __name__=='__main__':unittest.main()
