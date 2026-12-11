import os,random,time,unittest
from pathlib import Path
import encode_cli
import adaptive_partition as ap
import ac_wire as ac
from persistent_coeff import NativeCoeff,coeff_scope
from wide_quantizer import private_module,assets
from stream_output import digest_file

class CoeffTests(unittest.TestCase):
    def pin(self):
        p=Path(os.environ['D01_COEFF_LIB']).resolve()
        return dict(path=str(p),sha256=digest_file(p))
    def test_context_rows_exact(self):
        rng=random.Random(42)
        for ctx in range(4):
            a=private_module(ac,'coeff_ac')
            a.CDF={**a.CDF,**assets()['contexts'][str(ctx)]['ac']}
            b=private_module(ap,'coeff_ap');b.ac=a;b.C=a.CDF;b.T={**b.T,**assets()['contexts'][str(ctx)]['partition']}
            cases=[]
            for n,p in ((64,0),(32,0),(32,1),(16,2)):
                for inter in (False,True):
                    for eob in range(17):
                        v=[0]*min(n,32)**2
                        for i,pos in enumerate(a.scan_for(n)[:eob]):v[pos]=rng.randint(-1023,1023) if i==0 else rng.randint(-63,63)
                        if eob and not v[a.scan_for(n)[eob-1]]:v[a.scan_for(n)[eob-1]]=1
                        prof=b.profile(n,p,[(rng.randrange(2),rng.randrange(3))],[(rng.randrange(2),rng.randrange(3))],inter)
                        cases.append((v,p,1,2,1,prof))
            t=time.monotonic_ns();want=[b.tx_rows(*x) for x in cases];py=time.monotonic_ns()-t
            native=NativeCoeff(self.pin(),b.__dict__);t=time.monotonic_ns();got=[native.rows(*x) for x in cases];cpp=time.monotonic_ns()-t
            self.assertEqual(want,got);proof=native.finish();self.assertEqual(proof['calls'],len(cases))
            print('CTX',ctx,'cases',len(cases),'symbols',proof['symbols'],'python_ns',py,'native_ns',cpp,flush=True)
    def test_scope_and_failure(self):
        p=self.pin();old=ap.tx_rows
        with coeff_scope(p,ap.encode_frame) as n:
            self.assertIsNot(ap.tx_rows,old)
            prof=ap.profile(32,0,[(0,0)],[(0,0)])
            v=[0]*1024;v[31]=1
            with self.assertRaises(RuntimeError):n.rows(v,0,0,0,0,prof)
            with self.assertRaisesRegex(ValueError,'session failed'):n.rows([0]*1024,0,0,0,0,prof)
        self.assertIs(ap.tx_rows,old)
        with self.assertRaisesRegex(ValueError,'asset drift'):NativeCoeff(dict(p,sha256='0'*64),ap.__dict__)
if __name__=='__main__':unittest.main()
