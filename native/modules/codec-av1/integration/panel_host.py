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
import time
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


def gpu_sample(path,budget):
    # One parent lease; every compute PID must be inside this exact service.
    raw=subprocess.check_output(['nvidia-smi','--query-compute-apps=pid,used_gpu_memory','--format=csv,noheader,nounits'],text=True,timeout=10)
    rows=[]
    for line in raw.splitlines():
        pid,mib=(int(v.strip()) for v in line.split(','))
        try:cgroup_path=Path(f'/proc/{pid}/cgroup').read_text().strip()
        except FileNotFoundError:continue # exited during snapshot
        need(cgroup_path=='0::'+path and pid>0 and mib>=0,'foreign GPU process')
        rows.append((pid,mib*1048576))
    total=sum(m for _,m in rows)
    need(len({p for p,_ in rows})==len(rows)<=budget[0] and total<=budget[1] and all(m<=budget[1]//budget[0] for _,m in rows),'GPU session memory budget')
    return dict(monotonic_ns=time.monotonic_ns(),processes=len(rows),bytes=total)

def stable_limits(a,b,*,cpus=(0,)):
    check_limits(b,cpus=cpus)
    need(all(a[k]==b[k] for k in ('path','memory_max','swap_max','pids_max','affinity')),'cgroup envelope drift')


def child(cmd,log,timeout,cancel=None):
    # Own only this child process group. Terminate its descendants on timeout.
    with subprocess.Popen(cmd,stdout=log,stderr=subprocess.STDOUT,start_new_session=True) as p:
        try:
            if cancel is None:return p.wait(timeout=timeout)
            end=time.monotonic()+timeout
            while True:
                need(not cancel.is_set(),'GPU monitor abort')
                remaining=end-time.monotonic()
                if remaining<=0:raise subprocess.TimeoutExpired(cmd,timeout)
                try:return p.wait(timeout=min(remaining,.25))
                except subprocess.TimeoutExpired:pass
        except BaseException:
            try:os.killpg(p.pid,signal.SIGKILL)
            except ProcessLookupError:pass
            p.wait();raise


class PanelHost:
    def __init__(self,witness,*,timeout=900,diagnostic_cpus=None,scoped_long_frames=None,gpu_budget=None,scene_capacity4=False):
        need(scoped_long_frames is None or type(scoped_long_frames) is int and scoped_long_frames in (240,360),'long diagnostic scope')
        limit=900 if scoped_long_frames is None else 900*(scoped_long_frames//120)+300
        need(type(timeout) is int and 1<=timeout<=limit,'panel child timeout')
        need(type(scene_capacity4) is bool,'explicit four-lane scope')
        if scene_capacity4:
            need(gpu_budget==(4,4*GIB) and scoped_long_frames==360 and diagnostic_cpus==(0,1,2,3),'four-lane GPU budget scope')
        else:
            need(gpu_budget is None or gpu_budget in ((2,2*GIB),(3,3*GIB)) and scoped_long_frames in (240,360) and scoped_long_frames>=120*gpu_budget[0] and diagnostic_cpus is not None and len(diagnostic_cpus)==gpu_budget[0],"dual GPU budget scope")
        self.gpu_budget=gpu_budget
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
        samples=[first];errors=[];stop=threading.Event();abort=threading.Event();gpu_samples=[];rc=None;failure=None
        def monitor():
            while not stop.wait(1):
                try:
                    samples.append(self.w.snapshot())
                    if self.gpu_budget is not None:gpu_samples.append(gpu_sample(before['path'],self.gpu_budget))
                except BaseException as exc:errors.append(str(exc));abort.set();return
        worker=threading.Thread(target=monitor,daemon=True);worker.start()
        try:rc=child(cmd,log,self.timeout,abort if self.gpu_budget is not None else None)
        except BaseException as exc:failure=exc
        finally:stop.set();worker.join()
        record=dict(step=step,exit_code=rc,before=before,status='HOLD',formal_authority=False)
        if self.diagnostic:record['diagnostic_cpus']=list(self.cpus)
        if self.gpu_budget is not None:
            record['gpu_window']=dict(budget=list(self.gpu_budget),samples=gpu_samples,peak_processes=max((s['processes'] for s in gpu_samples),default=0),peak_bytes=max((s['bytes'] for s in gpu_samples),default=0))
        try:
            samples.append(self.w.snapshot());after=cgroup();record['after']=after
            stable_limits(before,after,cpus=self.cpus);gpu_idle();need(not errors,'resource monitor failure')
            record['window']=self.w.verify_window(samples,diagnostic_swapin=True)
            if self.gpu_budget is not None:need(record['gpu_window']['peak_processes']==self.gpu_budget[0],'multi GPU concurrency not witnessed')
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
