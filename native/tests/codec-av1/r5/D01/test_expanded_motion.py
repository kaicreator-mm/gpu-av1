import unittest
from types import SimpleNamespace
from expanded_motion import Motion
from wide_reference import FRAME
class MotionTest(unittest.TestCase):
    def test_owner_lifecycle(self):
        class Epoch:
            def __init__(self,o,n):self.active=None;self.published=-1
            def begin(self,i,k,r):self.active=(i,i-1)
            def publish(self,i,p):self.active=None;self.published=i
            def report(self):return dict(published=self.published)
        class Provider:
            def __init__(self,o,**kw):self.o=o;self.kw=kw;self.pair=None
            def allocate(self):self.ptr=self.o.source_ptr
            def publish(self,i):self.pair=None
            def search(self,*a):return (0,16),0
            def report(self):return dict(active=False,frames=1,shared_source_frames=1,upload_bytes=FRAME,searches=1,launches=10,fractional=dict(frames=1,searches=1,launches=5))
        d=SimpleNamespace(event=lambda:object());w=SimpleNamespace(index=-1,frame=None,pending=None,d=d,ps=[object(),object(),object()])
        m=Motion(w,object(),object(),2,provider=Provider,epoch_factory=Epoch)
        self.assertIs(m.motion.ptr,w.ps[2]);self.assertIsNone(m.stream)
        raw=bytes(FRAME)
        for i in range(2):
            m.begin_frame(i,i==0,None);m.stage_source(i,raw);w.index=i;w.frame=raw
            if i:self.assertEqual(m.search(),((0,16),0))
            w.frame=None;m.publish_frame(i,raw)
        self.assertEqual(m.finish(2)['launches'],15)
        with self.assertRaises(ValueError):m.search()
        self.assertTrue(m.failed)
