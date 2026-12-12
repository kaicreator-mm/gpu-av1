"""Experimental cooperative admission core; CPU-only until an accepted host adapter.
Use the same existing shared lease inode as legacy EX clients. Never install on
a live host from this module. Snapshot/owner evidence must be trusted by caller.
"""
import fcntl
import json
import os
import stat
import tempfile
import time
import uuid
from contextlib import contextmanager
from pathlib import Path

GIB=1<<30
KEYS=('device_bytes','host_bytes','pinned_bytes','cpus')

def need(v,msg):
    if not v: raise ValueError(msg)

def integer(v):
    return type(v) is int and v>=0

def envelope(e):
    need(set(e)==set(KEYS),'envelope fields')
    need(all(integer(e[k]) for k in KEYS[:-1]) and e['device_bytes']>0 and e['host_bytes']>0 and e['pinned_bytes']<=e['host_bytes'],'envelope bytes')
    c=e['cpus'];need(type(c) is list and c and all(integer(x) for x in c) and c==sorted(set(c)),'CPU set')
    return e

def inode(f,p):
    a=os.fstat(f.fileno());b=p.stat(follow_symlinks=False)
    need(stat.S_ISREG(b.st_mode) and (a.st_dev,a.st_ino)==(b.st_dev,b.st_ino),'lease inode drift')

@contextmanager
def lock(path,mode,wait_seconds=0):
    need(type(wait_seconds) in (int,float) and 0<=wait_seconds<=30,'bounded lock wait')
    path=Path(path)
    fd=os.open(path,os.O_RDWR|os.O_NOFOLLOW|os.O_CLOEXEC)
    with os.fdopen(fd,'r+') as f:
        inode(f,path)
        end=time.monotonic()+wait_seconds
        while True:
            try:
                fcntl.flock(f,mode|fcntl.LOCK_NB);break
            except BlockingIOError:
                if time.monotonic()>=end:raise
                time.sleep(min(.02,max(0,end-time.monotonic())))
        inode(f,path)
        try:yield f
        finally:fcntl.flock(f,fcntl.LOCK_UN)

def read_state(path):
    need(path.is_file() and not path.is_symlink(),'reservation state absent')
    d=json.loads(path.read_text())
    need(type(d) is dict and set(d)=={'schema','boot','device','records'} and d['schema']==1 and type(d['records']) is dict,'reservation schema')
    return d

def persist(path,state):
    # Mutex must be held by caller, atomic replace is for metadata only.
    need(path.is_file() and not path.is_symlink(),'reservation state absent')
    fd,tmp=tempfile.mkstemp(prefix='.reservations-',dir=path.parent)
    try:
        with os.fdopen(fd,'w') as f:
            json.dump(state,f,sort_keys=True,separators=(',',':'),allow_nan=False)
            f.flush();os.fsync(f.fileno())
        os.replace(tmp,path)
        fd=os.open(path.parent,os.O_RDONLY|os.O_DIRECTORY)
        try:os.fsync(fd)
        finally:os.close(fd)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)

def validate_state(state,s):
    need(state['boot']==s['boot'] and state['device']==s['device'],'boot/device drift')
    records=state['records'];groups={}
    for token,r in records.items():
        need(type(token) is str and token==r['token'] and r['boot']==s['boot'] and r['device']==s['device'],'reservation identity')
        envelope(r['envelope'])
        need(r['cgroup'] not in groups and r['owner'] in s['owners'] and s['owners'][r['owner']]==r['cgroup'],'stale/unknown owner; reconciliation required')
        groups[r['cgroup']]=r
    usage={g:0 for g in groups}
    for p in s['gpu_processes']:
        need(p['cgroup'] in groups and integer(p['bytes']),'foreign/unknown GPU process')
        usage[p['cgroup']]+=p['bytes']
    for g,v in usage.items():need(v<=groups[g]['envelope']['device_bytes'],'tenant VRAM bound exceeded')
    return groups,usage

def check_capacity(state,s,new=None,*,free_guard=GIB):
    groups,used=validate_state(state,s)
    need(all(integer(s[k]) for k in ('total_bytes','free_bytes','host_available_bytes','system_bytes')) and s['free_bytes']<=s['total_bytes'] and integer(free_guard) and free_guard>=GIB,'resource counters')
    need(s['total_bytes']-s['free_bytes']<=s['system_bytes']+sum(used.values()),'unattributed device memory')
    envs=[r['envelope'] for r in groups.values()]
    need(new is None or envelope(new),'request envelope')
    if new is not None:envs.append(new)
    device=sum(e['device_bytes'] for e in envs);host=sum(e['host_bytes'] for e in envs);pinned=sum(e['pinned_bytes'] for e in envs)
    need(device+s['system_bytes']<=min(14*GIB,s['total_bytes']-free_guard),'VRAM reservation cap')
    need(s['free_bytes']>=free_guard+(new['device_bytes'] if new else 0),'observed free VRAM guard')
    need(host<=min(48*GIB,max(0,s['host_available_bytes']-8*GIB)) and pinned<=GIB,'host/pinned cap')
    cpus=[x for e in envs for x in e['cpus']]
    need(len(cpus)==len(set(cpus)) and set(cpus)<=set(s['cpus']),'CPU reservation collision')
    return dict(device_bytes=device,host_bytes=host,pinned_bytes=pinned,cpus=sorted(cpus),mode='SHARED_DEVELOPMENT',formal_authority=False)

class CooperativeLease:
    """Explicit testable core; no production defaults or GPU command execution."""
    def __init__(self,shared,project,mutex,state,snapshot,owner,cgroup,request):
        self.shared,self.project,self.mutex,self.state=map(Path,(shared,project,mutex,state))
        need(len({p.resolve() for p in (self.shared,self.project,self.mutex,self.state)})==4,'distinct paths')
        self.snapshot=snapshot;self.owner=owner;self.cgroup=cgroup;self.request=envelope(json.loads(json.dumps(request)))
        self.token=uuid.uuid4().hex;self.admitted=False
        self._lock_ids={p:(p.stat(follow_symlinks=False).st_dev,p.stat(follow_symlinks=False).st_ino) for p in (self.shared,self.project,self.mutex)}

    def verify_locks(self):
        for p,expected in self._lock_ids.items():
            st=p.stat(follow_symlinks=False)
            need(stat.S_ISREG(st.st_mode) and (st.st_dev,st.st_ino)==expected,'stable lock inode changed')

    @contextmanager
    def serialized(self):
        self.verify_locks()
        with lock(self.mutex,fcntl.LOCK_EX,wait_seconds=5):
            self.verify_locks();yield

    def current_snapshot(self,state):
        # Real adapter receives the exact registry held under the mutex;
        # preserve zero-argument fixture seam for historical CPU tests.
        if hasattr(self.snapshot,'snapshot'):
            records={r['owner']:r for r in state['records'].values()}
            if self.owner in records:
                r=records[self.owner]
                need(r['token']==self.token and r['cgroup']==self.cgroup and r['envelope']==self.request,'own record drift')
            else:records[self.owner]=dict(cgroup=self.cgroup,envelope=self.request)
            return self.snapshot.snapshot(records)
        return self.snapshot()

    @contextmanager
    def hold(self):
        # Both live locks span reservation, operation, drain and removal.
        with lock(self.shared,fcntl.LOCK_SH) as sh,lock(self.project,fcntl.LOCK_EX) as pr:
            with self.serialized():
                inode(sh,self.shared);inode(pr,self.project)
                d=read_state(self.state);s=self.current_snapshot(d)
                need(s['owners'].get(self.owner)==self.cgroup and self.cgroup not in {r['cgroup'] for r in d['records'].values()},'new owner identity')
                need(self.cgroup in s['drained_cgroups'],'new owner must be drained')
                check_capacity(d,s,self.request)
                d['records'][self.token]=dict(token=self.token,owner=self.owner,cgroup=self.cgroup,boot=s['boot'],device=s['device'],envelope=self.request)
                persist(self.state,d)
                self.admitted=True
            try:
                yield self
            finally:
                # If teardown cannot be proved retain conservative reservation.
                # No automatic stale removal or force cleanup.
                with self.serialized():
                    inode(sh,self.shared);inode(pr,self.project)
                    d=read_state(self.state);s=self.current_snapshot(d)
                    r=d['records'].get(self.token)
                    need(r is not None and r['owner']==self.owner and r['cgroup']==self.cgroup,'owner reservation drift')
                    need(d['boot']==s['boot'] and d['device']==s['device'],'release identity')
                    need(s['owners'].get(self.owner)==self.cgroup and self.cgroup in s['drained_cgroups'] and not any(p['cgroup']==self.cgroup for p in s['gpu_processes']),'own teardown unproven; reservation retained')
                    del d['records'][self.token];persist(self.state,d);self.admitted=False

    def monitor(self):
        need(self.admitted,'not admitted')
        with self.serialized():
            d=read_state(self.state);need(self.token in d['records'],'reservation disappeared')
            return check_capacity(d,self.current_snapshot(d))
