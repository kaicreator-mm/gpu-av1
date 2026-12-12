"""Small deterministic handoff fixtures. No claim of physical encode."""
import hashlib,io,json,struct,tempfile,unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from schedule_portfolio import digest
from stream_output import digest_file
from wide_pipeline import long_groups,validate_plan
from persistent_handoff import consume
from wide_persistent import Timing
from panel_host import PanelHost

def sha(x):return hashlib.sha256(x).hexdigest()
class Handoff(unittest.TestCase):
    def test_plan_extent(self):
        p=dict(lanes=[dict(cpu=0,route='rolling-cpu'),dict(cpu=1,route='rolling-motion')],placements=[1,0,1])
        self.assertEqual(validate_plan(p,360,{0,1},gop=120),[120,120,120])
        with self.assertRaises(ValueError):validate_plan(p,360,{0},gop=120)
        with self.assertRaises(ValueError):validate_plan(p,360,{0,1})
        self.assertEqual(long_groups(8),[8])
    def fixture(self,root,corrupt=False):
        n=8;job=dict(frames=n,lane=dict(route='rolling-cpu',cpu=0),lane_id=0,gop=1,qindex=208,source_sha256='a'*64)
        enc=root/'encoded';enc.mkdir()
        frames=[bytes([i])*12 for i in range(n)]
        pk=[b'p'+bytes([i]) for i in range(n)]
        data=struct.pack('<4sHH4sHHIIII',b'DKIF',0,32,b'AV01',1920,1080,30,1,n,0)+b''.join(struct.pack('<IQ',len(p),i)+p for i,p in enumerate(pk))
        (enc/'selected.ivf').write_bytes(data);(root/'recon.yuv').write_bytes(b''.join(frames))
        rows=[dict(index=i,key=i==0,packet_sha256=sha(p),recon_sha256=sha(f),evidence=dict(i=i)) for i,(p,f) in enumerate(zip(pk,frames))]
        if corrupt:rows[3]['recon_sha256']='b'*64
        (enc/'frames.jsonl').write_text(''.join(json.dumps(r)+'\n' for r in rows))
        report=dict(frames=n,keys=[0],dual_decoder_exact=True,product_qualified=False,ivf_sha256=digest_file(enc/'selected.ivf'),recon_sha256=digest_file(root/'recon.yuv'),ledger_sha256=digest_file(enc/'frames.jsonl'),context=dict(job_id=digest(job),qindex=208,gop=120,source_sha256='a'*64,inter_frames=7))
        (enc/'report.json').write_text(json.dumps(report));(root/'result.json').write_text(json.dumps(dict(job_id=digest(job),report_sha256=digest_file(enc/'report.json'),start_ns=1,end_ns=2)))
        out=root/'out';out.mkdir();seen=[]
        sink=SimpleNamespace(out=out,append_committed=lambda i,p,y,k,**kw:seen.append((i,p,y,k)))
        return job,sink,seen,frames,pk
    def test_ordered_handoff(self):
        with tempfile.TemporaryDirectory() as d,patch('persistent_handoff.FRAME',12):
            root=Path(d);job,sink,seen,frames,pk=self.fixture(root)
            r=consume(root,job,sink,120)
            self.assertEqual(seen,[(120+i,p,f,i==0) for i,(p,f) in enumerate(zip(pk,frames))])
            self.assertEqual(r['gop'],1)
    def test_ordered_io_worker_report_not_shadowed(self):
        with tempfile.TemporaryDirectory() as d,patch('persistent_handoff.FRAME',12):
            root=Path(d);job,sink,seen,frames,pk=self.fixture(root)
            job.update(stream_ordered_io=True,lane=dict(route='rolling-sm70',cpu=0))
            p=root/'encoded'/'report.json';r=json.loads(p.read_text());c=r['context']
            c.update(job_id=digest(job),stream_ordered_io=True,ordered_io=dict(context_destroyed=True,pinned_host_bytes=3133440,upload_bytes=100,uploads=2,memsets=1,done_waits=1),
                     device=dict(context_destroyed=True,cleanup_errors=[],ac=1,upload_bytes=100,frame_epoch=dict(published=8,last_epoch=7,active=None,rolling_inter=7)))
            p.write_text(json.dumps(r));(root/'result.json').write_text(json.dumps(dict(job_id=digest(job),report_sha256=digest_file(p),start_ns=1,end_ns=2)))
            consume(root,job,sink,120)
            self.assertEqual(len(seen),8)
            self.assertEqual(json.loads((sink.out/'gop-00001.json').read_text())['report'],r)
    def test_whole_stream_timing(self):
        t=Timing()
        for i in range(360):
            t.admit(i,b'x'*1000,900)
            start=(i//120)*120
            slots=[start]*8
            for j in range(3):slots[j]=max(start,i-j)
            t.commit(i,slots)
        self.assertEqual(t.n,360)
        self.assertLessEqual(t.peak_pool,10)
        self.assertLessEqual(t.peak_bits,12000000)
    def test_long_timeout_scope(self):
        self.assertEqual(PanelHost(None,timeout=3000,scoped_long_frames=360).timeout,3000)
        for n,t in ((None,901),(240,2101),(120,900)):
            with self.assertRaises(ValueError):PanelHost(None,timeout=t,scoped_long_frames=n)
    def test_per_frame_corruption(self):
        with tempfile.TemporaryDirectory() as d,patch('persistent_handoff.FRAME',12):
            root=Path(d);job,sink,seen,_,_=self.fixture(root,True)
            with self.assertRaisesRegex(ValueError,'per-frame proof'):consume(root,job,sink,120)
            self.assertEqual(len(seen),3)
if __name__=='__main__':unittest.main()
