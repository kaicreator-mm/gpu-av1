"""Validate the frozen task graph, retained evidence and implementation gates."""
import json,subprocess,unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
D=ROOT/"docs/design/hardware-aware"
J=json.loads((D/"TASK_DAG.json").read_text())
T={t["id"]:t for t in J["tasks"]}
def ancestors(i,stack=()):
    if i in stack:raise ValueError("cycle: "+str(stack+(i,)))
    return {d for p in T[i]["depends_on"] for d in ({p}|ancestors(p,stack+(i,)))}
class Contract(unittest.TestCase):
    def test_identity_and_acyclic(self):
        self.assertEqual(J["revision"],"HW-R4")
        self.assertEqual(J["parent_issue"],28)
        self.assertEqual(len(T),len(J["tasks"]))
        for t in T.values():
            self.assertEqual(len(set(t["depends_on"])),len(t["depends_on"]))
            self.assertTrue(t["implementation"] and t["acceptance"])
            self.assertTrue(set(t["depends_on"])<=T.keys())
            self.assertNotIn(t["id"],ancestors(t["id"]))
        self.assertEqual(ancestors("Q02"),set(T)-{"Q02"})
    def test_architecture_before_specialization(self):
        self.assertTrue({"N02","N03","S01","D01","E01","E02","D02","X01","X02","B01"}<=ancestors("Q01"))
        self.assertIn("Q01",ancestors("A01"))
        self.assertTrue({"A01","Q01","I01"}<=ancestors("Q02"))
        expected="N03" if T["N02"]["status"]=="completed" else "N02"
        self.assertIn(expected,J["next_execution"]["priority"])
        self.assertTrue({"S01","D01","B01"}<=set(J["next_execution"]["priority"]))
        self.assertFalse(any(T[i]["status"]=="completed" for i in J["next_execution"]["priority"]))
        self.assertFalse(any(T[d]["status"]!="completed" for i in J["next_execution"]["priority"] for d in T[i]["depends_on"]))
        self.assertNotIn("B01",ancestors("N02"))
        self.assertNotIn("N02",ancestors("S01"))
        self.assertNotIn("S01",ancestors("D01"))
    def test_history(self):
        self.assertEqual(subprocess.check_output(["git","rev-parse",J["baseline"]+"^{tree}"],cwd=ROOT,text=True).strip(),J["baseline_tree"])
        for f in ("DESIGN.md","TASK_DAG.json","TASK_DAG.md"):
            self.assertEqual((D/"history/HW-R3"/f).read_bytes(),subprocess.check_output(["git","show",J["baseline"]+":docs/design/hardware-aware/"+f],cwd=ROOT))
        self.assertTrue(all((ROOT/r).is_file() for r in J["inherited_receipts"]))
    def test_status_and_gates(self):
        self.assertTrue({"B02","N01"}<={i for i,t in T.items() if t["status"]=="completed"})
        for i,t in T.items():
            if t["status"]=="completed":
                self.assertTrue(all(T[d]["status"]=="completed" for d in t["depends_on"]))
                self.assertEqual(t["host_acceptance"],"pass")
        if T["N02"]["status"]=="completed":
            self.assertEqual(J["stage_gate"]["native_session"],"key_only_scoped_pass")
            self.assertTrue((ROOT/J["latest_receipt"]).is_file())
        self.assertTrue(all(t["physical_acceptance"]!="pass" for t in T.values()))
        self.assertEqual(J["stage_gate"]["hotspot"],"deferred_until_Q01")
        self.assertIn("proposed",J["acceptance_contract"]["milestones"]["status"])
    def test_readable_view(self):
        md=(D/"TASK_DAG.md").read_text()
        for i,t in T.items():
            self.assertIn(f'| {i} | {t["title"]} | {", ".join(t["depends_on"]) or "—"} | {t["environment"]} | {t["status"]} |',md)
            for p in t["depends_on"]:self.assertIn(f"  {p} --> {i}\n",md)
if __name__=="__main__":unittest.main(verbosity=2)
