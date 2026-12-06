"""A03 runner tests against archived physical reference metrics (not new GPU execution)."""
import copy,json,unittest
from physical_motion_special import CASES,HERE,plan,archived,validate,measure
from physical_hw_r2 import gate

class Tests(unittest.TestCase):
    def test_isolated_arms(self):
        for case in CASES:
            p=plan(case);runs=p["runs"]
            self.assertEqual([r["arm"] for r in runs],["reference","candidate","candidate","reference"])
            self.assertEqual(runs[0]["flags"],runs[3]["flags"])
            self.assertEqual(runs[1]["flags"],runs[2]["flags"])
            a,b=runs[0]["flags"],runs[1]["flags"]
            delta={k for k in a if a[k]!=b[k]}
            self.assertEqual(delta,{"GPU_AV1_EXPERIMENTAL_PRED_SMALL" if case.endswith("pred") else "GPU_AV1_EXPERIMENTAL_MOTION_WARP"})
            self.assertEqual(b["GPU_AV1_EXPERIMENTAL_SMALL_SCORE"],"0")
            self.assertEqual(b["GPU_AV1_EXPERIMENTAL_LOOP_FILTERS"],"0")
    def test_gate(self):
        d={"revision":"HW-R2","stage_gate":{"S09_host":"passed","S09_physical":"pending","A_physical_qualification":"blocked_until_S09_physical_pass"}}
        for case in CASES:
            with self.assertRaises(RuntimeError):gate(plan(case),d)
        d["stage_gate"]["S09_physical"]="passed";d["stage_gate"]["A_physical_qualification"]="allowed"
        for case in CASES:gate(plan(case),d)
    def test_archived_reference(self):
        for radius,half,size,fraction in ((16,False,6421,0),(32,False,6681,0),(32,True,6658,105)):
            r=archived(radius,half)
            self.assertEqual((r["bytes"],r["fractional_blocks"]),(size,fraction))
            for k in ("input_sha256","ivf_sha256","ledger_sha256","recon_sha256"):self.assertEqual(len(r[k]),64)
    def test_actual_reference_metric_shape(self):
        r=json.loads((HERE/"results/hw-r2-slice17-physical/motion-lifecycle.json").read_text())
        for case,label in (("fixed16-warp","fixed"),("batch32-pred","batch_half")):
            p=plan(case);m=next(a["metrics"] for a in r["runs"] if a["label"]==label and a["mode"]=="cuda")
            validate(m,p,p["runs"][0]["flags"])
            for key,val in (("launches",0),("context_destroyed",False),("device_plus_scratch",2**28)):
                b=copy.deepcopy(m);b["device"][key]=val
                with self.assertRaises(RuntimeError):validate(b,p,p["runs"][0]["flags"])
            with self.assertRaises(RuntimeError):validate(m,p,p["runs"][1]["flags"])
            b=copy.deepcopy(m);b["device"]["reference_residency"]["consumed_pairs"]=1
            with self.assertRaises(RuntimeError):validate(b,p,p["runs"][0]["flags"])
    def test_abba_summary(self):
        r=json.loads((HERE/"results/hw-r2-slice17-physical/motion-lifecycle.json").read_text())
        m=next(a["metrics"] for a in r["runs"] if a["label"]=="batch_half" and a["mode"]=="cuda")
        p=plan("batch32-pred");runs=[dict(arm=a["arm"],metrics=copy.deepcopy(m)) for a in p["runs"]]
        for a,t in zip(runs,(10,8,9,11)):a["metrics"]["wall_ms"]=t
        s=measure(p,runs);self.assertEqual(s["medians"]["reference"]["wall_ms"],10.5)
        self.assertEqual(s["medians"]["candidate"]["wall_ms"],8.5)
        self.assertTrue(s["both_candidate_runs_faster"])
        self.assertFalse(s["promotion"])
        with self.assertRaises(RuntimeError):measure(p,runs[:3])
if __name__=="__main__":unittest.main(verbosity=2)
