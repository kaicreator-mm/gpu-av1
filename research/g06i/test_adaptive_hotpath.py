"""Hot-path optimization contract: strict sparse validation, pixel parity."""
import argparse,random,sys,unittest
from pathlib import Path
from encode_cli import NativeCPU
import ac_wire as ac,dc_wire as dc
class Units(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.n=NativeCPU(LIB,(192,256),qindex=160)
    def test_sparse_validation(self):
        rng=random.Random(42)
        def reference(v,n):
            scan=ac.scan_for(n);positions=set(scan)
            return len(v)==min(n,32)**2 and all(type(x) is int for x in v) and abs(v[0])<=ac.DC_ABS_MAX and all(abs(v[p])<=ac.AC_ABS_MAX for p in scan[1:]) and all(x==0 for i,x in enumerate(v) if i not in positions)
        for n in (16,32,64):
            scan=ac.scan_for(n);length=min(n,32)**2;outside=next(i for i in range(length) if i not in scan)
            for _ in range(100):
                v=[0]*length
                for p in scan:v[p]=rng.randint(-63,63)
                for idx,value in ((outside,0),(outside,1),(outside,False),(outside,0.0),(0,1024),(scan[1],64),(scan[1],True),(scan[2],2.0)):
                    x=v[:];x[idx]=value
                    try:ac.validate_coeff(x,n);ok=True
                    except RuntimeError:ok=False
                    self.assertEqual(ok,reference(x,n),(n,idx,value))
            ac.validate_coeff(tuple(v),n)
            with self.assertRaises(RuntimeError):ac.validate_coeff(v[:-1],n)
    def test_dc_lut(self):
        for n in (16,32,64):
            p=[i%256 for i in range(n*n)]
            for q in (-1023,-512,-1,0,1,512,1023):
                v=[0]*min(n,32)**2;v[0]=q
                b=dict(size=n,qindex=160,ordinal=0,coeff=v,prediction=p)
                out=self.n.candidates([b])[0]
                r=dc.dc(q,n,160)
                self.assertEqual(out["recon"],[dc.clip(x+r,0,255) for x in p])
                self.assertEqual(out["residual"],[r]*len(p))
    def test_fused_anchor_exact(self):
        from bisect import bisect_left
        rng=random.Random(44)
        for qindex in (128,160,240):
            self.n.set_quantizer(qindex)
            for n in (16,32,64):
                for case in range(5):
                    src=[rng.randrange(256) for _ in range(n*n)]
                    for pred in (0,128,255,[rng.randrange(256) for _ in src]):
                        pairs=None
                        if type(pred) is int:
                            q=self.n.select_dc(n,src,pred);prediction=[pred]*len(src)
                        else:
                            prediction=pred;levels=self.n.inter_table(n)
                            j=bisect_left(levels,((sum(src)-sum(pred))/len(src),-10000))
                            pairs=set(levels[max(0,j-2):j+3]+[(0,0)])
                            _,_,q,_=self.n.inter_score(n,src,pred,pairs)
                        v=[0]*min(n,32)**2;v[0]=q
                        b=dict(size=n,qindex=qindex,ordinal=0,coeff=v,prediction=prediction)
                        rec=self.n.candidates([b])[0]["recon"]
                        expected=(self.n.sse(n,src,rec),q,rec,self.n.project_coeff(n,src,rec,q))
                        self.assertEqual(self.n.adaptive_anchor(n,src,pred,pairs,0),expected)
        self.n.set_quantizer(160)
    def test_fused_anchor_rejects_invalid(self):
        src=[128]*256
        for args in ((16,src,256,None,0),(16,src,128,[(0,0)],0),(16,src,128,None,-1),
                     (16,src[:-1],128,None,0),(16,src,src,[(1,0)],0),(16,src,src,None,0)):
            with self.assertRaises(RuntimeError):self.n.adaptive_anchor(*args)
    def test_byte_sse(self):
        rng=random.Random(43)
        for n in (16,32,64):
            for _ in range(20):
                a=[rng.randrange(256) for _ in range(n*n)];b=[rng.randrange(256) for _ in a]
                self.assertEqual(self.n.byte_sse(n,a,b),self.n.sse(n,a,b))
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--native",required=True,type=Path)
    a=p.parse_args();LIB=a.native;unittest.main(argv=[sys.argv[0]],verbosity=2)
