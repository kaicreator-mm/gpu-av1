import hashlib,json,os,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from gpu_av1_cli import GENERATED_SCHEMA, read_config, preflight, execute_scoped, check_execution_scope
from wide_gop import FRAME

class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name)
        self.src=self.root/'input.yuv'
        with self.src.open('wb') as f:f.truncate(32*FRAME)
        sha=hashlib.sha256(self.src.read_bytes()).hexdigest()
        self.c=dict(schema=GENERATED_SCHEMA,source=str(self.src),source_mode='raw',source_sha256=sha,
            normalized_sha256=sha,provenance='synthetic',frames=32,assets={},graph_pins=None,filter_pin=None,gpu_filters=False,
            placement=dict(planner=self.pin(Path(os.environ['R5_GOP_PLANNER'])),costs={},caps=dict(snapshot=1,cpu_lanes=2,host_bytes=4<<30,pinned_bytes=0,device_bytes=1<<30,scratch_bytes=0,task_slots=2,event_slots=2,gpu_admitted=True)))
        self.lanes=[dict(cpu=0,route='rolling-cpu',host_bytes=1<<28,pinned_bytes=0,device_bytes=0,scratch_bytes=0,cost_ns=[100,200,300]),
                    dict(cpu=1,route='rolling-sm70',host_bytes=1<<28,pinned_bytes=0,device_bytes=1<<28,scratch_bytes=0,cost_ns=[80,160,240])]
        self.costs=self.root/'costs.json';self.manifest=self.root/'manifest.json';self.write_costs()
    def pin(self,p):
        return dict(path=str(p.resolve()),sha256=hashlib.sha256(p.read_bytes()).hexdigest())
    def write_costs(self):
        self.costs.write_text(json.dumps(dict(schema='gpu-av1.d01.conservative-lanes.v1',lanes=self.lanes)))
        self.c['placement']['costs']=self.pin(self.costs)
    def read(self):
        self.manifest.write_text(json.dumps(self.c));return read_config(self.manifest,self.pin(self.manifest)['sha256'])
    def test_real_cpp_multilane_preview(self):
        c=self.read()
        with patch('gpu_av1_cli.pin_files'),patch('os.sched_getaffinity',return_value={0,1}):
            _,lineage,plan,_=preflight(c)
        self.assertEqual(len(plan['lanes']),2);self.assertEqual(len(plan['placements']),8)
        self.assertFalse(lineage['gop_placement']['physical_execution'])
        with patch('os.sched_getaffinity',return_value={0,1}):
            with self.assertRaisesRegex(ValueError,'matching physical CPU admission'):check_execution_scope(c,plan,lineage['gop_placement'])
    def test_real_cpp_single_lane_dispatch(self):
        self.lanes=self.lanes[:1];self.write_costs();self.c['placement']['caps'].update(cpu_lanes=1,gpu_admitted=False,device_bytes=0)
        c=self.read()
        with patch('gpu_av1_cli.pin_files'),patch('os.sched_getaffinity',return_value={0}),patch.dict('os.environ',{'OMP_NUM_THREADS':'1'}),patch('wide_pipeline_entry.execute',return_value={'ok':True}) as run:
            self.assertTrue(execute_scoped(c,self.root/'out',authorize=lambda _:True)['ok'])
            kw=run.call_args.kwargs
            self.assertEqual(kw['plan']['lanes'],[dict(cpu=0,route='rolling-cpu')])
            self.assertFalse(kw['context']['input_lineage']['gop_placement']['physical_execution'])
    def test_pinned_cost_drift(self):
        c=self.read();self.costs.write_text('{}')
        with self.assertRaisesRegex(ValueError,'asset drift'):preflight(c)
    def test_no_gpu_admission(self):
        self.c['placement']['caps']['gpu_admitted']=False
        with patch('os.sched_getaffinity',return_value={0,1}):
            with self.assertRaisesRegex(ValueError,'GPU admission'):preflight(self.read())
if __name__=='__main__':unittest.main()
