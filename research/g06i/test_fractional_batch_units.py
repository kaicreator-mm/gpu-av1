"""Host-side batch contract tests with a fake Driver; no device execution."""
import argparse,ctypes as C,struct,sys,unittest
from pathlib import Path
from unittest.mock import patch
from encode_cli import NativeCPU,MotionEncoder
from batch_provider import BatchMotion,pack_vectors,RS,CHUNK,PRED_STRIDE
from driver import D,CAP
import resident_motion
import mv_contract as mv

G=(640,384)
def vectors(g=G,half=True):
    w,h=g;cols=w//64
    k=4 if half else 16
    return [(mv.ZERO,(k if i//cols<h//64-1 else -k,k if i%cols<cols-1 else -k))
            for i in range(cols*(h//64))]

class FakeDevice:
    def __init__(self,cubin):
        self.hardware_profile=dict(schema="hw-r2.cuda.v1",source="test_fixture",physical=False,capabilities=["sm70"],max_threads_per_block=1024)
        self.bytes=0;self.buffers={};self.content={};self.invocations=[];self.uploads=[];self.guards=[]
        self.context_destroyed=False;self.launches=0;self.next=1
    def stream(self):return "stream"
    def event(self):return "event"
    def function(self,n):return n
    def scratch_bound(self,f,g,b):return g*b*4
    def guard_scratch(self,s,extra=0):
        assert self.bytes+s+extra<=CAP
        self.guards.append((self.bytes,s,extra))
    def reserve(self,sizes):
        out=[]
        for n in sizes:
            p=D(self.next);self.next+=1;self.buffers[p.value]=n;self.bytes+=n;out.append(p)
        return out
    def upload(self,p,b):
        assert len(b)<=self.buffers[p.value]
        self.content[p.value]=b;self.uploads.append((p.value,len(b)))
    def memset(self,p,value,n):
        assert n<=self.buffers[p.value]
        self.content[p.value]=bytes([value])*n
    def record(self,*a):pass
    def event_sync(self,*a):pass
    def elapsed(self,p,*a):p._obj.value=0.5
    def invoke(self,f,g,b,args,stream):
        self.launches+=1
        self.invocations.append((f,g,b,[a.value for a in args]))
        if f=="predict_fractional":
            ref,vec,p,w,h,visible,first=[a.value for a in args]
            assert len(self.content[vec])==w//64*(h//64)*8
            buf=bytearray(g*PRED_STRIDE)
            for lane in range(g):
                n=64 if lane%3==0 else 32
                start=lane*PRED_STRIDE
                buf[start:start+n*n]=bytes([(first*6+lane)%251])*(n*n)
            self.content[p]=bytes(buf)
        elif f=="propose":
            assert len(args)==11
            if args[-1].value:assert len(self.content[args[-1].value])==g*PRED_STRIDE
        elif f=="reconstruct":
            assert len(args)==9
            if args[-1].value:assert len(self.content[args[-1].value])==g//2*PRED_STRIDE
    def download(self,p,n):return self.content[p.value][:n]
    def close(self):
        self.context_destroyed=True;return []

class BatchUnits(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.native=NativeCPU(LIB,G,max_frames=8,qindex=160)
    def test_vector_units(self):
        v=vectors()
        raw=pack_vectors(v,G,16,True)
        self.assertEqual(struct.unpack("<120i",raw),tuple(x for _,m in v for x in m))
        for bad in (v[:-1],[(mv.ZERO,(-4,4))]+v[1:],[(mv.ZERO,(3,4))]+v[1:],[(mv.ZERO,mv.ZERO)]+v[1:]):
            with self.assertRaises(RuntimeError):pack_vectors(bad,G,16,True)
        with self.assertRaises(RuntimeError):pack_vectors(v,G,16,False)
        self.assertEqual(len(pack_vectors(vectors(half=False),G,16,False)),480)
    def test_chunked_fractional_protocol(self):
        with patch.object(resident_motion,"Device",FakeDevice):
            b=BatchMotion(b"fake",G,self.native,1,half=True)
            b.pending=True
            data=b.prepare(vectors())
            self.assertEqual(len(data),60*6*3*RS)
            self.assertFalse(b.pending)
            self.assertEqual(len(b.predictions),60*6*PRED_STRIDE)
            for sb in (0,31,32,59):
                for mode in (0,1):
                    for p,n in enumerate((64,32,32)):
                        self.assertEqual(b.prediction(sb,mode,p,n),bytes([(sb*6+mode*3+p)%251])*(n*n))
            calls=b.d.invocations
            self.assertEqual([x[0] for x in calls],["predict_fractional","propose","reconstruct"]*2)
            self.assertEqual([x[1] for x in calls],[192,192,384,168,168,336])
            self.assertEqual([calls[i][3][6] for i in (0,3)],[0,32])
            self.assertEqual([calls[i][3][-2] for i in (2,5)],[160,160])
            self.assertTrue(all(x[3][-1]==b.extra[5].value for x in calls if x[0] in ("propose","reconstruct")))
            self.assertLessEqual(sum(b.sizes)+b.scratch,CAP)
            with self.assertRaises(RuntimeError):b.prediction(60,0,0,64)
            self.assertTrue(b.close()["context_destroyed"])
    def test_integer_protocol(self):
        with patch.object(resident_motion,"Device",FakeDevice):
            b=BatchMotion(b"fake",G,self.native,1)
            b.pending=True;b.prepare(vectors(half=False))
            self.assertEqual([x[0] for x in b.d.invocations],["propose","reconstruct"]*2)
            self.assertTrue(all(x[3][-1]==0 for x in b.d.invocations))
            self.assertIsNone(b.predictions)
            self.assertEqual(len(b.extra),4)
            self.assertTrue(b.close()["context_destroyed"])
    def test_fail_closed(self):
        with patch.object(resident_motion,"Device",FakeDevice):
            b=BatchMotion(b"fake",G,self.native,1,half=True)
            b.pending=True
            with self.assertRaises(RuntimeError):b.prepare(vectors()[:-1])
            self.assertTrue(b.failed)
            self.assertEqual(b.d.invocations,[])
            with self.assertRaises(RuntimeError):b.close()
            self.assertTrue(b.d.context_destroyed)
        class IntegerOnly:
            def prepare(self,c):pass
        with self.assertRaisesRegex(RuntimeError,"half-pel batch backend"):
            MotionEncoder(search_provider=IntegerOnly(),half=True)
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--native",required=True,type=Path)
    LIB=p.parse_args().native;unittest.main(argv=[sys.argv[0]],verbosity=2)
