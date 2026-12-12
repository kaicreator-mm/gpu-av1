"""Actual worker subprocess fixture; no GPU admission."""
import hashlib,io,subprocess,sys,unittest
from unittest.mock import patch
from test_completed_window import Tests as Base,SCRIPT
from wide_pipeline import run

class ReadyTests(Base):
    def execute_ready(self,name,ready,mode='ok'):
        # Native plan wants the slow lane again. Same-route fast lane is
        # free before that GOP retires; bounded refill may use it.
        self.plan['placements']=[0,1,0]
        def launch(job,log):
            child=subprocess.Popen([sys.executable,'-B','-c',SCRIPT,str(job),str(self.fixture),mode],stdout=log,stderr=subprocess.STDOUT,start_new_session=True)
            self.children.append(child);return child
        with patch('wide_pipeline.pin_files',return_value={}):
            return run(io.BytesIO(self.raw3),self.p/name,frames=12,plan=self.plan,assets={},context={'fixture':True},pad=lambda x:x,expected_source_sha256=hashlib.sha256(self.raw3).hexdigest(),timeout=10,decode_timeout=30,launch=launch,completed_window=1,ready_refill=ready)
    def test_reassign_and_order(self):
        a=self.execute_ready('fixed',False);b=self.execute_ready('ready',True)
        self.assertEqual(a['ivf_sha256'],b['ivf_sha256'])
        self.assertEqual(a['recon_sha256'],b['recon_sha256'])
        self.assertTrue(a['dual_decoder_exact'] and b['dual_decoder_exact'])
        self.assertEqual(b['keys'],[0,4,8])
        e=b['context']['execution'];v=b['context']['ready_refill']
        self.assertEqual(v['planned'],[0,1,0]);self.assertEqual(v['actual'],[0,1,1]);self.assertEqual(v['reassigned'],1)
        self.assertLess(e[2]['start_ns'],e[0]['end_ns'])
        self.assertGreaterEqual(e[2]['start_ns'],e[1]['end_ns'])
        self.assertEqual([x['gop'] for x in e],[0,1,2])
        self.assertEqual(b['context']['peak_inflight_gops'],2)
        self.assertEqual(b['context']['completed_window']['peak_spooled_gops'],3)
        print('ready_refill_fixture_wall_ns',a['context']['wall_ns'],b['context']['wall_ns'],flush=True)
    def test_ready_failure(self):
        with self.assertRaisesRegex(ValueError,'worker failed'):self.execute_ready('readyfail',True,'fail')
        self.assertFalse((self.p/'readyfail'/'selected.ivf').exists())
        self.assertTrue(all(x.poll() is not None for x in self.children))
    def test_mixed_route_rejected(self):
        self.plan['lanes'][1]['route']='rolling-sm70'
        with self.assertRaisesRegex(ValueError,'ready refill homogeneous lanes'):self.execute_ready('mixed',True)
        self.assertFalse(self.children)

if __name__=='__main__':unittest.main()
