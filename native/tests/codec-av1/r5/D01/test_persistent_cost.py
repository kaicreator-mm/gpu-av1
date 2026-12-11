import os,random,time,unittest
from pathlib import Path
import encode_cli
import adaptive_partition as ap
import ac_wire as ac
from persistent_cost import NativeCost,cost_scope,bits
from wide_quantizer import private_module,assets
from stream_output import digest_file

class CostTests(unittest.TestCase):
    def pin(self):
        p=Path(os.environ['D01_COST_LIB']).resolve()
        return dict(path=str(p),sha256=digest_file(p))
    def test_four_contexts(self):
        rng=random.Random(706)
        for ctx in range(4):
            a=private_module(ac,'cost_ac')
            a.CDF={**a.CDF,**assets()['contexts'][str(ctx)]['ac']}
            b=private_module(ap,'cost_ap');b.ac=a;b.C=a.CDF;b.T={**b.T,**assets()['contexts'][str(ctx)]['partition']}
            cases=[]
            for n,p in ((64,0),(32,0),(32,1),(16,2)):
                for inter in (False,True):
                    for eob in range(17):
                        v=[0]*min(n,32)**2
                        for i,pos in enumerate(a.scan_for(n)[:eob]):v[pos]=rng.randint(-1023,1023) if i==0 else rng.randint(-63,63)
                        if eob and not v[a.scan_for(n)[eob-1]]:v[a.scan_for(n)[eob-1]]=1
                        prof=b.profile(n,p,[(rng.randrange(2),rng.randrange(3))],[(rng.randrange(2),rng.randrange(3))],inter)
                        cases.append((v,p,1,2,1,prof))
            t=time.monotonic_ns();expected=[b.tx_rows(*x) for x in cases];costs=[b.rate(r) for r,_ in expected];py=time.monotonic_ns()-t
            native=NativeCost(self.pin(),b.__dict__)
            t=time.monotonic_ns();actual=[native.rows(*x) for x in cases];got=[native.rate(r) for r,_ in actual];cpp=time.monotonic_ns()-t
            self.assertEqual(list(map(bits,costs)),list(map(bits,got)))
            self.assertEqual([c for _,c in expected],[c for _,c in actual])
            for i,((r,c),(lazy,k)) in enumerate(zip(expected,actual)):
                self.assertEqual(len(r),lazy.z.symbols)
                if i%4==0:self.assertEqual(r,list(lazy));self.assertEqual(r,list(lazy))
            proof=native.finish();self.assertEqual(proof['expanded_calls'],34)
            print('CTX',ctx,'costs',len(cases),'profiles',proof['profiles'],'symbols',proof['cost_symbols'],'expanded',proof['expanded_symbols'],'python_ns',py,'native_cost_ns',cpp,flush=True)
    def test_restores_and_rejects(self):
        old=ap.tx_rows,ap.rate
        with cost_scope(self.pin(),ap.encode_frame) as n:
            self.assertIsNot(ap.tx_rows,old[0])
            p=ap.profile(32,0,[(0,0)],[(0,0)])
            v=[0]*1024;v[31]=1
            with self.assertRaises((RuntimeError,ValueError)):n.rows(v,0,0,0,0,p)
            with self.assertRaisesRegex(ValueError,'session failed'):n.rows([0]*1024,0,0,0,0,p)
        self.assertEqual((ap.tx_rows,ap.rate),old)
if __name__=='__main__':unittest.main()
