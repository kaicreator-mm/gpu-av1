import os,random,unittest,time
from pathlib import Path
import encode_cli
from encode_cli import NativeCPU
from adaptive_partition import encode_frame
from persistent_anchor import Anchor,anchor_scope
from wide_quantizer import adapter
from codec_aligned import codec
from rolling_refs import selected_header
class AnchorTests(unittest.TestCase):
    def test_real_native(self):
        rng=random.Random(91)
        for q in (32,208):
            Native,_,_,encoder=adapter(q,NativeCPU,codec.prior,selected_header,encode_frame)
            n=Native(Path(os.environ['D01_NATIVE_LIB']),(1920,1088),qindex=q,lane_cpu=2)
            n.d01_byte_pixels=True
            for size in (16,32,64):
                cases=[]
                for i in range(24):
                    src=rng.randbytes(size*size);pred=rng.randbytes(size*size) if i%2 else i
                    pairs=set(rng.sample(n.inter_table(size),5))|{(0,0)} if i%2 else None
                    cases.append((size,src,pred,pairs,0))
                t=time.monotonic_ns();expected=[n.adaptive_anchor(*a) for a in cases];old=time.monotonic_ns()-t
                with anchor_scope(True,n,encoder) as fast:
                    t=time.monotonic_ns();got=[n.adaptive_anchor(*a) for a in cases];new=time.monotonic_ns()-t
                    self.assertEqual(fast.finish()['calls'],24)
                self.assertEqual([(e,q,bytes(r),v) for e,q,r,v in expected],got)
                print('ANCHOR',q,size,old,new,flush=True)
            a=Anchor(n,encoder.__globals__['ac'])
            with self.assertRaises(ValueError):a(16,bytes(256),bytes(256),{(12345,0)},0)
            with self.assertRaises(ValueError):a(16,bytes(256),0,None,0)
