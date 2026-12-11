import os,unittest,random
from pathlib import Path
from types import SimpleNamespace
from expanded_residual import expanded_scope

class Exact(unittest.TestCase):
    def test_actual_anchor_parity(self):
        import encode_cli
        from encode_cli import NativeCPU
        from codec_aligned import codec
        from rolling_refs import selected_header
        from wide_quantizer import adapter,private_module
        from wide_reference import INTERNAL
        root=Path(__file__).parent
        ap=private_module(SimpleNamespace(__file__=str(root/'research/g06f/f01/adaptive_partition.py')),'expanded_anchor_test')
        Native,_,_,encoder=adapter(8,NativeCPU,codec.prior,selected_header,ap.encode_frame)
        n=Native(Path(os.environ['D01_NATIVE']),INTERNAL,max_frames=4,qindex=8,lane_cpu=3)
        spec=Path(os.environ['D01_SPEC']);lib=Path(os.environ['D01_PROJECTION']);fused=Path(os.environ['D01_ANCHOR']);rng=random.Random(183)
        cases=[]
        for size in (16,32,64):
            levels=n.inter_table(size)
            for j in range(12):
                src=list(rng.randbytes(size*size));pred=list(rng.randbytes(size*size))
                if j%3==0:src=[255 if i%2 else 0 for i in range(size*size)]
                a=levels[rng.randrange(len(levels))];b=levels[rng.randrange(len(levels))]
                cases.append((size,src,rng.randrange(256),None,j))
                cases.append((size,src,pred,{a,b,(0,0)},j))
        with expanded_scope(n,encoder,spec,lib,32,255,inter=True):
            ref=[n.adaptive_anchor(*c) for c in cases]
        with expanded_scope(n,encoder,spec,lib,32,255,inter=True,anchor_lib=fused) as stats:
            got=[n.adaptive_anchor(*c) for c in cases]
        self.assertEqual(got,ref);self.assertEqual(stats['projections'],72)
        self.assertEqual(stats['key_anchors'],36);self.assertEqual(stats['inter_anchors'],36)
        print('72 exact DC choice/SSE/recon/expanded AC comparisons',stats,flush=True)
