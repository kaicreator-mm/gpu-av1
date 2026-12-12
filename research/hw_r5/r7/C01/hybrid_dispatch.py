"""Exact same-wave CPU/GPU split, explicit diagnostic policy.
No cross-leaf lookahead, new device, fallback or scheduler. Use existing
native two-candidate ABI for 16x16, existing resident provider for the rest.
"""
from time import perf_counter_ns
from score_scheduler import Dispatch,GPU_RESIDENT,need
from resident_dispatch import ResidentDispatch
from subset_packed import subset_packed

def cpu_groups(native,requests):
    desc=[];owners=[];out=[[] for _ in requests]
    for i,r in enumerate(requests):
        pred=list(r.pred)
        for v in r.vectors:
            desc.append(dict(size=r.size,qindex=r.qindex,ordinal=r.ordinal,coeff=list(v),prediction=pred))
            owners.append(i)
    for j in range(0,len(desc),2):
        batch=desc[j:j+2];results=native.candidates(batch)
        need(len(results)==len(batch),"native result count")
        for k,result in enumerate(results):
            owner=owners[j+k];r=requests[owner]
            need(result["ordinal"]==r.ordinal and result["status"] in ("OK","NONCONFORMING_ARITHMETIC"),"native result identity")
            item=dict(result)
            if item["status"]=="OK":
                need(len(item["recon"])==r.size*r.size,"native reconstruction extent")
                item["recon"]=list(item["recon"])
                item["sse"]=native.byte_sse(r.size,r.src,item["recon"])
            out[owner].append(item)
    return tuple(out)

class HybridDispatch:
    def __init__(self,gpu,prepare,scan,validate,*,resident_provider=None,cpu=cpu_groups):
        self.gpu=gpu;self.prepare=prepare;self.scan=scan;self.validate=validate
        self.provider=ResidentDispatch(gpu) if resident_provider is None else resident_provider
        self.cpu=cpu;self.pending=None;self.overlap=getattr(self.provider,'overlap',None)
        self.stats=dict(cpu_groups=0,gpu_groups=0,cpu_only=0,gpu_only=0,mixed=0,repack_ns=0,cpu_ns=0,cpu_while_gpu_pending_ns=0,collect_ns=0)
    def poison(self):
        self.provider.poison()
    def enqueue(self,batch):
        try:
            need(self.pending is None and batch.implementation==GPU_RESIDENT,"hybrid credit")
            req=batch.requests
            ci=tuple(i for i,r in enumerate(req) if r.size==16)
            gi=tuple(i for i,r in enumerate(req) if r.size!=16)
            token=object();gt=None
            # All requests were already validated by DeferredMotionWave.
            # Repack only the actual GPU subset; preserve original identities.
            if gi:
                gpu_req=tuple(req[i] for i in gi)
                packed=batch.packed
                if ci:
                    start=perf_counter_ns()
                    packed=subset_packed(batch.packed,req,gi)
                    self.stats["repack_ns"]+=perf_counter_ns()-start
                if ci and self.overlap is not None:self.overlap.arm()
                gt=self.provider.enqueue(Dispatch(GPU_RESIDENT,gpu_req,packed))
                need(gt is not None,"GPU ticket")
            self.pending=(token,req,ci,gi,gt)
            return token
        except BaseException:
            self.poison();raise
    def collect(self,token):
        try:
            need(self.pending is not None and self.pending[0] is token,"hybrid token")
            _,req,ci,gi,gt=self.pending
            out=[None]*len(req)
            if ci:
                if gi and self.overlap is not None:self.overlap.before_cpu(gt)
                start=perf_counter_ns()
                values=self.cpu(self.gpu.native,tuple(req[i] for i in ci))
                elapsed=perf_counter_ns()-start
                if gi and self.overlap is not None:self.overlap.after_cpu(gt,elapsed)
                need(len(values)==len(ci),"CPU group count")
                for i,v in zip(ci,values):out[i]=v
                self.stats["cpu_ns"]+=elapsed
                if gi:self.stats["cpu_while_gpu_pending_ns"]+=elapsed
            if gi:
                start=perf_counter_ns()
                values=self.provider.collect(gt)
                self.stats["collect_ns"]+=perf_counter_ns()-start
                need(len(values)==len(gi),"GPU group count")
                for i,v in zip(gi,values):out[i]=v
            need(all(v is not None for v in out),"hybrid missing result")
            self.stats["cpu_groups"]+=len(ci);self.stats["gpu_groups"]+=len(gi)
            self.stats["mixed" if ci and gi else "cpu_only" if ci else "gpu_only"]+=1
            self.pending=None
            return tuple(out)
        except BaseException:
            self.poison();raise
    def report(self):
        return dict(self.stats,scope="CPU time while GPU submission outstanding, not physical overlap proof")
