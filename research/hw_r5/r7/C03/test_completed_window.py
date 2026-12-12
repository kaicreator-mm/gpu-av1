import hashlib,io,os,subprocess,sys,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from wide_pipeline import run
from test_wide_pipeline import WORKER
import test_wide_gop

# Existing independently encoded libaom fixture, actual OS subprocesses.
# Slow oldest GOP and deliberately assigned consecutive work to fast lane.
SCRIPT=WORKER.replace(".15 if j['gop']==0 else .01","1.5 if j['gop']==0 else .02").replace("j['gop']==1:raise SystemExit(3)","j['gop']==2:raise SystemExit(3)").replace("r=dict(job_id=sha(","r=dict(job_id=sha(")
class Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        test_wide_gop.WideTests.setUpClass();cls.raw=test_wide_gop.WideTests.raw;cls.ivf=test_wide_gop.WideTests.ivf
    @classmethod
    def tearDownClass(cls):test_wide_gop.WideTests.tearDownClass()
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.p=Path(self.tmp.name)
        self.fixture=self.p/'fixture.ivf';self.fixture.write_bytes(self.ivf)
        cpus=sorted(os.sched_getaffinity(0));self.assertGreaterEqual(len(cpus),2)
        self.plan=dict(lanes=[dict(cpu=x,route='rolling-cpu') for x in cpus[:2]],placements=[0,1,1])
        self.raw3=self.raw*3;self.children=[]
    def execute(self,name,window,mode='ok',script=SCRIPT):
        def launch(job,log):
            child=subprocess.Popen([sys.executable,'-B','-c',script,str(job),str(self.fixture),mode],stdout=log,stderr=subprocess.STDOUT,start_new_session=True)
            self.children.append(child);return child
        with patch('wide_pipeline.pin_files',return_value={}):
            return run(io.BytesIO(self.raw3),self.p/name,frames=12,plan=self.plan,assets={},context={'fixture':True},
                pad=lambda x:x,expected_source_sha256=hashlib.sha256(self.raw3).hexdigest(),timeout=10,
                decode_timeout=30,launch=launch,completed_window=window)
    def test_early_refill_and_exact_output(self):
        a=self.execute('a',0);b=self.execute('b',1)
        self.assertEqual(a['ivf_sha256'],b['ivf_sha256']);self.assertEqual(a['recon_sha256'],b['recon_sha256'])
        self.assertTrue(a['dual_decoder_exact'] and b['dual_decoder_exact'])
        self.assertEqual(a['keys'],b['keys']);self.assertEqual(b['keys'],[0,4,8])
        ae=a['context']['execution'];be=b['context']['execution']
        self.assertGreater(ae[2]['start_ns'],ae[0]['committed_ns'])
        self.assertLess(be[2]['start_ns'],be[0]['end_ns'])
        self.assertGreaterEqual(be[2]['start_ns'],be[1]['end_ns'])
        self.assertEqual([x['gop'] for x in be],[0,1,2])
        self.assertEqual(sorted(x['committed_ns'] for x in be),[x['committed_ns'] for x in be])
        v=b['context']['completed_window'];self.assertEqual(v['peak_spooled_gops'],3)
        self.assertGreaterEqual(v['early_refills'],1);self.assertEqual(b['context']['peak_inflight_gops'],2)
        self.assertFalse((self.p/'b'/'work').exists())
        print('fixture_wall_ns',a['context']['wall_ns'],b['context']['wall_ns'],'early_refills',v['early_refills'],flush=True)
    def test_failure(self):
        with self.assertRaisesRegex(ValueError,'worker failed'):self.execute('bad',1,'fail')
        self.assertFalse((self.p/'bad'/'selected.ivf').exists())
        self.assertTrue(all(x.poll() is not None for x in self.children))
    def test_bad_early_identity(self):
        script=SCRIPT.replace("r=dict(job_id=sha(","r=dict(job_id=('bad' if j['gop']==1 else sha(").replace("allow_nan=False).encode()),ivf_sha256=","allow_nan=False).encode())),ivf_sha256=")
        with self.assertRaisesRegex(ValueError,'early worker identity'):self.execute('badid',1,script=script)
        self.assertEqual(len(self.children),2);self.assertFalse((self.p/'badid'/'selected.ivf').exists())
    def test_invalid_window(self):
        with self.assertRaisesRegex(ValueError,'completed spool window'):self.execute('badwindow',2)
        self.assertEqual(self.children,[])
if __name__=='__main__':unittest.main()
