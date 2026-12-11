"""Bounded HW-R2 AV1 score scheduler using existing exact implementations.

Only immutable numeric work enters a wave. The codec opens a wave after
predictions are ready, and consumes its complete results in plane order.
A later wave cannot begin before the preceding wave is consumed.
There is no generic task engine, speculative state or algorithm change.
"""
from dataclasses import dataclass
from types import MappingProxyType
from resource_contract import COMPACT,FRONTIER,FULL,RESIDENT,eligible,need,FrameEpoch
from candidate_frontier import validate_wave,pack_validated
from time import perf_counter_ns
from scheduling_policy import cpu_limits,Limits,Observations,fingerprint
from dataclasses import asdict
from hashlib import sha256
from pathlib import Path
from cost_policy import CostTable,identity as cost_identity

@dataclass(frozen=True)
class OperationContract:
    id:str
    sizes:tuple
    precision:str
    max_groups:int
    max_candidates:int
    dependency:str

AC_SCORE=OperationContract("av1.ac_score.sparse16",(16,32,64),"integer_exact",3,6,
                           "fixed_prediction_numeric_before_context_commit")
OPERATION=AC_SCORE.id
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
CPU_PARALLEL=ScoreImplementation("cpu.reference.parallel_ac_score",OPERATION,"cpu",(16,32,64),"host_candidate",3,6,"host")
CPU_PAIRED=ScoreImplementation("cpu.reference.paired_ac_score",OPERATION,"cpu",(16,32,64),"host_candidate",3,6,"host")
GPU_COMPACT=ScoreImplementation(COMPACT.id,OPERATION,"cuda",(16,32,64),COMPACT.qualification,1,2,COMPACT.residency,COMPACT.requires)
GPU_FRONTIER=ScoreImplementation(FRONTIER.id,OPERATION,"cuda",(16,32,64),FRONTIER.qualification,3,6,FRONTIER.residency,FRONTIER.requires)
GPU_RESIDENT=ScoreImplementation(RESIDENT.id,OPERATION,"cuda",(16,32,64),RESIDENT.qualification,3,6,RESIDENT.residency,RESIDENT.requires)
IMPLEMENTATIONS=MappingProxyType({v.id:v for v in (CPU,CPU_PAIRED,CPU_PARALLEL,GPU_COMPACT,GPU_FRONTIER,GPU_RESIDENT)})

def admit_dispatch(batch):
    v=batch.implementation
    need(IMPLEMENTATIONS.get(v.id)==v and v.operation==AC_SCORE.id and v.correctness=="bit_exact",
         "unregistered or non-exact score implementation")
    need(1<=len(batch.requests)<=min(v.max_groups,AC_SCORE.max_groups)
         and all(r.size in v.sizes and r.size in AC_SCORE.sizes for r in batch.requests)
         and sum(len(r.vectors) for r in batch.requests)<=min(v.max_candidates,AC_SCORE.max_candidates),
         "operation/implementation bounds")
    return batch

@dataclass(frozen=True)
class Dispatch:
    implementation:ScoreImplementation
    requests:tuple
    packed:tuple|None=None

def execution_plan(requests,policy,profile=None,limits=None):
    # The same immutable root-plane request contract is used on CPU/GPU.
    # pack_frontier validates shape, coefficients, epoch and byte bounds.
    if policy=="cpu_reference":
        variant=CPU
    elif policy=="cpu_parallel":
        variant=CPU_PARALLEL if len(requests)>1 else CPU
    elif policy=="cpu_paired":
        need(limits is not None,"CPU policy limits")
        variant=CPU_PAIRED if limits.groups>1 else CPU
    elif policy=="cuda_compact":
        eligible(COMPACT,profile);variant=GPU_COMPACT
    elif policy in ("cuda_frontier","cuda_resource"):
        eligible(FRONTIER,profile,True)
        variant=GPU_FRONTIER if len(requests)>1 else GPU_COMPACT
        if variant==GPU_COMPACT:eligible(COMPACT,profile)
    else:raise RuntimeError("unknown score scheduler policy")
    need(1<=len(requests)<=3,"execution plan wave bound")
    need(all(r.size in variant.sizes for r in requests),"execution plan shape")
    if policy=="cuda_resource":
        need(limits is not None,"CUDA policy limits")
        # Greedy ordered batching; all requests already validated.
        pending=[];total=0;batches=[]
        for r in requests:
            c=len(r.vectors)
            if pending and (len(pending)==limits.groups or total+c>limits.candidates):
                batches.append(Dispatch(GPU_FRONTIER if len(pending)>1 else GPU_COMPACT,tuple(pending)))
                pending=[];total=0
            pending.append(r);total+=c
        if pending:batches.append(Dispatch(GPU_FRONTIER if len(pending)>1 else GPU_COMPACT,tuple(pending)))
        batches=tuple(batches)
    else:
        batches=tuple(Dispatch(variant,requests[i:i+variant.max_groups])
                      for i in range(0,len(requests),variant.max_groups))
    need(all(sum(len(r.vectors) for r in b.requests)<=b.implementation.max_candidates for b in batches),
         "execution plan candidate bound")
    return tuple(admit_dispatch(b) for b in batches)

class ScoreWave:
    """Single bounded dependency-ready wave; no partial result publication."""
    def __init__(self,policy,scan_for,validate,profile=None,limits=None,identity=None,cost_table=None,resident=None,motion_prepare=None):
        self.policy=policy;self.scan_for=scan_for;self.validate=validate;self.profile=profile
        self.motion_prepare=motion_prepare
        need(motion_prepare is None or (callable(motion_prepare) and resident is not None and policy=="cuda_frontier" and limits is None and identity is None and cost_table is None),"motion scheduler scope")
        self.resident=resident;self.limits=limits;self.cost_table=cost_table;self.cost_choices={}
        self.observations=Observations(identity) if identity is not None else None
        self.state="ready";self.generation=0;self.pending=();self.next_index=0
        self.waves=0;self.groups=0;self.candidates=0;self.dispatches={};self.failed=False
        self.peak_groups=0;self.child_waves=0;self.child_groups=0;self.child_candidates=0;self.pack_count=0;self.plan_ns=0
    def execute(self,requests,dispatch):
        need(self.state=="ready","prior score wave not consumed")
        try:
            # Validate immutable inputs and exact resource contract before any work.
            start=perf_counter_ns()
            if self.motion_prepare is not None:
                packed=self.motion_prepare(requests,self.scan_for,self.validate,self.resident)
                prepared=[Dispatch(GPU_RESIDENT,requests,packed)];self.pack_count+=1
            else:
                validate_wave(requests,self.scan_for,self.validate)
                policy=self.policy
                if policy=="cpu_measured":
                    need(self.cost_table is not None,"missing cost selector")
                    policy,reason=self.cost_table.choose(requests,self.limits)
                    k=policy+":"+reason;self.cost_choices[k]=self.cost_choices.get(k,0)+1
                batches=execution_plan(requests,policy,self.profile,self.limits)
                prepared=[]
                for batch in batches:
                    if self.resident is not None:
                        need(batch.implementation in (GPU_FRONTIER,GPU_COMPACT),"resident policy backend")
                        eligible(RESIDENT,self.profile,True)
                        packed=self.resident.pack(batch.requests,self.scan_for,sum(len(r.vectors) for r in batch.requests))
                        batch=Dispatch(GPU_RESIDENT,batch.requests,packed)
                        self.pack_count+=1
                    elif batch.implementation==GPU_FRONTIER:
                        packed=pack_validated(batch.requests,self.scan_for,sum(len(r.vectors) for r in batch.requests))
                        batch=Dispatch(batch.implementation,batch.requests,packed)
                        self.pack_count+=1
                    prepared.append(admit_dispatch(batch))
            self.plan_ns+=perf_counter_ns()-start
            batches=prepared
            self.generation+=1;self.state="running";results=[]
            for batch in batches:
                if self.observations is not None:start=perf_counter_ns()
                values=dispatch(batch)
                if self.observations is not None:self.observations.add(batch.implementation.id,batch.requests,perf_counter_ns()-start)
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
                    child_candidates=self.child_candidates,frontier_pack_count=self.pack_count,plan_ns=self.plan_ns,
                    limits=asdict(self.limits) if self.limits else None,cost_choices=self.cost_choices.copy(),
                    observations=self.observations.report() if self.observations is not None else None)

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
        resource=os.environ.get("GPU_AV1_EXPERIMENTAL_RESOURCE_POLICY","0")
        need(resource in ("0","1"),"resource policy flag")
        self.native_calls_before=native.calls["native_batches"]
        self.scheduled_native_calls=0
        limits=cpu_limits(native.hw_profile,(len(native.input)+len(native.output))//2) if resource=="1" else None
        identity=fingerprint(native.hw_profile.report(),sha256(Path(native.lib._name).read_bytes()).hexdigest(),"real_cpu_host") if resource=="1" else None
        path=os.environ.get("GPU_AV1_CPU_COST_TABLE")
        need(path is None or resource=="1","cost table requires resource policy")
        table=None
        if path is not None:
            import json
            p=Path(path)
            need(p.stat().st_size<=1024*1024,"cost table size")
            table=CostTable(json.loads(p.read_text()),cost_identity(native))
        from cpu_workers import CPUWorkers,worker_plan
        requested=os.environ.get("GPU_AV1_CPU_WORKERS","1");smt=os.environ.get("GPU_AV1_EXPERIMENTAL_SMT","0")
        need(requested in ("1","2","3") and smt in ("0","1"),"CPU worker configuration")
        need(requested=="1" or (resource=="0" and path is None),"worker policy excludes pairing/cost table")
        self.worker_plan=worker_plan(native.hw_profile,int(requested),len(native.input)+len(native.output),smt=="1")
        self.workers=None
        policy="cpu_measured" if table is not None else "cpu_paired" if resource=="1" else "cpu_parallel" if len(self.worker_plan.cpus)>1 else "cpu_reference"
        self.wave=ScoreWave(policy,ac.scan_for,ac.validate_coeff,limits=limits,identity=identity,cost_table=table)
        if len(self.worker_plan.cpus)>1:self.workers=CPUWorkers(native,self.worker_plan)
    def __getattr__(self,name):return getattr(self.native,name)
    def begin_frame(self,index,key,reference):
        need(self.wave.state=="ready","CPU frame begin blocked");self.epoch.begin(index,key,reference)
    def publish_frame(self,index,pixels):
        need(self.wave.state=="ready","CPU frame publish blocked");self.epoch.publish(index,pixels)
    def _dispatch(self,batch):
        if batch.implementation==CPU_PARALLEL:
            need(self.workers is not None,"CPU workers unavailable")
            before=self.native.calls["native_batches"]
            result=self.workers.dispatch(batch.requests)
            self.scheduled_native_calls+=self.native.calls["native_batches"]-before
            return result
        need(batch.implementation in (CPU,CPU_PAIRED),"CPU execution plan")
        # Flatten immutable groups into the existing two-candidate native
        # ABI; preserve order and return values to their original owners.
        descriptors=[];owners=[]
        for i,r in enumerate(batch.requests):
            prediction=list(r.pred)
            for v in r.vectors:
                descriptors.append(dict(size=r.size,qindex=r.qindex,ordinal=r.ordinal,coeff=list(v),prediction=prediction))
                owners.append(i)
        out=[[] for r in batch.requests]
        for i in range(0,len(descriptors),2):
            values=self.native.candidates(descriptors[i:i+2]);self.scheduled_native_calls+=1
            for j,value in enumerate(values):
                owner=owners[i+j];r=batch.requests[owner]
                if value["status"]=="OK":value["sse"]=self.native.byte_sse(r.size,r.src,value["recon"])
                out[owner].append(value)
        return tuple(out)
    def submit_score_wave(self,requests):
        try:
            need(all(r.qindex==self.qindex and 0<=r.ordinal<self.max_frames*self.blocks_per_frame for r in requests),"CPU score quantizer/ordinal")
            self.epoch.admit(requests)
            return self.wave.execute(requests,self._dispatch)
        except BaseException:self.wave.poison();self.close();raise
    def consume_score_wave(self,token,request):
        try:return self.wave.consume(token,request)
        except BaseException:self.close();raise
    def close(self):
        if self.workers is not None:self.workers.close()
    def scheduler_report(self):
        need(self.wave.state=="ready" and self.epoch.active is None,"incomplete CPU scheduler")
        return dict(wave=self.wave.report(),frame_epoch=self.epoch.report(),scheduled_native_calls=self.scheduled_native_calls,
                    all_native_calls=self.native.calls["native_batches"]-self.native_calls_before,
                    worker_plan=asdict(self.worker_plan),workers=self.workers.report() if self.workers else None)
