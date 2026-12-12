import ctypes as C
import unittest
from types import SimpleNamespace
from staging_pair import StagingPair
class Device:
    def __init__(self):self.events=[];self.waits=[];self.pending={};self.context_destroyed=False;self.cleanup_errors=[]
    def event(self):
        e=object();self.events.append(e);return e
    def transfer_bound(self,p,n):
        if n>16:raise ValueError("bound")
    def record(self,e,stream):self.pending[e]=self.next
    def event_sync(self,e):
        host,n,expected=self.pending.pop(e);assert C.string_at(host,n)==expected;self.waits.append(e)
class IO:
    def __init__(self,d):self.d=d;d.pinned_buffers=[]
    def pin(self,n):
        b=C.create_string_buffer(n);self.d.pinned_buffers.append(b);return b
    def h2d(self,p,host,n,stream):self.d.next=(host,n,C.string_at(host,n))
class Tests(unittest.TestCase):
    def test_reuse(self):
        d=Device();s=StagingPair(SimpleNamespace(d=d,stream=1),IO)
        s.upload(1,b"aaa");s.upload(1,b"bbb");self.assertEqual(len(d.waits),0)
        s.upload(1,b"ccc");self.assertEqual(len(d.waits),1)
        s.drain();self.assertEqual(len(d.waits),3);d.context_destroyed=True
        self.assertEqual(s.finish()["reuse_waits"],1)
    def test_poison(self):
        d=Device();s=StagingPair(SimpleNamespace(d=d,stream=1),IO)
        s.upload(1,b"a");s.upload(1,b"b")
        def fail(e):raise RuntimeError("event failure")
        d.event_sync=fail
        with self.assertRaises(RuntimeError):s.upload(1,b"c")
        self.assertTrue(s.failed);self.assertTrue(s.slots[0]["pending"])
        with self.assertRaises(ValueError):s.drain()
if __name__=="__main__":unittest.main()
