import hashlib,os,random,time,unittest
from pathlib import Path
from types import SimpleNamespace
import encode_cli
import adaptive_partition as ap
import ac_wire as ac
from persistent_entropy import NativeEntropy,entropy_scope
from wide_quantizer import private_module,assets

class EntropyTests(unittest.TestCase):
    def pin(self):
        p=Path(os.environ['D01_ENTROPY_LIB']).resolve()
        return dict(path=str(p),sha256=hashlib.sha256(p.read_bytes()).hexdigest())
    def test_context_payload_and_ledger_exact(self):
        rng=random.Random(12)
        for ctx in range(4):
            a=private_module(ac,'entropy_ac')
            a.CDF={**a.CDF,**assets()['contexts'][str(ctx)]['ac']}
            b=private_module(ap,'entropy_ap');b.ac=a;b.C=a.CDF;b.T={**b.T,**assets()['contexts'][str(ctx)]['partition']}
            rows=[]
            for i in range(300):
                n,p=rng.choice(((64,0),(32,0),(32,1),(16,2)))
                v=[0]*min(n,32)**2
                for pos in a.scan_for(n)[:rng.randrange(17)]:v[pos]=rng.randrange(-15,16)
                profile=b.profile(n,p,[(0,0)],[(0,0)],True)
                x,_=b.tx_rows(v,p,0,0,1,profile);rows.extend(x)
            opts=dict(geometry=(1920,1088),partition=True,partition_inter=True,partition_motion=True)
            clone=lambda:[(dict(r),c) for r,c in rows]
            t=time.monotonic_ns();want=a.entropy(clone(),**opts);py=time.monotonic_ns()-t
            native=NativeEntropy(self.pin(),a);t=time.monotonic_ns();got=native.encode(clone(),**opts);cpp=time.monotonic_ns()-t
            self.assertEqual(want,got);self.assertEqual(native.finish(1)['symbols'],len(rows))
            print('CTX',ctx,'symbols',len(rows),'python_ns',py,'native_ns',cpp,flush=True)
    def test_scope_and_failure(self):
        p=self.pin();n=NativeEntropy(p,ac)
        with self.assertRaisesRegex(ValueError,'profile'):n.encode([])
        with self.assertRaisesRegex(ValueError,'session failed'):n.encode([])
        with self.assertRaisesRegex(ValueError,'asset drift'):NativeEntropy(dict(p,sha256='0'*64),ac)
        old=ac.entropy
        with entropy_scope(p,ap.encode_frame):self.assertIsNot(ac.entropy,old)
        self.assertIs(ac.entropy,old)
if __name__=='__main__':unittest.main()
