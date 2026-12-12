import unittest
from types import SimpleNamespace
from unittest.mock import patch
from anchor_cost_overlap import AnchorCostOverlap
from motion_frontier import MOTION
def encoder():pass
class Tests(unittest.TestCase):
    def make(self):
        events=[];done=object();other=object()
        tx=SimpleNamespace(state="in_flight",active=(1,MOTION.id,5))
        d=SimpleNamespace(event_sync=lambda e:events.append("wait"))
        g=SimpleNamespace(d=d,done=done,transaction=tx,motion_trials=True,stage_ns=None,source_frame=object())
        def prep(i):
            return dict(anchor=[i],p=0,x=0,y=0,index=1,prof={},base=dict(status="OK",sse=10),err=10)
        def rows(*args):events.append("rows");return (args[0][0],args[5])
        def leaf():
            a=encoder.__globals__["prepare_candidates"](1)
            d.event_sync(done)
            return encoder.__globals__["tx_rows"](*AnchorCostOverlap.arguments(a))
        old={}
        for k,v in dict(prepare_candidates=prep,tx_rows=rows,leaf=leaf).items():
            old[k]=encoder.__globals__.get(k);encoder.__globals__[k]=v
        self.addCleanup(lambda: [encoder.__globals__.pop(k,None) if v is None else encoder.__globals__.__setitem__(k,v) for k,v in old.items()])
        return AnchorCostOverlap(encoder,g),events,other
    def test_exact_reuse(self):
        p,events,_=self.make()
        with p.bind():
            self.assertEqual(p.ap["leaf"](),(1,{}))
        self.assertEqual(events,["rows","wait"])
        self.assertEqual(p.report()["prepared"],1);self.assertEqual(p.report()["reused"],1)
    def test_no_unrelated_wait(self):
        p,events,other=self.make()
        with p.bind():p.d.event_sync(other)
        self.assertEqual(events,["wait"])
    def test_identity(self):
        p,_,_=self.make();a=p.prepare(1);args=p.arguments(a)
        p.cache[id(args[0])]=(args,(1,{}))
        with self.assertRaises(ValueError):p.consume_rows(*args[:5],{})
    def test_failure_restores(self):
        p,_,_=self.make()
        with self.assertRaises(RuntimeError):
            with p.bind():raise RuntimeError("stop")
        self.assertIs(p.ap["tx_rows"],p.rows);self.assertIs(p.d.event_sync,p.wait)
if __name__=="__main__":unittest.main()
