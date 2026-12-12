"""Actual AdaptiveGPU.adaptive_anchor wrapper without a CUDA context."""
import os,json,unittest
from pathlib import Path
from unittest.mock import patch
from types import SimpleNamespace
from codec_aligned import NativeCPU
from adaptive_gpu import AdaptiveGPU
import adaptive_partition as ap
from persistent_cost import cost_scope
from packed_anchor_adapter import packed_scope
from dc_prepare import candidate_scope
import _r8_dc_threshold as ext
from hashlib import sha256

class Tests(unittest.TestCase):
    def test_real_bound_method(self):
        m=json.loads(Path(os.environ["R7_TEMPLATE"]).read_text())
        p=json.loads(Path(os.environ["R7_ANCHOR_PLAN"]).read_text())["packed"]
        lib=Path(ext.__file__).resolve();pin=dict(path=str(lib),sha256=sha256(lib.read_bytes()).hexdigest())
        with patch.dict(os.environ,{"GPU_AV1_CPU_PROJECTION":"avx2"}):
            n=NativeCPU(Path(m["assets"]["native"]["path"]),(1920,1088),max_frames=4,qindex=208,lane_cpu=15)
        n.d01_byte_pixels=True
        g=object.__new__(AdaptiveGPU)
        g.native=n;g.failed=g.closed=False;g.metrics={"dc":0}
        errors=[]
        g.transaction=SimpleNamespace(poison=lambda:errors.append("poison"))
        import ac_wire
        g.wave=SimpleNamespace(validate=ac_wire.validate_coeff)
        with open(m["source"],"rb") as f:
            src=f.read(4096);f.seek(1920*1080*3//2);pred=f.read(4096)
        with packed_scope(n,ap.ac,p["path"],p["sha256"]) as anchor,cost_scope(m["cost_pin"],ap.encode_frame,g):
            args=(g,src,pred,64,0,0,0,1,n.blocks_per_frame,None,True)
            baseline=ap.prepare_candidates(*args)
            with candidate_scope(ap.encode_frame,n,pin,"avx2") as table:
                result=ap.prepare_candidates(*args)
                self.assertEqual(baseline,result)
                self.assertEqual(table.finish()["pairs"],1)
                self.assertEqual(g.metrics["dc"],2)
                self.assertFalse(errors)
                fake=SimpleNamespace(native=n,d01_byte_pixels=True,adaptive_anchor=lambda *a:None)
                with self.assertRaises(ValueError):ap.prepare_candidates(fake,*args[1:])
                self.assertEqual(g.metrics["dc"],2)
                g.failed=True
                with self.assertRaisesRegex(RuntimeError,"adaptive GPU session unavailable"):ap.prepare_candidates(*args)
        self.assertEqual(g.metrics["dc"],2)
if __name__=="__main__":unittest.main()
