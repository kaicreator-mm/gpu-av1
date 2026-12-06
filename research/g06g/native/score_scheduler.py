"""Bounded HW-R2 AV1 score scheduler using existing exact implementations.

Only immutable numeric work enters a wave. The codec opens a wave after
predictions are ready, and consumes its complete results in plane order.
A later wave cannot begin before the preceding wave is consumed.
There is no generic task engine, speculative state or algorithm change.
"""
from dataclasses import dataclass
from resource_contract import COMPACT,FRONTIER,FULL,eligible,need,FrameEpoch
from candidate_frontier import validate_wave,pack_validated
from time import perf_counter_ns

OPERATION="av1.ac_score.sparse16"
CPU_ID="cpu.reference.ac_score"

@dataclass(frozen=True)
class ScoreImplementation:
    id:str
    operation:str
    backend:str
    sizes:tuple
    qualification:str
    max_groups:int
    max_candidates:int
    residency:str
    requires:tuple=()
    correctness:str="bit_exact"

CPU=ScoreImplementation(CPU_ID,OPERATION,"cpu",(16,32,64),"reference",1,2,"host")
GPU_COMPACT=ScoreImplementation(COMPACT.id,OPERATION,"cuda",(16,32,64),COMPACT.qualification,1,2,COMPACT.residency,COMPACT.requires)
GPU_FRONTIER=ScoreImplementation(FRONTIER.id,OPERATION,"cuda",(16,32,64),FRONTIER.qualification,3,6,FRONTIER.residency,FRONTIER.requires)
IMPLEMENTATIONS={v.id:v for v in (CPU,GPU_COMPACT,GPU_FRONTIER)}

@dataclass(frozen=True)
class Dispatch:
    implementation:ScoreImplementation
    requests:tuple
    packed:tuple|None=None

def execution_plan(requests,policy,profile=None):
    # The same immutable root-plane request contract is used on CPU/GPU.
    # pack_frontier validates shape, coefficients, epoch and byte bounds.
    if policy=="cpu_reference":
        variant=CPU
    elif policy=="cuda_compact":
        eligible(COMPACT,profile);variant=GPU_COMPACT
    elif policy=="cuda_frontier":
        eligible(FRONTIER,profile,True)
        variant=GPU_FRONTIER if len(requests)>1 else GPU_COMPACT
        if variant==GPU_COMPACT:eligible(COMPACT,profile)
    else:raise RuntimeError("unknown score scheduler policy")
    need(1<=len(requests)<=3,"execution plan wave bound")
    need(all(r.size in variant.sizes for r in requests),"execution plan shape")
    batches=tuple(Dispatch(variant,requests[i:i+variant.max_groups])
                  for i in range(0,len(requests),variant.max_groups))
    need(all(sum(len(r.vectors) for r in b.requests)<=variant.max_candidates for b in batches),
         "execution plan candidate bound")
    return batches

class ScoreWave:
    """Single bounded dependency-ready wave; no partial result publication."""
    def __init__(self,policy,scan_for,validate,profile=None):
        self.policy=policy;self.scan_for=scan_for;self.validate=validate;self.profile=profile
        self.state="ready";self.generation=0;self.pending=();self.next_index=0
        self.waves=0;self.groups=0;self.candidates=0;self.dispatches={};self.failed=False
        self.peak_groups=0;self.child_waves=0;self.child_groups=0;self.child_candidates=0;self.pack_count=0;self.plan_ns=0
    def execute(self,requests,dispatch):
        need(self.state=="ready","prior score wave not consumed")
        try:
            # Validate immutable inputs and exact resource contract before any work.
            start=perf_counter_ns()
            validate_wave(requests,self.scan_for,self.validate)
            batches=execution_plan(requests,self.policy,self.profile)
            prepared=[]
            for batch in batches:
                if batch.implementation==GPU_FRONTIER:
                    packed=pack_validated(batch.requests,self.scan_for,sum(len(r.vectors) for r in batch.requests))
                    batch=Dispatch(batch.implementation,batch.requests,packed)
                    self.pack_count+=1
                prepared.append(batch)
            self.plan_ns+=perf_counter_ns()-start
            batches=prepared
            self.generation+=1;self.state="running";results=[]
            for batch in batches:
                values=dispatch(batch)
                need(len(values)==len(batch.requests),"score group count")
                for r,group in zip(batch.requests,values):
                    need(len(group)==len(r.vectors),"score result count")
                    for v in group:
                        need(v["ordinal"]==r.ordinal and v["status"] in ("OK","NONCONFORMING_ARITHMETIC"),"score result identity/status")
                        if v["status"]=="OK":
                            need(len(v["recon"])==r.size*r.size and type(v["sse"]) is int
                                 and 0<=v["sse"]<=r.size*r.size*65025,"score result shape")
                    results.append(group)
                k=batch.implementation.id;self.dispatches[k]=self.dispatches.get(k,0)+1
            self.pending=tuple(zip(requests,results));self.next_index=0
            self.state="complete";self.waves+=1;self.groups+=len(requests)
            self.candidates+=sum(len(r.vectors) for r in requests)
            self.peak_groups=max(self.peak_groups,len(requests))
            if requests[0].child:
                self.child_waves+=1;self.child_groups+=len(requests)
                self.child_candidates+=sum(len(r.vectors) for r in requests)
            return self.generation
        except BaseException:
            self.poison();raise
    def consume(self,token,request):
        try:
            need(self.state=="complete" and token==self.generation
                 and self.next_index<len(self.pending),"score consumption state")
            expected,result=self.pending[self.next_index]
            # Request object identity binds the result to its exact snapshot.
            need(request is expected,"score consumption order/identity")
            self.next_index+=1
            if self.next_index==len(self.pending):
                self.pending=();self.next_index=0;self.state="ready"
            return result
        except BaseException:
            self.poison();raise
    def poison(self):
        self.failed=True;self.pending=();self.state="poisoned"
    def report(self):
        return dict(operation=OPERATION,policy=self.policy,state=self.state,
                    waves=self.waves,groups=self.groups,candidates=self.candidates,
                    dispatches=self.dispatches.copy(),peak_groups=self.peak_groups,
                    failed=self.failed,child_waves=self.child_waves,child_groups=self.child_groups,
                    child_candidates=self.child_candidates,frontier_pack_count=self.pack_count,plan_ns=self.plan_ns)

class ScheduledCPU:
    """Opt-in CPU consumer of the same root-plane scheduler."""
    frontier_enabled=True
    def __init__(self,native):
        import ac_wire as ac
        self.native=native
        import os
        flag=os.environ.get("GPU_AV1_EXPERIMENTAL_CHILD_WAVES","0")
        need(flag in ("0","1"),"child wave flag");self.child_waves_enabled=flag=="1"
        self.epoch=FrameEpoch(native.geometry[0]*native.geometry[1]*3//2,native.max_frames)
        self.wave=ScoreWave("cpu_reference",ac.scan_for,ac.validate_coeff)
    def __getattr__(self,name):return getattr(self.native,name)
    def begin_frame(self,index,key,reference):
        need(self.wave.state=="ready","CPU frame begin blocked");self.epoch.begin(index,key,reference)
    def publish_frame(self,index,pixels):
        need(self.wave.state=="ready","CPU frame publish blocked");self.epoch.publish(index,pixels)
    def _dispatch(self,batch):
        need(batch.implementation==CPU and len(batch.requests)==1,"CPU execution plan")
        r=batch.requests[0]
        values=self.native.candidates([dict(size=r.size,qindex=r.qindex,ordinal=r.ordinal,
                                  coeff=list(v),prediction=list(r.pred)) for v in r.vectors])
        for value in values:
            if value["status"]=="OK":value["sse"]=self.native.byte_sse(r.size,r.src,value["recon"])
        return (values,)
    def submit_score_wave(self,requests):
        try:
            need(all(r.qindex==self.qindex and 0<=r.ordinal<self.max_frames*self.blocks_per_frame for r in requests),"CPU score quantizer/ordinal")
            self.epoch.admit(requests)
            return self.wave.execute(requests,self._dispatch)
        except BaseException:self.wave.poison();raise
    def consume_score_wave(self,token,request):return self.wave.consume(token,request)
    def scheduler_report(self):
        need(self.wave.state=="ready" and self.epoch.active is None,"incomplete CPU scheduler")
        return dict(wave=self.wave.report(),frame_epoch=self.epoch.report())
