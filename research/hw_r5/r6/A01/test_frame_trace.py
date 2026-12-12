import unittest
from frame_trace import frame_trace,FRAME_KEYS,DISPATCH_KEYS

class Trace(unittest.TestCase):
    def fixture(self):
        rows=[];ex=[]
        for g in range(3):
            base=100000*g+100
            ex.append(dict(start_ns=base+10,end_ns=base+5000,committed_ns=base+6000,a01_dispatch_clock=dict(zip(DISPATCH_KEYS,[base,base+5,base+8,base+5100]))))
            for i in range(120):
                t=base+20+20*i
                rows.append(dict(evidence=dict(worker_frame=dict(a01_frame_clock=dict(zip(FRAME_KEYS,range(t,t+8)))),a01_parent_publish_begin_ns=base+5200+i)))
        return rows,ex
    def test_trace(self):
        r,e=self.fixture();s=frame_trace(r,e)
        self.assertEqual(s['metrics']['worker_frame']['median_ns'],7)
        self.assertEqual(s['metrics']['source_stage_host']['count'],360)
        self.assertIsNone(s['physical_cuda_intervals'])
    def test_bad_clock(self):
        r,e=self.fixture();r[0]['evidence']['a01_parent_publish_begin_ns']=1
        with self.assertRaises(ValueError):frame_trace(r,e)
    def test_incomplete(self):
        r,e=self.fixture()
        with self.assertRaises(ValueError):frame_trace(r[:-1],e)

if __name__=='__main__':unittest.main()
