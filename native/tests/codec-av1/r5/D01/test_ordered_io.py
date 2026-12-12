import ctypes as C
import unittest
from types import SimpleNamespace
from persistent_stream_io import OrderedIO
class Ordered(unittest.TestCase):
    def test_staging_lifetime_and_stream_order(self):
        log=[];stream=object();done=object();other=object();p=object()
        d=SimpleNamespace(transfer_bound=lambda p,n:log.append(('bound',n)),event_sync=lambda e:log.append(('wait',e)),context_destroyed=True,cleanup_errors=[])
        class IO:
            def __init__(self,d):d.pinned_buffers=[]
            def pin(self,n):self.buf=C.create_string_buffer(n);return self.buf
            def h2d(self,p,b,n,s):log.append(('upload',bytes(b[:n]),s))
            def memset(self,p,v,n,s):log.append(('sentinel',v,n,s))
        a=OrderedIO(SimpleNamespace(d=d,stream=stream,done=done),IO,lambda s:log.append(('sync',s)))
        d.upload(p,b'abc');d.memset(p,255,3);d.event_sync(other);d.upload(p,b'def');d.event_sync(done);d.upload(p,b'ghi');d.event_sync(done)
        self.assertEqual([x for x in log if x[0]!='bound'],[('upload',b'abc',stream),('sentinel',255,3,stream),('wait',other),('sync',stream),('upload',b'def',stream),('wait',done),('upload',b'ghi',stream),('wait',done)])
        self.assertEqual(a.finish()['upload_bytes'],9);self.assertEqual(a.stats['staging_waits'],1)
        with self.assertRaises(ValueError):d.upload(p,bytearray(b'a'))
        with self.assertRaises(ValueError):d.memset(p,0,1)
