import unittest
from types import SimpleNamespace
from unittest.mock import patch
from candidate_entry import candidate_scope,run_candidate
from test_adaptive_portfolio import Z,A,B

class Tests(unittest.TestCase):
    def test_selected_entry_and_stats(self):
        import adaptive_partition as ap
        import wide_persistent as wp
        original=ap.motion_sse_portfolio
        d=SimpleNamespace(motion_trials=True)
        def actual(*args,**kw):
            self.assertIs(kw["native"],d)
            self.assertEqual(ap.motion_sse_portfolio([Z,A,B],{A:10000,B:20000}),[Z,A])
            d.motion_search_stats.update(leaves=1,full_vectors=3,distinct_vectors=3,evaluated_vectors=2,nonzero_evaluated=1)
            return {"frames":2}
        with patch.object(wp,"encode_stream",actual):
            with candidate_scope():
                r=wp.encode_stream(None,None,device=d,native=d,encode_frame=ap.encode_frame)
                self.assertEqual(r["r7_motion_portfolio"]["policy"]["pruned"],1)
                self.assertEqual(r["r7_motion_portfolio"]["search"]["evaluated_vectors"],2)
            self.assertIs(wp.encode_stream,actual)
        self.assertIs(ap.motion_sse_portfolio,original);self.assertFalse(hasattr(d,"motion_search_stats"))
    def test_failure_and_coverage(self):
        import adaptive_partition as ap
        import wide_persistent as wp
        original=ap.motion_sse_portfolio
        d=SimpleNamespace(motion_trials=True)
        for fn in (lambda *a,**k:{},lambda *a,**k:(_ for _ in ()).throw(RuntimeError("worker"))):
            with patch.object(wp,"encode_stream",fn):
                with candidate_scope():
                    with self.assertRaises((ValueError,RuntimeError)):
                        wp.encode_stream(None,None,device=d,native=d,encode_frame=ap.encode_frame)
            self.assertIs(ap.motion_sse_portfolio,original);self.assertFalse(hasattr(d,"motion_search_stats"))
    def test_entry_refuses_other_routes(self):
        import wide_persistent as wp
        kw=dict(context_info={},motion_trials=True,resident_score=True,batch_score=True,byte_pixels=True,stream_ordered_io=True)
        with patch.object(wp,"run",return_value="ok") as run:
            self.assertEqual(run_candidate(None,None,**kw),"ok")
            for wrong in (dict(route="rolling-cpu"),dict(motion_dedup=True),dict(qindex=128),dict(batch_score=False)):
                with self.assertRaises(ValueError):run_candidate(None,None,**dict(kw,**wrong))
            self.assertEqual(run.call_count,1)
if __name__=="__main__":unittest.main()
