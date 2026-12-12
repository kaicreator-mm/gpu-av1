import unittest
from pathlib import Path
from test_resident_window import API
from wide_resident import WideResidentWindow,FRAME,WAVES
from wide_resident_sources import generate,replace_one,PINS
from wide_region_graph import verify_resident_frame

class WideAPI(API):
    def end(self):
        rc,z=super().end();delta=(2-self.reused)*(FRAME-368640);z[2]+=delta;self.total[2]+=delta
        return rc,z

class Tests(unittest.TestCase):
    def make(self):
        w=WideResidentWindow('fake',Path('cubin'),2,api_factory=WideAPI);self.addCleanup(w.abort);return w
    def test_retained_reference_and_actual_extent(self):
        w=self.make();a=bytes(FRAME);b=bytes([1])*FRAME
        for source in (a,b):
            w.begin(source,a)
            for _ in range(WAVES):w.run(w,None,None,None,3)
            r=w.end();verify_resident_frame(r,{'ready':3*WAVES})
        r=w.finish();self.assertEqual((r['frames'],r['reference_reuses'],r['context_destroyed']),(2,1,1));self.assertEqual(r['h2d'],3*FRAME+6*WAVES*40)
    def test_wrong_extent_or_incomplete(self):
        w=self.make()
        with self.assertRaisesRegex(ValueError,'frame binding'):w.begin(bytes(368640),bytes(368640))
        w=self.make();w.begin(bytes(FRAME),bytes(FRAME));w.run(w,None,None,None,1)
        with self.assertRaisesRegex(ValueError,'frame evidence'):w.end()
    def test_wrong_transfer(self):
        d=dict(frame_complete=1,reference_reused=0,waves=WAVES,proofs=WAVES,items=WAVES,launches=3*WAVES,h2d=2*FRAME+40*WAVES-1,d2h=1)
        with self.assertRaisesRegex(ValueError,'frame proof'):verify_resident_frame(d,{'ready':WAVES})
    def test_source_drift_and_exact_anchor(self):
        with self.assertRaisesRegex(ValueError,'upstream drift'):generate({n:b'' for n in PINS},'unused')
        with self.assertRaisesRegex(ValueError,'source anchor'):replace_one('x x','x','y')
        self.assertEqual(replace_one('a x b','x','y'),'a y b')
if __name__=='__main__':unittest.main()
