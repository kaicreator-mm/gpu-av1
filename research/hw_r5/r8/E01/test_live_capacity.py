import os,unittest
from copy import deepcopy
from unittest.mock import patch
from live_capacity import load_inputs,plan,snapshot,GIB

class Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.inputs=load_inputs(os.environ["R7_HISTORY_ROOT"],os.environ["R7_C02_INPUT"])
    def choose(self,**kw):
        frames=kw.pop("frames",720)
        live=dict(idle=True,free_device=15*GIB,available_host=60*GIB,cpu_ids=[0,1,2,3])
        live.update(kw)
        return plan(*self.inputs,frames=frames,source_sha256=("532df733f8936a1ecd4feb0493f3920de869f227cf9cc550623e1c94a9a6b059" if frames==720 else "a"*64),live=live)
    def test_measured_and_native_long(self):
        for frames in (720,1080):
            r=self.choose(frames=frames)
            self.assertEqual(r["choice"]["sessions"],3)
            self.assertEqual(r["plan"]["placements"],[0,1,2]*(frames//360))
            self.assertEqual(r["peak_spooled"],4)
            self.assertTrue(r["ready_refill"])
            self.assertFalse(r["dispatch_authority"])
            self.assertGreater(r["choice"]["ratio_to_baseline"],1.7)
    def test_headroom(self):
        for opts in (dict(cpu_ids=[0,1]),dict(free_device=4*GIB)):
            r=self.choose(**opts)
            self.assertEqual(r["choice"]["sessions"],2)
            self.assertEqual(r["plan"]["placements"],[0,1,0]*2)
            self.assertEqual(r["peak_spooled"],3)
        self.assertEqual(self.choose(available_host=12*GIB)["status"],"HOLD")
        self.assertEqual(self.choose(cpu_ids=[12,13,14,15])["status"],"HOLD")
    def test_busy_no_planner(self):
        with patch("live_capacity.prepare") as p:
            self.assertEqual(self.choose(idle=False)["status"],"HOLD")
            p.assert_not_called()
    def test_bad_evidence(self):
        rows,templates,comp=deepcopy(self.inputs)
        rows[0]["output"]=("different",)
        with self.assertRaises(ValueError):
            plan(rows,templates,comp,frames=720,source_sha256="a"*64,live=dict(idle=True,free_device=15*GIB,available_host=60*GIB,cpu_ids=[0,1,2]))
    def test_actual_live_snapshot(self):
        live=snapshot()
        self.assertGreater(live["available_host"],0)
        self.assertGreaterEqual(live["free_device"],0)
        self.assertEqual(live["cpu_ids"],sorted(os.sched_getaffinity(0)))
        print("LIVE",live,flush=True)
        r=plan(*self.inputs,frames=720,source_sha256="532df733f8936a1ecd4feb0493f3920de869f227cf9cc550623e1c94a9a6b059",live=live)
        self.assertFalse(r["dispatch_authority"])
        if not live["idle"]:self.assertEqual(r["status"],"HOLD")
        print("LIVE_RESULT",r["status"],flush=True)

if __name__=="__main__":unittest.main()
