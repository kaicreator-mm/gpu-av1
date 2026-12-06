"""Dependency-free contract tests for the physical comparison runner."""
import copy,unittest
from physical_hw_r2 import CASES,FLAGS,plan,gate,isolated_environment,summary,check_metrics

class Tests(unittest.TestCase):
    def test_plans_and_isolation(self):
        for case in CASES:
            p=plan(case,"abba")
            self.assertEqual([r["arm"] for r in p["runs"]],["reference","candidate","candidate","reference"])
            self.assertEqual(p["runs"][0]["flags"],p["runs"][3]["flags"])
            self.assertEqual(p["runs"][1]["flags"],p["runs"][2]["flags"])
            for r in p["runs"]:
                self.assertEqual(set(r["flags"]),set(FLAGS))
                self.assertEqual(r["flags"]["GPU_AV1_PROFILE_STAGES"],"0")
                if case.startswith("s09-"):
                    for k in ("SMALL_SCORE","LOOP_FILTERS","FILTER_CHAIN","MOTION_WARP","PRED_SMALL"):
                        self.assertEqual(r["flags"]["GPU_AV1_EXPERIMENTAL_"+k],"0")
        e=isolated_environment({"GPU_AV1_CPU_COST_TABLE":"stale","GPU_AV1_EXPERIMENTAL_FILTER_CHAIN":"1","LD_LIBRARY_PATH":"cuda"},FLAGS)
        self.assertNotIn("GPU_AV1_CPU_COST_TABLE",e);self.assertEqual(e["GPU_AV1_EXPERIMENTAL_FILTER_CHAIN"],"0")
        self.assertEqual(e["LD_LIBRARY_PATH"],"cuda")
    def test_gates(self):
        d={"revision":"HW-R2","stage_gate":{"S09_host":"passed","S09_physical":"pending","A_physical_qualification":"blocked_until_S09_physical_pass"}}
        gate(plan("s09-resident","abba"),d)
        for c in CASES:
            if c.startswith("a"):
                with self.assertRaises(RuntimeError):gate(plan(c,"abba"),d)
        d["stage_gate"]["S09_physical"]="passed";d["stage_gate"]["A_physical_qualification"]="allowed"
        gate(plan("a05-combined","abba"),d)
    def test_separate_stages(self):
        with self.assertRaises(RuntimeError):plan("s09-serial","stages")
        p=plan("s09-resource","stages")
        self.assertEqual(len(p["runs"]),2)
        self.assertTrue(all(r["flags"]["GPU_AV1_PROFILE_STAGES"]=="1" for r in p["runs"]))
    def test_summary(self):
        p=plan("s09-root","abba")
        rows=[dict(arm=r["arm"],metrics={"wall_ms":t}) for r,t in zip(p["runs"],(10,8,9,11))]
        self.assertEqual(summary(p,rows)["median_ratio"],10.5/8.5)
        self.assertFalse(summary(p,rows)["promotion"])
        with self.assertRaises(RuntimeError):summary(p,rows[:3])
        rows[1]["metrics"]["wall_ms"]=float("nan")
        with self.assertRaises(RuntimeError):summary(p,rows)
    def test_metric_guards(self):
        p=plan("s09-root","abba");run=p["runs"][0]
        m={"wall_ms":10,"device":{"hardware_profile":{"physical":True,"capabilities":["sm70"]},
           "context_destroyed":True,"cleanup_errors":[],"ac":9799,"frame_epoch":{"published":2,"active":None},
           "device_plus_scratch":1024,"device_bytes":512,"buffer_transaction":{"completed":5583},
           "loop_filters":None,"launches":5583,"small_ac":0,"serial_batches":0,"resident_source":None}}
        check_metrics(p,run,m,9799)
        for k,v in (("context_destroyed",False),("ac",1),("launches",1),("small_ac",1),("device_plus_scratch",2**28)):
            bad=copy.deepcopy(m);bad["device"][k]=v
            with self.assertRaises(RuntimeError):check_metrics(p,run,bad,9799)
        bad=copy.deepcopy(m);bad["device"]["hardware_profile"]["physical"]=False
        with self.assertRaises(RuntimeError):check_metrics(p,run,bad,9799)
    def test_resource_and_chain_require_actual_consumption(self):
        p=plan("a05-wiener-chain","abba");run=p["runs"][1]
        m={"wall_ms":10,"codec_operations":{"counts":{"av1.filter.cdef:cuda.filter":2}},
           "device":{"hardware_profile":{"physical":True,"capabilities":["sm70"]},"context_destroyed":True,"cleanup_errors":[],
           "ac":9800,"frame_epoch":{"published":2,"active":None},"device_plus_scratch":1024,"device_bytes":512,
           "buffer_transaction":{"completed":2506},"launches":2568,"small_ac":0,"serial_batches":0,
           "resident_source":{"uploads":2,"retired":True,"groups":5343},
           "score_scheduler":{"waves":2262,"child_candidates":6690,"limits":{},"observations":{"identity":{"kind":"physical_cuda_host"}}},
           "loop_filters":{"calls":{"deblock":2,"cdef":2,"restoration":2},"launches":62,"chain_frames":2,"reused_uploads":6,"stage_waits":6,"chain_active":False,"publication_pending":False}}}
        check_metrics(p,run,m,9800)
        for k,v in (("reused_uploads",0),("publication_pending",True)):
            bad=copy.deepcopy(m);bad["device"]["loop_filters"][k]=v
            with self.assertRaises(RuntimeError):check_metrics(p,run,bad,9800)
if __name__=="__main__":unittest.main(verbosity=2)
