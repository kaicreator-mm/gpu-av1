import json,os,sys,tempfile,time,unittest
from pathlib import Path
from capacity_lease import CooperativeLease,read_state,GIB
from supervise import supervise

class Adapter:
    def __init__(self):self.calls=[];self.fail=False
    def snapshot(self,records):
        self.calls.append(sorted(records))
        if self.fail:raise ValueError('monitor failure')
        return dict(boot='boot',device='gpu',total_bytes=16*GIB,free_bytes=16*GIB,host_available_bytes=56*GIB,system_bytes=0,cpus=[0,1],owners={k:r['cgroup'] for k,r in records.items()},gpu_processes=[],drained_cgroups=[r['cgroup'] for r in records.values()])
class Controller(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.p=Path(self.tmp.name)
        for n in ('shared','project','mutex'):(self.p/n).touch()
        self.state=self.p/'state';self.state.write_text(json.dumps(dict(schema=1,boot='boot',device='gpu',records={})))
        self.adapter=Adapter()
    def lease(self):
        return CooperativeLease(self.p/'shared',self.p/'project',self.p/'mutex',self.state,self.adapter,'a','/a',dict(device_bytes=GIB,host_bytes=GIB,pinned_bytes=0,cpus=[0]))
    def test_adapter_and_child(self):
        r=supervise(self.lease(),[sys.executable,'-c','pass'],poll=.05)
        self.assertEqual(r['exit_code'],0);self.assertFalse(r['formal_authority'])
        self.assertGreaterEqual(len(self.adapter.calls),3);self.assertEqual(read_state(self.state)['records'],{})
    def test_timeout(self):
        with self.assertRaises(TimeoutError):supervise(self.lease(),[sys.executable,'-c','import time;time.sleep(20)'],timeout=.2,poll=.05)
        self.assertEqual(read_state(self.state)['records'],{})
    def test_failed_child(self):
        with self.assertRaisesRegex(ValueError,'child failed'):supervise(self.lease(),[sys.executable,'-c','raise SystemExit(3)'],poll=.05)
        self.assertEqual(read_state(self.state)['records'],{})
    def test_inode_drift(self):
        l=self.lease()
        (self.p/'mutex').rename(self.p/'old');(self.p/'mutex').touch()
        with self.assertRaisesRegex(ValueError,'inode changed'):
            with l.hold():pass
        self.assertEqual(read_state(self.state)['records'],{})
    def test_monitor_failure_cancels_child(self):
        marker=self.p/'marker'
        old=self.adapter.snapshot
        def snapshot(records):
            if marker.exists() and not getattr(self,'failed',False):
                self.failed=True
                raise ValueError('live monitor rejection')
            return old(records)
        self.adapter.snapshot=snapshot
        with self.assertRaisesRegex(ValueError,'live monitor rejection'):
            supervise(self.lease(),[sys.executable,'-c',f'import pathlib,time;pathlib.Path({str(marker)!r}).touch();time.sleep(20)'],poll=.05)
        self.assertTrue(marker.exists());self.assertEqual(read_state(self.state)['records'],{})
if __name__=='__main__':unittest.main()
