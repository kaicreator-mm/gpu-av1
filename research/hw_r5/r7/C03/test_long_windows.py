import os,unittest,json
from pathlib import Path
from copy import deepcopy
from unittest.mock import patch
from long_windows import prepare,execute
from wide_pipeline import validate_plan,validate_long_binding,long_groups
class Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pin=dict(path=os.environ["R7_TEMPLATE"],sha256="1db4f281678aaff840001307421c8b5e2d180d2de04ab8c7ecc95c61f146cfac")
        cls.source="a"*64
    def test_actual_native_plan(self):
        for n in (720,1080):
            plan,ctx,m=prepare(self.pin,frames=n,source_sha256=self.source,affinity={0,1,2})
            self.assertEqual(validate_plan(plan,n,{0,1,2},gop=120,gpu_sessions=3,long_window=True),[120]*(n//120))
            self.assertEqual(len(plan["lanes"]),3)
            self.assertEqual([w["first_frame"] for w in ctx["r7_long_window"]["windows"]],list(range(0,n,360)))
            self.assertEqual([w["first_gop"] for w in ctx["r7_long_window"]["windows"]],list(range(0,n//120,3)))
            self.assertEqual(ctx["r7_long_window"]["source_sha256"],self.source)
            print("native_long_plan",n,plan["placements"],ctx["r7_long_window"]["plan_id"],flush=True)
            with self.assertRaises(ValueError):validate_plan(plan,n,{0,1,2},gop=120,gpu_sessions=3)
    def test_tamper(self):
        plan,ctx,m=prepare(self.pin,frames=720,source_sha256=self.source,affinity={0,1,2})
        c=deepcopy(ctx);c["r7_long_window"]["windows"][1]["first_frame"]=0
        with self.assertRaises(ValueError):validate_long_binding(plan,720,self.source,c,3)
        with self.assertRaises(ValueError):validate_long_binding(plan,720,"b"*64,ctx,3)
        p=deepcopy(plan);p["placements"]=[0,0,0,1,2,2]
        with self.assertRaises(ValueError):validate_plan(p,720,{0,1,2},gop=120,gpu_sessions=3,long_window=True)
    def test_bounded_and_refusal(self):
        for n in (360,480,721,1440):
            with self.assertRaises(ValueError):prepare(self.pin,frames=n,source_sha256=self.source,affinity={0,1,2})
        with patch("long_windows.os.sched_getaffinity",return_value={0,1,2}),patch("long_windows.raw_input") as src:
            with self.assertRaisesRegex(ValueError,"external long window admission"):
                execute(template_pin=self.pin,frames=720,source_sha256=self.source,source="none",out="none",authorize=lambda *a:False)
            src.assert_not_called()
    def test_entry(self):
        import encode_cli
        with patch("long_windows.os.sched_getaffinity",return_value={0,1,2}),patch("long_windows.raw_input") as raw,patch("long_windows.run",return_value="ok") as run:
            self.assertEqual(execute(template_pin=self.pin,frames=720,source_sha256=self.source,source="fixture",out="out",authorize=lambda *a:True),"ok")
            raw.assert_called_once_with("fixture",720,self.source)
            kw=run.call_args.kwargs
            self.assertTrue(kw["long_window"]);self.assertEqual(kw["completed_window"],1);self.assertEqual(kw["frames"],720)
            self.assertEqual(kw["gpu_sessions"],3);self.assertEqual(kw["gop"],120)
if __name__=="__main__":unittest.main()
