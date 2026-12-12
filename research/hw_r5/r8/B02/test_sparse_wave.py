import os,random,statistics,time,unittest
from pathlib import Path
from hashlib import sha256
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import patch
import ac_wire as ac
from motion_frontier import prepare
from test_motion_frontier import MotionWave
from sparse_wave import validator,candidate
import _r8_sparse_validate as ext

class Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        p=Path(ext.__file__).resolve()
        cls.pin=dict(path=str(p),sha256=sha256(p.read_bytes()).hexdigest())
        cls.fast=staticmethod(validator(cls.pin))
    def test_oracle_and_rejections(self):
        rng=random.Random(270)
        class Int(int):pass
        for size in (16,32,64):
            n=min(size,32)**2; scan=ac.scan_for(size)
            def both(v):
                for f in (ac.validate_coeff,self.fast):
                    f(v,size)
            for _ in range(128):
                a=[0]*n
                for p in scan:a[p]=rng.randint(-63,63)
                a[0]=rng.randint(-1023,1023);both(tuple(a))
            for p,v in [(0,1024),(0,-1024),(scan[1],64),(scan[2],-64),(scan[1],True),(scan[1],0.0),(scan[1],Int(0)),(scan[1],1<<100),(next(p for p in range(n) if p not in scan),1)]:
                a=[0]*n;a[p]=v
                for f in (ac.validate_coeff,self.fast):
                    with self.assertRaises(RuntimeError):f(tuple(a),size)
            with self.assertRaises(RuntimeError):self.fast((0,)*(n-1),size)
    def test_exact_motion_pack(self):
        fixture=MotionWave();fixture.setUp()
        req=fixture.requests
        # All sizes and 1/2-vector shapes in real 1080p padded fixture.
        for r in (req[:1],req[:3],req[:6],req,tuple(replace(x,vectors=x.vectors*2) for x in req)):
            a=prepare(r,ac.scan_for,ac.validate_coeff,fixture.f)
            b=prepare(r,ac.scan_for,self.fast,fixture.f)
            self.assertEqual(a,b)
            for t,u in zip(a[2],b[2],strict=True):self.assertIs(t.request,u.request)
        bad=replace(req[0],vectors=((0,)*1024,))
        for f in (ac.validate_coeff,self.fast):
            with self.assertRaises(RuntimeError):prepare((bad,),ac.scan_for,f,fixture.f)
    def test_opt_in_and_pin(self):
        import persistent_cost as cost
        import adaptive_partition as ap
        import json
        manifest=json.loads(Path(os.environ["R7_TEMPLATE"]).read_text())
        pin=manifest["cost_pin"]
        self.assertEqual(pin["sha256"],"6dda61ce41dc0808929e571bbbc7f846bc6279d0d55e9f3514b2640543105cf2")
        old=ac.validate_coeff
        g=SimpleNamespace(motion_trials=True,wave=SimpleNamespace(generation=0,motion_prepare=prepare,validate=old,scan_for=ac.scan_for))
        original=cost.cost_scope
        fixture=MotionWave();fixture.setUp()
        with original(pin,ap.encode_frame,g) as p:
            a=prepare(fixture.requests,ac.scan_for,g.wave.validate,fixture.f)
            self.assertEqual(p.stats["native_validation_calls"],9)
        self.assertIs(g.wave.validate,old)
        with candidate(self.pin):
            with cost.cost_scope(pin,ap.encode_frame,g) as p:
                self.assertIs(g.wave.validate,ac.validate_coeff)
                b=prepare(fixture.requests,ac.scan_for,g.wave.validate,fixture.f)
                self.assertEqual(a,b)
                self.assertEqual(p.stats["native_validation_calls"],9)
                self.assertEqual(p.stats["legacy_validation_calls"],0)
                g.wave.validate([0]*1024,32)
                self.assertEqual(p.stats["native_validation_calls"],10)
                with self.assertRaises(RuntimeError):g.wave.validate((False,)+(0,)*1023,32)
                self.assertTrue(p.failed)
            self.assertIs(g.wave.validate,old)
        self.assertIs(cost.cost_scope,original)
        self.assertIs(ac.validate_coeff,old)
        with self.assertRaisesRegex(ValueError,"native validator identity"):validator(dict(self.pin,sha256="0"*64))

def bench():
    fixture=MotionWave();fixture.setUp()
    req=fixture.requests
    fast=validator(dict(path=str(Path(ext.__file__).resolve()),sha256=sha256(Path(ext.__file__).read_bytes()).hexdigest()))
    # Interleave order and shape; identical packed bytes verified before timing.
    cases=[req[:1],req[:3],req[:6],req,tuple(replace(x,vectors=x.vectors*2) for x in req)]
    for rs in cases:
        assert prepare(rs,ac.scan_for,ac.validate_coeff,fixture.f)==prepare(rs,ac.scan_for,fast,fixture.f)
        samples={"base":[],"native":[]}
        for round in range(7):
            for key,f in ([("base",ac.validate_coeff),("native",fast)] if round%2==0 else [("native",fast),("base",ac.validate_coeff)]):
                start=time.perf_counter_ns()
                for _ in range(500):prepare(rs,ac.scan_for,f,fixture.f)
                samples[key].append((time.perf_counter_ns()-start)/500)
        a,b=map(statistics.median,(samples["base"],samples["native"]))
        print("pack",len(rs),sum(len(x.vectors) for x in rs),"baseline_ns",round_num(a),"native_ns",round_num(b),"speedup",a/b,"samples",samples,flush=True)
def round_num(x):return round(x,1)
if __name__=="__main__":
    unittest.main()
