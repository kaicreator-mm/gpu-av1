import unittest
from types import SimpleNamespace
from gpu_residual_score import GpuResidualScore

class Native:
    geometry=(640,384);qindex=208;max_frames=4;blocks_per_frame=180
    def __init__(self):self.calls=[]
    def candidates(self,ds):
        self.calls.extend(ds);return [dict(ordinal=d['ordinal'],status='OK',recon=[0]*(d['size']**2)) for d in ds]
    def byte_sse(self,n,s,r):return sum((a-b)**2 for a,b in zip(s,r))
class GPU:
    def __init__(self):self.calls=[];self.fault=None
    def score_candidates(self,n,s,p,vs,o):
        self.calls.append((n,vs,o))
        if self.fault=='raise':raise RuntimeError('GPU failure')
        return [dict(ordinal=o,status='OK',recon=[1]*n*n,sse=sum((a-1)**2 for a in s)+(self.fault=='sse')) for v in vs]
class ScoreTests(unittest.TestCase):
    def setUp(self):
        self.native=Native();self.gpu=GPU();self.ac=SimpleNamespace(scan_for=lambda n:range(16),validate_coeff=lambda v,n:None)
        self.s=GpuResidualScore(self.native,self.gpu,self.ac);self.src=bytes(256);self.pred=[0]*256;self.dc=[0]*256;self.v=self.dc.copy();self.v[1]=1
    def metrics(self):
        return dict(context_destroyed=True,cleanup_errors=[],ac=1,compact_ac=1,batches=1,compact_batches=1,dc=0,by_size={16:1,32:0,64:0},upload_bytes=584+123,download_bytes=268+456,loop_filters=dict(upload_bytes=123,download_bytes=456))
    def test_order_dc_and_ac(self):
        r=self.s(16,self.src,self.pred,[self.dc,self.v],9);self.assertEqual([x['recon'][0] for x in r],[0,1]);self.assertEqual(len(self.native.calls),1)
        m=self.s.finish(self.metrics());self.assertEqual((m['dc_cpu'],m['ac_gpu'],m['h2d'],m['d2h']),(1,1,584,268))
    def test_gpu_failure_never_falls_back(self):
        self.gpu.fault='raise'
        with self.assertRaisesRegex(RuntimeError,'GPU failure'):self.s(16,self.src,self.pred,[self.v],9)
        self.assertFalse(self.native.calls)
        with self.assertRaisesRegex(ValueError,'unavailable'):self.s(16,self.src,self.pred,[self.v],9)
    def test_sse_corruption(self):
        self.gpu.fault='sse'
        with self.assertRaisesRegex(ValueError,'SSE mismatch'):self.s(16,self.src,self.pred,[self.v],9)
    def test_accounting_drift(self):
        self.s(16,self.src,self.pred,[self.v],9);m=self.metrics();m['upload_bytes']+=1
        with self.assertRaisesRegex(ValueError,'physical accounting'):self.s.finish(m)
    def test_dc_only_not_gpu_work(self):
        self.s(16,self.src,self.pred,[self.dc],9);self.assertFalse(self.gpu.calls)
        with self.assertRaisesRegex(ValueError,'work absent'):self.s.finish(self.metrics())
    def test_bad_ordinal(self):
        with self.assertRaisesRegex(ValueError,'ordinal'):self.s(16,self.src,self.pred,[self.v],720)
if __name__=='__main__':unittest.main()
