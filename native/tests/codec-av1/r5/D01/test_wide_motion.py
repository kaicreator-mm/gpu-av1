import hashlib,unittest,os
from wide_rolling import verify_motion
from wide_pipeline import validate_strategy
from wide_reference import INTERNAL
import test_wide_epoch

class Tests(unittest.TestCase):
    def test_motion_receipt(self):
        n=3;total=2550*n;used=2400*n
        m=dict(frames=n,computed_blocks=total,searches=used,launches=10*n,active=False,
               upload_bytes=2*INTERNAL[0]*INTERNAL[1]*3//2*n,download_bytes=total*12,
               fractional=dict(frames=n,computed_blocks=used,searches=used,launches=5*n,download_bytes=total*(24+6144)))
        r=dict(partition_motion_gpu=m)
        self.assertEqual(verify_motion(r,n)['consumed_regions'],7200)
        m['searches']-=1
        with self.assertRaisesRegex(ValueError,'coverage'):verify_motion(r,n)
    def test_explicit_route_excludes_unqualified_composition(self):
        p=dict(lanes=[dict(route='rolling-motion')])
        self.assertEqual(validate_strategy(p),dict(graph_pins=None,filter_pin=None,gpu_filters=False))
        with self.assertRaisesRegex(ValueError,'combination'):validate_strategy(p,filter_pin={})
    def test_rolling_selected_reference_digest(self):
        e=test_wide_epoch.Tests();e.setUp();e.step(0,e.a,None);e.step(1,e.b,e.a)
        p=e.o.begin(2,e.a,e.b);self.assertEqual(p.selected_index,0)
        e.e.begin(2,False,p.reference)
        self.assertEqual(e.e.reference_digest,hashlib.sha256(e.a).digest())
    def test_actual_planner_motion_variant(self):
        from gop_placement import NeutralPlacement,generate
        from pathlib import Path
        p=Path(os.environ['R5_MOTION_PLANNER'])
        planner=NeutralPlacement(p,hashlib.sha256(p.read_bytes()).hexdigest())
        lanes=[dict(cpu=0,route='rolling-cpu',host_bytes=1<<28,pinned_bytes=0,device_bytes=0,scratch_bytes=0,cost_ns=[100,200,300]),
               dict(cpu=1,route='rolling-motion',host_bytes=1<<28,pinned_bytes=0,device_bytes=1<<28,scratch_bytes=1<<27,cost_ns=[80,160,240])]
        caps=dict(snapshot=1,cpu_lanes=2,host_bytes=4<<30,pinned_bytes=0,device_bytes=1<<30,scratch_bytes=1<<30,task_slots=2,event_slots=2,gpu_admitted=True)
        plan,receipt=generate(32,lanes,caps,planner,cost_source_sha256='a'*64,affinity={0,1})
        self.assertEqual({l['route'] for l in plan['lanes']},{'rolling-cpu','rolling-motion'})
        self.assertFalse(receipt['physical_execution'])
if __name__=='__main__':unittest.main()
