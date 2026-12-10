import copy,json,pathlib,unittest
from comparator_matrix import plan,summarize

class TestMatrix(unittest.TestCase):
    def setUp(self):
        here=pathlib.Path(__file__).parent
        self.p=json.loads((here/"protocol-draft.json").read_text())
        self.t=json.loads((here/"tuning-manifest.json").read_text())
        self.m=plan(self.p,self.t)
    def receipts(self):
        return [dict(run_id=r["run_id"],ordinal=r["ordinal"],result=dict(r,
            dual_decoder_exact=True,fixed_gop_verified=True,keyframe_indices=[0,120,240],
            encode_ns=10**9+r["repeat"],payload_bytes=10000+r["crf"],psnr_db=40-r["crf"]/10,ssim=.9))
            for r in self.m["runs"]]
    def test_plan(self):
        self.assertEqual(self.m["run_count"],144)
        self.assertEqual(len({r["run_id"] for r in self.m["runs"]}),144)
        self.assertEqual(self.m,plan(self.p,self.t))
        self.assertNotEqual(self.m["runs"][0]["arm"],self.m["runs"][48]["arm"])
        self.assertEqual(self.m["status"],"DRAFT_PLAN_NOT_EXECUTION_AUTHORITY")
    def test_drift(self):
        for field,value in [("threads",8),("repeats",4),("gop",60),("quality_points",[28,36,44])]:
            p=copy.deepcopy(self.p);p["diagnostic_clips"][field]=value
            with self.assertRaises(ValueError):plan(p,self.t)
        t=copy.deepcopy(self.t);t["families"].append(t["families"][0])
        with self.assertRaises(ValueError):plan(self.p,t)
    def test_aggregation(self):
        rows=self.receipts()
        result=summarize(self.m,rows)
        self.assertEqual(len(result["points"]),48)
        self.assertEqual(result["independent_families"],3)
        self.assertFalse(result["product_qualified"])
        self.assertTrue(all(x["replicates"]==3 for x in result["points"]))
        for bad in (rows[:-1],rows+[rows[0]],list(reversed(rows)),[rows[1]]+rows[1:]):
            with self.assertRaises(ValueError):summarize(self.m,bad)
        for field,val in [("source_sha256","0"*64),("fixed_gop_verified",False),("dual_decoder_exact",False),
                          ("keyframe_indices",[0]),("encode_ns",0),("psnr_db",float("nan")),("threads",8)]:
            bad=copy.deepcopy(rows);bad[0]["result"][field]=val
            with self.assertRaises(ValueError):summarize(self.m,bad)
