"""Actual native cost bridge plus simulated event queries; no device launch."""
import json,os,unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import encode_cli
import adaptive_partition as ap
import wide_persistent as wp
from candidate_scope import candidate_scope,run_candidate
from deferred_anchor_cost import DeferredAnchorCost
from prepared_resident import PreparedResident
from persistent_cost import cost_scope
from motion_frontier import MOTION

class Tests(unittest.TestCase):
    def test_native_cost_and_prepared_marker(self):
        pin=json.loads(Path(os.environ["R7_TEMPLATE"]).read_text())["cost_pin"]
        def arm(enabled):
            calls=[];done=object();marker=object();stream=object()
            complete=[False]
            def wait(e):self.assertIs(e,done);complete[0]=True;calls.append("wait")
            def record(e,s):self.assertIs(e,marker);self.assertIs(s,stream);calls.append("marker")
            def elapsed(out,a,b):self.assertIs(a,marker);self.assertIs(b,done);out._obj.value=0.05
            def query(e):
                if e is marker:return True
                self.assertIs(e,done);return complete[0]
            d=SimpleNamespace(event_sync=wait,invoke=lambda *a:None,event=lambda:marker,record=record,elapsed=elapsed)
            g=SimpleNamespace(d=d,done=done,stream=stream,transaction=SimpleNamespace(state="in_flight",active=(1,MOTION.id,12)),motion_trials=True,stage_ns=None,source_frame=object())
            prepared=SimpleNamespace(gpu=g,d=d,stream=stream)
            def prepare(p,n,q):
                v=[0]*(min(n,32)**2);v[0]=q
                return dict(anchor=v,p=p,x=1,y=1,index=1,prof=ap.profile(n,p,[(0,0)],[(0,0)],True),base=dict(status="OK",sse=10),err=10)
            def consume(a):
                rows,ctx=ap.tx_rows(a["anchor"],a["p"],a["x"],a["y"],a["index"],a["prof"])
                return (ap.rate(rows),ctx,list(rows))
            def leaf():
                ready=[ap.prepare_candidates(p,n,q) for p,n,q in ((0,32,4),(1,16,-3),(2,16,0))]
                PreparedResident.invoke(prepared,None,1,1)
                out=[consume(ready[0])]
                d.event_sync(done)
                return out+[consume(a) for a in ready[1:]]
            def invoke(*a):calls.append("launch")
            with patch.object(ap,"prepare_candidates",prepare),patch.object(ap,"leaf",leaf),patch.object(PreparedResident,"invoke",invoke):
                with cost_scope(pin,ap.encode_frame) as cost:
                    if enabled:
                        provider=DeferredAnchorCost(ap.encode_frame,g,correlation=True,query=query)
                        with provider.bind():result=ap.leaf()
                        stats=provider.report()
                        self.assertEqual(stats["prepared"],2);self.assertEqual(stats["reused"],2)
                        self.assertEqual(stats["prior_consumed_skipped"],1)
                        self.assertEqual(stats["samples"],1);self.assertEqual(stats["bracketed_first_costs"],1)
                    else:result=ap.leaf()
                    self.assertEqual(cost.finish()["cost_calls"],3)
                    self.assertIs(PreparedResident.invoke,invoke)
            self.assertEqual(calls,["marker","launch","wait"] if enabled else ["launch","wait"])
            return result
        self.assertEqual(arm(False),arm(True))
    def test_explicit_route(self):
        kw=dict(double_io=False,deferred=True,prepared=True,anchor_cost=True,anchor_correlation=True)
        with candidate_scope(**kw):pass
        for delta in (dict(hybrid=True),dict(prepared=False),dict(deferred=False),dict(anchor_cost=False),dict(correlation=True)):
            with self.assertRaises(ValueError):
                with candidate_scope(**dict(kw,**delta)):pass
    def test_owner(self):
        # Identity check precedes any marker or launch.
        p=DeferredAnchorCost.__new__(DeferredAnchorCost);p.g=object();p.d=object()
        with self.assertRaises(ValueError):p.sample_prepared_launch(SimpleNamespace(gpu=object()))
if __name__=="__main__":unittest.main()
