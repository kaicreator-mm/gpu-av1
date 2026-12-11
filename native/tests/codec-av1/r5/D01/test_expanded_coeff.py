import os,random,unittest
from pathlib import Path
from types import SimpleNamespace
from expanded_residual import expanded_scope
from expanded_coeff import ExpandedCoeff,expanded_cost_scope
from persistent_cost import bits
class Expanded(unittest.TestCase):
    def test_exact_rows_cost(self):
        import encode_cli
        from encode_cli import NativeCPU
        from codec_aligned import codec
        from rolling_refs import selected_header
        from wide_quantizer import adapter,private_module
        from wide_reference import INTERNAL
        root=Path(__file__).parent
        ap=private_module(SimpleNamespace(__file__=str(root/'research/g06f/f01/adaptive_partition.py')),'expanded_cost_partition')
        Native,_,_,encoder=adapter(8,NativeCPU,codec.prior,selected_header,ap.encode_frame)
        native=Native(Path(os.environ['D01_NATIVE']),INTERNAL,max_frames=4,qindex=8,lane_cpu=3)
        spec=Path(os.environ['D01_SPEC']);rng=random.Random(181)
        with expanded_scope(native,encoder,spec,Path(os.environ['D01_PROJECTION']),32,255,inter=True):
            a=encoder.__globals__;e=ExpandedCoeff(os.environ['D01_EXPANDED_COEFF'],a,spec);cases=0
            bridge=os.environ.get('D01_COST_BRIDGE');f=ExpandedCoeff(os.environ['D01_EXPANDED_COEFF'],a,spec,bridge=bridge) if bridge else None
            for n,p in ((16,1),(32,0),(32,1),(64,0)):
                for inter in (False,True):
                    for end in (0,1,5,16,17,31,32):
                        for rep in range(4):
                            v=[0]*min(n,32)**2;scan=e.scans[n]
                            for j in range(end):v[scan[j]]=rng.randint(-255,255)
                            if end:v[scan[end-1]]=255 if rep%2 else -255
                            prof=a['profile'](n,p,[(rep,rep%3)],[(rep,rep%3)],inter)
                            ref,ctx=e.original(v,p,0,0,0,prof);rows,c=e.rows(v,p,0,0,0,prof);z=e.numeric(v,p,prof)
                            self.assertEqual(rows,ref);self.assertEqual(ctx,c);self.assertEqual((z.cul,z.dc,z.symbols),(*ctx,len(ref)));self.assertEqual(bits(z.bits),bits(e.original_rate(ref)));cases+=1
                            if f:
                                w=f.numeric(v,p,prof);self.assertEqual((bits(w.bits),w.symbols,w.cul,w.dc),(bits(z.bits),z.symbols,z.cul,z.dc))
                                bad=v.copy();bad[scan[-1]]=256
                                with self.assertRaises(ValueError):f.numeric(bad,p,prof)
            self.assertEqual(cases,224);print('exact expanded rows and binary64 cost',cases,e.stats,flush=True)
            with expanded_cost_scope(os.environ['D01_EXPANDED_COEFF'],encoder,spec,bridge=bridge) as lazy:
                prof=a['profile'](32,0,[(0,0)],[(0,0)],True)
                vs=[]
                for j in range(4):
                    v=[0]*1024;v[e.scans[32][31]]=255-j;vs.append(v)
                rows=[a['tx_rows'](v,0,0,0,0,prof)[0] for v in vs]
                for v,r in zip(vs,rows):
                    self.assertEqual(bits(a['rate'](r)),bits(e.original_rate(e.original(v,0,0,0,0,prof)[0])))
                self.assertEqual(list(rows[0]),e.original(vs[0],0,0,0,0,prof)[0])
                self.assertEqual(list(rows[0]),e.original(vs[0],0,0,0,0,prof)[0])
                result=lazy.finish();self.assertEqual(result['expanded_calls'],1);self.assertEqual(result['cost_calls'],4)
            self.assertIs(a['tx_rows'],e.original)
