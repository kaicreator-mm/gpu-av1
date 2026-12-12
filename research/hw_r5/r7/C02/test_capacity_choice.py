import unittest,os
from pathlib import Path
from copy import deepcopy
from capacity_choice import observation,select
class Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        root=Path(os.environ["R7_HISTORY_ROOT"]);m=root/"a01-runtime-g1/current-manifests";r=root/"a01-physical-g1"
        cls.rows=[observation(m/"BBB360-A.json","bf9aeb999da16c8ad62446cd979ff3b0593b05601c35ed892f7a18b9a8e4bcff",r/"BBB360-04-A/receipt.json","36104300c5fc1029deacd2727a5a5f1e6a461e471ec8661c06377c90b178d972"),
          observation(m/"BBB360-B.json","1db4f281678aaff840001307421c8b5e2d180d2de04ab8c7ecc95c61f146cfac",r/"BBB360-03-B/receipt.json","ad0939825d064ed547dff4e930300230f046ccee2fdc8f9a8063c0c54260f9d2")]
    def choose(self,**kw):
        args=dict(idle=True,available_host=60<<30,free_device=15<<30,cpu_lanes=3,baseline_sessions=2);args.update(kw)
        return select(self.rows,**args)
    def test_actual_pair(self):
        r=self.choose();self.assertEqual(r["sessions"],3);self.assertGreater(r["ratio_to_baseline"],1.7)
        self.assertFalse(r["formal_authority"]);self.assertTrue(r["guard_recheck_required"])
        print("historical_choice",r,flush=True)
    def test_busy(self):self.assertEqual(self.choose(idle=False)["status"],"HOLD")
    def test_resources(self):
        self.assertEqual(self.choose(cpu_lanes=2)["sessions"],2)
        self.assertEqual(self.choose(free_device=4<<30)["sessions"],2)
        self.assertEqual(self.choose(available_host=12<<30)["status"],"HOLD")
    def test_incomparable(self):
        r=deepcopy(self.rows);r[1]["output"]=("different",)
        with self.assertRaises(ValueError):select(r,idle=True,available_host=60<<30,free_device=15<<30,cpu_lanes=3,baseline_sessions=2)
    def test_unmeasured(self):
        self.assertEqual(self.choose(cpu_lanes=8)["sessions"],3)
        with self.assertRaises(ValueError):self.choose(baseline_sessions=4)
if __name__=="__main__":unittest.main()
