"""Bounded V100 calibration process adapter; no task or product authority.
Reuse the pinned B00 host witness and the existing shared/project locks.
Only call from a dedicated admitted D01 service, after B00 dependency closure.
"""
import fcntl
import hashlib
import json
import os
import pwd
from pathlib import Path
import signal
import socket
import subprocess
import threading
from contextlib import contextmanager
from schedule_portfolio import need

GIB=1<<30
HOST_WITNESS='47ce952db73c85349b50335b59175fb93c2b3144'
SHARED=Path('/home/cc/.cache/v100-shared-lease/lease.lock')
PROJECT=Path('/home/cc/build/gpu-av1-physical.lock')


def load_witness(path):
    b=Path(path).read_bytes()
    need(hashlib.sha1(('blob %d'%len(b)).encode()+b'\0'+b).hexdigest()==HOST_WITNESS,'host witness drift')
    # Execute exactly the bytes checked, not a second read or cached pyc.
    import types
    m=types.ModuleType('_d01_pinned_host_witness')
    exec(compile(b,str(path),'exec'),m.__dict__)
    return m


def cgroup(proc=Path('/proc'),root=Path('/sys/fs/cgroup')):
    line=(proc/'self/cgroup').read_text().strip()
    need(line.startswith('0::/') and line.endswith('.service'),'dedicated cgroup service required')
    p=root/line[4:]
    def val(k):return int((p/k).read_text().strip())
    events={k:int(v) for k,v in (x.split() for x in (p/'memory.events').read_text().splitlines())}
    return dict(path=line[3:],memory_max=val('memory.max'),memory_peak=val('memory.peak'),
                swap_max=val('memory.swap.max'),swap_current=val('memory.swap.current'),
                pids_max=val('pids.max'),events=events,affinity=sorted(os.sched_getaffinity(0)))


def check_limits(s,*,cpus=(0,)):
    need(8*GIB<s['memory_max']<=12*GIB and 0<=s['memory_peak']<=s['memory_max'] and
         s['swap_max']==s['swap_current']==0,'panel memory/swap gate')
    need(type(cpus) is tuple and 1<=len(cpus)<=4 and tuple(sorted(set(cpus)))==cpus and
         all(type(cpu) is int and cpu>=0 for cpu in cpus),'explicit diagnostic CPU envelope')
    need(s['affinity']==list(cpus) and 0<s['pids_max']<=128,'panel CPU/task gate')
    need(all(s['events'][k]==0 for k in ('max','oom','oom_kill')),'panel memory event')


@contextmanager
def exclusive(shared=SHARED,project=PROJECT):
    # Do not create or truncate a replacement lease inode.
    with Path(shared).open('r+') as a,Path(project).open('r+') as b:
        fcntl.flock(a,fcntl.LOCK_EX|fcntl.LOCK_NB)
        fcntl.flock(b,fcntl.LOCK_EX|fcntl.LOCK_NB)
        for f,p in ((a,shared),(b,project)):
            st=os.fstat(f.fileno());now=os.stat(p)
            need((st.st_dev,st.st_ino)==(now.st_dev,now.st_ino),'lease inode drift')
        yield


def gpu_idle():
    s=subprocess.check_output(['nvidia-smi','--query-compute-apps=pid','--format=csv,noheader,nounits'],text=True,timeout=10)
    need(not s.strip(),'GPU compute active')


def stable_limits(a,b,*,cpus=(0,)):
    check_limits(b,cpus=cpus)
    need(all(a[k]==b[k] for k in ('path','memory_max','swap_max','pids_max','affinity')),'cgroup envelope drift')


def child(cmd,log,timeout):
    # Own only this child process group. Terminate its descendants on timeout.
    with subprocess.Popen(cmd,stdout=log,stderr=subprocess.STDOUT,start_new_session=True) as p:
        try:return p.wait(timeout=timeout)
        except BaseException:
            try:os.killpg(p.pid,signal.SIGKILL)
            except ProcessLookupError:pass
            p.wait();raise


class PanelHost:
    def __init__(self,witness,*,timeout=900,diagnostic_cpus=None,scoped_long_frames=None):
        need(scoped_long_frames is None or type(scoped_long_frames) is int and scoped_long_frames in (240,360),'long diagnostic scope')
        limit=900 if scoped_long_frames is None else 900*(scoped_long_frames//120)+300
        need(type(timeout) is int and 1<=timeout<=limit,'panel child timeout')
        self.w=witness;self.timeout=timeout;self.active=False;self.failed=False;self.pending=None
        self.cpus=(0,) if diagnostic_cpus is None else diagnostic_cpus
        self.diagnostic=diagnostic_cpus is not None
        need(not self.diagnostic or type(self.cpus) is tuple and 1<=len(self.cpus)<=4,'diagnostic lane bound')

    @contextmanager
    def lease(self):
        need(socket.gethostname().split('.')[0]=='cc' and pwd.getpwuid(os.getuid()).pw_name=='cc','V100 user host required')
        need(not self.active and not self.failed,'panel host unavailable')
        with exclusive():
            gpu_idle();self.active=True
            try:yield self
            finally:self.active=False

    def admit(self,step):
        need(self.active and not self.failed and self.pending is None,'panel admission ownership')
        try:
            gpu_idle();before=cgroup();check_limits(before,cpus=self.cpus)
            sample=self.w.snapshot();self.w.admit_host(sample,host_bytes=before['memory_max'],pinned_bytes=GIB,threads=len(self.cpus))
            self.pending=(step.copy(),before,sample)
        except BaseException:self.failed=True;raise

    def invoke(self,cmd,log):
        need(self.active and not self.failed and self.pending is not None,'panel invocation admission')
        step,before,first=self.pending;self.pending=None
        samples=[first];errors=[];stop=threading.Event();rc=None;failure=None
        def monitor():
            while not stop.wait(1):
                try:samples.append(self.w.snapshot())
                except BaseException as exc:errors.append(str(exc));return
        worker=threading.Thread(target=monitor,daemon=True);worker.start()
        try:rc=child(cmd,log,self.timeout)
        except BaseException as exc:failure=exc
        finally:stop.set();worker.join()
        record=dict(step=step,exit_code=rc,before=before,status='HOLD',formal_authority=False)
        if self.diagnostic:record['diagnostic_cpus']=list(self.cpus)
        try:
            samples.append(self.w.snapshot());after=cgroup();record['after']=after
            stable_limits(before,after,cpus=self.cpus);gpu_idle();need(not errors,'resource monitor failure')
            record['window']=self.w.verify_window(samples,diagnostic_swapin=True)
            need(failure is None and rc==0,'child failed')
            record['status']='SCOPED_RESOURCE_PASS'
        except BaseException as exc:
            if failure is None:failure=exc
        record['samples']=samples;record['monitor_errors']=errors
        if failure is not None:record['failure']=str(failure);self.failed=True
        try:
            path=Path(log.name).with_suffix('.resource.json')
            with path.open('x') as f:json.dump(record,f,sort_keys=True,allow_nan=False);f.flush();os.fsync(f.fileno())
        except BaseException:self.failed=True;raise
        if failure is not None:raise failure
        return rc
