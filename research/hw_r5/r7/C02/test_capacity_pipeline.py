import copy,json,os,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from types import SimpleNamespace
from capacity_pipeline import policy_from,verify_job,worker_scope,execute,prepare_manifest,generated_preflight
from persistent_handoff import verify_resident_anchor
from schedule_portfolio import digest
from stream_output import digest_file

class Tests(unittest.TestCase):
    def setUp(self):
        root=Path(os.environ["R7_INCREMENT03"])
        self.report=json.loads((root/"C01/resident-anchor-g1/C/report.json").read_text())["context"]
        self.m=json.loads(Path(os.environ["R7_TEMPLATE"]).read_text())
        self.c=dict(schema="r7.c02.resident-anchor.v1",
            cubin=dict(path=str(root/"B01/combined-cubin-g1/combined.cubin"),sha256="a701813f5dd943fa9b73b69d7ffcf4f948fcccf843529d95883e2e609b627b45"),
            packed=dict(path=os.environ["R7_PACKED_ANCHOR"],sha256="6da6918756077b32791a1738f6429d70040b0439b8ca3c361a48ba0368c7d85f"))
        self.job=dict(self.m,fixed_gop=120,lane=dict(cpu=0,route="rolling-motion"))
        self.job["assets"]=dict(self.m["assets"],cubin=self.c["cubin"])
        self.policy=dict(id="a"*64,packed_sha256=self.c["packed"]["sha256"])
    def test_policy_pins(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"composition.json";p.write_text(json.dumps(self.c))
            c,policy=policy_from(p,digest_file(p))
            self.assertEqual(c,self.c);self.assertEqual(policy["id"],digest_file(p))
            with self.assertRaises(ValueError):policy_from(p,"0"*64)
    def test_actual_handoff_receipt(self):
        # Reuse physical single-session receipt to exercise new validation,
        # with only the new parent composition identity bound in the fixture.
        r=dict(self.report,r7_capacity_policy=self.policy)
        self.assertEqual(verify_resident_anchor(r,self.job,self.policy),3207384)
        for mutation in (lambda c:c["ordered_io"].update(pinned_host_bytes=3133440),
                         lambda c:c["device"]["score_scheduler"].update(outstanding=True),
                         lambda c:c["r7_anchor_cost_overlap"].update(reused=0),
                         lambda c:c.update(r7_hybrid_small_cpu=True),
                         lambda c:c.update(r7_capacity_policy={"id":"b"*64,"packed_sha256":self.policy["packed_sha256"]})):
            bad=copy.deepcopy(r);mutation(bad)
            with self.assertRaises(ValueError):verify_resident_anchor(bad,self.job,self.policy)
    def test_job_and_admission(self):
        verify_job(self.job,self.c)
        for delta in (dict(qindex=8),dict(stream_ordered_io=False),dict(lane=dict(cpu=0,route="rolling-cpu")),dict(assets=self.m["assets"])):
            with self.assertRaises(ValueError):verify_job(dict(self.job,**delta),self.c)
        with self.assertRaisesRegex(ValueError,"external C02 admission"):
            execute(None,None,None,None,None,authorize=lambda *a:False)
    def test_native_placement_corrected_credits(self):
        from gpu_av1_cli import generated_plan,read_config
        for arm,sha,n in (("A","bf9aeb999da16c8ad62446cd979ff3b0593b05601c35ed892f7a18b9a8e4bcff",2),
                          ("B","1db4f281678aaff840001307421c8b5e2d180d2de04ab8c7ecc95c61f146cfac",3)):
            base=Path(os.environ["R7_TEMPLATE"]).with_name(f"BBB360-{arm}.json")
            with tempfile.TemporaryDirectory() as tmp:
                out=Path(tmp)/"new.json";pin=prepare_manifest(base,sha,out)
                m=read_config(out,pin)
                self.assertEqual(m["placement"]["caps"]["pinned_bytes"],n*3207384)
                with self.assertRaises(ValueError):generated_plan(m,affinity=set(range(n)))
                with patch("gop_placement.os.sched_getaffinity",return_value=set(range(n))):
                    _,lineage,plan,_=generated_preflight(m)
                r=lineage["gop_placement"]
                self.assertEqual(r["resident_anchor_pinned_per_lane"],3207384)
                self.assertEqual(r["caps"]["pinned_bytes"],n*3207384)
                self.assertEqual(len(plan["lanes"]),n)
                self.assertEqual(len(plan["placements"]),3)
                old,_=generated_plan(read_config(base,sha),affinity=set(range(n)))
                self.assertEqual(plan,old)
                print("native capacity plan",n,r["caps"]["pinned_bytes"],plan,flush=True)
    def test_worker_scope(self):
        import wide_persistent as wp
        kw=dict(context_info=dict(job_id=digest(self.job)),assets=self.job["assets"],
                expected_source_sha256=self.job["source_sha256"],frames=self.job["frames"])
        with patch.object(wp,"run",return_value="ok") as original:
            with worker_scope(self.job,self.c,self.policy):
                self.assertEqual(wp.run(**kw),"ok")
                self.assertEqual(original.call_args.kwargs["context_info"]["r7_capacity_policy"],self.policy)
                self.assertTrue(original.call_args.kwargs["context_info"]["r7_queued_result"])
                with self.assertRaisesRegex(ValueError,"worker binding"):
                    wp.run(**dict(kw,frames=2))
            self.assertIs(wp.run,original)
            self.assertEqual(original.call_count,1)
if __name__=="__main__":unittest.main()
