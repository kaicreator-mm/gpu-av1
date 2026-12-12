import ctypes as C
import unittest
from types import SimpleNamespace
from queued_result_io import QueuedResultIO
class Device:
    def __init__(self):
        self.calls=[];self.context_destroyed=False;self.cleanup_errors=[]
        self.queue=None
    def transfer_bound(self,p,n):assert n>0
    def record(self,e,s):self.calls.append("record")
    def event_sync(self,e):
        if self.queue:
            p,n=self.queue;C.memmove(p,b"x"*n,n);self.queue=None
        self.calls.append("wait")
    def download(self,p,n):self.calls.append("original");return b"y"*n
    def upload(self,*a):pass
    def memset(self,*a):pass
class IO:
    def __init__(self,d):self.d=d;d.pinned_buffers=[]
    def pin(self,n):
        p=C.create_string_buffer(n);self.d.pinned_buffers.append(p);return p
    def h2d(self,*a):self.d.calls.append("h2d")
    def memset(self,*a):self.d.calls.append("memset")
    def d2h(self,p,ptr,n,s):self.d.calls.append("d2h");self.d.queue=(p,n)
class Tests(unittest.TestCase):
    def make(self):
        d=Device();g=SimpleNamespace(d=d,stream=object(),done=object(),motion_trials=True,stage_ns=None,ps=[object(),object()],
            transaction=SimpleNamespace(state="ready",active=None,capacities=(32,32)))
        o=QueuedResultIO(g,IO,lambda *a:None)
        return g,d,o
    def start(self,g,d):
        g.transaction.state="in_flight";g.transaction.active=(1,"resident",8)
        d.upload(g.ps[0],b"abcd");d.memset(g.ps[1],255,8)
        d.record(g.done,g.stream)
    def test_order_and_output(self):
        g,d,o=self.make();self.start(g,d)
        self.assertEqual(d.calls,["h2d","memset","d2h","record"])
        d.event_sync(g.done);self.assertEqual(d.download(g.ps[1],8),b"x"*8)
        g.transaction.state="ready";g.transaction.active=None
        self.assertEqual(d.download(object(),2),b"yy")
        d.context_destroyed=True
        self.assertEqual(o.finish()["queued_downloads"],1)
    def test_early_consume(self):
        g,d,o=self.make();self.start(g,d)
        with self.assertRaises(ValueError):d.download(g.ps[1],8)
        self.assertTrue(o.failed);self.assertIsNotNone(o.result)
    def test_wrong_extent(self):
        g,d,o=self.make();self.start(g,d);d.event_sync(g.done)
        with self.assertRaises(ValueError):d.download(g.ps[1],7)
        self.assertTrue(o.failed)
    def test_wait_failure(self):
        g,d,o=self.make();self.start(g,d)
        def fail(e):raise RuntimeError("event")
        o.original_wait=fail
        with self.assertRaises(RuntimeError):d.event_sync(g.done)
        self.assertTrue(o.failed);self.assertIsNotNone(o.result)
if __name__=="__main__":unittest.main()
