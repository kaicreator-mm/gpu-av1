import ctypes as C
import unittest
from types import SimpleNamespace
from driver import V,D,U
from motion_frontier import MOTION
from prepared_resident import PreparedResident
class Device:
    def __init__(self,ptrs):
        self.ctx=V(123);self.closed=False;self.buffers=[(x,8192) for x in ptrs]
        self.launches=self.node_executions=self.queries=0;self.guards=[];self.calls=[]
    def scratch_bound(self,kernel,grid,block):
        self.queries+=1;return 128*grid
    def guard_scratch(self,bound):
        if bound>2304:raise ValueError("cap")
        self.guards.append(bound)
    def launch(self,kernel,count,x,y,block,b,c,shared,stream,params,extra):
        self.calls.append((kernel.value,count,block,stream.value,
            C.cast(params[0],C.POINTER(D)).contents.value,
            C.cast(params[1],C.POINTER(D)).contents.value,
            C.cast(params[2],C.POINTER(U)).contents.value,
            C.cast(params[3],C.POINTER(D)).contents.value))
def setup():
    p=[D(10),D(20),D(30)]
    d=Device(p);g=SimpleNamespace(d=d,closed=False,failed=False,motion_trials=True,small_kernels={},
        transaction=SimpleNamespace(state="ready",active=None),stream=V(40),resident_kernel=V(50),ps=p[:2],source_ptr=p[2])
    a=PreparedResident(g);g.transaction.state="in_flight";g.transaction.active=(1,MOTION.id,12)
    return g,d,a
class Tests(unittest.TestCase):
    def test_cache_exact(self):
        g,d,a=setup()
        for count in (1,2,18,2,1,18):a.invoke(g.resident_kernel,count,MOTION.block)
        self.assertEqual(d.calls,[(50,c,64,40,10,20,c,30) for c in (1,2,18,2,1,18)])
        self.assertEqual(d.queries,1);self.assertEqual(d.launches,6);self.assertEqual(d.node_executions,6)
        self.assertEqual(a.report()["parameter_builds"],3);self.assertEqual(a.report()["cache_hits"],3)
        self.assertEqual(d.guards,[2304,128,256,2304,256,128,2304])
    def test_scope_and_drift(self):
        for mutate in (lambda g,d:setattr(g,"source_ptr",D(30)),lambda g,d:setattr(g.ps[0],"value",11),
            lambda g,d:d.buffers.pop(),lambda g,d:setattr(d.ctx,"value",124),lambda g,d:setattr(g.transaction,"state","ready"),
            lambda g,d:setattr(g,"failed",True)):
            g,d,a=setup();mutate(g,d)
            with self.assertRaises(ValueError):a.invoke(g.resident_kernel,1,64)
            self.assertEqual(d.launches,0)
    def test_grid_and_cap(self):
        g,d,a=setup()
        for n,b in ((0,64),(19,64),(1,32)):
            with self.assertRaises(ValueError):a.invoke(g.resident_kernel,n,b)
        def fail(x):raise ValueError("cap")
        d.guard_scratch=fail
        with self.assertRaises(ValueError):a.invoke(g.resident_kernel,1,64)
        self.assertEqual(d.launches,0)
if __name__=="__main__":unittest.main()
