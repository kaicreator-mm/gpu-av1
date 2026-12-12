import itertools,os,random,unittest,time
from pathlib import Path
import encode_cli
import adaptive_partition as ap
from persistent_cost import NativeCost,cost_scope
from stream_output import digest_file
def reference(groups,coded,skip,lam):
    def score(g):
        b=skip if not any(c['nonzero'] for c in g) else coded+sum(c['bits'] for c in g)
        e=sum(c['sse'] for c in g)
        return e+lam*b,b,e,tuple(c['key'] for c in g)
    return min(itertools.product(*groups),key=score)
class RD(unittest.TestCase):
    def pin(self):
        p=Path(os.environ['D01_COST_LIB']).resolve()
        return dict(path=str(p),sha256=digest_file(p))
    def test_exact_selection(self):
        b=NativeCost(self.pin(),ap.__dict__).bridge
        rng=random.Random(123);cases=[]
        for i in range(5000):
            groups=[]
            for p in range(3):
                groups.append([dict(bits=rng.choice([0.,1.,1e-14,100.,rng.random()*300]),sse=rng.randrange(8 if i%2 else 1000000),nonzero=rng.choice([True,False]),key=(rng.randrange(-2,3),)*16) for _ in range(rng.randrange(1,5))])
            cases.append((groups,rng.random()*10,rng.random()*10,rng.choice([0.,1.,1e-15,1000.,rng.random()*100])))
        start=time.monotonic_ns();want=[reference(*c) for c in cases];py=time.monotonic_ns()-start
        start=time.monotonic_ns();got=[b.rd_choose(*c) for c in cases];cpp=time.monotonic_ns()-start
        for a,z in zip(want,got):self.assertTrue(all(x is y for x,y in zip(a,z)))
        print('RD',len(cases),'python_ns',py,'native_ns',cpp,flush=True)
        v=dict(bits=1.,sse=0,nonzero=False,key=(0,)*16);w=dict(v)
        self.assertIs(b.rd_choose([[v,w],[v],[v]],1.,1.,0.)[0],v)
        with self.assertRaises(ValueError):b.rd_choose([[v]*5,[v],[v]],1.,1.,0.)
    def test_scope(self):
        with cost_scope(self.pin(),ap.encode_frame) as p:
            v=dict(bits=1.,sse=0,nonzero=False,key=(0,)*16)
            self.assertEqual(ap.d01_rd_choose([[v],[v],[v]],1.,1.,0.),(v,v,v))
            self.assertEqual(p.stats['rd_calls'],1)
        self.assertFalse(hasattr(ap,'d01_rd_choose'))
