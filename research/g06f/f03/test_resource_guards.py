import subprocess
import time
import unittest
from unittest.mock import patch
import run_session as r

class Guards(unittest.TestCase):
    def test_query_failure(self):
        good=subprocess.CompletedProcess([],0,"Tesla V100, 0, 0\n","")
        bad=subprocess.CompletedProcess([],1,"","query failed")
        with patch.object(r.subprocess,"run",side_effect=[good,bad]):
            with self.assertRaisesRegex(RuntimeError,"command failed"):
                r.gpu_snapshot()
    def test_remaining_deadline(self):
        with patch.object(r,"DEADLINE",time.monotonic()+0.25):
            self.assertGreater(r.remaining(120),0)
            self.assertLessEqual(r.remaining(120),0.25)
        with patch.object(r,"DEADLINE",time.monotonic()-1):
            with self.assertRaises(TimeoutError): r.remaining(120)
    def test_memory_scope(self):
        def read(p):
            if str(p)=="/proc/self/cgroup": return "0::/test.scope\n"
            if p.name=="memory.max": return "2147483648\n"
            if p.name=="memory.swap.max": return "0\n"
            raise AssertionError(str(p))
        with patch.object(r.Path,"read_text",read):
            self.assertEqual(r.require_memory_scope()["memory_max"],r.MAX_RSS)
        def invalid(p):
            return "max\n" if p.name=="memory.max" else read(p)
        with patch.object(r.Path,"read_text",invalid):
            with self.assertRaisesRegex(RuntimeError,"dedicated"): r.require_memory_scope()
    def test_child_timeout(self):
        with patch.object(r,"DEADLINE",time.monotonic()+0.15):
            with self.assertRaises(subprocess.TimeoutExpired):
                r.run(["sleep","2"])
if __name__=="__main__": unittest.main()
