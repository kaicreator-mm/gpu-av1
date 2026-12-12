import os,random,time,unittest
from pathlib import Path
import encode_cli
import adaptive_partition as ap
from persistent_cost import NativeCost,cost_scope
from stream_output import digest_file
class Portfolio(unittest.TestCase):
    def pin(self):
        p=Path(os.environ['D01_COST_LIB']).resolve()
        return dict(path=str(p),sha256=digest_file(p))
    def test_exact(self):
        b=NativeCost(self.pin(),ap.__dict__).bridge;rng=random.Random(1234)
        cases=[]
        for n in (16,32,64):
            scan=ap.ac.scan_for(n)
            for i in range(400):
                v=[0]*min(n,32)**2;v[0]=rng.randint(-1023,1023)
                for k in range(1,16):
                    if (i%4==1 and k<5) or (i%4==2 and k>=5) or i%4==3:v[scan[k]]=rng.randint(-63,63)
                cases.append((v,n,v[0]))
        def ref(v,n,q):
            a=[0]*len(v);a[0]=q;s=[0]*len(v)
            for p in ap.ac.scan_for(n)[:5]:s[p]=v[p]
            z=[]
            for w in (s,v):
                if w!=a and w not in z:z.append(w)
            return a,z
        t=time.monotonic_ns();want=[ref(*x) for x in cases];old=time.monotonic_ns()-t
        t=time.monotonic_ns();got=[b.portfolio(*x) for x in cases];new=time.monotonic_ns()-t
        self.assertEqual(want,got)
        print('PORTFOLIO',len(cases),old,new,flush=True)
        for n in (16,32,64):
            v=[0]*min(n,32)**2
            with self.assertRaises(ValueError):b.portfolio(v,n,1)
            v[-1]=1
            with self.assertRaises(ValueError):b.portfolio(v,n,0)
    def test_scope(self):
        with cost_scope(self.pin(),ap.encode_frame) as p:
            v=[0]*1024;v[1]=2
            self.assertEqual(ap.d01_portfolio(v,32,0),([0]*1024,[v]))
            self.assertEqual(p.stats['portfolio_calls'],1)
        self.assertFalse(hasattr(ap,'d01_portfolio'))
