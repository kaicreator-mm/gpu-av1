"""C03 consumes the C02 opt-in composition; tests do not dispatch GPU work."""
import json,os,unittest
from pathlib import Path
from unittest.mock import patch
from types import SimpleNamespace
from long_windows import prepare,execute
from stream_output import digest_file
from schedule_portfolio import digest

class Tests(unittest.TestCase):
    def setUp(self):
        d=Path(os.environ["R7_C02_INPUT"]).resolve()
        def pin(p):return dict(path=str(p),sha256=digest_file(p))
        self.comp=pin(d/"composition.json")
        self.templates={n:pin(d/f"BBB360-{a}.json") for n,a in ((2,"A"),(3,"B"))}
    def test_native_long_credits(self):
        for n in (2,3):
            for frames in (720,1080):
                p,c,m=prepare(self.templates[n],frames=frames,source_sha256="a"*64,
                    affinity=set(range(n)),composition_pin=self.comp)
                self.assertEqual(c["input_lineage"]["gop_placement"]["caps"]["pinned_bytes"],n*3207384)
                self.assertEqual(c["r7_capacity_policy"]["id"],self.comp["sha256"])
                self.assertEqual(p["placements"],([0,1,0] if n==2 else [0,1,2])*(frames//360))
                self.assertEqual(c["r7_long_window"]["plan_id"],digest(p))
    def test_bad_composition(self):
        with self.assertRaises(ValueError):
            prepare(self.templates[3],frames=720,source_sha256="a"*64,affinity={0,1,2},
                    composition_pin=dict(self.comp,sha256="0"*64))
    def test_authorize_before_open(self):
        with patch("long_windows.os.sched_getaffinity",return_value={0,1,2}),patch("long_windows.raw_input") as raw:
            seen=[]
            def refuse(plan,ctx):
                seen.append(ctx);return False
            with self.assertRaisesRegex(ValueError,"external long window admission"):
                execute(template_pin=self.templates[3],frames=720,source_sha256="a"*64,
                        source="none",out="none",authorize=refuse,composition_pin=self.comp,ready_refill=True)
            raw.assert_not_called()
            self.assertEqual(seen[0]["r7_capacity_policy"]["id"],self.comp["sha256"])
            self.assertTrue(seen[0]["r7_ready_refill_requested"])
    def test_worker_handoff_reuse(self):
        import capacity_pipeline as cp
        import persistent_handoff as handoff
        import encode_cli
        original=handoff.consume
        comp,_=cp.policy_from(self.comp["path"],self.comp["sha256"])
        def run(*a,**kw):
            self.assertEqual(kw["assets"]["cubin"],comp["cubin"])
            self.assertTrue(kw["ready_refill"]);self.assertEqual(kw["completed_window"],1)
            self.assertTrue(callable(kw["launch"]))
            self.assertIs(handoff.consume.func,original)
            self.assertEqual(handoff.consume.keywords["resident_anchor_policy"],kw["context"]["r7_capacity_policy"])
            return "ok"
        with patch("long_windows.os.sched_getaffinity",return_value={0,1,2}),patch("long_windows.raw_input"),patch("long_windows.run",side_effect=run):
            self.assertEqual(execute(template_pin=self.templates[3],frames=720,source_sha256="a"*64,
                source="none",out="none",authorize=lambda *a:True,composition_pin=self.comp,ready_refill=True),"ok")
        self.assertIs(handoff.consume,original)
if __name__=="__main__":unittest.main()
