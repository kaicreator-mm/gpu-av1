import os,random,unittest
from pathlib import Path
from types import SimpleNamespace
from expanded_residual import expanded_scope
from expanded_coeff import ExpandedCoeff
from persistent_cost import bits
from frequency64_portfolio import vectors
class Frequency(unittest.TestCase):
    def test_exact_rows(self):
        import encode_cli
        from encode_cli import NativeCPU
        from codec_aligned import codec
        from rolling_refs import selected_header
        from wide_quantizer import adapter,private_module
        from wide_reference import INTERNAL
        ap=private_module(SimpleNamespace(__file__=str(Path(__file__).parent/'research/g06f/f01/adaptive_partition.py')),'frequency64_test')
        Native,_,_,encoder=adapter(8,NativeCPU,codec.prior,selected_header,ap.encode_frame)
        native=Native(Path(os.environ['D01_NATIVE']),INTERNAL,max_frames=4,qindex=8,lane_cpu=3)
        spec=Path(os.environ['D01_SPEC']);rng=random.Random(64)
        with expanded_scope(native,encoder,spec,Path(os.environ['D01_PROJECT64']),64,255):
            a=encoder.__globals__;e=ExpandedCoeff(os.environ['D01_COEFF64'],a,spec,prefix=64)
            cases=0
            for n,p in ((16,1),(32,0),(32,1),(64,0)):
                for end in (0,1,32,33,48,63,64):
                    for rep in range(4):
                        v=[0]*min(n,32)**2;scan=e.scans[n]
                        for j in range(end):v[scan[j]]=rng.randint(-255,255)
                        if end:v[scan[end-1]]=255
                        prof=a['profile'](n,p,[(rep,rep%3)],[(rep,rep%3)],False)
                        ref,ctx=e.original(v,p,0,0,0,prof);rows,c=e.rows(v,p,0,0,0,prof);z=e.numeric(v,p,prof)
                        self.assertEqual(rows,ref);self.assertEqual(ctx,c);self.assertEqual((z.cul,z.dc,z.symbols),(*ctx,len(ref)));self.assertEqual(bits(z.bits),bits(e.original_rate(ref)))
                        dc,vs=vectors(v,n,v[0],scan)
                        self.assertEqual(dc[0],v[0]);self.assertLessEqual(len(vs),2)
                        if vs:self.assertEqual(vs[-1],v)
                        cases+=1
            self.assertEqual(cases,112);print('frequency64 exact rows and binary64 costs',cases,e.stats,flush=True)
