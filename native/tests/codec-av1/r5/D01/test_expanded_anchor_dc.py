import os,unittest,random,time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from expanded_residual import expanded_scope
from expanded_anchor import Anchor32
from expanded_anchor_dc import AnchorDC32
from expanded_fast_dc import eligible

class Exact(unittest.TestCase):
    def test_native_gate(self):
        import encode_cli
        from encode_cli import NativeCPU
        from codec_aligned import codec
        from rolling_refs import selected_header
        from wide_quantizer import adapter,private_module
        from wide_reference import INTERNAL
        root=Path(__file__).parent
        ap=private_module(SimpleNamespace(__file__=str(root/'research/g06f/f01/adaptive_partition.py')),'anchor_dc36_test')
        Native,_,_,encoder=adapter(8,NativeCPU,codec.prior,selected_header,ap.encode_frame)
        n=Native(Path(os.environ['D01_NATIVE']),INTERNAL,max_frames=4,qindex=8,lane_cpu=3)
        spec=Path(os.environ['D01_SPEC']);lib=Path(os.environ['D01_PROJECTION']);fused=Path(os.environ['D01_ANCHOR_DC']);old=Path(os.environ['D01_ANCHOR']);rng=random.Random(36)
        cases=[]
        for size in (16,32,64):
            for j in range(24):
                pred=bytes(rng.randrange(20,236) for _ in range(size*size))
                src=bytes(max(0,min(255,v+rng.randint(-3,3))) for v in pred) if j<12 else rng.randbytes(size*size)
                if j==0:src=bytes(v+6 for v in pred)
                cases.append((size,src,pred,{(0,0)},j))
                if j<4:cases.append((size,src,128,None,j))
        with expanded_scope(n,encoder,spec,lib,32,255,inter=True,anchor_lib=old):
            reference=[n.adaptive_anchor(*c) for c in cases]
        with expanded_scope(n,encoder,spec,lib,32,255,inter=True,anchor_lib=fused):
            self.assertEqual([n.adaptive_anchor(*c) for c in cases],reference)
        with patch('expanded_anchor.Anchor32',AnchorDC32):
            with expanded_scope(n,encoder,spec,lib,32,255,inter=True,anchor_lib=fused) as stats:
                got=[n.adaptive_anchor(*c) for c in cases]
        expected=[]
        for c,r in zip(cases,reference):
            e,q,rec,v=r
            expected.append((e,q,rec,[q]+[0]*(len(v)-1)) if c[3] is not None and eligible(c[0],e) else r)
        self.assertEqual(got,expected)
        self.assertEqual(stats['fused_anchor']['dc36_skipped'],36)
        self.assertEqual(stats['fused_anchor']['projected_inter'],36)
        self.assertEqual(stats['fused_anchor']['avoided_ac_projections'],1116)
        easy=[c for c,r in zip(cases,reference) if c[3] is not None and eligible(c[0],r[0])]
        timings=[]
        for cls,path in ((Anchor32,old),(AnchorDC32,fused),(AnchorDC32,fused),(Anchor32,old)):
            with patch('expanded_anchor.Anchor32',cls):
                with expanded_scope(n,encoder,spec,lib,32,255,inter=True,anchor_lib=path):
                    t=time.monotonic_ns()
                    for _ in range(20):
                        for c in easy:n.adaptive_anchor(*c)
                    timings.append(time.monotonic_ns()-t)
        print('84 exact post-gate anchors; 36 skipped, 36 projected, 12 key; easy-case ABBA ns',timings,flush=True)
