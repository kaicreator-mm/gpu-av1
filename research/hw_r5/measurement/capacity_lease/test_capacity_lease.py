import fcntl,json,multiprocessing,os,tempfile,unittest
from pathlib import Path
from capacity_lease import CooperativeLease,GIB,lock,read_state,persist

def snap():
    return dict(boot='boot',device='v100',total_bytes=16*GIB,free_bytes=16*GIB,host_available_bytes=56*GIB,system_bytes=0,cpus=list(range(8)),owners={'a':'/a','b':'/b'},gpu_processes=[],drained_cgroups=['/a','/b'])

def req(cpus,gb=3):
    return dict(device_bytes=gb*GIB,host_bytes=4*GIB,pinned_bytes=GIB//4,cpus=cpus)

def contender(root,q):
    try:
        with lock(Path(root)/'lease.lock',fcntl.LOCK_EX):q.put('entered')
    except BlockingIOError:q.put('blocked')

def shared_contender(root,owner,ready,release,q):
    p=Path(root)
    cpus=[0] if owner=='a' else [1]
    try:
        lease=CooperativeLease(p/'lease.lock',p/(owner+'.lock'),p/'mutex',p/'state.json',snap,owner,'/'+owner,req(cpus))
        with lease.hold():
            q.put((owner,'entered'))
            ready.set()
            if not release.wait(10):raise RuntimeError('test release timeout')
        q.put((owner,'released'))
    except BaseException as exc:
        q.put((owner,type(exc).__name__));raise

class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.p=Path(self.tmp.name)
        for n in ('lease.lock','a.lock','b.lock','mutex'): (self.p/n).touch()
        self.state=self.p/'state.json';self.state.write_text(json.dumps(dict(schema=1,boot='boot',device='v100',records={})))
        self.s=snap()
    def lease(self,owner,cpus,gb=3):
        return CooperativeLease(self.p/'lease.lock',self.p/(owner+'.lock'),self.p/'mutex',self.state,lambda:self.s,owner,'/'+owner,req(cpus,gb))
    def test_shared_two_projects(self):
        with self.lease('a',[0,1]).hold() as a:
            with self.lease('b',[2,3]).hold() as b:
                self.assertEqual(b.monitor()['device_bytes'],6*GIB)
                self.assertEqual(len(read_state(self.state)['records']),2)
            self.assertEqual(a.monitor()['device_bytes'],3*GIB)
        self.assertEqual(read_state(self.state)['records'],{})
    def test_legacy_exclusive(self):
        with lock(self.p/'lease.lock',fcntl.LOCK_EX):
            with self.assertRaises(BlockingIOError):
                with self.lease('a',[0]).hold():pass
    def test_shared_blocks_real_other_process_exclusive(self):
        with self.lease('a',[0]).hold():
            ctx=multiprocessing.get_context('spawn');q=ctx.Queue();p=ctx.Process(target=contender,args=(str(self.p),q));p.start();p.join(5)
            self.assertEqual(p.exitcode,0);self.assertEqual(q.get(timeout=2),'blocked');q.close();q.join_thread()
    def test_two_independent_shared_processes(self):
        ctx=multiprocessing.get_context('spawn');q=ctx.Queue()
        ar,br,ax,bx=[ctx.Event() for _ in range(4)]
        a=ctx.Process(target=shared_contender,args=(str(self.p),'a',ar,ax,q))
        b=ctx.Process(target=shared_contender,args=(str(self.p),'b',br,bx,q))
        started=[]
        try:
            a.start();started.append(a);self.assertTrue(ar.wait(5));self.assertEqual(q.get(timeout=2),('a','entered'))
            b.start();started.append(b);self.assertTrue(br.wait(5));self.assertEqual(q.get(timeout=2),('b','entered'))
            self.assertEqual(len(read_state(self.state)['records']),2)
            with self.assertRaises(BlockingIOError):
                with lock(self.p/'lease.lock',fcntl.LOCK_EX):pass
            bx.set();b.join(5);self.assertEqual(b.exitcode,0);self.assertEqual(q.get(timeout=2),('b','released'))
            self.assertEqual(len(read_state(self.state)['records']),1)
            ax.set();a.join(5);self.assertEqual(a.exitcode,0);self.assertEqual(q.get(timeout=2),('a','released'))
            self.assertEqual(read_state(self.state)['records'],{})
            with lock(self.p/'lease.lock',fcntl.LOCK_EX):pass
        finally:
            ax.set();bx.set()
            for child in started:
                child.join(2)
                if child.is_alive():child.terminate();child.join()
            q.close();q.join_thread()
    def test_oversubscription(self):
        with self.lease('a',[0],10).hold():
            with self.assertRaisesRegex(ValueError,'VRAM reservation'):
                with self.lease('b',[1],5).hold():pass
    def test_cpu_collision(self):
        with self.lease('a',[0]).hold():
            with self.assertRaisesRegex(ValueError,'CPU reservation'):
                with self.lease('b',[0]).hold():pass
    def test_foreign(self):
        self.s['gpu_processes']=[dict(cgroup='/foreign',bytes=GIB)]
        with self.assertRaisesRegex(ValueError,'foreign'):
            with self.lease('a',[0]).hold():pass
    def test_stale_retained(self):
        with self.assertRaisesRegex(ValueError,'teardown unproven'):
            with self.lease('a',[0]).hold():
                self.s['drained_cgroups']=[]
        self.assertEqual(len(read_state(self.state)['records']),1)
        del self.s['owners']['a']
        self.s['drained_cgroups']=['/b']
        with self.assertRaisesRegex(ValueError,'stale'):
            with self.lease('b',[1]).hold():pass
    def test_monitor_overrun(self):
        with self.lease('a',[0]).hold() as a:
            self.s['gpu_processes']=[dict(cgroup='/a',bytes=4*GIB)]
            with self.assertRaisesRegex(ValueError,'tenant VRAM'):
                a.monitor()
            self.s['gpu_processes']=[]
    def test_no_state(self):
        self.state.unlink()
        with self.assertRaisesRegex(ValueError,'state absent'):
            with self.lease('a',[0]).hold():pass
    def test_same_project(self):
        with self.lease('a',[0]).hold():
            with self.assertRaises(BlockingIOError):
                with self.lease('a',[1]).hold():pass

if __name__=='__main__':unittest.main()
