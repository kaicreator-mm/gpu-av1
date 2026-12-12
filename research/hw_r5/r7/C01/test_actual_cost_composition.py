import unittest,os,json
from unittest.mock import patch
from types import SimpleNamespace
from pathlib import Path
import encode_cli
import adaptive_partition as ap
import wide_persistent as wp
from candidate_scope import candidate_scope,run_candidate
from motion_frontier import MOTION
from persistent_cost import cost_scope

class Tests(unittest.TestCase):
    def test_real_native_cost_composition(self):
        manifest=json.loads(Path(os.environ["R7_TEMPLATE"]).read_text())
        pin=manifest["cost_pin"]
        expected_pin="6dda61ce41dc0808929e571bbbc7f846bc6279d0d55e9f3514b2640543105cf2"
        self.assertEqual(pin["sha256"],expected_pin)
        def arm(overlap,early=False):
            events=[]
            done=object()
            d=SimpleNamespace(event_sync=lambda e:events.append("done"))
            g=SimpleNamespace(d=d,done=done,transaction=SimpleNamespace(state="in_flight",active=(1,MOTION.id,12)),motion_trials=True,stage_ns=None,source_frame=object())
            def prepare(p,n,q):
                v=[0]*(min(n,32)**2);v[0]=q
                return dict(anchor=v,p=p,x=1,y=1,index=1,prof=ap.profile(n,p,[(0,0)],[(0,0)],True),base=dict(status="OK",sse=10),err=10)
            def leaf():
                ready=[ap.prepare_candidates(p,n,q) for p,n,q in ((0,32,4),(1,16,-3),(2,16,0))]
                out=[]
                def consume(a):
                    rows,ctx=ap.tx_rows(a["anchor"],a["p"],a["x"],a["y"],a["index"],a["prof"])
                    return (ap.rate(rows),ctx,list(rows))
                if early:out.append(consume(ready.pop(0)))
                d.event_sync(done)
                for a in ready:
                    rows,ctx=ap.tx_rows(a["anchor"],a["p"],a["x"],a["y"],a["index"],a["prof"])
                    rate=ap.rate(rows);out.append((rate,ctx,list(rows)))
                return out
            def stream(*args,**kwargs):return dict(result=ap.leaf())
            with patch.object(ap,"prepare_candidates",prepare),patch.object(ap,"leaf",leaf),patch.object(wp,"encode_stream",stream):
                with cost_scope(pin,ap.encode_frame) as cost:
                    original_rows=ap.tx_rows
                    if overlap:
                        with candidate_scope(double_io=False,deferred=True,prepared=True,queued_result=True,anchor_cost=True):
                            r=wp.encode_stream(device=g,native=g,encode_frame=ap.encode_frame)
                        self.assertEqual(r["r7_anchor_cost_overlap"]["prepared"],2 if early else 3)
                        self.assertEqual(r["r7_anchor_cost_overlap"]["reused"],2 if early else 3)
                        self.assertEqual(r["r7_anchor_cost_overlap"]["prior_consumed_skipped"],int(early))
                    else:r=wp.encode_stream(device=g,native=g,encode_frame=ap.encode_frame)
                    self.assertIs(ap.tx_rows,original_rows)
                    stats=cost.finish()
            self.assertEqual(events,["done"])
            self.assertEqual(stats["cost_calls"],3)
            self.assertEqual(stats["expanded_calls"],3)
            return r["result"]
        self.assertEqual(arm(False),arm(True))
        self.assertEqual(arm(False,True),arm(True,True))
    def test_entry(self):
        kw=dict(double_io=False,deferred=True,prepared=True,queued_result=True,anchor_cost=True,
                stream_ordered_io=True,motion_trials=True,resident_score=True,batch_score=True,
                anchor_reuse=True,byte_pixels=True,cost_pin={"path":"unused","sha256":"unused"},context_info={})
        with patch.object(wp,"run",return_value="ok") as run:
            self.assertEqual(run_candidate(None,None,**kw),"ok")
            self.assertTrue(run.call_args.kwargs["context_info"]["r7_anchor_cost"])
            for delta in (dict(cost_pin=None),dict(anchor_reuse=False),dict(key_rd_scale=8),dict(byte_pixels=False)):
                with self.assertRaises(ValueError):run_candidate(None,None,**dict(kw,**delta))
            self.assertEqual(run.call_count,1)
if __name__=="__main__":unittest.main()
