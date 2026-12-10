import tempfile,unittest
from pathlib import Path
from fractions import Fraction
from source_admission import framehash
class TestPts(unittest.TestCase):
    def test_pts(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)/"f";h="a"*64
            def write(pts):
                p.write_text("#tb 0: 1/30\n"+"".join(f"0, {i}, {v}, 1, 100, {h}\n" for i,v in enumerate(pts)))
            write([0,1,2]);self.assertEqual(framehash(p,30,3,frame_bytes=100),[h]*3)
            write([2,3,4]);self.assertEqual(framehash(p,30,3,Fraction(1,15),100),[h]*3)
            with self.assertRaises(ValueError):framehash(p,30,3,Fraction(1,15),101)
            for wrong in ([0,1],[0,2,3],[0,1,1],[1,2,3]):
                write(wrong)
                with self.assertRaises(ValueError):framehash(p,30,3)
    def test_coarse_source_clock(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)/"f";h="a"*64
            def write(pts):
                p.write_text("#tb 0: 1/1000\n"+"".join(f"0, {i}, {v}, 1, 100, {h}\n" for i,v in enumerate(pts)))
            write([0,33,67,100]);self.assertEqual(framehash(p,30,4,source_tick=Fraction(1,1000)),[h]*4)
            for wrong in ([0,34,67,100],[0,33,33,100],[0,33,67,101]):
                write(wrong)
                with self.assertRaises(ValueError):framehash(p,30,4,source_tick=Fraction(1,1000))
if __name__=="__main__":unittest.main()
