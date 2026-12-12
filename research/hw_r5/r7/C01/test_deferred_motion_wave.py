import unittest
from dataclasses import replace
import ac_wire as ac
from candidate_frontier import Request
from motion_frontier import prepare
from score_scheduler import ScoreWave
from deferred_motion_wave import DeferredMotionWave

class Resident:
    def region(self,r):
        return (r.plane*4096,r.size)

def requests():
    out=[]
    for trial in range(2):
        for p,n in ((0,64),(1,32),(2,32)):
            v=[0]*min(n,32)**2;v[ac.scan_for(n)[1]]=1
            out.append(Request(1,0,0,p,3+p,n,208,bytes([100+p])*n*n,
                bytes([98+trial])*n*n,(tuple(v),),(64,(trial*16,0),trial),0))
    return tuple(out)

def result(batch):
    return tuple([dict(ordinal=r.ordinal,status="OK",recon=r.pred,
        sse=sum((a-b)**2 for a,b in zip(r.src,r.pred))) for _ in r.vectors] for r in batch.requests)

class Provider:
    def __init__(self):self.batch=None;self.enqueues=0;self.collects=0;self.ticket=object()
    def enqueue(self,b):
        self.batch=b;self.enqueues+=1;return self.ticket
    def collect(self,t):
        assert t is self.ticket
        self.collects+=1;return result(self.batch)

class Tests(unittest.TestCase):
    def wave(self,p):
        return DeferredMotionWave(ac.scan_for,ac.validate_coeff,Resident(),prepare,p.enqueue,p.collect)
    def test_exact_and_split(self):
        r=requests();p=Provider();w=self.wave(p)
        old=ScoreWave("cuda_frontier",ac.scan_for,ac.validate_coeff,resident=Resident(),motion_prepare=prepare)
        seen=[]
        tok=old.execute(r,lambda b:(seen.append(b.packed),result(b))[1])
        expect=tuple(old.consume(tok,x) for x in r)
        token=w.submit(r)
        self.assertEqual(p.batch.packed,seen[0]);self.assertEqual(p.collects,0)
        self.assertEqual(w.state,"running")
        got=tuple(w.consume(token,x) for x in r)
        self.assertEqual(got,expect);self.assertEqual(p.collects,1)
        self.assertEqual(w.state,"ready")
        self.assertEqual(w.report()["candidates"],6)
        token=w.submit(r);tuple(w.consume(token,x) for x in r)
        self.assertEqual(p.collects,2)
    def test_credit(self):
        p=Provider();w=self.wave(p);r=requests();w.submit(r)
        with self.assertRaises(Exception):w.submit(r)
        self.assertEqual(w.state,"poisoned");self.assertEqual(p.enqueues,1)
        self.assertTrue(w.report()["outstanding"])
    def test_wrong_first(self):
        p=Provider();w=self.wave(p);r=requests();tok=w.submit(r)
        with self.assertRaises(Exception):w.consume(tok,replace(r[0]))
        self.assertEqual(p.collects,0);self.assertEqual(w.state,"poisoned")
    def test_bad_result(self):
        p=Provider();p.collect=lambda t:();w=self.wave(p);r=requests();tok=w.submit(r)
        with self.assertRaises(Exception):w.consume(tok,r[0])
        self.assertEqual(w.state,"poisoned");self.assertTrue(w.report()["outstanding"])
    def test_provider_failure(self):
        def fail(*args):raise RuntimeError("provider failure")
        p=Provider();p.enqueue=fail;w=self.wave(p)
        with self.assertRaises(RuntimeError):w.submit(requests())
        self.assertEqual(w.state,"poisoned")
        p=Provider();p.collect=fail;w=self.wave(p);r=requests();tok=w.submit(r)
        with self.assertRaises(RuntimeError):w.consume(tok,r[0])
        self.assertEqual(w.state,"poisoned");self.assertTrue(w.report()["outstanding"])
    def test_bad_epoch(self):
        p=Provider();w=self.wave(p);r=requests();bad=r[:-1]+(replace(r[-1],reference_epoch=-1),)
        with self.assertRaises(Exception):w.submit(bad)
        self.assertEqual(p.enqueues,0);self.assertEqual(w.state,"poisoned")
if __name__=="__main__":unittest.main()
