import tempfile,unittest
from pathlib import Path
from host_snapshot import cpu_set,proc_identity,owner_identity,parse_gpu,cgroup_bounds,HostSnapshot,MIB
from capacity_lease import GIB

class Host(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.p=Path(self.tmp.name)
        self.proc=self.p/'proc';self.cg=self.p/'cg';self.group='/test.service';self.g=self.cg/'test.service'
        (self.proc/'123').mkdir(parents=True);self.g.mkdir(parents=True)
        self.write_stat(100)
        (self.proc/'123/cgroup').write_text('0::'+self.group+'\n')
        (self.proc/'meminfo').write_text('MemAvailable: 50000000 kB\n')
        (self.proc/'sys/kernel/random').mkdir(parents=True);(self.proc/'sys/kernel/random/boot_id').write_text('boot\n')
        self.online=self.p/'online';self.online.write_text('0-7\n')
        for k,v in {'cpuset.cpus.effective':'0-1','memory.max':str(4*GIB),'memory.current':'100','memory.swap.max':'0','memory.swap.current':'0','pids.max':'128','cgroup.procs':'123\n'}.items():(self.g/k).write_text(v)
        self.req=dict(device_bytes=3*GIB,host_bytes=4*GIB,pinned_bytes=GIB//4,cpus=[0,1])
    def write_stat(self,n):
        (self.proc/'123/stat').write_text('123 (name with ) spaces) S '+'0 '*18+str(n)+' 0\n')
    def test_identity_and_reuse(self):
        self.assertEqual(proc_identity(self.proc,123)['owner'],'123:100')
        self.write_stat(200)
        with self.assertRaisesRegex(ValueError,'PID reuse'):owner_identity(self.proc,'123:100')
    def test_gpu_memory_accounting(self):
        r=parse_gpu('GPU-test,16384,5441,10704,32','GPU-test,123,5438')
        self.assertEqual(r['system_bytes'],242*MIB)
        with self.assertRaises(ValueError):parse_gpu('GPU-test,16384,5441,10704,32','GPU-other,123,100')
    def test_cgroup_bounds(self):
        i=proc_identity(self.proc,123);self.assertTrue(cgroup_bounds(self.cg,self.group,i,self.req)['drained'])
        (self.g/'memory.swap.max').write_text('1')
        with self.assertRaises(ValueError):cgroup_bounds(self.cg,self.group,i,self.req)
    def test_snapshot(self):
        h=HostSnapshot(proc=self.proc,cgroups=self.cg,online=self.online,query=lambda:parse_gpu('GPU-test,16384,0,16145,0',''))
        r=h.snapshot({'123:100':dict(cgroup=self.group,envelope=self.req)})
        self.assertEqual(r['drained_cgroups'],[self.group]);self.assertIsNone(r['pinned_observation'])
        (self.g/'cgroup.procs').write_text('123\n124\n')
        self.assertEqual(h.snapshot({'123:100':dict(cgroup=self.group,envelope=self.req)})['drained_cgroups'],[])
    def test_cpu_range(self):
        self.assertEqual(cpu_set('0-2,4'),[0,1,2,4])
        with self.assertRaises(ValueError):cpu_set('4-2')
if __name__=='__main__':unittest.main()
