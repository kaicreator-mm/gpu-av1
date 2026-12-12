import ctypes as C
import unittest
from types import SimpleNamespace
from overlap_witness import OverlapWitness
from driver import F
class Device:
    def __init__(self):
        self.closed=False;self.events=[];self.calls=[]
    def event(self):
        e=object();self.events.append(e);return e
    def record(self,e,s):self.calls.append((e,s))
    def elapsed(self,p,a,b):C.cast(p,C.POINTER(F)).contents.value=0.1
class Tests(unittest.TestCase):
    def make(self,queries):
        d=Device();q=iter(queries);s=object()
        return OverlapWitness(d,s,lambda e:next(q)),d,s
    def run_wave(self,w,t,ns=10):
        self.assertTrue(w.arm());w.mark_start(t);w.mark_end(t);w.before_cpu(t);w.after_cpu(t,ns);w.retire(t)
    def test_positive(self):
        w,d,s=self.make([True,False,False,True]);t=object();self.run_wave(w,t)
        r=w.report();self.assertEqual(r["bracketed_cpu_ns"],10);self.assertEqual(r["retired"],1)
        self.assertEqual(d.calls,[(w.start,s),(w.end,s)])
        self.assertEqual(len(d.events),2)
        for _ in range(63):
            self.assertFalse(w.arm());w.mark_start(t);w.mark_end(t);w.before_cpu(t);w.after_cpu(t,1);w.retire(t)
        self.assertEqual(w.report()["mixed_waves"],64)
    def test_negative_not_overlap(self):
        for q,k in (([False,False,False,True],"cpu_before_start"),([True,True,True,True],"already_complete"),([True,False,True,True],"completion_during_or_before_after_query")):
            w,_,_=self.make(q);self.run_wave(w,object());r=w.report()
            self.assertEqual(r["bracketed_cpu_ns"],0);self.assertEqual(r[k],1)
    def test_reuse_and_identity(self):
        w,_,_=self.make([True,False,False,False]);t=object();w.arm();w.mark_start(t)
        with self.assertRaises(ValueError):w.mark_end(object())
        w.mark_end(t)
        with self.assertRaises(ValueError):w.arm()
        w.before_cpu(t);w.after_cpu(t,10)
        with self.assertRaises(ValueError):w.retire(t)
        with self.assertRaises(ValueError):w.report()
    def test_flag_gate(self):
        from candidate_scope import candidate_scope
        with self.assertRaises(ValueError):
            with candidate_scope(double_io=False,deferred=True,correlation=True):pass
if __name__=="__main__":unittest.main()
