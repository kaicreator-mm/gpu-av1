import copy
import json
from pathlib import Path
import tempfile
import unittest
from query import load, query, TASKS, R8_TASKS


class Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = load()

    def test_every_consumer(self):
        for task in TASKS:
            r = query(self.data, task=task)
            self.assertEqual(r["status"], "ADVISORY_ONLY")
            self.assertTrue(r["rules"])
            self.assertFalse(r["formal_authority"])
            self.assertFalse(r["default_promotion"])
            self.assertFalse(r["dispatch_authority"])
            self.assertEqual(set(r["sources"]), {s for row in r["rules"] for s in row["sources"]})

    def test_r8_consumers(self):
        for task in R8_TASKS:
            r=query(self.data,task=task)
            self.assertEqual(r["status"],"ADVISORY_ONLY")
            self.assertFalse(r["dispatch_authority"])
            self.assertTrue(r["rules"])
            self.assertEqual(set(r["sources"]),{s for row in r["rules"] for s in row["sources"]}|{a["source"] for a in r["assets"]})
        r=query(self.data,task="R8-B02")
        self.assertTrue(any(a["disposition"]=="NEGATIVE_BOUNDARY" for a in r["assets"]))
        self.assertEqual(query(self.data,task="R8-R00")["baseline"]["affected_test_repair"],"14/14")
        self.assertTrue(any(a["disposition"]=="UNRESOLVED" for a in query(self.data,task="R8-F01")["assets"]))

    def test_r8_tamper(self):
        for mutate in (lambda d:d["r8"]["rule_consumers"].pop("R8-B02"),lambda d:d["r8"]["assets"][0].update(source="missing"),lambda d:d["r8"].update(authority="DISPATCH")):
            d=copy.deepcopy(self.data);mutate(d)
            with tempfile.TemporaryDirectory() as directory:
                path=Path(directory)/"index.json";path.write_text(json.dumps(d),encoding="utf-8")
                with self.assertRaises(ValueError):load(path)

    def test_c01_negative(self):
        r = query(self.data, task="C01", state="NEGATIVE")
        self.assertEqual([x["id"] for x in r["rules"]], ["EXP01-08"])
        self.assertEqual(r["rules"][0]["metrics"]["positive_brackets"], 0)
        self.assertGreater(r["rules"][0]["metrics"]["candidate_wall_ns"],
                           r["rules"][0]["metrics"]["baseline_wall_ns"])

    def test_c02_capacity(self):
        r = query(self.data, task="C02", domain="scheduling")
        row = next(x for x in r["rules"] if x["id"] == "EXP01-10")
        self.assertEqual(row["state"], "LIMITED")
        self.assertGreater(row["metrics"]["service_ratio"], 1.7)
        self.assertIn("Historical only", row["limits"])

    def test_c03_fixture_not_physical(self):
        r = query(self.data, task="C03", state="UNVERIFIED")
        self.assertEqual([x["id"] for x in r["rules"]], ["EXP01-11"])
        self.assertEqual(r["rules"][0]["evidence_kind"], "actual_subprocess_fixture")

    def test_no_match_and_invalid(self):
        self.assertEqual(query(self.data, task="E02", state="NEGATIVE")["status"], "NO_MATCH")
        with self.assertRaises(ValueError):
            query(self.data, task="UNKNOWN")

    def test_tamper(self):
        for mutate in (
            lambda d: d.update(formal_authority=True),
            lambda d: d["rules"][0].update(sources=["missing"]),
            lambda d: d["sources"]["B01"].update(blob="bad"),
            lambda d: d["rules"].append(copy.deepcopy(d["rules"][0])),
        ):
            d = copy.deepcopy(self.data)
            mutate(d)
            with tempfile.TemporaryDirectory() as directory:
                path = Path(directory) / "index.json"
                path.write_text(json.dumps(d), encoding="utf-8")
                with self.assertRaises(ValueError):
                    load(path)


if __name__ == "__main__":
    unittest.main()
