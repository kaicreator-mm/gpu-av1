import os,unittest,time,statistics
from pathlib import Path
from completed_measurement import project_completed
from measurement import project,digest
import json
class Tests(unittest.TestCase):
    def test_completed_pair(self):
        p=Path(os.environ["R7_B03_ROOT"])
        pins=[("A","bae725422b0cb095c256d50833692d43ea55f8f1c66ebff9b6401c320cdc2a01","4624dd5615f10de5214263d8960e14d28367e795accdad445111a9ec75ee1efe","f2fa2aaf0bab6b99473c42a9193591e15b773ecca0f07209493873b3ddcc5d9a"),
              ("B","ed70725aacb72ab37f9543e913aef94432a3316a015ceadac6a0351fd0b28097","3208f2f1ffa0b94ef35aba4f2ca55c1faf903206420f061e82abf122b3d6fb9a","a4f793d609cd186fddceb3726134c581558b6f6c141e45fc642d7abe059583ca")]
        def read(row):
            a,s,r,w=row;return project_completed(p/a/"b03.json",s,p/a/"report.json",r,p/(a+".resource.json"),w,source_sha="bc5e64847c906dfea8cd4734c8a0d1b26c03ffe3a871a028511d4f67fe3bd3b9")
        a,b=map(read,pins)
        self.assertEqual(a["ivf_sha256"],b["ivf_sha256"]);self.assertEqual(a["recon_sha256"],b["recon_sha256"])
        self.assertEqual(a["done_waits"],b["done_waits"]);self.assertEqual(b["queued_downloads"],3298)
        self.assertEqual(b["device_launches"],3313);self.assertIsNone(b["encode_fps"]);self.assertIsNone(b["sampled_gpu_active_percent"])
        with self.assertRaises(ValueError):read(("A","0"*64,*pins[0][2:]))
        times=[]
        for _ in range(100):
            t=time.perf_counter_ns();read(pins[1]);times.append(time.perf_counter_ns()-t)
        print("completed_projection_median_ns",statistics.median(times),flush=True)
    def test_historical_cost(self):
        p=Path(os.environ["R7_HISTORY_ROOT"])/"a01-physical-g1/BBB360-03-B/receipt.json"
        raw=json.loads(p.read_text());expected="a9cd929e448ad480b5af7139a823f5dc7b43ffb79392787dbd24d40d50929d08"
        times=[]
        for _ in range(100):
            t=time.perf_counter_ns();r=project(raw,expected);times.append(time.perf_counter_ns()-t)
        self.assertEqual(r["score_waves"],679782)
        print("history_projection_median_ns",statistics.median(times),flush=True)
if __name__=="__main__":unittest.main()
