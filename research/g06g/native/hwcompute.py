"""Small declarative AV1 operation/variant registry, not a general task runtime.

First actual consumer: NativeCPU.byte_sse. Hardware eligibility and
qualification are distinct. No measured-cost selector yet: explicit
opt-in auto selects the highest-priority eligible exact ISA candidate.
"""
from dataclasses import dataclass,asdict
import ctypes as C
import os,platform
from pathlib import Path

@dataclass(frozen=True)
class HardwareProfile:
    machine:str
    affinity:tuple
    isa:tuple
    topology:tuple=()
    caches:tuple=()
    numa_nodes:tuple=()
    schema:str="hw-r2.cpu.v1"
    def report(self):return asdict(self)

@dataclass(frozen=True)
class Operation:
    id:str
    sizes:tuple
    semantics:str

@dataclass(frozen=True)
class Variant:
    id:str
    operation:str
    symbol:str
    requires:tuple
    correctness:str
    qualification:str
    priority:int=0

BYTE_SSE=Operation("av1.byte_sse",(16,32,64),"exact sum of squared differences of two n*n uint8 planes")
PROJECT_AC=Operation("av1.project_ac",(16,32,64),"exact sequential 15-basis integer projection")
VARIANTS=(
    Variant("cpu.scalar.project_ac",PROJECT_AC.id,"project_ac",(),"bit_exact","reference"),
    Variant("cpu.avx2.project_ac",PROJECT_AC.id,"project_ac_avx2",("avx2",),"bit_exact","host_candidate",1),
    Variant("cpu.scalar.byte_sse",BYTE_SSE.id,"byte_sse",(),"bit_exact","reference"),
    Variant("cpu.avx2.byte_sse",BYTE_SSE.id,"byte_sse_avx2",("avx2",),"bit_exact","host_candidate",1),
)

class Registry:
    def __init__(self,operations,variants):
        self.operations={o.id:o for o in operations}
        if len(self.operations)!=len(operations):raise RuntimeError("duplicate operation")
        self.variants=tuple(variants)
        if len({v.id for v in variants})!=len(variants):raise RuntimeError("duplicate variant")
        if any(v.operation not in self.operations for v in variants):raise RuntimeError("unknown variant operation")
        for op in operations:
            refs=[v for v in variants if v.operation==op.id and v.qualification=="reference"]
            if len(refs)!=1 or refs[0].requires or refs[0].correctness!="bit_exact":
                raise RuntimeError("operation requires one portable exact reference")

    def select(self,operation,profile,mode):
        if self.operations.get(operation.id)!=operation:raise RuntimeError("unknown operation")
        eligible=[v for v in self.variants if v.operation==operation.id and v.correctness=="bit_exact"
                  and v.qualification in ("reference","host_candidate") and set(v.requires)<=set(profile.isa)]
        ref=next(v for v in eligible if v.qualification=="reference")
        if mode=="reference":return ref,"explicit_reference"
        if mode=="auto":
            chosen=max(eligible,key=lambda v:(v.priority,v.id))
            return chosen,"eligible_isa_candidate" if chosen!=ref else "reference_no_eligible_isa"
        for v in eligible:
            if v.id==mode:return v,"explicit_isa_candidate"
        raise RuntimeError("requested exact ISA variant unavailable")

REGISTRY=Registry((BYTE_SSE,PROJECT_AC),VARIANTS)

def discover_cpu(native):
    # CPUID and OS-enabled AVX state are checked by the same binary that
    # will execute the ISA variant, not inferred from model names.
    detect=getattr(native,"hw_cpu_features",None)
    bits=0
    if detect is not None:
        detect.argtypes=[];detect.restype=C.c_uint
        bits=detect()
    affinity=tuple(sorted(os.sched_getaffinity(0)))
    topology=[];caches=set();nodes=set()
    def read(p):
        try:return p.read_text().strip()
        except (OSError,UnicodeError):return None
    for cpu in affinity:
        root=Path("/sys/devices/system/cpu")/f"cpu{cpu}"
        topology.append((cpu,read(root/"topology/physical_package_id"),read(root/"topology/core_id")))
        for c in (root/"cache").glob("index*"):
            entry=tuple(read(c/k) for k in ("level","type","size","coherency_line_size","shared_cpu_list"))
            if all(v is not None for v in entry):caches.add(entry)
        for node in root.glob("node[0-9]*"):nodes.add(node.name)
    # Empty topology/cache/node fields mean not discovered; never guess.
    return HardwareProfile(platform.machine(),affinity,("avx2",) if bits&1 else (),
                           tuple(topology),tuple(sorted(caches)),tuple(sorted(nodes)))

def select(operation,profile,mode):
    if mode=="avx2" and operation==BYTE_SSE:mode="cpu.avx2.byte_sse"
    if mode=="avx2" and operation==PROJECT_AC:mode="cpu.avx2.project_ac"
    return REGISTRY.select(operation,profile,mode)
