import hashlib,io,json,os,subprocess,sys,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from wide_pipeline import run,stream_groups,validate_plan
from wide_gop import FRAME
import test_wide_gop

# Real subprocesses and independent libaom fixture; never claim native CUDA.
WORKER='''import hashlib,json,pathlib,sys,time
p=pathlib.Path(sys.argv[1]);d=p.parent;j=json.loads(p.read_text());a=d/'source.yuv';raw=a.read_bytes();t=time.monotonic_ns();time.sleep(.15 if j['gop']==0 else .01)
if sys.argv[3]=='fail' and j['gop']==1:raise SystemExit(3)
(d/'result.ivf').write_bytes(pathlib.Path(sys.argv[2]).read_bytes());(d/'recon.yuv').write_bytes(raw)
def sha(x):return hashlib.sha256(x).hexdigest()
rows=[dict(index=k,key=k==0,recon_sha256=sha(raw[k*int(len(raw)/4):(k+1)*int(len(raw)/4)]),rolling=dict(selected_index=None if k==0 else k-1)) for k in range(4)]
r=dict(job_id=sha(json.dumps(j,sort_keys=True,separators=(',',':'),allow_nan=False).encode()),ivf_sha256=sha((d/'result.ivf').read_bytes()),recon_sha256=sha(raw),ledger=dict(frames=rows),metrics=dict(device=None),start_ns=t,end_ns=time.monotonic_ns());(d/'result.json').write_text(json.dumps(r))
'''
class PipelineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        test_wide_gop.WideTests.setUpClass();cls.raw=test_wide_gop.WideTests.raw;cls.ivf=test_wide_gop.WideTests.ivf
    @classmethod
    def tearDownClass(cls):test_wide_gop.WideTests.tearDownClass()
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.p=Path(self.tmp.name);self.fixture=self.p/'fixture.ivf';self.fixture.write_bytes(self.ivf)
        cpus=sorted(os.sched_getaffinity(0));self.assertTrue(cpus);self.lanes=[dict(cpu=x,route='rolling-cpu') for x in cpus[:2]];self.plan=dict(lanes=self.lanes,placements=[0,1] if len(self.lanes)==2 else [0,0]);self.source=self.raw*2
    def execute(self,name,mode='ok',source=None):
        def launch(job,log):return subprocess.Popen([sys.executable,'-B','-c',WORKER,str(job),str(self.fixture),mode],stdout=log,stderr=subprocess.STDOUT,start_new_session=True)
        with patch('wide_pipeline.pin_files',return_value={}):return run(io.BytesIO(self.source if source is None else source),self.p/name,frames=8,plan=self.plan,assets={},context={'fixture':True},pad=lambda x:x,expected_source_sha256=hashlib.sha256(self.source).hexdigest(),timeout=10,decode_timeout=30,launch=launch)
    def test_actual_concurrent_fixture_ordered_stream(self):
        r=self.execute('out');self.assertTrue(r['dual_decoder_exact']);self.assertEqual(r['keys'],[0,4]);self.assertEqual(r['recon_sha256'],hashlib.sha256(self.source).hexdigest());self.assertEqual(r['context']['peak_inflight_gops'],len(self.lanes));self.assertFalse((self.p/'out'/'work').exists());self.assertFalse(r['product_qualified'])
        e=r['context']['execution'];self.assertEqual([x['gop'] for x in e],[0,1]);self.assertLess(e[0]['committed_ns'],e[1]['committed_ns'])
        if len(self.lanes)==2:self.assertLess(e[1]['end_ns'],e[0]['end_ns'])
    def test_source_trailing_bytes_no_publish(self):
        with self.assertRaisesRegex(ValueError,'source pin/EOF'):self.execute('trail',source=self.source+b'x')
        self.assertFalse((self.p/'trail'/'selected.ivf').exists())
    def test_failed_worker_no_publish(self):
        with self.assertRaisesRegex(ValueError,'worker failed'):self.execute('bad','fail')
        self.assertFalse((self.p/'bad'/'selected.ivf').exists());self.assertTrue((self.p/'bad'/'work'/'00001'/'worker.log').exists())
    def test_plan_resources_and_full_extent(self):
        self.assertEqual(sum(stream_groups(19036)),19036);self.assertEqual(stream_groups(9),[4,3,2]);self.assertRaises(ValueError,stream_groups,36001)
        with self.assertRaisesRegex(ValueError,'single GPU lane'):validate_plan(dict(lanes=[dict(cpu=0,route='rolling-sm70'),dict(cpu=1,route='rolling-frontier')],placements=[0,1]),8,{0,1})
        with self.assertRaisesRegex(ValueError,'lane resource identity'):validate_plan(dict(lanes=[dict(cpu=0,route='rolling-cpu'),dict(cpu=0,route='rolling-cpu')],placements=[0,1]),8,{0,1})
if __name__=='__main__':unittest.main()
