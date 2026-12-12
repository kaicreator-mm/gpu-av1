import os,unittest,random,time
from pathlib import Path
from types import SimpleNamespace
import encode_cli
import adaptive_partition as ap
import ac_wire as ac
from persistent_cost import NativeCost,cost_scope
from stream_output import digest_file

class NativeValidation(unittest.TestCase):
    def pin(self):
        p=Path(os.environ['D01_COST_LIB']).resolve()
        return dict(path=str(p),sha256=digest_file(p))
    def test_validation_exact(self):
        b=NativeCost(self.pin(),ap.__dict__).bridge
        self.assertTrue(hasattr(b,'validate_coeff'))
        rng=random.Random(91);cases=[]
        for n in (16,32,64):
            for _ in range(300):
                v=[0]*min(n,32)**2
                for p in ac.scan_for(n):v[p]=rng.randint(-63,63)
                v[0]=rng.randint(-1023,1023);cases.append((v,n))
            for p,value in ((0,True),(0,0.0),(0,1024),(ac.scan_for(n)[1],64),(31 if n>=32 else 15,1)):
                v=[0]*min(n,32)**2;v[p]=value
                with self.assertRaises(RuntimeError):ac.validate_coeff(v,n)
                with self.assertRaises(RuntimeError):b.validate_coeff(v,n)
            with self.assertRaises(RuntimeError):b.validate_coeff([0],n)
        start=time.monotonic_ns()
        for v,n in cases:ac.validate_coeff(v,n)
        py=time.monotonic_ns()-start;start=time.monotonic_ns()
        for v,n in cases:b.validate_coeff(v,n)
        cpp=time.monotonic_ns()-start
        print('VALIDATION',len(cases),'python_ns',py,'native_ns',cpp,flush=True)
    def test_scope_restore(self):
        old=ac.validate_coeff;wave=SimpleNamespace(validate=old);device=SimpleNamespace(wave=wave)
        with cost_scope(self.pin(),ap.encode_frame,device) as n:
            self.assertIs(wave.validate,ac.validate_coeff)
            self.assertIsNot(old,ac.validate_coeff)
            wave.validate([0]*1024,32)
            self.assertEqual(n.stats['native_validation_calls'],1)
            with self.assertRaises(RuntimeError):wave.validate([False]*1024,32)
            self.assertTrue(n.failed)
        self.assertIs(wave.validate,old);self.assertIs(ac.validate_coeff,old)
