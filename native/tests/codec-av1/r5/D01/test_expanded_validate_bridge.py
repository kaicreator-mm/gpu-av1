"""Actual native validator comparison and fixed mixed-size microbenchmark."""
import importlib.util,os,random,unittest,time
from pathlib import Path
from expanded_score import scan_tables

class Native(unittest.TestCase):
    def test_exact_and_timing(self):
        p=Path(os.environ['D01_VALIDATE_BRIDGE'])
        spec=importlib.util.spec_from_file_location('_d01_expanded_validate',p);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
        rng=random.Random(822);cases=[];accepted=rejected=0
        def ref(v,n,s,cap):
            return (type(v) in (list,tuple) and len(v)==min(n,32)**2 and all(type(x) is int for x in v)
                    and abs(v[0])<=1023 and all(abs(v[p])<=cap for p in s[1:]) and v.count(0)+sum(v[p]!=0 for p in s)==len(v))
        for n,s32 in scan_tables(Path(os.environ['D01_SPEC'])).items():
            for prefix,cap in ((16,63),(32,63),(32,255)):
                s=s32[:prefix];d=m.domain(n,s,cap);length=min(n,32)**2
                for j in range(20):
                    v=[0]*length;v[0]=rng.randint(-1023,1023)
                    for k in s[1:]:v[k]=rng.randint(-cap,cap)
                    bad=v.copy();bad[next(i for i in range(length) if i not in s)]=1
                    badcap=v.copy();badcap[s[-1]]=cap+1
                    badtype=v.copy();badtype[s[-1]]=False
                    huge=v.copy();huge[0]=1<<100
                    for x in (v,tuple(v),bad,badcap,badtype,huge,v[:-1]):
                        want=ref(x,n,s,cap)
                        try:m.validate(x,d);got=True
                        except ValueError:got=False
                        self.assertEqual(got,want);accepted+=got;rejected+=not got
                    cases.append((v,n,s,cap,d))
        self.assertEqual((accepted,rejected),(360,900))
        for bad in ((0,)*32,tuple(range(1,33))):
            with self.assertRaises(ValueError):m.domain(32,bad,255)
        times=[]
        for native in (False,True,True,False):
            start=time.perf_counter()
            for _ in range(100):
                for v,n,s,cap,d in cases:
                    if native:m.validate(v,d)
                    elif not ref(v,n,s,cap):raise AssertionError('reference reject')
            times.append(time.perf_counter()-start)
        print('exact accepted/rejected',accepted,rejected,'18000 validations per arm, ABBA seconds',times,flush=True)
