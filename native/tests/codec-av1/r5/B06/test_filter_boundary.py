import unittest
from filter_boundary import FilterBoundary,ORDER
class Provider:
    geometry=(640,384)
    max_frames=4
    def deblock(self,b,g,*a):return bytes([1])*len(b)
    def cdef(self,b,g,*a):return bytes([2])*len(b)
    def restoration(self,b,g,*a):return bytes([3])*len(b)
class BoundaryTests(unittest.TestCase):
    g=(640,384);raw=bytes(368640)
    def chain(self,b):
        b.begin_frame(0,True,None);b.begin_filter_chain(0,self.raw,self.g,ORDER)
        x=b.deblock(self.raw,self.g);x=b.cdef(x,self.g);x=b.restoration(x,self.g)
        b.finish_filter_chain(0,x);b.publish_frame(0,x);return x
    def test_stale_reference(self):
        b=FilterBoundary(Provider(),ORDER);self.chain(b)
        with self.assertRaises(Exception):b.begin_frame(1,False,self.raw)
        self.assertTrue(b.failed);self.assertEqual(b.epoch.published,0)
    def test_partial_halo(self):
        b=FilterBoundary(Provider(),ORDER);b.begin_frame(0,True,None)
        with self.assertRaises(ValueError):b.begin_filter_chain(0,self.raw[:-1],self.g,ORDER)
        with self.assertRaises(ValueError):b.publish_frame(0,self.raw)
        self.assertEqual(b.epoch.published,-1)
    def test_identity_and_order(self):
        b=FilterBoundary(Provider(),ORDER);b.begin_frame(0,True,None);b.begin_filter_chain(0,self.raw,self.g,ORDER)
        with self.assertRaises(ValueError):b.deblock(bytes(bytearray(self.raw)),self.g)
        self.assertTrue(b.failed)
        b=FilterBoundary(Provider(),ORDER);b.begin_frame(0,True,None);b.begin_filter_chain(0,self.raw,self.g,ORDER)
        with self.assertRaises(ValueError):b.cdef(self.raw,self.g)
        self.assertEqual(b.epoch.published,-1)
    def test_omission_and_reuse(self):
        b=FilterBoundary(Provider(),());b.begin_frame(0,True,None);b.publish_frame(0,self.raw)
        b.begin_frame(1,False,self.raw);b.publish_frame(1,self.raw)
        self.assertEqual(b.epoch.published,1);self.assertEqual(b.records[1]["omitted"],list(ORDER))
    def test_completed_chain(self):
        b=FilterBoundary(Provider(),ORDER);x=self.chain(b)
        b.begin_frame(1,False,x)
        self.assertEqual(b.active["index"],1)
    def test_unsupported_profile(self):
        with self.assertRaises(ValueError):FilterBoundary(Provider(),("restoration","deblock"))
if __name__=="__main__":unittest.main()
