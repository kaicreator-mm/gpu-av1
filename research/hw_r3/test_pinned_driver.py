"""Mock actual Driver calls: ABI order, pointer ownership and fail-closed cleanup."""
import sys,unittest,ctypes as C
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"g06i"))
import encode_cli
from driver import Device,V,D,ApiError
import async_frontier as af
class Tests(unittest.TestCase):
    def test_pinned_abi_order(self):
        calls=[];storage=[]
        def bind(lib,name,types):
            def call(*a):
                calls.append(name)
                if name=="cuMemHostAlloc":
                    buf=C.create_string_buffer(a[1]);storage.append(buf);a[0]._obj.value=C.addressof(buf)
                if name=="cuMemcpyHtoDAsync_v2":
                    self.assertEqual(C.string_at(a[1],a[2]),b"input");self.assertEqual(a[3].value,9)
                if name=="cuMemcpyDtoHAsync_v2":
                    C.memmove(a[0],b"out",a[2]);self.assertEqual(a[3].value,9)
            return call
        def invoke(f,grid,block,args,stream):
            calls.append("kernel");self.assertEqual((grid,block,stream.value),(2,64,9))
        d=SimpleNamespace(transfer_bound=lambda *a:None,invoke=invoke,record=lambda *a:calls.append("event"),event_sync=lambda *a:calls.append("wait"))
        with patch.object(af.C,"CDLL",return_value=object()),patch.object(af,"bind",side_effect=bind):
            io=af.PinnedDriver(d);s=SimpleNamespace(host_in=io.pin(16),host_out=io.pin(16),ps=(D(1),D(2)),stream=V(9),event=V(10))
            io.enqueue(s,b"input",3,V(11),2)
            self.assertEqual(calls,["cuMemHostAlloc","cuMemHostAlloc","cuMemcpyHtoDAsync_v2","cuMemsetD8Async","kernel","cuMemcpyDtoHAsync_v2","event"])
            self.assertEqual(io.finish(s,3),b"out");self.assertEqual(calls[-1],"wait")
    def test_cleanup(self):
        for bad in ("","sync","freehost","destroy"):
            with self.subTest(failure=bad):
                calls=[]
                def f(name):
                    def call(*a):
                        calls.append(name)
                        if name==bad:raise ApiError(name)
                    return call
                d=object.__new__(Device);d.closed=False;d.ctx=V(1);d.mod=V(2);d.events=[V(3)];d.streams=[V(4)];d.buffers=[(D(5),10)]
                d.pinned_buffers=[(V(6),20),(V(7),20)];d.context_destroyed=False
                d.sync=f("sync");d.pinned_free=f("freehost");d.event_destroy=f("event");d.stream_destroy=f("stream");d.free=f("free");d.unload=f("unload");d.ctx_destroy=f("destroy")
                errors=d.close()
                self.assertEqual(bool(errors),bool(bad));self.assertEqual(d.context_destroyed,bad!="destroy")
                if bad=="sync":
                    self.assertEqual(calls,["sync","destroy"]);self.assertIn("quarantined",errors[-1])
                else:self.assertEqual(calls,["sync","freehost","freehost","event","stream","free","unload","destroy"])
                self.assertEqual(d.close(),errors)
if __name__=="__main__":unittest.main(verbosity=2)
