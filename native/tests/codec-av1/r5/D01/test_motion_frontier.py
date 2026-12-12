import unittest,struct
from dataclasses import replace
from types import SimpleNamespace
import encode_cli
import ac_wire as ac
from candidate_frontier import Request
from motion_frontier import prepare,scheduler_type
from resident_source import SourceFrame
class MotionWave(unittest.TestCase):
    def setUp(self):
        self.f=SourceFrame((1920,1088));self.f.begin(0,bytes(self.f.capacity),lambda _:None);self.f.finish(0)
        self.f.begin(1,bytes(self.f.capacity),lambda _:None)
        self.requests=[]
        for t in range(3):
            for p in range(3):
                n=64 if p==0 else 32;v=[0]*1024;v[1]=1
                self.requests.append(Request(1,0,0,p,1530+p,n,208,bytes(n*n),bytes([t])*n*n,(tuple(v),),trial=(64,(t,0),t),reference_epoch=0))
        self.requests=tuple(self.requests)
    def test_pack_and_identity(self):
        raw,length,tickets=prepare(self.requests,ac.scan_for,ac.validate_coeff,self.f)
        self.assertEqual(len(tickets),9)
        self.assertEqual(length,sum(12+r.size*r.size for r in self.requests))
        for i,t in enumerate(tickets):
            off,local,n,out,source,stride=struct.unpack_from('<6I',raw,24*i)
            self.assertIs(t.request,self.requests[i]);self.assertEqual((local,n,out),(0,1,t.offset))
            self.assertEqual(raw[off+72:off+72+t.request.size*t.request.size],t.request.pred)
        for requests in (self.requests+(self.requests[0],),self.requests[:2]+(replace(self.requests[2],x=1),),self.requests[:3]+(replace(self.requests[3],src=bytes([1])*4096),),self.requests[:3]+(replace(self.requests[3],ordinal=5),),self.requests[:3]+(replace(self.requests[3],trial=(64,(1,0),0)),)):
            with self.assertRaises(RuntimeError):prepare(requests,ac.scan_for,ac.validate_coeff,self.f)
    def test_scheduler_order_and_failure(self):
        Wave=scheduler_type()
        w=Wave('cuda_frontier',ac.scan_for,ac.validate_coeff,resident=self.f,motion_prepare=prepare)
        calls=[]
        def dispatch(batch):
            calls.append(batch)
            return tuple([dict(ordinal=r.ordinal,status='OK',recon=r.pred,sse=0)] for r in batch.requests)
        token=w.execute(self.requests,dispatch)
        self.assertEqual(len(calls),1)
        for r in self.requests:self.assertEqual(w.consume(token,r)[0]['recon'],r.pred)
        self.assertEqual((w.state,w.waves,w.groups,w.peak_groups),('ready',1,9,9))
        token=w.execute(self.requests,dispatch)
        with self.assertRaises(RuntimeError):w.consume(token,self.requests[1])
        self.assertTrue(w.failed)
