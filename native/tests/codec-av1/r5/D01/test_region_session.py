"""ABI adapter tests with fake ctypes entry points; real native ABI is separately tested."""
import ctypes as C
import sys
from types import SimpleNamespace
from unittest.mock import patch
import unittest
from region_session import RegionSession


class Entry:
    def __init__(self,fn):self.fn=fn
    def __call__(self,*a):return self.fn(*a)


class Fixture:
    def __init__(self):
        self.calls=0;self.opens=0;self.closes=0;self.fail=False;self.bad=False
        def open(p):self.opens+=1;C.cast(p,C.POINTER(C.c_void_p))[0]=C.c_void_p(1);return 0
        def run(*a):
            if self.fail:return 1
            self.calls+=1;return 0
        def close(h,stats,n):
            self.closes+=1;stats[0]=max(0,self.calls-1);stats[1]=int(self.calls>0);stats[2]=stats[1]
            if self.bad:stats[0]+=1
            return int(self.fail)
        self.lib=SimpleNamespace(r5_d01_region_open=Entry(open),r5_d01_region_run=Entry(run),r5_d01_region_close=Entry(close))
    def make(self):
        class Graph:
            def execute(self,*a,**kw):
                if self.f(*a)!=0:raise RuntimeError('graph failed')
                return {'proofs':3}
        mod=SimpleNamespace(RegionGraph=Graph,CB=C.c_void_p)
        with patch.dict(sys.modules,{'region_graph':mod}),patch('region_session.C.CDLL',return_value=self.lib):
            return RegionSession('fixture.so')


class RegionSessionTest(unittest.TestCase):
    def test_lazy_and_reuse(self):
        f=Fixture();s=f.make();self.assertEqual(f.opens,0)
        for _ in range(10):self.assertEqual(s.execute(None),{'proofs':3})
        report=s.finish();self.assertEqual((report['calls'],report['hits'],report['misses']),(10,9,1));self.assertEqual((f.opens,f.closes),(1,1))
    def test_no_inter(self):
        f=Fixture();s=f.make();self.assertEqual(s.finish()['calls'],0);self.assertEqual((f.opens,f.closes),(0,0))
    def test_fail_closed(self):
        f=Fixture();s=f.make();f.fail=True
        with self.assertRaisesRegex(RuntimeError,'graph failed'):s.execute(None)
        with self.assertRaisesRegex(ValueError,'unavailable'):s.execute(None)
        s.abort();self.assertEqual(f.closes,1)
    def test_terminal_drift(self):
        f=Fixture();s=f.make();s.execute(None);f.bad=True
        with self.assertRaisesRegex(ValueError,'terminal proof'):s.finish()
        s.abort();self.assertEqual(f.closes,1)
    def test_profile(self):
        f=Fixture()
        def profile(h,out,n):
            self.assertEqual(n,8)
            for i,v in enumerate((f.calls,100,10,5,80,20,50,2)):out[i]=v
            return 0
        f.lib.r5_d01_region_profile=Entry(profile)
        s=f.make();s.execute(None);r=s.finish()['timing']
        self.assertEqual((r['calls'],r['executor_other_ns'],r['rd_callback_ns']),(1,8,50))
    def test_profile_extent(self):
        f=Fixture()
        def profile(h,out,n):
            for i,v in enumerate((1,100,20,20,80,10,50,10)):out[i]=v
            return 0
        f.lib.r5_d01_region_profile=Entry(profile)
        s=f.make();s.execute(None)
        with self.assertRaisesRegex(ValueError,'timing extent'):s.finish()
        s.abort();self.assertEqual(f.closes,1)
    def test_abort(self):
        f=Fixture();s=f.make();s.execute(None);s.abort();s.abort();self.assertEqual(f.closes,1)

if __name__=='__main__':unittest.main()
