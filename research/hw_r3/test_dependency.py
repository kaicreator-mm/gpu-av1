import unittest
from dependency import frame_graph,Readiness
class TestDependency(unittest.TestCase):
    def finish(self,r,name,frame=1,ref=0):r.complete(f"{frame}:{name}",frame=frame,reference=ref)
    def test_inter_parallel_numeric_ordered_commit(self):
        r=Readiness(frame_graph(1,0,2,2),0)
        for n in ("source","reference","motion"):self.finish(r,n)
        self.assertEqual({n.sb for n in r.ready()},{0,1,2,3})
        for s in (3,2,1,0):self.finish(r,f"numeric:{s}")
        with self.assertRaisesRegex(RuntimeError,"unready"):self.finish(r,"context:3")
        for s in range(4):
            self.finish(r,f"context:{s}");self.finish(r,f"commit:{s}")
        self.finish(r,"entropy");self.finish(r,"publish")
        self.assertEqual(r.report()["completed"],r.report()["total"])
    def test_intra_causal(self):
        r=Readiness(frame_graph(0,None,2,2))
        self.finish(r,"source",0,None)
        self.assertEqual([n.sb for n in r.ready()],[0])
        with self.assertRaisesRegex(RuntimeError,"unready"):self.finish(r,"numeric:1",0,None)
        for n in ("numeric:0","context:0","commit:0"):self.finish(r,n,0,None)
        self.assertEqual([n.sb for n in r.ready()],[1])
    def test_reference_epoch(self):
        r=Readiness(frame_graph(2,1,2,1),0)
        with self.assertRaisesRegex(RuntimeError,"unpublished"):self.finish(r,"reference",2,1)
        with self.assertRaisesRegex(RuntimeError,"stale"):self.finish(r,"source",2,0)
        with self.assertRaisesRegex(RuntimeError,"reference epoch"):frame_graph(2,0,2,1)
    def test_filter_publication_and_duplicate(self):
        r=Readiness(frame_graph(1,0,1,1,("deblock","cdef","restoration")),0)
        for n in ("source","reference","motion","numeric:0","context:0","commit:0","entropy"):self.finish(r,n)
        with self.assertRaisesRegex(RuntimeError,"unready"):self.finish(r,"publish")
        for n in ("deblock","cdef","restoration","publish"):self.finish(r,n)
        with self.assertRaisesRegex(RuntimeError,"duplicate"):self.finish(r,"publish")
if __name__=="__main__":unittest.main(verbosity=2)
