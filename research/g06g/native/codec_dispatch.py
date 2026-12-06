"""S02 synchronous boundary for existing causal codec operations.

The AC ScoreWave owns independent numeric waves. These calls are already
dependency-ready at the codec boundary and must finish before the caller
advances. No generic DAG, new algorithms, or speculative work.
"""
from dataclasses import dataclass,asdict
from types import MappingProxyType
from resource_contract import need,FULL,COMPACT,eligible

@dataclass(frozen=True)
class Operation:
    id:str
    method:str
    domain:str
    variants:tuple
    semantics:str="exact_for_fixed_inputs"

OPERATIONS=MappingProxyType({o.method:o for o in (
    Operation("av1.inverse.dense","candidates","tx16/32/64; at most two records",("cpu.native","cuda.inverse")),
    Operation("av1.ac_score.direct","score_candidates","tx16/32/64; max two candidates",("cuda.compact",)),
    Operation("av1.inverse.dc_frame","inverse_batch","bounded inter DC frame",("cpu.native",)),
    Operation("av1.distortion.byte_sse","byte_sse","tx16/32/64",("cpu.scalar.byte_sse","cpu.avx2.byte_sse")),
    Operation("av1.distortion.sse","sse","tx16/32/64",("cpu.native",)),
    Operation("av1.inverse.sparse","sparse_recon","tx32/64; bounded candidates",("cpu.native",)),
    Operation("av1.anchor.adaptive","adaptive_anchor","tx16/32/64",("cpu.native","cpu.avx2.project_ac")),
    Operation("av1.anchor.inter","inter_anchor","tx32/64",("cpu.native","cpu.avx2.project_ac")),
    Operation("av1.anchor.dc","select_dc","tx16/32/64",("cpu.native",)),
    Operation("av1.anchor.inter_dc","inter_score","tx32/64",("cpu.native",)),
    Operation("av1.coefficient.project","project_coeff","tx16/32/64",("cpu.native","cpu.avx2.project_ac")),
    Operation("av1.motion.partition_search","partition_search","32/64 block; radius16/32",("cpu.native",),"fixed_search_strategy"),
    Operation("av1.prediction.subpel","predict_subpel","bounded reference/plane/block",("cpu.native",)),
    Operation("av1.prediction.partition","predict_partition","bounded reference/plane/block",("cpu.native",)),
    Operation("av1.filter.deblock","deblock","bounded frame; ordered filter",("cpu.native","cuda.filter")),
    Operation("av1.filter.cdef","cdef","bounded frame; ordered filter",("cpu.native","cuda.filter")),
    Operation("av1.filter.restoration","restoration","bounded frame; ordered filter",("cpu.native","cuda.filter")),
    Operation("av1.motion.search","motion_search","bounded frame; radius16/32",("cpu.motion","cuda.motion"),"fixed_search_strategy"),
    Operation("av1.motion.batch","motion_batch","bounded resident prediction/propose/recon chunks",("cuda.batch",)),
)})
@dataclass(frozen=True)
class VariantContract:
    backend:str
    qualification:str
    requires:tuple
    residency:str
    resource_owner:str

VARIANTS=MappingProxyType({
    "cpu.native":VariantContract("cpu","reference",(),"host","NativeCPU typed ABI and owned buffers"),
    "cpu.scalar.byte_sse":VariantContract("cpu","reference",(),"host","NativeCPU hardware registry"),
    "cpu.avx2.byte_sse":VariantContract("cpu","host_candidate",("avx2",),"host","NativeCPU hardware registry"),
    "cpu.avx2.project_ac":VariantContract("cpu","host_candidate",("avx2",),"host","NativeCPU projection registry and typed ABI"),
    "cpu.motion":VariantContract("cpu","reference",(),"host","MotionEncoder native search bounds"),
    "cuda.inverse":VariantContract("cuda",FULL.qualification,FULL.requires,FULL.residency,"AdaptiveGPU BufferTransaction"),
    "cuda.compact":VariantContract("cuda",COMPACT.qualification,COMPACT.requires,COMPACT.residency,"AdaptiveGPU BufferTransaction"),
    "cuda.filter":VariantContract("cuda","host_candidate",("sm70",),"bounded_filter_frame_buffers","AdaptiveGPU FilterGPU ordered chunks"),
    "cuda.motion":VariantContract("cuda","physical_scoped",("sm70",),"source_and_last_device","ResidentMotion allocation/scratch/epoch"),
    "cuda.batch":VariantContract("cuda","physical_scoped",("sm70",),"source_last_and_prediction_device","BatchMotion allocation/scratch/chunk/epoch"),
})

def admit_variant(variant,owner):
    v=VARIANTS[variant]
    if v.backend=="cuda":
        need(owner is not None and not owner.closed and not owner.failed,"CUDA operation owner")
        if variant=="cuda.filter":
            need(owner.filters is not None and "sm70" in owner.device_profile["capabilities"] and owner.device_profile["max_threads_per_block"]>=128,"filter variant capability")
        elif variant in ("cuda.inverse","cuda.compact"):
            eligible(FULL if variant=="cuda.inverse" else COMPACT,owner.device_profile)
        else:
            profile=owner.d.hardware_profile
            need(set(v.requires)<=set(profile["capabilities"]) and profile["max_threads_per_block"]>=128,
                 "motion hardware capability")
        from driver import CAP
        allocated=sum(owner.alloc_sizes)+(owner.source_frame.capacity if owner.source_frame else 0) if variant in ("cuda.inverse","cuda.compact","cuda.filter") else sum(owner.sizes)
        if variant in ("cuda.inverse","cuda.compact","cuda.filter") and getattr(owner,"filters",None):allocated+=sum(owner.filters.sizes)
        need(allocated+owner.scratch<=CAP,"codec operation resource bound")
    elif variant.startswith("cpu.") and variant.endswith(".byte_sse"):
        need(owner is not None and owner.hw_variant.id==variant and set(v.requires)<=set(owner.hw_profile.isa),
             "SSE implementation capability")

    elif variant=="cpu.avx2.project_ac":
        need(owner is not None and owner.hw_projection_variant.id==variant and "avx2" in owner.hw_profile.isa,
             "projection implementation capability")

class CodecDispatch:
    def __init__(self):
        self.active=None;self.failed=False;self.counts={}
    def call(self,method,variant,fn,*args,owner=None,**kwargs):
        op=OPERATIONS.get(method)
        need(not self.failed and self.active is None and op is not None and variant in op.variants,
             "codec operation unavailable or unregistered variant")
        self.active=(op.id,variant)
        try:
            admit_variant(variant,owner)
            # Each existing backend validates its typed input/output, ABI,
            # capability and resource bounds. No weakening or implicit fallback.
            result=fn(*args,**kwargs)
            k=op.id+":"+variant;self.counts[k]=self.counts.get(k,0)+1
            return result
        except BaseException:
            self.failed=True;raise
        finally:self.active=None
    def report(self):
        need(not self.failed and self.active is None,"incomplete codec operation")
        return dict(schema="hw-r2.codec-operations.v1",counts=self.counts.copy(),
                    semantics={o.id:o.semantics for o in OPERATIONS.values()},
                    variants={k:asdict(v) for k,v in VARIANTS.items()},ordered=True)

class CodecNative:
    """Explicitly wrap only registered existing methods, preserve capabilities."""
    def __init__(self,native,runtime,gpu_adaptive=False):
        self.native=native;self.runtime=runtime;self.gpu_adaptive=gpu_adaptive
        self.bound={}
    def __getattr__(self,name):
        fn=getattr(self.native,name)
        if name not in OPERATIONS:return fn
        if name not in self.bound:
            variant="cuda.inverse" if name=="candidates" and self.gpu_adaptive else "cpu.native"
            if name=="byte_sse":variant=self.native.hw_variant.id
            if name=="score_candidates":variant="cuda.compact"
            if name in ("deblock","cdef","restoration") and getattr(self.native,"filters",None) is not None:variant="cuda.filter"
            if name in ("adaptive_anchor","inter_anchor","project_coeff") and self.native.hw_projection_variant.id=="cpu.avx2.project_ac":variant=self.native.hw_projection_variant.id
            def invoke(*args,**kwargs):return self.runtime.call(name,variant,fn,*args,owner=self.native,**kwargs)
            self.bound[name]=invoke
        return self.bound[name]
