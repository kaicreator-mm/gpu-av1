import unittest,struct
from types import SimpleNamespace
from resource_contract import BufferTransaction
from score_scheduler import ScoreWave
from motion_frontier import prepare,MOTION
from test_deferred_motion_wave import requests,Resident,ac
from resident_dispatch import bind_deferred

class Device:
    def __init__(self):self.calls=[];self.waited=False
    def upload(self,p,raw):self.calls.append("upload")
    def memset(self,*a):self.calls.append("sentinel")
    def invoke(self,*a):self.calls.append("kernel")
    def record(self,*a):self.calls.append("record")
    def event_sync(self,*a):self.calls.append("wait");self.waited=True
    def download(self,p,length):
        assert self.waited;self.calls.append("download")
        return bytes(length)

class Source(Resident):
    def __init__(self):self.count=0
    def completed(self,r):self.count+=len(r)

def gpu():
    r=Source();d=Device()
    old=ScoreWave("cuda_frontier",ac.scan_for,ac.validate_coeff,resident=r,motion_prepare=prepare)
    keys="batches ac compact_batches compact_ac frontier_batches frontier_groups frontier_ac frontier_saved_launches upload_bytes download_bytes wall_ms".split()
    g=SimpleNamespace(motion_trials=True,mixed_enabled=True,source_frame=r,stream=object(),done=object(),stage_ns=None,closed=False,failed=False,
        qindex=208,native=SimpleNamespace(max_frames=4,blocks_per_frame=3),ps=[1,2],source_ptr=3,
        resident_kernel=4,d=d,wave=old,metrics=dict.fromkeys(keys,0),
        transaction=BufferTransaction((MOTION.layout.max_input,MOTION.layout.max_output),0,128*1024*1024),
        _score_variant=lambda variant,kernel,sizes:(variant,kernel),_count_small=lambda *a:None)
    g.epoch=SimpleNamespace(admit=lambda r:None)
    def decode(req,packed,data):
        return tuple([dict(ordinal=x.ordinal,status="OK",recon=x.pred,sse=sum((a-b)**2 for a,b in zip(x.src,x.pred))) for v in x.vectors] for x in req)
    g.decode_frontier=decode
    return g

class Test(unittest.TestCase):
    def test_submit_collect(self):
        g=gpu();p=bind_deferred(g);r=requests();token=g.submit_score_wave(r)
        self.assertEqual(g.d.calls,["upload","sentinel","kernel","record"])
        self.assertEqual(g.transaction.state,"in_flight")
        self.assertEqual(g.source_frame.count,0)
        for x in r:g.consume_score_wave(token,x)
        self.assertEqual(g.d.calls[-2:],["wait","download"])
        self.assertEqual(g.transaction.state,"ready")
        self.assertEqual(g.wave.state,"ready")
        self.assertEqual(g.source_frame.count,6)
        self.assertEqual(g.metrics["batches"],1)
        self.assertIsNone(p.pending)
    def test_failure(self):
        g=gpu();p=bind_deferred(g);r=requests();token=g.submit_score_wave(r)
        def fail(*a):raise RuntimeError("wait failure")
        g.d.event_sync=fail
        with self.assertRaises(RuntimeError):g.consume_score_wave(token,r[0])
        self.assertTrue(g.failed);self.assertEqual(g.transaction.state,"poisoned")
        self.assertIsNotNone(p.pending)
        self.assertEqual(g.source_frame.count,0)
    def test_profile_rejected(self):
        g=gpu();g.stage_ns={}
        with self.assertRaises(Exception):bind_deferred(g)
if __name__=="__main__":unittest.main()
