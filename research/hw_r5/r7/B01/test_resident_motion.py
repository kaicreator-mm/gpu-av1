"""Transport/epoch regression; physical kernel parity is separately recorded."""
import unittest
from types import SimpleNamespace
from unittest.mock import patch
from test_partition_motion_gpu import MotionDevice,G,N
from partition_motion_gpu import PartitionMotionGPU,CHUNK
from resource_contract import FrameEpoch
from resident_motion import ChildReuseMotionGPU,SB_CHUNK

class Device(MotionDevice):
    def __init__(self):
        super().__init__(b"")
        self.score_calls=[]
        self.reduce_calls=[]
    def invoke(self,f,g,b,args,stream):
        if f=="r7_partition_score_children":
            self.score_calls.append((g,args[-1].value))
            return super().invoke("partition_score16",g,b,args,stream)
        if f=="r7_partition_reduce_children":
            first=args[-1].value
            self.reduce_calls.append((g,first))
            from driver import I
            return super().invoke("partition_reduce16",g,b,[*args[:-1],I(5*first)],stream)
        return super().invoke(f,g,b,args,stream)

class Tests(unittest.TestCase):
    def owner(self,device):
        return SimpleNamespace(native=SimpleNamespace(geometry=G),d=device,stream="s",done="e",epoch=FrameEpoch(N,4))
    def setup_pair(self,o,m,ref):
        m.allocate()
        o.epoch.begin(0,True,None);m.publish(0);o.epoch.publish(0,ref)
        o.epoch.begin(1,False,ref)
    def test_same_rows_and_fractional_seed(self):
        raw,ref=bytes(N),bytes([7])*N
        o1,o2=self.owner(MotionDevice(b"")),self.owner(Device())
        a,b=PartitionMotionGPU(o1,fractional=True),ChildReuseMotionGPU(o2,fractional=True)
        for o,m in ((o1,a),(o2,b)):
            self.setup_pair(o,m,ref);m.search(raw,ref,0,0,64,16)
        self.assertEqual(a.table,b.table)
        self.assertEqual(a.refined,b.refined)
        self.assertEqual(a.sizes[2]*4,b.sizes[2]*5)
        self.assertEqual(a.stats,b.stats)
        self.assertEqual(sum(g for g,_ in o2.d.score_calls),510*4*289)
        self.assertEqual(o2.d.reduce_calls,[(CHUNK,i) for i in range(0,510,SB_CHUNK)])
        for o,m in ((o1,a),(o2,b)):
            m.publish(1);o.epoch.publish(1,raw)
            self.assertFalse(m.report()["active"])
    def test_shared_source_and_reference_identity(self):
        raw,ref=bytes(N),bytes([7])*N
        o=self.owner(Device())
        o.source_ptr=o.d.reserve([N])[0]
        o.source_frame=SimpleNamespace(capacity=N,frame=1,pixels=raw,failed=False,retired=False)
        m=ChildReuseMotionGPU(o,shared_source=True,fractional=False)
        self.setup_pair(o,m,ref)
        with self.assertRaisesRegex(RuntimeError,"digest"):m.search(raw,raw,0,0,64,16)
        with self.assertRaisesRegex(RuntimeError,"identity"):m.search(bytes(bytearray(raw)),ref,0,0,64,16)
        m.search(raw,ref,0,0,64,16)
        self.assertEqual(len(o.d.uploads),1)
        self.assertIs(m.ps[0],o.source_ptr)
        with self.assertRaisesRegex(RuntimeError,"stale"):m.search(raw,bytes(bytearray(ref)),0,0,64,16)
        m.publish(1);o.epoch.publish(1,raw)
    def test_bad_result_rejected(self):
        o=self.owner(Device());m=ChildReuseMotionGPU(o,fractional=False)
        raw,ref=bytes(N),bytes([7])*N
        self.setup_pair(o,m,ref)
        o.d.download=lambda *args:bytes(m.sizes[3])
        with self.assertRaisesRegex(RuntimeError,"domain"):m.search(raw,ref,0,0,64,16)
        self.assertIsNone(m.table)
if __name__=="__main__":unittest.main(verbosity=2)
