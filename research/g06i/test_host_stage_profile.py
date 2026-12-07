import unittest
from host_stage_profile import StageProfile,profile_host
class Tests(unittest.TestCase):
    def test_nested_exclusive(self):
        ticks=iter((0,2,7,12));p=StageProfile(lambda:next(ticks))
        inner=p.wrap(lambda:42,"inner");outer=p.wrap(lambda:inner(),"outer")
        self.assertEqual(outer(),42)
        r=p.report(15);self.assertEqual(r["classified_ns"],12);self.assertEqual(r["unclassified_ns"],3)
        self.assertEqual(r["stages"]["inner"]["exclusive_ns"],5);self.assertEqual(r["stages"]["outer"]["exclusive_ns"],7)
    def test_error_unwinds(self):
        ticks=iter((0,3));p=StageProfile(lambda:next(ticks))
        def fail():raise ValueError("test")
        with self.assertRaises(ValueError):p.wrap(fail,"error")()
        self.assertEqual(p.report(5)["classified_ns"],3)
    def test_disabled(self):
        with profile_host(False) as r:self.assertIsNone(r)
if __name__=="__main__":unittest.main(verbosity=2)
