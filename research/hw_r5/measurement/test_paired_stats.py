import copy
import json
import pathlib
import unittest
from paired_stats import analyze, ORDER

P = json.loads(pathlib.Path(__file__).with_name("protocol.json").read_text())

def sample(serial=100, mixed=80):
    return [[dict(mode=m, workload_sha256="fixture", output_sha256="oracle", useful_work=100,
                  wall_ns=serial if m=="serialized" else mixed, exact=True, safe=True)
             for m in ORDER] for _ in range(8)]

class Test(unittest.TestCase):
    def test_positive(self):
        a=analyze(sample(),P)
        self.assertTrue(a["positive_timing_evidence"])
        self.assertFalse(a["physical_qualification"])
    def test_equal(self): self.assertFalse(analyze(sample(100,100),P)["positive_timing_evidence"])
    def test_negative(self): self.assertFalse(analyze(sample(100,110),P)["positive_timing_evidence"])
    def test_incomplete(self):
        with self.assertRaises(ValueError): analyze(sample()[:-1],P)
    def test_bad_identity(self):
        a=sample();a[0][1]["output_sha256"]="other"
        with self.assertRaises(ValueError): analyze(a,P)
    def test_bad_work(self):
        a=sample();a[0][1]["useful_work"]=99
        with self.assertRaises(ValueError): analyze(a,P)
    def test_unsafe(self):
        a=sample();a[0][1]["safe"]=False
        with self.assertRaises(ValueError): analyze(a,P)
    def test_bad_order(self):
        a=sample();a[0][0],a[0][1]=a[0][1],a[0][0]
        with self.assertRaises(ValueError): analyze(a,P)
if __name__=="__main__": unittest.main()
