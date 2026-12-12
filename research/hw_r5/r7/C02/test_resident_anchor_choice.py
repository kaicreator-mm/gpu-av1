import unittest,os,json,hashlib,tempfile
from pathlib import Path
from resident_route_choice import rank_resident_anchor

class Tests(unittest.TestCase):
    def setUp(self):
        root=Path(os.environ["R7_INCREMENT03"])
        a=root/"B01/closed-loop-g1/C"; h=root/"C01/integrated-g3/C"; b=root/"C01/resident-anchor-g1/C"
        self.args=(a/"b01.json","c8971a6d4de2ddb0b3c99a9c8d81d439a80d0274f9049a37a20d00c3ae09dcd3",h/"c01.json","0169b34679ae76bcbc00f8f7f8e3386d3bee6310825408c03f5478604703c02e",b/"c01.json","599ece33286d8818b1e2bc654d0e48ffe1a1809e75e43dde674a6be8b595b45d")
        self.kw=dict(baseline_report=(a/"report.json","2f65ee14b53b520b66e30856a1438bdb042e229ee013161838b2aaf261f867be"),hybrid_report=(h/"report.json","da8f73fa2ab9c0febba70da0f88e8923dc5e0578a8ec16af6f36f3c19b9d4153"),anchor_report=(b/"report.json","2a8bf06e2cd9190a8e248d428e92859e9b6392289007aafd1977d45f40298549"),anchor_resource=(b.parent/"C.resource.json","f846be6b04e5112cb89196c6dacc926fad76d8f9c5927296b9467378d15a9560"),same_source_pin="bc5e64847c906dfea8cd4734c8a0d1b26c03ffe3a871a028511d4f67fe3bd3b9")
    def test_actual_route_priority(self):
        r=rank_resident_anchor(*self.args,**self.kw)
        self.assertEqual(r["next_diagnostic"],"resident_anchor")
        self.assertEqual(r["selected"],"resident_gpu")
        self.assertEqual((r["positive_brackets"],r["sampled"]),(51,52))
        self.assertGreater(r["observed_ratio_vs_hybrid"],1.23)
        self.assertLess(r["observed_wall_throughput_ratio"],1.05)
        self.assertFalse(r["clears_historical_margin"])
        self.assertTrue(r["capacity_measurement_required"])
        self.assertFalse(r["dispatch_authority"])
        self.assertFalse(r["default_promotion"])
        print("resident_anchor_choice",json.dumps(r,sort_keys=True),flush=True)
    def test_pin_drift(self):
        with self.assertRaises(ValueError):rank_resident_anchor(*self.args[:-1],"0"*64,**self.kw)
    def test_resource_failure(self):
        with tempfile.TemporaryDirectory() as tmp:
            res=json.loads(self.kw["anchor_resource"][0].read_text());res["window"]["swap_out_pages"]=1
            p=Path(tmp)/"bad.json";p.write_text(json.dumps(res))
            with self.assertRaisesRegex(ValueError,"resource evidence"):
                rank_resident_anchor(*self.args,**dict(self.kw,anchor_resource=(p,hashlib.sha256(p.read_bytes()).hexdigest())))
    def test_provider_drift(self):
        with tempfile.TemporaryDirectory() as tmp:
            report=json.loads(self.kw["anchor_report"][0].read_text());report["context"]["r7_hybrid_small_cpu"]=True
            p=Path(tmp)/"bad.json";p.write_text(json.dumps(report))
            with self.assertRaisesRegex(ValueError,"resident-only route"):
                rank_resident_anchor(*self.args,**dict(self.kw,anchor_report=(p,hashlib.sha256(p.read_bytes()).hexdigest())))
if __name__=="__main__":unittest.main()
