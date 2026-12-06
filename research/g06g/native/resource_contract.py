"""HW-R2 scheduling contracts for existing AC score operations.

No GPU access on import. Bounds are host-side admission, not measured
VRAM. A synchronous transaction owns both buffers until validated
completion. Failure poisons the transaction; only teardown can retire it.
"""
from dataclasses import dataclass,asdict

def need(ok,msg):
    if not ok:raise RuntimeError(msg)

@dataclass(frozen=True)
class Layout:
    id:str
    max_input:int
    max_output:int
    groups:int
    candidates:int
    alignment:int=4

@dataclass(frozen=True)
class ScoreVariant:
    id:str
    symbol:str
    layout:Layout
    block:int
    requires:tuple
    qualification:str
    correctness:str="bit_exact"
    residency:str="host_to_device_to_host"

# Existing wire ABIs; no new kernel or algorithm.
COMPACT=ScoreVariant("cuda.sm70.compact","adaptive_score",
    Layout("compact-sparse16-v1",8+128+8192,2*(12+4096),1,2),64,("sm70",),"physical_scoped")
FRONTIER=ScoreVariant("cuda.sm70.frontier","adaptive_frontier",
    Layout("frontier-sparse16-v1",6*16+3*(8+128+8192),6*(12+4096),3,6),64,("sm70",),"host_candidate")
FULL=ScoreVariant("cuda.sm70.inverse","inverse_blocks",
    Layout("inverse-dense-v1",2*5123*4,2*9218*4,2,2),64,("sm70",),"physical_scoped")
RESIDENT=ScoreVariant("cuda.sm70.resident_source","adaptive_resident",
    Layout("resident-source-sparse16-v1",24*6+3*(8+128+4096),6*(12+4096),3,6),64,("sm70",),"host_candidate",
    residency="frame_source_device_prediction_host")
SMALL_COMPACT=ScoreVariant("cuda.sm70.compact_small","adaptive_score_small",COMPACT.layout,32,("sm70",),"host_candidate")
SMALL_FRONTIER=ScoreVariant("cuda.sm70.frontier_small","adaptive_frontier_small",FRONTIER.layout,32,("sm70",),"host_candidate")
SMALL_RESIDENT=ScoreVariant("cuda.sm70.resident_small","adaptive_resident_small",RESIDENT.layout,32,("sm70",),"host_candidate",residency=RESIDENT.residency)
SCORE_VARIANTS={v.id:v for v in (COMPACT,FRONTIER,FULL,RESIDENT,SMALL_COMPACT,SMALL_FRONTIER,SMALL_RESIDENT)}

def eligible(variant,profile,explicit_candidate=False):
    need(SCORE_VARIANTS.get(variant.id)==variant,"unknown score variant")
    # An emulated capability fixture tests admission but is never physical evidence.
    need(set(variant.requires)<=set(profile["capabilities"]),"score hardware unavailable")
    need(profile["max_threads_per_block"]>=variant.block,"score block resource")
    need(variant.qualification!="host_candidate" or explicit_candidate,"unqualified score policy")
    return variant

class BufferTransaction:
    def __init__(self,capacities,scratch,cap):
        need(len(capacities)==2 and all(type(n) is int and n>0 for n in capacities)
             and type(scratch) is int and scratch>=0 and type(cap) is int
             and sum(capacities)+scratch<=cap,"transaction capacity")
        self.capacities=tuple(capacities);self.scratch=scratch;self.cap=cap
        self.state="ready";self.generation=0;self.completed=0;self.active=None
        self.peak=0;self.failed=False

    def begin(self,variant,raw,length,groups,count):
        need(self.state=="ready","transaction not reusable")
        l=variant.layout
        need(type(raw) is bytes and type(length) is int and type(groups) is int and type(count) is int
             and 0<len(raw)<=min(l.max_input,self.capacities[0])
             and 0<length<=min(l.max_output,self.capacities[1])
             and len(raw)%l.alignment==length%l.alignment==0
             and 1<=groups<=l.groups and groups<=count<=l.candidates,"transaction layout bound")
        self.generation+=1;self.active=(self.generation,variant.id,length)
        self.state="in_flight";self.peak=max(self.peak,len(raw)+length)
        return self.active

    def complete(self,token,data):
        need(self.state=="in_flight" and self.active==token and type(data) is bytes
             and len(data)==token[2],"transaction completion identity")
        # Caller must have validated result tickets/status before publication.
        self.completed+=1;self.active=None;self.state="ready"

    def poison(self):
        self.failed=True;self.state="poisoned"

    def retire(self,confirmed):
        need(self.state!="retired","transaction retired")
        if not confirmed:self.poison();return
        self.state="retired";self.active=None

    def report(self):
        return dict(state=self.state,completed=self.completed,generations=self.generation,
                    failed=self.failed,peak_payload_bytes=self.peak,capacity_bytes=sum(self.capacities),
                    scratch_bound=self.scratch,cap=self.cap)

class FrameEpoch:
    """Bounded frame identity for the adaptive session, not a second DPB."""
    def __init__(self,frame_bytes,max_frames):
        self.frame_bytes=frame_bytes;self.max_frames=max_frames
        self.active=None;self.published=-1;self.reference_digest=None
        self.requests=0;self.published_count=0
    def begin(self,index,key,reference):
        from hashlib import sha256
        need(self.active is None and type(index) is int and index==self.published+1
             and index<self.max_frames and type(key) is bool,"frame epoch order")
        if key:need(reference is None,"key frame reference")
        else:
            need(self.published>=0 and type(reference) is bytes and len(reference)==self.frame_bytes
                 and sha256(reference).digest()==self.reference_digest,"stale frame reference")
        self.active=(index,-1 if key else self.published)
    def admit(self,requests):
        # Direct operation diagnostics outside a codec session remain supported.
        if self.active is None:
            need(self.published<0,"frontier outside active frame")
            return
        need(all((r.frame,r.reference_epoch)==self.active and bool(r.trial) for r in requests),"frontier stale frame/trial")
        self.requests+=len(requests)
    def publish(self,index,pixels):
        from hashlib import sha256
        need(self.active is not None and self.active[0]==index and type(pixels) is bytes
             and len(pixels)==self.frame_bytes,"frame publication")
        self.reference_digest=sha256(pixels).digest();self.published=index
        self.active=None;self.published_count+=1
    def report(self):
        return dict(published=self.published_count,last_epoch=self.published,
                    active=self.active,admitted_frontier_groups=self.requests)
