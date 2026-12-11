import ctypes as C
import hashlib
import struct
import unittest
from types import SimpleNamespace
from projection_prepare import fast_portfolio

class Coeff(C.Structure):
    _fields_=[('tx_size',C.c_uint16),('eob',C.c_uint16),('scan',C.c_int16*16)]
P=C.c_void_p;U=C.c_uint32
class Request(C.Structure):
    _fields_=[('n',U),('qindex',U),('ordinal',U),('source',P),('prediction',P)]
class Response(C.Structure):
    _fields_=[('coeff',Coeff),('ordinal',U),('status',U),('sse',C.c_int32),('recon',P),('capacity',C.c_size_t)]
class Desc(C.Structure):
    _fields_=[(k,C.c_int32) for k in ('n','q','ordinal','plane','x','y','dx16','dy16')]
def key(p,x,y,n,pred):return (p,x,y,n,hashlib.sha256(pred).hexdigest())
wire=SimpleNamespace(Coeff=Coeff,Request=Request,Response=Response,Desc=Desc,P=P,key=key)

def sse(n,a,b):return sum((x-y)**2 for x,y in zip(a,b))

class Fixture:
    def __init__(self,resident=False):
        self.resident=resident;self.vectors=[(0,0),(16,-32)];self.q=208;self.handle=None
        self.stats=dict(waves=0,ready=0,rejects=0);self.digest=hashlib.sha256();self.calls=[];self.bad=None
        self.ac=SimpleNamespace(scan_for=lambda n:range(16),validate_coeff=lambda v,n:None)
    def run(self,h,inputs,*args):
        if self.resident:desc,out,count=args
        else:out,count=args;desc=None
        rows=[]
        for i in range(count):
            n=inputs[i].n;s=C.string_at(inputs[i].source,n*n);p=C.string_at(inputs[i].prediction,n*n)
            assert inputs[i].qindex==208 and inputs[i].ordinal==i and out[i].capacity==n*n
            z=out[i];z.ordinal=i;z.coeff.tx_size=n;z.sse=sse(n,s,p);C.memmove(z.recon,p,n*n)
            if self.bad=='sse':z.sse+=1
            if self.bad=='ordinal':z.ordinal+=1
            if self.bad=='reject':z.status=1;z.sse=-1
            rows.append((n,s,p,tuple(getattr(desc[i],k) for k,_ in Desc._fields_) if desc is not None else None))
        self.calls.append(rows);return int(self.bad=='run')

class PrepareTest(unittest.TestCase):
    def make(self,resident=False):
        self.native_calls=[]
        def check(n,s,p):self.native_calls.append((n,s,p));return sse(n,s,p)
        return fast_portfolio(Fixture,SimpleNamespace(byte_sse=check),wire)(resident)
    def blocks(self,size=32):
        n=size*size*3//2
        s=bytes(i%256 for i in range(n));return [(s,bytes(n)),(s,bytes([7])*n)]
    def test_exact_digest_and_buffers_reused(self):
        f=self.make();blocks=self.blocks();f.prepare(2,3,32,blocks)
        first=f._d01_buffers;self.assertEqual(len(f.current),6);self.assertEqual(len(self.native_calls),6)
        h=hashlib.sha256();expected={};i=0
        for s,pred in blocks:
            off=0
            for plane,n in enumerate((32,16,16)):
                end=off+n*n;src,pr=s[off:end],pred[off:end];off=end;k=key(plane,2,3,n,pr);err=sse(n,src,pr)
                coeff=Coeff();coeff.tx_size=n;h.update(repr(k).encode());h.update(struct.pack('<IIi',i,0,err));h.update(bytes(coeff));h.update(pr)
                expected[k]=(src,pr,([0]*(min(n,32)**2),pr,err));i+=1
        self.assertEqual(f.current,expected);self.assertEqual(f.digest.hexdigest(),h.hexdigest())
        f.prepare(2,3,32,[blocks[0]]);self.assertIs(f._d01_buffers,first);self.assertEqual(len(f.current),3);self.assertEqual(f.stats['ready'],9)
        self.assertEqual(expected[key(0,2,3,32,bytes(1024))][2][1],bytes(1024))
    def test_resident_descriptors_and_duplicates(self):
        f=self.make(True);b=self.blocks();f.prepare(2,3,32,b)
        self.assertEqual(f.calls[-1][3][3],(32,208,3,0,64,96,-64,32))
        self.assertEqual(f.calls[-1][4][3],(16,208,4,1,32,48,-32,16))
        f.prepare(2,3,32,[b[0],b[0]]);self.assertEqual(len(f.current),3)
    def test_malformed_provider_fails(self):
        for fault,msg in (('sse','returned SSE'),('ordinal','returned identity'),('run','provider failed')):
            f=self.make();f.bad=fault
            with self.assertRaisesRegex(ValueError,msg):f.prepare(0,0,32,self.blocks())
    def test_rejection_and_capacity(self):
        f=self.make();f.bad='reject';f.prepare(0,0,64,self.blocks(64))
        self.assertEqual(f.stats['rejects'],6);self.assertTrue(all(v[2] is None for v in f.current.values()));self.assertFalse(self.native_calls)
        f.bad=None;f.prepare(0,0,32,self.blocks());self.assertEqual(len(self.native_calls),6)
    def test_requires_native_sse(self):
        with self.assertRaisesRegex(ValueError,'native byte SSE'):fast_portfolio(Fixture,object(),wire)
if __name__=='__main__':unittest.main()
