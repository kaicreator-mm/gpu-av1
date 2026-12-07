"""Test actual cross admission guard without allocating workers or a GPU."""
import sys,unittest
from dataclasses import replace
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"g06i"))
import encode_cli
from score_provider import Provider
from candidate_frontier import Request
class Test(unittest.TestCase):
    def setUp(self):
        self.p=object.__new__(Provider);self.calls=[]
        self.p._submit=lambda r,c:self.calls.append((r,c))
        coeff=[0]*1024;coeff[1]=1
        self.r=Request(1,0,0,0,180,64,208,bytes(4096),bytes(4096),(tuple(coeff),),trial=(64,(0,0)),reference_epoch=0)
    def test_good(self):
        other=replace(self.r,x=2,ordinal=183)
        self.p.submit_cross(((self.r,),(other,)))
        self.assertEqual(self.calls,[((self.r,other),True)])
    def test_bad(self):
        for w in ((),((),),((self.r,),)*5,((self.r,),(self.r,)),((replace(self.r,frame=0,reference_epoch=-1),),),((replace(self.r,trial=(64,(4,0))),),),((replace(self.r,x=1),),),((self.r,),(replace(self.r,frame=2,reference_epoch=1,x=2),))):
            with self.subTest(wave_count=len(w)):
                with self.assertRaises(RuntimeError):self.p.submit_cross(w)
        self.assertFalse(self.calls)
if __name__=="__main__":unittest.main(verbosity=2)
