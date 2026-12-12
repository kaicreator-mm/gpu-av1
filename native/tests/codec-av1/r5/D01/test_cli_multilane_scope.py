import unittest
from unittest.mock import patch
from gpu_av1_cli import GENERATED_SCHEMA, check_execution_scope
from panel_host import check_limits, stable_limits, PanelHost, GIB

class Tests(unittest.TestCase):
    def setUp(self):
        self.c=dict(schema=GENERATED_SCHEMA)
        self.plan=dict(lanes=[dict(cpu=0,route='rolling-cpu'),dict(cpu=1,route='rolling-sm70')])
        self.receipt=dict(lane_inventory=self.plan['lanes'],caps=dict(cpu_lanes=2,host_bytes=10*GIB,pinned_bytes=GIB,task_slots=2,event_slots=2))
        self.host=dict(path='/diagnostic.service',affinity=[0,1],memory_max=12*GIB,memory_peak=GIB,swap_max=0,swap_current=0,pids_max=128,events=dict(max=0,oom=0,oom_kill=0))
    def test_old_envelope_not_widened(self):
        with self.assertRaisesRegex(ValueError,'CPU/task gate'):check_limits(self.host)
        check_limits(self.host,cpus=(0,1))
        with self.assertRaisesRegex(ValueError,'CPU/task gate'):stable_limits(self.host,dict(self.host,affinity=[0]),cpus=(0,1))
    def test_generated_needs_explicit_scope(self):
        with patch('os.sched_getaffinity',return_value={0,1}),patch.dict('os.environ',{'R5_D01_DIAGNOSTIC_CPUS':''}):
            with self.assertRaisesRegex(ValueError,'matching physical CPU admission'):check_execution_scope(self.c,self.plan,self.receipt,self.host)
        with patch('os.sched_getaffinity',return_value={0,1}),patch.dict('os.environ',{'R5_D01_DIAGNOSTIC_CPUS':'0,1'}):
            self.assertEqual(check_execution_scope(self.c,self.plan,self.receipt,self.host),(0,1))
            self.receipt['caps']['host_bytes']=13*GIB
            with self.assertRaisesRegex(ValueError,'resource scope'):check_execution_scope(self.c,self.plan,self.receipt,self.host)
    def test_host_uses_actual_thread_count(self):
        from unittest.mock import Mock
        w=Mock();h=PanelHost(w,diagnostic_cpus=(0,1));h.active=True
        with patch('panel_host.gpu_idle'),patch('panel_host.cgroup',return_value=self.host):
            h.admit(dict(scope='diagnostic'))
        self.assertEqual(w.admit_host.call_args.kwargs['threads'],2)
        self.assertEqual(h.pending[1],self.host)
if __name__=='__main__':unittest.main()
