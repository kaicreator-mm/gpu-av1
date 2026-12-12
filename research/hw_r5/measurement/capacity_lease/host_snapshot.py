"""Read-only Linux/NVIDIA resource adapter for the cooperative lease prototype.

No context creation, production metadata writes, or authority to migrate clients.
The caller holds the admission mutex while building a snapshot. NVML/OS
snapshots are not atomic hardware isolation; ambiguity blocks admission.
"""
import os
import re
import subprocess
from pathlib import Path, PurePosixPath
from capacity_lease import GIB, need, envelope

MIB=1<<20

def cpu_set(text):
    result=set()
    for token in text.strip().split(','):
        need(bool(re.fullmatch(r'[0-9]+(?:-[0-9]+)?',token)),'CPU range')
        bits=token.split('-');lo=int(bits[0]);hi=int(bits[-1])
        need(0<=lo<=hi<=65535,'CPU range domain')
        result.update(range(lo,hi+1))
    return sorted(result)

def proc_identity(proc,pid):
    need(type(pid) is int and pid>0,'PID')
    p=Path(proc)/str(pid)
    def start():
        s=(p/'stat').read_text()
        # comm may contain spaces or parentheses. Remaining fields begin at state (3).
        tail=s[s.rfind(')')+2:].split()
        need(len(tail)>19 and tail[19].isdigit(),'process starttime')
        return int(tail[19])
    a=start();lines=(p/'cgroup').read_text().splitlines()
    need(len(lines)==1 and lines[0].startswith('0::/'),'cgroup v2 required')
    group=lines[0][3:];q=PurePosixPath(group)
    need(str(q)==group and '..' not in q.parts,'cgroup path')
    need(start()==a,'PID identity changed')
    return dict(pid=pid,starttime=a,cgroup=group,owner=f'{pid}:{a}')

def owner_identity(proc,owner):
    need(type(owner) is str and re.fullmatch(r'[1-9][0-9]*:[0-9]+',owner),'owner token')
    p,stamp=map(int,owner.split(':'))
    r=proc_identity(proc,p);need(r['starttime']==stamp,'PID reuse')
    return r

def parse_gpu(text,apps):
    lines=text.strip().splitlines();need(len(lines)==1,'exact one GPU')
    u,total,used,free,util=(s.strip() for s in lines[0].split(','))
    need(u.startswith('GPU-') and all(v.isdigit() for v in (total,used,free,util)),'GPU counters')
    total,used,free,util=map(int,(total,used,free,util))
    need(0<=util<=100 and 0<=used+free<=total,'GPU counter domain')
    processes=[];seen=set()
    for line in apps.splitlines():
        if not line.strip():continue
        uuid,pid,mem=(s.strip() for s in line.split(','))
        need(uuid==u and pid.isdigit() and int(pid)>0 and mem.isdigit() and int(pid) not in seen,'GPU process inventory')
        seen.add(int(pid));processes.append(dict(pid=int(pid),bytes=int(mem)*MIB))
    need(sum(p['bytes'] for p in processes)<=used*MIB,'process memory exceeds reported used')
    return dict(device=u,total_bytes=total*MIB,free_bytes=free*MIB,used_bytes=used*MIB,
                system_bytes=(total-free)*MIB-sum(p['bytes'] for p in processes),
                utilization_gpu=util,gpu_processes=processes)

def nvidia_query():
    def query(args):
        return subprocess.check_output(['nvidia-smi',*args,'--format=csv,noheader,nounits'],text=True,timeout=10)
    a=query(['--query-gpu=uuid,memory.total,memory.used,memory.free,utilization.gpu'])
    b=query(['--query-compute-apps=gpu_uuid,pid,used_gpu_memory'])
    return parse_gpu(a,b)

def mem_available(proc):
    lines=[s.split() for s in (Path(proc)/'meminfo').read_text().splitlines() if s.startswith('MemAvailable:')]
    need(len(lines)==1 and len(lines[0])==3 and lines[0][2]=='kB' and lines[0][1].isdigit(),'host memory counter')
    return int(lines[0][1])*1024

def cgroup_bounds(root,group,identity,request):
    envelope(request)
    # Prototype supports dedicated service cgroups without nested subgroups.
    need(group.endswith('.service') and group!='/','dedicated service required')
    root=Path(root).resolve();p=root/group.lstrip('/')
    need(p.resolve().is_relative_to(root) and p.is_dir() and not any(v.is_dir() for v in p.iterdir()),'dedicated leaf cgroup')
    def val(name):
        s=(p/name).read_text().strip();need(s.isdigit(),'bounded cgroup '+name);return int(s)
    cpu=cpu_set((p/'cpuset.cpus.effective').read_text())
    need(cpu==request['cpus'],'cgroup CPU reservation drift')
    memory=val('memory.max');current=val('memory.current')
    need(0<memory<=request['host_bytes'] and current<=memory and val('memory.swap.max')==0 and val('memory.swap.current')==0,'cgroup memory/swap bound')
    need(0<val('pids.max')<=128,'cgroup task bound')
    tasks=[int(x) for x in (p/'cgroup.procs').read_text().split()]
    need(identity['pid'] in tasks and len(tasks)==len(set(tasks)),'owner absent from cgroup')
    return dict(memory_bytes=current,memory_cap=memory,cpus=cpu,processes=tasks,
                drained=tasks==[identity['pid']])

class HostSnapshot:
    def __init__(self,*,proc=Path('/proc'),cgroups=Path('/sys/fs/cgroup'),
                 online=Path('/sys/devices/system/cpu/online'),query=nvidia_query):
        self.proc=Path(proc);self.cgroups=Path(cgroups);self.online=Path(online);self.query=query

    def observe(self):
        r=self.query()
        boot=(self.proc/'sys/kernel/random/boot_id').read_text().strip()
        need(bool(boot),'boot identity')
        for p in r['gpu_processes']:
            ident=proc_identity(self.proc,p['pid']);p.update(ident)
        r.update(boot=boot,host_available_bytes=mem_available(self.proc),cpus=cpu_set(self.online.read_text()))
        return r

    def snapshot(self,reservations):
        # reservations: owner token -> {cgroup,envelope}; include proposed owner.
        r=self.observe();owners={};drained=[];bounds={}
        for owner,v in reservations.items():
            ident=owner_identity(self.proc,owner);group=v['cgroup']
            need(ident['cgroup']==group and group not in bounds,'owner/cgroup drift')
            b=cgroup_bounds(self.cgroups,group,ident,v['envelope'])
            owners[owner]=group;bounds[group]=b
            if b['drained'] and not any(p['cgroup']==group for p in r['gpu_processes']):drained.append(group)
        r.update(owners=owners,drained_cgroups=drained,cgroup_bounds=bounds,
                 pinned_observation=None,scope='read-only snapshot; pinned cap declared not physically enforced')
        return r

if __name__=='__main__':
    import json
    r=HostSnapshot().observe()
    print(json.dumps(dict(r,status='READ_ONLY_OBSERVATION',physical_admission=False),sort_keys=True))
