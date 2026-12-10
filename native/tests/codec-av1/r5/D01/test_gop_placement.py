import unittest
from types import SimpleNamespace
from gop_placement import generate

class Planner:
    sha='a'*64
    def __init__(self):self.calls=0
    def window(self,caps,lanes,sizes):
        self.calls+=1;t=[0,0];rows=[]
        for i,n in enumerate(sizes):
            lane=i%2;cost=lanes[9*lane+6+n-2];rows.append((lane,t[lane],t[lane]+cost));t[lane]+=cost
        return rows

class Tests(unittest.TestCase):
    def setUp(self):
        self.c=dict(snapshot=1,cpu_lanes=2,host_bytes=4<<30,pinned_bytes=0,device_bytes=1<<30,scratch_bytes=0,task_slots=2,event_slots=2,gpu_admitted=True)
        self.l=[dict(cpu=2,route='rolling-cpu',host_bytes=1<<28,pinned_bytes=0,device_bytes=0,scratch_bytes=0,cost_ns=[10,20,30]),dict(cpu=3,route='rolling-sm70',host_bytes=1<<28,pinned_bytes=0,device_bytes=1<<28,scratch_bytes=0,cost_ns=[8,16,24])]
        self.p=Planner()
    def run_plan(self,n=64,p=None):return generate(n,self.l,self.c,p or self.p,cost_source_sha256='b'*64,affinity={2,3})
    def test_bounded_cached_plan(self):
        plan,r=self.run_plan(19036);self.assertEqual(len(plan['placements']),4759);self.assertLessEqual(self.p.calls,2);self.assertEqual(len(r['windows']),595);self.assertFalse(r['physical_execution']);self.assertFalse(r['formal_authority'])
    def test_gpu_admission(self):
        self.c['gpu_admitted']=False
        with self.assertRaisesRegex(ValueError,'GPU admission'):self.run_plan()
    def test_bad_output_and_overlap(self):
        p=SimpleNamespace(sha='a'*64,window=lambda *args:[(0,0,1)]*8)
        with self.assertRaisesRegex(ValueError,'output binding'):self.run_plan(p=p)
        p.window=lambda *args:[(0,0,30)]*8
        with self.assertRaisesRegex(ValueError,'lane overlap'):self.run_plan(p=p)
    def test_unused_lane_compact(self):
        def only(*args):return [(1,i*24,(i+1)*24) for i in range(len(args[-1]))]
        p,r=self.run_plan(p=SimpleNamespace(sha='a'*64,window=only));self.assertEqual(p['lanes'],[dict(cpu=3,route='rolling-sm70')]);self.assertEqual(set(p['placements']),{0});self.assertEqual(r['used_lane_indices'],[1])
if __name__=='__main__':unittest.main()
