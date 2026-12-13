"""Real retained CUDA report plus long-window wiring tests; no device creation."""
import copy,json,os,unittest
from pathlib import Path
from unittest.mock import patch
from rolling_capacity import verify_resident,execute,policy,worker_scope
from stream_output import digest_file
from schedule_portfolio import digest

def pin(p):
    p=Path(p).resolve();return dict(path=str(p),sha256=digest_file(p))

class Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        d=Path(os.environ["R7_C02_INPUT"]);cls.comp=pin(d/"composition.json");cls.template=pin(d/"BBB360-B.json")
        cls.threshold=pin(os.environ["R8_THRESHOLD"])
        cls.source=Path(os.environ["R8_LONG_SOURCE"]);cls.source_sha=digest_file(cls.source)
        if cls.source_sha!="532df733f8936a1ecd4feb0493f3920de869f227cf9cc550623e1c94a9a6b059":raise ValueError("retained tuning source identity")
        cls.report=json.loads(Path(os.environ["R8_ACTUAL_REPORT"]).read_text())
        cls.c,cls.p=policy(cls.comp,cls.threshold)
    def actual(self):
        c=copy.deepcopy(self.report["context"])
        c.update(r8_combined_resident=True,r7_capacity_policy=self.p)
        job=dict(frames=self.report["frames"],qindex=208,lane=dict(route="rolling-motion"))
        return c,job
    def test_actual_cuda_receipt(self):
        c,j=self.actual()
        self.assertEqual(verify_resident(c,j,self.p),3207384)
    def test_reject_drift(self):
        for keys in (("device","score_scheduler","waves"),("batch_binding","waves"),
                     ("r8_dc_prepare","pairs"),("r8_resident_lookahead","avoided_submissions"),
                     ("device","frame_epoch","published"),("ordered_io","queued_downloads")):
            c,j=self.actual();x=c
            for k in keys[:-1]:x=x[k]
            x[keys[-1]]+=1
            with self.assertRaises(ValueError):verify_resident(c,j,self.p)
        c,j=self.actual();c["r7_anchor_cost_overlap"]={}
        with self.assertRaises(ValueError):verify_resident(c,j,self.p)
    def args(self):
        return dict(template_pin=self.template,frames=720,source_sha256=self.source_sha,source=self.source,
            out=Path("/nonexistent-r8-test-output"),composition_pin=self.comp,threshold_pin=self.threshold)
    def test_authorization_before_execution(self):
        with patch("rolling_capacity.os.sched_getaffinity",return_value={0,1,2}),patch("wide_pipeline_entry.raw_input") as raw,patch("wide_pipeline.run") as run:
            with self.assertRaisesRegex(ValueError,"external R8 admission"):
                execute(**self.args(),authorize=lambda *a:False)
            raw.assert_not_called();run.assert_not_called()
    def test_real_long_placement_and_launch_wiring(self):
        import persistent_handoff as h
        before=h.consume;old=h.verify_resident_anchor
        def check(f,out,**kw):
            self.assertEqual(kw["plan"]["placements"],[0,1,2]*2)
            self.assertEqual(kw["frames"],720)
            self.assertEqual(kw["context"]["r7_capacity_policy"],self.p)
            self.assertEqual(kw["context"]["input_lineage"]["gop_placement"]["caps"]["pinned_bytes"],3*3207384)
            self.assertTrue(kw["ready_refill"] and kw["long_window"])
            self.assertEqual(kw["completed_window"],1)
            self.assertIs(h.verify_resident_anchor,verify_resident)
            self.assertIs(h.consume.func,before)
            self.assertEqual(h.consume.keywords["resident_anchor_policy"],self.p)
            self.assertTrue(callable(kw["launch"]))
            with self.source.open("rb") as expected:self.assertEqual(f.read(32),expected.read(32))
            return "ok"
        with patch("rolling_capacity.os.sched_getaffinity",return_value={0,1,2}),patch("wide_pipeline.run",side_effect=check):
            self.assertEqual(execute(**self.args(),authorize=lambda *a:True),"ok")
        self.assertIs(h.consume,before);self.assertIs(h.verify_resident_anchor,old)
    def test_worker_scope_actual_run_binding(self):
        import wide_persistent as wp
        m=json.loads(Path(self.template["path"]).read_text())
        job={k:m[k] for k in ("qindex","batch_score","resident_score","shared_source","compact_prediction","byte_pixels","motion_trials","anchor_reuse","leaf_reuse","leaf_metadata","stream_ordered_io","cpu_projection","cost_pin")}
        job.update(fixed_gop=120,lane=dict(route="rolling-motion"),assets=dict(m["assets"],cubin=self.c["cubin"]),source_sha256="a"*64,frames=120)
        def fake(**kw):
            self.assertEqual(kw["context_info"],dict(job_id=digest(job),r7_capacity_policy=self.p,r8_combined_resident=True))
            return "ok"
        with patch.object(wp,"run",side_effect=fake),patch("combined_resident.combined_scope") as scope:
            with worker_scope(job,self.c,self.p,self.threshold):
                self.assertEqual(wp.run(context_info=dict(job_id=digest(job)),assets=job["assets"],expected_source_sha256=job["source_sha256"],frames=120),"ok")
                with self.assertRaises(ValueError):wp.run(context_info={},assets=job["assets"],expected_source_sha256=job["source_sha256"],frames=120)
            scope.assert_called_once_with(packed_pin=self.c["packed"],threshold_pin=self.threshold,variant="avx2")
if __name__=="__main__":unittest.main()
