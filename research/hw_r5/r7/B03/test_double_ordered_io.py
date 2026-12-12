import unittest
from types import SimpleNamespace
from test_staging_pair import Device,IO
from double_ordered_io import DoubleOrderedIO
class FakeIO(IO):
    def memset(self,p,v,n,stream):self.d.sentinels.append((p,v,n,stream))
class FakeDevice(Device):
    def __init__(self):
        super().__init__();self.done=object();self.sentinels=[]
    def event_sync(self,e):
        if e is self.done:self.waits.append(e)
        else:super().event_sync(e)
class Test(unittest.TestCase):
    def test_provider_contract(self):
        d=FakeDevice();o=DoubleOrderedIO(SimpleNamespace(d=d,stream=1,done=d.done),FakeIO)
        d.upload(1,b"abc");d.upload(2,b"def")
        self.assertEqual(d.waits,[])
        d.memset(3,255,6);d.event_sync(d.done)
        self.assertEqual(len(d.waits),3)
        self.assertEqual(d.sentinels,[(3,255,6,1)])
        d.upload(1,b"ghi");d.event_sync(d.done)
        d.context_destroyed=True
        s=o.finish();self.assertEqual(s["uploads"],3);self.assertEqual(s["done_waits"],2)
        self.assertEqual(s["staging_waits"],0);self.assertEqual(s["peak_pending"],2)
    def test_failed_wait(self):
        d=FakeDevice();o=DoubleOrderedIO(SimpleNamespace(d=d,stream=1,done=d.done),FakeIO)
        d.upload(1,b"a")
        def fail(e):raise RuntimeError("completion")
        o.original_wait=fail
        with self.assertRaises(RuntimeError):d.event_sync(d.done)
        with self.assertRaises(ValueError):d.upload(1,b"b")
        self.assertTrue(o.pair.slots[0]["pending"])
if __name__=="__main__":unittest.main()
