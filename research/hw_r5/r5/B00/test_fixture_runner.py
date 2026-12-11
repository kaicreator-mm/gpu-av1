import pathlib,subprocess,sys,tempfile,unittest,shutil,json
from fixture_runner import run_fixture
from benchmark_core import sha256
class TestIntegrated(unittest.TestCase):
    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"),"missing tools")
    def test_actual_pipeline(self):
        with tempfile.TemporaryDirectory() as td:
            out=pathlib.Path(td)/"out"
            r=run_fixture(out)
            self.assertEqual(r["status"],"FIXTURE_INTEGRATION_ONLY")
            self.assertFalse(r["formal_authority"])
            self.assertEqual(len(r["runs"]),2)
            self.assertEqual(len({x["run_id"] for x in r["runs"]}),2)
            for x in r["runs"]:
                q=x["result"]
                self.assertEqual(q["keyframe_indices"],[0,6])
                self.assertTrue(q["dual_decoder_exact"])
                self.assertEqual(sha256(out/q["arm"]/"receipt.json"),x["receipt_sha256"])
            self.assertEqual(json.loads((out/"fixture-integration-receipt.json").read_text()),r)
            with self.assertRaises(FileExistsError):run_fixture(out)
    def test_cli_rejects_formal(self):
        p=subprocess.run([sys.executable,str(pathlib.Path(__file__).with_name("fixture_runner.py")),
                          "--formal","unused"],capture_output=True)
        self.assertNotEqual(p.returncode,0)
