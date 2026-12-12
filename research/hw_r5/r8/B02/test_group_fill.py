import unittest,struct
from dataclasses import replace
from test_motion_frontier import MotionWave
from group_fill import batches,dispatch_waves
from motion_frontier import prepare,MOTION
import ac_wire as ac

class Tests(unittest.TestCase):
    def setUp(self):
        f=MotionWave();f.setUp();self.f=f.f
        a=f.requests[:6];b=tuple(replace(r,x=2,ordinal=r.ordinal+3) for r in a)
        self.waves=(a,b)
    def test_fill_and_restore(self):
        a,b=self.waves
        bs=tuple(batches(self.waves,ac.scan_for,ac.validate_coeff,self.f))
        self.assertEqual([len(v.requests) for v in bs],[9,3])
        self.assertEqual(tuple(r for v in bs for r in v.requests),a+b)
        old={}
        for w in self.waves:
            raw,_,ts=prepare(w,ac.scan_for,ac.validate_coeff,self.f)
            for i,t in enumerate(ts):
                off,j,c,o,s,st=struct.unpack_from("<6I",raw,i*24)
                old[id(t.request),j]=(raw[off:off+8+64*c+t.request.size**2],s,st)
        for v in bs:
            raw,length,ts=v.packed
            self.assertLessEqual(len(raw),MOTION.layout.max_input)
            self.assertLessEqual(length,MOTION.layout.max_output)
            for i,t in enumerate(ts):
                off,j,c,o,s,st=struct.unpack_from("<6I",raw,i*24)
                self.assertEqual((raw[off:off+8+64*c+t.request.size**2],s,st),old[id(t.request),j])
                self.assertEqual(o,t.offset)
        def fake(v):return tuple([dict(ordinal=r.ordinal,status="OK",tag=id(r)) for _ in r.vectors] for r in v.requests)
        got,count,peak=dispatch_waves(self.waves,ac.scan_for,ac.validate_coeff,self.f,fake)
        self.assertEqual((count,peak),(2,9))
        for w,vs in got:
            self.assertTrue(all(z["tag"]==id(r) for r,items in zip(w,vs) for z in items))
    def test_fail_before_dispatch(self):
        a,b=self.waves
        called=[]
        for ws in ((a,a),(a,tuple(replace(r,reference_epoch=-1) for r in b))):
            with self.assertRaises((ValueError,RuntimeError)):
                dispatch_waves(ws,ac.scan_for,ac.validate_coeff,self.f,lambda v:called.append(v))
        self.assertFalse(called)
    def test_two_candidates(self):
        ws=tuple(tuple(replace(r,vectors=r.vectors*2) for r in w) for w in self.waves)
        bs=tuple(batches(ws,ac.scan_for,ac.validate_coeff,self.f))
        self.assertEqual([len(v.packed[2]) for v in bs],[18,6])
    def test_invalid_response(self):
        with self.assertRaises(ValueError):
            dispatch_waves(self.waves,ac.scan_for,ac.validate_coeff,self.f,lambda b:())
if __name__=="__main__":unittest.main()
