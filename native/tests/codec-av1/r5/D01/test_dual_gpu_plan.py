import os,unittest
from pathlib import Path
from unittest.mock import patch
from gop_placement import NeutralPlacement,generate
from wide_pipeline import validate_plan
from stream_output import digest_file
from panel_host import gpu_sample,child
from test_gpu_av1_file_cli import FileTests
from gpu_av1_cli import read_config
from types import SimpleNamespace

class Dual(unittest.TestCase):
    def test_real_neutral_planner(self):
        lib=Path(os.environ['D01_DUAL_PLANNER']).resolve()
        p=NeutralPlacement(lib,digest_file(lib),gop=120,gpu_sessions=2)
        lanes=[dict(cpu=i,route='rolling-motion',host_bytes=2<<30,pinned_bytes=3133440,device_bytes=1<<30,scratch_bytes=1<<27,cost_ns=[700_000_000_000]) for i in (0,1)]
        caps=dict(snapshot=1,cpu_lanes=2,host_bytes=12<<30,pinned_bytes=6266880,device_bytes=2<<30,scratch_bytes=1<<28,task_slots=2,event_slots=2,gpu_admitted=True)
        kw=dict(cost_source_sha256='a'*64,affinity={0,1},gop=120)
        plan,receipt=generate(240,lanes,caps,p,gpu_sessions=2,**kw)
        self.assertEqual(set(plan['placements']),{0,1})
        steps=receipt['windows'][0]['steps'];self.assertTrue(all(s['start_ns']==0 and s['end_ns']==700_000_000_000 for s in steps))
        with self.assertRaisesRegex(ValueError,'single GPU lane'):validate_plan(plan,240,{0,1},gop=120)
        self.assertEqual(validate_plan(plan,240,{0,1},gop=120,gpu_sessions=2),[120,120])
        with self.assertRaises(ValueError):generate(240,lanes,caps,p,**kw)
        with self.assertRaisesRegex(ValueError,'dual GPU diagnostic admission'):generate(240,lanes,dict(caps,device_bytes=1<<30),p,gpu_sessions=2,**kw)
        with self.assertRaisesRegex(ValueError,'dual GPU diagnostic admission'):generate(240,[lanes[0],dict(lanes[1],device_bytes=2<<30)],caps,p,gpu_sessions=2,**kw)
        with self.assertRaises(ValueError):generate(240,lanes,dict(caps,host_bytes=1<<30),p,gpu_sessions=2,**kw)
        old=NeutralPlacement(lib,digest_file(lib),gop=120)
        with self.assertRaises(ValueError):generate(240,lanes,caps,old,gpu_sessions=2,**kw)
    def test_physical_monitor(self):
        with patch('panel_host.subprocess.check_output',return_value='1, 329\n2, 400\n'),patch('panel_host.Path.read_text',return_value='0::/x.service\n'):
            self.assertEqual(gpu_sample('/x.service',(2,2<<30))['bytes'],729<<20)
        with patch('panel_host.subprocess.check_output',return_value='1, 1025\n'),patch('panel_host.Path.read_text',return_value='0::/x.service\n'):
            with self.assertRaisesRegex(ValueError,'memory budget'):gpu_sample('/x.service',(2,2<<30))
        with patch('panel_host.subprocess.check_output',return_value='1, 329\n'),patch('panel_host.Path.read_text',return_value='0::/foreign.service\n'):
            with self.assertRaisesRegex(ValueError,'foreign GPU process'):gpu_sample('/x.service',(2,2<<30))
    def test_abort_child(self):
        import sys,threading,tempfile
        e=threading.Event();e.set()
        with tempfile.TemporaryFile() as f:
            with self.assertRaisesRegex(ValueError,'GPU monitor abort'):child([sys.executable,'-c','import time;time.sleep(60)'],f,10,e)
class Manifest(FileTests):
    def test_dual_requires_generated_long_scope(self):
        self.c.update(frames=240,gop=120,route='rolling-motion',gpu_sessions=2,batch_score=True,resident_score=True,motion_trials=True,byte_pixels=True)
        with self.assertRaisesRegex(ValueError,'dual GPU scope'):read_config(self.manifest,self.write())
