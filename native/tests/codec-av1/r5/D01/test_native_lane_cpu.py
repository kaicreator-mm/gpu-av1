"""Actual native inverse on a nonzero CPU; no GPU allocation."""
import os,unittest
from unittest.mock import patch
from codec_aligned import NativeCPU

class Tests(unittest.TestCase):
    def test_explicit_native_lane(self):
        initial=os.sched_getaffinity(0)
        lane=next((c for c in sorted(initial) if c!=0),None)
        self.assertIsNotNone(lane)
        try:
            os.sched_setaffinity(0,{lane})
            with patch.dict('os.environ',{'OMP_NUM_THREADS':'1','GPU_AV1_CPU_WORKERS':'1'}):
                with self.assertRaisesRegex(RuntimeError,'native research CPU affinity'):
                    NativeCPU('missing')
                with self.assertRaisesRegex(RuntimeError,'diagnostic lane affinity'):
                    NativeCPU('missing',lane_cpu=0)
                n=NativeCPU(os.environ['R5_NATIVE_LIB'],(1920,1088),qindex=208,lane_cpu=lane)
                import ac_wire
                coeff=[0]*1024;coeff[0]=1;coeff[ac_wire.scan_for(32)[1]]=1
                b=dict(size=32,qindex=208,ordinal=0,coeff=coeff,prediction=[128]*1024)
                r=n.candidates([b])
                self.assertEqual(r[0]['status'],'OK')
                self.assertEqual(n.calls['native_ac'],1)
        finally:os.sched_setaffinity(0,initial)
if __name__=='__main__':unittest.main()
