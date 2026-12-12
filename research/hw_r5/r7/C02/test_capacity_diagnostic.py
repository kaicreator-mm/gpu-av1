import os,unittest
from pathlib import Path
from capacity_diagnostic import diagnose
class Tests(unittest.TestCase):
    def setUp(self):
        d=Path(os.environ["R7_C02_ROOT"]).resolve()
        self.args=(d/"capacity-pair-g1",d/"capacity-pair-input-g1/BBB360-A.json","cbe5111dad8d0eb5c9622b603e2146d83098ca7e42ce162d3710d1affeeb68f4")
        self.kw=dict(report_sha="831bee3eeec820e251661fcd212ffa2eb6c610ea26d3d6ae2b16447886c61368",resource_sha="6e2cd901944f8eac287f3e6f0e43ccf32ffa3a7cc491a5b0c1ef7fab4ae0f84d",ledger_sha="7fbb87c4c5391e3628fc3260e14a49a1aca47dc70807bbf8f5b43b403802750a",composition_sha="b5caec5deb9c0fd525cc854e462e5d9c5f6a3897de97e9f8ca9b9707db3049b7")
    def test_actual_readback(self):
        import json
        r=diagnose(*self.args,**self.kw)
        self.assertEqual(r["original_attempt"],"FAIL")
        self.assertFalse(r["dispatch_authority"]);self.assertFalse(r["remaining_original_pair_dispatch"])
        self.assertEqual(r["frames"],360);self.assertEqual(r["counts"]["waves"],679782)
        self.assertEqual(r["counts"]["brackets"],4337);self.assertEqual(r["counts"]["samples"],10623)
        self.assertAlmostEqual(r["encode_merge_fps"],0.4971742934611454)
        self.assertEqual(r["ivf_sha256"],"f171d995ff0bad1435811f382b1c014a23541645748d6e1ba8e386c6b0ecc3ff")
        print(json.dumps(r,sort_keys=True),flush=True)
    def test_exact_failed_ledger(self):
        with self.assertRaisesRegex(ValueError,"evidence pin"):
            diagnose(*self.args,**dict(self.kw,ledger_sha="0"*64))
    def test_wrong_composition(self):
        with self.assertRaisesRegex(ValueError,"scoped incidental"):
            diagnose(*self.args,**dict(self.kw,composition_sha="0"*64))
if __name__=="__main__":unittest.main()
