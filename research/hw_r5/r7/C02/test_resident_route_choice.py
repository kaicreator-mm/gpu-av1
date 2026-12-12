import unittest,os
from pathlib import Path
from resident_route_choice import compare_resident

class Tests(unittest.TestCase):
    def setUp(self):
        root=Path(os.environ["R7_INCREMENT03"])
        a=root/"B01/closed-loop-g1/C";b=root/"C01/integrated-g3/C"
        self.args=(a/"b01.json","c8971a6d4de2ddb0b3c99a9c8d81d439a80d0274f9049a37a20d00c3ae09dcd3",b/"c01.json","0169b34679ae76bcbc00f8f7f8e3386d3bee6310825408c03f5478604703c02e")
        self.kw=dict(baseline_report=(a/"report.json","2f65ee14b53b520b66e30856a1438bdb042e229ee013161838b2aaf261f867be"),candidate_report=(b/"report.json","da8f73fa2ab9c0febba70da0f88e8923dc5e0578a8ec16af6f36f3c19b9d4153"),same_source_pin="bc5e64847c906dfea8cd4734c8a0d1b26c03ffe3a871a028511d4f67fe3bd3b9")
    def test_actual_negative(self):
        r=compare_resident(*self.args,**self.kw)
        self.assertEqual(r["selected"],"resident_gpu")
        self.assertLess(r["observed_service_ratio"],1)
        self.assertEqual(r["positive_brackets"],0)
        self.assertEqual(r["cpu_groups"],3707)
        self.assertTrue(r["fresh_pair_required"])
        self.assertFalse(r["default_promotion"])
        print("resident_choice",r,flush=True)
    def test_source_drift(self):
        with self.assertRaises(ValueError):compare_resident(*self.args,**dict(self.kw,same_source_pin="0"*64))
    def test_receipt_drift(self):
        with self.assertRaises(ValueError):compare_resident(*self.args[:3],"0"*64,**self.kw)
    def test_report_drift(self):
        with self.assertRaises(ValueError):compare_resident(*self.args,**dict(self.kw,candidate_report=(self.kw["candidate_report"][0],"0"*64)))
if __name__=="__main__":unittest.main()
