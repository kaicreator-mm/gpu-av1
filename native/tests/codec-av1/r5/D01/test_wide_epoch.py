import unittest
from wide_epoch import rolling_epoch_type
from test_wide_reference import Rolling,Base,Plan,FRAME
from wide_reference import owner_type

class Epoch:
    def __init__(self,frame_bytes,max_frames):
        self.frame_bytes=frame_bytes;self.max_frames=max_frames;self.active=None;self.published=-1;self.published_count=0
    def publish(self,index,pixels):
        assert self.active[0]==index and len(pixels)==self.frame_bytes
        self.published=index;self.active=None;self.published_count+=1
    def report(self):return dict(published=self.published_count,last_epoch=self.published,active=self.active,admitted_frontier_groups=0)
class Tests(unittest.TestCase):
    def setUp(self):
        self.o=owner_type(Rolling,Base,Plan)(4);self.e=rolling_epoch_type(Epoch)(self.o,4);self.a=bytes(FRAME);self.b=bytes([9])*FRAME
    def step(self,i,raw,prev):
        p=self.o.begin(i,raw,prev);self.e.begin(i,p.key,p.reference);self.e.publish(i,raw);self.o.publish_selected(p,raw);return p
    def test_non_last(self):
        self.step(0,self.a,None);self.step(1,self.b,self.a);p=self.step(2,self.a,self.b)
        self.assertEqual(p.selected_index,0);self.step(3,self.b,self.a);self.assertEqual(self.e.report()['rolling_non_last'],2)
    def test_ref_identity(self):
        self.step(0,self.a,None);p=self.o.begin(1,self.b,self.a)
        with self.assertRaisesRegex(ValueError,'reference identity'):self.e.begin(1,False,bytes(bytearray(p.reference)))
        self.assertIsNone(self.e.active)
    def test_publication_requires_owner(self):
        p=self.o.begin(0,self.a,None);self.e.begin(0,True,None);self.o.abort()
        with self.assertRaisesRegex(ValueError,'publication binding'):self.e.publish(0,self.a)
    def test_stale_order(self):
        self.step(0,self.a,None)
        with self.assertRaisesRegex(ValueError,'epoch order'):self.e.begin(0,True,None)
if __name__=='__main__':unittest.main()
