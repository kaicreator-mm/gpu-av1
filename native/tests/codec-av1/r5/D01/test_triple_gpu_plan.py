import os,unittest
from pathlib import Path
from unittest.mock import patch
from gop_placement import NeutralPlacement,generate
from wide_pipeline import validate_plan
from stream_output import digest_file
from panel_host import PanelHost,gpu_sample

class Triple(unittest.TestCase):
    def test_real_triple_planner(self):
        lib=Path(os.environ['D01_DUAL_PLANNER']).resolve()
        p=NeutralPlacement(lib,digest_file(lib),gop=120,gpu_sessions=3)
        lanes=[dict(cpu=i,route='rolling-motion',host_bytes=2<<30,pinned_bytes=3133440,device_bytes=1<<30,scratch_bytes=1<<27,cost_ns=[700_000_000_000]) for i in range(3)]
        caps=dict(snapshot=1,cpu_lanes=3,host_bytes=12<<30,pinned_bytes=3*3133440,device_bytes=3<<30,scratch_bytes=3<<27,task_slots=3,event_slots=3,gpu_admitted=True)
        kw=dict(cost_source_sha256='a'*64,affinity={0,1,2},gop=120,gpu_sessions=3)
        plan,receipt=generate(360,lanes,caps,p,**kw)
        self.assertEqual(set(plan['placements']),{0,1,2})
        self.assertEqual(receipt['gpu_sessions'],3)
        self.assertEqual([s['start_ns'] for s in receipt['windows'][0]['steps']],[0]*3)
        for n,l,c in ((240,lanes,caps),(360,lanes,dict(caps,pinned_bytes=6266880)),(360,lanes,dict(caps,device_bytes=2<<30)),(360,lanes[:2],caps),(360,lanes,dict(caps,host_bytes=8<<30))):
            with self.assertRaises(ValueError):generate(n,l,c,p,**kw)
        with self.assertRaises(ValueError):validate_plan(plan,360,{0,1,2},gop=120,gpu_sessions=2)
    def test_triple_monitor(self):
        PanelHost(None,diagnostic_cpus=(0,1,2),scoped_long_frames=360,gpu_budget=(3,3<<30))
        with self.assertRaises(ValueError):PanelHost(None,diagnostic_cpus=(0,1,2),scoped_long_frames=240,gpu_budget=(3,3<<30))
        with patch('panel_host.subprocess.check_output',return_value='1, 326\n2, 326\n3, 326\n'),patch('panel_host.Path.read_text',return_value='0::/x.service\n'):
            self.assertEqual(gpu_sample('/x.service',(3,3<<30))['bytes'],978<<20)
        with patch('panel_host.subprocess.check_output',return_value='1, 326\n2, 326\n3, 326\n4, 326\n'),patch('panel_host.Path.read_text',return_value='0::/x.service\n'):
            with self.assertRaises(ValueError):gpu_sample('/x.service',(3,3<<30))
