"""HW-R2 S01-S04: actual resource admission, layouts and transaction lifecycle."""
import argparse,ctypes as C,sys,unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch
from encode_cli import NativeCPU
from test_candidate_frontier import FrontierEmulator,requests
from test_adaptive_gpu import descriptor
from test_cdef import G
from resource_contract import COMPACT,FRONTIER,FULL,eligible,BufferTransaction,FrameEpoch
from candidate_frontier import plan
from driver import Device,D
import adaptive_gpu as gpu,ac_wire as ac

class Units(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.n=NativeCPU(LIB,G,qindex=160)
    def setUp(self):
        FrontierEmulator.native=self.n;FrontierEmulator.broken=None
        self.env=patch.dict("os.environ",{"GPU_AV1_EXPERIMENTAL_FRONTIER":"1","GPU_AV1_EXPERIMENTAL_SERIAL":"0","GPU_AV1_PROFILE_STAGES":"0"})
        self.env.start();self.addCleanup(self.env.stop)
        self.dev=patch.object(gpu,"Device",FrontierEmulator);self.dev.start();self.addCleanup(self.dev.stop)
    def test_cpu_resource_profile(self):
        p=self.n.hw_profile
        self.assertEqual(p.schema,"hw-r2.cpu.v1")
        self.assertEqual(tuple(x[0] for x in p.topology),p.affinity)
        self.assertEqual(p.affinity,(0,))
        self.assertTrue(all(len(x)==5 for x in p.caches))
    def test_variant_admission(self):
        p=dict(capabilities=["sm70"],max_threads_per_block=1024)
        self.assertEqual(eligible(COMPACT,p),COMPACT)
        with self.assertRaises(RuntimeError):eligible(FRONTIER,p)
        self.assertEqual(eligible(FRONTIER,p,True),FRONTIER)
        for q in (dict(p,capabilities=[]),dict(p,max_threads_per_block=32)):
            with self.assertRaises(RuntimeError):eligible(COMPACT,q)
    def test_transaction_lifetime(self):
        b=BufferTransaction((128,128),32,288)
        t=b.begin(COMPACT,b"abcd",12,1,1)
        with self.assertRaises(RuntimeError):b.begin(COMPACT,b"abcd",12,1,1)
        with self.assertRaises(RuntimeError):b.complete((0,COMPACT.id,12),bytes(12))
        with self.assertRaises(RuntimeError):b.complete(t,bytes(11))
        b.complete(t,bytes(12))
        t2=b.begin(COMPACT,b"abcd",12,1,1)
        self.assertNotEqual(t,t2)
        b.poison();b.retire(False)
        with self.assertRaises(RuntimeError):b.begin(COMPACT,b"abcd",12,1,1)
        b.retire(True);self.assertTrue(b.report()["failed"])
        self.assertEqual(b.report()["state"],"retired")
    def test_bounds(self):
        with self.assertRaises(RuntimeError):BufferTransaction((128,128),33,288)
        b=BufferTransaction((128,128),32,288)
        for raw,length,g,c in ((bytes(132),12,1,1),(b"abcd",132,1,1),(b"abc",12,1,1),(b"abcd",11,1,1),(b"abcd",12,2,2),(b"abcd",12,1,3)):
            with self.assertRaises(RuntimeError):b.begin(COMPACT,raw,length,g,c)
        self.assertEqual(b.state,"ready")
    def test_driver_transfer_ownership(self):
        d=Device.__new__(Device);d.closed=False;p=D(7);d.buffers=[(p,16)]
        d.transfer_bound(p,16)
        for ptr,n in ((D(7),16),(p,17),(p,0),(p,True)):
            with self.assertRaises(ValueError):d.transfer_bound(ptr,n)
    def test_trial_epoch_boundary(self):
        rs=tuple(replace(r,frame=2,trial=(64,(0,0)),reference_epoch=1) for r in requests())
        plan(rs,ac.scan_for,ac.validate_coeff)
        for change in (dict(trial=(64,(16,0))),dict(reference_epoch=0),dict(reference_epoch=2)):
            with self.assertRaises(RuntimeError):plan((rs[0],replace(rs[1],**change)),ac.scan_for,ac.validate_coeff)
    def test_frame_epoch_publication(self):
        e=FrameEpoch(16,4);p=bytes(16)
        with self.assertRaises(RuntimeError):e.begin(1,False,p)
        e.begin(0,True,None)
        with self.assertRaises(RuntimeError):e.begin(1,False,p)
        e.publish(0,p)
        with self.assertRaises(RuntimeError):e.begin(1,False,b"x"*16)
        e.begin(1,False,p)
        rs=tuple(replace(r,frame=1,trial=(64,(0,0)),reference_epoch=0) for r in requests())
        e.admit(rs)
        with self.assertRaises(RuntimeError):e.admit(requests())
        e.publish(1,b"x"*16)
        e.begin(2,True,None);e.publish(2,p)
        self.assertEqual(e.report()["published"],3)
    def test_actual_paths_and_failure(self):
        d=gpu.AdaptiveGPU(b"fake",self.n);a=descriptor(16,160,0)
        d.candidates([a]);d.score_candidates(16,a["prediction"],a["prediction"],[a["coeff"]],0)
        d.score_frontier(requests())
        m=d.close();self.assertEqual(m["buffer_transaction"]["completed"],3)
        self.assertEqual(m["buffer_transaction"]["state"],"retired")
        self.assertFalse(m["hardware_profile"]["physical"])
        d=gpu.AdaptiveGPU(b"fake",self.n);FrontierEmulator.broken="identity"
        with self.assertRaises(RuntimeError):d.score_frontier(requests())
        self.assertEqual(d.transaction.state,"poisoned")
        self.assertEqual(d.transaction.completed,0)
        with self.assertRaises(RuntimeError):d.close()
        self.assertEqual(d.transaction.state,"retired")
        self.assertTrue(d.d.context_destroyed)
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--native",type=Path,required=True)
    a=p.parse_args();LIB=a.native;unittest.main(argv=[sys.argv[0]],verbosity=2)
