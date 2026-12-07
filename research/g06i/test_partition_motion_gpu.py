"""Emulated transport/epoch tests; physical numerical parity is separate."""
import struct,unittest
from unittest.mock import patch
from types import SimpleNamespace
from hashlib import sha256
from test_fractional_batch_units import FakeDevice
from resource_contract import FrameEpoch
from partition_motion_gpu import PartitionMotionGPU,locations,CHUNK
from partition_mv import legal
G=(1920,1088);N=G[0]*G[1]*3//2
class MotionDevice(FakeDevice):
    def invoke(self,f,g,b,args,stream):
        super().invoke(f,g,b,args,stream)
        if f=="partition_reduce16":
            _,out,first=[x.value for x in args]
            data=bytearray(self.content.get(out,bytes(self.buffers[out])))
            for i,(x,y,n) in enumerate(tuple(locations(G))[first:first+g],first):
                v=next(v for v in ((-16,0),(0,-16),(0,16),(16,0)) if legal(v,x,y,n,G,16))
                struct.pack_into("<iii",data,i*12,*v,0)
            self.content[out]=bytes(data)
        if f=="partition_refine16":
            _,_,seed,out,pix,w,h,visible,first=[x.value for x in args]
            data=bytearray(self.content.get(out,bytes(self.buffers[out])))
            pixels=bytearray(self.content[pix])
            from partition_mv import native_candidate
            for i,(x,y,n) in enumerate(tuple(locations(G))[first:first+g],first):
                sy,sx,se=struct.unpack_from("<iii",self.content[seed],12*i)
                if (y//2+1)*64>visible:row=(0,0,0,0,-1,-1)
                else:
                    if not native_candidate((sy,sx),x,y,n,G,16,visible,True):sy=sx=0
                    # Emulated transport only, integer or zero result.
                    row=(sy,sx,sy,sx,0,0)
                    if i==0:row=(sy,sx,0,4,0,0);pixels[:6144]=bytes([9])*6144
                struct.pack_into("<6i",data,i*24,*row)
            self.content[out]=bytes(data);self.content[pix]=bytes(pixels)

class Tests(unittest.TestCase):
    def setUp(self):
        self.raw=bytes(N);self.ref=bytes([7])*N
        self.o=SimpleNamespace(native=SimpleNamespace(geometry=G),d=MotionDevice(b""),stream="s",done="e",epoch=FrameEpoch(N,4))
        self.m=PartitionMotionGPU(self.o);self.m.allocate()
        self.o.epoch.begin(0,True,None);self.m.publish(0);self.o.epoch.publish(0,self.ref)
        self.o.epoch.begin(1,False,self.ref)
    def test_mapping(self):
        b=tuple(locations(G));self.assertEqual(len(b),2550);self.assertEqual(len(set(b)),2550);self.assertEqual(b[:5],((0,0,64),(0,0,32),(1,0,32),(0,1,32),(1,1,32)))
        self.assertEqual(b[-1],(59,33,32));self.assertEqual(CHUNK,510)
    def test_batch_and_epoch(self):
        for x,y,n in ((0,0,64),(59,33,32),(2,2,32)):
            v,e=self.m.search(self.raw,self.ref,x,y,n,16);self.assertTrue(legal(v,x,y,n,G,16));self.assertEqual(e,0)
        self.assertEqual(self.m.stats["launches"],10);self.assertEqual(len(self.o.d.uploads),2);self.assertEqual(self.m.stats["searches"],3)
        with self.assertRaisesRegex(RuntimeError,"stale motion pair"):self.m.search(bytes(bytearray(self.raw)),self.ref,0,0,64,16)
        self.m.publish(1);self.o.epoch.publish(1,self.raw);self.assertFalse(self.m.report()["active"])
        self.o.epoch.begin(2,False,self.raw);self.m.search(self.ref,self.raw,0,0,64,16);self.assertEqual(self.m.stats["frames"],2)
    def test_radius_and_reference(self):
        with self.assertRaisesRegex(RuntimeError,"epoch/radius"):self.m.search(self.raw,self.ref,0,0,64,32)
        with self.assertRaisesRegex(RuntimeError,"digest"):self.m.search(self.raw,self.raw,0,0,64,16)
        with self.assertRaisesRegex(RuntimeError,"missing"):self.m.publish(1)
    def test_fractional_batch(self):
        with patch.dict("os.environ",{"GPU_AV1_EXPERIMENTAL_PARTITION_FRACTIONAL":"1"}):
            self.m=PartitionMotionGPU(self.o);self.m.allocate()
        v,_=self.m.search(self.raw,self.ref,0,0,64,16)
        pred={};scores={}
        got=self.m.refine(self.raw,self.ref,G,0,0,64,v,16,1080,pred,scores)
        self.assertEqual(got,(0,4));self.assertEqual(scores,{v:0,got:0})
        self.assertEqual(pred[got],(bytes([9])*4096,bytes([9])*1024,bytes([9])*1024))
        self.assertEqual(self.m.frac_stats["computed_blocks"],2400)
        self.assertEqual(self.m.frac_stats["launches"],5);self.assertEqual(len(self.o.d.uploads),2)
        with self.assertRaisesRegex(RuntimeError,"fractional seed"):self.m.refine(self.raw,self.ref,G,0,0,64,(0,0),16,1080,{}, {})
        self.m.publish(1);self.assertIsNone(self.m.refined)
    def test_invalid_result(self):
        self.o.d.download=lambda *a:bytes(self.m.sizes[3])
        with self.assertRaisesRegex(RuntimeError,"result domain"):self.m.search(self.raw,self.ref,0,0,64,16)
        self.assertIsNone(self.m.table)
if __name__=="__main__":unittest.main(verbosity=2)
