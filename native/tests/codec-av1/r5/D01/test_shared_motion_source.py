import unittest
from types import SimpleNamespace
from unittest.mock import patch
from hashlib import sha256
import encode_cli
from partition_motion_gpu import PartitionMotionGPU
from resident_source import SourceFrame
from wide_rolling import verify_motion
from test_gpu_av1_file_cli import FileTests
from gpu_av1_cli import read_config,execute_scoped

class Driver:
    def __init__(self):self.reserves=[];self.uploads=[]
    def function(self,n):return n
    def scratch_bound(self,*args):return 0
    def reserve(self,sizes):
        self.reserves.append(sizes);return [object() for _ in sizes]
    def upload(self,p,b):self.uploads.append((p,b));raise RuntimeError('reference upload witness')

class Shared(unittest.TestCase):
    def test_alias_and_epoch(self):
        g=(1920,1088);n=g[0]*g[1]*3//2
        a=bytes(n);r=bytes([1])*n;d=Driver();f=SourceFrame(g)
        o=SimpleNamespace(native=SimpleNamespace(geometry=g),d=d,source_frame=f,source_ptr=object(),epoch=SimpleNamespace(active=(1,0),reference_digest=sha256(r).digest()))
        m=PartitionMotionGPU(o,fractional=True,shared_source=True);m.allocate()
        self.assertIs(m.ps[0],o.source_ptr);self.assertEqual(d.reserves,[list(m.sizes[1:])]);self.assertEqual(m.sizes[0],0)
        with self.assertRaisesRegex(RuntimeError,'source epoch/identity'):m.search(a,r,0,0,64,16)
        self.assertEqual(d.uploads,[])
        f.begin(0,a,lambda x:None)
        with self.assertRaisesRegex(RuntimeError,'source epoch/identity'):m.search(a,r,0,0,64,16)
        f.finish(0);f.begin(1,a,lambda x:None)
        with self.assertRaisesRegex(RuntimeError,'source epoch/identity'):m.search(bytes(bytearray(a)),r,0,0,64,16)
        self.assertEqual(d.uploads,[])
        with self.assertRaisesRegex(RuntimeError,'reference upload witness'):m.search(a,r,0,0,64,16)
        self.assertEqual(d.uploads,[(m.ps[1],r)])
    def test_motion_accounting(self):
        n=3133440;i=7;count=2550*i
        d=dict(partition_motion_gpu=dict(frames=i,searches=2400*i,computed_blocks=count,launches=10*i,active=False,upload_bytes=n*i,download_bytes=count*12,shared_source=True,shared_source_frames=i,shared_source_bytes_avoided=n*i,fractional=dict(frames=i,searches=2400*i,computed_blocks=2400*i,launches=5*i,download_bytes=count*(24+6144))),resident_source=dict(uploads=i+1,capacity=n))
        self.assertEqual(verify_motion(d,i,True)['motion_upload_bytes'],n*i)
        with self.assertRaisesRegex(ValueError,'motion source identity'):verify_motion(d,i)
        d['partition_motion_gpu']['shared_source_bytes_avoided']+=1
        with self.assertRaisesRegex(ValueError,'shared motion source proof'):verify_motion(d,i,True)
class Manifest(FileTests):
    def test_shared_requires_resident(self):
        self.c.update(gop=120,route='rolling-motion',batch_score=True,shared_source=True)
        with self.assertRaisesRegex(ValueError,'shared source scope'):read_config(self.manifest,self.write())
        self.c['resident_score']=True;c=read_config(self.manifest,self.write())
        with patch('gpu_av1_cli.pin_files',return_value={}),patch('os.sched_getaffinity',return_value={0}),patch.dict('os.environ',{'OMP_NUM_THREADS':'1'}),patch('wide_pipeline_entry.execute',return_value={'ok':True}) as fn:
            execute_scoped(c,self.root/'result',authorize=lambda _:True)
            self.assertIs(fn.call_args.kwargs['shared_source'],True)
