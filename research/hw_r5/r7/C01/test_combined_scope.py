import os,unittest
from unittest.mock import patch
from types import SimpleNamespace
from contextlib import contextmanager
from candidate_scope import candidate_scope,run_candidate
import persistent_stream_io as io
import persistent_anchor as anchor
from queued_result_io import QueuedResultIO
class Tests(unittest.TestCase):
    def pin(self):
        return dict(path=os.environ["R7_PACKED_ANCHOR"],sha256="6da6918756077b32791a1738f6429d70040b0439b8ca3c361a48ba0368c7d85f")
    def test_combined_scope(self):
        oldio=io.OrderedIO;oldanchor=anchor.anchor_scope
        native=SimpleNamespace(d01_byte_pixels=True)
        def selected():return None
        import packed_anchor_adapter
        calls=[]
        @contextmanager
        def packed(n,ac,path,sha):
            calls.append((n,ac,path,sha));yield "anchor"
        selected.__globals__["ac"]=object()
        try:
            with patch.object(packed_anchor_adapter,"packed_scope",packed):
                with self.assertRaisesRegex(RuntimeError,"scope"):
                    with candidate_scope(double_io=False,deferred=True,prepared=True,queued_result=True,packed_pin=self.pin()):
                        self.assertIs(io.OrderedIO,QueuedResultIO)
                        with anchor.anchor_scope(True,native,selected) as v:self.assertEqual(v,"anchor")
                        raise RuntimeError("scope")
                self.assertEqual(calls,[(native,selected.__globals__["ac"],self.pin()["path"],self.pin()["sha256"])])
        finally:del selected.__globals__["ac"]
        self.assertIs(io.OrderedIO,oldio);self.assertIs(anchor.anchor_scope,oldanchor)
    def test_no_conflicting_io_or_bad_pin(self):
        for opts in (dict(double_io=True,queued_result=True),dict(double_io=False,packed_pin=dict(self.pin(),sha256="0"*64))):
            with self.assertRaises(ValueError):
                with candidate_scope(deferred=True,**opts):pass
    def test_entry_flags(self):
        import wide_persistent
        pin=self.pin()
        kw=dict(double_io=False,deferred=True,prepared=True,queued_result=True,packed_pin=pin,
                stream_ordered_io=True,motion_trials=True,resident_score=True,batch_score=True,
                anchor_reuse=True,byte_pixels=True,cpu_projection="avx2",context_info={})
        with patch.object(wide_persistent,"run",return_value="ok") as run:
            self.assertEqual(run_candidate(None,None,**kw),"ok")
            c=run.call_args.kwargs["context_info"]
            self.assertTrue(c["r7_queued_result"]);self.assertTrue(c["r7_prepared_launch"])
            self.assertEqual(c["r7_packed_anchor_sha256"],pin["sha256"])
            with self.assertRaises(ValueError):run_candidate(None,None,**dict(kw,anchor_reuse=False))
            self.assertEqual(run.call_count,1)
if __name__=="__main__":unittest.main()
