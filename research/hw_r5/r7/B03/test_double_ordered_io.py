import unittest
from types import SimpleNamespace
from test_staging_pair import Device,IO
from double_ordered_io import DoubleOrderedIO
import ctypes as C
class FakeIO(IO):
    def memset(self,p,v,n,stream):self.d.sentinels.append((p,v,n,stream))
class FakeDevice(Device):
    def __init__(self):
        super().__init__();self.done=object();self.sentinels=[];self.done_snapshot={}
    def record(self,e,stream):
        if e is self.done:self.done_snapshot=dict(self.pending)
        else:super().record(e,stream)
    def event_sync(self,e):
        if e is self.done:
            for key,(host,n,data) in self.done_snapshot.items():
                # Model physical same-stream completion only for work
                # included in the last recorded event.
                assert C.string_at(host,n)==data
                if self.pending.get(key)==(host,n,data):self.pending.pop(key)
            self.waits.append(e)
        else:super().event_sync(e)
class Test(unittest.TestCase):
    def test_provider_contract(self):
        d=FakeDevice();stream=object();o=DoubleOrderedIO(SimpleNamespace(d=d,stream=stream,done=d.done),FakeIO)
        d.upload(1,b"abc");d.upload(2,b"def");self.assertEqual(d.waits,[])
        d.memset(3,255,6);d.record(d.done,stream);d.event_sync(d.done)
        self.assertEqual(d.waits,[d.done])
        self.assertEqual(d.sentinels,[(3,255,6,stream)])
        d.upload(1,b"ghi");d.record(d.done,stream);d.event_sync(d.done)
        d.context_destroyed=True
        s=o.finish();self.assertEqual(s["uploads"],3);self.assertEqual(s["done_waits"],2)
        self.assertEqual(s["staging_waits"],0);self.assertEqual(s["peak_pending"],2)
    def test_later_upload_not_retired(self):
        d=FakeDevice();stream=object();o=DoubleOrderedIO(SimpleNamespace(d=d,stream=stream,done=d.done),FakeIO)
        d.upload(1,b"a");d.record(d.done,stream);d.upload(2,b"b");d.event_sync(d.done)
        self.assertFalse(o.pair.slots[0]["pending"]);self.assertTrue(o.pair.slots[1]["pending"])
        d.record(d.done,stream);d.event_sync(d.done)
        self.assertFalse(any(x["pending"] for x in o.pair.slots))
    def test_failed_wait(self):
        d=FakeDevice();stream=object();o=DoubleOrderedIO(SimpleNamespace(d=d,stream=stream,done=d.done),FakeIO)
        d.upload(1,b"a");d.record(d.done,stream)
        def fail(e):raise RuntimeError("completion")
        o.original_wait=fail
        with self.assertRaises(RuntimeError):d.event_sync(d.done)
        with self.assertRaises(ValueError):d.upload(1,b"b")
        self.assertTrue(o.pair.slots[0]["pending"])
    def test_wrong_stream_and_unrecorded(self):
        for record in (False,True):
            d=FakeDevice();stream=object();o=DoubleOrderedIO(SimpleNamespace(d=d,stream=stream,done=d.done),FakeIO)
            d.upload(1,b"a")
            with self.assertRaises(ValueError):
                if record:d.record(d.done,object())
                else:d.event_sync(d.done)
            self.assertTrue(o.failed);self.assertTrue(o.pair.slots[0]["pending"])
if __name__=="__main__":unittest.main()
