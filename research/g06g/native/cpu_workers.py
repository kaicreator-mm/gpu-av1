"""Bounded pinned score workers. No extra AV1 algorithm or hidden thread pool."""
from concurrent.futures import ThreadPoolExecutor,wait
from dataclasses import dataclass,asdict
import os
from resource_contract import need

@dataclass(frozen=True)
class WorkerPlan:
    cpus:tuple
    reason:str
    buffer_bytes:int
    smt_experimental:bool

def worker_plan(profile,requested,bytes_per_worker,allow_smt=False):
    need(type(requested) is int and 1<=requested<=3 and bytes_per_worker>0,"CPU worker budget")
    need(0 in profile.affinity,"CPU0 unavailable")
    if requested==1:return WorkerPlan((0,),"explicit_reference",0,False)
    topo={cpu:(package,core) for cpu,package,core in profile.topology if package is not None and core is not None}
    cpus=[0];seen={topo[0]} if 0 in topo else set()
    if 0 not in topo:return WorkerPlan((0,),"unknown_topology_reference",0,False)
    # Prefer distinct cores; SMT siblings are a second-pass candidate.
    unique=set(seen);distinct=[];siblings=[]
    for cpu in profile.affinity:
        if cpu==0 or cpu not in topo:continue
        (siblings if topo[cpu] in unique else distinct).append(cpu);unique.add(topo[cpu])
    order=distinct+(siblings if allow_smt else [])
    for cpu in order:
        if topo[cpu] in seen and not allow_smt:continue
        if len(cpus)==requested or len(cpus)*bytes_per_worker>1024*1024:break
        cpus.append(cpu);seen.add(topo[cpu])
    smt=len({topo[c] for c in cpus})!=len(cpus)
    return WorkerPlan(tuple(cpus),"explicit_smt_candidate" if smt else "distinct_core_candidate" if len(cpus)>1 else "insufficient_distinct_cores", (len(cpus)-1)*bytes_per_worker,smt)

def score_group(native,r):
    prediction=list(r.pred)
    values=native.candidates([dict(size=r.size,qindex=r.qindex,ordinal=r.ordinal,coeff=list(v),prediction=prediction) for v in r.vectors])
    for value in values:
        if value["status"]=="OK":value["sse"]=native.byte_sse(r.size,r.src,value["recon"])
    return values

class WorkerSlot:
    def __init__(self,native,cpu):
        self.native=native;self.cpu=cpu;self.worker=None
        self.pool=ThreadPoolExecutor(max_workers=1,thread_name_prefix=f"av1-score-{cpu}",initializer=self.initialize)
    def initialize(self):
        os.sched_setaffinity(0,{self.cpu})
        self.worker=self.native.score_worker(self.cpu)
    def compute(self,requests):
        need(self.worker is not None and os.sched_getaffinity(0)=={self.cpu} and self.worker.qindex==self.native.qindex,"worker unavailable or stale quantizer")
        out=[]
        before=self.worker.calls.copy();sse=self.worker.hw_sse_calls;ns=self.worker.hw_sse_ns
        for index,r in requests:out.append((index,score_group(self.worker,r)))
        return out,{k:v-before[k] for k,v in self.worker.calls.items()},self.worker.hw_sse_calls-sse,self.worker.hw_sse_ns-ns
    def close(self):self.pool.shutdown(wait=True,cancel_futures=True)

class CPUWorkers:
    def __init__(self,native,plan):
        need(os.sched_getaffinity(0)=={0},"main scheduler CPU0")
        self.native=native;self.plan=plan;self.slots=[];self.closed=False
        self.waves=0;self.submitted=0;self.main_groups=0;self.worker_groups=0;self.peak_pending=0
        self.by_cpu={str(c):0 for c in plan.cpus}
        try:
            for cpu in plan.cpus[1:]:self.slots.append(WorkerSlot(native,cpu))
        except BaseException:self.close();raise
    def dispatch(self,requests):
        need(not self.closed and 1<=len(requests)<=3 and os.sched_getaffinity(0)=={0},"worker dispatch state")
        groups=[[] for c in self.plan.cpus]
        for i,r in enumerate(requests):groups[i%len(groups)].append((i,r))
        futures=[];result=[None]*len(requests)
        try:
            for slot,items in zip(self.slots,groups[1:]):
                if items:
                    futures.append((slot,slot.pool.submit(slot.compute,tuple(items))))
            self.peak_pending=max(self.peak_pending,len(futures))
            for i,r in groups[0]:result[i]=score_group(self.native,r)
            for slot,f in futures:
                out,counts,sse,ns=f.result()
                for i,v in out:result[i]=v
                for k,v in counts.items():self.native.calls[k]+=v
                self.native.hw_sse_calls+=sse;self.native.hw_sse_ns+=ns
                self.by_cpu[str(slot.cpu)]+=len(out);self.worker_groups+=len(out)
            need(all(v is not None for v in result),"worker missing result")
            self.waves+=1;self.submitted+=len(futures);self.main_groups+=len(groups[0])
            self.by_cpu["0"]+=len(groups[0])
            return tuple(result)
        except BaseException:
            # Drain every submitted operation before teardown, no partial results.
            wait([f for _,f in futures]);self.close();raise
    def close(self):
        if not self.closed:
            for s in self.slots:s.close()
            self.closed=True
    def report(self):
        return dict(plan=asdict(self.plan),waves=self.waves,worker_jobs=self.submitted,main_groups=self.main_groups,
                    worker_groups=self.worker_groups,groups_by_cpu=self.by_cpu.copy(),peak_pending=self.peak_pending,closed=self.closed)
