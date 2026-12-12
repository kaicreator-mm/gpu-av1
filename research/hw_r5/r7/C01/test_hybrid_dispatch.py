import unittest
from types import SimpleNamespace
from pathlib import Path
import os
import ac_wire as ac
from candidate_frontier import Request
from motion_frontier import prepare
from score_scheduler import Dispatch,GPU_RESIDENT
from test_deferred_motion_wave import Resident,Provider,result
from hybrid_dispatch import HybridDispatch,cpu_groups
def requests(root):
    out=[]
    for trial in range(2):
        for p,n in ((0,root),(1,root//2),(2,root//2)):
            v=[0]*min(n,32)**2;v[ac.scan_for(n)[1]]=1
            out.append(Request(1,0,0,p,3+p,n,208,bytes([100+p])*n*n,
                bytes([98+trial])*n*n,(tuple(v),),(root,(trial*16,0),trial),0))
    return tuple(out)
class Backend(Provider):
    def __init__(self):
        super().__init__();self.poisoned=False
    def poison(self):self.poisoned=True
def cpu(_,req):
    return result(SimpleNamespace(requests=req))
class Tests(unittest.TestCase):
    def make(self):
        p=Backend();g=SimpleNamespace(native=None,source_frame=Resident())
        return HybridDispatch(g,prepare,ac.scan_for,ac.validate_coeff,resident_provider=p,cpu=cpu),p
    def test_mixed(self):
        h,p=self.make();req=requests(32)
        batch=Dispatch(GPU_RESIDENT,req,prepare(req,ac.scan_for,ac.validate_coeff,h.gpu.source_frame))
        tok=h.enqueue(batch)
        self.assertEqual(len(p.batch.requests),2)
        self.assertEqual(p.collects,0)
        self.assertEqual(h.collect(tok),result(batch))
        self.assertEqual(h.stats["cpu_groups"],4);self.assertEqual(h.stats["gpu_groups"],2)
        self.assertEqual(h.stats["mixed"],1)
    def test_gpu_only(self):
        h,p=self.make();req=requests(64);batch=Dispatch(GPU_RESIDENT,req,prepare(req,ac.scan_for,ac.validate_coeff,h.gpu.source_frame))
        tok=h.enqueue(batch);self.assertIs(p.batch.packed,batch.packed)
        self.assertEqual(h.collect(tok),result(batch));self.assertEqual(h.stats["gpu_only"],1)
    def test_cpu_only(self):
        h,p=self.make();req=tuple(r for r in requests(32) if r.size==16)
        batch=Dispatch(GPU_RESIDENT,req,prepare(req,ac.scan_for,ac.validate_coeff,h.gpu.source_frame))
        tok=h.enqueue(batch);self.assertEqual(p.enqueues,0)
        self.assertEqual(h.collect(tok),result(batch));self.assertEqual(h.stats["cpu_only"],1)
    def test_cpu_failure(self):
        h,p=self.make();req=requests(32)
        batch=Dispatch(GPU_RESIDENT,req,prepare(req,ac.scan_for,ac.validate_coeff,h.gpu.source_frame))
        tok=h.enqueue(batch)
        def fail(*a):raise RuntimeError("CPU error")
        h.cpu=fail
        with self.assertRaises(RuntimeError):h.collect(tok)
        self.assertTrue(p.poisoned);self.assertIsNotNone(h.pending);self.assertEqual(p.collects,0)
    def test_actual_native(self):
        path=os.environ.get("R7_TEST_NATIVE")
        if not path:self.skipTest("actual native pin required")
        from backend import NativeCPU
        native=NativeCPU(Path(path),(640,384),max_frames=4,qindex=208,hardware_mode="reference",lane_cpu=15)
        req=tuple(r for r in requests(32) if r.size==16)
        got=cpu_groups(native,req)
        for r,group in zip(req,got):
            ref=native.candidates([dict(size=r.size,qindex=r.qindex,ordinal=r.ordinal,coeff=list(v),prediction=list(r.pred)) for v in r.vectors])
            self.assertEqual(len(group),len(ref))
            for x,y in zip(group,ref):
                self.assertEqual(x["status"],y["status"])
                if x["status"]=="OK":
                    self.assertEqual(x["recon"],y["recon"])
                    self.assertEqual(x["sse"],sum((a-b)**2 for a,b in zip(r.src,y["recon"])))
if __name__=="__main__":unittest.main()
